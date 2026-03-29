-- ============================================================
-- Migration 007: RPCs SECURITY DEFINER para agente Python
-- Permite que o agente use anon key para operações que precisam
-- contornar RLS (embeddings, status de onboarding).
-- ============================================================

-- 1. pgvector (idempotente)
create extension if not exists vector;

-- 2. Colunas de embedding em knowledge_base_items (idempotente)
alter table knowledge_base_items
  add column if not exists extracted_text text;

alter table knowledge_base_items
  add column if not exists embedding vector(512);

create index if not exists idx_kb_items_embedding
  on knowledge_base_items
  using hnsw (embedding vector_cosine_ops);

-- ============================================================
-- RPC: buscar itens pendentes de embedding de um cliente
-- ============================================================
create or replace function public.get_pending_kb_items(p_client_id uuid)
returns table (id uuid, title text, type text, file_url text)
language sql
security definer
set search_path = public
as $$
  select id, title, type, file_url
  from knowledge_base_items
  where client_id = p_client_id
    and embedding_status = 'pending';
$$;

grant execute on function public.get_pending_kb_items to anon, authenticated;

-- ============================================================
-- RPC: salvar embedding de um item
-- ============================================================
create or replace function public.update_kb_item_embedding(
  p_item_id       uuid,
  p_extracted_text text,
  p_embedding     float8[],
  p_status        text default 'done'
)
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
  update knowledge_base_items
  set
    extracted_text  = p_extracted_text,
    embedding       = p_embedding::vector,
    embedding_status = p_status,
    has_embedding   = (p_status = 'done'),
    last_synced_at  = now()
  where id = p_item_id;
end;
$$;

grant execute on function public.update_kb_item_embedding to anon, authenticated;

-- ============================================================
-- RPC: marcar item de embedding como failed
-- ============================================================
create or replace function public.mark_kb_item_failed(p_item_id uuid)
returns void
language sql
security definer
set search_path = public
as $$
  update knowledge_base_items
  set embedding_status = 'failed'
  where id = p_item_id;
$$;

grant execute on function public.mark_kb_item_failed to anon, authenticated;

-- ============================================================
-- RPC: concluir onboarding (corrige status "falhou" no dashboard)
-- Marca agent_command + onboarding_submission como completed.
-- ============================================================
create or replace function public.complete_onboarding(p_slug text)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_client_id   uuid;
  v_command_id  uuid;
  v_submission_id uuid;
  v_now         timestamptz := now();
begin
  -- Resolver client_id pelo slug
  select id into v_client_id from clients where slug = p_slug;
  if v_client_id is null then
    return jsonb_build_object('ok', false, 'error', 'cliente nao encontrado: ' || p_slug);
  end if;

  -- Encontrar o agent_command mais recente deste cliente (qualquer status exceto 'completed')
  select id into v_command_id
  from agent_commands
  where client_id = v_client_id
    and command_type = 'run_onboarding'
    and status != 'completed'
  order by created_at desc
  limit 1;

  if v_command_id is not null then
    update agent_commands
    set status = 'completed', completed_at = v_now
    where id = v_command_id;

    -- Atualizar onboarding_submission vinculada
    update onboarding_submissions
    set status = 'completed', completed_at = v_now, error_message = null
    where agent_command_id = v_command_id;
  end if;

  return jsonb_build_object(
    'ok', true,
    'slug', p_slug,
    'client_id', v_client_id,
    'command_id', v_command_id
  );
end;
$$;

grant execute on function public.complete_onboarding to anon, authenticated;
