import sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

import asyncio, json, os, subprocess, sys
from collections import deque
from pathlib import Path
import anthropic, discord, requests
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).parent.parent
load_dotenv(ROOT_DIR / ".env")

ANTHROPIC_API_KEY   = os.environ.get("ANTHROPIC_API_KEY", "")
DISCORD_BOT_TOKEN   = os.environ.get("DISCORD_BOT_TOKEN", "")
DISCORD_SERVER_ID   = int(os.environ.get("DISCORD_SERVER_ID", "0") or "0")
SUPABASE_URL        = os.environ.get("SUPABASE_URL", "")
SUPABASE_KEY        = os.environ.get("AGENT_API_KEY") or os.environ.get("SUPABASE_ANON_KEY", "")
ONBOARDING_POLL_INTERVAL = int(os.environ.get("ONBOARDING_POLL_INTERVAL", "60"))  # segundos

FOUNDERS_CHANNEL_NAME = "founders"
PRODUTO_CHANNEL_NAME  = "produto"
MAX_HISTORY = 20

AGENTS = {
    "onboarding":   {"directory": ROOT_DIR / "agents" / "onboarding", "emoji": "📋"},
    "orchestrador": {"directory": ROOT_DIR / "orchestrator",          "emoji": "🎯"},
}

def _load_system_prompt(key):
    p = AGENTS[key]["directory"] / "CLAUDE.md"
    base = "Voce e um agente de operacoes da Heal. Responda em portugues."
    return (p.read_text(encoding="utf-8") + "\nResponda sempre em portugues.") if p.exists() else base

for key in AGENTS:
    AGENTS[key]["system_prompt"] = _load_system_prompt(key)

HISTORY = {}


# ──────────────────────────────────────────────────────────────
# Agent tools
# ──────────────────────────────────────────────────────────────

def tool_list_clients(_i):
    f = ROOT_DIR / ".tmp" / "onboarding_index.json"
    if not f.exists(): return {"error": "onboarding_index.json not found"}
    return json.loads(f.read_text(encoding="utf-8"))

def tool_get_client_folder(inp):
    slug = inp.get("slug", "").replace("-", "_")
    for c in [slug, slug.replace("_", "-")]:
        d = ROOT_DIR / ".tmp" / ("onboarding_" + c)
        if d.exists():
            return {str(p.relative_to(d)): p.stat().st_size for p in d.rglob("*") if p.is_file()}
    return {"error": "folder not found: " + inp.get("slug", "")}

def tool_read_file(inp):
    path = Path(inp.get("path", ""))
    if not path.is_absolute(): path = ROOT_DIR / path
    try: path.resolve().relative_to(ROOT_DIR.resolve())
    except ValueError: return {"error": "access denied"}
    if not path.exists(): return {"error": "not found: " + str(path)}
    try: return {"content": path.read_text(encoding="utf-8")}
    except Exception as e: return {"error": str(e)}

def tool_run_script(inp):
    sp = ROOT_DIR / inp.get("script", "")
    if not sp.exists(): return {"error": "script not found: " + inp.get("script", "")}
    try:
        r = subprocess.run(
            [sys.executable, str(sp)] + [str(x) for x in inp.get("args", [])],
            capture_output=True, text=True, encoding="utf-8", timeout=120, cwd=str(ROOT_DIR))
        return {"stdout": r.stdout.strip(), "stderr": r.stderr.strip(), "returncode": r.returncode}
    except subprocess.TimeoutExpired: return {"error": "timeout"}
    except Exception as e: return {"error": str(e)}

TOOL_HANDLERS = {
    "list_clients": tool_list_clients,
    "get_client_folder": tool_get_client_folder,
    "read_file": tool_read_file,
    "run_script": tool_run_script,
}

TOOL_DEFINITIONS = [
    {"name": "list_clients", "description": "Lista clientes no onboarding_index.json",
     "input_schema": {"type": "object", "properties": {}, "required": []}},
    {"name": "get_client_folder", "description": "Lista arquivos em .tmp/onboarding_{slug}/",
     "input_schema": {"type": "object", "properties": {"slug": {"type": "string"}}, "required": ["slug"]}},
    {"name": "read_file", "description": "Le conteudo de arquivo dentro do projeto",
     "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "run_script",
     "description": "Executa script Python existente: manage_checklist.py, validate_materials.py, read_state.py etc.",
     "input_schema": {"type": "object",
       "properties": {"script": {"type": "string"}, "args": {"type": "array", "items": {"type": "string"}}},
       "required": ["script"]}},
]

