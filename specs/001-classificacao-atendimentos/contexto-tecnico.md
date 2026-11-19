# Contexto Técnico & Stack Proposta — 001 Classificação de Atendimentos

**Uso**: insumo para o `/speckit-plan`. A [spec.md](./spec.md) é o *quê* e o *porquê*; este documento guarda o *com o quê*, com o que já foi medido e decidido até 29/09/2026. Tudo aqui é **proposta** até o plan ser aprovado.

> [!warning] **Absorvido pelo plan (29/09/2026).** As decisões técnicas oficiais estão em [plan.md](./plan.md), [research.md](./research.md), [data-model.md](./data-model.md) e [contracts/](./contracts/). Este arquivo fica só como histórico e tem pontos superados: o padrão BuyGoods "A + 7" estava errado (ver research R6), e o modelo de dados preliminar foi substituído.

## 1. Arquitetura em duas casas

```
Chatwoot (Postgres, UTC)                       Data Lake GEX (AWS, UTC)
  conversations / messages / contacts            silver canônica (Iceberg)
  reporting_events / taggings                      dim_cliente · fct_transacoes · fct_eventos_pos_venda
        │                                          bronze BuyGoods (notes → autor do estorno)
        │ mensagens novas desde o último ciclo             │
        ▼                                                  ▼ job diário (incremental por dt_evento)
  ┌──────────────── MOTOR (lote diário) ─────────────┐   gold NOVA "Pedido com Destino"
  │ 1 seleciona mensagens novas + casos c/ evento $  │   (1 linha/pedido, AGNÓSTICA de plataforma,
  │ 2 identifica cliente: contato CW (email/tel) →   │    chaves de busca, estornos c/ autor,
  │   padrões de pedido por plataforma → IA extração ┼──►  disputas, destino financeiro;
  │ 3 janela de relevância → escolhe pedido(s)       │    SEM texto de conversa)
  │ 4 agrupa conversas em Casos                      │
  │ 5 SENSOR: Jev em cada mensagem nova (catálogo)   │
  │ 6 REGRAS: história do caso (oferta, rodadas,     │
  │   sumiu, já feito, desfecho $, devolução)        │
  │ 7 FECHAMENTO: Jev no caso (motivo, salvável…)    │
  │ 8 coerência + reconciliação texto×banco          │
  │ 9 grava atual + histórico (só quando muda)       │
  └──────────────────────┬───────────────────────────┘
                         ▼
        RDS MySQL · database NOVO gex_atendimento  ──►  Cockpit (quantitativo) · Qualidade · Rotulador
```

**Decisão (28/09)**: o Chatwoot **não entra no lake**. No lake nasce só a gold por pedido. A Ficha (conversa × pedido) e as leituras ficam fora, ao lado da `cw_contact_classifier`.

## 2. Fontes

### Chatwoot

- **Acesso**: PostgreSQL 16 self-hosted, banco `chatwoot`, usuário read-only, sem SSL.
- **Escopo**: filtrar sempre `account_id = 1` e mensagem real `message_type IN (0,1) AND private = false`.
- ⚠️ **Nunca** varrer a `messages` crua, que tem 12 GB. Filtrar sempre por conta + `updated_at` ou `conversation_id`.
- **Timestamps**: em UTC. O MCP desloca +3h ao serializar, então fazer a conta de tempo no SQL.
- **IA como agente**: o `sender_id` 2 (Sarah Williams) e o 161 (Copilot) não contam como humano.
- **Etiquetas de lixo**: `spam`, `duplicado`, `redirecionamento-clickbank`, `automacao-clickbank`.
- **Sinais de estado**: as mensagens de atividade dão resolvida, adiada e reaberta. Os `reporting_events` servem para reconstruir o estado diário, porque o status é sobrescrito.

### Data lake

- **Contexto**: repo `gex-infra-aws`, conta 406933028738, região us-east-1.
- **Fonte correta**: o canônico mora na **silver** (`gex_db_prod_silver`). A gold canônica antiga foi removida em 13/09. A gold atual só tem os tabelões legados `tb_gex_*`, que **não** devem ser usados.
- `dim_cliente`: PK `id_cliente = sha2(lower(trim(email)))`. Em Athena, `lower(to_hex(sha256(to_utf8(...))))`. O campo `ds_telefone` tem só dígitos.
- `fct_transacoes`: particionada por `(cd_gateway, dt_dia)`, então filtrar sempre pelas duas. O grão é o item cobrado (front, upsell, downsell, bump, renovação).
- `fct_eventos_pos_venda`: tipos `refund_total`, `refund_parcial`, `chargeback_total`, `chargeback_parcial`, `alerta_chargeback`. ⚠️ Não somar os `cancelamento` da BuyGoods.
- **Autor do estorno**: hoje só existe nas `notes` da bronze `tb_bronze_buygoods_orders_raw`. Entra no canônico com o Davi.
- **Tabelas descontinuadas**: `fct_cobrancas` e `map_produto_gateway`, que não devem ser usadas.

