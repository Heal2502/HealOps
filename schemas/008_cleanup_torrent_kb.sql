-- ============================================================
-- Cleanup: remove KB items duplicados do cliente Torrent
-- (títulos sem extensão que têm duplicata com extensão)
-- e reseta itens "failed" para "pending".
-- ============================================================

-- 1. Apagar duplicatas SEM extensão onde existe uma COM extensão
DELETE FROM knowledge_base_items
WHERE client_id = '0aeb7166-ab3e-451b-a557-5f86f2da69e2'
  AND title NOT LIKE '%.%'
  AND EXISTS (
    SELECT 1 FROM knowledge_base_items k2
    WHERE k2.client_id = '0aeb7166-ab3e-451b-a557-5f86f2da69e2'
      AND k2.title LIKE (knowledge_base_items.title || '.%')
  );

-- 2. Resetar itens "failed" para "pending" (vão ser reprocessados)
UPDATE knowledge_base_items
SET embedding_status = 'pending',
    has_embedding     = false
WHERE client_id = '0aeb7166-ab3e-451b-a557-5f86f2da69e2'
  AND embedding_status = 'failed';
