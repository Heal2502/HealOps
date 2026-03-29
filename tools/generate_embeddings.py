"""
Pipeline de embeddings para RAG da Hepia.
Uso: python tools/generate_embeddings.py --client-id UUID --slug SLUG [--dry-run]
Variaveis: SUPABASE_URL, AGENT_API_KEY, VOYAGE_API_KEY
"""

import sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

import argparse, csv, io, json, os, sys, time
from datetime import datetime, timezone
from pathlib import Path
import requests
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).parent.parent
load_dotenv(ROOT_DIR / ".env")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
# PostgREST RPC usa anon key — SECURITY DEFINER bypassa RLS no SQL
ANON_KEY = os.environ.get("SUPABASE_ANON_KEY", "")
VOYAGE_API_KEY = os.environ.get("VOYAGE_API_KEY", "")
STORAGE_BUCKET = "materials"
EMBEDDING_MODEL = "voyage-3-lite"


def rpc_headers():
    return {"Authorization": f"Bearer {ANON_KEY}", "apikey": ANON_KEY,
            "Content-Type": "application/json"}


def storage_headers():
    # Storage usa anon key normalmente (bucket público) ou Bearer
    return {"Authorization": f"Bearer {ANON_KEY}"}


def fetch_pending_items(client_id):
    """Via RPC SECURITY DEFINER — bypassa RLS."""
    r = requests.post(
        f"{SUPABASE_URL}/rest/v1/rpc/get_pending_kb_items",
        headers=rpc_headers(),
        json={"p_client_id": client_id},
        timeout=30)
    r.raise_for_status()
    return r.json()


def update_item(item_id, extracted_text, embedding):
    """Via RPC SECURITY DEFINER — bypassa RLS."""
    r = requests.post(
        f"{SUPABASE_URL}/rest/v1/rpc/update_kb_item_embedding",
        headers=rpc_headers(),
        json={
            "p_item_id": item_id,
            "p_extracted_text": extracted_text,
            "p_embedding": embedding,
            "p_status": "done",
        },
        timeout=30)
    r.raise_for_status()


def mark_failed(item_id):
    requests.post(
        f"{SUPABASE_URL}/rest/v1/rpc/mark_kb_item_failed",
        headers=rpc_headers(),
        json={"p_item_id": item_id},
        timeout=30)


def download_bytes(storage_path):
    for prefix in ("client-materials/", f"{STORAGE_BUCKET}/"):
        if storage_path.startswith(prefix):
            storage_path = storage_path[len(prefix):]
            break
    for marker in (f"/object/public/{STORAGE_BUCKET}/", f"/object/{STORAGE_BUCKET}/"):
        if marker in storage_path:
            storage_path = storage_path.split(marker, 1)[1]
            break
    url = f"{SUPABASE_URL}/storage/v1/object/public/{STORAGE_BUCKET}/{storage_path}"
    r = requests.get(url, timeout=60)
    if r.status_code == 200:
        return r.content
    # Fallback com auth
    r = requests.get(url.replace("/public/", "/"), headers=storage_headers(), timeout=60)
    return r.content if r.status_code == 200 else None


def extract_from_pdf(data):
    try:
        import pdfplumber
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            pages = [p.extract_text() or "" for p in pdf.pages[:20]]
        return "\n".join(pages).strip()[:8000]
    except Exception as e:
        print(f"  [PDF] {e}")
        return ""


def extract_from_docx(data):
    try:
        import docx
        doc = docx.Document(io.BytesIO(data))
        text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        return text.strip()[:8000]
    except Exception as e:
        print(f"  [DOCX] {e}")
        return ""


def load_content_library(slug):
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


def get_text_for_item(item, content_lib, slug=None):
    title = item.get("title", "")
    file_url = item.get("file_url", "")
    ext = Path(title).suffix.lower().lstrip(".")
    stem = Path(title).stem.lower()

    # 1. Template local preenchido — texto completo (melhor fonte para RAG)
    if file_url.startswith("templates/") and slug:
        local_path = ROOT_DIR / ".tmp" / f"onboarding_{slug}" / "filled" / title
        if local_path.exists():
            return local_path.read_text(encoding="utf-8", errors="replace")[:8000]

    # 2. PDF/DOCX — extrair texto do arquivo no Storage
    if ext in ("pdf", "docx", "doc") and file_url:
        data = download_bytes(file_url)
        if data:
            text = extract_from_pdf(data) if ext == "pdf" else extract_from_docx(data)
            if text and len(text) > 100:
                return text

    # 3. Fallback: descrição do content_library.csv
    desc = content_lib.get(stem, "") or content_lib.get(title.lower(), "")
    if desc:
        return f"{stem}: {desc}"

    return f"Material: {title} (tipo: {item.get('type', 'desconhecido')})"


