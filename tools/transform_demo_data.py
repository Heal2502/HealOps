import sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

# =============================================================
# transform_demo_data.py
#
# Transforma CSVs exportados (em .tmp/export/) no schema da Heal
# e gera .tmp/demo_import.sql pronto para rodar no Supabase.
#
# CSVs esperados (todos opcionais — aviso se ausente):
#   cadencias.csv    colunas: nome, status, data_inicio, data_fim
#   prescritores.csv colunas: id, nome, crm, especialidade, cidade,
#                             estado, telefone, categoria, cadencia_nome
#   envios.csv       colunas: id, prescritor_id, cadencia_nome, mensagem,
#                             enviado_em, status, entregue_em, lido_em, respondido_em
#   log_envios.csv   colunas: prescritor_id, cadencia_nome, mensagem, recebido_em
#   chat_espelho.csv colunas: telefone, cadencia_nome, mensagem, recebido_em
#   materiais.csv    colunas: titulo, tipo, arquivo
#
# Compliance logs e onboarding tasks sao sempre gerados sinteticamente.
#
# Saida: .tmp/demo_import.sql
# Supabase destino: bkurrkovgfxrozfhtpfy
# client_id fixo: a0000000-0000-0000-0000-000000000001
# Setup cliente: ver .tmp/DEMO_SETUP.sql
# =============================================================

import csv, uuid, random, re
from datetime import datetime, timedelta, timezone
from pathlib import Path

random.seed(42)  # saida reproducivel

NAMESPACE  = uuid.UUID("12345678-1234-5678-1234-567812345678")
CLIENT_ID  = "a0000000-0000-0000-0000-000000000001"
EXPORT_DIR = Path(__file__).parent.parent / ".tmp" / "export"
OUTPUT_FILE= Path(__file__).parent.parent / ".tmp" / "demo_import.sql"
NOW        = datetime.now(timezone.utc)

# --------------- helpers ---------------

def make_uuid(s): return str(uuid.uuid5(NAMESPACE, str(s)))

def esc(v):
    if v is None or str(v).strip() == "": return "NULL"
    return chr(39) + str(v).replace(chr(39), chr(39)+chr(39)) + chr(39)

def esc_bool(v): return "true" if v else "false"

def load_csv(fn):
    p = EXPORT_DIR / fn
    if not p.exists():
        print(f"  [AVISO] {p} nao encontrado -- pulando.")
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))

def parse_ts(v):
    if not v or str(v).strip() == "": return None
    for fmt in (
        "%Y-%m-%d %H:%M:%S%z", "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%d %H:%M:%S",   "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S.%f%z",
    ):
        try:
            dt = datetime.strptime(v.strip(), fmt)
            if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            pass
    return None

def ts_sql(dt): return "NULL" if dt is None else f"{chr(39)}{dt.isoformat()}{chr(39)}"

def nphone(p):
    if not p: return None
    d = re.sub(r"\D", "", str(p))
    if len(d) == 13 and d.startswith("55"): d = d[2:]
    return d or None

# --------------- passo 1: carregar CSVs ---------------

print("Carregando CSVs...")
cr   = load_csv("cadencias.csv")
pr   = load_csv("prescritores.csv")
exr  = load_csv("envios.csv")
lr   = load_csv("log_envios.csv")
chr_ = load_csv("chat_espelho.csv")
mr   = load_csv("materiais.csv")

# --------------- passo 2: campanhas ---------------

print(f"Processando campanhas ({len(cr)} linhas)...")
cbn = {}           # nome -> campaign_uuid
campaigns_sql = []

for row in cr:
    nome = row.get("nome", "").strip()
    if not nome:
        continue
    cid     = make_uuid(f"campaign:{nome}")
    cbn[nome] = cid
    status     = row.get("status", "active") or "active"
    started_at = ts_sql(parse_ts(row.get("data_inicio", "")))
    ended_at   = ts_sql(parse_ts(row.get("data_fim", "")))
    campaigns_sql.append(
        f"INSERT INTO campaigns (id,client_id,name,status,started_at,ended_at,created_at,updated_at) "
        f"VALUES ({esc(cid)},{esc(CLIENT_ID)},{esc(nome)},{esc(status)},"
        f"{started_at},{ended_at},now(),now()) ON CONFLICT (id) DO NOTHING;"
    )

