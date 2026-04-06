-- ============================================================
-- Migration 013: RPC match_knowledge_base para RAG da Hepia
-- Busca materiais por similaridade vetorial (pgvector).
-- Execute no Supabase SQL Editor apos 012_whatsapp_conversations.sql
-- ============================================================

-- Função de similarity search com pgvector
-- Chamada por hepia/tools/rag_query.py
CREATE OR REPLACE FUNCTION public.match_knowledge_base(
  p_client_id       uuid,
  p_query_embedding vector(512),
  p_match_count     int     DEFAULT 5,
  p_min_similarity  float   DEFAULT 0.5
)
RETURNS TABLE (
  id             uuid,
  title          text,
  type           text,
  extracted_text text,
  similarity     float
)
LANGUAGE sql
STABLE
AS $$
  SELECT
    kbi.id,
    kbi.title,
    kbi.type,
    kbi.extracted_text,
    1 - (kbi.embedding <=> p_query_embedding) AS similarity
  FROM knowledge_base_items kbi
  WHERE
    kbi.client_id = p_client_id
    AND kbi.has_embedding = true
    AND kbi.embedding IS NOT NULL
    AND 1 - (kbi.embedding <=> p_query_embedding) >= p_min_similarity
  ORDER BY kbi.embedding <=> p_query_embedding
  LIMIT p_match_count;
$$;

-- Permitir chamada com anon key (agente usa SUPABASE_ANON_KEY)
GRANT EXECUTE ON FUNCTION public.match_knowledge_base TO anon;
GRANT EXECUTE ON FUNCTION public.match_knowledge_base TO authenticated;
