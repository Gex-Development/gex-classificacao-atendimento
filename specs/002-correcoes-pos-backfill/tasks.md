---
description: "Tarefas da feature 002: correções e otimização do motor depois do backfill"
---

# Tasks: Correções e otimização do motor depois do backfill

**Input**: `specs/002-correcoes-pos-backfill/` (plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md)

**Prerequisites**: ambiente local da 001 no ar (`deploy/local-backfill`: MySQL 53306, Postgres 55432, lake em `~/gex-lake-local`, `.env` apontando para os bancos locais).

**Tests**: incluídos. O `plan.md` lista os testes de cada regra nova, e a suíte atual (198 testes) tem que continuar passando a cada fase.

**Organização**: por user story, na ordem de prioridade da spec. A US8 (P1) fica por último porque aplica tudo no backfill; o script dela é montado aos poucos e pode rodar depois de cada história.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa aberta)
- **[Story]**: história da spec (US1 a US8)

## Convenções

- Regras de negócio: `spec.md` (FR e Clarifications de 01/10). **Nenhuma regra fora da spec.**
- Desenho: `data-model.md` (§ citados nas tarefas), `research.md` (R1–R14), `contracts/`.
- **Cuidado**: `reembolso_total` também é **tipo de oferta** (B2, `cd_oferta_aceita`, `js_trajetoria_ofertas`, `motor/regras/negociacao.py`). A renomeação só vale para o **desfecho do dinheiro**.

---

## Phase 1: Setup

**Purpose**: guardar o "antes" para o relatório da US8 e não perder o estado do backfill.

- [X] T001 Gerar snapshot do banco local antes de qualquer mudança: `mysqldump` de `gex_atendimento` (porta 53306) para `legado/backfill/snapshot_pre_002.sql.gz`, e anotar em `legado/backfill/LEIAME.md` a data, o tamanho e a versão do catálogo (v3).
- [X] T002 [P] Criar `scripts/medir_baseline_002.py`, que grava em `legado/backfill/baseline_002.json`: fatia por faixa de cada indicador pela regra `max_sim` (mesma conta de `conf_caso.py` de 01/10), distribuição de `cd_desfecho_caso`, irritação vazia, nº de fechamentos e custo por etapa a partir de `fct_mensagem_marca`, `fct_extracao` e `ctl_ciclo`. Rodar e conferir com os números do diagnóstico (17.214 casos reais; pediu reembolso 91% alta).

---

## Phase 2: Foundational (bloqueia todas as histórias)

**Purpose**: migrations, nomes novos do desfecho e medição de custo por etapa.

- [X] T003 Criar `db/migrations/0011_desfecho_resultado.sql` (goose up/down):
  - `UPDATE` dos valores em `fct_ficha_pedido.cd_desfecho_financeiro`, `fct_caso_extrato.cd_desfecho_caso` e `hist_caso_extrato.cd_desfecho_caso`: `retido_integral`→`sem_estorno`, `retido_parcial`→`estorno_parcial`, `restocking`→`estorno_com_restocking`, `reembolso_total`→`estorno_total`, `disputa`→`disputa`. Ajustar CHECK/ENUM, se existir. O down desfaz o mapeamento.
  - Novas colunas em `fct_caso_extrato` e `hist_caso_extrato`:
    - `cd_resultado_reembolso VARCHAR(30) NULL`, com os valores `abriu_disputa`, `reembolsado`, `manteve_com_desconto`, `manteve_a_compra`, `aceitou_aguardando_banco`, `sumiu`, `em_negociacao`; NULL = não pediu reembolso;
    - `dt_resultado_reembolso_utc DATETIME(3) NULL`;
    - `id_mensagem_ult_leitura_motivo BIGINT NULL`;
    - `dt_leitura_encerramento_utc DATETIME(3) NULL`.
  - **Não tocar** `cd_oferta_aceita` nem `js_trajetoria_ofertas`.
- [X] T004 [P] Criar `db/migrations/0012_caso_indicador.sql` com `fct_caso_indicador` (data-model §4):
  - colunas: `id_caso BIGINT` (FK `dim_caso`), `cd_indicador VARCHAR(40)`, `ds_resposta VARCHAR(80) NULL`, `vl_valor DECIMAL(8,4) NULL`, `vl_confianca DECIMAL(6,4) NULL`, `cd_faixa VARCHAR(12) NULL`, `id_mensagem_origem BIGINT NULL`, `cd_pergunta VARCHAR(20)`, `cd_versao_catalogo VARCHAR(20)`, `dt_vigencia_ini DATETIME(3)`, `dt_vigencia_fim DATETIME(3) NULL`, `hs_linha CHAR(64)`;
  - PK (`id_caso`, `cd_indicador`, `dt_vigencia_ini`); índice (`cd_indicador`, `cd_faixa`, `dt_vigencia_fim`).
- [X] T005 [P] Criar `db/migrations/0013_custo_etapa_corte.sql`:
  - tabela `ctl_ciclo_etapa`, com `id_ciclo BIGINT` (FK `ctl_ciclo`), `cd_etapa VARCHAR(30)`, `qt_itens INT`, `qt_chamadas_ia INT`, `qt_reaproveitados INT`, `vl_custo_usd DECIMAL(12,6)`, `qt_segundos DECIMAL(10,2)` e PK (`id_ciclo`, `cd_etapa`);
  - em `cat_pergunta`: `cd_origem_corte VARCHAR(12) NOT NULL DEFAULT 'padrao'`, `dt_calibracao_utc DATETIME(3) NULL`, `qt_amostra_calibracao INT NULL`, `vl_acuracia_alta DECIMAL(6,4) NULL`;
  - em `cat_parametro`: `prazo_confirmacao_aceite_h`=72, `fechamento_min_caracteres_conteudo`=40, `contexto_msgs_agente`=10, `encerramento_max_casos_ciclo`=2000.
