"""
Handoff para humano via Discord — Hepia.

Posta alerta no canal Discord correto baseado no motivo do handoff,
e atualiza a conversa no Supabase para assigned_to = 'human'.

Uso como módulo:
    from hepia.tools.handoff_to_discord import execute_handoff
    execute_handoff(
        reason="adverse_event",
        doctor_id="uuid",
        client_id="uuid",
        conversation_id="uuid",
        message_content="mensagem que triggou o handoff",
        doctor_name="Dr. João",
        campaign_name="Campanha X",
    )

Uso via CLI:
    python hepia/tools/handoff_to_discord.py \\
        --reason adverse_event \\
        --doctor-id UUID \\
        --client-id UUID \\
        --conversation-id UUID \\
        --message "texto da mensagem" \\
        --doctor-name "Dr. João"
"""

import argparse
import json
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT_DIR = Path(__file__).parent.parent.parent
load_dotenv(ROOT_DIR / ".env")

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
ANON_KEY     = os.environ.get("SUPABASE_ANON_KEY", "")

DISCORD_WEBHOOKS = {
    "compliance": os.environ.get("DISCORD_WEBHOOK_COMPLIANCE", ""),
    "produto":    os.environ.get("DISCORD_WEBHOOK_PRODUTO", ""),
    "vendas":     os.environ.get("DISCORD_WEBHOOK_VENDAS", ""),
    "founders":   os.environ.get("DISCORD_WEBHOOK_FOUNDERS", ""),
}

# Mapeamento: motivo → canal(is) + template de mensagem
HANDOFF_CONFIG = {
    "adverse_event": {
        "channels": ["compliance", "produto"],
        "severity": "🚨 CRÍTICO",
        "title": "Possível Reação Adversa Reportada",
        "instructions": (
            "**Ação imediata necessária:** Contatar equipe de farmacovigilância do laboratório. "
            "Conversa transferida para humano. Hepia pausada para este médico."
        ),
    },
    "patient_contact": {
        "channels": ["compliance"],
        "severity": "⚠️ ALTO",
        "title": "Possível Contato de Paciente (não profissional de saúde)",
        "instructions": (
            "Verificar identidade. Se confirmado paciente, encerrar conversa imediatamente "
            "e registrar em compliance."
        ),
    },
    "angry_doctor": {
        "channels": ["produto"],
        "severity": "⚠️ MÉDIO",
        "title": "Médico Insatisfeito / Ameaça Legal",
        "instructions": (
            "Médico demonstrou insatisfação ou mencionou ação legal. "
            "Contatar com urgência para resolução."
        ),
    },
    "human_request": {
        "channels": ["produto"],
        "severity": "ℹ️ NORMAL",
        "title": "Médico Solicitou Atendimento Humano",
        "instructions": "Médico pediu para falar com humano. Entrar em contato.",
    },
    "commercial_question": {
        "channels": ["vendas"],
        "severity": "ℹ️ NORMAL",
        "title": "Questão Comercial / Solicitação de Amostra",
        "instructions": (
            "Médico tem pergunta comercial ou pediu amostra. "
            "Time de vendas deve fazer o contato."
        ),
    },
    "rag_failure": {
        "channels": ["produto"],
        "severity": "⚠️ ALTO",
        "title": "Falha na Base de Conhecimento (RAG)",
        "instructions": (
            "Hepia não encontrou materiais suficientes para responder. "
            "Verificar se os embeddings foram gerados para este cliente."
        ),
    },
    "high_opt_out_rate": {
        "channels": ["produto", "compliance"],
        "severity": "⚠️ ALTO",
        "title": "Taxa de Opt-out > 10% na Campanha",
        "instructions": (
            "Taxa de opt-out acima do limite aceitável. "
            "Revisar cadência e conteúdo da campanha imediatamente."
        ),
    },
}


def _supabase_headers():
    return {
        "Authorization": f"Bearer {ANON_KEY}",
        "apikey": ANON_KEY,
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }


def _update_conversation_assigned_to(conversation_id: str, assigned_to: str = "human") -> bool:
    """Atualiza conversations.assigned_to no Supabase."""
    if not conversation_id:
        return False
    try:
        r = requests.patch(
            f"{SUPABASE_URL}/rest/v1/conversations?id=eq.{conversation_id}",
            headers=_supabase_headers(),
            json={"assigned_to": assigned_to, "status": "handoff"},
            timeout=10,
        )
        return r.status_code in (200, 204)
    except Exception as e:
        print(f"[handoff] Erro ao atualizar conversa: {e}", file=sys.stderr)
        return False


