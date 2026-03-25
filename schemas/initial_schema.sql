-- ============================================
-- HEAL -- Schema Inicial do Supabase
-- Reflete o schema de producao real.
-- Tabelas: agent_commands, agent_runs, campaigns, clients,
--   compliance_logs, doctors, knowledge_base_items, leads, messages,
--   onboarding_tasks, user_roles
-- Execute este SQL no Supabase SQL Editor.
-- ============================================

create extension if not exists "uuid-ossp";

-- LEADS
create table if not exists leads (
  id uuid primary key default uuid_generate_v4(),
  name text,
  email text,
  phone text,
  company text,
  status text,
  scheduled_at timestamptz,
  notes text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- CLIENTS (auth via clients.user_id = auth.uid(), sem client_users)
create table if not exists clients (
  id uuid primary key default uuid_generate_v4(),
  user_id uuid references auth.users(id),
  name text not null,
  slug text,
  logo_url text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- USER ROLES
create table if not exists user_roles (
  id uuid primary key default uuid_generate_v4(),
  user_id uuid references auth.users(id),
  role text,
  campaign_id uuid
);

-- CAMPAIGNS
create table if not exists campaigns (
  id uuid primary key default uuid_generate_v4(),
  client_id uuid not null references clients(id) on delete cascade,
  name text not null,
  description text,
  status text not null default 'draft',
  started_at timestamptz,
  ended_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- DOCTORS (sem campaign_doctors, vinculo via doctors.campaign_id)
create table if not exists doctors (
  id uuid primary key default uuid_generate_v4(),
  client_id uuid not null references clients(id) on delete cascade,
  campaign_id uuid references campaigns(id),
  name text not null,
  crm text,
  specialty text,
  city text,
  state text,
  category text,
  status text not null default 'pending',
  opted_out boolean not null default false,
  onboarded_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- MESSAGES
create table if not exists messages (
  id uuid primary key default uuid_generate_v4(),
  client_id uuid not null references clients(id) on delete cascade,
  campaign_id uuid references campaigns(id),
  doctor_id uuid references doctors(id),
  channel text,
  direction text not null,
  content text,
  status text,
  sent_at timestamptz,
  delivered_at timestamptz,
  read_at timestamptz,
  replied_at timestamptz,
  response_time_seconds integer,
  created_at timestamptz not null default now()
);

-- COMPLIANCE LOGS (NAO existe compliance_audits em producao)
-- severity: low / medium / high
create table if not exists compliance_logs (
  id uuid primary key default uuid_generate_v4(),
  client_id uuid not null references clients(id) on delete cascade,
  campaign_id uuid references campaigns(id),
  doctor_id uuid references doctors(id),
  category text,
  description text,
  severity text not null check (severity in ('low', 'medium', 'high')),
  logged_at timestamptz not null default now(),
  created_at timestamptz not null default now()
);

-- KNOWLEDGE BASE ITEMS (NAO existe knowledge_base em producao)
create table if not exists knowledge_base_items (
  id uuid primary key default uuid_generate_v4(),
  client_id uuid not null references clients(id) on delete cascade,
  title text not null,
  type text,
  file_url text,
  has_embedding boolean not null default false,
  embedding_status text not null default 'pending',
  last_synced_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- ONBOARDING TASKS
create table if not exists onboarding_tasks (
  id uuid primary key default uuid_generate_v4(),
  client_id uuid not null references clients(id) on delete cascade,
  title text not null,
  description text,
  status text not null default 'pending',
  completed_at timestamptz,
  sort_order integer,
  created_at timestamptz not null default now()
);

-- AGENT RUNS
create table if not exists agent_runs (
  id uuid primary key default uuid_generate_v4(),
  client_id uuid references clients(id),
  agent_name text not null,
  action text not null,
  status text not null,
  details jsonb,
  started_at timestamptz not null default now(),
  completed_at timestamptz,
  error_message text
);

-- AGENT COMMANDS
create table if not exists agent_commands (
  id uuid primary key default uuid_generate_v4(),
  client_id uuid references clients(id),
  command_type text not null,
  payload jsonb,
  status text not null default 'pending',
  result jsonb,
  created_at timestamptz not null default now(),
  completed_at timestamptz
);

-- INDICES
create index if not exists idx_clients_user on clients(user_id);
create index if not exists idx_campaigns_client on campaigns(client_id);
create index if not exists idx_campaigns_status on campaigns(status);
create index if not exists idx_doctors_client on doctors(client_id);
create index if not exists idx_doctors_campaign on doctors(campaign_id);
create index if not exists idx_doctors_status on doctors(status);
create index if not exists idx_messages_client on messages(client_id);
create index if not exists idx_messages_campaign on messages(campaign_id);
create index if not exists idx_messages_doctor on messages(doctor_id);
create index if not exists idx_messages_sent_at on messages(sent_at);
create index if not exists idx_compliance_logs_client on compliance_logs(client_id);
create index if not exists idx_compliance_logs_severity on compliance_logs(severity);
create index if not exists idx_compliance_logs_logged_at on compliance_logs(logged_at);
create index if not exists idx_kb_items_client on knowledge_base_items(client_id);
create index if not exists idx_kb_items_embedding_status on knowledge_base_items(embedding_status);
create index if not exists idx_onboarding_client on onboarding_tasks(client_id);
create index if not exists idx_agent_runs_client on agent_runs(client_id);
create index if not exists idx_agent_runs_agent on agent_runs(agent_name);
create index if not exists idx_agent_runs_started on agent_runs(started_at);
create index if not exists idx_agent_commands_client on agent_commands(client_id);
create index if not exists idx_agent_commands_status on agent_commands(status);
create index if not exists idx_leads_status on leads(status);

-- TRIGGERS
create or replace function update_updated_at()
returns trigger as $$
begin
  new.updated_at = now();
  return new;
end;
$$ language plpgsql;

create trigger set_updated_at before update on clients
  for each row execute function update_updated_at();
create trigger set_updated_at before update on campaigns
  for each row execute function update_updated_at();
create trigger set_updated_at before update on doctors
  for each row execute function update_updated_at();
create trigger set_updated_at before update on knowledge_base_items
  for each row execute function update_updated_at();
create trigger set_updated_at before update on leads
  for each row execute function update_updated_at();