def generate_voyage_embeddings_batch(texts):
    """Gera embeddings para uma lista de textos em uma única chamada (evita rate limit)."""
    r = requests.post(
        "https://api.voyageai.com/v1/embeddings",
        headers={"Authorization": f"Bearer {VOYAGE_API_KEY}", "Content-Type": "application/json"},
        json={"model": EMBEDDING_MODEL, "input": [t[:4000] for t in texts]},
        timeout=60)
    r.raise_for_status()
    data = r.json()["data"]
    # Ordenar por index para garantir correspondência
    data.sort(key=lambda x: x["index"])
    return [d["embedding"] for d in data]


def main():
    parser = argparse.ArgumentParser(description="Gera embeddings para knowledge_base_items pendentes")
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--slug", default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not SUPABASE_URL or not ANON_KEY:
        print(json.dumps({"ok": False, "error": "SUPABASE_URL ou SUPABASE_ANON_KEY nao configurados"}))
        sys.exit(1)

    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Embeddings para client_id={args.client_id}")
    items = fetch_pending_items(args.client_id)
    if not items:
        print("  Nenhum item pendente. Encerrando.")
        return

    print(f"  {len(items)} itens pendentes.")
    content_lib = load_content_library(args.slug or "")
    print(f"  Content library: {len(content_lib)} entradas.")
    done, failed = [], []

    if args.dry_run:
        for item in items:
            title = item.get("title", item["id"])
            text = get_text_for_item(item, content_lib, slug=args.slug)
            print(f"  -> {title}: {text[:120]}...")
            done.append({"title": title, "text_preview": text[:200]})
        label = "[DRY-RUN] "
        print(f"{label}Concluido: {len(done)} OK, {len(failed)} falhas")
        print(json.dumps({"done": done, "failed": failed, "dry_run": True}, ensure_ascii=True, indent=2))
        return

    if not VOYAGE_API_KEY:
        print("  ERRO: VOYAGE_API_KEY nao configurada no .env")
        sys.exit(1)

    # Coletar textos de todos os itens
    texts = []
    for item in items:
        title = item.get("title", item["id"])
        text = get_text_for_item(item, content_lib, slug=args.slug)
        texts.append(text)
        print(f"  -> {title} ({len(text)} chars)")

    # Processar em lotes de 3 (Voyage AI free tier: 3 RPM)
    BATCH_SIZE = 3
    BATCH_WAIT = 65  # segundos entre lotes
    chunks = [list(zip(items[i:i+BATCH_SIZE], texts[i:i+BATCH_SIZE]))
              for i in range(0, len(items), BATCH_SIZE)]

    print(f"\n  {len(items)} embeddings em {len(chunks)} lote(s) de até {BATCH_SIZE} (pausa {BATCH_WAIT}s entre lotes)...")

    for chunk_idx, chunk in enumerate(chunks):
        if chunk_idx > 0:
            print(f"  Aguardando {BATCH_WAIT}s (rate limit)...")
            time.sleep(BATCH_WAIT)

        chunk_items = [c[0] for c in chunk]
        chunk_texts = [c[1] for c in chunk]
        print(f"  Lote {chunk_idx+1}/{len(chunks)}: {[i.get('title','') for i in chunk_items]}")

        try:
            embeddings = generate_voyage_embeddings_batch(chunk_texts)
        except Exception as e:
            print(f"  ERRO lote {chunk_idx+1}: {e}")
            for item in chunk_items:
                try: mark_failed(item["id"])
                except Exception: pass
                failed.append({"id": item["id"], "title": item.get("title", ""), "error": str(e)})
            continue

        for item, text, embedding in zip(chunk_items, chunk_texts, embeddings):
            title = item.get("title", item["id"])
            try:
                update_item(item["id"], text, embedding)
                print(f"    OK {title} ({len(embedding)} dims)")
                done.append({"id": item["id"], "title": title})
            except Exception as e:
                print(f"    ERRO ao salvar {title}: {e}")
                try: mark_failed(item["id"])
                except Exception: pass
                failed.append({"id": item["id"], "title": title, "error": str(e)})

    status = "error" if failed and not done else "warning" if failed else "success"
    summary = f"Embeddings {args.client_id}: {len(done)} OK, {len(failed)} falhas"
    print(f"Concluido: {len(done)} OK, {len(failed)} falhas")
    print(json.dumps({"done": done, "failed": failed, "dry_run": args.dry_run}, ensure_ascii=True, indent=2))

    if not args.dry_run:
        import subprocess as _sp
        _sp.run(
            [sys.executable, str(ROOT_DIR / "orchestrator" / "tools" / "log_run.py"),
             "log", "--agent", "onboarding", "--status", status, "--summary", summary],
            cwd=str(ROOT_DIR), capture_output=True,
        )


if __name__ == "__main__":
    main()
