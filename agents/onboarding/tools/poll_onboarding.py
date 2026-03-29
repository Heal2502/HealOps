"""
Polling do agente Onboarding na Edge Function trigger-onboarding.

Uso:
    python agents/onboarding/tools/poll_onboarding.py

O que faz:
    1. GET /trigger-onboarding -> busca próximo agent_command run_onboarding pendente
    2. Cria estrutura de pastas em .tmp/onboarding_{slug}/
    3. Baixa os arquivos do Supabase Storage para received/
    4. Roda validate_materials.py -> verifica se todos os materiais chegaram
    5. Se válido: roda populate_templates.py -> gera os 7 templates com Claude
    6. POST /trigger-onboarding -> reporta completed ou failed
    7. Posta status no Discord #produto

Variáveis de ambiente necessárias (.env):
    SUPABASE_URL
    AGENT_API_KEY  (ou SUPABASE_SERVICE_ROLE_KEY como fallback)
    ANTHROPIC_API_KEY
"""

import sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')


import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), ".env"))

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TMP_DIR = os.path.join(ROOT_DIR, ".tmp")

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SERVICE_KEY = os.environ.get("AGENT_API_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
STORAGE_BUCKET = "materials"


# ─────────────────────────────────────────────────────────────
# Edge Function calls
# ─────────────────────────────────────────────────────────────

def poll_next_command() -> dict | None:
    """Busca o próximo comando run_onboarding pendente. Retorna o command dict ou None."""
    if not SUPABASE_URL or not SERVICE_KEY:
        print(json.dumps({"ok": False, "error": "SUPABASE_URL ou SUPABASE_SERVICE_ROLE_KEY não configurados"}))
        sys.exit(1)

    r = requests.get(
        f"{SUPABASE_URL}/functions/v1/trigger-onboarding",
        headers={"Authorization": f"Bearer {SERVICE_KEY}"},
        timeout=30,
    )
    r.raise_for_status()
    data = r.json()
    return data.get("command")  # None se não houver pendentes


def report_completion(command_id: str, status: str, result: dict = None, error_message: str = None):
    """Reporta completed ou failed para a Edge Function."""
    payload = {
        "command_id": command_id,
        "status": status,
        "result": result,
        "error_message": error_message,
    }
    r = requests.post(
        f"{SUPABASE_URL}/functions/v1/trigger-onboarding",
        headers={
            "Authorization": f"Bearer {SERVICE_KEY}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=30,
    )
    r.raise_for_status()
    return r.json()


# ─────────────────────────────────────────────────────────────
# Storage download
# ─────────────────────────────────────────────────────────────

def download_file_from_storage(storage_path: str, dest_path: str) -> bool:
    """
    Baixa um arquivo do Supabase Storage usando service role.
    storage_path: URL publica completa, path relativo com bucket, ou sem bucket.
    """
    # Normalizar: extrair object_path de URL publica completa
    public_marker = f"/object/public/{STORAGE_BUCKET}/"
    authenticated_marker = f"/object/{STORAGE_BUCKET}/"
    if public_marker in storage_path:
        object_path = storage_path.split(public_marker, 1)[1]
    elif authenticated_marker in storage_path:
        object_path = storage_path.split(authenticated_marker, 1)[1]
    else:
        prefix = f"{STORAGE_BUCKET}/"
        if storage_path.startswith(prefix):
            object_path = storage_path[len(prefix):]
        else:
            object_path = storage_path

    # Tentar via supabase-py primeiro
    try:
        from supabase import create_client
        sb = create_client(SUPABASE_URL, SERVICE_KEY)
        data = sb.storage.from_(STORAGE_BUCKET).download(object_path)
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)
        with open(dest_path, "wb") as f:
            f.write(data)
        return True
    except ImportError:
        pass
    except Exception as e:
        print(f"  [supabase-py falhou para {object_path}: {e}] — tentando HTTP direto")

    # Fallback: HTTP direto com service role
    url = f"{SUPABASE_URL}/storage/v1/object/{STORAGE_BUCKET}/{object_path}"
    r = requests.get(
        url,
        headers={"Authorization": f"Bearer {SERVICE_KEY}"},
        timeout=60,
    )
    if r.status_code == 200:
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)
        with open(dest_path, "wb") as f:
            f.write(r.content)
        return True

    print(f"  ERRO ao baixar {object_path}: HTTP {r.status_code} — {r.text[:200]}")
    return False


