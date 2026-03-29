"""
Gerencia o checklist de onboarding de clientes farmacêuticos.
Estado persistido em .tmp/onboarding_{client_slug}.json

Comandos:
    python agents/onboarding/tools/manage_checklist.py list
        → Lista todos os clientes com onboarding em andamento

    python agents/onboarding/tools/manage_checklist.py create --name "Farmácia X" --slug farmacia-x --contato "joao@farmaciax.com"
        → Cria novo cliente e inicia checklist

    python agents/onboarding/tools/manage_checklist.py get --slug farmacia-x
        → Retorna checklist completo do cliente com status de cada item

    python agents/onboarding/tools/manage_checklist.py update --slug farmacia-x --etapa 1 --item "contrato_assinado" --status done
        → Marca item como concluído (status: done | pending | blocked)

    python agents/onboarding/tools/manage_checklist.py pending --slug farmacia-x --days 3
        → Lista itens pendentes há mais de N dias
"""

import sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')


import argparse
import json
import os
import sys
from datetime import datetime, timedelta

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TMP_DIR = os.path.join(ROOT_DIR, ".tmp")
INDEX_FILE = os.path.join(TMP_DIR, "onboarding_index.json")


CHECKLIST_TEMPLATE = {
    "etapa_1": {
        "nome": "Contrato e Dados",
        "items": {
            "contrato_assinado": {"label": "Contrato assinado", "status": "pending", "updated_at": None},
            "dados_empresa": {"label": "Dados da empresa cadastrados (CNPJ, contato principal)", "status": "pending", "updated_at": None},
            "faturamento_asaas": {"label": "Configuração de faturamento no Asaas", "status": "pending", "updated_at": None},
        }
    },
    "etapa_2": {
        "nome": "Materiais Técnicos",
        "items": {
            "bulas_pdf": {"label": "Bulas dos medicamentos (PDF)", "status": "pending", "updated_at": None},
            "estudos_clinicos": {"label": "Estudos clínicos relevantes (PDF)", "status": "pending", "updated_at": None},
            "materiais_promocionais": {"label": "Materiais promocionais aprovados", "status": "pending", "updated_at": None},
            "guia_marca": {"label": "Guia de marca e tom de voz", "status": "pending", "updated_at": None},
        }
    },
    "etapa_3": {
        "nome": "Configuração de Campanha",
        "items": {
            "base_medicos": {"label": "Base de médicos (CSV: nome, CRM, especialidade, telefone)", "status": "pending", "updated_at": None},
            "cadencia": {"label": "Definição de cadência (3/5/10 touchpoints)", "status": "pending", "updated_at": None},
            "mensagens_aprovadas": {"label": "Mensagens iniciais aprovadas pelo regulatório do cliente", "status": "pending", "updated_at": None},
        }
    },
    "etapa_4": {
        "nome": "Compliance",
        "items": {
            "checklist_interfarma": {"label": "Checklist Interfarma revisado e aceito", "status": "pending", "updated_at": None},
            "politica_optout": {"label": "Política de opt-out definida", "status": "pending", "updated_at": None},
            "farmacovigilancia": {"label": "Responsável por farmacovigilância designado", "status": "pending", "updated_at": None},
            "lgpd_aprovado": {"label": "Termos de consentimento LGPD aprovados", "status": "pending", "updated_at": None},
        }
    },
    "etapa_5": {
        "nome": "Go-Live",
        "items": {
            "teste_piloto": {"label": "Teste com médico piloto (sandbox)", "status": "pending", "updated_at": None},
            "aprovacao_final": {"label": "Aprovação final do cliente", "status": "pending", "updated_at": None},
            "campanha_ativada": {"label": "Ativação da campanha", "status": "pending", "updated_at": None},
        }
    }
}


def checklist_path(slug: str) -> str:
    return os.path.join(TMP_DIR, f"onboarding_{slug}.json")


