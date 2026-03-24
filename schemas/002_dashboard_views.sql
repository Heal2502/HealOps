-- ============================================
-- HEAL — Views para Dashboard Cliente
-- Execute no Supabase SQL Editor após initial_schema.sql
-- ============================================

-- Resumo de campanhas por client_id
-- Usado em: /client (overview) e /client/campaigns
create or replace view v_campaign_overview as
select
  c.id as campaign_id,
  c.client_id,
  c.name as campaign_name,
  c.product_name,
  c.status,
  c.touchpoints,
  c.touchpoint_interval_days,
  c.started_at,
  count(cd.id) as total_doctors,
  count(cd.id) filter (where cd.status = 'active') as active_doctors,
  count(cd.id) filter (where cd.status = 'completed') as completed_doctors,
  count(cd.id) filter (where cd.status = 'opted_out') as opted_out_doctors,
  coalesce(avg(cd.current_touchpoint)::numeric(5,1), 0) as avg_touchpoint,
  round(
    count(cd.id) filter (where cd.status = 'completed')::numeric
    / nullif(count(cd.id), 0) * 100
  ) as completion_pct
from campaigns c
left join campaign_doctors cd on cd.campaign_id = c.id
group by c.id;

-- Estatísticas de engajamento por médico
-- Usado em: /client/campaigns/:id e /client/doctors
create or replace view v_doctor_engagement as
select
  d.id as doctor_id,
  d.client_id,
  d.name as doctor_name,
  d.specialty,
  d.crm,
  d.crm_state,
  d.consent_status,
  cd.campaign_id,
  cd.current_touchpoint,
  cd.status as campaign_status,
  cd.last_contact_at,
  cd.next_contact_at,
  count(m.id) filter (where m.direction = 'outbound') as messages_sent,
  count(m.id) filter (where m.delivery_status = 'delivered') as messages_delivered,
  count(m.id) filter (where m.delivery_status = 'read') as messages_read,
  count(m.id) filter (where m.delivery_status = 'replied') as messages_replied,
  round(
    count(m.id) filter (where m.delivery_status = 'read')::numeric
    / nullif(count(m.id) filter (where m.direction = 'outbound'), 0) * 100
  ) as read_rate_pct,
  round(
    count(m.id) filter (where m.delivery_status = 'replied')::numeric
    / nullif(count(m.id) filter (where m.direction = 'outbound'), 0) * 100
  ) as reply_rate_pct
from doctors d
left join campaign_doctors cd on cd.doctor_id = d.id
left join conversations conv on conv.doctor_id = d.id and conv.campaign_id = cd.campaign_id
left join messages m on m.conversation_id = conv.id
group by d.id, cd.campaign_id, cd.current_touchpoint, cd.status, cd.last_contact_at, cd.next_contact_at;

-- Métricas de mensagens agregadas por campanha
-- Usado em: /client/campaigns e KPICards
create or replace view v_message_stats as
select
  camp.id as campaign_id,
  camp.client_id,
  camp.name as campaign_name,
  count(m.id) as total_messages,
  count(m.id) filter (where m.direction = 'outbound') as sent,
  count(m.id) filter (where m.delivery_status = 'delivered') as delivered,
  count(m.id) filter (where m.delivery_status = 'read') as "read",
  count(m.id) filter (where m.delivery_status = 'replied') as replied,
  count(m.id) filter (where m.delivery_status = 'failed') as failed,
  count(m.id) filter (where m.direction = 'inbound') as inbound,
  round(
    count(m.id) filter (where m.delivery_status = 'read')::numeric
    / nullif(count(m.id) filter (where m.direction = 'outbound'), 0) * 100
  ) as read_rate_pct,
  round(
    count(m.id) filter (where m.delivery_status = 'replied')::numeric
    / nullif(count(m.id) filter (where m.direction = 'outbound'), 0) * 100
  ) as reply_rate_pct,
  coalesce(avg(m.response_time_ms) filter (where m.direction = 'outbound'), 0)::integer as avg_response_time_ms
from campaigns camp
left join conversations conv on conv.campaign_id = camp.id
left join messages m on m.conversation_id = conv.id
group by camp.id;

-- Resumo de compliance por client_id
-- Usado em: /client/compliance
create or replace view v_compliance_summary as
select
  conv.client_id,
  date_trunc('day', ca.audit_date)::date as audit_day,
  count(ca.id) as total_audits,
  count(ca.id) filter (where ca.status = 'ok') as ok_count,
  count(ca.id) filter (where ca.status = 'attention') as attention_count,
  count(ca.id) filter (where ca.status = 'violation') as violation_count,
  round(
    count(ca.id) filter (where ca.status = 'ok')::numeric
    / nullif(count(ca.id), 0) * 100
  ) as compliance_score_pct
from compliance_audits ca
join conversations conv on conv.id = ca.conversation_id
group by conv.client_id, date_trunc('day', ca.audit_date);

-- Progresso do onboarding por client_id
-- Usado em: /client (overview)
create or replace view v_onboarding_progress as
select
  c.id as client_id,
  c.name as client_name,
  c.status as client_status,
  c.onboarding_started_at,
  count(ot.id) as total_tasks,
  count(ot.id) filter (where ot.status = 'completed') as completed_tasks,
  count(ot.id) filter (where ot.status = 'in_progress') as in_progress_tasks,
  count(ot.id) filter (where ot.status = 'blocked') as blocked_tasks,
  round(
    count(ot.id) filter (where ot.status = 'completed')::numeric
    / nullif(count(ot.id), 0) * 100
  ) as progress_pct,
  max(ot.stage) filter (where ot.status = 'completed') as last_completed_stage
from clients c
left join onboarding_tasks ot on ot.client_id = c.id
group by c.id;

-- Status dos materiais na base de conhecimento
-- Usado em: /client/materials
create or replace view v_knowledge_base_status as
select
  kb.client_id,
  kb.id as material_id,
  kb.title,
  kb.document_type,
  kb.status,
  kb.approved_by,
  kb.approved_at,
  kb.file_path,
  kb.created_at,
  case when kb.embedding is not null then true else false end as has_embedding
from knowledge_base kb;
