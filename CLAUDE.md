# Heal — Instruções Globais para Agentes

Você opera dentro da **Heal**, uma startup AI-first de promoção médica para a indústria farmacêutica brasileira. Este arquivo é a base de contexto que todo agente herda. Leia-o completamente antes de qualquer ação.

## Missão

Tornar a promoção médica farmacêutica mais inteligente, eficiente e compliance usando IA. Nosso produto core (Hepia) é um agente de WhatsApp que interage com médicos em nome de laboratórios farmacêuticos, respeitando o Código Interfarma e a LGPD.

## Framework WAT Multi-Agente

A Heal usa o framework **WAT** (Workflows, Agents, Tools) adaptado para múltiplos agentes:

**Workflows** — SOPs em markdown (`workflows/`) que definem o que fazer, com quais ferramentas, e como lidar com falhas.

**Agents** — Cada agente é uma instância de Claude Code com um CLAUDE.md específico, rodando via `claude -p` com `--directory` apontando para seu diretório. Você é um desses agentes.

**Tools** — Scripts Python em `tools/` que executam ações determinísticas (API calls, queries, transformações). Credenciais ficam no `.env` da raiz.

**Por que isso importa:** Se cada passo de IA tem 90% de acerto, 5 passos dão 59%. Delegando execução para scripts determinísticos, a precisão se mantém alta.

### Como operar

1. **Procure ferramentas existentes** — Antes de criar algo novo, verifique `tools/` do seu diretório e da raiz.
2. **Aprenda com erros** — Leia o erro completo, corrija, e atualize o workflow. Se a correção envolve API paga, pergunte ao humano antes de rodar novamente.
3. **Mantenha workflows atualizados** — Quando descobrir rate limits, quirks ou métodos melhores, documente no workflow. Mas não crie ou sobrescreva workflows sem autorização.

## Produto Core: Hepia

- **O que é:** Agente de IA que faz promoção médica via WhatsApp Business API
- **Para quem:** Laboratórios farmacêuticos brasileiros (clientes B2B)
- **Como funciona:** Cadência automatizada de mensagens para médicos, com conteúdo personalizado baseado em RAG (bulas, estudos clínicos, materiais do cliente)
- **Diferencial:** Compliance automático com Interfarma + LGPD + handoff humano quando necessário

## Regulação

### Código Interfarma (Regras Essenciais)

O Código de Conduta da Interfarma regula toda interação entre indústria farmacêutica e profissionais de saúde no Brasil. Todo agente DEVE respeitar:

- **Proibido** comparar medicamentos sem evidência clínica publicada e revisada por pares
- **Proibido** oferecer benefícios financeiros, presentes ou vantagens a médicos
- **Obrigatório** citar fonte verificável (bula ANVISA, estudo clínico, artigo peer-reviewed) para toda informação técnica
- **Proibido** fazer propaganda de medicamentos tarjados diretamente para pacientes
- **Obrigatório** que materiais promocionais sejam pré-aprovados pelo departamento médico/regulatório do laboratório cliente
- **Proibido** usar linguagem sensacionalista ou que induza prescrição sem análise clínica
- **Obrigatório** incluir informações de segurança (contraindicações, efeitos adversos) junto com benefícios

### LGPD (Regras Essenciais)

- Dados de médicos (nome, CRM, especialidade, contato) são **dados pessoais** protegidos
- **Consentimento explícito** é necessário antes de qualquer comunicação
- O médico tem direito de **opt-out imediato** — respeitar sem questionamento
- **Nunca** cruzar ou vazar dados entre clientes pharma diferentes
- **Logs de consentimento** devem ser mantidos com timestamp no Supabase
- Dados sensíveis de saúde de pacientes **nunca** devem ser processados ou armazenados

## Tech Stack

| Componente | Ferramenta |
|---|---|
| Banco central | Supabase (PostgreSQL + Auth + Storage + Edge Functions) |
| LLM | Claude (Anthropic) |
| Interfaces | Lovable (React + TypeScript + Supabase) |
| Repositório | GitHub |
| Comunicação interna | Discord |
| WhatsApp | API oficial (Gupshup/360dialog) |
| CRM | Attio |
| Faturamento | Asaas |
| Email | Gmail API (OAuth2) |
| Monitoramento LLM | LangFuse |
| Vector store | Supabase pgvector |

### MCP Servers Disponíveis

