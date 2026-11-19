# Implementation Plan: Classificação de Atendimentos (Motor v2 — Extrato do Caso)

**Branch**: `001-classificacao-atendimentos` | **Date**: 2026-09-29 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-classificacao-atendimentos/spec.md`

## Summary

O motor classifica **a cada hora** as conversas novas da GEX Corporation no Chatwoot, e todo dia reavalia os casos cujo dinheiro mudou no lake. O fluxo tem seis passos:

1. **Identifica o cliente e o grupo de pedido** no lake (Athena), usando o contato do Chatwoot e, se não der match, a extração por LLM. No MVP, isso é uma **consulta SQL** sobre a silver e o bronze. A tabela gold `met_pedido_destino` **ainda não existe**: é uma proposta, a ser criada depois pelo time de Dados.
2. **Agrupa as conversas em casos**: mesmo cliente + mesmo grupo.
3. **Classifica cada mensagem nova** com o Jev: lista fechada, probabilidade e faixa de confiança.
4. **Monta a história por regras**: trajetória de ofertas e motivos, silêncio, desfecho financeiro, devolução.
5. **Lê o caso inteiro** com o Jev (motivo principal, era salvável, por que perdeu) sempre que o caso muda. O caso fica "em andamento" até passar 48 h sem mensagem, e aí vira "encerrado".
6. **Grava o Extrato do Caso** (visão atual + histórico) no database `gex_atendimento`, lido pelos dashboards através de views.

**Antes de construir o motor**, a fase 1 prova no gabarito que a leitura por mensagem + regras vence a leitura por conversa inteira (SC-012).

## A stack em linguagem simples

Pense no motor como um **funcionário que acorda a cada hora**, lê as conversas novas, consulta o banco de vendas, anota tudo numa planilha organizada e volta a dormir.

| Peça | O que é | Para que usamos | Por que essa |
|---|---|---|---|
| **Python** | A linguagem em que o programa é escrito | Todo o motor | É a linguagem do legado e dos dados da casa; tem biblioteca pronta para tudo que precisamos |
| **Chatwoot (Postgres)** | O banco onde as conversas moram | **Só leitura**: conversas, mensagens, contatos | É a fonte. Usamos o usuário de leitura, então o motor não consegue alterar nada |
| **Athena** | Ferramenta da AWS que roda SQL em cima do data lake | Buscar pedidos, estornos e chargebacks do cliente | É a porta de entrada do lake. Paga-se por dado lido, centavos por consulta |
| **OpenRouter** | Um "shopping" de modelos de IA: uma conta e uma chave dão acesso a vários modelos | Chamar o Jev e o LLM de extração | Uma chave só, limite de gasto, e a opção de exigir que não guardem os dados (ZDR) |
| **Jev** | O classificador: recebe o texto e as perguntas e devolve probabilidades | Classificar cada mensagem e cada caso | Rápido, barato e com confiança calibrada |
| **LLM de extração** (Gemini, GPT ou Claude, a escolher num teste) | Uma IA que lê e escreve texto | Achar nº de pedido, e-mail ou valor de oferta escritos na conversa | O Jev não sabe "copiar" um dado do texto, só classificar |
| **MySQL `gex_atendimento`** | O banco novo, só nosso | Guardar o Extrato, as marcas e o histórico | Os dashboards já leem MySQL. Separado do `instituto_experience` para ficar organizado |
| **Docker** | Uma "caixa" que empacota o programa com tudo que ele precisa para rodar igual em qualquer máquina | Entregar o motor pronto para o time de tech | O time de tech só precisa rodar a caixa na VPS e agendar. Deploy e servidor são com eles. A AWS fica só como fonte de dados (lake) |
| **`.env`** | Arquivo de configuração local, fora do git | Guardar a chave do OpenRouter e as senhas dos bancos | Senha nunca fica no código. Na VPS, segue o padrão de segredos do time de tech |
| **goose** | Controle de versão da estrutura das tabelas | Criar e alterar tabelas de forma registrada | É o mesmo que o Davi usa no `leads_pipeline` |
| **pytest** | Testes automáticos | Garantir que as regras calculam certo e que o gabarito continua batendo | Toda mudança é testada antes de ir para produção |

As bibliotecas do Python (os "plugins" do programa) são:
- `psycopg`: conversa com o Postgres do Chatwoot.
- `awswrangler`: conversa com o Athena.
- `SQLAlchemy` + `PyMySQL`: conversam com o MySQL.
- `httpx`: faz as chamadas ao OpenRouter.
- `pydantic`: confere o formato dos dados.
- `typer`: cria os comandos (`motor ciclo`…).
- `PyYAML`: lê o catálogo de perguntas.

## Technical Context

**Language/Version**: Python 3.12. O job futuro da gold usa PySpark, no repo `gex-infra-aws`.

**Primary Dependencies**: `psycopg` 3, `awswrangler` + `boto3`, `SQLAlchemy` 2 + `PyMySQL`, `httpx`, `pydantic` 2, `typer`, `PyYAML`, `goose` (migrations).

**Storage**:
- RDS MySQL 8.0.40, database `gex_atendimento` (✅ criado em 29/09, `utf8mb4_unicode_ci`).
- Leitura: Postgres 16 do Chatwoot (read-only) e lake via Athena.
- No MVP, o lake é lido por consulta SQL sobre a silver e o bronze (`motor/fontes/sql/pedido_destino.sql`). Na fase 7, passa a ler a tabela `met_pedido_destino`, quando existir.

**Testing**: `pytest`, em quatro grupos:
- unit: regras, faixas, janela, casos;
- contrato: adaptador do Jev, sem PII, catálogo;
- integração: ciclo com fixtures;
- **regressão contra o gabarito**: `motor prova` e `motor certificar`.

`gitleaks` roda no pre-commit.

**Target Platform**:
- **Agora**: local, no Mac. As provas rodam à mão, e o ciclo horário roda agendado quando o MVP estiver pronto.
- **Entrega**: uma **imagem Docker** funcionando, com o comando de ciclo pronto para agendar a cada hora. Deploy, VPS, agendamento e monitoramento de servidor ficam com o time de tech (Davi).
- A AWS é usada **só para ler o lake** (Athena), com credencial somente-leitura.

**Project Type**: pipeline em lote com comandos (CLI).

**Cadência**:
- **Conversas**: a cada **1 hora**. O custo praticamente não muda com a frequência, porque se paga por mensagem nova e não por execução. O extra são as consultas ao Athena, alguns centavos por dia.
- **Dinheiro**: o lake atualiza a silver **uma vez por dia** (23h BRT). Os eventos financeiros entram no ciclo seguinte a essa carga, então o dinheiro é D-1.
- Tempo real fica para o projeto do Assistente.

**Performance Goals**:
- Cada ciclo horário em menos de 10 minutos. Numa hora típica são cerca de 50 conversas e 400 mensagens.
- Backfill dos **últimos 30 dias** (cerca de 33 mil conversas) em menos de 6 horas.

**Constraints**:
- Custo abaixo de US$ 2 por mil casos (o estimado é cerca de US$ 1,50 por dia no total).
- ZDR obrigatório.
- Nenhuma PII em claro fora do Chatwoot.
- Idempotente.

**Scale/Scope** (tamanho do problema):
- 1 conta do Chatwoot (GEX Corporation).
- Cerca de 20 **caixas de entrada** (inboxes): Customer CS, Flash Burn, Suporte SMS e as caixas por produto.
- Cerca de 33 perguntas no catálogo.
- 7 user stories. O MVP são as US1–US6.

Não há mais nenhum ponto marcado como NEEDS CLARIFICATION: todos foram resolvidos em [research.md](./research.md).

## Constitution Check

*GATE: aplicado antes da fase 0 e reaplicado depois do desenho da fase 1. Constituição v1.1.0.*

| # | Princípio | Como o plano cumpre | Status |
|---|---|---|---|
| I | Dinheiro vem do banco | A Ficha vem da `met_pedido_destino`. O Jev recebe só um `order_summary` e nenhum campo financeiro vem do texto. A reconciliação texto × banco gera flags | ✅ |
| II | Nada é descartado | O lixo é classificado (`fl_caso_real` é filtro de leitura). Há `ctl_falha` com reprocessamento automático | ✅ |
| III | Sensor + Regras | O Jev só classifica. Rodadas, trajetória, silêncio e desfecho são regras (`motor/regras/`). O LLM só **extrai** (identificador, valor), sem rotular | ✅ |
| IV | Confiança explícita e certificação | `cd_faixa` em toda marca, `cat_pergunta.cd_status`, `motor certificar`, `vw_fila_rotulador` e `vw_qualidade_dado` com o filtro "tudo / só alta" | ✅ |
| V | Rastreabilidade | `fct_caso_lancamento` (Extrato) + `hist_*` com vigência, versão do modelo e do catálogo e custo por marca, e links do Chatwoot nas views | ✅ |
| VI | Classifica e mede, nunca age | Nenhuma escrita no Chatwoot: a conexão é read-only. As filas são views, não ações | ✅ |
| VII | PII e segurança | Chaves em hash, sem texto de mensagem no `gex_atendimento`, PII mascarada no `state`, ZDR obrigatório, varredura de segredos (`gitleaks --no-git`), chave do OpenRouter rotacionada (✅). Chatwoot sem SSL: **risco aceito no MVP local**, e o túnel é reavaliado na subida para a VPS | ✅ |
| VIII | UTC por baixo | Todas as colunas `dt_*_utc`. BRT só nas views de apresentação | ✅ |
| IX | Simplicidade com erro medido | A fase 1 é a prova antes da arquitetura. Os casos seguem a regra simples, e "possível caso duplicado" é medido. O risco dos 18% foi aceito e registrado | ✅ |
| X | Agnóstico de plataforma | Tudo sobre o canônico. `cat_autor_estorno` configura o que varia por gateway | ✅ |

**Resultado**: passa. Não há violação a justificar, e a Complexity Tracking fica vazia.

Duas observações de risco, que não são violação:
- Princípio VII: a conexão sem SSL com o Chatwoot é um **risco aceito no MVP**, com o motor rodando local. O túnel SSH é obrigatório antes da fase 6. A chave do OpenRouter é rotacionada na fase 0.
- O autor do estorno é classificado pelo **domínio do e-mail** de quem executou: Gex, Logicall ou, na falta dos dois, BuyGoods. Depende das `notes` tratadas na silver.

## Project Structure

### Documentation (this feature)

```text
specs/001-classificacao-atendimentos/
├── spec.md                    # regras de negócio (/speckit-specify + 3 rodadas de revisão)
├── plan.md                    # este arquivo
├── research.md                # fase 0: decisões R1–R12 e pendências externas
├── data-model.md              # fase 1: gold + gex_atendimento + transições
├── quickstart.md              # fase 1: cenários de validação
├── contracts/
│   ├── catalogo-perguntas.md  # formato YAML do catálogo e regras de faixa
│   ├── jev-decisions.md       # request/response do Jev e mapeamento interno
│   ├── gold-met-pedido-destino.md  # contrato para o time de Dados
│   └── cli.md                 # comandos do motor
├── jev-triagem-e-catalogo.md  # apoio: catálogo v0 (conteúdo), riscos, jornada
├── contexto-tecnico.md        # apoio: ABSORVIDO por research/plan (mantido como histórico)
├── checklists/requirements.md
└── tasks.md                   # gerado pelo /speckit-tasks
```

### Source Code (repository root)

```text
motor/
├── __main__.py                # CLI (typer): ciclo, catalogo, prova, certificar, reprocessar, backfill, saude
├── config.py                  # .env (local) ou padrão de segredos da VPS; nunca lê ~/.claude.json
├── saude.py                   # checa Chatwoot, MySQL, Athena, OpenRouter
├── catalogo.py                # valida e publica catalogo/<versao>/*.yaml em cat_*
├── ciclo.py                   # orquestrador do ciclo horário (os dois relógios)
├── casos.py                   # caso provisório 1:1, reagrupamento, status 48 h, "possível duplicado"
├── fechamento.py              # bloco C no Jev
├── extrato.py                 # lançamentos + cabeçalho; hash da linha; histórico
├── reprocessar.py             # por pergunta ou por casos
├── backfill.py                # últimos 30 dias
├── fontes/
│   ├── chatwoot.py            # leitura incremental (marca d'água por message.id), filtros de escopo e lixo
│   ├── espelho.py             # dim_agente, dim_conversa, dim_mensagem, dim_contato, ponte_conversa_agente
│   ├── lake.py                # Athena por hash/código (awswrangler)
│   └── sql/
│       ├── pedido_destino.sql # MVP: a lógica da gold como consulta sobre silver + bronze
│       └── autor_estorno.sql  # notes da BuyGoods (bronze)
├── identificacao/
│   ├── normaliza.py           # e-mail → id_cliente; telefone → hs_telefone10
│   ├── match.py               # match pelo contato; ambíguo
│   ├── extracao.py            # LLM: identificadores, valor da oferta, rastreio de devolução
│   ├── janela.py              # 60 dias, citado, único do cliente, vínculo por Jev
│   ├── autor.py               # régua do autor do estorno (5 valores)
│   └── etapa.py               # monta a Ficha
├── sensor/
│   ├── jev.py                 # adaptador único (ZDR, retry, formato interno)
│   ├── state.py               # conversa até o alvo, máscara de PII, order_summary
│   ├── faixas.py              # alta / a_confirmar / indefinido
│   └── etapa.py               # marcas por mensagem, cache por hs_conteudo
├── regras/
│   ├── negociacao.py          # oportunidade, tentou reter, trajetória, rodadas, escalonamento, retido falso
│   ├── motivo.py              # trajetória de motivos
│   ├── silencio.py            # episódios, sumido/voltou, cobrança, o que ficou na mesa
│   ├── dinheiro.py            # já feito, perdido na espera, outro canal Gex, desfecho, valor retido
│   ├── devolucao.py           # status de devolução
│   ├── coerencia.py           # coerência entre campos e texto × banco
│   └── atribuicao.py          # US7
├── consultas/                 # consultas de apoio (ex.: fila de devolução)
├── persistencia/
│   ├── repositorio.py         # upserts idempotentes; hist_* só INSERT
│   └── ciclo.py               # ctl_ciclo / ctl_falha
└── prova/                     # SC-012, bake-off, impacto da silver, validação da Ficha, certificação, rotuladores
catalogo/v1/*.yaml             # fonte da verdade das perguntas e réguas
db/migrations/*.sql            # goose
scripts/checa_segredos.sh      # gitleaks --no-git
deploy/local/                  # launchd de hora em hora (MVP local)
Dockerfile · docker-compose.yml   # entrega para o time de tech
tests/{unit,contrato,integracao,gabarito}/
legado/                        # motor v1 (fora da entrega; referência e dados da prova)
docs/{backlog,achados-dados}/
```

Fora deste repositório: o job Glue `gex-canonical-met-pedido-destino` no `gex-infra-aws`, conforme [contracts/gold-met-pedido-destino.md](./contracts/gold-met-pedido-destino.md).

**Structure Decision**: um único projeto Python (pipeline batch com CLI), organizado pelas camadas da constituição: fontes → identificação → casos → sensor → regras → Extrato. No MVP, a lógica do pedido vive numa consulta SQL no Athena. O contrato da gold fica pronto para o time de Dados materializar como tabela depois, sem mudar nada no motor além da origem da consulta.

## Fases de entrega

| Fase | Entrega | Critério de saída | Depende de |
|---|---|---|---|
| **0. Fundação** | Projeto Python, pytest, varredura de segredos (`gitleaks --no-git`), `motor saude`, catálogo v1 em YAML. A chave do OpenRouter já foi rotacionada ✅. Git fica para depois | `motor saude` ok em modo local | — |
| **1. Provas (offline)** | `prova por-mensagem` (SC-012) com mini-gabarito por mensagem (cerca de 1 h do Gabriel); `prova extracao` (bake-off) | Veredito SC-012 registrado; LLM de extração escolhido | Dados do `legado/` |
| **2. Consulta do pedido** | SQL no Athena (`pedido_destino.sql`) sobre a silver e o bronze, seguindo as regras do contrato da gold | Nos casos do gabarito, o desfecho da consulta bate com a correção humana | Notes da BuyGoods (bronze já serve) |
| **3. Motor MVP** | Migrations `gex_atendimento`, US1 (sensor), US2 (Ficha), US3 (casos), Extrato, **ciclo horário local** | Quickstart, cenários 3, 4 e 6 | ✅ database criado |
| **4. Regras completas** | US4 (funil, trajetórias, silêncio), US5 (devolução), US6 (reavaliação e histórico) | Quickstart, cenários 4 e 5 | Fase 3 |
| **5. Consumo e certificação** | Views `vw_*`, dashboards trocando de fonte, Rotulador lendo `vw_fila_rotulador` e gravando `fct_gabarito`, `motor certificar`, canário, **backfill dos últimos 30 dias** | 4 semanas dentro das metas (SC-011) | Fase 4 |
| **6. Entrega em Docker** | Imagem Docker testada (roda `motor saude` e `motor ciclo` do zero numa máquina limpa), README de operação e variáveis de ambiente documentadas. Depois, **o time de tech** sobe na VPS e agenda | Imagem roda do zero, 7 dias sem falha no ambiente deles | Fase 5 |
| **7. Depois** | US7 (atribuição por trio); troca da consulta SQL pela tabela `met_pedido_destino`, quando o time de Dados criar | — | Trios e turnos; time de Dados |

## Complexity Tracking

Sem violações da constituição a justificar.