- [X] T006 Aplicar 0011–0013 no banco local (goose) e conferir: `SELECT cd_desfecho_caso, COUNT(*) FROM fct_caso_extrato GROUP BY 1` só mostra os valores novos e NULL; `cd_oferta_aceita` continua com `reembolso_total` onde tinha (quickstart §2).
- [X] T007 Renomear os valores do desfecho em `motor/regras/dinheiro.py`, com constantes `SEM_ESTORNO`, `ESTORNO_PARCIAL`, `ESTORNO_COM_RESTOCKING`, `ESTORNO_TOTAL` e `DISPUTA` usadas por `desfecho_financeiro()`.
- [X] T008 [P] Renomear o `CASE` de `cd_desfecho_financeiro` em `motor/fontes/sql/pedido_destino.sql` (mesma ordem: disputa → ≥ 0,995 → 0,79–0,81 → > 0 → integral) e conferir o espelho DuckDB em `motor/fontes/lake_local.py`.
- [X] T009 Trocar os usos do **desfecho** (não do tipo de oferta) para as constantes de T007:
  - `motor/extrato.py`: `dt_total` usa `("reembolso_total", "disputa")` do desfecho;
  - `motor/regras/coerencia.py`: `DESFECHO_NA` e afins;
  - `motor/regras/devolucao.py`;
  - `motor/consultas/fila_devolucao.sql`;
  - `docs/consultas/visao_geral.sql` e `docs/consultas/revisao_caso_a_caso.sql`.
  - Rodar `grep -rn "retido_integral\|retido_parcial\|'restocking'\|reembolso_total" motor docs/consultas` e justificar cada ocorrência que sobrar (só tipo de oferta).
- [X] T010 [P] Atualizar `tests/unit/test_dinheiro.py`, `tests/unit/test_coerencia.py` e `tests/unit/test_devolucao.py` para os nomes novos, e acrescentar um teste: uma oferta aceita do tipo `reembolso_total` mantém `cd_oferta_aceita == "reembolso_total"` com desfecho `estorno_total`.
- [X] T011 [P] Atualizar o contrato da gold em `specs/001-classificacao-atendimentos/contracts/gold-met-pedido-destino.md` e o §desfecho de `specs/001-classificacao-atendimentos/data-model.md` com os valores novos (FR-010b).
- [X] T012 Medir custo por etapa (FR-025, research R10):
  - em `motor/ciclo.py`, cada etapa acumula `qt_itens`, `qt_chamadas_ia`, `qt_reaproveitados`, `vl_custo_usd` e `qt_segundos` num dicionário do `Contexto` (`ctx.custo_etapa[nome]`);
  - `fechar_ciclo` em `motor/persistencia/ciclo.py` grava `ctl_ciclo_etapa`;
  - ajustar as etapas `sensor`, `valor_oferta` e `fechamento` em `motor/pipeline.py`, `motor/sensor/etapa.py` e `motor/sensor/valor_oferta.py` para somarem no nome delas, em vez de só em `ctx.vl_custo_usd`.
- [X] T013 Rodar `uv run pytest tests/unit` (198 + novos) e corrigir regressões antes de abrir as histórias.

**Checkpoint**: banco com o schema novo, desfecho renomeado, custo por etapa gravado.

---

## Phase 3: User Story 1 - Cada indicador com a sua própria confiança (P1) 🎯 MVP

**Goal**: cada indicador lido pelo Jev grava a sua resposta, confiança e faixa no caso; o filtro "só alta" funciona por indicador.

**Independent Test**: em 20 casos, a confiança gravada em `fct_caso_indicador` bate com a conta à mão a partir das marcas das mensagens; o filtro "só alta" de `pediu_reembolso` traz ≥ 90% dos casos.

### Tests for User Story 1

- [X] T014 [P] [US1] Criar `tests/unit/test_indicadores.py`:
  - `max_sim` com 2%, 5% e 97% → `sim`, confiança 0,97, faixa alta (cenário 1 da US1);
  - máximo 4% → `nao`, confiança 0,96;
  - resposta indefinida de A3 numa mensagem "ok" não afeta `pediu_reembolso` (cenário 2);
  - caso sem mensagem de agente → `tentou_reter` = `nao_se_aplica`, com `vl_confianca` e `cd_faixa` nulos;
  - `tipo_1a_oferta` usa a 1ª mensagem com B1 ≥ 0,70;
  - `estagio_final` usa a última mensagem do cliente;
  - a faixa usa os cortes **da pergunta** e não um corte global.

### Implementation for User Story 1

- [X] T015 [US1] Criar `motor/indicadores.py`, com funções puras sobre `list[Mensagem]` (de `motor/regras/negociacao.py`) e os cortes do catálogo:
  - `max_sim(msgs, lado, pergunta)`;
  - `primeira_oferta(msgs)`;
  - `ultima_do_cliente(msgs, pergunta)`;
  - `de_fechamento(resultado_fechamento)`;
  - todas devolvem `Indicador(cd_indicador, ds_resposta, vl_valor, vl_confianca, cd_faixa, id_mensagem_origem, cd_pergunta)`;
  - lista de indicadores, perguntas, lados e regras **exatamente** como na tabela de `contracts/indicadores-caso.md` §1.
- [X] T016 [US1] Em `motor/indicadores.py`, criar `gravar(conn, id_caso, indicadores, versao, agora)`: para cada indicador, compara o `hs_linha` com a linha vigente; se mudou, fecha a vigente (`dt_vigencia_fim = agora`) e insere a nova; se não mudou, não grava nada.
- [X] T017 [US1] Em `motor/fechamento.py`, devolver para cada pergunta do fechamento a resposta, a confiança (`vl_confianca` do Jev) e a faixa (`_fx`), em `out["_indicadores"]`. Hoje só sai `_faixas`: manter `_faixas` por compatibilidade com `cd_faixa_min`.
- [X] T018 [US1] Em `motor/extrato.py` (`montar`):
  - calcular os indicadores das mensagens com `motor/indicadores.py`;
  - se veio fechamento novo, somar os indicadores de caso dele; se não veio, **não mexer** nas linhas vigentes de `motivo`, `submotivo`, `motivo_real_diferente`, `por_que_perdeu` e `satisfacao_fim`;
  - chamar `gravar()` na mesma transação;
  - `cd_faixa_min` continua sendo calculado, só como qualidade (FR-006).
