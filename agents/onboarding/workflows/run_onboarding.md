# Workflow: Agente de Onboarding (Template-Driven)

## Objetivo

Gerenciar o onboarding de novos clientes farmacêuticos em 3 cenários: (A) iniciar onboarding de novo cliente, (B) revisar diariamente o progresso e cobrar materiais, (C) executar setup do agente Hepia após aprovação dos templates.

## Quando Rodar

- **Cenário A — Por evento:** Quando um novo cliente for informado (rodar imediatamente)
- **Cenário B — Diário:** Enquanto qualquer cliente tiver onboarding em andamento
- **Cenário C — Por evento:** Quando o humano aprovar os templates preenchidos

## Ferramentas Disponíveis

```
agents/onboarding/tools/manage_checklist.py    — CRUD do checklist de onboarding
agents/onboarding/tools/validate_materials.py  — Valida arquivos recebidos em received/
agents/onboarding/tools/populate_templates.py  — Preenche templates com dados do cliente (Claude)
agents/onboarding/tools/setup_hepia_client.py — Configura cliente no Supabase (com --dry-run)
tools/discord_webhook.py                       — Posta no Discord
orchestrator/tools/log_run.py                  — Registra execução
```

> Caminhos relativos à raiz do projeto: `c:\Users\alexa\OneDrive\Documentos\heal-ops\`

---

## Cenário A: Novo Cliente (por evento)

### Passo 1 — Coletar dados do cliente

Perguntar (ou receber como input):
- Nome completo da empresa / laboratório
- Slug único (sem espaços, sem acentos — ex: `laboratorio-abc`)
- Email do contato principal

### Passo 2 — Criar checklist e estrutura de pastas

```bash
python agents/onboarding/tools/manage_checklist.py create \
  --name "Nome da Empresa" \
  --slug nome-da-empresa \
  --contato contato@empresa.com