# --------------- passo 3: medicos ---------------

print(f"Processando medicos ({len(pr)} linhas)...")
pid = {}   # source_id -> doctor_uuid
ptd = {}   # telefone normalizado -> doctor_uuid
doctors_sql = []

for row in pr:
    src_id = (row.get("id") or row.get("crm") or row.get("nome") or "").strip()
    if not src_id:
        continue
    did = make_uuid(f"doctor:{src_id}")
    pid[src_id] = did

    phone = nphone(row.get("telefone", ""))
    if phone:
        ptd[phone] = did

    camp_nome = row.get("cadencia_nome", "").strip()
    camp_id   = cbn.get(camp_nome)

    doctors_sql.append(
        f"INSERT INTO doctors "
        f"(id,client_id,campaign_id,name,crm,specialty,city,state,category,status,opted_out,created_at,updated_at) "
        f"VALUES ({esc(did)},{esc(CLIENT_ID)},{esc(camp_id)},"
        f"{esc(row.get('nome',''))},"
        f"{esc(row.get('crm','') or None)},"
        f"{esc(row.get('especialidade','') or None)},"
        f"{esc(row.get('cidade','') or None)},"
        f"{esc(row.get('estado','') or None)},"
        f"{esc(row.get('categoria','') or None)},"
        f"'active',false,now(),now()) ON CONFLICT (id) DO NOTHING;"
    )

# --------------- passo 4: mensagens outbound (envios) ---------------

print(f"Processando envios outbound ({len(exr)} linhas)...")
messages_sql = []

for row in exr:
    src_id = row.get("id", "").strip()
    if not src_id:
        continue
    mid = make_uuid(f"msg_out:{src_id}")

    prescritor_id = row.get("prescritor_id", "").strip()
    doc_id  = pid.get(prescritor_id)
    camp_id = cbn.get(row.get("cadencia_nome", "").strip())

    sent_at      = ts_sql(parse_ts(row.get("enviado_em", "")))
    delivered_at = ts_sql(parse_ts(row.get("entregue_em", "")))
    read_at      = ts_sql(parse_ts(row.get("lido_em", "")))
    replied_at   = ts_sql(parse_ts(row.get("respondido_em", "")))
    status       = row.get("status", "sent") or "sent"

    messages_sql.append(
        f"INSERT INTO messages "
        f"(id,client_id,campaign_id,doctor_id,channel,direction,content,status,"
        f"sent_at,delivered_at,read_at,replied_at,created_at) "
        f"VALUES ({esc(mid)},{esc(CLIENT_ID)},{esc(camp_id)},{esc(doc_id)},"
        f"'whatsapp','outbound',{esc(row.get('mensagem',''))},{esc(status)},"
        f"{sent_at},{delivered_at},{read_at},{replied_at},now()) ON CONFLICT (id) DO NOTHING;"
    )

# --------------- passo 5: mensagens inbound (log_envios) ---------------

print(f"Processando inbound log_envios ({len(lr)} linhas)...")

for row in lr:
    prescritor_id = (row.get("prescritor_id") or row.get("id") or "").strip()
    if not prescritor_id:
        continue
    recebido_em = row.get("recebido_em", "")
    mid = make_uuid(f"msg_in_log:{prescritor_id}:{recebido_em}")

    doc_id  = pid.get(prescritor_id)
    camp_id = cbn.get(row.get("cadencia_nome", "").strip())
    sent_at = ts_sql(parse_ts(recebido_em))

    messages_sql.append(
        f"INSERT INTO messages "
        f"(id,client_id,campaign_id,doctor_id,channel,direction,content,status,sent_at,created_at) "
        f"VALUES ({esc(mid)},{esc(CLIENT_ID)},{esc(camp_id)},{esc(doc_id)},"
        f"'whatsapp','inbound',{esc(row.get('mensagem',''))},'received',{sent_at},now()) "
        f"ON CONFLICT (id) DO NOTHING;"
    )

