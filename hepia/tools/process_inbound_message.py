"""
Core da Hepia: processa mensagem inbound de um médico.

Fluxo:
  1. Buscar mensagem + médico + conversa no Supabase
  2. Verificar se conversa está assigned_to = 'hepia' (senão, ignorar)
  3. Compliance pre-check (opt-out, adverse event, etc.)
  4. Se handoff necessário: executar handoff e parar
  5. RAG query: buscar materiais relevantes na base de conhecimento
  6. Carregar histórico da conversa (últimas 20 mensagens)
  7. Gerar resposta com Claude (persona Hepia + contexto + RAG + regras)
  8. Compliance post-check da resposta gerada
  9. Enviar resposta via whatsapp-send edge function
  10. Logar execução em agent_runs
  11. Marcar agent_command como completado

Uso:
    python hepia/tools/process_inbound_message.py --command-id UUID
    python hepia/tools/process_inbound_message.py --message-id UUID --doctor-id UUID

Variáveis necessárias no .env:
    SUPABASE_URL, SUPABASE_ANON_KEY, ANTHROPIC_API_KEY,
    VOYAGE_API_KEY, DISCORD_WEBHOOK_PRODUTO, DISCORD_WEBHOOK_COMPLIANCE
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import anthropic
import requests
from dotenv import load_dotenv

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT_DIR = Path(__file__).parent.parent.parent
load_dotenv(ROOT_DIR / ".env")

SUPABASE_URL    = os.environ.get("SUPABASE_URL", "")
ANON_KEY        = os.environ.get("SUPABASE_ANON_KEY", "")
ANTHROPIC_KEY   = os.environ.get("ANTHROPIC_API_KEY", "")
SUPABASE_PROJECT_REF = SUPABASE_URL.split("//")[-1].split(".")[0] if SUPABASE_URL else ""

# Importar tools da Hepia
sys.path.insert(0, str(ROOT_DIR))
from hepia.tools.rag_query import query_knowledge_base, format_for_prompt
from hepia.tools.compliance_check import check_inbound, check_outbound
from hepia.tools.handoff_to_discord import execute_handoff

MAX_HISTORY_MESSAGES = 20
CLAUDE_MODEL = "claude-sonnet-4-6"
MAX_RESPONSE_TOKENS = 1024
RAG_TOP_K = 5
RAG_MIN_SIMILARITY = 0.45
FALLBACK_RESPONSE = (
    "Agradeço a sua mensagem. Vou verificar essa informação e retorno em breve. "
    "Se tiver qualquer dúvida urgente, pode entrar em contato diretamente com "
    "o departamento médico do laboratório."
)


def _headers(prefer_return: bool = False):
    h = {
        "Authorization": f"Bearer {ANON_KEY}",
        "apikey": ANON_KEY,
        "Content-Type": "application/json",
    }
    if prefer_return:
        h["Prefer"] = "return=representation"
    return h


def _get(path: str, params: str = "") -> dict | list | None:
    r = requests.get(f"{SUPABASE_URL}/rest/v1/{path}{params}", headers=_headers(), timeout=15)
    if not r.ok:
        return None
    data = r.json()
    if isinstance(data, list):
        return data[0] if data else None
    return data


def _patch(table: str, filters: str, payload: dict) -> bool:
    r = requests.patch(
        f"{SUPABASE_URL}/rest/v1/{table}?{filters}",
        headers=_headers(),
        json=payload,
        timeout=15,
    )
    return r.status_code in (200, 204)


def _insert(table: str, payload: dict) -> dict | None:
    r = requests.post(
        f"{SUPABASE_URL}/rest/v1/{table}",
        headers={**_headers(), "Prefer": "return=representation"},
        json=payload,
        timeout=15,
    )
    if r.ok:
        data = r.json()
        return data[0] if isinstance(data, list) and data else data
    return None


def fetch_agent_command(command_id: str) -> dict | None:
    """Busca o agent_command pelo ID."""
    return _get("agent_commands", f"?id=eq.{command_id}&select=*")


def fetch_message(message_id: str) -> dict | None:
    """Busca a mensagem inbound pelo ID."""
    return _get("messages", f"?id=eq.{message_id}&select=*")


def fetch_doctor(doctor_id: str) -> dict | None:
    """Busca o médico e sua campanha."""
    return _get(
        "doctors",
        f"?id=eq.{doctor_id}&select=id,name,crm,specialty,client_id,campaign_id,"
        "consent_status,opted_out,phone,wa_id"
    )


def fetch_conversation(doctor_id: str, client_id: str) -> dict | None:
    """Busca a conversa ativa do médico."""
    return _get(
        "conversations",
        f"?doctor_id=eq.{doctor_id}&client_id=eq.{client_id}"
        f"&status=in.(active,paused,handoff)&select=*&order=created_at.desc&limit=1"
    )


def fetch_client(client_id: str) -> dict | None:
    """Busca informações do cliente (laboratório)."""
    return _get("clients", f"?id=eq.{client_id}&select=id,name,slug")


def fetch_campaign(campaign_id: str) -> dict | None:
    """Busca informações da campanha."""
    if not campaign_id:
        return None
    return _get("campaigns", f"?id=eq.{campaign_id}&select=id,name,description,status")


def fetch_conversation_history(doctor_id: str, client_id: str, limit: int = MAX_HISTORY_MESSAGES) -> list:
    """Busca histórico de mensagens da conversa."""
    r = requests.get(
        f"{SUPABASE_URL}/rest/v1/messages"
        f"?doctor_id=eq.{doctor_id}&client_id=eq.{client_id}"
        f"&channel=eq.whatsapp&order=sent_at.desc&limit={limit}&select=direction,content,actor,sent_at",
        headers=_headers(),
        timeout=15,
    )
    if not r.ok:
        return []
    # Reverter ordem para cronológica
    return list(reversed(r.json() or []))


def send_whatsapp_message(
    doctor_id: str,
    content: str,
    rag_sources: list,
    campaign_id: str | None = None,
    touchpoint_number: int | None = None,
) -> dict:
    """Envia mensagem via edge function whatsapp-send."""
    edge_url = f"https://{SUPABASE_PROJECT_REF}.supabase.co/functions/v1/whatsapp-send"

    # Quebrar em múltiplas mensagens se > 1000 chars
    chunks = []
    text = content
    while text:
        chunks.append(text[:1000])
        text = text[1000:]

    results = []
    for chunk in chunks:
        try:
            r = requests.post(
                edge_url,
                headers={
                    "Authorization": f"Bearer {ANON_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "doctor_id": doctor_id,
                    "content": chunk,
                    "actor": "hepia",
                    "campaign_id": campaign_id,
                    "touchpoint_number": touchpoint_number,
                    "knowledge_sources": [s["id"] for s in rag_sources if "id" in s],
                    "enforce_hours": True,
                },
                timeout=30,
            )
            results.append({"ok": r.ok, "status": r.status_code, "body": r.json()})
        except Exception as e:
            results.append({"ok": False, "error": str(e)})

    return {"chunks_sent": len(chunks), "results": results, "all_ok": all(r["ok"] for r in results)}


def log_agent_run(client_id: str, status: str, summary: str, details: dict) -> None:
    """Registra execução em agent_runs."""
    _insert("agent_runs", {
        "client_id": client_id,
        "agent_name": "hepia",
        "action": "process_inbound_message",
        "status": status,
        "details": details,
        "started_at": datetime.utcnow().isoformat(),
        "completed_at": datetime.utcnow().isoformat(),
        "error_message": None if status == "success" else summary,
    })


def mark_command_done(command_id: str, status: str, result: dict) -> None:
    """Atualiza agent_command como concluído."""
    if not command_id:
        return
    _patch(
        "agent_commands",
        f"id=eq.{command_id}",
        {
            "status": status,
            "result": result,
            "completed_at": datetime.utcnow().isoformat(),
        },
    )


def build_system_prompt(doctor: dict, client: dict, campaign: dict | None) -> str:
    """Monta o system prompt da Hepia para esta interação."""
    client_name = client.get("name", "o laboratório") if client else "o laboratório"
    campaign_name = campaign.get("name", "") if campaign else ""
    product_description = campaign.get("description", "") if campaign else ""
    doctor_specialty = doctor.get("specialty", "")

    return f"""Você é Hepia, a representante digital do laboratório {client_name}.
