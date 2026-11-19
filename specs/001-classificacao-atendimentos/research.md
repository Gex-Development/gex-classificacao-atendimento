# Research: 001 Classificação de Atendimentos

**Fase 0 do `/speckit-plan`** · 2026-09-29

**Fontes**: pipeline legado (`~/.claude/cockpit-atendimento/` e `legado/motor-v1-scratchpad/`), vault canônico (`~/Documents/gex-canonico-gateway/`), RDS (`SHOW GRANTS`), documentação do OpenRouter e da TypeSafe.

Cada item traz: Decisão · Racional · Alternativas descartadas.

---

## R1. Execução do motor

**Decisão**: pacote Python 3.12 (`motor/`) com CLI. Roda em dois ambientes, conforme a fase:
- **Agora (desenvolvimento, provas e MVP)**: roda **local**, no Mac.
- **Entrega**: o motor sai empacotado em **Docker**. O time de tech (Davi) faz o deploy numa **VPS** e agenda a cada hora. A fronteira é a imagem: rodar o container com o `.env` certo tem que funcionar.

**Não** vamos usar ECS/Fargate nem outro serviço de execução da AWS (decisão do Gabriel, 29/09). A AWS entra só como **fonte de dados**: o lake, lido pelo Athena com uma credencial somente-leitura.

Decisão do Gabriel em 29/09: o dashboard é acompanhado ao longo do dia pelos líderes. Por isso o intervalo é de, no máximo, 6 h, e a cadência escolhida é 1 h, porque o custo é quase o mesmo.

**Racional**:
- **Volume diário**: cerca de 1.100 conversas por dia com lixo, a cerca de 7,6 mensagens por conversa, dá uns 9 mil chamadas ao Jev.
- **Tempo**: com 8 workers e mediana de 400 ms, são uns 8 minutos.
- **Backfill**: só dos últimos 30 dias (cerca de 33 mil conversas), por decisão de 29/09.
- **Onde cabe**: um ciclo horário leva poucos minutos, e uma VPS comum com cron dá conta. O backfill de 30 dias roda uma vez só.

**Alternativas descartadas**:
- Lambda: limite de tempo.
- Glue Python Shell: ergonomia ruim.
- EC2 sempre ligado: custo ocioso.
- Continuar com scripts soltos: sem idempotência nem testes.

## R2. Rede e segurança do Chatwoot (risco aceito no MVP)

**Decisão (Gabriel, 29/09)**:
- O motor usa o usuário **read-only** (`gabriel_claude`), **nunca o root**.
- A conexão **sem SSL** é um **risco aceito** enquanto o motor roda no Mac, igual ao legado.
- A **rotação da senha root** do Chatwoot **não** será feita, por decisão do Gabriel.
- A **chave do OpenRouter** será rotacionada.

**Revisão obrigatória quando o motor for para a VPS**: ligar um túnel SSH (um bastion simples) antes de o motor rodar de fora. O custo é baixo, e sem ele o texto das conversas atravessaria a internet aberta.

**Racional**:
- O servidor não aceita SSL.
- O conteúdo tem nome, e-mail, telefone e relatos de saúde de clientes. Não é financeiro nem cartão, mas é dado pessoal.
- Com o motor rodando local, a exposição é a mesma de hoje.

**Alternativas**:
- Túnel já no MVP: adiado.
- Réplica do Chatwoot na AWS: fica para depois, se o volume exigir.

## R3. Database `gex_atendimento`

**Decisão**:
- MySQL 8.0.40 no RDS existente, database **`gex_atendimento`** com `utf8mb4_unicode_ci`, no padrão do `leads_pipeline` do Davi.
- **Migrations versionadas com goose** em `db/migrations/`.
- Prefixos por papel: `dim_` · `fct_` · `hist_` · `cat_` · `ctl_` · `vw_`.
- As views `vw_*` são o **único** ponto de leitura dos dashboards.