- [X] T019 [P] [US1] Em `docs/consultas/visao_geral.sql`, trocar todo filtro por `cd_faixa_min` por join em `fct_caso_indicador` vigente (`dt_vigencia_fim IS NULL`) com o indicador de cada consulta (FR-007), seguindo o exemplo de `contracts/indicadores-caso.md`.
- [X] T020 [US1] Validar no banco local: montar o Extrato de 200 casos do dia 16/09 e conferir que todo caso real com mensagem do cliente tem uma linha vigente para cada indicador do lado cliente e de caso (SC-001). Conferir 20 deles à mão contra `fct_mensagem_marca`.

**Checkpoint**: indicadores com confiança própria; o dashboard já pode filtrar por indicador.

---

## Phase 4: User Story 2 - Resultado do pedido de reembolso, confirmado pelo banco (P1)

**Goal**: todo caso com pedido de reembolso tem o resultado (o banco manda), a taxa de retenção só conta o que o banco confirmou, e os alertas aparecem.

**Independent Test**: 35 casos, 5 de cada resultado, conferidos contra a conversa e o lake: ≥ 33 certos (SC-003).

### Tests for User Story 2

- [X] T021 [P] [US2] Criar `tests/unit/test_resultado_reembolso.py`, com os cenários 1–9 da US2 e as Clarifications de 01/10:
  - bônus aceito + 72 h + lake com carga posterior e sem evento → `manteve_a_compra`;
  - antes das 72 h, ou lake sem carga posterior → `aceitou_aguardando_banco`;
  - parcial aceito + `estorno_parcial` → `manteve_com_desconto`;
  - depois `estorno_total` → `reembolsado`, com histórico;
  - depois chargeback → `abriu_disputa`, com histórico;
  - pediu e sumiu (24 h) sem nada no banco → `sumiu`;
  - só dúvida de entrega → NULL;
  - restocking (`estorno_com_restocking`) → `manteve_com_desconto`;
  - reembolso total antes da 1ª mensagem (`fl_ja_feito_antes`) → `reembolsado` (sem oportunidade);
  - parcial aceito, 5 dias, sem estorno → continua `aceitou_aguardando_banco`, sem prazo;
  - caso sem pedido no lake → só os resultados do texto, nunca `manteve_a_compra`;
  - cliente esperando resposta do agente (último a falar é o cliente) → `em_negociacao`, não `sumiu`.

### Implementation for User Story 2

- [X] T022 [US2] Criar `motor/regras/resultado_reembolso.py` com `resultado(neg, cd_desfecho, fl_ja_feito_antes, cd_estado_silencio, tem_ficha, agora, dt_ultima_carga_lake, prazo_h)`:
  - precedência `abriu_disputa > reembolsado > manteve_com_desconto > manteve_a_compra > aceitou_aguardando_banco > sumiu > em_negociacao` e condições **exatamente** como em data-model §2;
  - "aceite sem dinheiro de volta" = `neg.oferta_aceita.tipo` diferente de `parcial`, `restocking` e `reembolso_total` (bônus, reenvio, desconto na próxima, troca, prazo, outro: Clarifications Q4), ou A3 = desistiu;
  - "aceite com dinheiro" = parcial ou restocking;
  - NULL quando `neg.fl_pediu_reembolso` é falso (FR-008, FR-010e).
- [X] T023 [US2] Ler o frescor do lake uma vez por ciclo: `ultima_carga_eventos()` em `motor/fontes/lake.py` (`max` da coluna de carga de `fct_eventos_pos_venda`) e o equivalente em `motor/fontes/lake_local.py`. Guardar em `ctx.dt_ultima_carga_lake` em `motor/ciclo.py` e passar para o `montar` do Extrato.
- [X] T024 [US2] Em `motor/extrato.py`, gravar `cd_resultado_reembolso` e `dt_resultado_reembolso_utc`; a data só muda quando o resultado muda. O prazo vem de `cat_parametro.prazo_confirmacao_aceite_h`. Incluir as duas colunas em `CAMPOS_HASH`, para o histórico registrar a troca.
- [X] T025 [P] [US2] Em `docs/consultas/visao_geral.sql`, criar três consultas:
  - (a) **taxa de retenção** = (`manteve_a_compra` + `manteve_com_desconto`) ÷ casos com `cd_resultado_reembolso` não nulo, com a etapa "teve oportunidade" à parte (FR-010a, FR-010d);
  - (b) **alerta "Aceitou, aguardando o banco"**, com tipo da oferta aceita, horas desde o aceite e valor em jogo, ordenado do mais antigo (Clarifications Q2);
  - (c) **"dinheiro saiu sem pedido na conversa"** = `fl_pediu_reembolso = 0` e `cd_desfecho_caso` não nulo e ≠ `sem_estorno`, por motivo e por autor do estorno (FR-010e).
- [X] T026 [US2] Validar no banco local: montar o Extrato de todos os casos do dia 16/09, conferir que nenhum `sumiu` ou `aceitou_aguardando_banco` entra no numerador da taxa e separar 35 casos (5 por resultado) para conferência (quickstart §6).

**Checkpoint**: retenção confirmada pelo banco, alerta de aceite pendente e contagem de dinheiro sem pedido.

---

## Phase 5: User Story 3 - Irritação de 0 a 10 (P1)

**Goal**: irritação de entrada e de saída preenchida em todo caso com mensagem do cliente, com confiança própria.

**Independent Test**: 20 casos conferidos à mão contra a distribuição da A4 da 1ª e da última mensagem do cliente (SC-004).

- [X] T027 [P] [US3] Acrescentar a `tests/unit/test_indicadores.py`:
  - 30% nível 2 + 70% nível 3 → 6,75 (cenário 1);
  - uma só mensagem → entrada = saída;
  - sem mensagem do cliente → NULL, e não 0;
  - distribuição concentrada → confiança alta; espalhada entre 0 e 4 → confiança baixa (FR-012).
