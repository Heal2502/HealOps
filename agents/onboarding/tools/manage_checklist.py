"""
Gerencia o checklist de onboarding de clientes farmacêuticos.
Primário: Supabase (tabela onboarding_tasks).
Fallback: .tmp/onboarding_{slug}.json (quando Supabase indisponível ou cliente não encontrado).

Nota: as operações diretas na tabela onboarding_tasks requerem que AGENT_API_KEY
tenha acesso adequado (ou que as políticas RLS permitam). Se retornar 403, adicione
RPCs SECURITY DEFINER equivalentes em schemas/009_checklist_rpcs.sql.

Comandos:
    python agents/onboarding/tools/manage_checklist.py list
    python agents/onboarding/tools/manage_checklist.py create --name "Farmácia X" --slug farmacia-x --contato "joao@x.com"
    python agents/onboarding/tools/manage_checklist.py get --slug farmacia-x
    python agents/onboarding/tools/manage_checklist.py update --slug farmacia-x --etapa 1 --item contrato_assinado --status done
    python agents/onboarding/tools/manage_checklist.py pending --slug farmacia-x --days 3
"""

import sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

import argparse, json, os, sys
from collections import defaultdict
from datetime import datetime, timedelta

import requests
from dotenv import load_dotenv

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TMP_DIR = os.path.join(ROOT_DIR, ".tmp")
INDEX_FILE = os.path.join(TMP_DIR, "onboarding_index.json")

load_dotenv(os.path.join(ROOT_DIR, ".env"))


# ──────────────────────────────────────────────────────────────
# Supabase REST client (sem supabase-py)
# ──────────────────────────────────────────────────────────────

class _TableRef:
    def __init__(self, base_url, headers, name):
        self._base = base_url
        self._headers = headers
        self._name = name
        self._filters = []

    def eq(self, col, val):
        self._filters.append(f"{col}=eq.{val}")
        return self

    def in_(self, col, vals):
        self._filters.append(f"{col}=in.({','.join(str(v) for v in vals)})")
        return self

    def _url(self, extra_qs=""):
        parts = list(self._filters)
        if extra_qs:
            parts.append(extra_qs)
        qs = "&".join(parts)
        return f"{self._base}/{self._name}" + (f"?{qs}" if qs else "")

    def select(self, cols="*"):
        extra = f"select={cols}" if cols != "*" else ""
        r = requests.get(self._url(extra), headers=self._headers, timeout=15)
        r.raise_for_status()
        return r.json()

    def insert(self, rows):
        if not isinstance(rows, list):
            rows = [rows]
        r = requests.post(self._url(), headers=self._headers, json=rows, timeout=15)
        r.raise_for_status()
        return r.json()

    def update(self, data):
        r = requests.patch(self._url(), headers=self._headers, json=data, timeout=15)
        r.raise_for_status()
        return r.json()


class SupabaseREST:
    def __init__(self, url, key):
        self._base = url.rstrip("/") + "/rest/v1"
        self._headers = {
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }

    def table(self, name):
        return _TableRef(self._base, self._headers, name)


def _get_supabase():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("AGENT_API_KEY") or os.getenv("SUPABASE_ANON_KEY")
    if not url or not key or "PREENCHER" in (key or ""):
        return None
    return SupabaseREST(url, key)


def _get_client_id(sb: SupabaseREST, slug: str):
    """Resolve slug → client UUID. Retorna None se não encontrado."""
    try:
        rows = sb.table("clients").eq("slug", slug).select("id,name,slug")
        return rows[0]["id"] if rows else None
    except Exception:
        return None


# ──────────────────────────────────────────────────────────────
# Template do checklist
# ──────────────────────────────────────────────────────────────

