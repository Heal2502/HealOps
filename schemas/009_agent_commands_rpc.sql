-- 009_agent_commands_rpc.sql
-- RPC SECURITY DEFINER para o bot Discord ler agent_commands pendentes
-- sem precisar de service_role_key. Rode no SQL Editor do Supabase.

create or replace function get_pending_onboarding_commands()
returns table (
  id          uuid,
  client_id   uuid,
  payload     jsonb,
  created_at  timestamptz
)
language sql
security definer
stable
as $$
  select id, client_id, payload, created_at
  from   agent_commands
  where  command_type = 'run_onboarding'
    and  status       = 'pending'
  order  by created_at asc;
$$;

grant execute on function get_pending_onboarding_commands() to anon, authenticated;
