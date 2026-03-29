"""
Runner com auto-reload para o Discord bot.
Detecta mudancas em tools/discord_bot.py e reinicia o processo automaticamente.

Uso:
    python tools/run_bot.py
"""

import sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')


import subprocess
import sys
import time
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

ROOT_DIR = Path(__file__).parent.parent
BOT_SCRIPT = str(ROOT_DIR / "tools" / "discord_bot.py")
WATCH_DIR = str(ROOT_DIR / "tools")


class ReloadHandler(FileSystemEventHandler):
    def __init__(self):
        self.should_reload = False

    def on_modified(self, event):
        if event.src_path.endswith("discord_bot.py"):
            self.should_reload = True


def run():
    print("[Runner] Iniciando bot com auto-reload ativo...")
    print("[Runner] Qualquer mudanca em discord_bot.py reinicia o bot automaticamente.\n")

    while True:
        proc = subprocess.Popen([sys.executable, "-u", BOT_SCRIPT])

        handler = ReloadHandler()
        observer = Observer()
        observer.schedule(handler, WATCH_DIR, recursive=False)
        observer.start()

        try:
            while proc.poll() is None:
                if handler.should_reload:
                    print("\n[Runner] Mudanca detectada — reiniciando bot...")
                    proc.terminate()
                    proc.wait()
                    break
                time.sleep(1)
        except KeyboardInterrupt:
            print("\n[Runner] Encerrando...")
            proc.terminate()
            proc.wait()
            observer.stop()
            observer.join()
            sys.exit(0)

        observer.stop()
        observer.join()

        if not handler.should_reload:
            code = proc.returncode
            print("[Runner] Bot encerrou (codigo {}). Reiniciando em 3s...".format(code))
            time.sleep(3)
        else:
            time.sleep(1)


if __name__ == "__main__":
    run()
