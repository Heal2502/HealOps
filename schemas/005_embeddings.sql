-- ============================================
-- HEAL -- Pipeline de Embeddings para RAG
-- Adiciona suporte a pgvector na tabela knowledge_base_items.
-- Execute no Supabase SQL Editor apos 004_onboarding_hub.sql
-- ============================================

-- 1. Habilitar extensao pgvector
create extension if not exists vector;

-- 2. Adicionar coluna de texto extraido (gerado por Claude Vision ou pdfplumber)
alter table knowledge_base_items
  add column if not exists extracted_text text;

-- 3. Adicionar coluna de embedding (voyage-3-lite = 1024 dims)
alter table knowledge_base_items
  add column if not exists embedding vector(1024);

-- 4. Indice HNSW para busca de similaridade por coseno
create index if not exists idx_kb_items_embedding
  on knowledge_base_items
  using hnsw (embedding vector_cosine_ops);
