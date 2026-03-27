"""
Pipeline de embeddings para RAG da Hepia.
Uso: python tools/generate_embeddings.py --client-id UUID --slug SLUG [--dry-run]
Variaveis: SUPABASE_URL, AGENT_API_KEY, VOYAGE_API_KEY
"""
import argparse, csv, io, json, os, sys, time
from datetime import datetime, timezone
from pathlib import Path
import requests
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).parent.parent
load_dotenv(ROOT_DIR / ".env")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_ANON_KEY", "")
VOYAGE_API_KEY = os.environ.get("VOYAGE_API_KEY", "")
STORAGE_BUCKET = "materials"
EMBEDDING_MODEL = "voyage-3-lite"


def sb_headers():
    return {"Authorization": f"Bearer {SERVICE_KEY}", "apikey": SERVICE_KEY,
            "Content-Type": "application/json", "Prefer": "return=representation"}


def fetch_pending_items(client_id):
    r = requests.get(
        f"{SUPABASE_URL}/rest/v1/knowledge_base_items",
        headers=sb_headers(),
        params={"client_id": f"eq.{client_id}", "embedding_status": "eq.pending",
                "select": "id,title,type,file_url"},
        timeout=30)
    r.raise_for_status()
    return r.json()


def update_item(item_id, extracted_text, embedding):
    now = datetime.now(timezone.utc).isoformat()
    r = requests.patch(
        f"{SUPABASE_URL}/rest/v1/knowledge_base_items?id=eq.{item_id}",
        headers=sb_headers(),
        json={"extracted_text": extracted_text, "embedding": embedding,
              "embedding_status": "done", "has_embedding": True, "last_synced_at": now},
        timeout=30)
    r.raise_for_status()


def mark_failed(item_id):
    requests.patch(
        f"{SUPABASE_URL}/rest/v1/knowledge_base_items?id=eq.{item_id}",
        headers=sb_headers(), json={"embedding_status": "failed"}, timeout=30)


def download_bytes(storage_path):
    for prefix in ("client-materials/", f"{STORAGE_BUCKET}/"):
        if storage_path.startswith(prefix):
            storage_path = storage_path[len(prefix):]
            break
    for marker in (f"/object/public/{STORAGE_BUCKET}/", f"/object/{STORAGE_BUCKET}/"):
        if marker in storage_path:
            storage_path = storage_path.split(marker, 1)[1]
            break
    url = f"{SUPABASE_URL}/storage/v1/object/{STORAGE_BUCKET}/{storage_path}"
    r = requests.get(url, headers={"Authorization": f"Bearer {SERVICE_KEY}"}, timeout=60)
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


def get_text_for_item(item, content_lib):
    title = item.get("title", "")
    file_url = item.get("file_url", "")
    ext = Path(title).suffix.lower().lstrip(".")
    prefix = Path(title).stem.lower()
    desc = content_lib.get(prefix, "")
    if desc:
        return f"{prefix}: {desc}"
    if ext in ("pdf", "docx", "doc") and file_url:
        data = download_bytes(file_url)
        if data:
            text = extract_from_pdf(data) if ext == "pdf" else extract_from_docx(data)
            if text:
                return text
    return f"Material: {title} (tipo: {item.get('type', 'desconhecido')})"


def generate_voyage_embedding(text):
    r = requests.post(
        "https://api.voyageai.com/v1/embeddings",
        headers={"Authorization": f"Bearer {VOYAGE_API_KEY}", "Content-Type": "application/json"},
        json={"model": EMBEDDING_MODEL, "input": [text[:4000]]},
        timeout=30)
    r.raise_for_status()
    return r.json()["data"][0]["embedding"]


def main():
    parser = argparse.ArgumentParser(description="Gera embeddings para knowledge_base_items pendentes")
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--slug", default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not SUPABASE_URL or not SERVICE_KEY:
        print(json.dumps({"ok": False, "error": "SUPABASE_URL ou SERVICE_KEY nao configurados"}))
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

    for item in items:
        title = item.get("title", item["id"])
        print(f"  -> {title}")
        text = get_text_for_item(item, content_lib)
        print(f"     texto ({len(text)} chars): {text[:120]}...")
        if args.dry_run:
            done.append({"title": title, "text_preview": text[:200]})
            continue
        if not VOYAGE_API_KEY:
            print("  ERRO: VOYAGE_API_KEY nao configurada no .env")
            sys.exit(1)
        try:
            embedding = generate_voyage_embedding(text)
            update_item(item["id"], text, embedding)
            print(f"     OK {len(embedding)} dims")
            done.append({"id": item["id"], "title": title})
            time.sleep(0.2)
        except Exception as e:
            print(f"     ERRO: {e}")
            try:
                mark_failed(item["id"])
            except Exception:
                pass
            failed.append({"id": item["id"], "title": title, "error": str(e)})

    label = "[DRY-RUN] " if args.dry_run else ""
    print(f"{label}Concluido: {len(done)} OK, {len(failed)} falhas")
    print(json.dumps({"done": done, "failed": failed, "dry_run": args.dry_run}, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
