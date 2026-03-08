# Template 06 — Especificação da Base de Médicos

> **Instruções:** A base de médicos deve ser enviada como arquivo CSV com o nome `medicos.csv`. Esta especificação define o formato obrigatório. Leia todas as seções antes de preparar o arquivo.

---

## 1. Formato do Arquivo

| Campo | Valor |
|-------|-------|
| Tipo de arquivo | CSV (separado por vírgula) |
| Encoding | UTF-8 |
| Cabeçalho | Obrigatório na primeira linha |
| Nome do arquivo | `medicos.csv` |
| Tamanho máximo | Sem limite (importado em lotes de 500) |

---

## 2. Colunas Obrigatórias

```csv
nome,crm,estado_crm,especialidade,telefone,email,cidade,estado,consent_status
```

| Coluna | Tipo | Obrigatório | Descrição | Exemplo |
|--------|------|-------------|-----------|---------|
| `nome` | texto | ✅ | Nome completo do médico com título | "Dr. João da Silva" |
| `crm` | texto | ✅ | Número do CRM (somente dígitos) | "123456" |
| `estado_crm` | texto | ✅ | UF do CRM (2 letras maiúsculas) | "SP" |
| `especialidade` | texto | ✅ | Especialidade médica | "Gastroenterologia" |
| `telefone` | texto | ✅ | WhatsApp com DDI+DDD (somente dígitos) | "5511999999999" |
| `email` | texto | ❌ | Email profissional | "joao@clinica.com.br" |
| `cidade` | texto | ❌ | Cidade de atuação | "São Paulo" |
| `estado` | texto | ❌ | UF de atuação (2 letras maiúsculas) | "SP" |
| `consent_status` | enum | ✅ | Status de consentimento LGPD | `pending` ou `opted_in` |

---

## 3. Valores Permitidos por Coluna

**`consent_status`:**
- `pending` — Consentimento ainda não coletado. A Hepia solicitará no primeiro contato via WhatsApp. *(Valor padrão recomendado)*
- `opted_in` — Médico já deu consentimento explícito antes de ser incluído na base. Neste caso, o cliente deve manter registro do consentimento (data, meio, texto aceito).

> ⚠️ **LGPD:** Nunca incluir um médico com `consent_status = opted_in` sem ter registro documentado do consentimento. Caso de violação grave.

**`telefone`:**
- Formato internacional: DDI (55 para Brasil) + DDD + número
- Somente dígitos, sem espaços, traços ou parênteses
- Exemplos válidos: `5511999999999`, `5521988887777`
- Inválido: `(11) 99999-9999`, `+55 11 99999-9999`

---

## 4. Exemplo de CSV Válido

```csv
nome,crm,estado_crm,especialidade,telefone,email,cidade,estado,consent_status
Dr. João da Silva,123456,SP,Gastroenterologia,5511999990001,joao@clinica.com.br,São Paulo,SP,pending
Dra. Maria Oliveira,654321,RJ,Clínica Médica,5521988880002,maria@hospital.com.br,Rio de Janeiro,RJ,pending
Dr. Carlos Santos,111222,MG,Gastroenterologia,5531977770003,,Belo Horizonte,MG,opted_in
```

---

## 5. Validações Automáticas

O agente de onboarding validará automaticamente o CSV antes de importar. O arquivo será rejeitado se:

| Validação | Critério |
|-----------|---------|
| Colunas obrigatórias | Todas as 6 colunas obrigatórias presentes |
| `telefone` | Somente dígitos, mínimo 12 caracteres (DDI+DDD+número) |
| `crm` | Somente dígitos |
| `estado_crm` / `estado` | Exatamente 2 letras maiúsculas (UF válida brasileira) |
| `consent_status` | Somente `pending` ou `opted_in` |
| Duplicatas | Mesmo CRM + estado_crm não pode aparecer duas vezes |
| Linhas vazias | Sem linhas com `nome` ou `telefone` em branco |

---

## 6. Segmentação (Opcional)

Se a campanha tiver segmentação por especialidade, região ou perfil de prescrição, inclua colunas adicionais:

| Coluna adicional | Tipo | Descrição | Exemplo |
|-----------------|------|-----------|---------|
| `segmento` | texto | Grupo de segmentação | "alto_prescrito", "potencial", "novo" |
| `prioridade` | inteiro | Ordem de contato (1 = maior prioridade) | 1, 2, 3 |
| `regiao` | texto | Região comercial interna | "Sul", "Nordeste" |

---

## 7. Informações de Consentimento LGPD para Novos Médicos

Quando `consent_status = pending`, a Hepia enviará a seguinte mensagem no primeiro contato (personalizar abaixo):

```
Olá Dr(a). [NOME_MÉDICO], tudo bem?

Sou representante da [LABORATÓRIO] e gostaria de compartilhar informações sobre [PRODUTO], indicado para [INDICAÇÃO].

Posso prosseguir? Se preferir não receber nossas mensagens, basta responder "SAIR" a qualquer momento.
```

> O consentimento é registrado em `doctors.consent_date` com timestamp no momento em que o médico responde sem opt-out.

---

## 8. Checklist de Entrega

- [ ] Arquivo nomeado `medicos.csv`
- [ ] Encoding UTF-8 (salvar como UTF-8 no Excel: Arquivo → Salvar como → CSV UTF-8)
- [ ] Todas as colunas obrigatórias presentes com cabeçalho correto
- [ ] Telefones no formato internacional (DDI+DDD+número, somente dígitos)
- [ ] `consent_status` preenchido para todos os registros
- [ ] Sem dados de pacientes (somente dados de profissionais de saúde)
- [ ] Sem médicos com opt-out prévio incluídos na lista