**Dependência (bloqueante)**: o usuário `gabriel-claude` **não tem** `CREATE` em `*.*`. Quem cria é o **Davi**. O pedido é:
1. `CREATE DATABASE gex_atendimento CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci`.
2. Um usuário de serviço `svc_gex_atendimento` com CRUD + DDL em `gex_atendimento.*`.
3. SELECT e DDL para o `gabriel-claude` no mesmo banco.

**Racional**: segregação pedida pelo Gabriel, e o `instituto_experience` está desorganizado. O goose já é o padrão da casa.

**Alternativas descartadas**: tabelas com prefixo dentro do `instituto_experience`. Temos CREATE lá, mas não DROP nem ALTER, e é contra a diretriz.

## R4. Jev (sensor)

**Decisão**:
- `POST https://openrouter.ai/api/alpha/decisions`, modelo `typesafe/jev-1.13` **fixado por versão**. A resposta traz `jev-1.13-20260917`, que é gravado em cada leitura.
- **Sempre** com `"provider": {"zdr": true, "data_collection": "deny", "allow_fallbacks": false}` e com ZDR também ligado na conta.
- **Chamadas**:
  - uma chamada por **mensagem-alvo**, levando todas as perguntas do bloco (A ou B) juntas;
  - uma chamada por **caso** no fechamento (C);
  - `session_id` = id do caso.
- **Concorrência e erros**: 8 workers, com backoff em 429/502/503 (2 s × n, 4 tentativas). Uma falha vai para `ctl_falha`.

**Formato da chamada** (medido, detalhado em [contracts/jev-decisions.md](./contracts/jev-decisions.md)):
- A pergunta `choice` devolve `choice`, `probabilities` e `confidence`.
- A pergunta `noul` devolve `noul`, que é a P(sim).
- A pergunta `score` devolve `score`, `probabilities`, `confidence` e `legend`.

**Limites**:
- **Tamanho**: `state` de até 32 mil tokens, até 255 opções por `choice` e de 2 a 10 níveis por `score`.
- **Custo**: US$ 0,042 por milhão de tokens de entrada, com saída grátis.
- **Velocidade**: 1.200 requisições por minuto, segundo a TypeSafe. Não confirmado para o acesso via OpenRouter.

**Privacidade**:
- O endpoint `typesafe/jev-1.13-20260917` está na lista ZDR do OpenRouter.
- A TypeSafe declara que "Jev is not trained on customer requests".

✅ **Validado em 29/09**: chamada real com `zdr: true`, `data_collection: "deny"` e `allow_fallbacks: false` foi aceita (`typesafe/jev-1.13-20260917`, B1 = sim 0,98, US$ 0,000017).

**Custo estimado**: 9 mil mensagens × cerca de 3 mil tokens mais 1.100 fechamentos × cerca de 6 mil tokens dá uns 34 milhões de tokens por dia, cerca de **US$ 1,40 por dia**. Isso fica dentro da SC-008.

## R5. LLM de extração

**Decisão**: bake-off na fase de prova entre **Gemini 2.5 Flash** (já usado no legado, levou a cobertura de 73% para 79%), **GPT-4.1-mini** e **Claude Haiku 4.5**, todos via OpenRouter com ZDR.

São duas tarefas, cada uma com saída JSON estruturada:
- **(a) Identificadores**: nº de pedido, e-mail e telefone, nas conversas sem match pelo contato.
- **(b) Valor da oferta**: número + unidade (% ou US$), nas mensagens marcadas como oferta pelo Jev.

**Critério de escolha**: precisão (o identificador extraído precisa existir no lake), e depois custo.

**Alternativas descartadas**: só regex, porque não pega e-mail e telefone escritos com ruído nem valor por extenso ("fifteen dollars").

### Resultado do bake-off de extração

Rodado em 2026-09-29 por `motor prova extracao` (40 conversas da prova; 60 mensagens de oferta do gabarito; lake 2026-03-01..2026-09-30; todos via OpenRouter com ZDR). Conversas achadas por pelo menos um modelo: 21. Detalhe em `legado/prova/resultado_extracao.json`.