def run_agent(channel_id, agent_key, user_message):
    ac = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    hkey = (channel_id, agent_key)
    if hkey not in HISTORY: HISTORY[hkey] = deque(maxlen=MAX_HISTORY)
    history = HISTORY[hkey]
    history.append({"role": "user", "content": user_message})
    messages = list(history)
    for _ in range(10):
        resp = ac.messages.create(model="claude-sonnet-4-6", max_tokens=4096,
            system=AGENTS[agent_key]["system_prompt"], tools=TOOL_DEFINITIONS, messages=messages)
        if resp.stop_reason == "end_turn":
            text = "".join(b.text for b in resp.content if hasattr(b, "text"))
            history.append({"role": "assistant", "content": text})
            return text
        if resp.stop_reason == "tool_use":
            messages.append({"role": "assistant", "content": resp.content})
            results = []
            for block in resp.content:
                if block.type == "tool_use":
                    h = TOOL_HANDLERS.get(block.name)
                    r = h(block.input) if h else {"error": "unknown tool"}
                    results.append({"type": "tool_result", "tool_use_id": block.id,
                                   "content": json.dumps(r, ensure_ascii=False)})
            messages.append({"role": "user", "content": results})
            continue
        break
    return "Agente nao retornou resposta."


# ──────────────────────────────────────────────────────────────
# Auto-onboarding: polling de agent_commands pendentes
# ──────────────────────────────────────────────────────────────

_onboarding_running = False  # lock contra execuções concorrentes