- [X] T028 [US3] Em `motor/indicadores.py`, criar `irritacao(msgs, posicao)`:
  - lê `js_probabilidades` da A4 (níveis 0–4);
  - valor = Σ P(nível) × nível ÷ 4 × 10;
  - confiança = 1 − DP ÷ 2;
  - faixa pelos cortes da A4;
  - devolve os indicadores `irritacao_entrada` e `irritacao_saida` (research R3).
- [X] T029 [US3] Em `motor/extrato.py`, gravar `vl_irritacao_entrada` e `vl_irritacao_saida` (0–10) e somar os dois indicadores à gravação de T018.
- [X] T030 [P] [US3] Atualizar a spec 001 (FR-013): escala da irritação 0–10 no caso em `specs/001-classificacao-atendimentos/spec.md` e `specs/001-classificacao-atendimentos/data-model.md`.

**Checkpoint**: curva de irritação disponível.

---

## Phase 6: User Story 4 - Catálogo enxuto, v3.1 (P2)

**Goal**: sem C4, B6, B7 e A1; A7 reescrita e testada antes de publicar.

**Independent Test**: prova da A7 com ≥ 88% em faixa alta e A13 ≥ 89% (SC-008); depois de publicar, 1 dia rodado sem as perguntas removidas.

- [X] T031 [US4] Atualizar `scripts/gera_catalogo_v3.py` para gerar `catalogo/v3.1/`:
  - sem C4 (era salvável), B6 (respondeu o perguntado), B7 (tom do agente) e A1 (intenção);
  - A7 reescrita com o texto de research R6;
  - A8, A9, B5 e B8 mantidas (FR-017);
  - cortes 0,85/0,65 com `cd_origem_corte: padrao`.
- [X] T032 [US4] Criar `motor/prova/pergunta.py` e o comando `prova pergunta` em `motor/__main__.py` (contracts/cli.md):
  - sorteia ~2.000 mensagens de cliente do backfill local, com 50% delas com A7 ou A13 = sim na v3;
  - pergunta A7 v3, A7 v3.1 e A13 na mesma chamada do Jev;
  - grava em `legado/prova/a7_v31.json` a fatia por faixa, as respostas diferentes e o efeito na A13;
  - mesma máscara de PII do sensor; custo < US$ 0,50.
- [X] T033 [US4] Rodar a prova da A7. Se A7 ≥ 88% alta e A13 ≥ 89%, seguir; se não, reescrever a A7 e repetir (FR-016). Registrar o resultado em `docs/backlog/plano-correcao-pos-backfill.md`.
- [X] T034 [US4] Em `motor/fechamento.py`, tirar C4 de `PRINCIPAIS` e deixar `fl_era_salvavel` sempre nulo a partir da v3.1. Tirar `fl_era_salvavel` das consultas em `docs/consultas/`.
- [X] T035 [US4] Validar e publicar a v3.1 (`catalogo validar --versao v3.1`, `catalogo publicar --versao v3.1`). Trocar `VERSAO_CATALOGO = "v3.1"` em `motor/sensor/etapa.py` e atualizar `tests/unit/test_catalogo_v3.py` (perguntas removidas não existem; A7 nova presente).

**Checkpoint**: catálogo v3.1 publicado.

---

## Phase 7: User Story 5 - Custo dentro da meta sem atrasar o motivo (P2)

**Goal**: < US$ 2 por mil casos num dia útil; motivo no mesmo ciclo da 1ª mensagem do cliente.

**Independent Test**: dia útil rodado do zero com o código novo (quickstart §7): custo < US$ 2/mil, releituras −60% e motivo igual em ≥ 97%.

### Tests for User Story 5

- [X] T036 [P] [US5] Criar `tests/unit/test_fechamento_demanda.py`:
  - 1ª mensagem do cliente → lê o motivo (FR-018);
  - motivo alto + mensagem só do agente → não relê;
  - motivo alto + "ok, obrigado" (sem conteúdo) → não relê (FR-020);
  - motivo a confirmar + mensagem com conteúdo → relê (FR-019a);
  - motivo alto + A12 declara outro motivo com faixa alta ou a confirmar → relê (FR-019b);
  - A12 "nenhum" ou "Motivo não declarado" → não relê;
  - caso reaberto → relê (FR-019c);
  - encerrado (48 h) sem leitura de encerramento na versão atual → lê C5 + C13 uma vez (FR-021);
  - "conteúdo" = A12 declara motivo, **ou** A2 ≥ 0,5, **ou** ≥ 40 caracteres.
- [X] T037 [P] [US5] Criar `tests/unit/test_valor_oferta.py`:
  - mesma assinatura (tipo B2 + números citados) da oferta anterior na conversa → reaproveita com `cd_modelo='reaproveitado'`, custo 0 e `id_alvo_origem`;
  - 30% e depois 35% → extrai de novo (edge case);
  - números mascarados não entram na assinatura.

### Implementation for User Story 5

- [X] T038 [US5] Em `motor/fechamento.py`, separar `fechar()` em duas leituras:
  - `ler_motivo()`: C1 + C3, e depois C2 do motivo;
  - `ler_encerramento()`: C5 + C13.
  - As duas devolvem os indicadores de T017. Manter `_cortar()` (60 mensagens) e o `order_summary` com histórico.
- [X] T039 [US5] Criar `precisa_reler_motivo(caso, novas_msgs, indicador_motivo, id_ult_leitura)` em `motor/fechamento.py`, com as regras de research R7 e as marcas já gravadas das mensagens novas (A12, A2, `qt_caracteres`), sem chamada nova ao Jev.
- [X] T040 [US5] Em `motor/pipeline.py` (`_fechamento`):
  - chamar `ler_motivo` só para os casos em que `precisa_reler_motivo` é verdadeiro;
  - gravar `id_mensagem_ult_leitura_motivo`;
  - contar os casos pulados em `qt_reaproveitados` da etapa.
  - O Extrato mantém os indicadores de motivo vigentes quando não há leitura nova (T018).
