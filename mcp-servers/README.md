# MCP Servers — Guia de Setup

## O que são MCP Servers

Model Context Protocol (MCP) permite que Claude Code se conecte a serviços externos (APIs, bancos de dados, ferramentas) de forma padronizada. Cada agente usa MCP servers específicos para suas tarefas.

## MCP Servers Necessários

### Disponíveis (community/oficiais)

| MCP Server | Uso na Heal | Setup |
|---|---|---|
| **Supabase MCP** | CRUD no banco, queries | `npx @supabase/mcp-server` |
| **GitHub MCP** | Repos, PRs, CI/CD | Integrado no Claude Code |
| **Google Drive MCP** | Docs, planilhas | `npx @anthropic/google-drive-mcp` |
| **Gmail MCP** | Emails, drafts | `npx @anthropic/gmail-mcp` |
| **Google Calendar MCP** | Reuniões | `npx @anthropic/google-calendar-mcp` |

### Custom (a construir)

| MCP Server | Uso | API Base |
|---|---|---|
| **Discord MCP** | Mensagens, canais | Discord Bot API |
| **Asaas MCP** | Faturas, cobranças | api.asaas.com |
| **Attio MCP** | CRM, deals, contatos | api.attio.com |
| **WhatsApp MCP** | Mensagens, status | Graph API (Meta) |

## Como Configurar

### 1. Supabase MCP

Adicionar ao `~/.claude/settings.json`:
```json
{
  "mcpServers": {
    "supabase": {
      "command": "npx",
      "args": ["-y", "@supabase/mcp-server"],
      "env": {
        "SUPABASE_URL": "sua-url",
        "SUPABASE_SERVICE_ROLE_KEY": "sua-key"
      }
    }
  }
}
```

### 2. MCP Servers Custom

Para serviços sem MCP server oficial, construir usando o Claude Agent SDK:

```python
# Exemplo: Asaas MCP Server (esqueleto)
from claude_agent_sdk import MCPServer, tool

class AsaasMCP(MCPServer):
    @tool
    def list_invoices(self, status: str = "PENDING"):
        """Lista faturas do Asaas por status."""
        # Implementar chamada à API do Asaas
        pass

    @tool
    def get_invoice(self, invoice_id: str):
        """Busca detalhes de uma fatura específica."""
        pass

    @tool
    def create_invoice(self, customer_id: str, value: float, due_date: str):
        """Cria nova fatura."""
        pass
```

## Prioridade de Implementação

1. **Supabase MCP** — Todos os agentes precisam (Semana 1)
2. **Discord MCP** — Comunicação entre agentes (Semana 1)
3. **Gmail MCP** — Agentes de vendas e cobrança (Semana 2)
4. **Asaas MCP** — Agente de cobrança e financeiro (Semana 3)
5. **Attio MCP** — Agente de vendas (Semana 3)
6. **WhatsApp MCP** — Hepia (Mês 2)
7. **Google Drive/Calendar** — Agentes diversos (Mês 2)
