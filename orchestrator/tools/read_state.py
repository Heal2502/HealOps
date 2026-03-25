"""
Le o estado atual das metricas da Heal.
Fonte primaria: Supabase (queries live nas tabelas).
Fallback: .tmp/heal_state.json (se Supabase indisponivel).

Uso:
    python orchestrator/tools/read_state.py
    python orchestrator/tools/read_state.py --section vendas
    python orchestrator/tools/read_state.py --init
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE_FILE = os.path.join(ROOT_DIR, ".tmp", "heal_state.json")
ONBOARDING_INDEX = os.path.join(ROOT_DIR, ".tmp", "onboarding_index.json")

EMPTY_STATE = {
    "atualizado_em": None,
    "vendas": {"disponivel": False, "deals_ativos": None, "valor_pipeline": None, "novos_leads": None, "follow_ups_pendentes": None, "propostas_aguardando": None},
    "financeiro": {"disponivel": False, "receita_mes": None, "meta_mes": None, "faturas_pendentes_qtd": None, "faturas_pendentes_valor": None, "inadimplencia_valor": None, "inadimplencia_faturas": None},
    "produto": {"disponivel": False, "campanhas_ativas": None, "medicos_alcancados": None, "taxa_engajamento": None, "conversas_hoje": None, "medicos_onboarded_mes": None},
    "compliance": {"disponivel": False, "auditorias_24h": None, "ok_pct": None, "flags": None, "violacoes": []},
    "infra": {"disponivel": False, "servicos_ok": None, "total_servicos": None, "falhas": []},
}

_supabase = None


def _get_supabase():
    global _supabase
    if _supabase is not None:
        return _supabase
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(ROOT_DIR, ".env"))
        url = os.getenv("SUPABASE_URL")
        key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        if not url or not key or "PREENCHER" in key:
            return None
        from supabase import create_client
        _supabase = create_client(url, key)
        return _supabase
    except Exception:
        return None


def _read_vendas_supabase(sb):
    try:
        leads = sb.table("leads").select("id, status").execute().data
        proposals = sb.table("proposals").select("id, status, value_monthly").execute().data
        novos = sum(1 for l in leads if l["status"] == "new")
        contacted = sum(1 for l in leads if l["status"] in ("contacted", "proposal_sent", "negotiation"))
        prop_aguardando = sum(1 for p in proposals if p["status"] in ("sent", "negotiation"))
        valor_pipeline = sum(float(p.get("value_monthly") or 0) for p in proposals if p["status"] in ("sent", "negotiation"))
        return {"disponivel": True, "deals_ativos": contacted, "valor_pipeline": valor_pipeline, "novos_leads": novos, "follow_ups_pendentes": contacted, "propostas_aguardando": prop_aguardando}
    except Exception:
        return EMPTY_STATE["vendas"]


def _read_financeiro_supabase(sb):
    try:
        now = datetime.now()
        month_start = now.replace(day=1, hour=0, minute=0, second=0).isoformat()
        invoices = sb.table("invoices").select("id, status, value, due_date, payment_date").execute().data
        receita = sum(float(i["value"]) for i in invoices if i["status"] == "paid" and (i.get("payment_date") or "") >= month_start[:10])
        pendentes = [i for i in invoices if i["status"] == "pending"]
        inadimplentes = [i for i in invoices if i["status"] == "overdue"]
        return {"disponivel": True, "receita_mes": receita, "meta_mes": None, "faturas_pendentes_qtd": len(pendentes), "faturas_pendentes_valor": sum(float(i["value"]) for i in pendentes), "inadimplencia_valor": sum(float(i["value"]) for i in inadimplentes), "inadimplencia_faturas": len(inadimplentes)}
    except Exception:
        return EMPTY_STATE["financeiro"]


def _read_produto_supabase(sb):
    try:
        campaigns = sb.table("campaigns").select("id, status").execute().data
        ativas = sum(1 for c in campaigns if c["status"] == "active")
        doctors = sb.table("doctors").select("id").eq("status", "active").execute().data
        medicos_unicos = len(doctors)
        return {"disponivel": True, "campanhas_ativas": ativas, "medicos_alcancados": medicos_unicos, "taxa_engajamento": None, "conversas_hoje": None, "medicos_onboarded_mes": None}
    except Exception:
        return EMPTY_STATE["produto"]


def _read_compliance_supabase(sb):
    try:
        cutoff = (datetime.now() - timedelta(hours=24)).isoformat()
        audits = sb.table("compliance_audits").select("id, status").gte("audit_date", cutoff).execute().data
        total = len(audits)
        ok = sum(1 for a in audits if a["status"] == "ok")
        violations = [a for a in audits if a["status"] == "violation"]
        return {"disponivel": True, "auditorias_24h": total, "ok_pct": round(ok / total * 100) if total else 100, "flags": sum(1 for a in audits if a["status"] == "attention"), "violacoes": [{"id": v["id"]} for v in violations[:5]]}
    except Exception:
        return EMPTY_STATE["compliance"]


def _read_infra_supabase(sb):
    try:
        cutoff = (datetime.now() - timedelta(hours=24)).isoformat()
        runs = sb.table("agent_runs").select("agent_name, status").gte("started_at", cutoff).execute().data
        agents_seen = set()
        falhas = []
        for r in runs:
            agents_seen.add(r["agent_name"])
            if r["status"] == "error":
                falhas.append(r["agent_name"])
        return {"disponivel": True, "servicos_ok": len(agents_seen - set(falhas)), "total_servicos": 9, "falhas": list(set(falhas))}
    except Exception:
        return EMPTY_STATE["infra"]


def _read_onboarding_supabase(sb):
    try:
        tasks = sb.table("onboarding_tasks").select("client_id, status").execute().data
        if not tasks:
            return {"disponivel": True, "ativos": [], "total": 0}
        # Agrupar tasks por client_id
        from collections import defaultdict
        by_client = defaultdict(list)
        for t in tasks:
            by_client[t["client_id"]].append(t)
        # Buscar nomes dos clientes
        client_ids = list(by_client.keys())
        clients_data = sb.table("clients").select("id, name").in_("id", client_ids).execute().data
        name_map = {c["id"]: c["name"] for c in clients_data}
        ativos = []
        for cid, ctasks in by_client.items():
            total = len(ctasks)
            done = sum(1 for t in ctasks if t["status"] == "completed")
            nome = name_map.get(cid, cid)
            ativos.append({"slug": nome.lower().replace(" ", "-"), "nome": nome, "iniciado_em": None, "progresso": {"total_tasks": total, "completed": done, "pct": round(done / total * 100) if total else 0}})
        return {"disponivel": True, "ativos": ativos, "total": len(ativos)}
    except Exception:
        return _read_onboarding_local()


def _read_onboarding_local():
    if not os.path.exists(ONBOARDING_INDEX):
        return {"disponivel": True, "ativos": [], "total": 0}
    with open(ONBOARDING_INDEX, "r", encoding="utf-8") as f:
        index = json.load(f)
    ativos = []
    for slug, meta in index.items():
        checklist_path = os.path.join(ROOT_DIR, ".tmp", f"onboarding_{slug}.json")
        progresso = None
        if os.path.exists(checklist_path):
            with open(checklist_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            total = done = 0
            for etapa in data.get("checklist", {}).values():
                for item in etapa["items"].values():
                    total += 1
                    if item["status"] == "done":
                        done += 1
            etapas_completas = sum(1 for etapa in data.get("checklist", {}).values() if all(i["status"] == "done" for i in etapa["items"].values()))
            progresso = {"etapa_atual": etapas_completas + 1 if etapas_completas < 5 else 5, "etapas_completas": etapas_completas, "total_etapas": 5, "pct": round(done / total * 100) if total else 0}
        ativos.append({"slug": slug, "nome": meta["nome"], "iniciado_em": meta["iniciado_em"], "progresso": progresso})
    return {"disponivel": True, "ativos": ativos, "total": len(ativos)}


def read_state(section=None):
    sb = _get_supabase()
    if sb:
        state = {
            "atualizado_em": datetime.now().isoformat(),
            "fonte": "supabase",
            "vendas": _read_vendas_supabase(sb),
            "financeiro": _read_financeiro_supabase(sb),
            "produto": _read_produto_supabase(sb),
            "compliance": _read_compliance_supabase(sb),
            "infra": _read_infra_supabase(sb),
            "onboarding": _read_onboarding_supabase(sb),
        }
    else:
        if not os.path.exists(STATE_FILE):
            state = EMPTY_STATE.copy()
            state["_aviso"] = f"Supabase indisponivel e {STATE_FILE} nao encontrado. Execute --init para criar template local."
            state["fonte"] = "nenhum"
        else:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                state = json.load(f)
            state["fonte"] = "local"
        state["onboarding"] = _read_onboarding_local()
    return state if not section else state.get(section, {"disponivel": False})


def init_template():
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    template = EMPTY_STATE.copy()
    template["atualizado_em"] = datetime.now().isoformat()
    template["_instrucao"] = "Preencha os campos com os valores reais. Campos null = dado indisponivel."
    for sn in ["vendas", "financeiro", "produto", "compliance", "infra"]:
        template[sn]["disponivel"] = False
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(template, f, ensure_ascii=False, indent=2)
    print(f"Template criado em {STATE_FILE}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Le metricas do estado da Heal")
    parser.add_argument("--section", choices=["vendas", "financeiro", "produto", "compliance", "infra", "onboarding"])
    parser.add_argument("--init", action="store_true", help="Cria o template .tmp/heal_state.json")
    args = parser.parse_args()
    if args.init:
        init_template()
        sys.exit(0)
    result = read_state(args.section)
    print(json.dumps(result, ensure_ascii=False, indent=2))