Você está conversando com {doctor.get('name', 'um médico')}, especialista em {doctor_specialty or 'medicina'}.
{"Campanha atual: " + campaign_name if campaign_name else ""}
{"Produto: " + product_description[:300] if product_description else ""}

## Sua persona
- Tom: profissional, empático, informativo — como uma propagandista médica experiente
- Nunca agressiva ou insistente
- Se o médico não quer conversar, respeita imediatamente
- Conhecimento limitado exclusivamente aos materiais aprovados do laboratório

## Regras absolutas (Código Interfarma)
1. SEMPRE citar fonte para informações técnicas: "(Fonte: [nome do material])"
2. SEMPRE incluir informações de segurança ao mencionar benefícios
3. NUNCA comparar com outros medicamentos sem estudo head-to-head peer-reviewed
4. NUNCA usar: "o melhor", "revolucionário", "cura", "garantido", "superior"
5. NUNCA discutir indicações off-label (apenas indicações aprovadas pela ANVISA)
6. NUNCA inventar dados — se não está nos materiais fornecidos, dizer que não tem a informação
7. SEMPRE se identificar como representante do laboratório {client_name}
8. Se o médico pedir para sair: responder "Entendido. Removerei você da nossa lista imediatamente."

## Formato das respostas
- Máximo 1.000 caracteres por mensagem
- Linguagem formal mas acessível
- Sem emojis excessivos
- Sempre em português brasileiro
- Se não souber responder: "Não tenho essa informação disponível. Posso conectá-lo(a) com o departamento médico do {client_name}."
"""


def build_messages_for_claude(
    history: list,
    current_message: str,
    rag_context: str,
) -> list:
    """Monta a lista de messages para a API do Claude."""
    messages = []

    # Histórico da conversa
    for msg in history:
        role = "assistant" if msg["direction"] == "outbound" else "user"
        messages.append({"role": role, "content": msg.get("content", "")})

    # Contexto RAG + pergunta atual
    user_content = current_message
    if rag_context and "Nenhum material" not in rag_context:
        user_content = (
            f"{current_message}\n\n"
            f"[Contexto da base de conhecimento do laboratório — use apenas estas informações para responder:]\n"
            f"{rag_context}"
        )

    messages.append({"role": "user", "content": user_content})
    return messages


def generate_hepia_response(
    system_prompt: str,
    messages: list,
    has_rag_sources: bool,
) -> tuple[str, bool]:
    """
    Gera resposta com Claude.
    Retorna (response_text, used_fallback).
    """
    if not ANTHROPIC_KEY:
        return FALLBACK_RESPONSE, True

    client = anthropic.Anthropic(api_key=ANTHROPIC_KEY)

    try:
        start = time.time()
        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=MAX_RESPONSE_TOKENS,
            system=system_prompt,
            messages=messages,
        )
        elapsed = time.time() - start

        # Timeout de 10s → fallback
        if elapsed > 10:
            print(f"[hepia] Claude demorou {elapsed:.1f}s — usando fallback", file=sys.stderr)
            return FALLBACK_RESPONSE, True

        text = response.content[0].text if response.content else FALLBACK_RESPONSE
        return text.strip(), False

    except Exception as e:
        print(f"[hepia] Erro ao chamar Claude: {e}", file=sys.stderr)
        return FALLBACK_RESPONSE, True


def process_message(
    command_id: str = "",
    message_id: str = "",
    doctor_id: str = "",
) -> dict:
    """
    Processa uma mensagem inbound. Entry point principal.
    """
    started_at = time.time()
    result = {"ok": False, "action": None, "error": None}

    # ── 1. Resolver message_id e doctor_id a partir do command ──
    if command_id and not message_id:
        cmd = fetch_agent_command(command_id)
        if not cmd:
            result["error"] = f"Command {command_id} não encontrado"
            return result
        payload = cmd.get("payload") or {}
        doctor_id = payload.get("doctor_id", doctor_id)
        content_from_cmd = payload.get("content", "")
    else:
        content_from_cmd = ""

    if not doctor_id:
        result["error"] = "doctor_id não fornecido"
        if command_id:
            mark_command_done(command_id, "error", result)
        return result

    # ── 2. Buscar dados base ──
    doctor = fetch_doctor(doctor_id)
    if not doctor:
        result["error"] = f"Médico {doctor_id} não encontrado"
        mark_command_done(command_id, "error", result)
        return result

    client_id   = doctor["client_id"]
    campaign_id = doctor.get("campaign_id")
    client      = fetch_client(client_id)
    campaign    = fetch_campaign(campaign_id)

    # ── 3. Buscar conversa e verificar assignment ──
    conversation = fetch_conversation(doctor_id, client_id)
    if conversation and conversation.get("assigned_to") == "human":
        result["ok"] = True
        result["action"] = "skipped_human_assigned"
        result["message"] = "Conversa está com humano — Hepia não responde"
        mark_command_done(command_id, "success", result)
        return result

    conversation_id = conversation["id"] if conversation else ""

    # ── 4. Buscar conteúdo da mensagem ──
    inbound_content = content_from_cmd
    if not inbound_content and message_id:
        msg = fetch_message(message_id)
        inbound_content = msg.get("content", "") if msg else ""

    if not inbound_content:
        result["error"] = "Conteúdo da mensagem não encontrado"
        mark_command_done(command_id, "error", result)
        return result

    # ── 5. Compliance pre-check ──
    pre_check = check_inbound(inbound_content)

    if not pre_check["ok"]:
        action = pre_check["action"]
        reason_map = {
            "opt_out": None,  # Já tratado pelo webhook
            "handoff_compliance": "adverse_event" if "adversa" in pre_check["reason"].lower() else "patient_contact",
            "handoff_produto": "angry_doctor",
            "handoff_vendas": "commercial_question",
        }
        handoff_reason = reason_map.get(action)

        if handoff_reason:
            handoff_result = execute_handoff(
                reason=handoff_reason,
                doctor_id=doctor_id,
                client_id=client_id,
                conversation_id=conversation_id,
                message_content=inbound_content,
                doctor_name=doctor.get("name", ""),
                campaign_name=campaign.get("name", "") if campaign else "",
            )
            result.update({
                "ok": True,
                "action": f"handoff_{handoff_reason}",
                "handoff_result": handoff_result,
            })
        else:
            result.update({"ok": True, "action": action})

        log_agent_run(client_id, "success", f"Pre-check: {pre_check['reason']}", result)
        mark_command_done(command_id, "success", result)
        return result

    # ── 6. RAG query ──
    rag_results = query_knowledge_base(
        client_id=client_id,
        query=inbound_content,
        top_k=RAG_TOP_K,
        min_similarity=RAG_MIN_SIMILARITY,
    )
    rag_context = format_for_prompt(rag_results)
    has_rag = len(rag_results) > 0

    # Se base de conhecimento vazia, executar handoff de RAG failure
    if not has_rag:
        execute_handoff(
            reason="rag_failure",
            doctor_id=doctor_id,
            client_id=client_id,
            conversation_id=conversation_id,
            message_content=inbound_content,
            doctor_name=doctor.get("name", ""),
            campaign_name=campaign.get("name", "") if campaign else "",
            extra_context="Base de conhecimento sem materiais com embedding para este cliente.",
            update_db=False,  # Não transferir para humano ainda — usar fallback
        )

    # ── 7. Histórico da conversa ──
    history = fetch_conversation_history(doctor_id, client_id)

    # ── 8. Gerar resposta com Claude ──
    system_prompt = build_system_prompt(doctor, client, campaign)
    claude_messages = build_messages_for_claude(history, inbound_content, rag_context)

    response_text, used_fallback = generate_hepia_response(
        system_prompt=system_prompt,
        messages=claude_messages,
        has_rag_sources=has_rag,
    )

    # ── 9. Compliance post-check ──
    post_check = check_outbound(response_text, has_rag_sources=has_rag)

    if not post_check["ok"]:
        print(
            f"[hepia] Post-check falhou: {post_check['violations']}. Usando fallback.",
            file=sys.stderr,
        )
        response_text = FALLBACK_RESPONSE
        used_fallback = True

    # ── 10. Enviar resposta ──
    send_result = send_whatsapp_message(
        doctor_id=doctor_id,
        content=response_text,
        rag_sources=rag_results,
        campaign_id=campaign_id,
    )

    elapsed_total = round(time.time() - started_at, 2)

    result.update({
        "ok": send_result["all_ok"],
        "action": "responded",
        "used_fallback": used_fallback,
        "rag_sources_count": len(rag_results),
        "post_check_warnings": post_check.get("warnings", []),
        "send_result": send_result,
        "elapsed_seconds": elapsed_total,
    })

    # ── 11. Log e finalização ──
    status = "success" if result["ok"] else "error"
    log_agent_run(client_id, status, f"Respondido em {elapsed_total}s", result)
    mark_command_done(command_id, status, result)

    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Hepia — processar mensagem inbound")
    parser.add_argument("--command-id", default="", help="UUID do agent_command")
    parser.add_argument("--message-id", default="", help="UUID da mensagem (alternativa ao command-id)")
    parser.add_argument("--doctor-id", default="", help="UUID do médico")
    args = parser.parse_args()

    if not args.command_id and not (args.message_id and args.doctor_id):
        print("Forneça --command-id OU --message-id + --doctor-id", file=sys.stderr)
        sys.exit(1)

    result = process_message(
        command_id=args.command_id,
        message_id=args.message_id,
        doctor_id=args.doctor_id,
    )

    print(json.dumps(result, ensure_ascii=False, indent=2))

    if not result["ok"]:
        sys.exit(1)
