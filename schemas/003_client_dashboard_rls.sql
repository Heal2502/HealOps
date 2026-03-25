-- ============================================
-- HEAL -- RLS para Dashboard Cliente
-- Modelo de auth de producao:
--   clients.user_id = auth.uid()  (sem client_users)
--   roles via user_roles (user_id, role)
-- Execute no Supabase SQL Editor apos 002_dashboard_views.sql
-- ============================================

-- Habilitar RLS nas tabelas do dashboard
alter table clients enable row level security;
alter table campaigns enable row level security;
alter table doctors enable row level security;
alter table messages enable row level security;
alter table compliance_logs enable row level security;
alter table knowledge_base_items enable row level security;
alter table onboarding_tasks enable row level security;

-- ============================================
-- FUNCAO AUXILIAR
-- Retorna o client_id do usuario autenticado via clients.user_id
-- ============================================
create or replace function get_my_client_id()
returns uuid as $$
  select id from clients
  where user_id = auth.uid()
  limit 1;
$$ language sql security definer stable;

-- CLIENTS
create policy "Users see own client" on clients
  for select using (user_id = auth.uid());

-- CAMPAIGNS
create policy "Users see own campaigns" on campaigns
  for select using (client_id = get_my_client_id());

create policy "Client admins can update campaigns" on campaigns
  for update using (
    client_id = get_my_client_id()
    and exists (select 1 from user_roles where user_id = auth.uid() and role = 'admin')
  )
  with check (
    client_id = get_my_client_id()
    and exists (select 1 from user_roles where user_id = auth.uid() and role = 'admin')
  );

-- DOCTORS
create policy "Users see own doctors" on doctors
  for select using (client_id = get_my_client_id());

-- MESSAGES
create policy "Users see own messages" on messages
  for select using (client_id = get_my_client_id());

-- COMPLIANCE_LOGS
create policy "Users see own compliance logs" on compliance_logs
  for select using (client_id = get_my_client_id());

-- KNOWLEDGE_BASE_ITEMS
create policy "Users see own knowledge base items" on knowledge_base_items
  for select using (client_id = get_my_client_id());

-- ONBOARDING_TASKS
create policy "Users see own onboarding tasks" on onboarding_tasks
  for select using (client_id = get_my_client_id());