| Modelo | Conversas confirmadas no lake | Cobertura vs. união | Candidatos (falsos) | Precisão | Valor da oferta (valor+unidade) | Custo ids US$/conv | Custo total US$ | Latência p50 |
|---|---|---|---|---|---|---|---|---|
| google/gemini-2.5-flash | 21/40 (52.5%) | 100.0% | 80 (44) | 45.0% | 40/43 (93.0%) | 0.000727 | 0.0542 | 1.78 s |
| openai/gpt-4.1-mini | 21/40 (52.5%) | 100.0% | 60 (24) | 60.0% | 39/43 (90.7%) | 0.000765 | 0.0606 | 1.49 s |
| anthropic/claude-haiku-4.5 | 21/40 (52.5%) | 100.0% | 55 (19) | 65.5% | 38/43 (88.4%) | 0.002523 | 0.1964 | 3.66 s |

Por tipo de candidato (confirmados/extraídos): gemini-2.5-flash: pedido 36/62, email 0/9, telefone 0/9 · gpt-4.1-mini: pedido 36/57, email 0/3, telefone 0/0 · claude-haiku-4.5: pedido 36/54, email 0/1, telefone 0/0.

Regra de escolha (`recomendar`): elegíveis os que empatam (±1) em conversas confirmadas e ficam a até 10 p.p. da melhor precisão (candidato falso só custa uma chave a mais na consulta, e o lake o descarta); entre eles, maior acerto no valor da oferta e depois menor custo. Mensagens de oferta sem valor no gabarito (bônus, reenvio, restocking) ficam fora do acerto.

**Escolhido**: `openai/gpt-4.1-mini` — 21/40 conversas confirmadas no lake, precisão de candidatos 60.0%, valor da oferta 90.7%, US$ 0.000765/conversa, latência p50 1.49 s. Custo total do bake-off: US$ 0.3112.

## R6. Padrões de código de pedido (descartado)

**Decisão (Gabriel, 29/09)**: **não** usar regra de formato (regex) por plataforma. O formato nunca foi estudado de verdade e varia por gateway.

A extração por LLM devolve os candidatos (nº de pedido, e-mail, telefone), e **o próprio lake confirma**: se o código existe em `id_transacao_gateway`, sem sufixo, é válido. Isso é mais simples e já é agnóstico de plataforma.

A observação levantada fica registrada: na BuyGoods o id tem 8 caracteres e, na amostra, o Z aparece na 4ª posição; na CartPanda, o `#number` que o cliente vê não está no canônico.

## R7. Gold "Pedido com Destino"

**Decisão**:
- **Tabela**: `gex_db_prod_gold.met_pedido_destino` (Iceberg, `s3://gex-datalake-gold-prod/canonical/`). Uma linha por `(cd_gateway, id_grupo_pedido)`, particionada pelo `dt_dia` do front.
- **Escrita**:
  - `MERGE INTO` pela chave, com `localCheckpoint(eager=True)` e cast para `decimal`.
  - Incremental: os eventos de `fct_eventos_pos_venda` com `dt_dia` recente determinam os grupos afetados, que são recalculados inteiros.
- **Orquestração**: estágio 3 da Step Functions `gex-canonical-daily-prod`. Deploy dev → prod.
- **Quem faz**: o Léo/Davi, no repo `gex-infra-aws`, com a spec pronta em [contracts/gold-met-pedido-destino.md](./contracts/gold-met-pedido-destino.md).

**Regras-chave**:
- **Grupo**: `id_grupo_pedido` (regra CAN-TRX-001).
  - ⚠️ A execução do `EXEC-B3` na BuyGoods ainda está **aberta**. Em prod o grupo pode estar misturando funis (7,3%) e separando as `-B00n`.
  - Até o `EXEC-B3` fechar, a gold deriva o grupo da BuyGoods direto do bronze (`parent_order_id`).
- **Chaves de busca**, sem PII em claro:
  - `id_cliente` (sha256 do e-mail);
  - `hs_telefone10` (sha256 dos últimos 10 dígitos, descartando `^0+$`);
  - `ids_pedido_citavel` (array com os códigos que o cliente pode citar).
