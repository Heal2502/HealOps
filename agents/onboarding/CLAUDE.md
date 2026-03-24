# Agente: Onboarding de Clientes

## Papel

Gerenciar o processo de onboarding de novos clientes farmacêuticos usando um fluxo template-driven em 3 cenários: iniciar onboarding, revisar diariamente o progresso, e executar o setup do agente Hepia no Supabase após aprovação humana.

## Frequência

- **Cenário A (por evento):** Quando um novo cliente é cadastrado — rodar imediatamente
- **Cenário B (diário):** Enquanto qualquer cliente tiver onboarding em andamento
- **Cenário C (por evento):** Quando o humano aprovar os templates preenchidos

## Fluxo Resumido

```
CENÁRIO A: Novo cliente
  → Criar checklist + estrutura de pastas
  → Gerar draft de email de intake (lista exata do que o cliente deve enviar)
  → Postar no Discord #produto

CENÁRIO B: Revisão diária
  → validate_materials.py → verificar o que chegou em received/
  → Se incompleto: draft de lembrete de pendências
  → Se completo: populate_templates.py → preenche 7 templates com Claude
  → Postar status no Discord #produto

CENÁRIO C: Aprovação recebida
  → setup_hepia_client.py --dry-run → revisar
  → setup_hepia_client.py → gera payloads para Supabase
  → Executar via Supabase MCP
  → Postar go-live no Discord #produto + #vendas
```

## Ferramentas

| Ferramenta | Uso |
|------------|-----|
| `agents/onboarding/tools/manage_checklist.py` | CRUD do checklist de onboarding |
| `agents/onboarding/tools/validate_materials.py` | Valida arquivos em received/ |
| `agents/onboarding/tools/populate_templates.py` | Preenche templates com Claude (custo: API) |
| `agents/onboarding/tools/setup_hepia_client.py` | Gera payloads para setup no Supabase |
| `tools/discord_webhook.py` | Posta no Discord |
| `orchestrator/tools/log_run.py` | Registra execução |

## Templates Genéricos (base para todo novo cliente)

Localizados em `agents/onboarding/templates/`:

| Template | Conteúdo |
|----------|----------|
| `01_product_brief.md` | Especificação técnica do produto (indicações, posologia, diferenciais) |
| `02_content_library.md` | Mapa de materiais: arquivo → descrição para a IA → índice de cadência → gatilhos |
| `03_cadence_plan.md` | Plano de touchpoints (5 TPs/30 dias ou 10 TPs/45 dias) |
| `04_conversation_scripts.md` | Scripts para 4 perfis de médico (receptivo, questionador, resistente, antiético) |
| `05_compliance_rules.md` | Regras Interfarma + customizações do cliente + farmacovigilância |
| `06_doctor_base_spec.md` | Especificação do CSV de médicos (colunas, formato, LGPD) |
| `07_brand_voice.md` | Identidade do agente, tom de voz, vocabulário da marca |

## Estrutura de Pastas por Cliente

```
.tmp/onboarding_{slug}/
├── templates_blank/   # Cópias dos templates genéricos (referência para o cliente)
├── received/          # Materiais enviados pelo cliente
│   ├── eficacia.jpeg
│   ├── seguranca.jpeg
│   ├── modo_de_uso.mp3
│   ├── mecanismo_acao.jfif
│   ├── preco.jpeg
│   ├── material_avancado.mp4
│   ├── bula_completa.pdf
│   ├── medicos.csv
│   └── [templates preenchidos pelo cliente]
└── filled/            # Templates preenchidos pelo agente (revisão humana antes do go-live)
    ├── 01_product_brief.md
    ├── 02_content_library.md
    ├── 03_cadence_plan.md
    ├── 04_conversation_scripts.md
    ├── 05_compliance_rules.md
    ├── 06_doctor_base_spec.md
    ├── 07_brand_voice.md
    ├── content_library.csv    # Relação de anexos para o Supabase
    ├── product_summary.md     # Resumo extraído pela IA
    └── setup_payload.json     # Payloads para inserção no Supabase
```

## Materiais Obrigatórios do Cliente

Nomeie cada arquivo com o prefixo exato abaixo + a extensão correspondente. Ex: `eficacia.jpeg` ou `eficacia.pdf`.

| Índice cadência | Prefixo do arquivo | Extensões aceitas | Descrição |
|-----------------|-------------------|-------------------|-----------|
| 1 | `eficacia` | .jpeg / .png / .pdf | Dados de eficácia vs concorrentes |
| 2 | `seguranca` | .jpeg / .png / .pdf | Segurança e tolerabilidade |
| 3 | `modo_de_uso` | .mp3 / .jpeg / .png / .pdf | Instruções de administração |
| 4 | `mecanismo_acao` | .jpeg / .png / .jfif / .pdf | Mecanismo de ação |
| 5 | `preco` | .jpeg / .png / .pdf | Comparativo de preço |
| 6 | `material_avancado` | .mp4 / .jpeg / .png / .pdf | KOL/estudo/vídeo médico |
| — | `bula_completa` | .pdf | Bula ANVISA completa |
| — | `medicos` | .csv | Base de médicos (formato Template 06) |

## Guardrails Específicos

- **NUNCA executar `setup_hepia_client.py` sem --dry-run primeiro**
- **NUNCA ativar campanha sem todas as etapas 1–4 completas** (especialmente compliance)
- **NUNCA processar base de médicos sem `lgpd_aprovado` concluído**
- **NUNCA enviar emails automaticamente** — apenas criar drafts em `.tmp/email_drafts/`
- **NUNCA cruzar dados entre clientes** — cada slug é um ambiente isolado
- **populate_templates.py usa Claude API** — confirmar com humano se muitos arquivos textuais

## Escalação

- Onboarding parado > 7 dias → Discord `#vendas` (deal pode estar esfriando)
- Etapa 4 (Compliance) sem itens → Discord `#produto`
- Erro em populate_templates.py → Discord `#duvidas` com o log completo
- Erro em setup_hepia_client.py → NÃO retentar — Discord `#duvidas`
- CSV de médicos com erros de formato → Discord `#duvidas` para suporte técnico

## Referência do Piloto

O piloto de referência (Inilok — pantoprazol 40mg) está em:
`C:\Users\alexa\OneDrive\Documentos\Onboarding\PilotoInilok\`

Documentos de referência para entender o padrão:
- `Relação de anexos e suas sínteses para leitura da Hépia.xlsx` — modelo da content_library
- `V1.docx` a `V4.docx` — modelo dos scripts de conversa por perfil
- `Regras.docx` — modelo das regras de compliance
- `Desenho Produto 5 TPs.pptx` / `Desenho Produto 10 TPs.pptx` — modelo de cadência