CHECKLIST_TEMPLATE = {
    "etapa_1": {
        "nome": "Contrato e Dados",
        "items": {
            "contrato_assinado": "Contrato assinado",
            "dados_empresa": "Dados da empresa cadastrados (CNPJ, contato principal)",
            "faturamento_asaas": "Configuração de faturamento no Asaas",
        }
    },
    "etapa_2": {
        "nome": "Materiais Técnicos",
        "items": {
            "bulas_pdf": "Bulas dos medicamentos (PDF)",
            "estudos_clinicos": "Estudos clínicos relevantes (PDF)",
            "materiais_promocionais": "Materiais promocionais aprovados",
            "guia_marca": "Guia de marca e tom de voz",
        }
    },
    "etapa_3": {
        "nome": "Configuração de Campanha",
        "items": {
            "base_medicos": "Base de médicos (CSV: nome, CRM, especialidade, telefone)",
            "cadencia": "Definição de cadência (3/5/10 touchpoints)",
            "mensagens_aprovadas": "Mensagens iniciais aprovadas pelo regulatório do cliente",
        }
    },
    "etapa_4": {
        "nome": "Compliance",
        "items": {
            "checklist_interfarma": "Checklist Interfarma revisado e aceito",
            "politica_optout": "Política de opt-out definida",
            "farmacovigilancia": "Responsável por farmacovigilância designado",
            "lgpd_aprovado": "Termos de consentimento LGPD aprovados",
        }
    },
    "etapa_5": {
        "nome": "Go-Live",
        "items": {
            "teste_piloto": "Teste com médico piloto (sandbox)",
            "aprovacao_final": "Aprovação final do cliente",
            "campanha_ativada": "Ativação da campanha",
        }
    }
}

# sort_order global por item
_SORT_ORDER: dict[str, int] = {}
_counter = 1
for _etapa_key, _etapa in CHECKLIST_TEMPLATE.items():
    _etapa_num = int(_etapa_key.split("_")[1])
    for _item_key in _etapa["items"]:
        _SORT_ORDER[f"{_etapa_num}:{_item_key}"] = _counter
        _counter += 1


def _title(etapa_num: int, item_key: str) -> str:
    return f"{etapa_num}:{item_key}"


def _rows_to_checklist(rows: list[dict], client_name: str, client_slug: str) -> dict:
    """Converte rows planas de onboarding_tasks para estrutura aninhada."""
    row_by_title = {r["title"]: r for r in rows}
    checklist = {}
    for etapa_key, etapa in CHECKLIST_TEMPLATE.items():
        etapa_num = int(etapa_key.split("_")[1])
        items = {}
        for item_key, label in etapa["items"].items():
            t = _title(etapa_num, item_key)
            row = row_by_title.get(t, {})
            items[item_key] = {
                "label": label,
                "status": row.get("status", "pending"),
                "updated_at": row.get("completed_at"),
            }
            if row.get("description") and row["description"] != label:
                items[item_key]["nota"] = row["description"]
        checklist[etapa_key] = {"nome": etapa["nome"], "items": items}
    return {"slug": client_slug, "nome": client_name, "checklist": checklist}


def _build_task_rows(client_id: str) -> list[dict]:
    rows = []
    for etapa_key, etapa in CHECKLIST_TEMPLATE.items():
        etapa_num = int(etapa_key.split("_")[1])
        for item_key, label in etapa["items"].items():
            t = _title(etapa_num, item_key)
            rows.append({
                "client_id": client_id,
                "title": t,
                "description": label,
                "status": "pending",
                "sort_order": _SORT_ORDER[t],
            })
    return rows


def calc_progress(checklist_data: dict) -> dict:
    total = done = 0
    for etapa in checklist_data["checklist"].values():
        for item in etapa["items"].values():
            total += 1
            if item["status"] == "done":
                done += 1
    etapas_completas = sum(
        1 for etapa in checklist_data["checklist"].values()
        if all(i["status"] == "done" for i in etapa["items"].values())
    )
    return {
        "itens_completos": done,
        "total_itens": total,
        "pct": round(done / total * 100) if total else 0,
        "etapas_completas": etapas_completas,
        "total_etapas": len(checklist_data["checklist"]),
        "concluido": done == total,
    }


# ──────────────────────────────────────────────────────────────
# Fallback .tmp/ (mantido para backward compat)
# ──────────────────────────────────────────────────────────────

def _checklist_path(slug): return os.path.join(TMP_DIR, f"onboarding_{slug}.json")

