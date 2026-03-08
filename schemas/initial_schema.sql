-- ============================================
-- HEAL — Schema Inicial do Supabase
-- Execute este SQL no Supabase SQL Editor
-- ============================================

-- Habilitar extensão para vetores (RAG)
create extension if not exists vector;

-- Habilitar extensão para UUIDs
create extension if not exists "uuid-ossp";

-- ============================================
-- CLIENTES (Laboratórios Farmacêuticos)
-- ============================================

create table clients (
  id uuid primary key default uuid_generate_v4(),
  name text not null,
  cnpj text unique,
  contact_name text,
  contact_email text,
  contact_phone text,
  plan text check (plan in ('starter', 'professional', 'enterprise')),
  status text not null default 'active' check (status in ('active', 'inactive', 'onboarding')),
  onboarding_started_at timestamptz,
  onboarding_completed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Usuários do dashboard de cada cliente
create table client_users (
  id uuid primary key default uuid_generate_v4(),
  client_id uuid not null references clients(id) on delete cascade,
  email text not null,
  name text,
  role text not null default 'viewer' check (role in ('admin', 'editor', 'viewer')),
  auth_user_id uuid references auth.users(id),
  created_at timestamptz not null default now()
);

-- ============================================
-- MÉDICOS
-- ============================================

create table doctors (
  id uuid primary key default uuid_generate_v4(),
  client_id uuid not null references clients(id) on delete cascade,
  name text not null,
  crm text,
  crm_state text,
  specialty text,
  phone text,
  email text,
  city text,
  state text,
  consent_status text not null default 'pending' check (consent_status in ('pending', 'opted_in', 'opted_out')),
  consent_date timestamptz,
  consent_method text, -- 'portal', 'whatsapp', 'manual'
  opt_out_date timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- ============================================
-- CAMPANHAS
-- ============================================

create table campaigns (
  id uuid primary key default uuid_generate_v4(),
  client_id uuid not null references clients(id) on delete cascade,
  name text not null,
  product_name text, -- Nome do medicamento/produto
  description text,
  touchpoints integer not null default 5, -- Número de touchpoints na cadência
  touchpoint_interval_days integer not null default 7, -- Intervalo entre touchpoints
  status text not null default 'draft' check (status in ('draft', 'active', 'paused', 'completed', 'cancelled')),
  started_at timestamptz,
  completed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Relação N:N entre campanhas e médicos
create table campaign_doctors (
  id uuid primary key default uuid_generate_v4(),
  campaign_id uuid not null references campaigns(id) on delete cascade,
  doctor_id uuid not null references doctors(id) on delete cascade,
  current_touchpoint integer not null default 0,
  status text not null default 'pending' check (status in ('pending', 'active', 'completed', 'opted_out', 'paused')),
  last_contact_at timestamptz,
  next_contact_at timestamptz,
  created_at timestamptz not null default now(),
  unique(campaign_id, doctor_id)
);

-- ============================================
-- CONVERSAS E MENSAGENS
-- ============================================

create table conversations (
  id uuid primary key default uuid_generate_v4(),
  campaign_id uuid references campaigns(id),
  doctor_id uuid not null references doctors(id) on delete cascade,
  client_id uuid not null references clients(id) on delete cascade,
  whatsapp_chat_id text, -- ID da conversa no WhatsApp
  status text not null default 'active' check (status in ('active', 'paused', 'closed', 'handed_off')),
  handed_off_to text, -- Nome/ID do humano que assumiu
  handed_off_reason text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table messages (
  id uuid primary key default uuid_generate_v4(),
  conversation_id uuid not null references conversations(id) on delete cascade,
  direction text not null check (direction in ('inbound', 'outbound')),
  content text not null,
  message_type text not null default 'text' check (message_type in ('text', 'image', 'document', 'template')),
  whatsapp_message_id text,
  knowledge_sources text[], -- IDs dos materiais usados
  touchpoint_number integer,
  response_time_ms integer,
  consent_verified boolean default false,
  delivery_status text default 'sent' check (delivery_status in ('sent', 'delivered', 'read', 'replied', 'failed')),
  created_at timestamptz not null default now()
);

-- ============================================
-- BASE DE CONHECIMENTO (RAG)
-- ============================================

create table knowledge_base (
  id uuid primary key default uuid_generate_v4(),
  client_id uuid not null references clients(id) on delete cascade,
  title text not null,
  document_type text not null check (document_type in ('bula', 'estudo_clinico', 'material_promocional', 'guia_marca', 'outro')),
  content text, -- Conteúdo textual extraído
  file_path text, -- Path no Supabase Storage
  embedding vector(1536), -- Embedding para RAG
  approved_by text, -- Quem aprovou o material
  approved_at timestamptz,
  status text not null default 'pending' check (status in ('pending', 'approved', 'rejected', 'archived')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- ============================================
-- COMPLIANCE E AUDITORIA
-- ============================================

create table compliance_audits (
  id uuid primary key default uuid_generate_v4(),
  message_id uuid references messages(id),
  conversation_id uuid references conversations(id),
  audit_date timestamptz not null default now(),
  status text not null check (status in ('ok', 'attention', 'violation')),
  checks_failed text[], -- Lista de checks que falharam
  details text,
  recommended_action text,
  resolved boolean default false,
  resolved_by text,
  resolved_at timestamptz,
  created_at timestamptz not null default now()
);

-- ============================================
-- EXECUÇÕES DOS AGENTES
-- ============================================

create table agent_runs (
  id uuid primary key default uuid_generate_v4(),
  agent_name text not null, -- 'vendas', 'cobranca', 'financeiro', etc.
  action text not null, -- Descrição da ação executada
  status text not null check (status in ('success', 'error', 'partial')),
  details jsonb, -- Detalhes da execução (métricas, erros, etc.)
  started_at timestamptz not null default now(),
  completed_at timestamptz,
  error_message text,
  created_at timestamptz not null default now()
);

-- ============================================
-- COMERCIAL: LEADS E PROPOSTAS
-- ============================================

create table leads (
  id uuid primary key default uuid_generate_v4(),
  company_name text not null,
  company_cnpj text,
  contact_name text,
  contact_email text,
  contact_phone text,
  contact_linkedin text,
  source text, -- 'web_research', 'referral', 'inbound', 'event'
  score integer default 0 check (score >= 0 and score <= 10),
  notes text,
  status text not null default 'new' check (status in ('new', 'qualified', 'contacted', 'proposal_sent', 'negotiation', 'won', 'lost')),
  attio_deal_id text, -- ID no Attio CRM
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table proposals (
  id uuid primary key default uuid_generate_v4(),
  lead_id uuid references leads(id),
  client_id uuid references clients(id), -- Null até virar cliente
  title text not null,
  value_monthly numeric(12,2), -- Valor mensal proposto
  value_setup numeric(12,2), -- Valor de setup
  plan text check (plan in ('starter', 'professional', 'enterprise')),
  status text not null default 'draft' check (status in ('draft', 'sent', 'negotiation', 'accepted', 'rejected')),
  sent_at timestamptz,
  responded_at timestamptz,
  google_drive_url text, -- Link para o deck no Drive
  notes text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- ============================================
-- FINANCEIRO: FATURAS
-- ============================================

create table invoices (
  id uuid primary key default uuid_generate_v4(),
  client_id uuid not null references clients(id) on delete cascade,
  asaas_id text unique, -- ID da fatura no Asaas
  description text,
  value numeric(12,2) not null,
  due_date date not null,
  payment_date date,
  status text not null default 'pending' check (status in ('pending', 'overdue', 'paid', 'cancelled', 'refunded')),
  payment_method text, -- 'boleto', 'pix', 'credit_card'
  asaas_payment_link text,
  reminder_level integer default 0, -- 0=nenhum, 1=suave, 2=firme, 3=urgente
  last_reminder_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- ============================================
-- ONBOARDING TASKS
-- ============================================

create table onboarding_tasks (
  id uuid primary key default uuid_generate_v4(),
  client_id uuid not null references clients(id) on delete cascade,
  stage integer not null, -- 1-5
  task_name text not null,
  description text,
  status text not null default 'pending' check (status in ('pending', 'in_progress', 'completed', 'blocked')),
  completed_at timestamptz,
  blocked_reason text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- ============================================
-- ÍNDICES
-- ============================================

create index idx_doctors_client on doctors(client_id);
create index idx_doctors_consent on doctors(consent_status);
create index idx_campaigns_client on campaigns(client_id);
create index idx_campaigns_status on campaigns(status);
create index idx_campaign_doctors_campaign on campaign_doctors(campaign_id);
create index idx_campaign_doctors_doctor on campaign_doctors(doctor_id);
create index idx_conversations_doctor on conversations(doctor_id);
create index idx_conversations_client on conversations(client_id);
create index idx_messages_conversation on messages(conversation_id);
create index idx_messages_created on messages(created_at);
create index idx_compliance_status on compliance_audits(status);
create index idx_compliance_date on compliance_audits(audit_date);
create index idx_agent_runs_agent on agent_runs(agent_name);
create index idx_agent_runs_date on agent_runs(created_at);
create index idx_leads_status on leads(status);
create index idx_invoices_client on invoices(client_id);
create index idx_invoices_status on invoices(status);
create index idx_invoices_due on invoices(due_date);
create index idx_knowledge_base_client on knowledge_base(client_id);
create index idx_onboarding_client on onboarding_tasks(client_id);

-- ============================================
-- ROW LEVEL SECURITY (RLS)
-- ============================================

-- Habilitar RLS em tabelas que clientes acessam
alter table clients enable row level security;
alter table client_users enable row level security;
alter table doctors enable row level security;
alter table campaigns enable row level security;
alter table campaign_doctors enable row level security;
alter table conversations enable row level security;
alter table messages enable row level security;
alter table knowledge_base enable row level security;
alter table invoices enable row level security;

-- Política: client_users só veem dados do seu client_id
create policy "Users see own client data" on clients
  for select using (
    id in (
      select client_id from client_users
      where auth_user_id = auth.uid()
    )
  );

create policy "Users see own client users" on client_users
  for select using (
    client_id in (
      select client_id from client_users
      where auth_user_id = auth.uid()
    )
  );

create policy "Users see own doctors" on doctors
  for select using (
    client_id in (
      select client_id from client_users
      where auth_user_id = auth.uid()
    )
  );

create policy "Users see own campaigns" on campaigns
  for select using (
    client_id in (
      select client_id from client_users
      where auth_user_id = auth.uid()
    )
  );

create policy "Users see own conversations" on conversations
  for select using (
    client_id in (
      select client_id from client_users
      where auth_user_id = auth.uid()
    )
  );

create policy "Users see own messages" on messages
  for select using (
    conversation_id in (
      select c.id from conversations c
      join client_users cu on cu.client_id = c.client_id
      where cu.auth_user_id = auth.uid()
    )
  );

create policy "Users see own knowledge base" on knowledge_base
  for select using (
    client_id in (
      select client_id from client_users
      where auth_user_id = auth.uid()
    )
  );

create policy "Users see own invoices" on invoices
  for select using (
    client_id in (
      select client_id from client_users
      where auth_user_id = auth.uid()
    )
  );

-- ============================================
-- TRIGGERS: updated_at automático
-- ============================================

create or replace function update_updated_at()
returns trigger as $$
begin
  new.updated_at = now();
  return new;
end;
$$ language plpgsql;

create trigger set_updated_at before update on clients
  for each row execute function update_updated_at();
create trigger set_updated_at before update on doctors
  for each row execute function update_updated_at();
create trigger set_updated_at before update on campaigns
  for each row execute function update_updated_at();
create trigger set_updated_at before update on conversations
  for each row execute function update_updated_at();
create trigger set_updated_at before update on knowledge_base
  for each row execute function update_updated_at();
create trigger set_updated_at before update on leads
  for each row execute function update_updated_at();
create trigger set_updated_at before update on proposals
  for each row execute function update_updated_at();
create trigger set_updated_at before update on invoices
  for each row execute function update_updated_at();
create trigger set_updated_at before update on onboarding_tasks
  for each row execute function update_updated_at();
