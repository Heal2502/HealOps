-- ============================================
-- HEAL -- Views para Dashboard Cliente
-- These views are already deployed -- this file is for documentation/recreation only.
-- Fontes: campaigns, doctors, messages, compliance_logs,
--         knowledge_base_items, onboarding_tasks, clients
-- ============================================

-- v_campaign_overview
-- Resumo de campanhas: total/active/opted_out doctors, completion_pct
-- Construida a partir de campaigns + doctors (via doctors.campaign_id, sem campaign_doctors)
create or replace view v_campaign_overview as
select
  c.id as campaign_id,
  c.client_id,
  c.name as campaign_name,
  c.status as campaign_status,
  count(d.id) filter (where d.status = 'active') as active_doctors,
  count(d.id) filter (where d.opted_out = true) as opted_out_doctors,
  count(d.id) as total_doctors,
  round(
    count(d.id) filter (where d.onboarded_at is not null)::numeric
    / nullif(count(d.id), 0) * 100
  ) as completion_pct,
  c.started_at,
  c.ended_at
from campaigns c
left join doctors d on d.campaign_id = c.id
group by c.id;

-- v_compliance_summary
-- Resumo de compliance por client e dia
-- severity: low=ok, medium=attention, high=violation
-- Construida a partir de compliance_logs (NAO compliance_audits)
create or replace view v_compliance_summary as
select
  cl.client_id,
  date_trunc('day', cl.logged_at)::date as log_date,
  count(cl.id) filter (where cl.severity = 'low') as ok_count,
  count(cl.id) filter (where cl.severity = 'medium') as attention_count,
  count(cl.id) filter (where cl.severity = 'high') as violation_count,
  round(
    count(cl.id) filter (where cl.severity = 'low')::numeric
    / nullif(count(cl.id), 0) * 100
  ) as compliance_score_pct
from compliance_logs cl
group by cl.client_id, date_trunc('day', cl.logged_at);

-- v_doctor_engagement
-- Engajamento por medico: mensagens enviadas/entregues/lidas/respondidas
-- Construida a partir de doctors + messages (via messages.doctor_id, sem campaign_doctors)
create or replace view v_doctor_engagement as
select
  d.id as doctor_id,
  d.client_id,
  d.name as doctor_name,
  d.specialty,
  d.city,
  d.state,
  d.category,
  count(m.id) filter (where m.direction = 'outbound') as messages_sent,
  count(m.id) filter (where m.delivered_at is not null) as messages_delivered,
  count(m.id) filter (where m.read_at is not null) as messages_read,
  count(m.id) filter (where m.replied_at is not null) as messages_replied,
  round(
    count(m.id) filter (where m.read_at is not null)::numeric
    / nullif(count(m.id) filter (where m.direction = 'outbound'), 0) * 100
  ) as read_rate_pct
from doctors d
left join messages m on m.doctor_id = d.id
group by d.id;

-- v_knowledge_base_status
-- Status dos materiais na base de conhecimento
-- Construida a partir de knowledge_base_items (NAO knowledge_base)
-- Colunas: item_id (nao material_id), type (nao document_type), file_url (nao file_path)
create or replace view v_knowledge_base_status as
select
  kbi.client_id,
  kbi.id as item_id,
  kbi.title,
  kbi.type,
  kbi.has_embedding,
  kbi.embedding_status,
  kbi.last_synced_at,
  kbi.created_at
from knowledge_base_items kbi;

-- v_message_stats
-- Metricas de mensagens por campanha
-- Colunas: sent, read, replied, avg_response_time_seconds (sem delivered, sem failed)
-- Construida a partir de campaigns + messages
create or replace view v_message_stats as
select
  camp.id as campaign_id,
  camp.client_id,
  camp.name as campaign_name,
  count(m.id) filter (where m.sent_at is not null) as sent,
  count(m.id) filter (where m.read_at is not null) as read,
  count(m.id) filter (where m.replied_at is not null) as replied,
  coalesce(avg(m.response_time_seconds) filter (where m.response_time_seconds is not null), 0)::integer as avg_response_time_seconds
from campaigns camp
left join messages m on m.campaign_id = camp.id
group by camp.id;

-- v_onboarding_progress
-- Progresso do onboarding por client
-- Construida a partir de clients + onboarding_tasks
create or replace view v_onboarding_progress as
select
  c.id as client_id,
  count(ot.id) as total_tasks,
  count(ot.id) filter (where ot.status = 'completed') as completed_tasks,
  round(
    count(ot.id) filter (where ot.status = 'completed')::numeric
    / nullif(count(ot.id), 0) * 100
  ) as progress_pct
from clients c
left join onboarding_tasks ot on ot.client_id = c.id
group by c.id;