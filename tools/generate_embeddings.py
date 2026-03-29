"""
Pipeline de embeddings para RAG da Hepia.

Melhorias v2:
- Imagens: Claude vision extrai conteúdo real (dados, tabelas, números)
- Docs longos: texto completo dos arquivos locais, chunking por seção
- --force: re-processa itens já com embedding (útil para re-onboarding)

Uso:
  python tools/generate_embeddings.py --client-id UUID --slug SLUG [--dry-run] [--force]
Variaveis: SUPABASE_URL, SUPABASE_ANON_KEY, VOYAGE_API_KEY, ANTHROPIC_API_KEY
"""

import sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

import argparse, base64, csv, io, json, os, sys, time
from datetime import datetime
from pathlib import Path
import requests
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).parent.parent
load_dotenv(ROOT_DIR / ".env")

SUPABASE_URL    = os.environ.get("SUPABASE_URL", "")
ANON_KEY        = os.environ.get("SUPABASE_ANON_KEY", "")
VOYAGE_API_KEY  = os.environ.get("VOYAGE_API_KEY", "")
ANTHROPIC_KEY   = os.environ.get("ANTHROPIC_API_KEY", "")
STORAGE_BUCKET  = "client-materials"
EMBEDDING_MODEL = "voyage-3-lite"
CHUNK_SIZE      = 3800   # chars por chunk para Voyage (limite ~4000)
IMAGE_EXTS      = {".png", ".jpg", ".jpeg", ".jfif", ".gif", ".webp"}


# ──────────────────────────────────────────────────────────────
# Supabase helpers
# ──────────────────────────────────────────────────────────────

def rpc_headers():
    return {"Authorization": f"Bearer {ANON_KEY}", "apikey": ANON_KEY,
            "Content-Type": "application/json"}


def fetch_pending_items(client_id, force=False):
    """Busca itens pendentes (ou todos se --force)."""
    if force:
        # Retorna todos os itens do cliente para re-processar
        r = requests.get(
            f"{SUPABASE_URL}/rest/v1/knowledge_base_items"
            f"?client_id=eq.{client_id}&select=id,title,type,file_url,embedding_status",
            headers=rpc_headers(), timeout=30)
        r.raise_for_status()
        return r.json()
    r = requests.post(
        f"{SUPABASE_URL}/rest/v1/rpc/get_pending_kb_items",
        headers=rpc_headers(), json={"p_client_id": client_id}, timeout=30)
    r.raise_for_status()
    return r.json()


def update_item(item_id, extracted_text, embedding):
    r = requests.post(
        f"{SUPABASE_URL}/rest/v1/rpc/update_kb_item_embedding",
        headers=rpc_headers(),
        json={"p_item_id": item_id, "p_extracted_text": extracted_text,
              "p_embedding": embedding, "p_status": "done"},
        timeout=30)
    r.raise_for_status()


def mark_failed(item_id):
    requests.post(f"{SUPABASE_URL}/rest/v1/rpc/mark_kb_item_failed",
                  headers=rpc_headers(), json={"p_item_id": item_id}, timeout=30)


# ──────────────────────────────────────────────────────────────
# Extração de texto
# ──────────────────────────────────────────────────────────────

def extract_from_docx_bytes(data: bytes) -> str:
    try:
        import docx
        doc = docx.Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells if c.text.strip()))
        return "\n".join(parts)
    except Exception as e:
        print(f"    [DOCX] {e}")
        return ""


def extract_from_pdf_bytes(data: bytes) -> str:
    try:
        import pdfplumber
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            return "\n".join(p.extract_text() or "" for p in pdf.pages)
    except Exception:
        pass
    try:
        import PyPDF2
        reader = PyPDF2.PdfReader(io.BytesIO(data))
        return "\n".join(p.extract_text() or "" for p in reader.pages)
    except Exception as e:
        print(f"    [PDF] {e}")
        return ""


def chunk_text(text: str, size: int = CHUNK_SIZE) -> list[str]:
    """Divide texto em chunks respeitando quebras de parágrafo."""
    text = text.strip()
    if len(text) <= size:
        return [text]
    chunks = []
    while text:
        if len(text) <= size:
            chunks.append(text)
            break
        # Tentar cortar em parágrafo duplo, depois parágrafo simples, depois forçar
        for sep in ("\n\n", "\n", ". "):
            idx = text.rfind(sep, 0, size)
            if idx > size // 2:
                chunks.append(text[:idx].strip())
                text = text[idx:].lstrip()
                break
        else:
            chunks.append(text[:size])
            text = text[size:]
    return [c for c in chunks if len(c) > 50]


