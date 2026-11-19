---
description: "Lista de tarefas: Classificação de Atendimentos (Motor v2 — Extrato do Caso)"
---

# Tasks: Classificação de Atendimentos (Motor v2 — Extrato do Caso)

**Input**: `specs/001-classificacao-atendimentos/`
- `plan.md`
- `spec.md` (US1–US7)
- `data-model.md`
- `contracts/`
- `research.md`
- `quickstart.md`
- Constituição v1.1.0

**Tests**: incluídos. A constituição (princípio IV e os quality gates) exige três tipos de teste: regressão contra o gabarito, checagem de PII e regras determinísticas testadas. Os testes de regra são escritos **antes** da regra.

**Ambiente**:
- **Linguagem**: Python 3.12, rodando **local** (Mac) agora. A entrega final é uma **imagem Docker** para o time de tech.
- **Git**: sem git por enquanto.
- **Segredos**: sempre do `.env`. **Nunca** ler o `~/.claude.json`.

## Format: `[ID] [P?] [Story] Descrição`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência pendente)
- **[USn]**: user story da spec
- Os caminhos são relativos à raiz do repositório `gex-classificacao-atendimento/`

---

## Phase 1: Setup (fundação do projeto)

**Objetivo**: projeto Python pronto, configuração pelo `.env` e `motor saude` respondendo.

- [x] T001 Criar a estrutura de pastas do plan.md: `motor/{fontes/sql,identificacao,sensor,regras,persistencia,prova}`, `catalogo/v1`, `db/migrations`, `tests/{unit,contrato,integracao,gabarito}`, `deploy/local`
- [x] T002 Criar `pyproject.toml` com Python 3.12 e as dependências `psycopg[binary]>=3`, `awswrangler`, `boto3`, `SQLAlchemy>=2`, `PyMySQL`, `httpx`, `pydantic>=2`, `typer`, `PyYAML`, `python-dotenv`, e as de dev `pytest`, `ruff`. Criar o venv com `uv` em `.venv/`
- [x] T003 [P] Configurar `ruff` (lint + format) no `pyproject.toml` e criar `.gitignore`, garantindo `legado/`, `.env`, `*.env` e `.venv/`
- [x] T004 [P] Completar o `.env.example` com `OPENROUTER_API_KEY`, `CHATWOOT_DSN` (usuário read-only `gabriel_claude`), `GEX_ATENDIMENTO_DSN` (usuário `gabriel-claude`, database `gex_atendimento`), `AWS_PROFILE`, `ATHENA_OUTPUT` e `ATHENA_WORKGROUP`
- [x] T005 Implementar `motor/config.py`: carrega o `.env` com pydantic-settings/dotenv, valida as variáveis obrigatórias, nunca loga valores de segredo e **proíbe ler `~/.claude.json`**
- [x] T006 Implementar o esqueleto da CLI em `motor/__main__.py` (typer), com os comandos vazios `ciclo`, `catalogo`, `prova`, `certificar`, `reprocessar`, `backfill` e `saude`, conforme `contracts/cli.md`
- [x] T007 Implementar `motor saude` em `motor/saude.py`. Testa, sem escrever nada:
  - Chatwoot: `SELECT 1` read-only;
  - MySQL: `SELECT 1` no `gex_atendimento`;
  - Athena: consulta trivial;
  - OpenRouter: `GET /api/v1/key`, informando o limite de gasto.

  Imprime OK ou falha por dependência.

- [x] T008 Criar a varredura de segredos em `scripts/checa_segredos.sh`: instala o `gitleaks` (`brew install gitleaks`) e roda `gitleaks detect --no-git --source . --redact`, ignorando `.venv/` e `legado/` (que fica fora da entrega). Falha se achar segredo. Rodar antes de cada entrega (gate 3 da constituição)

**Checkpoint**: `python -m motor saude` mostra as 4 dependências OK, e a varredura de segredos passa.

---

## Phase 2: Provas offline (GATE de arquitetura — SC-012 e bake-off)

**Objetivo**: provar, antes de construir o motor, que "por mensagem + regras" vence "por conversa inteira", e escolher o LLM de extração. Usa os dados de `legado/motor-v1-scratchpad/` e `~/.claude/cockpit-atendimento/`.

**⚠️ GATE**: se a prova SC-012 reprovar um campo, esse campo volta a ser lido por conversa, e a decisão é registrada em `research.md` (R9) **antes** da Phase 4.

- [x] T009 Montar o dataset de prova em `motor/prova/dataset.py`:
  - carrega as 300 conversas da amostra do legado e os 30 rótulos do Gabriel (`legado/motor-v1-scratchpad/rotulos2/`);
  - normaliza tudo para `{conversa, mensagens[ordem, autor, texto, ts_utc], rotulos}`;
  - nenhuma PII vai para log.
- [x] T010 [P] Escrever o catálogo v1 **só das perguntas da prova** em `catalogo/v1/bloco_b_agente.yaml` (B1 fez oferta, B2 tipo de oferta, B3 o que ficou na mesa) e `catalogo/v1/bloco_a_cliente.yaml` (A2 pediu reembolso, A3 estágio da negociação), no formato de `contracts/catalogo-perguntas.md`, com instruções e critérios em inglês
- [x] T011 Criar o Rotulador por mensagem para o mini-gabarito, em `motor/prova/rotulador_mensagens/`:
  - página HTML publicada como Artifact com a capability `db`, collection `rotulos_msg`;
  - mostra **uma mensagem do agente por vez**, com o contexto anterior;
  - pergunta B1 (sim/não), B2 (tipo) e o valor da oferta;
  - amostra: cerca de 40 casos com negociação, uns 150–200 mensagens de agente.
- [x] T012 Exportar os rótulos por mensagem do Artifact para `legado/prova/gabarito_mensagens.json`, com um script em `motor/prova/exporta_rotulos.py`. **Depende de o Gabriel rotular (cerca de 1 h)**
- [x] T013 [P] Implementar o adaptador mínimo do Jev para a prova em `motor/sensor/jev.py`, conforme `contracts/jev-decisions.md`:
  - sempre `provider: {zdr: true, data_collection: "deny", allow_fallbacks: false}`;
  - retry em 429/502/503 (2 s × n, 4 tentativas);
  - devolve o formato interno (`ds_resposta`, `vl_prob_sim`, `vl_confianca`, `vl_margem`, `js_probabilidades`).