# --------------- passo 6: mensagens inbound (chat_espelho) ---------------

print(f"Processando inbound chat_espelho ({len(chr_)} linhas)...")

for row in chr_:
    phone = nphone(row.get("telefone", ""))
    if not phone:
        continue
    recebido_em = row.get("recebido_em", "")
    mid = make_uuid(f"msg_in_chat:{phone}:{recebido_em}")

    doc_id  = ptd.get(phone)
    camp_nome = row.get("cadencia_nome", "").strip()
    camp_id   = cbn.get(camp_nome) if camp_nome else None
    sent_at   = ts_sql(parse_ts(recebido_em))

    messages_sql.append(
        f"INSERT INTO messages "
        f"(id,client_id,campaign_id,doctor_id,channel,direction,content,status,sent_at,created_at) "
        f"VALUES ({esc(mid)},{esc(CLIENT_ID)},{esc(camp_id)},{esc(doc_id)},"
        f"'whatsapp','inbound',{esc(row.get('mensagem',''))},'received',{sent_at},now()) "
        f"ON CONFLICT (id) DO NOTHING;"
    )

# --------------- passo 7: materiais (knowledge_base_items) ---------------

print(f"Processando materiais ({len(mr)} linhas)...")
kb_sql = []

for row in mr:
    titulo = row.get("titulo", "").strip()
    if not titulo:
        continue
    kid      = make_uuid(f"kb:{titulo}")
    arquivo  = row.get("arquivo", "") or None
    has_emb  = bool(arquivo)
    emb_status = "ready" if has_emb else "pending"

    kb_sql.append(
        f"INSERT INTO knowledge_base_items "
        f"(id,client_id,title,type,file_url,has_embedding,embedding_status,created_at,updated_at) "
        f"VALUES ({esc(kid)},{esc(CLIENT_ID)},{esc(titulo)},"
        f"{esc(row.get('tipo','') or None)},{esc(arquivo)},"
        f"{esc_bool(has_emb)},{esc(emb_status)},now(),now()) ON CONFLICT (id) DO NOTHING;"
    )

# --------------- passo 8: compliance logs (sintetico) ---------------

print("Gerando compliance logs sinteticos (30 dias)...")
compliance_sql = []

CATEGORIES = ["linguagem", "fonte_citada", "beneficio_indevido", "conteudo_tecnico"]
DESCS = {
    "low":    "Mensagem aprovada - conteudo dentro dos parametros Interfarma",
    "medium": "Revisar: fonte nao explicita no corpo da mensagem",
    "high":   "Violacao: linguagem promocional sem respaldo cientifico",
}

# Usa campanhas carregadas; se nenhuma, gera sem vinculo de campanha
campaign_ids_for_compliance = list(cbn.values()) if cbn else [None]

for day_offset in range(30):
    day = NOW - timedelta(days=day_offset)
    for camp_id in campaign_ids_for_compliance:
        n = random.randint(5, 15)
        for i in range(n):
            sev = random.choices(["low", "medium", "high"], weights=[75, 20, 5])[0]
            cat = random.choice(CATEGORIES)
            lid = make_uuid(f"clog:{day_offset}:{camp_id}:{i}:{cat}")
            logged_at = day.replace(
                hour=random.randint(8, 18),
                minute=random.randint(0, 59),
                second=0,
                microsecond=0,
            )
            compliance_sql.append(
                f"INSERT INTO compliance_logs "
                f"(id,client_id,campaign_id,category,description,severity,logged_at,created_at) "
                f"VALUES ({esc(lid)},{esc(CLIENT_ID)},{esc(camp_id)},"
                f"{esc(cat)},{esc(DESCS[sev])},{esc(sev)},{ts_sql(logged_at)},now()) "
                f"ON CONFLICT (id) DO NOTHING;"
            )

# --------------- passo 9: onboarding tasks (hardcoded) ---------------