- [X] T041 [US5] Criar a etapa `encerramento` em `motor/pipeline.py`, registrada depois do `fechamento`:
  - seleciona casos reais com mensagem do cliente, última mensagem há ≥ 48 h e `dt_leitura_encerramento_utc` nulo, ou leitura de versão anterior do catálogo, ou caso reaberto depois da leitura;
  - limite `cat_parametro.encerramento_max_casos_ciclo`;
  - roda `ler_encerramento`, grava `dt_leitura_encerramento_utc` e chama `montar` do Extrato para esses casos.
- [X] T042 [US5] Em `motor/sensor/valor_oferta.py`:
  - montar a assinatura (tipo B2 + percentuais e valores em dinheiro do texto já mascarado, por regex);
  - se for igual à da oferta anterior na mesma conversa, gravar `fct_extracao` copiando o valor (`cd_modelo='reaproveitado'`, `vl_custo_usd=0`, `js_resultado.id_alvo_origem`) sem chamar o LLM (FR-022).
- [X] T043 [US5] Em `motor/sensor/etapa.py`: nas mensagens do **agente**, o state recebe só as últimas `cat_parametro.contexto_msgs_agente` (10) mensagens, alvo incluído; nas do cliente, a conversa inteira (FR-023). Subir `VERSAO_REGRAS` em `motor/extrato.py`.
- [X] T044 [US5] Rodar `uv run pytest tests/unit` e uma rodada curta (1 hora de mensagens do dia 16/09) no banco local, conferindo `ctl_ciclo_etapa` e que nenhum caso novo com mensagem do cliente ficou sem motivo no ciclo (SC-006).

**Checkpoint**: fechamento sob demanda e custo medido por etapa.

---

## Phase 8: User Story 6 - Motivo e submotivo com mais confiança alta (P2)

**Goal**: ferramenta de calibração do corte por pergunta, rótulos importados e revisão dos submotivos com o Gabriel.

**Independent Test**: a calibração da C1 roda sobre os rótulos existentes e diz se há amostra suficiente (≥ 50 entre 0,65 e 0,85); quando há, sugere o corte com acerto ≥ 90% (SC-011).

- [X] T045 [P] [US6] Criar `tests/unit/test_calibracao.py`:
  - acerto por faixa com rótulos sintéticos;
  - corte sugerido = menor valor com acerto ≥ meta;
  - menos de 50 rótulos entre 0,65 e 0,85 → não sugere e mantém 0,85.
- [X] T046 [US6] Criar `motor/gabarito.py` e o comando `gabarito importar-rotulador`: lê os rótulos do Rotulador de Motivo (artifact, base usada em 30/09) e grava em `fct_gabarito`, com origem, data e rotulador (humano ou IA, separados).
- [X] T047 [US6] Criar `motor/calibracao.py` e o comando `calibrar --pergunta X [--aplicar]` (contracts/cli.md):
  - mede o acerto por faixa nos rótulos humanos de `fct_gabarito`;
  - com `--aplicar`, grava o corte no YAML do catálogo e em `cat_pergunta` (`cd_origem_corte='calibrado'`, `dt_calibracao_utc`, `qt_amostra_calibracao`, `vl_acuracia_alta`) via publicação.
- [X] T048 [US6] Teste de regressão do FR-027 em `tests/unit/test_fechamento_resumo.py`: caso com 3 conversas da mesma pessoa → o state do fechamento inclui as 3 e o histórico de compras.
- [X] T049 [US6] Preparar o material da revisão de submotivos (FR-028, research R13): rodar o teste do Jev nos C2 sobre o backfill e gerar `legado/prova/pares_submotivo.json` e uma página com os pares que dividem a probabilidade (margem < 0,3, frequência ≥ 5). **Revisar junto com o Gabriel**; nada é fundido nem publicado sem essa revisão.

**Checkpoint**: calibração pronta para quando houver rótulos; pares de submotivo prontos para revisão.

---

## Phase 9: User Story 7 - Valor da oferta sem buracos (P3)

**Goal**: < 0,5% das ofertas sem valor; restocking grava o que volta para o cliente.

**Independent Test**: reprocessar as 782 ofertas sem valor e conferir 20 restockings contra o texto (SC-009).

- [X] T050 [P] [US7] Acrescentar a `tests/unit/test_extracao.py`:
  - JSON inválido → nova tentativa → modelo reserva → só depois falha;
  - "restocking de 20%" → grava 80 com `fl_convertido_taxa`;
  - restocking com valor > 35% não é convertido.
- [X] T051 [US7] Em `motor/identificacao/extracao.py`, em `extrair_valor_oferta`: resposta fora do formato → 1 nova tentativa no mesmo modelo → modelo reserva `anthropic/claude-haiku-4.5` com ZDR (o mesmo critério de erro ZDR e sem saldo) → `ErroExtracao` (FR-029).
- [X] T052 [US7] Restocking (FR-030): no prompt de `extrair_valor_oferta`, pedir o percentual que **volta** para o cliente. Em `motor/sensor/valor_oferta.py`, pós-validação: tipo restocking com valor ≤ 35% → grava 100 − valor com `js_resultado.fl_convertido_taxa = true`.
- [X] T053 [US7] Reprocessar no banco local as 782 ofertas sem valor (`ctl_falha` da etapa `valor_oferta`) e as ofertas de restocking já gravadas; conferir 20 restockings à mão (FR-031).

**Checkpoint**: valor da oferta completo.

---

## Phase 10: User Story 8 - Aplicar tudo no backfill e medir antes e depois (P1)

**Goal**: os 17 mil casos com todas as mudanças, sem reler mensagens, e relatório de antes e depois.

**Independent Test**: quickstart completo; relatório gerado com todos os itens do FR-034.