- [x] T014 [P] Implementar a montagem do `state` em `motor/sensor/state.py`:
  - conversa **até a mensagem-alvo, inclusive**;
  - remove o e-mail citado (`\n>.*`);
  - trunca cada mensagem em 3.000 caracteres;
  - mascara e-mail, telefone e nº de pedido como `[EMAIL]`, `[PHONE]` e `[ORDER]`.
- [x] T015 Implementar `motor prova por-mensagem` em `motor/prova/por_mensagem.py`:
  1. roda B1/B2/B3 por mensagem e deriva por regra tentou reter, rodadas, 1ª oferta e aceite;
  2. compara com a leitura por conversa inteira (resultados de `jev_res.json` do legado);
  3. mede os dois contra o gabarito e imprime um relatório por campo com o veredito.

  Critério: por mensagem ≥ por conversa em tentou reter, rodadas, 1ª oferta e aceite, e nenhum outro campo piora mais de 3 p.p.
- [x] T016 [P] Implementar `motor prova extracao` em `motor/prova/extracao_bakeoff.py`:
  - modelos: `gemini-2.5-flash`, `gpt-4.1-mini` e `claude-haiku-4.5`, via OpenRouter com ZDR;
  - roda nas conversas sem match por contato da amostra;
  - saída JSON `{pedidos[], emails[], telefones[]}`;
  - mede quantos candidatos **existem no lake** (confirmação no Athena), a cobertura e o custo por modelo.
- [x] T017 Rodar T015 e T016, e registrar os vereditos em `specs/001-classificacao-atendimentos/research.md`:
  - R5: LLM de extração escolhido;
  - R9: resultado da SC-012 e campos que voltam a ser lidos por conversa, se houver.

**Checkpoint**: arquitetura confirmada e LLM de extração escolhido.

---

## Phase 3: Foundational (infra do motor e consulta do pedido)

**Objetivo**: banco, fontes, persistência idempotente, ciclo e a consulta SQL do pedido no Athena. **Bloqueia todas as user stories.**

### Banco `gex_atendimento` (goose)

- [x] T018 Instalar o goose localmente (`brew install goose`) e documentar o comando de migração em `db/README.md`: `goose -dir db/migrations mysql "$GEX_ATENDIMENTO_DSN" up`
- [x] T019 [P] Migration `db/migrations/0001_dimensoes.sql`. Todas as tabelas com `utf8mb4_unicode_ci`.
  - `dim_conversa`: `id_conversa` PK, `id_contato`, `id_caixa`, `nm_caixa`, `cd_canal` ∈ `email`·`sms`, `dt_criacao_utc`, `cd_status` ∈ `open`·`resolved`·`pending`·`snoozed`, `fl_caso_real`, `ds_etiquetas` JSON, `dt_atualizacao_utc`.
  - `dim_contato`: `id_contato` PK, `id_cliente`, `hs_telefone10`, `fl_tem_email`, `fl_tem_telefone`. **Sem e-mail nem telefone em claro.**
  - `dim_agente`: `id_agente` PK, `nm_agente` sem o sufixo de time, `ds_email`, `cd_time` ∈ RET·SAC·SMS·BKO·48H·LD, `fl_humano`, que é falso para os ids 2 e 161.
  - `dim_mensagem`: `id_mensagem` PK, `id_conversa`, `cd_autor` ∈ `cliente`·`agente`, `id_agente`, `dt_envio_utc`, `nr_ordem`, `hs_conteudo`, `qt_caracteres`. **Sem texto.**
  - `ponte_conversa_agente`: PK `(id_conversa, id_agente)`, `qt_mensagens`, `dt_primeira_msg_utc`, `dt_ultima_msg_utc`, `id_trio`, `fl_fez_oferta`, `fl_ultima_oferta_antes_aceite`.
- [x] T020 [P] Migration `db/migrations/0002_sensor.sql`:
  - `fct_mensagem_marca`: PK `(id_mensagem, cd_pergunta)`, `cd_tipo` ∈ `choice`·`noul`·`score`, `ds_resposta`, `vl_prob_sim`, `vl_confianca`, `vl_margem`, `js_probabilidades` JSON, `cd_faixa` ∈ `alta`·`a_confirmar`·`indefinido` **NOT NULL**, `cd_versao_catalogo`, `cd_versao_modelo`, `id_leitura`, `vl_custo_usd`, `dt_leitura_utc`, `hs_linha`.
  - `hist_mensagem_marca`: as mesmas colunas mais `dt_vigencia_ini` e `dt_vigencia_fim`.
  - `fct_extracao`: `cd_tipo` ∈ `identificador`·`valor_oferta`·`rastreio_devolucao`, `js_resultado` sem PII em claro, `fl_confirmado_lake`, `cd_modelo`, `vl_custo_usd`, `dt_leitura_utc`.
- [x] T021 [P] Migration `db/migrations/0003_caso_ficha_extrato.sql`:
  - `dim_caso`: `id_caso` PK, `id_cliente`, `cd_origem` ∈ `pedido`·`conversa_sem_pedido`, `id_conversa_ancora`, `dt_primeira_msg_cliente_utc`, `cd_status_caso` ∈ `em_andamento`·`encerrado`.
  - `ponte_caso_conversa`.
  - `fct_ficha_pedido`: PK `(id_caso, cd_gateway, id_grupo_pedido)`, `cd_chave_match` ∈ `contato_email`·`contato_telefone`·`extracao_pedido`·`extracao_email`·`extracao_telefone`, `cd_regra_janela` ∈ `citado`·`unico_do_cliente`·`na_janela_confirmado`·`caixa_padrao` **NOT NULL**, `vl_prob_vinculo`, `fl_fora_garantia`, o snapshot financeiro, `fl_ja_feito_antes`, `fl_perdido_na_espera`, `cd_outro_canal_gex` ∈ `ja_tratado`·`migrou_na_espera`·NULL, `cd_status_devolucao` ∈ `nao_pedida`·`pedida_sem_retorno`·`rastreio_informado`·`confirmada_plataforma`.
  - `fct_caso_lancamento`: `cd_tipo_lancamento` ∈ `fala_cliente`·`fala_agente`·`evento_banco`·`evento_regra`.
  - `fct_caso_extrato` com todas as colunas de `data-model.md` §2.4, e `hist_caso_extrato` com vigência.
  - `fct_episodio_silencio`: `cd_na_mesa` ∈ `oferta`·`pergunta_dado`·`encerramento`·`informacao`, `cd_estado` ∈ `ativo`·`sumido`·`voltou`.