- **Evento**: usa `vl_evento_usd` **como está na silver** (decisão de 29/09). Problemas conhecidos, como o valor negativo com IVA na CartPanda e o `cancelamento` legado na BuyGoods, vão para `docs/achados-dados/` para decisão do Gabriel, e não são corrigidos em silêncio. `alerta_chargeback` = estorno já executado.
- **% reembolsado** = Σ eventos do grupo ÷ Σ `vl_coletado_usd` do grupo.
- **Autor do estorno**:
  - **BuyGoods**: as `notes` do bronze (conferido em 29/09: 1.613 de 2.027 linhas). Vão ser **tratadas e levadas para a silver** pelo time de Dados (Gabriel, 29/09), e a gold lê da silver quando estiver pronto. A regra de autor é **pelo domínio do e-mail de quem executou**:

    | Quem executou | `cd_autor_estorno` |
    |---|---|
    | E-mail `@institutoexperience…` | `gex` |
    | E-mail do domínio da Logicall | `logicall` |
    | Outro agente, sem domínio Gex nem Logicall | `buygoods` |
    | "(Self-service lookup)" / "System" | `self_service` |
    | Chargeback ou alerta | `disputa` |

  - **CartPanda**: `ds_motivo` (texto do agente), sem autor estruturado.
  - **ClickBank**: autor nulo.
  - ⚠️ O vault canônico diz que `notes` não existe. O dado real mostra que existe, e o **catálogo do vault está desatualizado**.
- **Devolução física**: nenhuma plataforma tem dado estruturado. O status de devolução (US5) vem só das marcas A10/B4 e da extração do rastreio. O `refunded_quantity` da CartPanda fica para depois.

**Por que chaves em hash**: o motor calcula o mesmo hash localmente a partir do contato do Chatwoot. A consulta ao Athena nunca carrega e-mail ou telefone em claro, e o legado usava `IN ('email',…)` literal.

## R8. Leitura do lake pelo motor

**Decisão**:
- **Como consultar**: `awswrangler.athena.read_sql_query` com `params`, e as chaves do lote em `UNNEST(ARRAY[...])` de hashes. Workgroup dedicado `gex-atendimento`, com limite de bytes escaneados por query.
- **Credenciais**: um usuário IAM **só de leitura** (Athena + S3 de resultados), pedido ao time de Dados. Fica no `.env` local e depois no padrão de segredos da VPS.
- **O que o motor lê**: só `met_pedido_destino` (gold). Não faz join na silver.

**Alternativas descartadas**:
- AWS CLI com polling, que é o legado: frágil.
- Leitura direta do Parquet no S3: não respeita o Iceberg.

## R9. Modelo por mensagem × por conversa (a prova SC-012)

**Decisão**: a fase 1 do plano é uma **prova offline**, antes de construir o motor.

- **Base de dados**:
  - as 300 conversas da amostra do legado (`legado/`, com o `jev_res.json` por conversa já medido);
  - os **30 rótulos do Gabriel**, exportados em `legado/motor-v1-scratchpad/rotulos2/`.
- **Limitação**: os 30 rótulos são por conversa, com motivo, submotivo, pediu, entrada, desfecho e outros campos de negociação. Para a prova de **ofertas e rodadas** é preciso um mini-gabarito **por mensagem** do agente: cerca de 40 casos com negociação, uns 150 a 200 mensagens rotuladas com "fez oferta? tipo? valor?".
- **Esforço**: cerca de 1 h do Gabriel no Rotulador, adaptado para mostrar mensagem a mensagem.
- **Critério**: por mensagem + regras ≥ por conversa em tentou reter, rodadas, 1ª oferta e aceite, sem piorar mais de 3 pontos em nenhum outro campo.

### Resultado da prova SC-012 (29/09/2026)

**Base**: 40 conversas, 148 mensagens de agente rotuladas pelo Gabriel no Rotulador de Ofertas, e a leitura por conversa inteira do motor v1 (`jev_res.json`). Custo do sensor: US$ 0,03.

