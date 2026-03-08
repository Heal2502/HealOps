# Heal — Operações AI-First

Repositório central de operações da Heal. Contém a configuração de todos os agentes de IA que operam a empresa, schemas de banco de dados, e documentação técnica.

## Estrutura

```
heal-ops/
├── CLAUDE.md                 # Contexto global — todo agente herda
├── agents/                   # Agentes operacionais
│   ├── vendas/               # Follow-ups, propostas, CRM
│   ├── cobranca/             # Faturas, lembretes, inadimplência
│   ├── financeiro/           # DRE, fluxo de caixa, relatórios
│   ├── linkedin/             # Conteúdo, métricas, posts
│   ├── compliance/           # Auditoria, Interfarma, LGPD
│   ├── onboarding/           # Setup de novos clientes
│   ├── leads/                # Geração e qualificação
│   └── devops/               # Infra, deploy, monitoramento
├── orchestrator/             # Briefing diário, coordenação
├── hepia/                   # Produto core — agente de promoção médica
├── schemas/                  # SQL do Supabase
├── mcp-servers/              # Configuração de MCP servers
└── docs/                     # Documentação técnica
```

## Quick Start

1. Copiar `.env.example` para `.env` e preencher as credenciais
2. Executar `schemas/initial_schema.sql` no Supabase SQL Editor
3. Configurar MCP servers (ver `mcp-servers/README.md`)
4. Testar um agente:
   ```bash
   claude -p "Execute o health check" --directory agents/devops/
   ```

## Rodando Agentes

Cada agente roda via Claude Code com `--directory` apontando para seu diretório:

```bash
# Agente de vendas (diário)
claude -p "Execute o workflow diário de follow-up" --directory agents/vendas/

# Orquestrador (diário, 8h)
claude -p "Gere o briefing diário" --directory orchestrator/

# Hepia (contínuo)
claude -p "Processe mensagens pendentes" --directory hepia/
```

## Tech Stack

- **Claude Code + Agent SDK** — Cérebro operacional
- **Supabase** — Banco de dados, auth, storage, edge functions
- **Lovable** — Interfaces (dashboards, portais)
- **Discord** — Comunicação entre agentes e humanos
- **Asaas** — Faturamento
- **Attio** — CRM
- **WhatsApp Business API** — Canal da Hepia
