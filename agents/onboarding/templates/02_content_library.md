# Template 02 — Biblioteca de Conteúdo (Relação de Anexos)

> **Instruções:** Este é o mapa de todos os materiais que a Hepia usará nas conversas com médicos. Para cada arquivo que você enviar, preencha uma linha nesta tabela. O campo `description_for_ai` é o mais importante: ele é a instrução que diz à IA o que aquele arquivo contém e quando enviá-lo.
>
> **Referência do piloto:** No piloto Inilok, este documento era chamado de "Relação de anexos e suas sínteses para leitura da Hépia".

---

## Materiais Obrigatórios (Cadência Proativa)

Estes materiais são enviados em sequência, um por touchpoint, durante a cadência. Os índices 1–6 são obrigatórios.

| file_name | description_for_ai | file_type | cadence_index | send_triggers |
|-----------|-------------------|-----------|---------------|---------------|
| eficacia | [Descreva o que a imagem/documento mostra sobre a eficácia do produto. Ex.: "Gráfico comparando a taxa de resolução de sintomas com o produto X vs concorrente Y, mostrando superioridade estatisticamente significativa em 8 semanas (p<0,05). Fonte: Estudo ABC, 2022."] | jpeg / pdf | 1 | Enviar proativamente no TP1. Também enviar quando o médico perguntar: ["como é a eficácia", "é potente", "funciona mesmo", "o concorrente é melhor"] |
| seguranca | [Descreva o que o material mostra sobre segurança e tolerabilidade. Ex.: "Infográfico destacando o perfil de segurança do produto X, com dados de tolerabilidade em uso prolongado."] | jpeg / pdf | 2 | Enviar proativamente no TP2. Também enviar quando o médico perguntar: ["é seguro", "tem efeitos colaterais", "para uso prolongado", "como é o perfil de tolerabilidade"] |
| modo_de_uso | [Descreva as instruções de uso. Ex.: "Áudio/imagem com as instruções de administração: ingerir inteiro com água, pode tomar antes, durante ou após as refeições."] | jpeg / mp3 / pdf | 3 | Enviar proativamente no TP3. Também enviar quando o médico perguntar: ["como toma", "pode partir", "pode dissolver", "qual o melhor horário", "precisa de jejum"] |
| mecanismo_acao | [Descreva o mecanismo de ação ilustrado. Ex.: "Imagem explicando que o produto bloqueia a enzima X na célula Y, reduzindo a produção de Z."] | jpeg / jfif / pdf | 4 | Enviar proativamente no TP4. Também enviar quando o médico perguntar: ["como age", "qual o mecanismo de ação", "age igual aos concorrentes"] |
| preco | [Descreva o que o material mostra sobre preço. Ex.: "Imagem com o preço ao consumidor (R$ XX) e comparativo mostrando economia de XX% vs principal concorrente."] | jpeg / pdf | 5 | Enviar proativamente no TP5. Também enviar quando o médico perguntar: ["é caro", "quanto custa", "o concorrente é mais barato"] |
| material_avancado | [Descreva o material de profundidade: vídeo médico, estudo clínico resumido, ou depoimento de KOL. Ex.: "Vídeo do Dr. [Nome], especialista em [área], explicando [tema clínico relevante]."] | mp4 / pdf / jpeg | 6 | Enviar proativamente no TP6. Também enviar quando o médico perguntar: ["tem estudos", "outros médicos usam", "gostaria de ver mais evidências"] |

---

## Materiais de Suporte (Resposta Sob Demanda)

Estes materiais NÃO fazem parte da cadência proativa. São enviados apenas quando o médico fizer perguntas específicas.

| file_name | description_for_ai | file_type | cadence_index | send_triggers |
|-----------|-------------------|-----------|---------------|---------------|
| farmacocinetica | [Descreva o gráfico ou dados de PK. Ex.: "Gráfico comparativo de farmacocinética entre produto X e concorrentes, destacando absorção mais controlada e meia-vida mais longa."] | jpeg / jfif | — | Enviar APENAS quando o médico perguntar: ["como é a meia-vida", "como é a curva de absorção", "como é a farmacocinética"] |
| liberacao | [Descreva o material sobre onset e duração. Ex.: "Infográfico mostrando início de ação em até 1h e efeito por até 24h."] | jpeg / pdf | — | Enviar APENAS quando o médico perguntar: ["age rápido", "em quanto tempo começa a agir", "dura o dia todo", "o paciente não vai ficar sem o efeito"] |
| indicacao_especialista | [Descreva o material de endosso. Ex.: "Imagem com citação do Dr. [Nome], presidente da [Sociedade], sobre o uso do produto no tratamento de [condição]."] | jpeg / pdf | — | Enviar APENAS quando o médico perguntar: ["outros médicos estão usando", "alguém mais usa", "tem recomendação de especialista"] |
| bula_completa | [Bula oficial do produto conforme ANVISA.] | pdf | — | Enviar APENAS quando o médico pedir: ["pode me mandar a bula", "quero ver as informações completas", "quero a bula"] |

---

## Como Adicionar Mais Materiais

Se o cliente tiver materiais adicionais além dos listados acima, adicione linhas seguindo o mesmo padrão:

| file_name | description_for_ai | file_type | cadence_index | send_triggers |
|-----------|-------------------|-----------|---------------|---------------|
| [nome_do_arquivo] | [Descrição completa para a IA] | [tipo] | [número ou —] | [quando enviar] |

---

## Checklist de Arquivos a Enviar

Marque ✅ ao enviar cada arquivo para a pasta `received/`:

- [ ] `eficacia.[extensão]` — Material de eficácia (índice 1)
- [ ] `seguranca.[extensão]` — Material de segurança (índice 2)
- [ ] `modo_de_uso.[extensão]` — Modo de uso (índice 3)
- [ ] `mecanismo_acao.[extensão]` — Mecanismo de ação (índice 4)
- [ ] `preco.[extensão]` — Comparativo de preço (índice 5)
- [ ] `material_avancado.[extensão]` — Material avançado/KOL (índice 6)
- [ ] `bula_completa.pdf` — Bula ANVISA completa
- [ ] `farmacocinetica.[extensão]` — PK (se aplicável)
- [ ] `liberacao.[extensão]` — Onset e duração (se aplicável)
- [ ] `indicacao_especialista.[extensão]` — KOL (se aplicável)
- [ ] `medicos.csv` — Base de médicos (ver Template 06)
- [ ] `02_content_library.md` — Este arquivo, preenchido