def _load_index():
    if not os.path.exists(INDEX_FILE): return {}
    with open(INDEX_FILE, encoding="utf-8") as f: return json.load(f)

def _save_index(index):
    with open(INDEX_FILE, "w", encoding="utf-8") as f: json.dump(index, f, ensure_ascii=False, indent=2)

def _load_local(slug):
    path = _checklist_path(slug)
    if not os.path.exists(path): return None
    with open(path, encoding="utf-8") as f: return json.load(f)

def _save_local(slug, data):
    os.makedirs(TMP_DIR, exist_ok=True)
    with open(_checklist_path(slug), "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False, indent=2)

def _local_checklist_template() -> dict:
    result = {}
    for etapa_key, etapa in CHECKLIST_TEMPLATE.items():
        items = {k: {"label": v, "status": "pending", "updated_at": None}
                 for k, v in etapa["items"].items()}
        result[etapa_key] = {"nome": etapa["nome"], "items": items}
    return result


# ──────────────────────────────────────────────────────────────
# Comandos
# ──────────────────────────────────────────────────────────────

def cmd_create(args):
    slug, name, contato = args.slug, args.name, args.contato
    sb = _get_supabase()
    client_id = _get_client_id(sb, slug) if sb else None

    if client_id:
        try:
            existing = sb.table("onboarding_tasks").eq("client_id", client_id).select("id")
            if existing:
                print(json.dumps({"ok": True, "slug": slug,
                    "mensagem": f"Checklist já existe no Supabase ({len(existing)} tasks). Nada alterado.",
                    "_storage": "supabase"}, ensure_ascii=False, indent=2))
                return
            rows = _build_task_rows(client_id)
            sb.table("onboarding_tasks").insert(rows)
            print(json.dumps({"ok": True, "slug": slug,
                "mensagem": f"Cliente '{name}' criado com {len(rows)} tasks no Supabase.",
                "_storage": "supabase"}, ensure_ascii=False, indent=2))
            return
        except Exception as e:
            print(f"[WARN] Supabase indisponível ({e}), usando fallback .tmp/", file=sys.stderr)

    # Fallback .tmp/
    if _load_local(slug):
        print(json.dumps({"ok": False, "error": f"Cliente '{slug}' já existe em .tmp/."}, ensure_ascii=False))
        return
    os.makedirs(TMP_DIR, exist_ok=True)
    now = datetime.now().isoformat()
    data = {"slug": slug, "nome": name, "contato": contato, "criado_em": now,
            "checklist": _local_checklist_template()}
    _save_local(slug, data)
    idx = _load_index()
    idx[slug] = {"nome": name, "contato": contato, "iniciado_em": now}
    _save_index(idx)
    print(json.dumps({"ok": True, "slug": slug,
        "mensagem": f"Cliente '{name}' criado em .tmp/ (Supabase indisponível).",
        "_storage": "local"}, ensure_ascii=False, indent=2))


def cmd_get(args):
    slug = args.slug
    sb = _get_supabase()
    client_id = _get_client_id(sb, slug) if sb else None

    if client_id:
        try:
            rows = sb.table("onboarding_tasks").eq("client_id", client_id).select("*")
            clients = sb.table("clients").eq("id", client_id).select("name,slug")
            client_name = clients[0]["name"] if clients else slug
            data = _rows_to_checklist(rows, client_name, slug)
            data["progresso"] = calc_progress(data)
            data["_storage"] = "supabase"
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return
        except Exception as e:
            print(f"[WARN] Supabase indisponível ({e}), usando fallback .tmp/", file=sys.stderr)

    data = _load_local(slug)
    if not data:
        print(json.dumps({"ok": False, "error": f"Cliente '{slug}' não encontrado."}, ensure_ascii=False))
        return
    data["progresso"] = calc_progress(data)
    data["_storage"] = "local"
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_update(args):
    slug, etapa_num, item_key, status, nota = args.slug, args.etapa, args.item, args.status, args.nota
    etapa_key = f"etapa_{etapa_num}"

    if etapa_key not in CHECKLIST_TEMPLATE or item_key not in CHECKLIST_TEMPLATE[etapa_key]["items"]:
        valid = list(CHECKLIST_TEMPLATE.get(etapa_key, {}).get("items", {}).keys())
        print(json.dumps({"ok": False,
            "error": f"Item '{item_key}' inválido na etapa {etapa_num}. Válidos: {valid}"}, ensure_ascii=False))
        return

    title_key = _title(etapa_num, item_key)
    sb = _get_supabase()
    client_id = _get_client_id(sb, slug) if sb else None

    if client_id:
        try:
            patch = {"status": status}
            if status == "done":
                patch["completed_at"] = datetime.now().isoformat()
            if nota:
                patch["description"] = nota
            sb.table("onboarding_tasks").eq("client_id", client_id).eq("title", title_key).update(patch)
            rows = sb.table("onboarding_tasks").eq("client_id", client_id).select("*")
            clients = sb.table("clients").eq("id", client_id).select("name,slug")
            client_name = clients[0]["name"] if clients else slug
            progress = calc_progress(_rows_to_checklist(rows, client_name, slug))
            print(json.dumps({"ok": True, "item": item_key, "status": status,
                "progresso": progress, "_storage": "supabase"}, ensure_ascii=False, indent=2))
            return
        except Exception as e:
            print(f"[WARN] Supabase indisponível ({e}), usando fallback .tmp/", file=sys.stderr)

    data = _load_local(slug)
    if not data:
        print(json.dumps({"ok": False, "error": f"Cliente '{slug}' não encontrado."}, ensure_ascii=False))
        return
    item = data["checklist"].get(etapa_key, {}).get("items", {}).get(item_key)
    if not item:
        print(json.dumps({"ok": False,
            "error": f"Item '{item_key}' não encontrado na etapa {etapa_num}."}, ensure_ascii=False))
        return
    item["status"] = status
    item["updated_at"] = datetime.now().isoformat()
    if nota:
        item["nota"] = nota
    _save_local(slug, data)
    print(json.dumps({"ok": True, "item": item_key, "status": status,
        "progresso": calc_progress(data), "_storage": "local"}, ensure_ascii=False, indent=2))


def cmd_list(args):
    sb = _get_supabase()
    if sb:
        try:
            tasks = sb.table("onboarding_tasks").select("*")
            if not tasks:
                print(json.dumps({"clientes": [],
                    "mensagem": "Nenhum cliente em onboarding ainda.", "_storage": "supabase"},
                    ensure_ascii=False, indent=2))
                return
            by_client = defaultdict(list)
            for row in tasks:
                by_client[row["client_id"]].append(row)
            client_ids = list(by_client.keys())
            client_rows = sb.table("clients").in_("id", client_ids).select("id,name,slug")
            client_map = {c["id"]: c for c in client_rows}
            result = []
            for cid, rows in by_client.items():
                c = client_map.get(cid, {})
                client_name = c.get("name", cid)
                client_slug = c.get("slug", cid)
                data = _rows_to_checklist(rows, client_name, client_slug)
                progress = calc_progress(data)
                result.append({
                    "slug": client_slug, "nome": client_name,
                    "status": "concluido" if progress["concluido"] else "em_andamento",
                    "progresso": progress,
                })
            print(json.dumps({"clientes": result, "_storage": "supabase"}, ensure_ascii=False, indent=2))
            return
        except Exception as e:
            print(f"[WARN] Supabase indisponível ({e}), usando fallback .tmp/", file=sys.stderr)

    index = _load_index()
    if not index:
        print(json.dumps({"clientes": [],
            "mensagem": "Nenhum cliente em onboarding ainda.", "_storage": "local"},
            ensure_ascii=False, indent=2))
        return
    result = []
    for slug, meta in index.items():
        data = _load_local(slug)
        if not data:
            continue
        progress = calc_progress(data)
        result.append({
            "slug": slug, "nome": meta["nome"], "contato": meta.get("contato"),
            "iniciado_em": meta["iniciado_em"],
            "status": "concluido" if progress["concluido"] else "em_andamento",
            "progresso": progress,
        })
    print(json.dumps({"clientes": result, "_storage": "local"}, ensure_ascii=False, indent=2))


def cmd_pending(args):
    slug = args.slug
    sb = _get_supabase()
    client_id = _get_client_id(sb, slug) if sb else None

    if client_id:
        try:
            rows = sb.table("onboarding_tasks").eq("client_id", client_id).select("*")
            clients = sb.table("clients").eq("id", client_id).select("name,slug")
            client_name = clients[0]["name"] if clients else slug
            pending_items = []
            for row in rows:
                if row.get("status") == "done":
                    continue
                ref_str = (row.get("created_at") or "").replace("Z", "+00:00")
                if ref_str:
                    ref_date = datetime.fromisoformat(ref_str).replace(tzinfo=None)
                    days_pending = (datetime.now() - ref_date).days
                    if days_pending >= args.days:
                        parts = row["title"].split(":", 1)
                        etapa_key = f"etapa_{parts[0]}"
                        item_key = parts[1] if len(parts) > 1 else row["title"]
                        pending_items.append({
                            "etapa": etapa_key,
                            "etapa_nome": CHECKLIST_TEMPLATE.get(etapa_key, {}).get("nome", etapa_key),
                            "item": item_key,
                            "label": row.get("description", item_key),
                            "status": row.get("status", "pending"),
                            "dias_pendente": days_pending,
                        })
            pending_items.sort(key=lambda x: x["dias_pendente"], reverse=True)
            print(json.dumps({
                "slug": slug, "nome": client_name,
                "itens_pendentes_acima_de": args.days,
                "itens": pending_items, "_storage": "supabase",
            }, ensure_ascii=False, indent=2))
            return
        except Exception as e:
            print(f"[WARN] Supabase indisponível ({e}), usando fallback .tmp/", file=sys.stderr)

    data = _load_local(slug)
    if not data:
        print(json.dumps({"ok": False, "error": f"Cliente '{slug}' não encontrado."}, ensure_ascii=False))
        return
    pending_items = []
    for etapa_key, etapa in data["checklist"].items():
        for item_key, item in etapa["items"].items():
            if item["status"] == "done":
                continue
            ref_str = item.get("updated_at") or data.get("criado_em")
            if ref_str:
                ref_date = datetime.fromisoformat(ref_str)
                days_pending = (datetime.now() - ref_date).days
                if days_pending >= args.days:
                    pending_items.append({
                        "etapa": etapa_key, "etapa_nome": etapa["nome"],
                        "item": item_key, "label": item["label"],
                        "status": item["status"], "dias_pendente": days_pending,
                    })
    pending_items.sort(key=lambda x: x["dias_pendente"], reverse=True)
    print(json.dumps({
        "slug": slug, "nome": data["nome"], "contato": data.get("contato"),
        "itens_pendentes_acima_de": args.days,
        "itens": pending_items, "_storage": "local",
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Gerencia onboarding de clientes farmacêuticos")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("list", help="Lista clientes em onboarding")

    p_create = sub.add_parser("create", help="Cria novo cliente")
    p_create.add_argument("--name", required=True)
    p_create.add_argument("--slug", required=True)
    p_create.add_argument("--contato", default=None)

    p_get = sub.add_parser("get", help="Retorna checklist do cliente")
    p_get.add_argument("--slug", required=True)

    p_update = sub.add_parser("update", help="Atualiza status de um item")
    p_update.add_argument("--slug", required=True)
    p_update.add_argument("--etapa", required=True, type=int, choices=[1, 2, 3, 4, 5])
    p_update.add_argument("--item", required=True)
    p_update.add_argument("--status", required=True, choices=["done", "pending", "blocked"])
    p_update.add_argument("--nota", default=None)

    p_pending = sub.add_parser("pending", help="Lista itens pendentes há mais de N dias")
    p_pending.add_argument("--slug", required=True)
    p_pending.add_argument("--days", type=int, default=3)

    args = parser.parse_args()
    dispatch = {"list": cmd_list, "create": cmd_create, "get": cmd_get,
                "update": cmd_update, "pending": cmd_pending}
    if not args.cmd or args.cmd not in dispatch:
        parser.print_help()
        sys.exit(1)
    dispatch[args.cmd](args)
