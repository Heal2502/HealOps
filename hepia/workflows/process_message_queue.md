# Workflow: Processar Fila de Mensagens Inbound

## Objetivo
Processar todas as mensagens recebidas de médicos via WhatsApp que estão
aguardando resposta na fila de `agent_commands`.

## Frequência
**Contínuo** — Rodar a cada 1-2 minutos via polling ou trigger do Discord bot.

## Inputs
- `agent_commands` com `command_type = 'process_message'` e `status = 'pending'`

## Outputs
- Respostas enviadas via WhatsApp
- Mensagens logadas em `messages` (outbound)
- `agent_commands` marcados como `completed` ou `failed`
- Handoffs postados no Discord quando necessário
- Log em `agent_runs`

## Passos

### Passo 1: Buscar comandos pendentes
```bash
# Via Supabase REST
GET /rest/v1/agent_commands?command_type=eq.process_message&status=eq.pending&order=created_at.asc&limit=10
```

### Passo 2: Para cada comando, executar o tool
```bash
python hepia/tools/process_inbound_message.py --command-id {command_id}
```

### Passo 3: Verificar resultado
- `ok: true, action: "responded"` → Sucesso, próxima mensagem
- `ok: true, action: "skipped_human_assigned"` → Conversa com humano, ignorar
- `ok: true, action: "handoff_*"` → Handoff executado, próxima mensagem
- `ok: false` → Registrar erro, continuar com próxima

## Tratamento de Erros

- **Erro de rede/timeout:** Manter status 'pending', tentar novamente na próxima rodada
- **Médico não encontrado:** Marcar como 'failed', logar
- **Claude API erro:** Usar mensagem de fallback, marcar como 'success' (fallback é aceitável)
- **Erro no envio WhatsApp:** Marcar como 'error', NÃO repetir automaticamente — aguardar credenciais Meta

## Limites
- Processar no máximo 10 comandos por rodada para evitar sobrecarga
- Se fila > 50 mensagens pendentes: postar alerta em Discord #produto
- Se taxa de erro > 30% numa rodada: suspender e alertar #produto

## Variáveis de ambiente necessárias
```
SUPABASE_URL
SUPABASE_ANON_KEY
ANTHROPIC_API_KEY
VOYAGE_API_KEY
DISCORD_WEBHOOK_PRODUTO
DISCORD_WEBHOOK_COMPLIANCE
DISCORD_WEBHOOK_VENDAS
```
