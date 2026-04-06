# Workflow: Cadência Diária de Touchpoints

## Objetivo
Disparar mensagens proativas para médicos cujo próximo touchpoint
na cadência está vencido, respeitando horário comercial e limites de frequência.

## Frequência
**A cada 15 minutos entre 8h e 19h BRT, de segunda a sexta.**

Ideal: pg_cron na Edge Function `cadence-cron` ou cron job no servidor.

Alternativa manual:
```bash
python hepia/tools/execute_cadence.py
```

## Inputs
- `doctor_cadence_progress` com `status = 'active'` e `next_touchpoint_at <= now()`
- `doctors` com `consent_status = 'consented'` e `opted_out = false`
- `touchpoints` com conteúdo do touchpoint
- `cadences` com configuração da cadência

## Outputs
- Mensagens enviadas via WhatsApp (outbound, actor='hepia')
- `doctor_cadence_progress` atualizado (current_touchpoint + 1, next_touchpoint_at)
- Log em `agent_runs`

## Passos

### Passo 1: Verificar horário
O script já verifica internamente. Se fora de 8h-19h BRT ou fim de semana, aborta.

### Passo 2: Executar
```bash
# Dry-run para revisar antes (recomendado na primeira execução)
python hepia/tools/execute_cadence.py --dry-run

# Execução real
python hepia/tools/execute_cadence.py

# Filtrar por cliente específico
python hepia/tools/execute_cadence.py --client-id UUID
```

### Passo 3: Verificar resultado
```json
{
  "checked": 15,
  "sent": 8,
  "skipped": [...],
  "errors": [],
  "dry_run": false
}
```

- `sent > 0` → Sucesso
- `errors` não vazio → Investigar e corrigir antes da próxima rodada
- `skipped` → Normal (fora de horário, sem consent, limite diário atingido)

## Regras de Negócio

| Regra | Configuração |
|-------|-------------|
| Horário de envio | 8h-19h BRT |
| Dias de envio | Segunda a sexta |
| Máx. proativas/médico/dia | 1 |
| Intervalo mínimo entre TPs | Definido em `cadences.min_interval_days` (default: 2 dias) |
| Consent obrigatório | `doctors.consent_status = 'consented'` |

## Tratamento de Erros

- **Fora do horário:** Abortar silenciosamente, executar na próxima janela
- **Médico sem consent:** Pular, logar em `skipped`
- **Touchpoint sem conteúdo:** Registrar em `errors`, alertar #produto
- **Falha no envio WhatsApp:** Não marcar touchpoint como enviado — tentar novamente
- **Cadência completa:** Marcar `status = 'completed'` automaticamente

## Alertas Discord

- `errors` não vazio → Postar resumo em #produto
- `sent = 0` mas `checked > 10` → Possível problema, verificar
- Opt-out rate > 10% numa campanha → Alertar #produto + #compliance

## Setup da Edge Function (Fase 4)

A Edge Function `cadence-cron` vai substituir a execução manual:
```
cron: "*/15 8-18 * * 1-5"  -- a cada 15min, 8h-18h, seg-sex
```
Ela chama `execute_cadence.py` via subprocess ou replica a lógica em TypeScript.
