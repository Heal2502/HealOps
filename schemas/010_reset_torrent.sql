-- 010_reset_torrent.sql
-- Reset completo do cliente Torrent para novo onboarding.
-- Rode no SQL Editor do Supabase.
-- client_id: 0aeb7166-ab3e-451b-a557-5f86f2da69e2

do $$
declare
  v_client_id uuid := '0aeb7166-ab3e-451b-a557-5f86f2da69e2';
begin

  -- 1. Knowledge base (embeddings, materiais)
  delete from knowledge_base_items where client_id = v_client_id;

  -- 2. Mensagens
  delete from messages where client_id = v_client_id;

  -- 3. Médicos
  delete from doctors where client_id = v_client_id;

  -- 4. Campanhas
  delete from campaigns where client_id = v_client_id;

  -- 5. Checklist de onboarding
  delete from onboarding_tasks where client_id = v_client_id;

  -- 6. Submissions de onboarding
  delete from onboarding_submissions where client_id = v_client_id;

  -- 7. Fila de comandos do agente
  delete from agent_commands where client_id = v_client_id;

  -- 8. Logs de execução do agente
  delete from agent_runs where client_id = v_client_id;

  -- NÃO apaga o registro em `clients` — preserva o client_id e o usuário autenticado,
  -- para o cliente conseguir logar no Lovable e fazer o novo upload.

  raise notice 'Reset Torrent concluído. Cliente preservado para novo login.';
end;
$$;
