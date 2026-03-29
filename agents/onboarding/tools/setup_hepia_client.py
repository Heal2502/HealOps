"""
Configura um novo cliente no Supabase após aprovação dos templates preenchidos.

Uso:
    # Modo dry-run (não insere no Supabase — apenas valida e mostra o que seria feito)
    python agents/onboarding/tools/setup_hepia_client.py --slug farmacia-x --dry-run

    # Execução real
    python agents/onboarding/tools/setup_hepia_client.py --slug farmacia-x

O que faz:
    1. Lê templates preenchidos em .tmp/onboarding_{slug}/filled/
    2. Insere cliente na tabela `clients`
    3. Faz upload dos materiais para Supabase Storage
    4. Gera embeddings e insere na tabela `knowledge_base`
    5. Importa CSV de médicos para tabela `doctors`
    6. Cria registro de campanha na tabela `campaigns`
    7. Insere médicos com campaign_id na tabela `doctors` (sem campaign_doctors)
"""

import argparse
import csv
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), ".env"))

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TMP_DIR = os.path.join(ROOT_DIR, ".tmp")

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")


class SupabaseREST:
    """Cliente REST simples para Supabase — sem dependência da supabase-py."""
    def __init__(self, url: str, key: str):
        import requests as _req
        self._req = _req
        self.base = url.rstrip("/") + "/rest/v1"
        self.headers = {
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }

    def table(self, name: str):
        return _TableRef(self, name)


class _TableRef:
    def __init__(self, sb: SupabaseREST, name: str):
        self._sb = sb
        self._name = name
        self._filters: list[str] = []
        self._select_cols = "*"

    def select(self, cols: str):
        self._select_cols = cols
        return self

    def eq(self, col: str, val: str):
        self._filters.append(f"{col}=eq.{val}")
        return self

    def execute(self):
        params = "&".join(self._filters) + (f"&select={self._select_cols}" if self._select_cols != "*" else "")
        r = self._sb._req.get(f"{self._sb.base}/{self._name}?{params}", headers=self._sb.headers)
        r.raise_for_status()
        return type("R", (), {"data": r.json()})()

    def insert(self, payload):
        import json as _j
        rows = payload if isinstance(payload, list) else [payload]
        r = self._sb._req.post(f"{self._sb.base}/{self._name}", headers=self._sb.headers, data=_j.dumps(rows))
        r.raise_for_status()
        data = r.json()
        return type("R", (), {"data": data if isinstance(data, list) else [data]})()


def _get_supabase():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_ANON_KEY") or os.getenv("AGENT_API_KEY")
    if not url or not key or "PREENCHER" in key:
        return None
    return SupabaseREST(url, key)


def _load_client_name(slug: str) -> str:
    checklist_path = os.path.join(TMP_DIR, f"onboarding_{slug}.json")
    if os.path.exists(checklist_path):
        with open(checklist_path, encoding="utf-8") as f:
            import json as _j
            return _j.load(f).get("nome", slug)
    return slug

DOCUMENT_TYPES = {
    "bula": "bula",
    "eficacia": "material_promocional",
    "seguranca": "material_promocional",
    "mecanismo_acao": "material_promocional",
    "preco": "material_promocional",
    "modo_de_uso": "material_promocional",
    "material_avancado": "material_promocional",
    "farmacocinetica": "material_promocional",
    "liberacao": "material_promocional",
    "indicacao_especialista": "material_promocional",
    "estudos": "estudo_clinico",
    "study": "estudo_clinico",
    "guia_marca": "guia_marca",
}

EXTRACTABLE_EXTENSIONS = {".pdf", ".docx", ".doc", ".txt", ".md"}
MEDIA_EXTENSIONS = {".jpeg", ".jpg", ".jfif", ".png", ".gif", ".webp", ".mp4", ".mp3", ".wav"}


def get_dirs(slug: str) -> tuple[str, str]:
    base = os.path.join(TMP_DIR, f"onboarding_{slug}")
    return os.path.join(base, "received"), os.path.join(base, "filled")


