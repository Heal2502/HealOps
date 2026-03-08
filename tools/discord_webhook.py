"""
Ferramenta compartilhada: posta mensagem em canal Discord via webhook.

Uso:
    python tools/discord_webhook.py --channel founders --message "Mensagem aqui"
    python tools/discord_webhook.py --channel produto --message "Status do cliente X"

Canais disponíveis: founders, produto, vendas
URLs lidas do .env (DISCORD_WEBHOOK_FOUNDERS, DISCORD_WEBHOOK_PRODUTO, DISCORD_WEBHOOK_VENDAS)
"""

import argparse
import os
import sys
import requests
from dotenv import load_dotenv

sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')

load_dotenv()

CHANNEL_MAP = {
    "founders": "DISCORD_WEBHOOK_FOUNDERS",
    "produto": "DISCORD_WEBHOOK_PRODUTO",
    "vendas": "DISCORD_WEBHOOK_VENDAS",
}


def post_to_discord(channel: str, message: str) -> dict:
    env_var = CHANNEL_MAP.get(channel)
    if not env_var:
        return {"ok": False, "error": f"Canal desconhecido: '{channel}'. Use: {list(CHANNEL_MAP.keys())}"}

    webhook_url = os.getenv(env_var)
    if not webhook_url:
        return {"ok": False, "error": f"Variável {env_var} não encontrada no .env"}

    # Discord limita mensagens a 2000 chars
    if len(message) > 2000:
        message = message[:1997] + "..."

    response = requests.post(webhook_url, json={"content": message}, timeout=10)

    if response.status_code == 204:
        return {"ok": True, "channel": channel}
    else:
        return {"ok": False, "error": f"HTTP {response.status_code}: {response.text}"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Posta mensagem no Discord via webhook")
    parser.add_argument("--channel", required=True, choices=list(CHANNEL_MAP.keys()), help="Canal de destino")
    parser.add_argument("--message", required=True, help="Conteúdo da mensagem")
    args = parser.parse_args()

    result = post_to_discord(args.channel, args.message)

    if result["ok"]:
        print(f"✅ Mensagem postada em #{args.channel}")
    else:
        print(f"❌ Erro: {result['error']}", file=sys.stderr)
        sys.exit(1)