### Classificador existente

- **Tabela**: `instituto_experience.cw_contact_classifier`, no MySQL, do Matheus Lima.
- **Volume e cobertura**: cerca de 152 mil conversas, de 26/05/2025 a 08/09/2026, em 2 contas.
- **Colunas-chave**: 25 colunas, com ponte `cw_conversation_id` e `order_ref` preenchido em 54,8%.
- **Custo**: US$ 0,0021 por conversa.
- **Consumo**: já alimenta o dashboard de reembolso. A relação com o motor novo é o FR-027 (clarificação pendente).

## 3. Stack proposta

| Camada | Proposta | Por quê |
|---|---|---|
| **Gold "Pedido com Destino"** | Job **AWS Glue PySpark + Iceberg**, Terraform no `gex-infra-aws`, estágio novo da Step Functions `gex-canonical-daily-prod` (23h BRT). Construída a partir do canônico (`cd_gateway`), portanto **agnóstica de plataforma**. Atualização **incremental por `dt_evento_utc`**: todo evento novo de pós-venda, em pedido de qualquer idade, atualiza a linha do pedido. Não há janela fixa de 90 dias, porque disputa pode vir meses depois, até depois de um parcial | Segue a convenção do lake: boilerplate `_arg()`, sessão UTC, `print("[INFO]")`, `job.commit()`, overwrite ou MERGE conforme a regra da skill `gex-datalake` |
| **Leitura do lake pelo motor** | **Athena** (via `boto3`/`awswrangler`), com filtro de partição obrigatório | É barato e o grão por pedido já vem pronto da gold |
| **Motor** | **Python 3.12**, job em lote (`motor.py`) agendado por **cron**. Sem API no MVP | Decisão da sessão anterior: MVP simples. Migrar para Lambda, ECS ou Glue Python Shell se o volume pedir |
| **Classificação: decisão** | **Jev** (`typesafe/jev-1.13`, alias `~typesafe/jev-latest`) via **OpenRouter Decisions API** (`POST /api/alpha/decisions`), com perguntas tipadas `choice` / `noul` / `score` | Devolve probabilidade e **confiança útil**: motivo com conf ≥ 0,9 concorda 90% com a cascata; binários com conf ≥ 0,9 concordam 98–99%. É rápido e barato (300 conversas em 21 s, US$ 0,08, cerca de US$ 0,26 por mil) |
| **Extração** | LLM generativo (GPT, Gemini ou Claude, escolhido por bake-off), validado pelos padrões de código por plataforma | O Jev **não gera texto**, então não extrai e-mail, nº de pedido, rastreio de devolução nem **valor da oferta**. O LLM roda só em dois casos: conversa sem match pelo contato, e mensagens marcadas como oferta |
| **Contagem e sequência** | **Regras (SQL/Python)** sobre as marcas por mensagem | Rodadas, 1ª oferta e escalonamento deixam de ser pergunta à IA (o Jev tinha 46% em rodadas) |
| **Armazenamento da saída** | **Database novo e dedicado** no RDS MySQL (nome sugerido: `gex_atendimento`), separado do `instituto_experience`, no mesmo padrão do database que o Davi criou para o pipeline dele | Arquitetura limpa e própria do domínio. **Substitui** a `cw_contact_classifier` (decisão de 29/09) |
| **Dashboards** | Os existentes: Cockpit (quantitativo), Qualidade e Rotulador (pipeline `~/.claude/cockpit-atendimento/`) | Trocam a fonte para o database novo |
| **Segredos** | Variáveis de ambiente locais no MVP, e **AWS Secrets Manager** quando rodar em nuvem | Já houve credencial em texto plano no bucket e em transcript |
| **Testes** | `pytest` com regressão contra o **gabarito**, a prova "por mensagem × por conversa" (SC-012) e os testes de reconciliação "sem rotular" | É o plano de prova da spec |

Modelo de dados preliminar do database `gex_atendimento` (o desenho final sai no `/speckit-plan`):

| Tabela | Grão |
|---|---|
| `dim_conversa`, `dim_contato`, `dim_agente` (+ trio/turno com vigência) | Espelho mínimo do Chatwoot, sem o texto completo |
| `fct_mensagem_marca` (atual) + `hist_mensagem_marca` | Mensagem × pergunta: distribuição, confiança e versões |
| `dim_caso`, `ponte_caso_conversa` | Caso e as conversas que ele agrupa |
| `fct_ficha_pedido` | Caso × grupo de pedido: chave do match, resumo financeiro, status de devolução |
| `fct_caso_extrato` (atual) + `hist_caso_extrato` | Fechamento do caso e métricas derivadas por regra |
| `fct_episodio_silencio` | Episódio: o que ficou na mesa, cobranças, sumido/voltou |
| `cat_pergunta`, `cat_opcao`, `cat_padrao_pedido` | Catálogos versionados |
| `ctl_ciclo`, `ctl_falha` | Controle de execução, custo e falhas |