- [X] T054 [US8] Criar `scripts/reprocessa_002.py` e o comando `reprocessar --spec 002 [--etapa N] [--limite K]` (contracts/cli.md, research R14):
  - **trava**: só roda com `.env` apontando para MySQL 53306 e Postgres 55432;
  - etapas retomáveis com checkpoint em tabela de controle:
    1. conferir migrations e catálogo v3.1;
    2. Ficha com os nomes novos, sem LLM;
    3. valor da oferta (T053);
    4. `ler_motivo` uma vez por caso real com mensagem do cliente + `ler_encerramento` para os encerrados, com o histórico completo;
    5. `montar` do Extrato + indicadores para todos os casos;
  - nenhuma chamada ao Jev por mensagem;
  - sem saldo (402/403) → para e retoma.
- [X] T055 [US8] Rodar `reprocessar --spec 002 --limite 1000`, medir o custo e projetar para os 17 mil casos. Se passar de US$ 15 (SC-010), **parar e avisar o Gabriel** antes de seguir.
- [X] T056 [US8] Rodar o reprocessamento completo e conferir:
  - `qt_chamadas_ia = 0` na etapa sensor;
  - SC-001 (indicadores em 100% dos casos);
  - SC-004 (irritação em 100%);
  - SC-009 (< 0,5% de ofertas sem valor).
- [X] T057 [US8] Criar `scripts/relatorio_antes_depois.py` e o comando `relatorio antes-depois` (FR-034). Ele lê `legado/backfill/baseline_002.json` (T002) e o banco atual e gera `docs/diagnostico/2026-10-xx-antes-depois-002.html` com:
  - fatia por faixa de cada indicador, antes e depois;
  - distribuição dos resultados do pedido de reembolso;
  - alerta de aceite pendente;
  - dinheiro sem pedido;
  - irritação de entrada e saída;
  - custo total do reprocessamento.
- [X] T058 [US8] Medir o custo por mil casos num dia útil (SC-005, SC-006, SC-007; quickstart §7):
  - criar o banco `gex_atendimento_medicao` com todas as migrations e o catálogo v3.1;
  - rodar 15 e 16/09 do zero com `scripts/backfill_local.py`;
  - criar o comando `custo --dia`;
  - comparar o dia 16/09 com o backfill atual: custo/mil, releituras de motivo e motivo final por caso;
  - acrescentar ao relatório de T057.
- [X] T059 [US8] Separar as amostras de conferência humana (quickstart §6) numa página para o Gabriel bater o olho:
  - 35 resultados do reembolso;
  - 20 indicadores;
  - 20 irritações;
  - 20 ofertas reaproveitadas e 20 restockings.

**Checkpoint**: backfill com a 002 aplicada e relatório pronto para a decisão de copiar para o RDS.

---

## Phase 11: Polish & Cross-Cutting

- [X] T060 [P] Checagem de PII (gate da constituição): nada de texto de conversa nas tabelas novas (`fct_caso_indicador`, `ctl_ciclo_etapa`) nem em `legado/prova/*.json` versionado; assinatura da oferta só com números mascarados.
- [X] T061 [P] Atualizar `docs/backlog/plano-correcao-pos-backfill.md` e `docs/backlog/otimizacao-desempenho.md` com o que foi entregue, os números do relatório e os pendentes (aceite que não bate, certificação, fusão de submotivos se ficar para depois).
- [X] T062 Rodar `uv run pytest tests/unit` completo e `ruff` no pacote `motor/`; corrigir o que aparecer.
- [X] T063 Rodar o quickstart de ponta a ponta e marcar cada item esperado como ok ou não ok no relatório de T057.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Fase 1)**: sem dependência; T001 **antes** de qualquer migration.
- **Foundational (Fase 2)**: depende da Fase 1; **bloqueia** todas as histórias.
- **US1, US2, US3 (P1)**: dependem só da Fase 2 e podem andar em paralelo. US3 escreve em `motor/indicadores.py` e `motor/extrato.py`, como a US1: fazer US1 → US3 em sequência ou combinar os commits.
- **US4 (P2)**: depende da Fase 2; independe de US1–US3.
- **US5 (P2)**: depende de US1 (T017/T018: indicadores do fechamento) e de US4 (v3.1 sem C4).
- **US6 (P2)**: depende de US4 (publicação com cortes) para `--aplicar`; a calibração e o importador podem começar antes.
- **US7 (P3)**: depende só da Fase 2; T042 (US5) e T052 (US7) mexem em `valor_oferta.py`, então não rodar ao mesmo tempo.
- **US8 (P1)**: depende de US1–US7 para o reprocessamento completo. O script (T054) pode ser montado cedo e rodado depois de cada história, com `--etapa`.
- **Polish**: depois de US8.

### Within Each User Story

- Testes primeiro, falhando; depois a regra pura; depois a integração no Extrato ou no pipeline; por último, a validação no banco local.

### Parallel Opportunities

- Fase 2: T004 e T005 (migrations); T008, T010 e T011 (arquivos diferentes) depois de T007.
- Depois da Fase 2: US1, US2, US4 e US7 em paralelo (arquivos diferentes, exceto `extrato.py`, compartilhado por US1/US2/US3).
- Testes marcados [P] de cada história podem ser escritos juntos.

---

## Parallel Example: depois da Fase 2

```text
US1: T014 testes de indicadores → T015 motor/indicadores.py
US2: T021 testes de resultado → T022 motor/regras/resultado_reembolso.py
US4: T031 gerador v3.1 → T032 prova da A7
US7: T050 testes de extração → T051 modelo reserva
```

---

## Implementation Strategy

### MVP (P1 sem custo)

1. Fases 1 e 2.
2. US1 (indicadores) → validar (T020).
3. US2 (resultado do reembolso) → validar (T026).
4. US3 (irritação).
5. US8 parcial: reprocessar só as etapas 2 e 5 (sem Jev, custo zero) e gerar o relatório. **Já dá para abrir o dashboard com confiança por indicador e retenção correta.**

### Incremental

6. US4 (v3.1) → US5 (custo) → reprocessar a etapa 4 (fechamento, ~US$ 12–15) e medir o dia útil.
7. US7 (oferta) → reprocessar a etapa 3.
8. US6 (calibração) quando houver rótulos; revisão dos submotivos com o Gabriel.

### Notas

