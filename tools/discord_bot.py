"""
Bot Discord bidirecional para os agentes Heal.
Roda no canal #founders e permite conversar com os agentes via prefixo !

Comandos:
    !onboarding [mensagem]   - Aciona o agente de onboarding
    !orchestrador [mensagem] - Aciona o orquestrador
    !ajuda                   - Lista comandos disponíveis

Uso:
    python tools/discord_bot.py

Variaveis necessarias no .env:
    DISCORD_BOT_TOKEN
    DISCORD_SERVER_ID
"""

import asyncio
import os
import shutil
import subprocess
import sys
from pathlib import Path

import discord
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).parent.parent
load_dotenv(ROOT_DIR / ".env")

def _find_claude():
    found = shutil.which("claude") or shutil.which("claude.cmd")
    if found:
        return found
    candidates = [
        Path.home() / "AppData" / "Roaming" / "npm" / "claude.cmd",
        Path.home() / "AppData" / "Local" / "Programs" / "claude" / "claude.exe",
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return "claude"

CLAUDE_CMD = _find_claude()

DISCORD_BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN", "")
DISCORD_SERVER_ID = int(os.environ.get("DISCORD_SERVER_ID", "0") or "0")
FOUNDERS_CHANNEL_NAME = "founders"

AGENTS = {
    "onboarding": {
        "directory": str(ROOT_DIR / "agents" / "onboarding"),
        "descricao": "Gerencia onboarding de clientes pharma",
        "emoji": "📋",
    },
    "orchestrador": {
        "directory": str(ROOT_DIR / "orchestrator"),
        "descricao": "Briefing diario e coordenacao dos agentes",
        "emoji": "🎯",
    },
}

AJUDA = """**Heal Agent — Comandos disponíveis**

`!onboarding [pergunta]` 📋 — Agente de onboarding de clientes
`!orchestrador [pergunta]` 🎯 — Orquestrador e briefing diário
`!ajuda` — Mostra esta mensagem

**Exemplos:**
`!onboarding qual o status do cliente Heal Brasil?`
`!orchestrador gere o briefing de hoje`
`!onboarding liste os clientes em onboarding ativo`
"""


def run_agent(agent_key, message):
    """Roda o agente via claude -p e retorna a resposta."""
    agent = AGENTS[agent_key]
    try:
        cmd = [CLAUDE_CMD, "-p", message]
        if CLAUDE_CMD.lower().endswith(".cmd"):
            cmd = ["cmd", "/c"] + cmd
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=300,
            cwd=agent["directory"],
        )
        output = result.stdout.strip()
        if result.returncode != 0 and not output:
            stderr = result.stderr.strip()
            return "Erro ao executar agente: {}".format(stderr[:500] if stderr else "erro desconhecido")
        return output if output else "Agente nao retornou resposta."
    except subprocess.TimeoutExpired:
        return "Timeout: o agente demorou mais de 5 minutos para responder."
    except FileNotFoundError:
        return "Erro: comando claude nao encontrado. Verifique se o Claude Code CLI esta instalado."
    except Exception as e:
        return "Erro inesperado: {}".format(e)


def split_message(text, limit=1900):
    """Divide mensagem em chunks respeitando o limite do Discord."""
    if len(text) <= limit:
        return [text]
    chunks = []
    while text:
        if len(text) <= limit:
            chunks.append(text)
            break
        split_at = text.rfind("\n", 0, limit)
        if split_at == -1:
            split_at = limit
        chunks.append(text[:split_at])
        text = text[split_at:].lstrip("\n")
    return chunks


intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)


@client.event
async def on_ready():
    print("Heal Agent online como {}".format(client.user))
    guild = client.get_guild(DISCORD_SERVER_ID)
    if guild:
        print("   Servidor: {}".format(guild.name))
        channel = discord.utils.get(guild.channels, name=FOUNDERS_CHANNEL_NAME)
        if channel:
            print("   Monitorando: #{}".format(channel.name))
        else:
            print("   Canal #{} nao encontrado".format(FOUNDERS_CHANNEL_NAME))
    else:
        print("   Servidor {} nao encontrado".format(DISCORD_SERVER_ID))


@client.event
async def on_message(message):
    if message.author == client.user:
        return
    if message.channel.name != FOUNDERS_CHANNEL_NAME:
        return

    content = message.content.strip()

    if content.lower() == "!ajuda":
        await message.channel.send(AJUDA)
        return

    agent_key = None
    prompt = None
    for key in AGENTS:
        prefix = "!{} ".format(key)
        if content.lower().startswith(prefix):
            agent_key = key
            prompt = content[len(prefix):].strip()
            break

    if not agent_key or not prompt:
        return

    agent = AGENTS[agent_key]
    preview = prompt[:80] + ("..." if len(prompt) > 80 else "")
    status_msg = await message.channel.send(
        "{} **{}** processando: _{}_\n⏳ Aguarde...".format(agent["emoji"], agent_key.capitalize(), preview)
    )

    loop = asyncio.get_event_loop()
    response = await loop.run_in_executor(None, run_agent, agent_key, prompt)

    await status_msg.delete()

    header = "{} **Resposta do agente `{}`:**\n".format(agent["emoji"], agent_key)
    chunks = split_message(response)
    for i, chunk in enumerate(chunks):
        prefix = header if i == 0 else ""
        suffix = "\n_({}/{})_".format(i + 1, len(chunks)) if len(chunks) > 1 else ""
        await message.channel.send("{}{}{}".format(prefix, chunk, suffix))


def main():
    if not DISCORD_BOT_TOKEN:
        print("DISCORD_BOT_TOKEN nao configurado no .env")
        sys.exit(1)
    if not DISCORD_SERVER_ID:
        print("DISCORD_SERVER_ID nao configurado no .env")
        sys.exit(1)
    print("Iniciando Heal Agent Bot...")
    client.run(DISCORD_BOT_TOKEN)


if __name__ == "__main__":
    main()
