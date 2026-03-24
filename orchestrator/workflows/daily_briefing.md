# Workflow: Briefing Diário

## Objetivo

Gerar e postar o briefing executivo diário da Heal no Discord `#founders`.

## Quando Rodar

Todo dia às 8h. Rodar antes de qualquer outro agente.

## Ferramentas Disponíveis

Raiz do projeto: `C:\Users\alexa\OneDrive\Documentos\heal-ops`

- `C:\Users\alexa\OneDrive\Documentos\heal-ops\orchestrator\tools\read_state.py` — Lê métricas de `.tmp/heal_state.json`
- `C:\Users\alexa\OneDrive\Documentos\heal-ops\orchestrator\tools\log_run.py` — Registra execução em `.tmp/agent_runs.jsonl`
- `C:\Users\alexa\OneDrive\Documentos\heal-ops\tools\discord_webhook.py` — Posta no Discord (**atenção: fica na raiz do projeto, não em `orchestrator/tools/`**)

## Passo a Passo

### Passo 1 — Verificar quais agentes rodaram nas últimas 24h

```bash
cd "C:\Users\alexa\OneDrive\Documentos\heal-ops" && python orchestrator/tools/log_run.py check-yesterday --agents orquestrador onboarding vendas financeiro compliance
```

Anote quais agentes **não rodaram** ou rodaram com **error/warning**. Isso vai para a seção `INFRA` do briefing.

> **Nota:** `check-yesterday` cobre as últimas 24h, não apenas o dia calendário anterior. Isso garante que agentes event-driven (como onboarding) sejam capturados mesmo que rodem durante o dia.

### Passo 2 — Ler métricas e onboardings ativos

```bash
cd "C:\Users\alexa\OneDrive\Documentos\heal-ops" && python orchestrator/tools/read_state.py
```

Para cada seção (`vendas`, `financeiro`, `produto`, `compliance`, `infra`), verifique se `"disponivel": true`. Se falso, o campo correspondente no briefing deve dizer **"Dado indisponível"** — nunca inventar números.

A seção `onboarding` é **sempre populada automaticamente** a partir do `onboarding_index.json` — não requer `disponivel: true`.

### Passo 3 — Compilar o briefing

Monte o briefing no formato abaixo. Regras:
- **Nunca inventar métricas** — use "Dado indisponível" para campos com `disponivel: false` ou valores `null`
- **Conciso** — legível em 3 minutos
- **3 destaques** — os itens realmente mais críticos do dia (não inventar se não houver urgências, escrever "Nenhuma ação urgente identificada")
- **Tom factual** — "Receita 15% abaixo da meta" e não "ALERTA: receita em queda!"

```
☀️ BRIEFING DIÁRIO — HEAL
[Data por extenso] | Gerado às [hora]

━━━ DESTAQUES ━━━
1. [Item mais importante — ou "Nenhuma ação urgente identificada"]
2. [Segundo item — omitir se não houver]
3. [Terceiro item — omitir se não houver]

━━━ VENDAS ━━━
Pipeline: X deals ativos (R$ XXk total)
Novos leads: X | Follow-ups pendentes: X
Propostas aguardando resposta: X

━━━ FINANCEIRO ━━━
Receita do mês: R$ XX.XXX / R$ XX.XXX meta (XX%)
Faturas pendentes: X (R$ X.XXX)
Inadimplência: R$ X.XXX (X faturas > 15 dias)

━━━ ONBOARDING ━━━
Clientes em andamento: X
[Para cada cliente: Nome — Etapa X/5 (XX%)]
[ou "Nenhum onboarding ativo"]

━━━ PRODUTO ━━━
Campanhas ativas: X | Médicos alcançados: X
Engajamento: XX% | Conversas hoje: X
Novos médicos onboarded no mês: X

━━━ COMPLIANCE ━━━
Auditorias 24h: X mensagens | OK: X% | Flags: X
Violações: [nenhuma / detalhes]

━━━ INFRA ━━━
Agentes: X/X rodaram com sucesso nas últimas 24h
[Listar agentes que falharam, se houver]

━━━ AÇÕES NECESSÁRIAS ━━━
☐ [Ação 1 — responsável sugerido]
☐ [Ação 2 — ou "Nenhuma ação pendente"]
```

### Passo 4 — Alertas urgentes (antes do briefing, se necessário)

Se alguma condição abaixo for verdadeira, poste um alerta **separado** no Discord `#founders` **antes** do briefing:

- 2 ou mais agentes falharam nas últimas 24h
- Há violação grave de compliance (`compliance.violacoes` não vazio com severidade alta)
- Inadimplência > 30% da receita do mês

Alerta de exemplo:
```
🚨 ALERTA URGENTE — [motivo em uma linha]
Detalhe: [o que aconteceu]
Ação recomendada: [o que fazer]
```

Comando para postar o alerta:
```bash
cd "C:\Users\alexa\OneDrive\Documentos\heal-ops" && python tools/discord_webhook.py --channel founders --message "🚨 ALERTA URGENTE — ..."
```

### Passo 5 — Postar o briefing

```bash
cd "C:\Users\alexa\OneDrive\Documentos\heal-ops" && python tools/discord_webhook.py --channel founders --message "☀️ BRIEFING DIÁRIO — HEAL
[conteúdo compilado no passo 3]"
```

### Passo 6 — Registrar execução

```bash
cd "C:\Users\alexa\OneDrive\Documentos\heal-ops" && python orchestrator/tools/log_run.py log --agent orquestrador --status success --summary "Briefing postado — [resumo em 1 linha do dia]"
```

Se algo falhou:
```bash
cd "C:\Users\alexa\OneDrive\Documentos\heal-ops" && python orchestrator/tools/log_run.py log --agent orquestrador --status error --summary "[o que falhou]"
```

## Tratamento de Erros

| Situação | O que fazer |
|---|---|
| `read_state.py` retorna tudo `disponivel: false` | Montar briefing com "Dado indisponível" em tudo. Destacar nos DESTAQUES que o state file precisa ser atualizado. |
| `discord_webhook.py` retorna erro HTTP | Verificar a variável `DISCORD_WEBHOOK_FOUNDERS` no `.env`. Tentar novamente. |
| Arquivo `.tmp/heal_state.json` não existe | Rodar `cd "C:\Users\alexa\OneDrive\Documentos\heal-ops" && python orchestrator/tools/read_state.py --init` para criar o template, depois pedir ao usuário que preencha os dados. |

## Notas

- Quando o Supabase estiver configurado, o `read_state.py` será substituído por queries SQL diretas. O fluxo deste workflow não muda.
- O arquivo `.tmp/heal_state.json` deve ser atualizado manualmente (ou por outros agentes) com os dados reais do dia.
- A seção `onboarding` é lida automaticamente de `.tmp/onboarding_index.json` — nunca precisa de atualização manual.
- O agente de onboarding **deve** chamar `log_run.py log` ao final de cada execução (Cenários A, B e C) para aparecer no `check-yesterday`.
