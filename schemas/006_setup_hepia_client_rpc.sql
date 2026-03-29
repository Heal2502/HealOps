-- ============================================================
-- Migration 006: RPC setup_hepia_client
-- Função chamada pelo agente Python via anon key.
-- SECURITY DEFINER permite contornar RLS (roda como postgres).
-- Chamada via: POST /rest/v1/rpc/setup_hepia_client
-- ============================================================

CREATE OR REPLACE FUNCTION public.setup_hepia_client(
  p_slug            text,
  p_campaign_name   text    DEFAULT NULL,
  p_product_summary text    DEFAULT NULL,
  p_materials       jsonb   DEFAULT '[]'::jsonb,
  p_doctors         jsonb   DEFAULT '[]'::jsonb
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_client_id   uuid;
  v_client_name text;
  v_campaign_id uuid;
  v_kb_count    int := 0;
  v_doc_count   int := 0;
  v_mat         jsonb;
  v_doc         jsonb;
BEGIN
  -- 1. Resolver cliente pelo slug
  SELECT id, name INTO v_client_id, v_client_name
  FROM clients WHERE slug = p_slug;

  IF v_client_id IS NULL THEN
    RETURN jsonb_build_object(
      'ok', false,
      'error', 'Cliente não encontrado: ' || p_slug
    );
  END IF;

  -- 2. Inserir knowledge_base_items (idempotente por título)
  FOR v_mat IN SELECT value FROM jsonb_array_elements(p_materials)
  LOOP
    IF NOT EXISTS (
      SELECT 1 FROM knowledge_base_items
      WHERE client_id = v_client_id
        AND lower(title) = lower(v_mat->>'title')
    ) THEN
      INSERT INTO knowledge_base_items
        (client_id, title, type, file_url, has_embedding, embedding_status)
      VALUES (
        v_client_id,
        v_mat->>'title',
        v_mat->>'type',
        v_mat->>'file_url',
        false,
        'pending'
      );
      v_kb_count := v_kb_count + 1;
    END IF;
  END LOOP;

  -- 3. Criar campanha draft (idempotente)
  SELECT id INTO v_campaign_id
  FROM campaigns
  WHERE client_id = v_client_id AND status = 'draft'
  ORDER BY created_at DESC
  LIMIT 1;

  IF v_campaign_id IS NULL THEN
    INSERT INTO campaigns (client_id, name, description, status)
    VALUES (
      v_client_id,
      COALESCE(p_campaign_name, 'Campanha ' || v_client_name),
      left(COALESCE(p_product_summary, ''), 500),
      'draft'
    )
    RETURNING id INTO v_campaign_id;
  END IF;

  -- 4. Inserir médicos (opcional)
  FOR v_doc IN SELECT value FROM jsonb_array_elements(p_doctors)
  LOOP
    INSERT INTO doctors
      (client_id, campaign_id, name, crm, specialty, state, status, opted_out)
    VALUES (
      v_client_id,
      v_campaign_id,
      v_doc->>'name',
      NULLIF(v_doc->>'crm', ''),
      NULLIF(v_doc->>'specialty', ''),
      NULLIF(v_doc->>'state', ''),
      COALESCE(NULLIF(v_doc->>'status', ''), 'pending'),
      COALESCE((v_doc->>'opted_out')::boolean, false)
    );
    v_doc_count := v_doc_count + 1;
  END LOOP;

  RETURN jsonb_build_object(
    'ok',             true,
    'client_id',      v_client_id,
    'slug',           p_slug,
    'campaign_id',    v_campaign_id,
    'kb_items_count', v_kb_count,
    'doctors_count',  v_doc_count
  );
END;
$$;

-- Permitir chamada pelo agente (anon key e authenticated)
GRANT EXECUTE ON FUNCTION public.setup_hepia_client TO anon;
GRANT EXECUTE ON FUNCTION public.setup_hepia_client TO authenticated;
