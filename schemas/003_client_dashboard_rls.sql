-- ============================================
-- HEAL — RLS Adicional para Dashboard Cliente
-- Execute no Supabase SQL Editor após 002_dashboard_views.sql
-- ============================================

-- campaign_doctors: client_users veem via campaign → client_id
create policy "Users see own campaign doctors" on campaign_doctors
  for select using (
    campaign_id in (
      select camp.id from campaigns camp
      join client_users cu on cu.client_id = camp.client_id
      where cu.auth_user_id = auth.uid()
    )
  );

-- onboarding_tasks: client_users veem suas tasks
create policy "Users see own onboarding tasks" on onboarding_tasks
  for select using (
    client_id in (
      select client_id from client_users
      where auth_user_id = auth.uid()
    )
  );

-- compliance_audits: client_users veem auditorias das suas conversas
create policy "Users see own compliance audits" on compliance_audits
  for select using (
    conversation_id in (
      select conv.id from conversations conv
      join client_users cu on cu.client_id = conv.client_id
      where cu.auth_user_id = auth.uid()
    )
  );

-- Habilitar RLS nas tabelas que faltam
alter table onboarding_tasks enable row level security;
alter table compliance_audits enable row level security;

-- client_users com role 'admin' podem pausar/retomar campanhas
create policy "Client admins can update campaigns" on campaigns
  for update using (
    client_id in (
      select client_id from client_users
      where auth_user_id = auth.uid()
      and role = 'admin'
    )
  )
  with check (
    client_id in (
      select client_id from client_users
      where auth_user_id = auth.uid()
      and role = 'admin'
    )
  );

-- Função para obter client_id do usuário autenticado
create or replace function get_my_client_id()
returns uuid as $$
  select client_id from client_users
  where auth_user_id = auth.uid()
  limit 1;
$$ language sql security definer stable;
