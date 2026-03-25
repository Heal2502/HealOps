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
-- (sem client_users)
-- ============================================
create or replace function get_my_client_id()
returns uuid as 1673
  select id from clients
  where user_id = auth.uid()
  limit 1;
1673 language sql security definer stable;

-- ============================================
-- CLIENTS: usuario ve apenas seu proprio registro
-- ============================================
create policy Users see own client on clients
  for select using (
    user_id = auth.uid()
  );

-- ============================================
-- CAMPAIGNS: usuarios veem campanhas do seu client
-- ============================================
create policy Users see own campaigns on campaigns
  for select using (
    client_id = get_my_client_id()
  );

-- Admins (via user_roles) podem pausar/retomar campanhas
create policy Client admins can update campaigns on campaigns
  for update using (
    client_id = get_my_client_id()
    and exists (
      select 1 from user_roles
      where user_id = auth.uid()
      and role = 'admin'
    )
  )
  with check (
    client_id = get_my_client_id()
    and exists (
      select 1 from user_roles
      where user_id = auth.uid()
      and role = 'admin'
    )
  );

-- ============================================
-- DOCTORS: usuarios veem medicos do seu client
-- ============================================
create policy Users see own doctors on doctors
  for select using (
    client_id = get_my_client_id()
  );

-- ============================================
-- MESSAGES: usuarios veem mensagens do seu client
-- ============================================
create policy Users see own messages on messages
  for select using (
    client_id = get_my_client_id()
  );

-- ============================================
-- COMPLIANCE LOGS: usuarios veem logs do seu client
-- (NAO existe compliance_audits em producao)
-- ============================================
create policy Users see own compliance logs on compliance_logs
  for select using (
    client_id = get_my_client_id()
  );

-- ============================================
-- KNOWLEDGE BASE ITEMS: usuarios veem materiais do seu client
-- (NAO existe knowledge_base em producao)
-- ============================================
create policy Users see own knowledge base items on knowledge_base_items
  for select using (
    client_id = get_my_client_id()
  );

-- ============================================
-- ONBOARDING TASKS: usuarios veem tasks do seu client
-- ============================================
create policy Users see own onboarding tasks on onboarding_tasks
  for select using (
    client_id = get_my_client_id()
  );