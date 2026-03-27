-- ============================================
-- HEAL -- Hub de Onboarding de Produto
-- Tabela onboarding_submissions, RLS adicional,
-- Storage bucket client-materials, Realtime.
-- Execute no Supabase SQL Editor apos 003_client_dashboard_rls.sql
-- ============================================

-- ============================================
-- 1. TABELA onboarding_submissions
-- ============================================
create table if not exists onboarding_submissions (
  id                uuid         primary key default uuid_generate_v4(),
  client_id         uuid         not null references clients(id) on delete cascade,
  status            text         not null default 'collecting'
                                 check (status in ('collecting', 'submitted', 'processing', 'completed', 'failed')),
  agent_command_id  uuid         references agent_commands(id),
  files_uploaded    jsonb        not null default '[]'::jsonb,
  -- cada item: { prefix, original_name, storage_path, type, cadence_index }
  error_message     text,
  submitted_at      timestamptz,
  completed_at      timestamptz,
  created_at        timestamptz  not null default now(),
  updated_at        timestamptz  not null default now()
);

create trigger set_updated_at before update on onboarding_submissions
  for each row execute function update_updated_at();

create index if not exists idx_onboarding_submissions_client
  on onboarding_submissions(client_id);
create index if not exists idx_onboarding_submissions_status
  on onboarding_submissions(status);

-- ============================================
-- 2. RLS — onboarding_submissions
-- ============================================
alter table onboarding_submissions enable row level security;

create policy "Clients see own submissions" on onboarding_submissions
  for select using (client_id = get_my_client_id());

create policy "Clients insert own submissions" on onboarding_submissions
  for insert with check (client_id = get_my_client_id());

create policy "Clients update own submissions" on onboarding_submissions
  for update using (client_id = get_my_client_id())
  with check (client_id = get_my_client_id());

-- ============================================
-- 3. RLS adicional — knowledge_base_items (INSERT para upload)
-- ============================================
create policy "Clients insert own KB items" on knowledge_base_items
  for insert with check (client_id = get_my_client_id());

-- ============================================
-- 4. RLS — agent_commands (cliente insere run_onboarding)
-- ============================================
alter table agent_commands enable row level security;

create policy "Clients see own agent commands" on agent_commands
  for select using (client_id = get_my_client_id());

create policy "Clients insert own agent commands" on agent_commands
  for insert with check (client_id = get_my_client_id());

-- ============================================
-- 5. STORAGE — bucket client-materials (privado, 50 MB)
-- ============================================
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'client-materials',
  'client-materials',
  false,
  52428800,
  array[
    'image/jpeg', 'image/jpg', 'image/png', 'image/webp', 'image/gif', 'image/jfif',
    'application/pdf', 'video/mp4', 'audio/mpeg', 'audio/wav',
    'text/csv', 'text/plain',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/msword', 'text/markdown'
  ]
) on conflict (id) do nothing;

-- Storage RLS: cliente acessa apenas {client_id}/...
create policy "Clients upload own materials" on storage.objects
  for insert with check (
    bucket_id = 'client-materials'
    and (storage.foldername(name))[1] = get_my_client_id()::text
  );

create policy "Clients read own materials" on storage.objects
  for select using (
    bucket_id = 'client-materials'
    and (storage.foldername(name))[1] = get_my_client_id()::text
  );

create policy "Clients replace own materials" on storage.objects
  for update using (
    bucket_id = 'client-materials'
    and (storage.foldername(name))[1] = get_my_client_id()::text
  );

create policy "Clients delete own materials" on storage.objects
  for delete using (
    bucket_id = 'client-materials'
    and (storage.foldername(name))[1] = get_my_client_id()::text
  );

-- ============================================
-- 6. REALTIME
-- ============================================
alter publication supabase_realtime add table onboarding_submissions;
alter publication supabase_realtime add table knowledge_base_items;
