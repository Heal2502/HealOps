# Heal — Arquitetura Técnica

## Visão Geral

```
┌─────────────────────────────────────────────────────────────────┐
│                     INTERFACES (LOVABLE)                         │
│  Dashboard Cliente │ Painel Interno │ Portal Onboarding │ Site   │
│  [React + TypeScript + Supabase + Stripe]                        │
└────────────────────────────┬────────────────────────────────────┘
                             │
┌────────────────────────────▼────────────────────────────────────┐
│              SUPABASE (Banco Central de Dados)                   │
│  PostgreSQL │ Auth │ Storage │ Edge Functions │ Realtime          │
│  pgvector (RAG) │ Row Level Security                             │
└────────────────────────────┬────────────────────────────────────┘
                             │
┌────────────────────────────▼────────────────────────────────────┐
│           CLAUDE CODE (Cérebro Operacional)                      │
│                                                                  │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐           │
│  │ Vendas   │ │ Cobrança │ │ Finance  │ │ LinkedIn │           │
│  └──────────┘ └──────────┘ └──────────┘ └──────────┘           │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐           │
│  │Onboarding│ │Compliance│ │ Leads    │ │ DevOps   │           │
│  └──────────┘ └──────────┘ └──────────┘ └──────────┘           │
│  ┌────────────────────────────────────────┐                      │
│  │         Orquestrador (Maestro)         │                      │
│  └────────────────────────────────────────┘                      │
│                                                                  │
│  MCP: Discord │ Gmail │ Google Drive │ GitHub │ Asaas │ Attio    │
└────────────────────────────┬────────────────────────────────────┘
                             │
┌────────────────────────────▼────────────────────────────────────┐
│              PRODUTO CORE (HEPIA)                                │
│  Claude Agent SDK │ pgvector RAG │ WhatsApp Business API         │
│  Guardrails Interfarma │ LGPD │ Handoff Humano                   │
└─────────────────────────────────────────────────────────────────┘
```

## Componentes

### Camada 1: Interfaces (Lovable)
- **Dashboard do Cliente Pharma** — KPIs, engajamento, métricas de campanha
- **Painel Interno** — Pipeline, financeiro, status dos agentes
- **Portal de Onboarding** — Wizard de setup para novos clientes
- **Site Comercial** — healbr.com

Stack: React + TypeScript + Supabase Auth + Recharts

### Camada 2: Supabase (Dados)
- PostgreSQL com 13 tabelas (ver `schemas/initial_schema.sql`)
- Row Level Security para isolar dados entre clientes
- pgvector para embeddings do RAG
- Storage para documentos (bulas, estudos)
- Edge Functions para triggers e cadência de mensagens
- Realtime para updates no dashboard

### Camada 3: Claude Code (Agentes)
- 9 agentes operacionais + 1 orquestrador
- Cada agente tem CLAUDE.md próprio em `agents/[nome]/`
- Comunicação via Discord
- Execução via `claude -p` com `--directory`
- Logs em `agent_runs` no Supabase

### Camada 4: Hepia (Produto)
- Agente de promoção médica via WhatsApp
- RAG com base de conhecimento por cliente (pgvector)
- Guardrails de compliance (Interfarma + LGPD)
- Handoff para humano via Discord

## Fluxo de Dados

```
Médico ←→ WhatsApp API ←→ Edge Function ←→ Hepia (Claude)
                                              ↕
                                          Supabase
                                        (RAG + Logs)
                                              ↕
                                      Compliance Agent
                                        (Auditoria)
```

## Segurança

- **LGPD:** Consentimento explícito, opt-out imediato, logs de auditoria
- **RLS:** Dados isolados por `client_id` no Supabase
- **Secrets:** Apenas em `.env` (gitignored)
- **Comunicação:** Templates pré-aprovados para toda comunicação externa
- **Auditoria:** Todas as mensagens da Hepia são auditadas diariamente