def load_index() -> dict:
    if not os.path.exists(INDEX_FILE):
        return {}
    with open(INDEX_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_index(index: dict):
    with open(INDEX_FILE, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)


def load_checklist(slug: str) -> dict:
    path = checklist_path(slug)
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_checklist(slug: str, data: dict):
    os.makedirs(TMP_DIR, exist_ok=True)
    with open(checklist_path(slug), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def calc_progress(checklist: dict) -> dict:
    total = 0
    done = 0
    for etapa_key, etapa in checklist["checklist"].items():
        for item_key, item in etapa["items"].items():
            total += 1
            if item["status"] == "done":
                done += 1
    etapas_completas = sum(
        1 for etapa in checklist["checklist"].values()
        if all(i["status"] == "done" for i in etapa["items"].values())
    )
    return {
        "itens_completos": done,
        "total_itens": total,
        "pct": round(done / total * 100) if total else 0,
        "etapas_completas": etapas_completas,
        "total_etapas": len(checklist["checklist"]),
        "concluido": done == total,
    }


def cmd_list(args):
    index = load_index()
    if not index:
        print(json.dumps({"clientes": [], "mensagem": "Nenhum cliente em onboarding ainda."}, ensure_ascii=False, indent=2))
        return

    result = []
    for slug, meta in index.items():
        data = load_checklist(slug)
        if not data:
            continue
        progress = calc_progress(data)
        result.append({
            "slug": slug,
            "nome": meta["nome"],
            "contato": meta.get("contato"),
            "iniciado_em": meta["iniciado_em"],
            "status": "concluido" if progress["concluido"] else "em_andamento",
            "progresso": progress,
        })

    print(json.dumps({"clientes": result}, ensure_ascii=False, indent=2))


def cmd_create(args):
    import copy
    slug = args.slug
    if load_checklist(slug):
        print(json.dumps({"ok": False, "error": f"Cliente '{slug}' já existe."}, ensure_ascii=False))
        return

    os.makedirs(TMP_DIR, exist_ok=True)
    now = datetime.now().isoformat()
    data = {
        "slug": slug,
        "nome": args.name,
        "contato": args.contato,
        "criado_em": now,
        "checklist": copy.deepcopy(CHECKLIST_TEMPLATE),
    }
    save_checklist(slug, data)

    index = load_index()
    index[slug] = {"nome": args.name, "contato": args.contato, "iniciado_em": now}
    save_index(index)

    print(json.dumps({"ok": True, "slug": slug, "mensagem": f"Cliente '{args.name}' criado com sucesso."}, ensure_ascii=False, indent=2))


def cmd_get(args):
    data = load_checklist(args.slug)
    if not data:
        print(json.dumps({"ok": False, "error": f"Cliente '{args.slug}' não encontrado."}, ensure_ascii=False))
        return

    data["progresso"] = calc_progress(data)
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_update(args):
    data = load_checklist(args.slug)
    if not data:
        print(json.dumps({"ok": False, "error": f"Cliente '{args.slug}' não encontrado."}, ensure_ascii=False))
        return

    etapa_key = f"etapa_{args.etapa}"
    etapa = data["checklist"].get(etapa_key)
    if not etapa:
        print(json.dumps({"ok": False, "error": f"Etapa {args.etapa} não existe."}, ensure_ascii=False))
        return

    item = etapa["items"].get(args.item)
    if not item:
        valid = list(etapa["items"].keys())
        print(json.dumps({"ok": False, "error": f"Item '{args.item}' não encontrado na etapa {args.etapa}. Válidos: {valid}"}, ensure_ascii=False))
        return

    item["status"] = args.status
    item["updated_at"] = datetime.now().isoformat()
    if args.nota:
        item["nota"] = args.nota

    save_checklist(args.slug, data)
    progress = calc_progress(data)
    print(json.dumps({"ok": True, "item": args.item, "status": args.status, "progresso": progress}, ensure_ascii=False, indent=2))


def cmd_pending(args):
    data = load_checklist(args.slug)
    if not data:
        print(json.dumps({"ok": False, "error": f"Cliente '{args.slug}' não encontrado."}, ensure_ascii=False))
        return

    cutoff = datetime.now() - timedelta(days=args.days)
    pending_items = []

    for etapa_key, etapa in data["checklist"].items():
        for item_key, item in etapa["items"].items():
            if item["status"] == "done":
                continue

            last_update = item.get("updated_at")
            created = data.get("criado_em")
            reference_date_str = last_update or created
            if reference_date_str:
                ref_date = datetime.fromisoformat(reference_date_str)
                days_pending = (datetime.now() - ref_date).days
                if days_pending >= args.days:
                    pending_items.append({
                        "etapa": etapa_key,
                        "etapa_nome": etapa["nome"],
                        "item": item_key,
                        "label": item["label"],
                        "status": item["status"],
                        "dias_pendente": days_pending,
                    })

    pending_items.sort(key=lambda x: x["dias_pendente"], reverse=True)
    print(json.dumps({
        "slug": args.slug,
        "nome": data["nome"],
        "contato": data.get("contato"),
        "itens_pendentes_acima_de": args.days,
        "itens": pending_items,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Gerencia onboarding de clientes farmacêuticos")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("list", help="Lista clientes em onboarding")

    p_create = sub.add_parser("create", help="Cria novo cliente")
    p_create.add_argument("--name", required=True, help="Nome do cliente")
    p_create.add_argument("--slug", required=True, help="Slug único (ex: farmacia-x)")
    p_create.add_argument("--contato", default=None, help="Email do contato principal")

    p_get = sub.add_parser("get", help="Retorna checklist do cliente")
    p_get.add_argument("--slug", required=True)

    p_update = sub.add_parser("update", help="Atualiza status de um item")
    p_update.add_argument("--slug", required=True)
    p_update.add_argument("--etapa", required=True, type=int, choices=[1, 2, 3, 4, 5])
    p_update.add_argument("--item", required=True, help="Chave do item (ex: contrato_assinado)")
    p_update.add_argument("--status", required=True, choices=["done", "pending", "blocked"])
    p_update.add_argument("--nota", default=None, help="Observação opcional")

    p_pending = sub.add_parser("pending", help="Lista itens pendentes há mais de N dias")
    p_pending.add_argument("--slug", required=True)
    p_pending.add_argument("--days", type=int, default=3)

    args = parser.parse_args()

    dispatch = {
        "list": cmd_list,
        "create": cmd_create,
        "get": cmd_get,
        "update": cmd_update,
        "pending": cmd_pending,
    }

    if not args.cmd or args.cmd not in dispatch:
        parser.print_help()
        sys.exit(1)

    dispatch[args.cmd](args)
