# Dashboard Cliente Heal — Spec para Lovable

> Use esta spec como prompt no Lovable para gerar as paginas do dashboard.
> O projeto ja tem: landing page, admin CRM Kanban, Supabase Auth, shadcn-ui, Recharts, React Query.

## Contexto

A Heal e uma plataforma de promocao medica via IA para laboratorios farmaceuticos brasileiros. O Dashboard Cliente e a interface onde os labs pharma (nossos clientes B2B) acompanham suas campanhas de promocao medica, veem metricas de engajamento com medicos, e monitoram compliance.

## Supabase

O banco ja tem 11 tabelas + views otimizadas. O Supabase client ja esta configurado em `src/integrations/supabase/client.ts`. As types precisam ser regeneradas para incluir as novas tabelas:

```bash
npx supabase gen types typescript --project-id bkurrkovgfxrozfhtpfy > src/integrations/supabase/types.ts
```

### Tabelas consumidas pelo dashboard

- `clients` — Dados do lab pharma (name, plan, status)
- `client_users` — Usuarios do dashboard (email, role: admin/editor/viewer, auth_user_id)
- `campaigns` — Campanhas de promocao (name, product_name, status, touchpoints)
- `campaign_doctors` — Relacao N:N campanha-medico (current_touchpoint, status, next_contact_at)
- `doctors` — Base de medicos (name, crm, specialty, consent_status)
- `conversations` — Conversas WhatsApp (status, handed_off_to)
- `messages` — Mensagens individuais (direction, content, delivery_status, response_time_ms)
- `knowledge_base` — Materiais (bulas, estudos) com status de aprovacao
- `compliance_audits` — Auditorias de compliance (status: ok/attention/violation)
- `onboarding_tasks` — Tasks do onboarding (stage, status)

### Views SQL prontas (ja criadas no Supabase)

- `v_campaign_overview` — Resumo por campanha (campaign_status, active_doctors, opted_out_doctors, total_doctors, completion_pct, started_at, ended_at)
- `v_doctor_engagement` — Engajamento por medico (messages_sent, messages_delivered, messages_read, messages_replied, read_rate_pct)
- `v_message_stats` — Metricas de mensagem por campanha (sent, read, replied, avg_response_time_seconds)
- `v_compliance_summary` — Compliance por dia (log_date, ok_count, attention_count, violation_count, compliance_score_pct)
- `v_onboarding_progress` — Progresso do onboarding (total_tasks, completed_tasks, progress_pct)
- `v_knowledge_base_status` — Status dos materiais (item_id, type, file_url, has_embedding, embedding_status)

### RLS

Todos os dados sao filtrados automaticamente por `client_id` via Row Level Security. O usuario logado so ve dados do seu laboratorio.

### Funcao auxiliar

- `get_my_client_id()` — Retorna o client_id do usuario autenticado. Implementada como: `select id from clients where user_id = auth.uid() limit 1`

## Auth Flow

### Login

Rota: `/client/login`

- Form com email + password (mesmo padrao do AdminLogin.tsx existente)
- Usar Supabase Auth `signInWithPassword`
- Apos login, buscar tabela `clients` onde `user_id = auth.uid()` para obter `client_id`
- Buscar role em `user_roles` onde `user_id = auth.uid()`
- Redirecionar para `/client`
- Se nao encontrar em `clients`, mostrar erro "Acesso nao autorizado"

> NAO usar `client_users` -- essa tabela nao existe em producao.

### Protecao de rotas

- Criar um `ClientAuthGuard` que verifica sessao + existencia em `clients`
- Armazenar `client_id` e `role` em um React Context (`ClientContext`)
- Roles (de `user_roles`): `admin` (pode pausar campanhas), `editor`, `viewer` (somente leitura)

## Rotas

```
/client/login           -> ClientLogin (publico)
/client                 -> ClientDashboard (protegido)
/client/campaigns       -> CampaignList (protegido)
/client/campaigns/:id   -> CampaignDetail (protegido)
/client/doctors         -> DoctorList (protegido)
/client/materials       -> MaterialList (protegido)
/client/compliance      -> ComplianceReport (protegido)
```

## Layout

### ClientLayout

- **Sidebar esquerda** (colapsavel em mobile):
  - Logo do lab (de `clients.logo_url`, placeholder se nulo)
  - Nome do lab (de `clients.name`)
  - Menu: Visao Geral, Campanhas, Medicos, Materiais, Compliance
  - Badge com role do usuario (de `user_roles`)
  - Botao de logout
- **Topbar**:
  - Titulo da pagina atual
  - Notificacao badge (count de compliance logs com severity=high nao resolvidos)

## Paginas

### 1. Visao Geral (`/client`)

**KPI Cards** (topo, 4 cards em grid):
- Total de medicos ativos (query: `doctors WHERE status = 'active'`)
- Mensagens enviadas este mes (query: `messages WHERE sent_at >= inicio do mes`)
- Taxa de leitura (de `v_message_stats`, coluna `read` / `sent`)
- Compliance score (de `v_compliance_summary`, coluna `compliance_score_pct` do ultimo dia)

