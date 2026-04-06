"""
RAG query para a Hepia.

Embeda a mensagem do médico com Voyage AI e busca os materiais mais
relevantes na base de conhecimento do cliente via pgvector (cosine similarity).

Uso como módulo:
    from hepia.tools.rag_query import query_knowledge_base
    results = query_knowledge_base(client_id="uuid", query="pergunta do médico", top_k=5)

Uso via CLI:
    python hepia/tools/rag_query.py --client-id UUID --query "pergunta" [--top-k 5]

Variáveis necessárias no .env:
    SUPABASE_URL, SUPABASE_ANON_KEY, VOYAGE_API_KEY
"""

import argparse
import json
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

# Suporte a encoding UTF-8 no Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT_DIR = Path(__file__).parent.parent.parent
load_dotenv(ROOT_DIR / ".env")

SUPABASE_URL   = os.environ.get("SUPABASE_URL", "")
ANON_KEY       = os.environ.get("SUPABASE_ANON_KEY", "")
VOYAGE_API_KEY = os.environ.get("VOYAGE_API_KEY", "")
EMBEDDING_MODEL = "voyage-3-lite"
EMBEDDING_DIMS  = 512


def _headers():
    return {
        "Authorization": f"Bearer {ANON_KEY}",
        "apikey": ANON_KEY,
        "Content-Type": "application/json",
    }


def embed_text(text: str) -> list[float]:
    """Gera embedding de um texto via Voyage AI."""
    if not VOYAGE_API_KEY:
        raise RuntimeError("VOYAGE_API_KEY não configurada no .env")

    r = requests.post(
        "https://api.voyageai.com/v1/embeddings",
        headers={
            "Authorization": f"Bearer {VOYAGE_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "input": [text[:4000]],  # Voyage lite: ~4000 chars por chunk
            "model": EMBEDDING_MODEL,
        },
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["data"][0]["embedding"]


def query_knowledge_base(
    client_id: str,
    query: str,
    top_k: int = 5,
    min_similarity: float = 0.5,
) -> list[dict]:
    """
    Busca os materiais mais relevantes para a query via pgvector.

    Retorna lista de dicts com:
        - id, title, type, extracted_text, similarity
    """
    if not query.strip():
        return []

    # Gerar embedding da query
    try:
        query_embedding = embed_text(query)
    except Exception as e:
        print(f"[rag_query] Erro ao gerar embedding: {e}", file=sys.stderr)
        return []

    # Buscar via RPC de similarity search
    # Usa a função match_knowledge_base que deve existir no schema
    # (ver 005_embeddings.sql ou criar abaixo com fallback REST)
    try:
        r = requests.post(
            f"{SUPABASE_URL}/rest/v1/rpc/match_knowledge_base",
            headers=_headers(),
            json={
                "p_client_id": client_id,
                "p_query_embedding": query_embedding,
                "p_match_count": top_k,
                "p_min_similarity": min_similarity,
            },
            timeout=30,
        )
        r.raise_for_status()
        results = r.json()
    except Exception as e:
        print(f"[rag_query] Erro na busca RPC: {e}", file=sys.stderr)
        # Fallback: retornar lista vazia — a Hepia usará resposta de fallback
        return []

    return results or []


def format_for_prompt(results: list[dict]) -> str:
    """
    Formata os resultados do RAG para inclusão no prompt do Claude.
    Retorna string formatada com os materiais encontrados.
    """
    if not results:
        return "Nenhum material relevante encontrado na base de conhecimento."

    sections = []
    for i, item in enumerate(results, 1):
        similarity_pct = round(item.get("similarity", 0) * 100, 1)
        sections.append(
            f"[Material {i}: {item.get('title', 'Sem título')} "
            f"(tipo: {item.get('type', '?')}, relevância: {similarity_pct}%)]\n"
            f"{item.get('extracted_text', '')[:2000]}"
        )

    return "\n\n---\n\n".join(sections)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="RAG query para a Hepia")
    parser.add_argument("--client-id", required=True, help="UUID do cliente")
    parser.add_argument("--query", required=True, help="Texto da pergunta")
    parser.add_argument("--top-k", type=int, default=5, help="Número de resultados (default: 5)")
    parser.add_argument("--min-similarity", type=float, default=0.5, help="Similaridade mínima (0-1)")
    args = parser.parse_args()

    results = query_knowledge_base(
        client_id=args.client_id,
        query=args.query,
        top_k=args.top_k,
        min_similarity=args.min_similarity,
    )

    if not results:
        print("Nenhum material relevante encontrado.")
    else:
        print(f"✅ {len(results)} material(is) encontrado(s):\n")
        for item in results:
            print(f"  • {item.get('title')} (similaridade: {round(item.get('similarity', 0)*100, 1)}%)")
        print("\n--- Conteúdo formatado para prompt ---\n")
        print(format_for_prompt(results))