- Sem git por enquanto: o snapshot T001 é o ponto de volta.
- A cada fase: `uv run pytest tests/unit` verde antes de seguir.
- Nenhuma regra de negócio fora da spec. Se surgir dúvida de regra durante a implementação, perguntar ao Gabriel.

---

## Phase 12: Correções da validação (02/10, decisões do Gabriel)

- [X] T064 Rodadas com oferta em % e em dólar (FR-035): `Oferta.mesma_que` compara o valor lido quando falta %; escalonamento dólar com dólar; teste do caso 745354 (`tests/unit/test_negociacao.py`). Remontado nos 17 mil casos.
- [X] T065 Estágio final pela regra do funil (FR-036) em `motor/indicadores.py`; alta foi de 62% para 72%.
- [X] T066 Catálogo v3.2 sem A8, B5 e C3 (FR-037): `scripts/gera_catalogo_v32.py`, publicado; `OBSOLETOS` fecha as linhas vigentes; `fl_motivo_real_diferente` nulo.
- [X] T067 "Por que perdeu" por regra primeiro (FR-038): `motor/regras/por_que_perdeu.py`, Extrato, catálogo v3.3 (C5 só com as opções do Jev); etapa 8 do reprocesso leu a C5 nova em 680 casos (US$ 0,12).
- [X] T068 Nova tentativa de falhas no ciclo (FR-039): etapas `falhas` e `falhas_fim` em `motor/pipeline.py`; `refazer_casos` na Ficha; etapa 6 do reprocesso refez 806 Fichas pendentes (US$ 0,45; só 13 acharam pedido).
- [X] T069 Histórico completo de compras (FR-040): migration 0014 `fct_cliente_pedido`, `motor/historico.py`, etapa `historico` no ciclo; 12.321 clientes e 17.302 pedidos gravados.
- [X] T070 Relógio simulado no backfill (`Contexto.agora`) e fusão de casos apagando os indicadores do absorvido (`motor/casos.py`).
- [X] T071 Pedido não identificado (ok do Gabriel, 02/10): recorte do lake local atualizado (1,49 GB no Athena, ~US$ 0,01); reidentificados 4.874 casos sem pedido (279 + 4 acharam pedido, US$ 2,59); nova tentativa por 7 dias (FR-041, migration 0016); códigos pelo padrão de texto junto com o modelo (FR-042). Resto: e-mail sem compra no lake; 9 de 22 códigos citados não estão nem na bronze da BuyGoods (contas/plataformas fora da ingestão → Davi).
- [ ] T072 Leva do rotulador com os pares de motivo mais confusos e sugestão de fronteira — **publicada** (38 casos, 8 pares; `motor/prova/rotulador_motivo/gera_leva_pares.py`, Rotulador de Motivo v23). Falta: rótulos do Gabriel → fronteiras no C1/C2 → teste no Jev.
- [X] T073 Confiança de escala "±1 nível" para irritação e satisfação (`perto_de` em `motor/indicadores.py`; migration 0015 grava a distribuição). Irritação recalculada sem custo; satisfação precisa reler C13 no backfill.
- [ ] T074 Fronteira do "por que perdeu" no Jev (problema real × irredutível): entra na mesma leva de rótulos.
- [X] T075 Relógio do dinheiro (FR-043; era a T077 da spec 001, nunca implementada): etapa `dinheiro` em `motor/pipeline.py` + `motor/fontes/sql/eventos_novos.sql`; marca d'água do lake avança em `motor/ciclo.py`. Teste com a carga de 01/10: 6 casos com evento novo, 3 viraram "estorno total / reembolsado".
- [X] T076 Relógio do Chatwoot sem mensagem nova (FR-044; spec 001, US6 cenário 2): etapa `etiquetas` em `motor/pipeline.py` usa `conversas_com_etiqueta_alterada` (existia, ninguém chamava).
- [X] T077 Histórico na granularidade de transação e evento (FR-040, pedido do Gabriel 02/10): migration 0017 (`fct_cliente_transacao`, `fct_cliente_evento`), `atualizar_transacoes` em `motor/historico.py`, ligado à etapa `historico`; 28.319 transações e 11.084 eventos gravados.
- [X] T078 Busca do pedido para sempre (FR-041, decisão 02/10): migration 0018 (`fct_caso_chave`, tira o parâmetro de 7 dias), `gravar_chaves`/`chaves_pendentes`/`buscar_pendentes` em `motor/identificacao/etapa.py`, ligado ao relógio do dinheiro (só pedidos que chegaram ou mudaram desde a última carga). 921 códigos citados gravados de 819 casos.
- [X] T079 Nome do cliente (decisão do Gabriel 02/10): migration 0019 `dim_cliente`, `atualizar_nomes` na etapa `historico`; 12.783 clientes com nome; recorte local passa a trazer `dim_cliente` (id e nome, sem e-mail/telefone).

---

## Phase 13: Revisão caso a caso (01/10, decisões do Gabriel em `docs/revisao-casos/casos.md`)

Cada tarefa aponta a correção (C*) e o caso (001, 002…) do documento de revisão. O status de cada uma também fica lá.