def _fetch_pending_onboarding() -> list[dict]:
    """Consulta Supabase via RPC SECURITY DEFINER (sem RLS bloqueando anon key)."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        return []
    try:
        r = requests.post(
            f"{SUPABASE_URL}/rest/v1/rpc/get_pending_onboarding_commands",
            headers={"apikey": SUPABASE_KEY, "Authorization": f"Bearer {SUPABASE_KEY}",
                     "Content-Type": "application/json"},
            json={},
            timeout=10,
        )
        r.raise_for_status()
        return r.json() or []
    except Exception as e:
        print(f"[poll] Erro ao checar agent_commands: {e}")
        return []


async def _run_poll_onboarding(channel) -> str:
    """Roda poll_onboarding.py em thread separada e retorna o output."""
    script = ROOT_DIR / "agents" / "onboarding" / "tools" / "poll_onboarding.py"
    loop = asyncio.get_event_loop()
    def _run():
        r = subprocess.run(
            [sys.executable, str(script)],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=300, cwd=str(ROOT_DIR),
        )
        return r.stdout.strip() + ("\n" + r.stderr.strip() if r.stderr.strip() else ""), r.returncode
    return await loop.run_in_executor(None, _run)


async def onboarding_poll_loop():
    """Background task: verifica agent_commands pendentes e dispara o pipeline."""
    global _onboarding_running
    await dc.wait_until_ready()

    guild = dc.get_guild(DISCORD_SERVER_ID)
    if not guild:
        print(f"[poll] Servidor {DISCORD_SERVER_ID} não encontrado — polling desativado")
        return

    print(f"[poll] Polling de onboarding ativo (intervalo: {ONBOARDING_POLL_INTERVAL}s)")

    while not dc.is_closed():
        await asyncio.sleep(ONBOARDING_POLL_INTERVAL)

        if _onboarding_running:
            continue

        pending = _fetch_pending_onboarding()
        if not pending:
            continue

        channel = discord.utils.get(guild.channels, name=PRODUTO_CHANNEL_NAME)
        if not channel:
            print(f"[poll] Canal #{PRODUTO_CHANNEL_NAME} não encontrado")
            continue

        cmd = pending[0]
        payload = cmd.get("payload") or {}
        slug = payload.get("slug") or cmd.get("client_id", "")[:8]
        company = payload.get("company_name") or slug
        outros = len(pending) - 1

        await channel.send(
            f"**Novo onboarding detectado: {company}** (`{slug}`)\n"
            f"Iniciando pipeline automaticamente..."
            + (f"\n_{outros} outro(s) na fila após este._" if outros else "")
        )

        _onboarding_running = True
        try:
            output, returncode = await _run_poll_onboarding(channel)
        except Exception as e:
            output, returncode = str(e), 1
        finally:
            _onboarding_running = False

        # Resumo do resultado
        lines = [l for l in output.splitlines() if l.strip()]
        summary = "\n".join(lines[-15:]) if lines else "(sem output)"
        status_icon = "✅" if returncode == 0 else "❌"
        header = f"{status_icon} **Pipeline {company}** (`rc={returncode}`):\n```\n"
        footer = "\n```"
        # Cabe em 1900 chars?
        msg = header + summary + footer
        if len(msg) > 1900:
            msg = header + summary[-(1900 - len(header) - len(footer)):] + footer
        await channel.send(msg)


# ──────────────────────────────────────────────────────────────
# Discord client
# ──────────────────────────────────────────────────────────────

AJUDA = (
    "**Heal Agent - Comandos**\n\n"
    "`!onboarding [pergunta]` - Agente de onboarding\n"
    "`!orchestrador [pergunta]` - Orquestrador e briefing\n"
    "`!ajuda` - Esta mensagem\n\n"
    "Ex: `!onboarding quais clientes em onboarding?` | `!orchestrador gere o briefing de hoje`\n\n"
    f"_Auto-onboarding ativo: verifica comandos pendentes a cada {ONBOARDING_POLL_INTERVAL}s._"
)

def split_message(text, limit=1900):
    if len(text) <= limit: return [text]
    chunks = []
    while text:
        if len(text) <= limit: chunks.append(text); break
        idx = text.rfind("\n", 0, limit)
        if idx == -1: idx = limit
        chunks.append(text[:idx])
        text = text[idx:].lstrip("\n")
    return chunks

intents = discord.Intents.default()
intents.message_content = True
dc = discord.Client(intents=intents)

@dc.event
async def on_ready():
    print("Heal Agent online como {}".format(dc.user))
    guild = dc.get_guild(DISCORD_SERVER_ID)
    if guild:
        print("   Servidor: {}".format(guild.name))
        ch = discord.utils.get(guild.channels, name=FOUNDERS_CHANNEL_NAME)
        print(("   Monitorando: #" + ch.name) if ch else "   Canal founders nao encontrado")
    else:
        print("   Servidor {} nao encontrado".format(DISCORD_SERVER_ID))
    dc.loop.create_task(onboarding_poll_loop())
    print(f"   Auto-onboarding: polling a cada {ONBOARDING_POLL_INTERVAL}s no #{PRODUTO_CHANNEL_NAME}")

@dc.event
async def on_message(message):
    if message.author == dc.user: return
    if message.channel.name != FOUNDERS_CHANNEL_NAME: return
    content = message.content.strip()
    if content.lower() == "!ajuda":
        await message.channel.send(AJUDA)
        return
    agent_key = prompt = None
    for key in AGENTS:
        prefix = "!{} ".format(key)
        if content.lower().startswith(prefix):
            agent_key = key
            prompt = content[len(prefix):].strip()
            break
    if not agent_key or not prompt: return
    agent = AGENTS[agent_key]
    preview = prompt[:80] + ("..." if len(prompt) > 80 else "")
    sm = await message.channel.send("{} **{}** processando: _{}_\n⏳ Aguarde...".format(
        agent["emoji"], agent_key.capitalize(), preview))
    loop = asyncio.get_event_loop()
    try:
        response = await loop.run_in_executor(None, run_agent, message.channel.id, agent_key, prompt)
    except Exception as e:
        response = "Erro: {}".format(e)
    await sm.delete()
    header = "{} **Resposta `{}`:**\n".format(agent["emoji"], agent_key)
    chunks = split_message(response)
    for i, chunk in enumerate(chunks):
        sfx = "\n_({}/{})_".format(i + 1, len(chunks)) if len(chunks) > 1 else ""
        await message.channel.send("{}{}{}".format(header if i == 0 else "", chunk, sfx))

def main():
    if not ANTHROPIC_API_KEY: print("ANTHROPIC_API_KEY nao configurado"); sys.exit(1)
    if not DISCORD_BOT_TOKEN: print("DISCORD_BOT_TOKEN nao configurado"); sys.exit(1)
    if not DISCORD_SERVER_ID: print("DISCORD_SERVER_ID nao configurado"); sys.exit(1)
    print("Iniciando Heal Agent Bot...")
    dc.run(DISCORD_BOT_TOKEN)

if __name__ == "__main__":
    main()
