"""
Registra execução de um agente em .tmp/agent_runs.jsonl.
Equivalente local da tabela agent_runs do Supabase.

Uso:
    python orchestrator/tools/log_run.py --agent orquestrador --status success --summary "Briefing postado"
    python orchestrator/tools/log_run.py --agent onboarding --status error --summary "Falha ao ler checklist"
    python orchestrator/tools/log_run.py --list              # Lista últimas 20 execuções
    python orchestrator/tools/log_run.py --list --agent onboarding  # Filtra por agente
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


def log_run(agent: str, status: str, summary: str, details: str = None) -> dict:
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

    entry = {
        "timestamp": datetime.now().isoformat(),
        "agent": agent,
        "status": status,  # success | error | warning
        "summary": summary,
    }
    if details:
        entry["details"] = details

    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    return entry


def list_runs(agent_filter: str = None, limit: int = 20) -> list:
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
    """Verifica quais agentes rodaram ontem com sucesso."""
    yesterday = (datetime.now() - timedelta(days=1)).date().isoformat()
    all_runs = list_runs(limit=200)

    result = {}
    for agent in agents:
        agent_runs = [r for r in all_runs if r.get("agent") == agent and r.get("timestamp", "").startswith(yesterday)]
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
        print(f"✅ Registrado: [{entry['timestamp']}] {entry['agent']} → {entry['status']}")

    elif args.cmd == "list" or args.list:
        runs = list_runs(agent_filter=args.agent, limit=args.limit)
        if not runs:
            print("Nenhuma execução registrada ainda.")
        else:
            for run in runs:
                icon = "✅" if run["status"] == "success" else "⚠️" if run["status"] == "warning" else "❌"
                print(f"{icon} [{run['timestamp'][:19]}] {run['agent']}: {run['summary']}")

    elif args.cmd == "check-yesterday":
        result = check_yesterday(args.agents)
        print(json.dumps(result, ensure_ascii=False, indent=2))

    else:
        parser.print_help()
        sys.exit(1)