- [X] T080 Casos grandes demais para o Jev (pedido do Gabriel, 01/10: "pega menos mensagens"): `_decidir` em `motor/fechamento.py` relê com 40, 20 e 10 mensagens e textos mais curtos quando o Jev devolve `max_tokens_exceeded`; falha de caso que sumiu numa fusão é resolvida sozinha (`motor/pipeline.py::_falhas`). Das 63 falhas abertas, 5 eram leitura de verdade (relidas, US$ 0,01) e 58 eram de casos fundidos.
- [X] T081 [C5] "Motivo não declarado" só entra na trajetória quando é o único motivo e nunca conta como troca (`motor/regras/motivo.py`, testes do caso 002).
- [X] T082 [C7 item 2] Sinal com faixa `indefinido` responde `indefinido`, não "sim" (`max_sim` em `motor/indicadores.py`).
- [X] T083 [C8] Satisfação no fim de 0 a 10, mesma conta da irritação (`escala_0a10` em `motor/indicadores.py`, `satisfacao_0a10` em `motor/fechamento.py`); casos já gravados convertidos pela distribuição (15.181) ou pelo nível (4.139), histórico ×2,5.
- [X] T084 [C10] Oferta diferente é rodada nova, com ou sem resposta do cliente no meio (`motor/regras/negociacao.py`; teste do caso 003).
- [X] T085 [C1] Cliente por e-mail E telefone, com o telefone do cadastro no lake juntando os outros cadastros da pessoa (um passo, trava de 10+ dígitos e até 3 e-mails): `resolver_cliente` (`motor/identificacao/match.py`), `resolver_contatos` e expansão em `processar` (`motor/identificacao/etapa.py`), colunas `fl_telefone_10dig`/`qt_clientes_telefone` no `pedido_destino.sql` e no recorte (`cli_tel`); migration 0020 (`fct_caso_cliente`, chaves `mesmo_telefone`/`codigo_no_texto` na Ficha); histórico com todos os cadastros (`motor/historico.py::clientes_dos_casos`).
- [X] T086 [C3] Código de pedido escrito na conversa (padrão, sem LLM, cliente ou agente) vai na 1ª consulta ao lake de todo caso: acha o cliente quando o contato não acha (sem chamar a extração) e traz o pedido de outro cadastro como citado.
- [X] T087 [C1/C3] Etapa 11 do reprocesso: simulação sem IA em 18.209 casos reais, 654 afetados, Ficha refeita (US$ 0,03). Caso 001 certo (`AIJZA213` citado; ClickBank fora).
- [X] T088 [C6, C7 itens 1 e 3] Catálogo v3.4 (`scripts/gera_catalogo_v34.py`, publicado): upsell comprado = Cobrança (A12, C1); A10 só devolução feita; A7 confuso com upsell = não. `remarcar` em `motor/sensor/etapa.py` relê só as perguntas mudadas.
- [X] T089 [C6/C7] Etapa 12 do reprocesso: A7/A10/A12 relidas em 11.198 mensagens marcadas "sim"/Confiança e motivo relido em 993 casos com Confiança (US$ 2,59). A A7 dessas marcas ainda era a da v3 (antes da reescrita): "não reconhece a compra" = sim caiu de 2.539 para 793 casos reais.
- [X] T090 Remontar todos os casos (etapa 7, 21.050) com as regras v3.2. "Não declarado" junto com outro motivo 1.383 → 0; troca de motivo depois da oferta 2.525 → 2.112; rodadas em média 2,22 → 2,57 (1.712 casos mudaram); 4.932 sinais de baixa confiança viraram `indefinido`.
- [X] T091 [C1, decidido e aplicado em 02/10 → T100] 10 casos perderam o pedido com a C1: a pessoa passou a ter 2+ pedidos e nenhum passa (5 com todos fora da garantia; 5 em que a pergunta de vínculo não confirma nenhum, 2 deles com dois pedidos do mesmo produto no mesmo dia). Decisão do Gabriel.
- [X] T092 [A1, decidido e aplicado em 02/10 → T099] 624 casos reais sem mensagem do cliente (e-mails só do agente) ficam sem motivo de não ter pedido: a Ficha só roda a partir da mensagem do cliente. Decisão do Gabriel.
- [X] T093 [A3] Caso real = alguma conversa do caso é real (Gabriel, 01/10): `motor/caso_real.py`, visão `vw_caso_real` (migration 0021), filtros do ciclo, do reprocesso e das medições; etapa 13 do reprocesso nos 1.413 casos que passaram a ser reais (US$ 0,22). Casos reais 18.209 → 19.622.
- [X] T094 [C14, C15, C16] Código: itens do pedido na pergunta de vínculo e `na_duvida_todos` (C14); `dim_caso.id_cliente` mantido sem pedido (C15); `custom_attributes` do Chatwoot como chaves, `campo_conversa` (C16); migration 0023.
- [X] T098 [A6] Ficha não depende mais do lote: busca no lake desde jan/2025 (`DESDE_HISTORICO`), 180 dias por caso para pedido não citado; pergunta de vínculo com o corte de caso grande.
- [X] T097 [C14–C16, A6] Etapa 14 do reprocesso: Ficha refeita em 18.992 casos (US$ 3,17, 0 falhas). Com pedido 14.150 → 14.452; "sem pedido na janela" 449 → 389, todos com cliente e histórico; "sem chave" 4.390 → 4.147.
- [X] T095 [A4] Cópia do lake atualizada (BuyGoods 30/09: 10 → 2.791 estornos); 562 casos com evento a mais no lake refeitos (US$ 0,04): 168 "aguardando o banco" → "manteve com desconto".
- [X] T096 [A5] Relógio do dinheiro e busca contínua veem carga atrasada da silver: contagem de linhas por plataforma e dia comparada com o ciclo anterior (migration 0022 `ctl_lake_contagem`, `motor/contagem_lake.py`, `contagem_por_dia.sql`, `eventos_dos_dias.sql`).
- [X] T099 [A1] Caso sem nenhuma mensagem do cliente não é caso real (Gabriel, 02/10): `motor/caso_real.py`, migration 0024. Casos reais 19.622 → 18.992.
- [X] T100 [T091, C2] Compra única com qualquer idade; só compras antigas → Jev escolhe, sem confirmação entra a mais recente (Gabriel, 02/10): `aplicar_janela` (c, e), migration 0025; 1.583 casos refeitos, 332 passaram a ter pedido.
- [X] T101 [C14, item 3] Compra a até 7 dias da citada entra junto (Gabriel, 02/10): `perto_do_citado`, migration 0026; 422 compras em 297 casos.
- [X] T102 Cópias atualizadas em 02/10 (lake com carga de 02/10 06:15 UTC; Chatwoot com 165.169 mensagens e os campos da conversa) e motor rodado nas 4.881 mensagens novas (5 ciclos, US$ 2,60, 0 falhas; o relógio do dinheiro refez 4.105 casos com dados novos no lake). Casos reais 19.431, com pedido 78,3%, retenção 26,2%.