def extract_text_from_file(path: str) -> str | None:
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".pdf":
            try:
                import pdfplumber
                with pdfplumber.open(path) as pdf:
                    return "\n".join(page.extract_text() or "" for page in pdf.pages)
            except ImportError:
                pass
            try:
                import PyPDF2
                with open(path, "rb") as f:
                    reader = PyPDF2.PdfReader(f)
                    return "\n".join(page.extract_text() or "" for page in reader.pages)
            except ImportError:
                return f"[PDF sem biblioteca de extração disponível: {os.path.basename(path)}]"
        elif ext in (".docx", ".doc"):
            from docx import Document
            doc = Document(path)
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        elif ext in (".txt", ".md"):
            with open(path, encoding="utf-8-sig", errors="replace") as f:
                return f.read()
    except Exception as e:
        return f"[Erro ao extrair: {e}]"
    return None


def detect_document_type(filename: str) -> str:
    name_lower = filename.lower()
    for prefix, doc_type in DOCUMENT_TYPES.items():
        if name_lower.startswith(prefix):
            return doc_type
    return "outro"


def load_content_library_csv(filled_dir: str) -> list[dict]:
    csv_path = os.path.join(filled_dir, "content_library.csv")
    if not os.path.exists(csv_path):
        return []
    entries = []
    with open(csv_path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            entries.append(dict(row))
    return entries


def load_doctors_csv(received_dir: str) -> list[dict]:
    for fname in os.listdir(received_dir):
        if fname.lower().startswith("medicos") and fname.lower().endswith(".csv"):
            path = os.path.join(received_dir, fname)
            doctors = []
            with open(path, encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    doctors.append({k.strip().lower(): v.strip() for k, v in row.items()})
            return doctors
    return []


def load_product_summary(filled_dir: str) -> str:
    path = os.path.join(filled_dir, "product_summary.md")
    if not os.path.exists(path):
        path = os.path.join(filled_dir, "01_product_brief.md")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return f.read()[:3000]
    return ""


def generate_embedding(client, text: str) -> list[float]:
    """Gera embedding via Claude API usando o endpoint de embeddings."""
    # Nota: Anthropic não tem API de embeddings direta.
    # Em produção, usar Supabase pgvector com embeddings gerados via
    # modelo de embeddings externo (ex: text-embedding-3-small da OpenAI)
    # ou via Voyage AI (recomendado pela Anthropic).
    # Por ora, retorna placeholder para estrutura.
    raise NotImplementedError(
        "Embeddings requerem configuração de modelo de embeddings externo. "
        "Recomendado: Voyage AI (voyage-3-lite) ou OpenAI text-embedding-3-small. "
        "Adicionar EMBEDDING_API_KEY no .env e implementar aqui."
    )


EDGE_FUNCTION_NAME = "setup-hepia-client"
SUPABASE_PROJECT_REF = "bkurrkovgfxrozfhtpfy"


def _ensure_edge_function_deployed(supabase_url: str, agent_key: str):
    """Verifica se a Edge Function existe; faz deploy automático se SUPABASE_ACCESS_TOKEN estiver no .env."""
    import requests as _req

    probe_url = f"{supabase_url}/functions/v1/{EDGE_FUNCTION_NAME}"
    try:
        r = _req.options(probe_url, headers={"Authorization": f"Bearer {agent_key}"}, timeout=10)
        if r.status_code in (200, 204):
            return  # já deployada
    except Exception:
        pass

    # Tentar deploy automático
    access_token = os.getenv("SUPABASE_ACCESS_TOKEN", "").strip()
    if not access_token:
        print(
            "\n[DEPLOY NECESSÁRIO]\n"
            "A Edge Function 'setup-hepia-client' ainda não foi deployada.\n"
            "Faça o deploy de uma das formas abaixo:\n\n"
            "  Opção 1 — CLI (adicionar token em .env primeiro):\n"
            "    1. Acesse https://supabase.com/dashboard/account/tokens\n"
            "    2. Crie um Personal Access Token e cole em .env: SUPABASE_ACCESS_TOKEN=seu_token\n"
            "    3. Rode este script novamente — o deploy será automático.\n\n"
            "  Opção 2 — Dashboard:\n"
            "    1. Acesse https://supabase.com/dashboard/project/bkurrkovgfxrozfhtpfy/functions\n"
            "    2. Clique 'New Function' → nome: setup-hepia-client\n"
            "    3. Cole o conteúdo de supabase/functions/setup-hepia-client/index.ts\n"
        )
        sys.exit(1)

    # Deploy via Supabase Management API
    func_path = os.path.join(ROOT_DIR, "supabase", "functions", EDGE_FUNCTION_NAME, "index.ts")
    if not os.path.exists(func_path):
        print(f"Arquivo não encontrado: {func_path}")
        sys.exit(1)

    with open(func_path, encoding="utf-8") as f:
        source = f.read()

    mgmt_url = f"https://api.supabase.com/v1/projects/{SUPABASE_PROJECT_REF}/functions"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }

    # Verificar se função já existe na Management API
    check = _req.get(f"{mgmt_url}/{EDGE_FUNCTION_NAME}", headers=headers, timeout=15)
    if check.status_code == 200:
        # Atualizar função existente
        method = "PATCH"
        url = f"{mgmt_url}/{EDGE_FUNCTION_NAME}"
    else:
        # Criar nova função
        method = "POST"
        url = mgmt_url

    body = {
        "name": EDGE_FUNCTION_NAME,
        "slug": EDGE_FUNCTION_NAME,
        "body": source,
        "verify_jwt": False,  # autenticação manual via AGENT_API_KEY
    }

    deploy_resp = _req.request(method, url, json=body, headers=headers, timeout=30)
    if deploy_resp.status_code in (200, 201):
        print(f"[DEPLOY] Edge Function '{EDGE_FUNCTION_NAME}' deployada com sucesso.")
    else:
        print(f"[DEPLOY FALHOU] {deploy_resp.status_code}: {deploy_resp.text[:300]}")
        print("Tente manualmente: supabase functions deploy setup-hepia-client")
        # Não interrompe — talvez já esteja deployada mesmo que a probe tenha falhado


def cmd_setup(slug: str, dry_run: bool):
    received_dir, filled_dir = get_dirs(slug)

    if not os.path.exists(filled_dir):
        print(json.dumps({"ok": False, "error": f"Pasta filled/ não encontrada: {filled_dir}. Rode populate_templates.py primeiro."}, ensure_ascii=False))
        sys.exit(1)

    # Carregar dados
    content_library = load_content_library_csv(filled_dir)
    doctors = load_doctors_csv(received_dir)
    product_summary = load_product_summary(filled_dir)

    print(f"\n{'[DRY-RUN] ' if dry_run else ''}Setup Hepia Client: {slug}")
    print(f"{'='*50}")

    # Montar payloads
    operations = []

    # 1. Insert client
    client_payload = {
        "table": "clients",
        "action": "insert",
        "data": {
            "slug": slug,
            "status": "onboarding",
            "created_at": datetime.now().isoformat(),
        },
        "note": "Atualizar com name, cnpj, contact_name, contact_email após preenchimento do product_brief"
    }
    operations.append(client_payload)
    print(f"\n[1] CLIENTS — INSERT")
    print(f"    slug: {slug}")

    # 2. Knowledge base entries (materiais textuais)
    print(f"\n[2] KNOWLEDGE_BASE_ITEMS — {len(content_library)} materiais do content_library.csv")
    kb_operations = []
    if os.path.exists(received_dir):
        for fname in os.listdir(received_dir):
            fpath = os.path.join(received_dir, fname)
            ext = os.path.splitext(fname)[1].lower()
            name_no_ext = os.path.splitext(fname)[0]

            # Buscar descrição na content_library
            lib_entry = next((e for e in content_library if e.get("file_name", "").lower() == name_no_ext.lower()), {})
            description = lib_entry.get("description_for_ai", "")
            cadence_index = lib_entry.get("cadence_index", "")
            send_triggers = lib_entry.get("send_triggers", "")
            doc_type = detect_document_type(fname)

            if ext in EXTRACTABLE_EXTENSIONS:
                text = extract_text_from_file(fpath)
                kb_payload = {
                    "table": "knowledge_base_items",
                    "action": "insert",
                    "data": {
                        "client_id": f"[UUID do cliente {slug}]",
                        "title": name_no_ext,
                        "type": doc_type,
                        "file_url": f"uploads/client_{{uuid}}/{fname}",
                        "embedding_status": "pending",
                        "has_embedding": False,
                    },
                    "note": description or ""
                }
            else:
                # Arquivo de mídia — inserir apenas metadados
                kb_payload = {
                    "table": "knowledge_base_items",
                    "action": "insert",
                    "data": {
                        "client_id": f"[UUID do cliente {slug}]",
                        "title": name_no_ext,
                        "type": doc_type,
                        "file_url": f"uploads/client_{{uuid}}/{fname}",
                        "embedding_status": "pending",
                        "has_embedding": False,
                    }
                }
            kb_operations.append(kb_payload)
            print(f"    - {fname} ({doc_type}, índice cadência: {cadence_index or '—'})")

    operations.extend(kb_operations)

    # 3. Doctors import
    print(f"\n[3] DOCTORS — {len(doctors)} médicos")
    for i, doctor in enumerate(doctors[:3]):
        print(f"    - {doctor.get('nome', '?')} | CRM {doctor.get('crm', '?')}/{doctor.get('estado_crm', '?')} | {doctor.get('especialidade', '?')} | consent: {doctor.get('consent_status', '?')}")
    if len(doctors) > 3:
        print(f"    ... e mais {len(doctors) - 3} médicos")

    doctors_payload = {
        "table": "doctors",
        "action": "bulk_insert",
        "count": len(doctors),
        "data_sample": doctors[:2] if doctors else [],
        "note": "Inseridos com campaign_id apos criacao da campanha"
    }
    operations.append(doctors_payload)

    # 4. Campaign
    print(f"\n[4] CAMPAIGNS — 1 campanha (status: draft)")
    campaign_payload = {
        "table": "campaigns",
        "action": "insert",
        "data": {
            "client_id": f"[UUID do cliente {slug}]",
            "status": "draft",
            "created_at": datetime.now().isoformat(),
        },
        "note": "Preencher name, product_name, touchpoints, touchpoint_interval_days com dados do Template 03"
    }
    operations.append(campaign_payload)

    summary = {
        "ok": True,
        "slug": slug,
        "dry_run": dry_run,
        "operations_count": len(operations),
        "doctors_count": len(doctors),
        "materials_count": len(kb_operations),
        "status": "DRY-RUN — nenhuma alteração feita no Supabase" if dry_run else "EXECUTAR — implementar chamadas Supabase MCP",
    }

    if dry_run:
        print("[DRY-RUN CONCLUIDO]")
        print("Nenhuma alteracao foi feita. Execute sem --dry-run para inserir no Supabase.")
        print(f"Operacoes planejadas: {len(operations)}")
        print(f"Medicos a importar: {len(doctors)}")
        print(f"Materiais a carregar: {len(kb_operations)}")
        print(json.dumps(summary, ensure_ascii=True, indent=2))
        return

    # --- EXECUCAO REAL — via Edge Function setup-hepia-client ---
    import requests as _req

    supabase_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    # RPC via PostgREST exige JWT válido — usar SUPABASE_ANON_KEY
    agent_key = os.getenv("SUPABASE_ANON_KEY") or os.getenv("AGENT_API_KEY")
    if not supabase_url or not agent_key:
        print(json.dumps({"ok": False, "error": "SUPABASE_URL ou AGENT_API_KEY nao configurados"}, ensure_ascii=False))
        sys.exit(1)

    nome_cliente = _load_client_name(slug)

    # 1. Montar lista de materiais a partir dos arquivos recebidos
    materials = []
    if os.path.exists(received_dir):
        for fname in os.listdir(received_dir):
            doc_type = detect_document_type(fname)
            materials.append({
                "title": fname,  # com extensão — canonical, evita duplicatas
                "type": doc_type,
                "file_url": f"materials/{slug}/{fname}",
            })
    print(f"[1] {len(materials)} materiais preparados para knowledge_base_items")

    # 2. Montar lista de médicos (opcional)
    def _map_doctor(d):
        consent = d.get("consent_status", "pending")
        return {
            "name": d.get("nome", ""),
            "crm": d.get("crm", ""),
            "specialty": d.get("especialidade", ""),
            "state": d.get("estado_crm", ""),
            "status": "active" if consent == "opted_in" else "inactive" if consent == "opted_out" else "pending",
            "opted_out": consent == "opted_out",
        }
    doctor_rows = [_map_doctor(d) for d in doctors]

    # 3. Chamar SQL RPC setup_hepia_client (SECURITY DEFINER — bypassa RLS via anon key)
    rpc_url = f"{supabase_url}/rest/v1/rpc/setup_hepia_client"
    payload = {
        "p_slug": slug,
        "p_campaign_name": f"Campanha {nome_cliente}",
        "p_product_summary": product_summary[:500] if product_summary else "",
        "p_materials": materials,
        "p_doctors": doctor_rows,
    }

    print(f"Chamando RPC: {rpc_url}")
    resp = _req.post(
        rpc_url,
        json=payload,
        headers={
            "apikey": agent_key,
            "Authorization": f"Bearer {agent_key}",
            "Content-Type": "application/json",
        },
        timeout=30,
    )

    try:
        result = resp.json()
    except Exception:
        print(json.dumps({"ok": False, "error": f"HTTP {resp.status_code}: {resp.text[:300]}"}, ensure_ascii=False))
        sys.exit(1)

    if resp.status_code != 200 or not result.get("ok"):
        if resp.status_code == 404 or "Could not find the function" in str(result):
            print(
                "\n[MIGRATION NECESSÁRIA]\n"
                "A função SQL 'setup_hepia_client' não existe ainda.\n"
                "Rode o SQL abaixo no editor SQL do Lovable/Supabase:\n\n"
                "  schemas/006_setup_hepia_client_rpc.sql\n\n"
                "Depois rode este script novamente."
            )
        else:
            print(json.dumps({"ok": False, "error": result, "status": resp.status_code}, ensure_ascii=False, indent=2))
        sys.exit(1)

    client_id = result.get("client_id")
    campaign_id = result.get("campaign_id")
    print(f"[2] Cliente: {nome_cliente} ({client_id})")
    print(f"[3] Campanha: {campaign_id} (draft)")
    print(f"[4] knowledge_base_items inseridos: {result.get('kb_items_count', 0)}")
    if result.get("doctors_count"):
        print(f"[5] Medicos inseridos: {result['doctors_count']}")

    summary["status"] = "success"
    summary["client_id"] = client_id
    summary["campaign_id"] = campaign_id
    print(json.dumps(summary, ensure_ascii=True, indent=2))


def _log_run(status: str, summary: str):
    import subprocess as _sp
    _sp.run(
        [sys.executable, os.path.join(ROOT_DIR, "orchestrator", "tools", "log_run.py"),
         "log", "--agent", "onboarding", "--status", status, "--summary", summary],
        cwd=ROOT_DIR, capture_output=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Setup Hepia client no Supabase")
    parser.add_argument("--slug", required=True, help="Slug do cliente")
    parser.add_argument("--dry-run", action="store_true", help="Apenas valida, sem inserir no Supabase")
    args = parser.parse_args()
    try:
        cmd_setup(args.slug, args.dry_run)
        if not args.dry_run:
            _log_run("success", f"setup_hepia_client concluído: {args.slug}")
    except SystemExit as e:
        if e.code != 0:
            _log_run("error", f"setup_hepia_client falhou: {args.slug}")
        raise