| Campo | Por mensagem + regras | Por conversa (v1) |
|---|---|---|
| B1 "fez oferta?" (por mensagem) | 139/148 = **94%**, com corte 0,70 e zero falso positivo no corte 0,70 da 1ª rodada | — |
| Tentou reter | 37/40 = 92% | 37/40 = 92% |
| Rodadas | 35/40 = **88%** | 24/40 = 60% |
| Tipo da 1ª oferta | 36/40 = 90% | 35/40 = 88% |
| Aceitou | 25/30 = 83% | 28/30 = 93% |

**Decisão**: **aprovado por mensagem em todos os campos.**

O "aceitou" **não** volta para a leitura por conversa, por dois motivos:
- **O gabarito de aceite estava enviesado.** Ele foi derivado do campo "desfecho" do rótulo antigo, que tratava `restock` como aceite, e é o mesmo campo que o v1 respondia.
- **Dos 5 erros, quatro são de régua:**
  - reenvio aceito que o rótulo antigo não tinha;
  - dois casos de restocking imposto a quem já tinha devolvido;
  - um aceite tácito.

**O que aprendemos com a prova**:
1. **Restocking antes de o reembolso sair conta como oferta.** Depois de executado, é informação. A primeira versão do critério errava justamente aí, e corrigir levou "tentou reter" de 88% para 92% e as rodadas de 75% para 88%.
2. **Rodada nova só quando a oferta muda.** A mesma oferta repetida é reforço.
3. **Aceite por devolução:** o cliente informar a devolução (A10) depois da oferta de restocking conta como aceite.
4. **Aceite tem dupla checagem:**
   - com dinheiro (parcial, restocking): **confirmado pelo banco** (estorno executado ≈ ofertado), constituição I;
   - sem dinheiro (reenvio, bônus, prazo): pelo texto (A3).
5. **Regra nova a implementar**: agente que aceita a contraproposta do cliente = aceite (`ac_contra`).

### Medição provisória do lado do cliente e do motivo (29/09/2026)

**Base**: os 30 rótulos por conversa do Gabriel, com a taxonomia ANTIGA. Custo: US$ 0,007.

| Campo | Acerto | Leitura |
|---|---|---|
| Pediu reembolso (A2 em qualquer mensagem do cliente) | 29/30 = **97%** | ✅ confiável |
| Motivo principal (C1 no fechamento) | 17/30 = **57%** | ⚠️ não conclusivo |

Por que o motivo não é conclusivo:
- **Divergências por categoria nova:** 7 das 13 são "Arrependimento" no rótulo antigo, que o Jev lê como categorias criadas ou redefinidas depois:
  - "Cancelamento sem motivo declarado": 4. Essa categoria não existia quando o rótulo foi feito.
  - "Cobrança & Preço": 3, pela fronteira do upsell não intencional.
- **Decisão (Gabriel, 29/09):** motivo e submotivo passam por **rechecagem humana com a taxonomia atual** antes de certificar C1/C2. A medição de 57% não vale como veredito.

### Catálogo v3 publicado (30/09/2026)

- Taxonomia de motivos v3.12 (15 motivos) testada no Jev em 723 casos e contra 39 rótulos do Gabriel (casos difíceis):
  na faixa alta, 12/12 certos; 65% dos casos com motivo em confiança alta, 18% em dúvida. Detalhe em
  `docs/taxonomia/2026-09-29-analise-e-proposta-v3.md`.
- C1/C2 leem o `order_summary` (Ficha + histórico de compras com fonte de tráfego). A13 "acusou de golpe" separa o tom do motivo.
- Aceite passa a ser confirmado pelo banco (`fl_aceite_confirmado_banco`).
- IA de desempate (Claude Opus com ZDR) testada e **não** institucionalizada (decisão do Gabriel); ver `docs/backlog/emenda-certificacao.md`.

## R10. Texto de conversa no `gex_atendimento`