- [x] T022 [P] Migration `db/migrations/0004_catalogo_controle.sql`:
  - `cat_pergunta` com PK `(cd_pergunta, cd_versao)`;
  - `cat_opcao`;
  - `cat_autor_estorno`;
  - `cat_faixa_oferta`;
  - `cat_parametro`, com carga inicial `caso_encerrado_horas=48`, `janela_garantia_dias=60`, `sumido_horas=24`, `cobranca_min=30` e `restocking_pc=0.80±0.01`;
  - `fct_gabarito`;
  - `ctl_ciclo` (marca d'água `id_mensagem_max`, `dt_evento_max`, contagens, custo, status);
  - `ctl_falha`.
- [x] T023 Rodar as migrations 0001–0004 no `gex_atendimento` e verificar as tabelas criadas

### Fontes e persistência

- [x] T024 [P] Implementar `motor/fontes/chatwoot.py`:
  - leitura incremental por `messages.id > marca d'água`, **só** `account_id = 1`;
  - exclui a caixa "Atendimento | Brasil";
  - mensagem real = `message_type IN (0,1) AND private = false`, e as mensagens de atividade só como sinal de estado;
  - agentes 2 e 161 marcados como não humanos;
  - toda conta de tempo em UTC no SQL;
  - usar `[[:space:]]+` e nunca `E'\\s+'`;
  - lê o texto só em memória, sem persistir.
- [x] T025 [P] Implementar `motor/fontes/lake.py`: cliente Athena com awswrangler, com parâmetros, lotes de chaves via `UNNEST(ARRAY[...])` de hashes, sem e-mail ou telefone em claro no SQL, e com um limite de bytes escaneados por consulta
- [x] T026 Escrever a consulta do pedido em `motor/fontes/sql/pedido_destino.sql`, seguindo `contracts/gold-met-pedido-destino.md` e **a silver como está**:
  - uma linha por `(cd_gateway, id_grupo_pedido)`;
  - `vl_em_jogo_usd`, `vl_estornado_usd`, `pc_estornado`, `vl_retido_usd`;
  - `cd_desfecho_financeiro` com a ordem: disputa → `≥0,995` total → `0,79–0,81` restocking → `>0` parcial → integral;
  - a lista `eventos` com `pc_estornado_evento` e `pc_estornado_acumulado`;
  - `ids_pedido_citavel` sem sufixo, `id_cliente` e `hs_telefone10`;
  - `dt_ultimo_evento_utc`.
- [x] T027 Implementar a carga de `dim_agente` em `motor/fontes/espelho.py`:
  - vem dos usuários do Chatwoot da conta 1;
  - `nm_agente` sem o sufixo de time, `cd_time` pelo sufixo (RET·SAC·SMS·BKO·48H·LD), `ds_email` e `fl_humano` (falso para os ids 2 e 161);
  - pré-requisito do T028.
- [x] T028 Implementar a régua do autor do estorno em `motor/fontes/sql/autor_estorno.sql` + `motor/identificacao/autor.py`:
  - lê as `notes` do bronze `tb_bronze_buygoods_orders_raw` (snapshot mais recente por pedido);
  - aplica `cat_autor_estorno` com os **5 valores** `gex` · `logicall` · `buygoods` · `self_service` · `disputa`. "Martin" é `logicall`, e tudo da plataforma ou sem autor é `buygoods`;
  - `gex` = nome da nota que bate com o usuário do Chatwoot sem o sufixo de time (`dim_agente`), mais o de-para manual;
  - `ds_autor` recebe o e-mail do agente Gex.
- [x] T029 [P] Carregar em `cat_autor_estorno` as regras de texto e o de-para manual de nomes (ex.: `Willlian Santos`→gex, `Gabriela Penha`→gex a confirmar, `Martin`→logicall), a partir de `catalogo/v1/autor_estorno.yaml`
- [x] T030 **Medir o impacto de seguir a silver como está** com `motor/prova/impacto_silver.py`: quantos grupos de jun–set têm `cancelamento` legado da BuyGoods somado ao refund, e quantos na CartPanda têm `vl_evento_usd` negativo. Registrar os números em `docs/achados-dados/2026-09-29-silver-pontos-conhecidos.md` para a decisão (a/b) do Gabriel
- [x] T031 [P] Implementar `motor/persistencia/repositorio.py`:
  - upsert idempotente por chave natural;
  - `hs_linha` calculado sobre os campos de resposta;
  - `hist_*` **só recebe INSERT**, e só quando o `hs_linha` muda, fechando a vigência anterior.
- [x] T032 [P] Implementar `motor/persistencia/ciclo.py`:
  - abre e fecha `ctl_ciclo` (uma linha por execução, com contagens, custo e status);
  - lê e grava a marca d'água;
  - registra e reprocessa `ctl_falha`.
- [x] T033 [P] Implementar o carregador do catálogo `motor catalogo validar|publicar <versao>` em `motor/catalogo.py`:
  - valida os YAML (opção "outro/indefinido" obrigatória, `choice` ≤ 255 opções, `score` com 2–10 níveis);
  - publica em `cat_pergunta` / `cat_opcao` / `cat_parametro` com versão.
- [x] T034 [P] Implementar `motor/sensor/faixas.py`: `c = max(P, 1−P)` no `noul`, e o `confidence` no `choice`/`score`. `c ≥ corte_alto` → `alta`; `c < corte_baixo` → `indefinido`; senão → `a_confirmar`
- [x] T035 [P] Teste unitário das faixas em `tests/unit/test_faixas.py`. Casos: P = 0,94, 0,06, 0,68, 0,32 e 0,51, com cortes 0,85/0,65
- [x] T036 [P] Teste de contrato do adaptador do Jev em `tests/contrato/test_jev.py`, com uma resposta gravada (fixture): mapeamento para o formato interno, `provider.zdr = true` em todo request, erro de ZDR que **para o ciclo** e pergunta ausente que vira `indefinido`
- [x] T037 [P] Teste de PII em `tests/contrato/test_sem_pii.py`: varre o schema e uma amostra das tabelas do `gex_atendimento` e falha se achar e-mail de cliente, telefone ou texto de mensagem. Os e-mails `@institutoexperience` em `dim_agente` são permitidos
- [x] T038 Implementar o orquestrador do ciclo em `motor/ciclo.py`: fontes → identificação → casos → sensor → regras → fechamento → Extrato → persistência, com as etapas plugáveis que as user stories vão preenchendo, e o `motor ciclo` ligado na CLI

**Checkpoint**: `motor ciclo` roda de ponta a ponta com as etapas vazias, grava `ctl_ciclo` e é idempotente.

---

## Phase 4: User Story 1 — Cada mensagem classificada, cada caso com motivo (P1) 🎯 MVP

**Objetivo**: toda mensagem real ganha marcas (bloco A/B) com faixa de confiança, e todo caso ganha motivo e submotivo no fechamento (bloco C). Nesta fase o caso é 1:1 com a conversa; o agrupamento vem na US3.

**Teste independente**: rodar um dia de conversas. 100% das mensagens com marca, 100% dos casos com motivo, e comparação com o gabarito pergunta a pergunta.

- [x] T039 [P] [US1] Completar `catalogo/v1/bloco_a_cliente.yaml` com as perguntas A1–A12 de `jev-triagem-e-catalogo.md` §3A. A A6 é só sinal de saúde, **sem fluxo de compliance**. A A12 é o motivo declarado nesta mensagem, com a opção "nenhum"
- [x] T040 [P] [US1] Completar `catalogo/v1/bloco_b_agente.yaml` com as perguntas B1–B8 de §3B. A B2 tem o tipo de oferta **sem faixa de %**
- [x] T041 [P] [US1] Criar `catalogo/v1/bloco_c_fechamento.yaml` com C1 motivo (14 do Cardápio), C2 submotivo por motivo, C3–C5 e C13, **sem o checklist C6–C12**. Criar também `catalogo/v1/taxonomia_motivos.yaml`, a partir de `~/.claude/cockpit-atendimento/arquitetura-v2/cardapio/cardapio_dados.json` v7 e `livro/criterios_v4_motivo.json`
- [x] T042 [US1] Publicar o catálogo v1 (`motor catalogo publicar v1`), com todas as perguntas `em_certificacao`
- [x] T043 [US1] Implementar a etapa do sensor em `motor/sensor/etapa.py`:
  - para cada mensagem nova, monta o `state` (T014) e chama o Jev com o bloco A ou B conforme o autor;
  - calcula a faixa (T034) e grava `fct_mensagem_marca` + histórico;
  - usa **cache por `hs_conteudo` + versão da pergunta** para as respostas prontas;
  - falha vai para `ctl_falha`.
- [x] T044 [US1] Popular `dim_mensagem`, `dim_conversa`, `dim_contato` (só hashes) e `ponte_conversa_agente` em `motor/fontes/espelho.py`. A `dim_agente` já foi carregada no T027
- [x] T045 [US1] Criar o **caso provisório** em `motor/casos.py` (`cria_caso_por_conversa`): cada conversa nova ganha um `dim_caso` e uma `ponte_caso_conversa` 1:1, com `cd_origem = conversa_sem_pedido`. Isso permite que a US1 e a US2 rodem sozinhas. A US3 (T061) **reagrupa** esses casos
- [x] T046 [US1] Implementar o fechamento em `motor/fechamento.py`:
  - chamada ao Jev com o caso inteiro e a `case_timeline`, para C1/C2/C3/C4/C5/C13;
  - grava no Extrato o `cd_motivo_principal`, `cd_submotivo`, `fl_motivo_real_diferente`, `fl_era_salvavel`, `cd_por_que_perdeu` e `vl_satisfacao_fim`;
  - o submotivo usa a pergunta do motivo escolhido;
  - sem motivo declarado → "Sem Motivo Identificado / não declarou".
- [x] T047 [US1] Implementar a trajetória do motivo em `motor/regras/motivo.py`, a partir das marcas A12: `cd_motivo_entrada`, `js_trajetoria_motivos` e `fl_trocou_motivo_pos_oferta`
- [x] T048 [P] [US1] Teste unitário da trajetória do motivo em `tests/unit/test_motivo.py`, com o caso "quero cancelar" → "problema financeiro" → "saúde"
- [x] T049 [US1] Implementar `fl_caso_real` em `dim_conversa`: falso com as etiquetas `spam`, `duplicado`, `redirecionamento-clickbank` e `automacao-clickbank`. Quando só a etiqueta muda, atualiza **só** esse campo, sem reclassificar
- [ ] T050 [US1] Teste de integração em `tests/integracao/test_ciclo_us1.py`: fixture de 3 conversas → ciclo → marcas e motivo gravados → **rodar de novo não cria linha nova em `hist_*`**

**Checkpoint**: US1 funcionando sozinha, com motivo e marcas para toda conversa.

---

## Phase 5: User Story 2 — Ficha do Pedido: o dinheiro vem do banco (P1)

**Objetivo**: ligar cada caso ao(s) grupo(s) de pedido no lake e trazer os fatos financeiros e as regras de dinheiro.

**Teste independente**: gerar as fichas dos casos do gabarito. Zero divergência sem explicação onde há match (SC-003).

- [x] T051 [P] [US2] Implementar `motor/identificacao/normaliza.py`: e-mail → `id_cliente` = sha256(lower(trim(email))), igual à `dim_cliente`; telefone → só dígitos, últimos 10, sha256, descartando `^0+$`
- [x] T052 [P] [US2] Teste unitário da normalização em `tests/unit/test_normaliza.py`: o hash tem que bater com um `id_cliente` conhecido do lake, e o telefone precisa cobrir os formatos `+1 (555)…`, 10 dígitos e `0000000000`
- [x] T053 [US2] Implementar o match por contato em `motor/identificacao/match.py`: usa o e-mail e/ou o telefone do cadastro do contato (o que houver, independente do canal), busca no Athena, e **chave com mais de um `id_cliente` → "ambíguo", sem ficha**
- [x] T054 [US2] Implementar a extração em `motor/identificacao/extracao.py`, com o LLM escolhido em T017:
  - só roda sem match pelo contato;
  - lê a conversa inteira, do cliente e do agente;
  - devolve os candidatos, testados na ordem **pedido → e-mail → telefone**, parando no primeiro que **existe no lake**;
  - grava `fct_extracao` com `fl_confirmado_lake`;
  - nome nunca abre match.
  - _Parcial (29/09)_: `extrair_identificadores` pronto e testado (`tests/unit/test_extracao.py`), modelo `openai/gpt-4.1-mini` (R5). Falta ligar na etapa de identificação (ordem pedido → e-mail → telefone no lake, `fct_extracao`).
- [x] T055 [US2] Implementar a janela de relevância em `motor/identificacao/janela.py`:
  - (a) o grupo citado entra sempre;
  - (b) grupo posterior à 1ª mensagem fica fora;
  - (c) grupo com mais de 60 dias fica fora, **exceto se for o citado ou o único grupo do cliente**, e nesses casos `fl_fora_garantia = true`;
  - (d) com mais de um grupo na janela, pergunta sim/não do Jev "esta conversa trata deste pedido (produto, data, valor)?" por grupo, e na dúvida vale o grupo da caixa;
  - grava sempre o `cd_regra_janela`.
- [x] T056 [P] [US2] Teste unitário da janela em `tests/unit/test_janela.py`:
  - exemplo Memocept A1 (grupo 1234 com A1+A2+A3) × Memory Lift de março → fora;
  - Memory Lift de 15/09 → pergunta ao Jev;
  - grupo único de 90 dias → entra com `fl_fora_garantia`.
- [x] T057 [US2] Implementar as regras de dinheiro em `motor/regras/dinheiro.py`:
  - **já feito antes de atender**: estorno total de **todas** as linhas antes da 1ª mensagem do cliente, por autor `buygoods`·`self_service`·`disputa`;
  - **perdido na espera**: estorno por fora entre a 1ª mensagem e a nossa 1ª resposta;
  - `cd_outro_canal_gex`: `ja_tratado` ou `migrou_na_espera` quando o autor é `logicall`;
  - estorno parcial das linhas → negociável;
  - desfecho financeiro e valor retido por grupo, somados por caso.
- [x] T058 [P] [US2] Teste unitário das regras de dinheiro em `tests/unit/test_dinheiro.py`, cobrindo:
  - já feito (autor BuyGoods) × Logicall antes = `ja_tratado`;
  - perdido na espera × Logicall na espera = `migrou_na_espera`;
  - restocking 80% ± 1;
  - disputa por alerta;
  - caso com dois grupos (US$ 59 retidos de US$ 157).
- [x] T059 [US2] Implementar a etapa da Ficha em `motor/identificacao/etapa.py`: grava `fct_ficha_pedido` com o snapshot da consulta T026, **juntando a cada evento o autor da régua T028** (`cd_autor_estorno`, `ds_autor`) pelo pedido e pela data mais próxima, e grava os lançamentos `evento_banco` no `fct_caso_lancamento`
- [ ] T060 [US2] Validar a Ficha nos casos do gabarito com `motor/prova/valida_ficha.py`. Registrar as divergências em `docs/achados-dados/` (SC-003)

**Checkpoint**: US1 + US2, com motivo e dinheiro vindo do banco.

---

## Phase 6: User Story 3 — Caso: mesmo cliente + mesmo pedido (P1)

**Objetivo**: agrupar conversas em casos, com o status em andamento/encerrado (48 h).

**Teste independente**: 20 clientes com várias conversas. Mesmo pedido = mesmo caso; outro pedido = caso novo.

- [x] T061 [US3] Implementar o **reagrupamento** dos casos provisórios (T045) em `motor/casos.py`:
  - mesmo `id_cliente` + mesmo grupo de pedido ⇒ mesmo caso, em qualquer canal e em qualquer tempo;
  - sem pedido ⇒ a conversa é um caso sozinha (revisto em T103: mesma pessoa em até 30 dias ⇒ um caso);
  - grava `dim_caso` e `ponte_caso_conversa`;
  - reaproveita o `id_caso` quando ele já existe e funde os casos provisórios, mantendo o `id_caso` mais antigo e registrando a fusão no Extrato.
- [ ] T062 [US3] Implementar o status do caso em `motor/casos.py`:
  - `em_andamento` se houve mensagem nas últimas **48 h** (`cat_parametro.caso_encerrado_horas`), senão `encerrado`;
  - mensagem nova num caso encerrado **reabre** o caso, com lançamentos "encerrado" e "reaberto após N dias";
  - o fechamento (T046) roda de novo a cada mudança e é marcado como parcial enquanto o caso está em andamento.
- [x] T063 [US3] Implementar a medição "possível caso duplicado" em `motor/casos.py`: contato com mais de uma conversa sem match em 30 dias. Grava o indicador para o limite de 5% (revista em T104: conferência residual depois da regra da pessoa)
- [x] T064 [P] [US3] Teste unitário dos casos em `tests/unit/test_casos.py`:
  - exemplo Maria: conv 101/102/103 (e-mail+SMS, grupo 1234) = caso 1, e conv 104 (grupo 5678) = caso 2;
  - contato desconhecido: conv 201/202 = 2 casos;
  - reabertura depois de 48 h.
- [x] T065 [US3] Criar o agendamento local de hora em hora: `deploy/local/com.gex.motor-atendimento.plist` (launchd) rodando `python -m motor ciclo` com log em `~/Library/Logs/gex-motor/`, mais as instruções de instalar e parar em `deploy/local/README.md`

**Checkpoint (MVP)**: US1–US3 rodando local a cada hora, com motivo, pedido e caso.

---

### Pessoa inteira na identificação e no caso (decisão do Gabriel, 30/09/2026)

- [x] T100 [US3] Criar `motor/pessoa.py`: pessoa = contatos ligados por hash de e-mail/telefone ou pelo mesmo cliente do lake (união transitiva); `janela_contato_dias` (30) em `cat_parametro` (migration `db/migrations/0008_pessoa.sql`, que também aceita `cd_chave_match = outra_conversa`)
- [x] T101 [US2] Ficha com a pessoa inteira em `motor/identificacao/etapa.py`: sem match pelo contato, usar os hashes dos outros contatos da pessoa e o cliente do lake já achado em outra conversa dela na janela (`outra_conversa`), antes da extração por LLM
- [x] T102 [US2] Nova tentativa da Ficha a cada ciclo para casos sem pedido em andamento (sem LLM) e para casos reais que nunca passaram pela Ficha (`casos_para_nova_tentativa`)
- [x] T103 [US3] Agrupar casos sem pedido da mesma pessoa com até 30 dias entre um e o seguinte (`reagrupar` + `ligacoes_sem_pedido`); o reagrupamento passa para logo depois da Ficha e o fechamento lê o caso inteiro (`completar_casos` em `motor/pipeline.py`)
- [x] T104 [US3] Corrigir `possiveis_duplicados`: conferência residual em % dos **casos reais**
- [x] T105 [P] [US3] Testes em `tests/unit/test_pessoa.py` (pessoa, janela de 30 dias dentro/fora, cadeia, pool na Ficha, nova tentativa)
- [x] T106 [US3] Reprocesso único dos casos reais sem pedido: `scripts/reprocessa_pessoa.py` (Ficha com a pessoa → reagrupar → fechamento v2 → Extrato)
- [x] T107 [US2] Estorno com imposto (30/09): `pedido_destino.sql` traz `vl_estornado_usd` (sem imposto), `vl_estornado_iva_usd` e `vl_estornado_total_usd`; `pc_estornado`, `vl_retido_usd` e o desfecho usam o total (migration `0009_estorno_imposto.sql`, `motor/regras/dinheiro.py`, testes em `tests/unit/test_dinheiro.py`) e reprocesso das Fichas com pedido
- [x] T108 [US1] Catálogo v3 publicado (30/09): taxonomia v3.12 em C1/C2 (15 motivos; `C2_<slug>` por motivo com ≥ 2 submotivos), A12 com os mesmos motivos, A13 "acusou de golpe/fraude"; gerador `scripts/gera_catalogo_v3.py`; `VERSAO_CATALOGO = "v3"`; testes em `tests/unit/test_catalogo_v3.py`
- [x] T109 [US1] Fechamento lê o `order_summary` (Ficha + histórico de compras com fonte de tráfego), montado uma vez por ciclo em `motor/identificacao/resumo_pedido.py::resumos_com_historico`; falha do lake não derruba o fechamento; testes em `tests/unit/test_fechamento_resumo.py`
- [x] T110 [US4] Aceite confirmado pelo banco: `confirmar_aceite` em `motor/regras/coerencia.py` (±10% ou ±US$ 5, prazo de 72 h), coluna `fl_aceite_confirmado_banco` (migration `0010_aceite_banco.sql`) e flag `aceite_nao_cumprido`; testes em `tests/unit/test_aceite_banco.py`
- [ ] T111 Reprocessar os casos com o catálogo v3 no backfill local de 30 dias (Docker), não no RDS

## Phase 7: User Story 4 — Funil de retenção etapa por etapa (P2)

**Objetivo**: oportunidade, tentativa, trajetória de ofertas, rodadas, reação, silêncio, cobrança, desfecho e retido falso.

**Teste independente**: um período fechado reconciliado com amostra manual, mais os testes sem rotular (aceitou X% ⇒ estorno ≈ X%).

- [x] T066 [US4] Implementar a extração do valor da oferta em `motor/identificacao/extracao.py`:
  - só nas mensagens com B1 = sim;
  - `{vl, cd_unidade ∈ pc|usd}`;
  - conversão para % do valor em jogo, via Ficha;
  - faixa via `cat_faixa_oferta`: 1–9 · 10–19 · 20–29 · 30–49 · 50–79 · 80 · 81–99 · 100.
  - _Parcial (29/09)_: `extrair_valor_oferta` pronto (`{vl, cd_unidade}`; 90,7% de acerto no gabarito). Falta a conversão para % via Ficha e a faixa.
- [x] T067 [US4] Implementar `motor/regras/negociacao.py`:
  - teve oportunidade, tentou reter, 1ª oferta (tempo e nº de mensagens);
  - **rodadas**: ofertas seguidas sem reação do cliente no meio contam como **uma**, e a última substitui as anteriores;
  - escalonamento;
  - `js_trajetoria_ofertas` `[{seq, tipo, pc, faixa, id_agente, dt}]`;
  - oferta aceita;
  - estágio final (**vale o último**);
  - retido falso: retido seguido de disputa em qualquer tempo.
- [x] T068 [P] [US4] Teste unitário da negociação em `tests/unit/test_negociacao.py`:
  - exemplo 10% → (reação) 30% → 40% (sem reação no meio) → aceitou = 2 rodadas, escalonou, aceita 40%;
  - trajetória parcial 10% → 30% → total;
  - estágio que oscila: vale o último.
- [x] T069 [US4] Implementar `motor/regras/silencio.py`:
  - episódio a partir da última mensagem nossa;
  - `cd_na_mesa` pela marca B3;
  - **sumido** = 24 h sem resposta, **independente de a conversa estar resolvida**;
  - **voltou** quando o cliente escreve depois, com o tempo de retorno;
  - **cobrança** = nova mensagem nossa 30 min ou mais depois;
  - grava `fct_episodio_silencio`.
- [x] T070 [P] [US4] Teste unitário do silêncio em `tests/unit/test_silencio.py`: sumido com oferta na mesa; voltou em 25 h; cobrança aos 30 min; conversa resolvida continua podendo ser sumido
- [x] T071 [US4] Implementar as regras de coerência e reconciliação em `motor/regras/coerencia.py`: incoerência entre campos (ex.: desfecho n/a com pediu = sim) e texto × banco (aceitou X% sem estorno ≈ X% em 3 dias; restocking ≠ 80%; concedeu total ≠ 100%). As divergências vão para `js_flags`
- [x] T072 [P] [US4] Teste unitário da coerência e da reconciliação em `tests/unit/test_coerencia.py`: aceitou 50% sem estorno ≈ 50% em 3 dias → flag; restocking executado a 70% → flag; concedeu total com estorno de 100% por autor `gex` → sem flag; desfecho n/a com pediu = sim → flag (gate 2 da constituição)
- [x] T073 [US4] Implementar a montagem do Extrato em `motor/extrato.py`:
  - lançamentos em ordem cronológica: fala classificada, evento do banco e evento de regra;
  - cabeçalho `fct_caso_extrato`;
  - `cd_faixa_min`: marca `indefinido` **nunca** acende flag, e `a_confirmar` acende mas rebaixa o `cd_faixa_min`;
  - histórico só quando o `hs_linha` muda.

**Checkpoint**: funil completo por caso no Extrato.

---

## Phase 8: User Story 5 — Devolução do produto (P2)

**Objetivo**: status de devolução nos casos com dinheiro devolvido, e a fila de cobrança.

**Teste independente**: 30 casos de reembolso total conferidos contra leitura humana.

- [x] T074 [US5] Implementar `motor/regras/devolucao.py`:
  - B4 (pediu devolução) e A10 (informou devolução) viram lançamentos;
  - o rastreio da devolução é extraído pelo LLM (`fct_extracao`, `rastreio_devolucao`);
  - `cd_status_devolucao` ∈ `nao_pedida`·`pedida_sem_retorno`·`rastreio_informado`·`confirmada_plataforma`, este último vindo de "Product Returned" nas notas, quando houver.
- [x] T075 [P] [US5] Teste unitário da devolução em `tests/unit/test_devolucao.py`: reembolso total sem pedido de devolução = `nao_pedida`, e pedido + rastreio = `rastreio_informado`
- [x] T076 [US5] Implementar a lista da fila de cobrança de devolução (casos com reembolso total, restocking ou disputa e status `nao_pedida`/`pedida_sem_retorno`) como consulta em `motor/consultas/fila_devolucao.sql`. A view final vem na Phase 10

---

## Phase 9: User Story 6 — Reavaliação quando algo real muda (P2)

**Objetivo**: dois relógios. Mensagem nova reclassifica **só a mensagem nova** e refaz o caso; evento financeiro novo refaz a Ficha e o Extrato **sem chamar o Jev nas mensagens**.

**Teste independente**: mensagem nova → histórico só se algo mudou; chargeback com a conversa parada → desfecho vira disputa e retido falso.

- [x] T077 [US6] (implementado na spec 002, 02/10: etapa `dinheiro`) Implementar o relógio do dinheiro em `motor/ciclo.py`: a cada ciclo, consulta no Athena os grupos ligados a casos com `dt_ultimo_evento_utc` > marca d'água (`ctl_ciclo.dt_evento_max`); refaz Ficha, regras e Extrato desses casos. O dinheiro é D-1 (carga diária do lake)
- [x] T078 [US6] Garantir no sensor que **mensagens antigas não são reclassificadas** quando chega mensagem nova. Só a nova ganha marcas; o fechamento do caso é refeito
- [ ] T079 [US6] Teste de integração em `tests/integracao/test_reavaliacao.py`:
  - (a) mensagem nova → só ela ganha marcas; histórico do Extrato só se mudou;
  - (b) só etiqueta `spam` → muda `fl_caso_real`, e nenhuma leitura é refeita;
  - (c) evento de chargeback injetado na gold-fixture com a conversa parada → desfecho `disputa` + `fl_retido_falso`, sem chamada ao Jev.

- [x] T080 [US6] Implementar `motor reprocessar` em `motor/reprocessar.py` (FR-029, `contracts/cli.md`):
  - `--pergunta <cod> --desde <data>` reclassifica só essa pergunta, com a versão nova do catálogo, e grava o histórico só onde mudou;
  - `--casos --desde <data>` refaz regras e Extrato sem chamar a IA.
- [ ] T081 [P] [US6] Teste de integração do reprocessamento em `tests/integracao/test_reprocessar.py`: trocar a versão do B1 → só as marcas B1 mudam, e as outras perguntas ficam intactas

**Checkpoint**: US1–US6 completas.

---

## Phase 10: Certificação, backfill e views (fechamento do MVP)

**Objetivo**: certificar as perguntas, carregar os últimos 30 dias e expor as views para o dashboard de Qualidade.

- [X] T082 Leva de certificação (constituição 1.2.0, emenda de 07/10): `motor/prova/certificacao_leva.py` sorteia 50 itens da faixa alta por pergunta (25 sim + 25 não; tipo da oferta dividido entre os tipos; C5 com todos os 29 de alta) e `motor/prova/certificacao_template.html` vira o artifact "Certificação do Motor" (https://claude.ai/artifact/5X6YQJBjojbPUsRcarH66C), rótulos no banco da página (coleção `certificacao`). Motivo e submotivo entram depois da leva dos pares (spec 002, T072).
- [ ] T083 Implementar `motor certificar` em `motor/prova/certificacao.py`:
  - para cada pergunta, acurácia da faixa alta contra o `fct_gabarito`, cobertura e corte sugerido;
  - atualiza `cat_pergunta.cd_status` para `certificada` **só com ≥ 200 exemplos rotulados** da pergunta (SC-005) **e** acurácia ≥ `vl_meta_acuracia`;
  - mede e reporta o **% de "outro / motivo claro sem categoria"** por motivo nos casos reais, com alerta se passar de 10% (SC-007).
- [ ] T084 [P] Teste de regressão do gabarito em `tests/gabarito/test_regressao.py`: roda o motor nos casos rotulados e falha se alguma pergunta certificada cair abaixo da meta
- [ ] T085 Implementar `motor backfill --dias 30` em `motor/backfill.py`: processa os últimos 30 dias em lotes, idempotente, **só depois de a régua bater**
- [ ] T086 Validar a regra das 48 h com os dados de 30 dias: % de retornos em 48 h. Registrar em `research.md` e ajustar o `cat_parametro` se o Gabriel decidir
- [ ] T087 Desenhar e criar as views `vw_*` em `db/migrations/0005_views.sql` **junto com o Gabriel**, a partir do que o dashboard de Qualidade precisar. Candidatas: caso com agentes e trios (lupa), funil diário, qualidade do dado com o filtro "tudo / só alta", fila de devolução, fila do rotulador
- [ ] T088 Trocar a fonte dos dashboards (Cockpit e Qualidade em `~/.claude/cockpit-atendimento/`) para as views do `gex_atendimento`, e iniciar o canário (20 casos por semana no Rotulador, por 4 semanas, SC-011)

---

## Phase 11: Entrega em Docker (para o time de tech)

**Objetivo**: imagem que roda do zero, com deploy na VPS feito pelo time de tech.

- [ ] T089 Criar o `Dockerfile` na raiz: base python:3.12-slim, instala o projeto, `ENTRYPOINT ["python","-m","motor"]`, usuário não-root, sem segredos na imagem
- [ ] T090 [P] Criar o `docker-compose.yml` para rodar localmente igual ao servidor, com `env_file: .env`, e os serviços `saude` e `ciclo`
- [ ] T091 [P] Escrever o `README.md` de operação na raiz:
  - o que o motor faz;
  - variáveis de ambiente;
  - os comandos `docker run … saude|ciclo|backfill`;
  - agendamento sugerido (a cada hora);
  - onde olhar `ctl_ciclo`/`ctl_falha`;
  - dependências externas: Chatwoot read-only, RDS, Athena read-only e OpenRouter com ZDR.
- [ ] T092 Validar numa máquina limpa: `docker build`, depois `docker run --env-file .env <img> saude` e `… ciclo` sem ajuste manual. Entregar ao time de tech

---

## Phase 12: User Story 7 — Atribuição por ação a pessoa e trio (P3)

**Objetivo**: crédito por ação, em dois grãos (pessoa e trio), independente do papel do agente.

**Teste independente**: caso passado por três agentes. A retenção vai para o autor da última oferta antes do aceite; sumido, perdido e disputa vão para o trio.

- [ ] T093 [US7] Criar `dim_agente_trio` em `db/migrations/0006_trios.sql`: `id_agente`, `id_trio`, `cd_turno`, `dt_vigencia_ini`, `dt_vigencia_fim`. A carga vem de `catalogo/trios.yaml`, mantido pela operação
- [ ] T094 [US7] Implementar `motor/regras/atribuicao.py`:
  - oportunidade de quem escreve com oportunidade aberta, independente do papel; encaminhar sem ofertar conta como oportunidade não aproveitada;
  - retenção para o autor da **última oferta antes do aceite**;
  - sumido, perdido antes, perdido na espera e disputa → trio;
  - preenche `ponte_conversa_agente.id_trio` pela vigência na data;
  - agentes de IA segregados.
- [ ] T095 [P] [US7] Teste unitário da atribuição em `tests/unit/test_atribuicao.py`: três agentes, oferta aceita da 3ª, SAC que encaminha sem ofertar, e troca de trio no meio do período

---

## Phase 13: Polish e transversais

- [ ] T096 [P] Log estruturado sem PII em todo o `motor/` (só `id_*` e hashes), com um teste que roda um ciclo com fixture e procura `@` ou dígitos de telefone no log
- [ ] T097 [P] Alerta simples de falha: `ctl_falha` com mais de N itens ou ciclo com status ≠ ok gera um aviso (log ERROR e código de saída ≠ 0, para o agendador do time de tech)
- [ ] T098 Rodar o `quickstart.md` inteiro (cenários 1 a 7) e registrar o resultado
- [ ] T099 Marcar o `contexto-tecnico.md` como histórico e atualizar o `research.md` com as decisões tomadas durante a implementação

---

## Dependências e ordem de execução

**Entre fases**:
1. **Phase 1 (Setup)** não depende de nada.
2. **Phase 2 (Provas)** depende da Phase 1. É um **GATE**: o resultado da SC-012 pode devolver campos para a leitura por conversa. O T012 depende do Gabriel rotular.
3. **Phase 3 (Foundational)** depende da Phase 1. Pode andar em paralelo com a Phase 2 (T018–T037); só o T038 espera a Phase 2 fechar.
4. **Fases das user stories**:
   - **US1 (Phase 4)** depende das Phases 2 e 3.
   - **US2 (Phase 5)** depende da Phase 3. O T054 usa o LLM escolhido no T017.
   - **US3 (Phase 6)** depende da US2, porque o caso agrupa pelo grupo de pedido. Fecha o MVP com o agendamento local.
   - **US4 (Phase 7)** depende de US1 + US2.
   - **US5 (Phase 8)** depende da US4, que dá o desfecho.
   - **US6 (Phase 9)** depende de US2 + US4.
5. **Phase 10 (Certificação e views)** depende de US1–US6.
6. **Phase 11 (Docker)** depende da Phase 10, mas pode começar a partir do MVP para testar a imagem cedo.
7. **US7 (Phase 12)** depende da tabela de trios e da US4.

**Dentro de cada fase**: testes de regra antes da regra; migrations antes dos repositórios; etapa antes da integração.

## Paralelismo (exemplos)

```text
# Phase 3, depois do T023:
T024 fontes/chatwoot.py  |  T025 fontes/lake.py  |  T031 repositorio.py  |  T032 ciclo.py  |  T033 catalogo.py  |  T034 faixas.py

# Phase 2 + Phase 3 juntas (enquanto o Gabriel rotula para o T012):
T013 jev.py  |  T014 state.py  |  T019–T022 migrations  |  T026 pedido_destino.sql

# US1:
T039 bloco_a.yaml  |  T040 bloco_b.yaml  |  T041 bloco_c.yaml
```

## Estratégia de implementação

1. **Provar antes de construir**: Phases 1 e 2. Veredito SC-012 e LLM escolhido.
2. **MVP** (Phases 3–6):
   - US1: marcas + motivo;
   - US2: Ficha;
   - US3: casos + agendamento local de hora em hora;
   - parar e validar com o Gabriel.
3. **Funil completo** (Phases 7–9): US4, US5 e US6.
4. **Certificar e expor** (Phase 10): gabarito, backfill de 30 dias e views junto com o Gabriel.
5. **Entregar** (Phase 11): Docker para o time de tech.
6. **Depois** (Phase 12): US7, quando a operação tiver a tabela de trios.

## Pendências externas (não viram tarefa aqui)

- Victoria/Katie: pergunta à BuyGoods.
- Ingestão retroativa do `customerAgentComments`: time de Dados.
- Correções da silver, conforme a decisão (a/b) do Gabriel em `docs/achados-dados/`.
- Git: versionar depois.
