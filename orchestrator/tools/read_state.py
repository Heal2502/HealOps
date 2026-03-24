"""
Lê o estado atual das métricas da Heal a partir de .tmp/heal_state.json.

Uso:
    python orchestrator/tools/read_state.py
    python orchestrator/tools/read_state.py --section vendas

Retorna JSON com as métricas disponíveis. Campos ausentes aparecem como null
com "disponivel: false" para que o orquestrador escreva "Dado indisponível"
em vez de inventar valores.
"""

import argparse
import json
import os
import sys
from datetime import datetime

# Resolve .tmp/ relativo à raiz do projeto (2 níveis acima de orchestrator/tools/)
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE_FILE = os.path.join(ROOT_DIR, ".tmp", "heal_state.json")
ONBOARDING_INDEX = os.path.join(ROOT_DIR, ".tmp", "onboarding_index.json")

EMPTY_STATE = {
    "atualizado_em": None,
    "vendas": {
        "disponivel": False,
        "deals_ativos": None,
        "valor_pipeline": None,
        "novos_leads": None,
        "follow_ups_pendentes": None,
        "propostas_aguardando": None,
    },
    "financeiro": {
        "disponivel": False,
        "receita_mes": None,
        "meta_mes": None,
        "faturas_pendentes_qtd": None,
        "faturas_pendentes_valor": None,
        "inadimplencia_valor": None,
        "inadimplencia_faturas": None,
    },
    "produto": {
        "disponivel": False,
        "campanhas_ativas": None,
        "medicos_alcancados": None,
        "taxa_engajamento": None,
        "conversas_hoje": None,
        "medicos_onboarded_mes": None,
    },
    "compliance": {
        "disponivel": False,
        "auditorias_24h": None,
        "ok_pct": None,
        "flags": None,
        "violacoes": [],
    },
    "infra": {
        "disponivel": False,
        "servicos_ok": None,
        "total_servicos": None,
        "falhas": [],
    },
}


def read_onboarding() -> dict:
    """Lê onboardings ativos diretamente do index + checklists. Sempre disponível."""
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
            etapas_completas = sum(
                1 for etapa in data.get("checklist", {}).values()
                if all(i["status"] == "done" for i in etapa["items"].values())
            )
            progresso = {
                "etapa_atual": etapas_completas + 1 if etapas_completas < 5 else 5,
                "etapas_completas": etapas_completas,
                "total_etapas": 5,
                "pct": round(done / total * 100) if total else 0,
            }

        ativos.append({
            "slug": slug,
            "nome": meta["nome"],
            "iniciado_em": meta["iniciado_em"],
            "progresso": progresso,
        })

    return {"disponivel": True, "ativos": ativos, "total": len(ativos)}


def read_state(section: str = None) -> dict:
    if not os.path.exists(STATE_FILE):
        state = EMPTY_STATE.copy()
        state["_aviso"] = f"Arquivo {STATE_FILE} não encontrado. Execute 'python orchestrator/tools/read_state.py --init' para criar o template."
    else:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            state = json.load(f)

    # Onboarding é sempre lido dinamicamente do index, nunca do heal_state.json
    state["onboarding"] = read_onboarding()

    return state if not section else state.get(section, {"disponivel": False})


def init_template():
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    template = EMPTY_STATE.copy()
    template["atualizado_em"] = datetime.now().isoformat()
    template["_instrucao"] = "Preencha os campos com os valores reais. Campos null = dado indisponível."

    # Marcar como disponível no template para servir de guia
    for section in ["vendas", "financeiro", "produto", "compliance", "infra"]:
        template[section]["disponivel"] = False

    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(template, f, ensure_ascii=False, indent=2)

    print(f"✅ Template criado em {STATE_FILE}")
    print("   Edite o arquivo e defina 'disponivel: true' nas seções que você preencher.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Lê métricas do estado da Heal")
    parser.add_argument("--section", choices=["vendas", "financeiro", "produto", "compliance", "infra", "onboarding"],
                        help="Retorna apenas esta seção")
    parser.add_argument("--init", action="store_true", help="Cria o template .tmp/heal_state.json")
    args = parser.parse_args()

    if args.init:
        init_template()
        sys.exit(0)

    result = read_state(args.section)
    print(json.dumps(result, ensure_ascii=False, indent=2))
