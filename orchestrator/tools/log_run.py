"""
Registra execução de um agente.
Escrita primária: Supabase (tabela agent_runs).
Fallback: .tmp/agent_runs.jsonl (se Supabase indisponível).

Uso:
    python orchestrator/tools/log_run.py log --agent orquestrador --status success --summary "Briefing postado"
    python orchestrator/tools/log_run.py log --agent onboarding --status error --summary "Falha ao ler checklist"
    python orchestrator/tools/log_run.py list              # Lista últimas 20 execuções
    python orchestrator/tools/log_run.py list --agent onboarding  # Filtra por agente
    python orchestrator/tools/log_run.py check-yesterday   # Verifica agentes nas últimas 24h
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOG_FILE = os.path.join(ROOT_DIR, ".tmp", "agent_runs.jsonl")

# --- Supabase client (lazy init) ---

_supabase = None


def _get_supabase():
    global _supabase
    if _supabase is not None:
        return _supabase
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(ROOT_DIR, ".env"))
        url = os.getenv("SUPABASE_URL")
        key = os.getenv("AGENT_API_KEY") or os.getenv("SUPABASE_ANON_KEY")
        if not url or not key or "PREENCHER" in key:
            return None
        from supabase import create_client
        _supabase = create_client(url, key)
        return _supabase
    except Exception:
        return None


def _log_local(entry: dict):
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def log_run(agent: str, status: str, summary: str, details: str = None) -> dict:
    now = datetime.now().isoformat()
    entry = {
        "timestamp": now,
        "agent": agent,
        "status": status,
        "summary": summary,
    }
    if details:
        entry["details"] = details

    sb = _get_supabase()
    if sb:
        try:
            row = {
                "agent_name": agent,
                "action": summary,
                "status": status,
                "started_at": now,
                "completed_at": now,
            }
            if details:
                try:
                    row["details"] = json.loads(details) if isinstance(details, str) else details
                except (json.JSONDecodeError, TypeError):
                    row["details"] = {"raw": details}
            sb.table("agent_runs").insert(row).execute()
            entry["_storage"] = "supabase"
        except Exception as e:
            entry["_storage"] = f"supabase_error: {e}"
            _log_local(entry)
    else:
        _log_local(entry)
        entry["_storage"] = "local"

    return entry


def list_runs(agent_filter: str = None, limit: int = 20) -> list:
    sb = _get_supabase()
    if sb:
        try:
            q = sb.table("agent_runs").select("*").order("started_at", desc=True).limit(limit)
            if agent_filter:
                q = q.eq("agent_name", agent_filter)
            rows = q.execute().data
            return [{
                "timestamp": r.get("started_at") or r.get("created_at"),
                "agent": r["agent_name"],
                "status": r["status"],
                "summary": r["action"],
                "details": r.get("details"),
            } for r in reversed(rows)]
        except Exception:
            pass

    # Fallback: local file
    if not os.path.exists(LOG_FILE):
        return []

    with open(LOG_FILE, "r", encoding="utf-8") as f:
        lines = f.readlines()

    runs = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
            if agent_filter and entry.get("agent") != agent_filter:
                continue
            runs.append(entry)
        except json.JSONDecodeError:
            continue

    return runs[-limit:]


def check_yesterday(agents: list) -> dict:
    """Verifica quais agentes rodaram nas últimas 24h com sucesso."""
    cutoff = (datetime.now() - timedelta(hours=24)).isoformat()
    all_runs = list_runs(limit=200)

    result = {}
    for agent in agents:
        agent_runs = [r for r in all_runs if r.get("agent") == agent and r.get("timestamp", "") >= cutoff]
        if not agent_runs:
            result[agent] = {"rodou": False, "status": None}
        else:
            last = agent_runs[-1]
            result[agent] = {"rodou": True, "status": last["status"], "summary": last.get("summary")}

    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Log de execuções de agentes")
    subparsers = parser.add_subparsers(dest="cmd")

    # Subcomando: registrar run
    log_parser = subparsers.add_parser("log", help="Registra execução")
    log_parser.add_argument("--agent", required=True)
    log_parser.add_argument("--status", required=True, choices=["success", "error", "warning"])
    log_parser.add_argument("--summary", required=True)
    log_parser.add_argument("--details", default=None)

    # Subcomando: listar
    list_parser = subparsers.add_parser("list", help="Lista execuções recentes")
    list_parser.add_argument("--agent", default=None)
    list_parser.add_argument("--limit", type=int, default=20)

    # Subcomando: checar ontem
    check_parser = subparsers.add_parser("check-yesterday", help="Verifica agentes que rodaram ontem")
    check_parser.add_argument("--agents", nargs="+", default=["orquestrador", "onboarding", "vendas", "financeiro", "compliance"])

    # Compatibilidade com flags diretas (uso legacy)
    parser.add_argument("--agent", default=None)
    parser.add_argument("--status", default=None, choices=["success", "error", "warning"])
    parser.add_argument("--summary", default=None)
    parser.add_argument("--details", default=None)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--limit", type=int, default=20)

    args = parser.parse_args()

    if args.cmd == "log" or (args.agent and args.status and args.summary):
        agent = args.agent
        status = args.status
        summary = args.summary
        details = getattr(args, "details", None)
        entry = log_run(agent, status, summary, details)
        storage = entry.get("_storage", "unknown")
        print(f"Registrado ({storage}): [{entry['timestamp']}] {entry['agent']} -> {entry['status']}")

    elif args.cmd == "list" or args.list:
        runs = list_runs(agent_filter=args.agent, limit=args.limit)
        if not runs:
            print("Nenhuma execução registrada ainda.")
        else:
            for run in runs:
                icon = "ok" if run["status"] == "success" else "WARN" if run["status"] == "warning" else "ERR"
                print(f"[{icon}] [{run['timestamp'][:19]}] {run['agent']}: {run['summary']}")

    elif args.cmd == "check-yesterday":
        result = check_yesterday(args.agents)
        print(json.dumps(result, ensure_ascii=False, indent=2))

    else:
        parser.print_help()
        sys.exit(1)