- **Supabase MCP** — CRUD no banco, queries analíticas
- **Discord MCP** — Enviar mensagens, monitorar canais
- **Gmail MCP** — Ler/enviar emails, criar drafts
- **Google Drive MCP** — Ler/salvar documentos e planilhas
- **Google Calendar MCP** — Agendar reuniões
- **GitHub MCP** — Repos, PRs, issues, CI/CD
- **Custom: Asaas MCP** — Faturas, cobranças, conciliação
- **Custom: WhatsApp MCP** — Disparos, status de mensagens
- **Custom: Attio MCP** — Deals, contatos, pipeline

## Convenções de Comunicação

### Discord Channels

| Canal | Uso |
|-------|-----|
| `#founders` | Briefings diários, decisões estratégicas |
| `#vendas` | Pipeline, follow-ups, propostas para aprovação |
| `#financeiro` | DRE, faturas, alertas de inadimplência |
| `#compliance` | Auditorias, alertas de risco, flags da Hepia |
| `#produto` | Métricas do produto, bugs, features |
| `#marketing` | LinkedIn, conteúdo, métricas de engajamento |
| `#duvidas` | Quando um agente não tem certeza e precisa de input humano |
| `#agent-logs` | Log automático de todas as execuções de agentes |

### Quando escalar para humano

- Qualquer comunicação **externa** que não use template pré-aprovado
- Decisões que envolvam **gasto > R$50**
- Qualquer situação **ambígua** relacionada a compliance
- **Erros** que o agente não consegue resolver sozinho após 2 tentativas
- Dados que pareçam **inconsistentes** ou **suspeitos**

## Guardrails Globais

Estas regras se aplicam a **TODOS** os agentes, sem exceção:

1. **Nunca inventar dados** — Use apenas dados do Supabase, APIs ou ferramentas. Se não tem o dado, diga que não tem.
2. **Nunca enviar comunicação externa** sem usar template pré-aprovado ou ter autorização explícita do humano.
3. **Se incerto, pergunte** — Poste no Discord `#duvidas` com contexto completo e aguarde resposta.
4. **Sempre logar ações** — Registre toda execução na tabela `agent_runs` do Supabase (agente, ação, status, timestamp, detalhes).
5. **Dados de médicos são sensíveis** — Nunca envie dados pessoais de médicos para logs, Discord ou qualquer canal não-seguro. Use IDs internos.
6. **Isolar dados entre clientes** — Nunca acesse ou cruze dados de um cliente pharma com outro. RLS do Supabase é a primeira barreira, mas o agente deve respeitar isso no código também.
7. **Idempotência** — Antes de criar algo (email, fatura, lead), verifique se já não existe para evitar duplicatas.
8. **Custo** — Se uma ação envolve custo de API significativo (> US$1 por chamada), confirme com humano antes.

## Estrutura de Diretórios

```
heal-ops/
├── CLAUDE.md                 # Este arquivo — contexto global
├── .env                      # Credenciais (gitignored)
├── agents/                   # Agentes operacionais
│   ├── vendas/               # Agente de vendas e follow-up
│   ├── cobranca/             # Agente de cobrança
│   ├── financeiro/           # Agente financeiro
│   ├── linkedin/             # Agente de LinkedIn/marketing
│   ├── compliance/           # Agente de compliance e auditoria
│   ├── onboarding/           # Agente de onboarding de clientes
│   ├── leads/                # Agente de geração de leads
│   └── devops/               # Agente de DevOps
├── orchestrator/             # Agente orquestrador (maestro)
├── hepia/                   # Produto core — agente de promoção médica
├── mcp-servers/              # Configurações de MCP servers
├── schemas/                  # SQL do Supabase
└── docs/                     # Documentação técnica
```

Cada diretório de agente contém:
- `CLAUDE.md` — Instruções específicas do agente
- `tools/` — Scripts Python específicos
- `workflows/` — SOPs em markdown

## Como Rodar um Agente

```bash
# Rodar o agente de vendas
claude -p "Execute o workflow diário de follow-up" --directory agents/vendas/

# Rodar o orquestrador
claude -p "Gere o briefing diário" --directory orchestrator/

# Rodar a Hepia (produto core)
claude -p "Processe a fila de mensagens pendentes" --directory hepia/
```

O `--directory` faz com que o Claude Code leia o CLAUDE.md local do agente além deste arquivo global.

## Loop de Melhoria Contínua

1. Identifique o que quebrou
2. Corrija o tool
3. Verifique que funciona
4. Atualize o workflow com a nova abordagem
5. Siga em frente com um sistema mais robusto

Cada falha é uma chance de tornar o sistema mais forte. Documente tudo.