def extract_image_content_with_claude(image_bytes: bytes, filename: str, media_type: str) -> str:
    """Usa Claude vision para extrair conteúdo real de imagens promocionais."""
    if not ANTHROPIC_KEY:
        return f"[Claude vision indisponível: ANTHROPIC_API_KEY não configurada]"
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=ANTHROPIC_KEY)
        data_b64 = base64.standard_b64encode(image_bytes).decode()
        resp = client.messages.create(
            model="claude-haiku-4-5-20251001",  # Haiku — rápido e barato para extração
            max_tokens=1500,
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64",
                    "media_type": media_type, "data": data_b64}},
                {"type": "text", "text": (
                    f"Este é um material promocional farmacêutico chamado '{filename}'.\n\n"
                    "Extraia TODO o conteúdo textual visível: títulos, dados numéricos, "
                    "percentuais, nomes de estudos, indicações, posologia, preços, "
                    "comparativos, fontes bibliográficas e qualquer outro texto presente.\n\n"
                    "Retorne apenas o conteúdo extraído em texto corrido, sem introdução ou explicação."
                )}
            ]}]
        )
        return resp.content[0].text.strip()
    except Exception as e:
        print(f"    [Claude vision] {e}")
        return ""


def download_from_storage(client_id: str, filename: str) -> bytes | None:
    """Baixa arquivo do Storage usando client_id como pasta."""
    agent_key = os.environ.get("AGENT_API_KEY") or ANON_KEY
    path = f"{client_id}/{filename}"
    url = f"{SUPABASE_URL}/storage/v1/object/{STORAGE_BUCKET}/{path}"
    r = requests.get(url, headers={"Authorization": f"Bearer {agent_key}"}, timeout=60)
    if r.status_code == 200:
        return r.content
    return None


def load_content_library(slug: str) -> dict:
    if not slug:
        return {}
    path = ROOT_DIR / ".tmp" / f"onboarding_{slug}" / "filled" / "content_library.csv"
    if not path.exists():
        return {}
    descriptions = {}
    try:
        raw = path.read_text(encoding="utf-8").strip()
        lines = [l for l in raw.split("\n") if not l.strip().startswith("```")]
        reader = csv.DictReader(io.StringIO("\n".join(lines)))
        for row in reader:
            fname = (row.get("file_name") or "").strip()
            desc = (row.get("description_for_ai") or "").strip()
            if fname and desc:
                descriptions[fname] = desc
    except Exception as e:
        print(f"  [content_library] {e}")
    return descriptions


def get_texts_for_item(item: dict, content_lib: dict, slug: str, client_id: str) -> list[str]:
    """
    Retorna lista de chunks de texto para vetorização.
    Prioridade:
      1. Arquivo local em .tmp/received/ (sem custo de download)
      2. Download do Storage
      3. Fallback: descrição do content_library
    """
    title = item.get("title", "")
    ext = Path(title).suffix.lower()
    stem = Path(title).stem.lower()

    # ── 1. Tentar arquivo local primeiro ──
    local_path = ROOT_DIR / ".tmp" / f"onboarding_{slug}" / "received" / title if slug else None
    file_bytes = None
    media_type = None

    if local_path and local_path.exists():
        file_bytes = local_path.read_bytes()
        print(f"    [local] {title}")
    else:
        # ── 2. Download do Storage ──
        file_bytes = download_from_storage(client_id, title)
        if file_bytes:
            print(f"    [storage] {title}")

    if file_bytes:
        # Imagem → Claude vision
        if ext in IMAGE_EXTS:
            mt_map = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                      ".jfif": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
            mt = mt_map.get(ext, "image/jpeg")
            content = extract_image_content_with_claude(file_bytes, title, mt)
            if content and len(content) > 50:
                # Prefixar com nome e descrição do content_lib para contexto
                desc = content_lib.get(stem, "")
                prefix = f"Material: {stem}\n{desc}\n\n" if desc else f"Material: {stem}\n\n"
                return chunk_text(prefix + content)
        # DOCX
        elif ext in (".docx", ".doc"):
            text = extract_from_docx_bytes(file_bytes)
            if text.strip():
                return chunk_text(text)
        # PDF
        elif ext == ".pdf":
            text = extract_from_pdf_bytes(file_bytes)
            if text.strip():
                return chunk_text(text)
        # Texto puro
        elif ext in (".txt", ".md", ".csv"):
            text = file_bytes.decode("utf-8", errors="replace")
            return chunk_text(text)

    # ── 3. Fallback: content_library ──
    desc = content_lib.get(stem, "") or content_lib.get(title.lower(), "")
    if desc:
        print(f"    [content_lib fallback] {title}")
        return [f"{stem}: {desc}"]

    print(f"    [sem conteúdo] {title}")
    return [f"Material: {title} (tipo: {item.get('type', 'desconhecido')})"]


# ──────────────────────────────────────────────────────────────
# Voyage AI
# ──────────────────────────────────────────────────────────────