```

Criar as subpastas de trabalho do cliente:
```bash
mkdir -p .tmp/onboarding_[slug]/received
mkdir -p .tmp/onboarding_[slug]/filled
mkdir -p .tmp/onboarding_[slug]/templates_blank
```

Copiar templates genéricos como referência para o cliente:
```bash
cp agents/onboarding/templates/*.md .tmp/onboarding_[slug]/templates_blank/
```

### Passo 3 — Gerar draft de email de intake

Salvar em `.tmp/email_drafts/[slug]_intake_[data].txt` com o seguinte conteúdo:

```
Assunto: Início do onboarding — [Nome da Empresa] | Heal

Olá [Nome do contato],

Estamos animados para começar o onboarding da [Nome da Empresa] na plataforma Hepia!

Para configurarmos o agente de promoção médica, precisamos que você nos envie os seguintes materiais:

MATERIAIS OBRIGATÓRIOS (cadência proativa):
1. Eficácia — Imagem ou documento com dados de eficácia do produto (índice 1 da cadência)
2. Segurança — Material sobre segurança e tolerabilidade (índice 2)
3. Modo de uso — Áudio, imagem ou documento com instruções de administração (índice 3)
4. Mecanismo de ação — Imagem ou material visual sobre como o produto age (índice 4)
5. Preço — Comparativo de custo vs principal concorrente (índice 5)
6. Material avançado — Vídeo médico, estudo ou depoimento de KOL (índice 6)

DOCUMENTOS DE REFERÊNCIA:
- Bula completa do produto (PDF)
- Base de médicos (CSV — instruções detalhadas no Template 06 em anexo)

TEMPLATES PARA PREENCHIMENTO (em anexo):
- Template 01: Especificação do produto
- Template 02: Biblioteca de conteúdo (lista cada material + descrição para a IA)
- Template 03: Plano de cadência (5 ou 10 touchpoints)
- Template 05: Regras de compliance (requer assinatura do regulatório)
- Template 07: Guia de tom de voz

Envie todos os arquivos para: [CANAL/EMAIL DE ENTREGA]

Qualquer dúvida, estamos à disposição!

Att,
Time Heal
```

### Passo 4 — Anunciar no Discord

```bash
python tools/discord_webhook.py --channel produto --message "🆕 **Onboarding iniciado: [Nome da Empresa]**
Contato: [email]
Templates genéricos copiados. Draft de email de intake salvo em .tmp/email_drafts/.
Aguardando envio dos materiais pelo cliente."
```

### Passo 5 — Registrar execução

```bash
python orchestrator/tools/log_run.py log --agent onboarding --status success \
  --summary "Onboarding iniciado: [Nome da Empresa] ([slug])"
```

---

## Cenário B: Revisão Diária (rotina)

### Passo 1 — Listar clientes ativos

```bash
python agents/onboarding/tools/manage_checklist.py list
```

Se não houver clientes (`"clientes": []`), registrar e encerrar:
```bash
python orchestrator/tools/log_run.py log --agent onboarding --status success \
  --summary "Nenhum onboarding em andamento"
```

### Passo 2 — Para cada cliente em andamento: validar materiais recebidos

```bash
python agents/onboarding/tools/validate_materials.py --slug [slug]
```

Os arquivos em `received/` devem seguir a convenção: prefixo exato + extensão aceita (ex: `eficacia.jpeg`). O script valida pelo prefixo, independente da extensão.

Anote do output:
- `ok`: true/false
- `missing`: lista do que ainda falta
- `warnings`: avisos (arquivos extras não mapeados, etc.)
- `csv_errors`: erros no CSV de médicos

### Passo 3A — Se materiais ainda incompletos (ok: false)

Verificar quantos dias desde o início:
```bash
python agents/onboarding/tools/manage_checklist.py pending --slug [slug] --days 3
```

Se pendências há mais de 3 dias: gerar draft de lembrete em `.tmp/email_drafts/[slug]_lembrete_[data].txt`:

```
Assunto: Pendências no onboarding — [Nome da Empresa]

Olá [Nome do contato],

Estamos aguardando os seguintes materiais para prosseguir com a configuração da Hepia:

[LISTAR ITENS DE missing DO validate_materials.py]

Assim que recebermos, configuramos o agente imediatamente.

Att,
Time Heal
```

> Nunca enviar o email automaticamente. Apenas criar o draft.

### Passo 3B — Se todos os materiais presentes (ok: true)

Rodar preenchimento automático dos templates:

```bash
python agents/onboarding/tools/populate_templates.py --slug [slug]
```

Após conclusão, postar no Discord:

```bash
python tools/discord_webhook.py --channel produto --message "✍️ **Templates preenchidos: [Nome do Cliente]**
Templates prontos para revisão em .tmp/onboarding_[slug]/filled/
Revisar os 7 arquivos e, se aprovados, acionar o Cenário C para setup no Supabase."
```

Atualizar checklist:
```bash
python agents/onboarding/tools/manage_checklist.py update \
  --slug [slug] --etapa 2 --item materiais_promocionais --status done \
  --nota "Materiais recebidos e templates preenchidos em [data]"
```

### Passo 4 — Postar status geral no Discord

```bash
python tools/discord_webhook.py --channel produto --message "📋 **Onboarding: [Nome do Cliente]**
Progresso: X/14 itens | Etapa atual: [Etapa N]
Materiais recebidos: [lista] ✅
Pendentes: [lista] ⏳
[Se draft criado: 📧 Draft de lembrete salvo em .tmp/email_drafts/]"
```

### Passo 5 — Escalações especiais

**Onboarding parado há mais de 7 dias sem avanço:**
```bash
python tools/discord_webhook.py --channel vendas --message "⚠️ **Onboarding travado: [Nome do Cliente]**
Em andamento há X dias sem materiais novos. Deal pode estar esfriando.
Última atualização: [data]. Faltam: [itens].
Recomendação: contato comercial para verificar situação."
```

**Etapa 4 (Compliance) sem nenhum item concluído:**
```bash
python tools/discord_webhook.py --channel produto --message "🔴 **Compliance pendente: [Nome do Cliente]**
Template 05 ainda não recebido/aprovado.
Ação: verificar se cliente entendeu os requisitos Interfarma/LGPD."
```

### Passo 6 — Registrar execução

```bash
python orchestrator/tools/log_run.py log --agent onboarding --status success \
  --summary "Revisão: [N] clientes, [N] com materiais completos, [N] drafts criados"
```

---

## Cenário C: Setup no Supabase (após aprovação humana)

Acionado quando o humano confirma que os templates em `filled/` estão aprovados.

### Passo 1 — Dry-run para verificar

```bash
python agents/onboarding/tools/setup_hepia_client.py --slug [slug] --dry-run
```

Verificar o output. Se parecer correto, prosseguir.

### Passo 2 — Execução real

```bash
python agents/onboarding/tools/setup_hepia_client.py --slug [slug]
```

O script gera `.tmp/onboarding_[slug]/filled/setup_payload.json` com todos os payloads.
Usar Supabase MCP para executar cada operação (clients, knowledge_base, doctors, campaigns, campaign_doctors).

### Passo 3 — Atualizar checklist para go-live

```bash
python agents/onboarding/tools/manage_checklist.py update \
  --slug [slug] --etapa 4 --item lgpd_aprovado --status done

python agents/onboarding/tools/manage_checklist.py update \
  --slug [slug] --etapa 5 --item aprovacao_final --status done
```

### Passo 4 — Anunciar go-live

```bash
python tools/discord_webhook.py --channel produto --message "✅ **[Nome do Cliente] — Setup Hepia concluído!**
knowledge_base carregada | médicos importados | campanha criada (status: draft)
Próximo passo: aprovação regulatória dos materiais no Supabase (status pending → approved)."

python tools/discord_webhook.py --channel vendas --message "🎉 **[Nome do Cliente] pronto para go-live!**
Setup técnico 100% completo. Aguardando aprovação regulatória para ativar campanha."
```

### Passo 5 — Registrar execução

```bash
python orchestrator/tools/log_run.py log --agent onboarding --status success \
  --summary "Setup Hepia concluído: [Nome do Cliente] ([slug])"
```

---

## Atualizar Item do Checklist Manualmente

Quando o humano informar que um item foi concluído:

```bash
python agents/onboarding/tools/manage_checklist.py update \
  --slug [slug] \
  --etapa [1-5] \
  --item [chave_do_item] \
  --status done \
  --nota "Concluído em [data]"
```

Chaves disponíveis por etapa:
- **Etapa 1:** `contrato_assinado`, `dados_empresa`, `faturamento_asaas`
- **Etapa 2:** `bulas_pdf`, `estudos_clinicos`, `materiais_promocionais`, `guia_marca`
- **Etapa 3:** `base_medicos`, `cadencia`, `mensagens_aprovadas`
- **Etapa 4:** `checklist_interfarma`, `politica_optout`, `farmacovigilancia`, `lgpd_aprovado`
- **Etapa 5:** `teste_piloto`, `aprovacao_final`, `campanha_ativada`

---

## Guardrails Críticos

- **NUNCA rodar `setup_hepia_client.py` sem --dry-run primeiro**
- **NUNCA ativar campanha (`campanha_ativada`) sem etapas 1–4 100% completas**
- **NUNCA processar base de médicos sem `lgpd_aprovado` concluído**
- **NUNCA enviar emails automaticamente** — apenas criar drafts em `.tmp/email_drafts/`
- **NUNCA cruzar dados entre clientes** — cada slug é isolado
- **populate_templates.py usa Claude API (custo)** — confirmar com humano antes de rodar em clientes com muitos materiais (> 10 arquivos textuais)

## Escalações

- Onboarding parado > 7 dias → Discord `#vendas`
- Cliente sem compliance (etapa 4 vazia) → Discord `#produto`
- Erro no `populate_templates.py` → Discord `#duvidas` com log do erro
- Erro no `setup_hepia_client.py` → NÃO tentar novamente — Discord `#duvidas`
- Formato incompatível de CSV → Discord `#duvidas`

## Cenário D: Trigger via Dashboard Lovable (agent_commands)

O dashboard `/client/onboarding` insere em `agent_commands`:
- `command_type = 'run_onboarding'`
- `payload = { slug, company_name, file_urls: { eficacia, ... }, files_count }`
- `status = 'pending'`

Arquivos já em Supabase Storage: `client-materials/{client_id}/{prefix}.{ext}`

### Polling pelo agente

```bash
GET https://{SUPABASE_URL}/functions/v1/trigger-onboarding
Authorization: Bearer {SUPABASE_SERVICE_ROLE_KEY}
```

Resposta: `{ command: { id, client_id, payload, clients: { name, slug } } }`
Sem pendentes: `{ command: null }`

O GET já marca o comando como `processing` e atualiza `onboarding_submissions` automaticamente.

### Baixar arquivos

Cada entry de `payload.file_urls` é um storage path `client-materials/{client_id}/{prefix}.{ext}`.
Baixar via Supabase MCP e salvar em `.tmp/onboarding_{slug}/received/`.
Então rodar o fluxo normal (Cenário B → C).

### Marcar conclusão

```bash
POST https://{SUPABASE_URL}/functions/v1/trigger-onboarding
Authorization: Bearer {SUPABASE_SERVICE_ROLE_KEY}
Body: { "command_id": "...", "status": "completed", "result": {...}, "error_message": null }
```

Atualiza `agent_commands.status` + `onboarding_submissions.status`.
O frontend recebe via Supabase Realtime automaticamente.

---

## Notas

- Os templates genéricos estão em `agents/onboarding/templates/` — não modificar sem autorização do humano
- O piloto de referência (Inilok) está em `C:\Users\alexa\OneDrive\Documentos\Onboarding\PilotoInilok\`
- Quando Supabase estiver totalmente configurado, `setup_hepia_client.py` será atualizado para inserções diretas via Supabase MCP