**`cw_contact_classifier`**: é substituída sem migração, porque não tem consumidor ativo. O reprocessamento do histórico no motor novo fica para depois da certificação.

### Classificação em três camadas (revisão de 29/09)

1. **Sensor (Jev, por mensagem)**:
   - O `state` leva as últimas N mensagens, a mensagem-alvo marcada, a Ficha resumida em JSON e a PII mascarada.
   - As perguntas são as do catálogo ([jev-triagem-e-catalogo.md](./jev-triagem-e-catalogo.md) §3A/B), avaliadas em paralelo numa única chamada.
   - Grava a distribuição inteira, a confiança e a distância entre a 1ª e a 2ª opção.
2. **Regras**: montam a história do caso a partir das marcas e da Ficha.
3. **Fechamento (Jev, por caso)**:
   - É uma chamada com o caso inteiro resumido.
   - Responde motivo e submotivo, era salvável, por que perdeu, checklist e satisfação (§3C).
4. **Cortes por pergunta**:
   - Três faixas: alta (certa) / média, "a confirmar" / baixa, "indefinido". Todas são gravadas, e uma amostra priorizada das incertas vai para o rotulador.
   - O corte é calibrado no gabarito, começando em 0,70–0,90.
   - Um LLM de apoio só entra se o bake-off mostrar ganho numa pergunta específica. Não é caminho padrão.
5. **Coerência**: as perguntas do Jev são independentes, então as contradições entre campos e a divergência texto × banco são tratadas por regra e viram flag.

## 4. Números de referência

| Métrica | Valor |
|---|---|
| Volume | Cerca de 600 conversas por dia (18.080 em 30 dias até 15/09) |
| Fila | 2.234 conversas abertas |
| 1ª resposta | Mediana de 9h20 |
| Cobertura da identificação de pedido | 73% por chave, 79% com extração (amostra de 300) |

Bake-off do Jev (28/09, sem ajuste), acerto contra o gabarito do Gabriel:

| Campo | Jev | Cascata atual |
|---|---|---|
| Pediu reembolso | 100% | 100% |
| Primeira | 100% | 77% |
| Já feito | 86% | 77% |
| Ofereceu | 88% | 82% |
| Desfecho | 76% | 65% |
| Motivo | 70% | 87% |
| Rodadas | 46% | 69% |

- O motivo sobe para **83% com fichas v4.1** e para **94% com confiança ≥ 0,75**.
- **Custo**: cascata LLM a cerca de US$ 2,36 por mil conversas, contra cerca de US$ 0,26 por mil do Jev.

## 5. Riscos técnicos

- ⚠️ **Credenciais expostas**: um transcript de sessão anterior contém em texto puro a chave OpenRouter (`sk-or-v1-…`) e a senha root do Postgres do Chatwoot. **Rotacionar as duas antes de começar.**
- **PII para terceiro**: OpenRouter e TypeSafe recebem o texto das conversas. É preciso mascarar e-mail e telefone no `state` e avaliar os termos de retenção de dados do provedor.
- **Jev é recém-lançado** (setembro de 2026) e a API é `alpha`, então pode mudar. Manter o LLM como caminho de apoio completo, não só para os casos de baixa confiança.
- **Autor do estorno** depende do canônico (Davi). Até lá, a gold lê a bronze BuyGoods diretamente. Nas outras plataformas, o autor fica em branco até a API expor esse dado.
- **PerfectPay** ainda não está no canônico. A Ficha dela depende dessa ingestão. Pagar.me fica fora (operação Brasil).
- **Padrões de código de pedido**: só o da BuyGoods (`A` + 7) está confirmado. Os de ClickBank, CartPanda e PerfectPay precisam de discovery.
- **O deploy em prod do lake é automático** no merge em `main` (`terraform apply -auto-approve`), então o job da gold precisa passar por dev primeiro.

## 6. Referências

- Design de regras: vault `_Sistema/Maquinário/Superpowers (specs & plans)/specs/2026-09-28 Motor v2 — Ficha do Pedido (Qualidade do Atendimento) — design.md`
- Dicionário do Chatwoot: vault `Departamentos/Tecnologia/Dados/Operação/Regras de Negócio/Dicionários de Dados/Dicionário de Dados — Chatwoot (Atendimento).md`
- Pipeline atual: `~/.claude/cockpit-atendimento/`, com o script do Jev em `arquitetura-v2/jev/jev_teste.py`
- Artifacts:
  - Arquitetura Motor v2: `https://claude.ai/artifact/2hwmjB6uHWZ3aqCXadYynG`
  - Cardápio: `https://claude.ai/artifact/FTASYf6paUK9VB6jeHmjrP`
  - Qualidade: `https://claude.ai/artifact/U8EgFvZCsjgyZo5Y7qHw6k`
  - Cockpit: `https://claude.ai/artifact/Ej4E4LHMds2pxTD2dXhhNc`