def _post_to_discord(channel: str, message: str) -> bool:
    """Posta mensagem em canal Discord via webhook."""
    webhook_url = DISCORD_WEBHOOKS.get(channel, "")
    if not webhook_url:
        print(f"[handoff] Webhook do canal #{channel} não configurado no .env", file=sys.stderr)
        return False

    if len(message) > 2000:
        message = message[:1997] + "..."

    try:
        r = requests.post(webhook_url, json={"content": message}, timeout=10)
        return r.status_code == 204
    except Exception as e:
        print(f"[handoff] Erro ao postar no Discord #{channel}: {e}", file=sys.stderr)
        return False


def _build_discord_message(
    config: dict,
    doctor_name: str,
    doctor_id: str,
    client_id: str,
    conversation_id: str,
    message_content: str,
    campaign_name: str,
    extra_context: str = "",
) -> str:
    """Monta a mensagem formatada para o Discord."""
    lines = [
        f"{config['severity']} **{config['title']}**",
        "",
        f"**Médico:** {doctor_name or doctor_id}",
        f"**Campanha:** {campaign_name or 'N/A'}",
        f"**Conversa ID:** `{conversation_id}`",
        f"**Client ID:** `{client_id}`",
        "",
        "**Última mensagem do médico:**",
        f"> {message_content[:300]}{'...' if len(message_content) > 300 else ''}",
        "",
        f"**Ação:** {config['instructions']}",
    ]

    if extra_context:
        lines += ["", f"**Contexto adicional:** {extra_context}"]

    return "\n".join(lines)


def execute_handoff(
    reason: str,
    doctor_id: str,
    client_id: str,
    conversation_id: str = "",
    message_content: str = "",
    doctor_name: str = "",
    campaign_name: str = "",
    extra_context: str = "",
    update_db: bool = True,
) -> dict:
    """
    Executa handoff completo:
    1. Posta alertas nos canais Discord corretos
    2. Atualiza conversations.assigned_to = 'human' no Supabase

    Retorna dict com resultado da operação.
    """
    config = HANDOFF_CONFIG.get(reason)
    if not config:
        return {
            "ok": False,
            "error": f"Motivo de handoff desconhecido: '{reason}'. "
                     f"Use: {list(HANDOFF_CONFIG.keys())}",
        }

    message = _build_discord_message(
        config=config,
        doctor_name=doctor_name,
        doctor_id=doctor_id,
        client_id=client_id,
        conversation_id=conversation_id,
        message_content=message_content,
        campaign_name=campaign_name,
        extra_context=extra_context,
    )

    # Postar em todos os canais configurados para este motivo
    discord_results = {}
    for channel in config["channels"]:
        success = _post_to_discord(channel, message)
        discord_results[channel] = success

    # Atualizar Supabase
    db_updated = False
    if update_db and conversation_id:
        db_updated = _update_conversation_assigned_to(conversation_id, "human")

    all_discord_ok = all(discord_results.values())

    return {
        "ok": all_discord_ok,
        "reason": reason,
        "channels_posted": discord_results,
        "db_updated": db_updated,
        "doctor_id": doctor_id,
        "conversation_id": conversation_id,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Handoff para humano via Discord — Hepia")
    parser.add_argument("--reason", required=True, choices=list(HANDOFF_CONFIG.keys()),
                        help="Motivo do handoff")
    parser.add_argument("--doctor-id", required=True, help="UUID do médico")
    parser.add_argument("--client-id", required=True, help="UUID do cliente")
    parser.add_argument("--conversation-id", default="", help="UUID da conversa")
    parser.add_argument("--message", default="", help="Última mensagem do médico")
    parser.add_argument("--doctor-name", default="", help="Nome do médico")
    parser.add_argument("--campaign-name", default="", help="Nome da campanha")
    parser.add_argument("--context", default="", help="Contexto adicional")
    parser.add_argument("--no-db", action="store_true",
                        help="Não atualizar o Supabase (só postar Discord)")
    args = parser.parse_args()

    result = execute_handoff(
        reason=args.reason,
        doctor_id=args.doctor_id,
        client_id=args.client_id,
        conversation_id=args.conversation_id,
        message_content=args.message,
        doctor_name=args.doctor_name,
        campaign_name=args.campaign_name,
        extra_context=args.context,
        update_db=not args.no_db,
    )

    print(json.dumps(result, ensure_ascii=False, indent=2))

    if not result["ok"]:
        sys.exit(1)
