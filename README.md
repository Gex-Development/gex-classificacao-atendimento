# Motor da Qualidade do Atendimento

Classifica as conversas do Chatwoot da GEX e mede o que dá certo em cada tipo de cliente: **motivo × abordagem × desfecho**. O fato de dinheiro vem do banco, ou seja, do data lake. A negociação vem do texto, lido pelo Jev (um modelo de decisão via OpenRouter). O resultado vai para o banco `gex_atendimento` e alimenta o dashboard de Qualidade.

O motor **só mede**. Ele não responde ao cliente, não concede nem nega reembolso, não muda atribuição e não escreve no Chatwoot.

> **Estado em 19/11/2026:** é um MVP. Fez o backfill de 30 dias num ambiente local e tem um agendamento de hora em hora para o Mac, hoje desligado. Ainda não roda em servidor. Não há Dockerfile nem CI. O que falta para produção está em [O que falta para produção](#o-que-falta-para-produção).

## Sumário

- [Como funciona](#como-funciona)
- [Estrutura do repositório](#estrutura-do-repositório)
- [Como rodar](#como-rodar)
- [Comandos](#comandos)
- [Banco `gex_atendimento`](#banco-gex_atendimento)
- [Catálogo de perguntas](#catálogo-de-perguntas)
- [Testes e lint](#testes-e-lint)
- [Regras que não se quebram](#regras-que-não-se-quebram)
- [Onde está cada decisão](#onde-está-cada-decisão)
- [O que falta para produção](#o-que-falta-para-produção)
- [Pessoas](#pessoas)

## Como funciona

Três níveis decidem, nesta ordem:

1. **A regra decide** (código): contagem, sequência, tempo, silêncio e desfecho.
2. **O banco decide** (lake): pedido, estorno, valor, autor do estorno e disputa.
3. **O texto decide** (IA): o que só a conversa diz, como motivo, oferta e aceite.

```mermaid
flowchart LR
    CW[(Chatwoot<br/>Postgres, read-only)] --> E[Etapa 1 · Espelho<br/>conversas e mensagens novas]
    LK[(Data lake<br/>Athena, silver + bronze)] --> F
    E --> F[Etapa 2 · Ficha do pedido<br/>identifica o cliente e o pedido]
    F --> C[Etapa 3 · Casos<br/>agrupa as conversas do mesmo problema]
    C --> S[Etapa 4 · Sensor<br/>Jev marca cada mensagem]
    S --> V[Etapa 5 · Valor da oferta<br/>LLM extrai o valor ofertado]
    V --> FE[Etapa 6 · Fechamento<br/>Jev lê o caso inteiro: motivo]
    FE --> EN[Etapa 7 · Encerramento<br/>por que perdeu, satisfação]
    EN --> EX[Etapa 8 · Extrato<br/>regras do funil + tudo junto]
    EX --> DB[(MySQL<br/>gex_atendimento)]
    DB --> DASH[Dashboard de Qualidade]
```

- **Ciclo horário.** Cada execução de `motor ciclo` lê as mensagens novas desde a última marca d'água e os casos que ganharam evento novo no lake. Também retoma as falhas pendentes. A ordem das etapas está em [`motor/pipeline.py`](motor/pipeline.py), e o orquestrador em [`motor/ciclo.py`](motor/ciclo.py).
- **Idempotente.** Rodar de novo não duplica nada. As tabelas `hist_*` só ganham linha quando algum campo muda.
- **Reavaliação.** Mensagem nova reabre o caso. A IA só roda de novo se o texto mudou, com cache por hash do conteúdo.
- **Identificação do pedido** ([`motor/identificacao/`](motor/identificacao/)): primeiro pelo contato (e-mail e telefone, por hash), depois pelos padrões de código de pedido de cada plataforma, e só então por extração com LLM. A janela de relevância escolhe o pedido do caso.
- **Confiança explícita.** Cada resposta do Jev vem com probabilidade e cai numa faixa: `alta`, `a_confirmar` ou `indefinido` ([`motor/sensor/faixas.py`](motor/sensor/faixas.py)).
- **Sem Chatwoot no lake.** O texto de conversa nunca vai para o lake. A ficha (conversa × pedido) e as leituras moram só no `gex_atendimento`.

### Modelos de IA

| Uso | Modelo | Onde |
|---|---|---|
| Classificação (sensor, fechamento, encerramento) | Jev `typesafe/jev-1.13`, pela Decisions API do OpenRouter | [`motor/sensor/jev.py`](motor/sensor/jev.py) |
| Extração de identificadores e de valor de oferta | LLM generativo escolhido por bake-off | [`motor/identificacao/extracao.py`](motor/identificacao/extracao.py) |

Toda chamada ao Jev exige **ZDR** (zero data retention), nega coleta de dados e proíbe fallback para outro provedor. Sem ZDR, o ciclo para com `ErroZDR` e não cai para um provedor sem essa garantia. O contrato está em [`specs/001-classificacao-atendimentos/contracts/jev-decisions.md`](specs/001-classificacao-atendimentos/contracts/jev-decisions.md).

## Estrutura do repositório

```text
motor/                  código do motor (CLI em __main__.py)
  fontes/               leitura do Chatwoot, espelho no MySQL, lake (Athena ou DuckDB local) e SQLs do lake
  identificacao/        normalização, match, extração por LLM, janela, autor do estorno e a Ficha
  sensor/               adaptador do Jev, máscara de PII, faixas de confiança, marcas por mensagem
  regras/               negociação, motivo, silêncio, dinheiro, devolução, coerência e por que perdeu
  persistencia/         conexão, upserts idempotentes e controle de ciclo (ctl_ciclo, ctl_falha)
  prova/                provas no gabarito, bake-off, certificação e rotuladores
catalogo/<versao>/      as perguntas, as opções e as réguas em YAML (fonte da verdade)
db/migrations/          migrations do gex_atendimento (goose)
specs/                  especificação, plano, modelo de dados, contratos e tarefas (Spec Kit)
docs/                   achados de dados, backlog, consultas SQL de apoio, diagnósticos e revisão caso a caso
scripts/                geração de catálogo, recortes e backfill local, medições e relatórios
deploy/local/           agendamento de hora em hora no Mac (launchd), só para o MVP
deploy/local-backfill/  Chatwoot e MySQL em Docker + lake em parquet, para backfill sem tocar a produção
tests/                  unit/ e contrato/ (pytest)
.specify/               Spec Kit: constituição do projeto, templates e scripts
.claude/skills/         skills do Spec Kit para quem usa Claude Code
```

A pasta `legado/` (motor v1, logs e dados da prova) **não está no Git**: tem dado de conversa e fica só na máquina do Gabriel.

## Como rodar

### Pré-requisitos

- Python 3.12 e [uv](https://docs.astral.sh/uv/).
- Acesso de leitura ao Postgres do Chatwoot. Usuário read-only, servidor sem SSL.
- Acesso ao MySQL com o database `gex_atendimento`.
- Perfil AWS com leitura no Athena (conta do lake, `us-east-1`) e um bucket de resultados.
- Chave do OpenRouter com ZDR ligado na conta.
- [goose](https://github.com/pressly/goose) para as migrations.

### Instalar e configurar

```bash
uv sync
```

```bash
cp .env.example .env
```

Preencha o `.env`. Ele nunca vai para o Git.

| Variável | O que é |
|---|---|
| `OPENROUTER_API_KEY` | chave do OpenRouter (Jev e LLM de extração) |
| `CHATWOOT_DSN` | Postgres do Chatwoot, usuário read-only, `sslmode=disable` |
| `GEX_ATENDIMENTO_DSN` | MySQL do motor, formato SQLAlchemy (`mysql+pymysql://...`), senha URL-encoded |
| `AWS_PROFILE`, `AWS_REGION` | credencial do Athena |
| `ATHENA_OUTPUT`, `ATHENA_WORKGROUP` | bucket de resultados e workgroup do Athena |
| `LAKE_MODO` | `athena` (padrão) ou `duckdb` (lake local em parquet) |
| `LAKE_LOCAL_DIR` | pasta do parquet quando `LAKE_MODO=duckdb` |
| `PARALELO_IA` | chamadas simultâneas à IA; `0` usa o padrão de cada etapa |
| `CHATWOOT_DSN_PROD`, `GEX_ATENDIMENTO_DSN_PROD` | só para os scripts de recorte do backfill local |

A configuração é lida em [`motor/config.py`](motor/config.py). Escopo fixo no código: conta 1 do Chatwoot, caixa "Atendimento | Brasil" fora e os bots (ids 2 e 161) não contam como agente humano.

### Primeira execução

```bash
uv run motor saude
```

O `saude` checa Chatwoot, MySQL, Athena e OpenRouter com ZDR, sem escrever nada. Depois, aplique as migrations (ver [Banco](#banco-gex_atendimento)) e publique o catálogo:

```bash
uv run motor catalogo validar v3.4
```

```bash
uv run motor catalogo publicar v3.4
```

```bash
uv run motor ciclo
```

Para processar até um instante fixo, use `uv run motor ciclo --ate 2026-09-16T23:59Z`. O ciclo termina com código 0, ou 2 se houve falha parcial. Cada execução grava uma linha em `ctl_ciclo` e as falhas em `ctl_falha`.

### Backfill local

Para reprocessar muitos dias sem latência e sem escrever na produção, use o ambiente de [`deploy/local-backfill/`](deploy/local-backfill/README.md). Ele sobe Chatwoot e MySQL em Docker e o lake em parquet com DuckDB. Os scripts de backfill só rodam com o `.env` apontando para os bancos locais. Esse ambiente tem PII: apague os volumes ao terminar.

## Comandos

Ponto de entrada único: `uv run motor <comando>` (ou `python -m motor <comando>`).

| Comando | O que faz | Chama IA? |
|---|---|---|
| `saude` | checa as conexões, sem escrever | não |
| `ciclo [--ate AAAA-MM-DDTHH:MMZ]` | o ciclo horário completo | sim |
| `catalogo validar <versao>` | valida os YAML do catálogo | não |
| `catalogo publicar <versao>` | valida e carrega nas tabelas `cat_*` | não |
| `reprocessar --pergunta <cod> --desde <data>` | reclassifica uma pergunta num período | sim |
| `reprocessar --casos --desde <data>` | refaz regras e Extrato | não |
| `reprocessa-002 [--etapa 3\|4\|5] [--limite K]` | reprocessamento da spec 002, só no backfill local e retomável | sim, parcial |
| `prova extracao --modelos a,b,c` | bake-off do LLM de extração | sim |
| `prova pergunta [--casos-por-estrato N]` | compara versões de uma pergunta no gabarito | sim |
| `gabarito importar-rotulador [--com-ia]` | carrega os rótulos humanos em `fct_gabarito` | não |
| `calibrar --pergunta <cod> [--meta 0.9] [--aplicar]` | acerto por faixa e corte sugerido | não |
| `custo --dia AAAA-MM-DD` | custo por etapa e por mil casos | não |
| `certificar`, `backfill`, `prova por-mensagem` | **ainda não implementados**: saem com código 2 | — |

O contrato completo está em [`specs/001-classificacao-atendimentos/contracts/cli.md`](specs/001-classificacao-atendimentos/contracts/cli.md) e [`specs/002-correcoes-pos-backfill/contracts/cli.md`](specs/002-correcoes-pos-backfill/contracts/cli.md).

## Banco `gex_atendimento`

MySQL 8, database próprio, separado do `instituto_experience`. As 26 migrations estão em [`db/migrations/`](db/migrations/), no formato do goose. Como montar o DSN do goose a partir do `.env` sem digitar a senha: [`db/README.md`](db/README.md).

| Prefixo | O que guarda |
|---|---|
| `dim_*` | espelho do Chatwoot (agente, conversa, mensagem, contato) e cliente |
| `fct_*` | ficha do pedido, caso, extrato, marcas e gabarito |
| `hist_*` | histórico; só recebe INSERT |
| `cat_*` | catálogo publicado (perguntas, opções, parâmetros) |
| `ctl_*` | controle de ciclo, falhas, custo por etapa e reprocessos |
| `vw_*` | views de leitura (ex.: `vw_caso_real`) |

Convenções: tudo em UTC (`*_utc`), dinheiro em `DECIMAL(12,2)` e nenhuma coluna com e-mail, telefone ou texto de mensagem. O modelo completo está em [`specs/001-classificacao-atendimentos/data-model.md`](specs/001-classificacao-atendimentos/data-model.md).

## Catálogo de perguntas

Cada versão em [`catalogo/`](catalogo/) tem um `manifesto.yaml` (o que mudou e o que está pendente), a taxonomia de motivos e três blocos de perguntas: **A** (cliente), **B** (agente) e **C** (fechamento). Toda pergunta tem opções fechadas e mutuamente exclusivas, sempre com "outro/indefinido".

- A versão mais nova é a **v3.4** (01/10/2026). Em 01/10, a produção ainda estava no catálogo **v2**.
- As versões são geradas pelos scripts `scripts/gera_catalogo_v*.py`. Edite pelo script da versão nova, não à mão na anterior.
- Trocar de modelo ou mudar uma pergunta exige nova certificação no gabarito.

O formato do YAML está em [`specs/001-classificacao-atendimentos/contracts/catalogo-perguntas.md`](specs/001-classificacao-atendimentos/contracts/catalogo-perguntas.md).

## Testes e lint

```bash
uv run pytest
```

Em 19/11/2026: **294 passaram, 2 pulados**. Os testes de contrato ([`tests/contrato/`](tests/contrato/)) checam o adaptador do Jev (ZDR em toda chamada) e a ausência de PII.

```bash
uv run ruff check . --extend-exclude legado
```

Em 19/11/2026, o lint acusa **1.058 avisos**, quase todos linha longa (`E501`, 1.038). Ainda não foi limpo.

```bash
./scripts/checa_segredos.sh
```

Roda o gitleaks no que vai para o repositório (precisa de `brew install gitleaks`).

## Regras que não se quebram

A constituição do projeto está em [`.specify/memory/constitution.md`](.specify/memory/constitution.md) e prevalece sobre preferência de implementação. Os pontos que mais pegam quem chega:

1. **Dinheiro vem do banco, negociação vem do texto.** O texto nunca decide fato financeiro. Sem pedido identificado, os campos de dinheiro gravam "pedido não identificado"; não se estima.
2. **Nada é descartado.** Spam, duplicado e sem pedido também são gravados. O filtro é aplicado na leitura, nunca na gravação. Falha é registrada e reprocessada.
3. **A IA classifica, as regras montam a história.** Não peça ao modelo para contar ou reconstruir sequência que regra consegue derivar. A IA não gera texto livre como rótulo.
4. **Classifica e mede, nunca age.**
5. **PII.** Texto de conversa não vai para o lake. E-mail e telefone são mascarados antes de ir para o modelo de classificação; a única exceção é a extração de identificadores. Log só com `id_*` e hash. Credencial só em variável de ambiente; credencial exposta é rotacionada na hora.
6. **UTC por baixo, BRT só na tela.**
7. **Agnóstico de plataforma.** Nada de código específico por gateway: o que varia por plataforma fica em catálogo.
8. **Prova antes de arquitetura.** Mudança estrutural só entra depois de vencer a alternativa no gabarito.

## Onde está cada decisão

| Pergunta | Onde |
|---|---|
| O que o motor precisa fazer e por quê | [`specs/001-classificacao-atendimentos/spec.md`](specs/001-classificacao-atendimentos/spec.md) |
| Stack, desenho e fases | [`specs/001-classificacao-atendimentos/plan.md`](specs/001-classificacao-atendimentos/plan.md) e [`research.md`](specs/001-classificacao-atendimentos/research.md) |
| Correções depois do backfill de 30 dias | [`specs/002-correcoes-pos-backfill/`](specs/002-correcoes-pos-backfill/) |
| O que falta implementar | `tasks.md` de cada spec (na 001, 87 feitas e 23 abertas em 19/11) |
| O que a gold "Pedido com Destino" precisa entregar ao motor | [`specs/001-classificacao-atendimentos/contracts/gold-met-pedido-destino.md`](specs/001-classificacao-atendimentos/contracts/gold-met-pedido-destino.md) |
| Achados nos dados (autor do estorno na BuyGoods, silver, RDS) | [`docs/achados-dados/`](docs/achados-dados/) |
| Erros achados na revisão caso a caso e as correções | [`docs/revisao-casos/casos.md`](docs/revisao-casos/casos.md) e [`docs/validacao/pendencias.md`](docs/validacao/pendencias.md) |
| Ideias para depois (copiloto, desempenho, certificação) | [`docs/backlog/`](docs/backlog/) |
| Consultas para investigar um caso | [`docs/consultas/`](docs/consultas/) |

O fluxo de desenvolvimento do projeto é o Spec Kit: `specify` → `clarify` → `plan` → `tasks` → `implement`. A regra de negócio mora na `spec.md`; o desenho técnico, no `plan.md`.

## O que falta para produção

Do `tasks.md` da spec 001 e do que se viu ao preparar este repositório:

- **Rodar em servidor.** Criar o `Dockerfile` (python 3.12 slim, usuário não-root, sem segredo na imagem) e o `docker-compose.yml`, e trocar o launchd do Mac pelo agendador da VPS (T089, T090, T092).
- **Segredos** num gerenciador, não em `.env` (constituição, princípio VII).
- **Caso parado nunca encerra.** O Extrato só é refeito para caso com mensagem nova, então um caso parado não vira `encerrado`. Falta a varredura dos casos parados há 48 h ou mais, e o limite de 48 h está fixo no código (pendência 4 em `docs/validacao/pendencias.md`).
- **Comandos pendentes:** `certificar`, `backfill` e `prova por-mensagem` (T083, T085).
- **Testes de integração** do ciclo, da reavaliação e do reprocessamento (T050, T079, T081), e a regressão do gabarito (T084).
- **Log sem PII em todo o motor**, com teste (T096), e **alerta de falha** para o agendador (T097).
- **Views do dashboard** e troca da fonte do dashboard de Qualidade para o `gex_atendimento` (T087, T088).
- **Atribuição por trio** (US7: T093 a T095).
- **CI** com pytest, ruff e gitleaks, e a limpeza dos avisos de lint.

## Pessoas

- **Gabriel Gomes:** dono do projeto. Decide a régua, o catálogo e as emendas da constituição.
- **Davi (Dados):** lake, gold "Pedido com Destino", autor do estorno no canônico e o banco `gex_atendimento`.