# ─────────────────────────────────────────────────────────────
# Subprocess helpers
# ─────────────────────────────────────────────────────────────

def run_tool(args: list[str]) -> tuple[int, str]:
    """Roda um script Python e retorna (returncode, stdout+stderr combinados)."""
    result = subprocess.run(
        [sys.executable] + args,
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    output = (result.stdout or "") + (result.stderr or "")
    return result.returncode, output


def discord_post(channel: str, message: str):
    subprocess.run(
        [sys.executable, os.path.join(ROOT_DIR, "tools", "discord_webhook.py"),
         "--channel", channel, "--message", message],
        cwd=ROOT_DIR,
        capture_output=True,
    )


def log_run(status: str, summary: str):
    subprocess.run(
        [sys.executable, os.path.join(ROOT_DIR, "orchestrator", "tools", "log_run.py"),
         "log", "--agent", "onboarding", "--status", status, "--summary", summary],
        cwd=ROOT_DIR,
        capture_output=True,
    )


# ─────────────────────────────────────────────────────────────
# Fluxo principal
# ─────────────────────────────────────────────────────────────

def process_command(command: dict) -> dict:
    """
    Processa um comando run_onboarding. Retorna { ok, slug, result } ou lança exceção.
    """
    cmd_id = command["id"]
    payload = command.get("payload", {})
    slug = payload.get("slug") or command.get("client_id", "unknown")[:8]
    company_name = payload.get("company_name", slug)
    file_urls: dict[str, str] = payload.get("file_urls") or payload.get("files", {})
    client_id = command.get("client_id", "")

    print(f"\n[Onboarding Poll] Processando: {company_name} ({slug})")
    print(f"  command_id: {cmd_id}")
    print(f"  arquivos no payload: {list(file_urls.keys())}")

    # 1. Criar estrutura de pastas
    onboarding_dir = os.path.join(TMP_DIR, f"onboarding_{slug}")
    received_dir = os.path.join(onboarding_dir, "received")
    filled_dir = os.path.join(onboarding_dir, "filled")
    templates_blank_dir = os.path.join(onboarding_dir, "templates_blank")

    for d in [received_dir, filled_dir, templates_blank_dir]:
        os.makedirs(d, exist_ok=True)

    # Copiar templates genéricos como referência
    generic_templates_dir = os.path.join(ROOT_DIR, "agents", "onboarding", "templates")
    for fname in os.listdir(generic_templates_dir):
        src = os.path.join(generic_templates_dir, fname)
        dst = os.path.join(templates_blank_dir, fname)
        if not os.path.exists(dst):
            shutil.copy2(src, dst)

    # Criar/atualizar checklist
    run_tool([
        "agents/onboarding/tools/manage_checklist.py", "create",
        "--name", company_name,
        "--slug", slug,
        "--contato", f"via_dashboard_{client_id[:8]}",
    ])

    # 2. Baixar arquivos do Storage para received/
    print(f"[2] Baixando {len(file_urls)} arquivos do Storage...")
    download_errors = []

    for prefix, storage_path in file_urls.items():
        # Determinar nome do arquivo de destino
        ext = os.path.splitext(storage_path)[1] or ""
        dest_name = f"{prefix}{ext}"
        dest_path = os.path.join(received_dir, dest_name)

        print(f"  -> {storage_path} -> received/{dest_name}")
        ok = download_file_from_storage(storage_path, dest_path)
        if not ok:
            download_errors.append(f"Falha ao baixar: {prefix} ({storage_path})")

    if download_errors:
        raise RuntimeError(
            f"Erro no download de {len(download_errors)} arquivo(s):\n"
            + "\n".join(download_errors)
        )

    # 3. Validar materiais
    print("[3] Validando materiais...")
    rc, output = run_tool(["agents/onboarding/tools/validate_materials.py", "--slug", slug])

    try:
        json_start = output.find("{")
        json_end = output.rfind("}") + 1
        if json_start == -1 or json_end == 0:
            raise ValueError("JSON nao encontrado")
        validation = json.loads(output[json_start:json_end])
    except Exception:
        validation = {"ok": False, "missing": ["Falha ao parsear validate_materials.py"]}

    if not validation.get("ok"):
        missing = validation.get("missing", [])
        csv_errors = validation.get("csv_errors", [])
        # medicos.csv é opcional neste estágio — pode chegar depois
        non_csv_missing = [m for m in missing if "medicos" not in m]
        if non_csv_missing or csv_errors:
            all_errors = non_csv_missing + csv_errors
            raise RuntimeError(
                f"Materiais incompletos ou com erros:\n" + "\n".join(f"  - {e}" for e in all_errors[:10])
            )
        if missing:
            print(f"  AVISO: {missing} ausente(s) — será adicionado depois")

    print(f"  OK Todos os materiais presentes")

    # 4. Popular templates com Claude
    print("[4] Gerando templates com Claude (populate_templates.py)...")
    rc, output = run_tool(["agents/onboarding/tools/populate_templates.py", "--slug", slug])

    if rc != 0:
        raise RuntimeError(f"populate_templates.py falhou (rc={rc}):\n{output[-500:]}")

    # Contar templates gerados
    templates_count = len([
        f for f in os.listdir(filled_dir)
        if f.endswith(".md") and f[0].isdigit()
    ])

    print(f"  OK {templates_count} templates gerados em filled/")

    return {
        "templates_filled": templates_count,
        "files_downloaded": len(file_urls),
        "validation": validation,
        "next_step": f"Revisar .tmp/onboarding_{slug}/filled/ e aprovar para setup no Supabase",
    }


# ─────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Polling de onboarding via Edge Function")
    parser.add_argument("--dry-run", action="store_true", help="Não baixa arquivos nem processa — apenas mostra o comando pendente")
    args = parser.parse_args()

    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Polling trigger-onboarding...")

    command = poll_next_command()

    if not command:
        print("  Nenhum comando run_onboarding pendente. Encerrando.")
        log_run("success", "Poll onboarding: sem comandos pendentes")
        return

    cmd_id = command["id"]
    payload = command.get("payload", {})
    slug = payload.get("slug", "unknown")
    company_name = payload.get("company_name", slug)
    client_info = command.get("clients", {}) or {}

    print(f"  Comando encontrado: {cmd_id}")
    print(f"  Cliente: {client_info.get('name') or company_name} ({slug})")
    print(f"  Arquivos: {list(payload.get('file_urls', {}).keys())}")

    if args.dry_run:
        print("\n[DRY-RUN] Comando disponível mas não processado.")
        print(json.dumps(command, indent=2, ensure_ascii=False))
        return

    try:
        result = process_command(command)

        report_completion(cmd_id, "completed", result=result)

        discord_post(
            "produto",
            f" **Templates gerados: {company_name}**\n"
            f"{result['templates_filled']} templates prontos em `.tmp/onboarding_{slug}/filled/`\n"
            f"Revisar e aprovar -> acionar Cenário C para setup no Supabase.",
        )
        log_run("success", f"Onboarding processado via dashboard: {company_name} ({slug})")

        print(f"\nOK Concluído: {company_name}")
        print(json.dumps(result, indent=2, ensure_ascii=False))

    except Exception as e:
        error_msg = str(e)
        print(f"\nERRO Erro: {error_msg}")

        try:
            report_completion(cmd_id, "failed", error_message=error_msg)
        except Exception as report_err:
            print(f"  ERRO ao reportar falha: {report_err}")

        discord_post(
            "duvidas",
            f"[ERRO] **Erro no onboarding via dashboard: {company_name}**\n"
            f"command_id: `{cmd_id}`\n"
            f"Erro: {error_msg[:400]}\n"
            f"Verificar `.tmp/onboarding_{slug}/` para diagnóstico.",
        )
        log_run("error", f"Erro onboarding dashboard: {company_name} ({slug}): {error_msg[:200]}")
        sys.exit(1)


if __name__ == "__main__":
    main()