def generate_voyage_embeddings_batch(texts: list[str]) -> list[list[float]]:
    r = requests.post(
        "https://api.voyageai.com/v1/embeddings",
        headers={"Authorization": f"Bearer {VOYAGE_API_KEY}", "Content-Type": "application/json"},
        json={"model": EMBEDDING_MODEL, "input": [t[:4000] for t in texts]},
        timeout=60)
    r.raise_for_status()
    data = r.json()["data"]
    data.sort(key=lambda x: x["index"])
    return [d["embedding"] for d in data]


# ──────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Gera embeddings para knowledge_base_items")
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--slug", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true",
                        help="Re-processa itens já com embedding (útil após re-onboarding)")
    args = parser.parse_args()

    if not SUPABASE_URL or not ANON_KEY:
        print(json.dumps({"ok": False, "error": "SUPABASE_URL ou SUPABASE_ANON_KEY nao configurados"}))
        sys.exit(1)

    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Embeddings para client_id={args.client_id}"
          + (" [FORCE]" if args.force else ""))

    items = fetch_pending_items(args.client_id, force=args.force)
    if not items:
        print("  Nenhum item pendente. Use --force para re-processar. Encerrando.")
        return

    print(f"  {len(items)} itens.")
    content_lib = load_content_library(args.slug or "")
    print(f"  Content library: {len(content_lib)} entradas.")

    # Expandir itens em chunks (um item pode gerar múltiplos chunks)
    # Cada chunk vira um embedding — mas atualizamos o item com o texto concatenado
    # (o Voyage aceita até 4000 chars; chunks maiores são truncados)
    item_texts: list[tuple[dict, str]] = []  # (item, chunk_text)

    print("\n  Extraindo conteúdo:")
    for item in items:
        title = item.get("title", item["id"])
        print(f"  -> {title}")
        chunks = get_texts_for_item(item, content_lib, args.slug or "", args.client_id)
        # Para itens com múltiplos chunks: usar o primeiro como embedding principal
        # e concatenar todos como extracted_text (para busca full-text futura)
        full_text = "\n\n---\n\n".join(chunks)
        item_texts.append((item, full_text))
        print(f"      {len(chunks)} chunk(s), {len(full_text)} chars total")

    if args.dry_run:
        print(f"\n[DRY-RUN] {len(item_texts)} itens prontos")
        for item, text in item_texts:
            print(f"  {item.get('title','')}: {text[:150]}...")
        print(json.dumps({"dry_run": True, "items": len(item_texts)}, indent=2))
        return

    if not VOYAGE_API_KEY:
        print("  ERRO: VOYAGE_API_KEY nao configurada no .env")
        sys.exit(1)

    done, failed = [], []
    BATCH_SIZE = 3
    BATCH_WAIT = 65

    batches = [item_texts[i:i+BATCH_SIZE] for i in range(0, len(item_texts), BATCH_SIZE)]
    print(f"\n  {len(item_texts)} embeddings em {len(batches)} lote(s) (pausa {BATCH_WAIT}s entre lotes)...")

    for idx, batch in enumerate(batches):
        if idx > 0:
            print(f"  Aguardando {BATCH_WAIT}s (rate limit)...")
            time.sleep(BATCH_WAIT)

        batch_items = [b[0] for b in batch]
        batch_texts = [b[1] for b in batch]
        print(f"  Lote {idx+1}/{len(batches)}: {[i.get('title','') for i in batch_items]}")

        try:
            embeddings = generate_voyage_embeddings_batch(batch_texts)
        except Exception as e:
            print(f"  ERRO lote {idx+1}: {e}")
            for item in batch_items:
                try: mark_failed(item["id"])
                except Exception: pass
                failed.append({"id": item["id"], "title": item.get("title",""), "error": str(e)})
            continue

        for item, text, embedding in zip(batch_items, batch_texts, embeddings):
            title = item.get("title", item["id"])
            try:
                update_item(item["id"], text, embedding)
                print(f"    OK {title} ({len(embedding)} dims, {len(text)} chars)")
                done.append({"id": item["id"], "title": title})
            except Exception as e:
                print(f"    ERRO ao salvar {title}: {e}")
                try: mark_failed(item["id"])
                except Exception: pass
                failed.append({"id": item["id"], "title": title, "error": str(e)})

    status = "error" if failed and not done else "warning" if failed else "success"
    summary = f"Embeddings {args.client_id}: {len(done)} OK, {len(failed)} falhas"
    print(f"\nConcluido: {len(done)} OK, {len(failed)} falhas")
    print(json.dumps({"done": done, "failed": failed}, ensure_ascii=True, indent=2))

    import subprocess as _sp
    _sp.run(
        [sys.executable, str(ROOT_DIR / "orchestrator" / "tools" / "log_run.py"),
         "log", "--agent", "onboarding", "--status", status, "--summary", summary],
        cwd=str(ROOT_DIR), capture_output=True,
    )


if __name__ == "__main__":
    main()