print("Gerando onboarding tasks...")
ONBOARDING_TASKS = [
    (1, "Assinar contrato",
        "Contrato de servico assinado pelas duas partes",
        "completed"),
    (2, "Enviar base de medicos",
        "CSV com prescritores: nome, CRM, especialidade, telefone",
        "completed"),
    (3, "Aprovar materiais promocionais",
        "Bulas, estudos clinicos e roteiros aprovados pelo dept. medico",
        "completed"),
    (4, "Configurar WhatsApp Business API",
        "Numero oficial configurado e aprovado pelo Meta",
        "completed"),
    (5, "Revisao final e go-live",
        "Validacao tecnica e lancamento da primeira campanha",
        "in_progress"),
    (6, "Treinamento da equipe",
        "Capacitar time interno para acompanhar metricas no dashboard",
        "pending"),
]
onboarding_sql = []

for sort_order, title, desc, status in ONBOARDING_TASKS:
    tid          = make_uuid(f"onboarding:{CLIENT_ID}:{sort_order}")
    completed_at = "now()" if status == "completed" else "NULL"
    onboarding_sql.append(
        f"INSERT INTO onboarding_tasks "
        f"(id,client_id,title,description,status,completed_at,sort_order,created_at) "
        f"VALUES ({esc(tid)},{esc(CLIENT_ID)},{esc(title)},{esc(desc)},"
        f"{esc(status)},{completed_at},{sort_order},now()) ON CONFLICT (id) DO NOTHING;"
    )

# --------------- passo 10: escrever SQL ---------------

print("Escrevendo SQL...")

sections = [
    ("-- campaigns",        campaigns_sql),
    ("-- doctors",          doctors_sql),
    ("-- messages",         messages_sql),
    ("-- knowledge_base_items", kb_sql),
    ("-- compliance_logs",  compliance_sql),
    ("-- onboarding_tasks", onboarding_sql),
]

lines = [
    "-- ============================================================",
    f"-- demo_import.sql  gerado em {NOW.isoformat()}",
    f"-- client_id: {CLIENT_ID}",
    f"-- Supabase: bkurrkovgfxrozfhtpfy",
    "-- Rodar APOS .tmp/DEMO_SETUP.sql",
    "-- ============================================================",
    "",
    "BEGIN;",
    "",
]

for header, stmts in sections:
    if stmts:
        lines.append(header)
        lines.extend(stmts)
        lines.append("")

lines += [
    "-- contagens de verificacao",
    "SELECT 'campaigns'         AS tabela, count(*) FROM campaigns         WHERE client_id = " + esc(CLIENT_ID) + ";",
    "SELECT 'doctors'           AS tabela, count(*) FROM doctors           WHERE client_id = " + esc(CLIENT_ID) + ";",
    "SELECT 'messages'          AS tabela, count(*) FROM messages          WHERE client_id = " + esc(CLIENT_ID) + ";",
    "SELECT 'knowledge_base'    AS tabela, count(*) FROM knowledge_base_items WHERE client_id = " + esc(CLIENT_ID) + ";",
    "SELECT 'compliance_logs'   AS tabela, count(*) FROM compliance_logs   WHERE client_id = " + esc(CLIENT_ID) + ";",
    "SELECT 'onboarding_tasks'  AS tabela, count(*) FROM onboarding_tasks  WHERE client_id = " + esc(CLIENT_ID) + ";",
    "",
    "COMMIT;",
]

OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
OUTPUT_FILE.write_text("\n".join(lines), encoding="utf-8")

total = sum(len(s) for _, s in sections)
print(f"\nPronto: {OUTPUT_FILE}")
print(f"  campaigns:        {len(campaigns_sql)}")
print(f"  doctors:          {len(doctors_sql)}")
print(f"  messages:         {len(messages_sql)}")
print(f"  knowledge_base:   {len(kb_sql)}")
print(f"  compliance_logs:  {len(compliance_sql)}")
print(f"  onboarding_tasks: {len(onboarding_sql)}")
print(f"  total INSERTs:    {total}")

