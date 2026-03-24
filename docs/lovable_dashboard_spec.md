# Dashboard Cliente Heal — Spec para Lovable

> Use esta spec como prompt no Lovable para gerar as paginas do dashboard.
> O projeto ja tem: landing page, admin CRM Kanban, Supabase Auth, shadcn-ui, Recharts, React Query.

## Contexto

A Heal e uma plataforma de promocao medica via IA para laboratorios farmaceuticos brasileiros. O Dashboard Cliente e a interface onde os labs pharma (nossos clientes B2B) acompanham suas campanhas de promocao medica, veem metricas de engajamento com medicos, e monitoram compliance.

## Supabase

O banco ja tem 13 tabelas + views otimizadas. O Supabase client ja esta configurado em `src/integrations/supabase/client.ts`. As types precisam ser regeneradas para incluir as novas tabelas:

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

- `v_campaign_overview` — Resumo por campanha (total_doctors, active, completed, opted_out, avg_touchpoint, completion_pct)
- `v_doctor_engagement` — Engajamento por medico (messages_sent/delivered/read/replied, read_rate_pct, reply_rate_pct)
- `v_message_stats` — Metricas de mensagem por campanha (sent, delivered, read, replied, failed, read_rate_pct)
- `v_compliance_summary` — Compliance por dia (ok/attention/violation counts, compliance_score_pct)
- `v_onboarding_progress` — Progresso do onboarding (total_tasks, completed_tasks, progress_pct)
- `v_knowledge_base_status` — Status dos materiais (document_type, status, has_embedding)

### RLS

Todos os dados sao filtrados automaticamente por `client_id` via Row Level Security. O usuario logado so ve dados do seu laboratorio.

### Funcao auxiliar

- `get_my_client_id()` — Retorna o client_id do usuario autenticado (usar para queries customizadas)

## Auth Flow

### Login

Rota: `/client/login`

- Form com email + password (mesmo padrao do AdminLogin.tsx existente)
- Usar Supabase Auth `signInWithPassword`
- Apos login, buscar `client_users` para obter o `client_id` e `role` do usuario
- Redirecionar para `/client`
- Se nao encontrar em `client_users`, mostrar erro "Acesso nao autorizado"

### Protecao de rotas

- Criar um `ClientAuthGuard` que verifica sessao + existencia em `client_users`
- Armazenar `client_id` e `role` em um React Context (`ClientContext`)
- Roles: `admin` (pode pausar campanhas, aprovar materiais), `editor` (pode editar notas), `viewer` (somente leitura)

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
  - Logo do lab (placeholder se nao configurado)
  - Nome do lab (de `clients.name`)
  - Menu: Visao Geral, Campanhas, Medicos, Materiais, Compliance
  - Badge com role do usuario
  - Botao de logout
- **Topbar**:
  - Titulo da pagina atual
  - Notificacao badge (count de compliance violations nao resolvidas)

## Paginas

### 1. Visao Geral (`/client`)

**KPI Cards** (topo, 4 cards em grid):
- Total de medicos ativos (query: `campaign_doctors WHERE status = 'active'`)
- Mensagens enviadas este mes (query: `messages WHERE direction = 'outbound' AND created_at >= inicio do mes`)
- Taxa de leitura (de `v_message_stats`, media ponderada)
- Compliance score (de `v_compliance_summary`, ultimo dia)

**Campanhas Ativas** (secao):
- Cards de campanhas ativas com:
  - Nome da campanha e produto
  - Barra de progresso (avg_touchpoint / touchpoints)
  - Numero de medicos ativos
  - Mini sparkline de mensagens por dia (ultimos 7 dias)
- Fonte: `v_campaign_overview WHERE status = 'active'`

**Engajamento Recente** (secao):
- Recharts AreaChart com mensagens enviadas vs lidas vs respondidas por dia (ultimos 30 dias)
- Fonte: `messages` agrupadas por dia

**Compliance Status** (secao compacta):
- Barra colorida: verde (ok), amarelo (attention), vermelho (violation)
- Porcentagem de compliance
- Link para `/client/compliance`

### 2. Campanhas (`/client/campaigns`)

**Lista de campanhas** em cards ou tabela:
- Nome, produto, status badge (draft/active/paused/completed/cancelled)
- Metricas: medicos, touchpoints, read_rate_pct, reply_rate_pct
- Filtros: status, produto
- Se role = admin: botao pausar/retomar

Fonte: `v_campaign_overview`

### 3. Detalhe de Campanha (`/client/campaigns/:id`)

**Header**:
- Nome da campanha, produto, status
- Botao pausar/retomar (admin only)

**Metricas** (KPI Cards):
- Total medicos, ativos, completados, opted_out
- Mensagens enviadas, lidas, respondidas
- Taxa de leitura, taxa de resposta

**Tabela de Medicos** (paginada):
- Nome, CRM, especialidade
- Touchpoint atual / total
- Status (active/completed/opted_out/paused)
- Ultima mensagem, proxima mensagem
- Click expande para ver timeline de mensagens

Fonte: `v_doctor_engagement WHERE campaign_id = :id`

**Grafico de Engajamento**:
- Recharts LineChart: mensagens por dia, delivery status breakdown
- Fonte: `messages` filtradas por campaign

### 4. Medicos (`/client/doctors`)

**Tabela paginada** com busca e filtros:
- Nome, CRM, estado CRM, especialidade
- Status de consentimento (pending/opted_in/opted_out)
- Campanhas ativas (count)
- Ultima interacao

Filtros: especialidade, consent_status, estado

Fonte: `doctors` + `campaign_doctors` (join)

### 5. Materiais (`/client/materials`)

**Grid de cards** com materiais:
- Titulo, tipo (bula/estudo_clinico/material_promocional/guia_marca)
- Status badge: pending (amarelo), approved (verde), rejected (vermelho), archived (cinza)
- Data de upload, quem aprovou
- Indicador de embedding (se RAG esta pronto)

Fonte: `v_knowledge_base_status`

### 6. Compliance (`/client/compliance`)

**Score Card** (topo):
- Compliance score do ultimo dia (porcentagem)
- Trend dos ultimos 7 dias (sparkline)

**Timeline** (lista):
- Auditorias por dia, agrupadas
- Cada auditoria mostra: status (ok/attention/violation), detalhes, acao recomendada
- Violacoes destacadas em vermelho com botao "ver conversa"

**Grafico**:
- Recharts BarChart empilhado: ok vs attention vs violation por dia (ultimos 30 dias)

Fonte: `v_compliance_summary` + `compliance_audits`

## Supabase Realtime

Habilitar subscriptions para atualizacao em tempo real:
- `messages` — Novas mensagens aparecem na timeline
- `campaign_doctors` — Progresso de touchpoint atualiza live
- `compliance_audits` — Novas auditorias atualizam o score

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