**Campanhas Ativas** (secao):
- Cards de campanhas ativas com:
  - Nome da campanha e produto
  - Barra de progresso (avg_touchpoint / touchpoints)
  - Numero de medicos ativos
  - Mini sparkline de mensagens por dia (ultimos 7 dias)
- Fonte: `v_campaign_overview WHERE campaign_status = 'active'`

**Engajamento Recente** (secao):
- Recharts AreaChart com mensagens enviadas vs lidas vs respondidas por dia (ultimos 30 dias)
- Fonte: `messages` agrupadas por dia usando `sent_at`

**Compliance Status** (secao compacta):
- Barra colorida: verde (low/ok), amarelo (medium/attention), vermelho (high/violation)
- Porcentagem de compliance (`compliance_score_pct`)
- Link para `/client/compliance`

### 2. Campanhas (`/client/campaigns`)

**Lista de campanhas** em cards ou tabela:
- Nome, produto, status badge (draft/active/paused/completed/cancelled)
- Metricas: medicos, touchpoints, read_rate_pct, reply_rate_pct
- Filtros: status, produto
- Se role = admin (via `user_roles`): botao pausar/retomar

Fonte: `v_campaign_overview`

### 3. Detalhe de Campanha (`/client/campaigns/:id`)

**Header**:
- Nome da campanha, produto, status
- Botao pausar/retomar (admin only, via `user_roles`)

**Metricas** (KPI Cards):
- total_doctors, active_doctors, opted_out_doctors (de `v_campaign_overview`)
- sent, read, replied (de `v_message_stats`)
- avg_response_time_seconds (de `v_message_stats`)

**Tabela de Medicos** (paginada):
- Nome, CRM, especialidade, cidade, estado
- Status (active/inactive/pending), opted_out
- Click expande para ver timeline de mensagens

Fonte: `doctors WHERE campaign_id = :id` + `v_doctor_engagement`

> NAO usar campaign_doctors -- essa tabela nao existe em producao.

**Grafico de Engajamento**:
- Recharts LineChart: mensagens por dia, delivery status breakdown
- Fonte: `messages` filtradas por campaign

### 4. Medicos (`/client/doctors`)

**Tabela paginada** com busca e filtros:
- Nome, CRM, estado, especialidade, cidade, categoria
- Status (active/inactive/pending), opted_out
- Ultima interacao

Filtros: especialidade, status, estado

Fonte: `doctors` direto (sem join com campaign_doctors)

### 5. Materiais (`/client/materials`)

**Grid de cards** com materiais:
- Titulo, tipo (coluna `type` de `knowledge_base_items`)
- Indicador de embedding: `has_embedding` (boolean) e `embedding_status` (pending/processing/done/failed)
- Data de upload (`created_at`)
- URL do arquivo (`file_url`)

Fonte: `v_knowledge_base_status` -- colunas: `item_id`, `type`, `file_url`, `has_embedding`, `embedding_status`

> NAO usar `knowledge_base` -- a tabela em producao e `knowledge_base_items`.

### 6. Compliance (`/client/compliance`)

**Score Card** (topo):
- Compliance score do ultimo dia (porcentagem)
- Trend dos ultimos 7 dias (sparkline)

**Timeline** (lista):
- Logs por dia, agrupados por `log_date`
- Cada log mostra: severity (low/medium/high), category, description
- Logs com severity=high destacados em vermelho

**Grafico**:
- Recharts BarChart empilhado: `ok_count` vs `attention_count` vs `violation_count` por `log_date` (ultimos 30 dias)

Fonte: `v_compliance_summary` + `compliance_logs`

> NAO usar `compliance_audits` -- a tabela em producao e `compliance_logs` com coluna `severity` (nao `status`).

## Supabase Realtime

Habilitar subscriptions para atualizacao em tempo real:
- `messages` — Novas mensagens aparecem na timeline
- `doctors` — Progresso e status atualizam live (sem campaign_doctors)
- `compliance_logs` — Novos logs atualizam o score (sem compliance_audits)

Implementar com `supabase.channel('changes').on('postgres_changes', ...)`.

## Stack e Padroes

Reutilizar tudo que ja existe no projeto:
- **shadcn-ui**: Button, Card, Badge, Table, Sheet, Dialog, Select, Tabs, Input
- **Recharts**: LineChart, BarChart, AreaChart (ja usado em Challenges.tsx)
- **React Query**: useQuery para todas as chamadas Supabase
- **react-hook-form + zod**: Para forms de login e edicao
- **Tailwind**: Dark mode via class, Inter + Space Grotesk fonts
- **Lucide icons**: Todos os icones

## Cores e Estilo

Manter a identidade visual existente do site:
- Usar as CSS variables ja definidas (--primary, --accent, etc.)
- Cards com hover-glow-card
- Status badges coloridos (verde=ok, amarelo=atencao, vermelho=erro)
- Animacoes sutis (fade-in-up no scroll)