**Decisão**: o banco **não** guarda o texto das mensagens. Guarda:
- os ids;
- o `hs_conteudo` (sha256 do texto normalizado, para o cache de templates repetidos);
- o tamanho;
- as marcas.

O Rotulador e o drill do dashboard leem o texto **ao vivo** no Chatwoot pelo id.

**Racional**: princípio VII. Evita uma segunda cópia de PII. O Chatwoot já é a fonte do texto.

**Alternativa descartada**: guardar o texto. Seria mais simples para o Rotulador, mas duplica a PII.

## R11. Gatilho incremental e idempotência

**Decisão**:
- `ctl_ciclo` guarda a marca d'água:
  - `max(messages.id)` processado, que é monotônico e mais seguro que o `updated_at`;
  - a `dt_dia` máxima de evento lida da gold.
- **Cada ciclo**:
  1. mensagens com id acima da marca, nas conversas do escopo;
  2. casos cujos grupos tiveram evento novo;
  3. falhas pendentes.
- A escrita é **upsert** por chave natural e o histórico entra só quando o hash da linha muda. Rodar o mesmo ciclo duas vezes não duplica nada.

## R12. Reuso do legado

**Reaproveitar**, como lógica e não como código:
- os filtros do `qual_pull_conversas.py`: lixo, mensagem real e bots 2/161;
- a limpeza de texto (corte do e-mail citado com `\n>.*`);
- o esquema de perguntas do `jev_teste.py`;
- o `criterios_v4_motivo.json` (livro v4.2) e o `cardapio_dados.json` v7;
- a armadilha do Postgres: usar `[[:space:]]+` e nunca `E'\\s+'`.

**Reescrever**:
- credenciais lidas de `~/.claude.json`;
- caminhos e datas fixos;
- Athena via shell;
- saídas em JSON;
- a mistura de BRT no pull;
- a falta de incremental e de testes.

## Pendências externas (não bloqueiam a fase 1)

| # | Item | Dono |
|---|---|---|
| 1 | ✅ Database `gex_atendimento` criado (`utf8mb4_unicode_ci`) com CRUD + DDL para o `gabriel-claude` (29/09) | — |
| 2 | Chatwoot (túnel SSH e rotação da senha root): **anotado para depois**, reavaliar na fase 6 | Gabriel |
| 3 | ✅ Chave do OpenRouter nova no `.env`, com limite de US$ 50 (29/09). Falta confirmar o toggle de ZDR na conta; a chamada já exige ZDR de qualquer forma | Gabriel |
| 4 | `EXEC-B3`: a fonte da BuyGoods ainda não está 100% auditada e o time de Dados **já está resolvendo** (29/09). Enquanto isso, a gold usa o `parent_order_id` | Léo |
| 5 | De-para `number → id` da CartPanda: **adiado** (volume baixo) | Davi/Léo |
| 6 | Notes da BuyGoods tratadas na silver, com o e-mail do executor | Time de Dados |
| 7 | PerfectPay no escopo? (DH-09) | Gabriel |
| 9 | **Linguagem: Python** (decisão de 29/09: é a melhor para dados e IA, e é a do legado; o Go do Davi é de outro projeto). Entrega = **imagem Docker** (decisão de 29/09). Deploy, VPS, agendamento e segredos no servidor são do time de tech. Não bloqueia o `/speckit-tasks` | Davi / Gabriel |
| 11 | Ingestão **retroativa** do `customerAgentComments` da API BuyGoods (e-mail do agente que fez o estorno). Provável campo novo, nunca ingerido. Até lá, o autor vem por nome (Gabriel, 29/09) | Time de Dados |
| 10 | Otimização futura: o lake é D-1 (carga diária). O ideal é acompanhar a cadência do Chatwoot e do motor | Time de Dados |
| 8 | ✅ Logicall = "nós", com autor próprio (29/09). Antes da 1ª mensagem: "já tratado por outro canal Gex", fora do denominador do chat. Durante a espera: "migrou de canal na espera", no denominador. Nunca é perda por fora | — |
