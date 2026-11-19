# Data Model: 001 Classificação de Atendimentos

**Fase 1 do `/speckit-plan`** · 2026-09-29

São duas casas:
- **Lake**: guarda só o pedido (§1).
- **`gex_atendimento`**: guarda conversa, caso, marcas e Extrato (§2).

Convenções:
- Tudo em UTC.
- Colunas em português, com prefixos `id_ cd_ nm_ ds_ vl_ qt_ pc_ dt_ fl_ hs_`. O prefixo `hs_` é para hash.
- **Nenhum texto de conversa e nenhum e-mail ou telefone em claro** fora do Chatwoot.

---

## 1. Lake: pedido com destino (consulta SQL no MVP)

**No MVP isto é uma consulta SQL no Athena** (`motor/fontes/sql/pedido_destino.sql`), não uma tabela. O formato abaixo é o que a consulta devolve, e é também o que a gold `met_pedido_destino` terá quando o time de Dados criá-la ([contrato](./contracts/gold-met-pedido-destino.md)).

**Regra de fidelidade (Gabriel, 29/09)**: a consulta segue **a silver como ela é**. O motor não corrige dado do lake por conta própria. Quando algo parecer errado, o problema é registrado em `docs/achados-dados/`. O Gabriel decide se a consulta aplica um ajuste provisório, e o time de Dados corrige na origem.

Uma linha por **grupo de pedido**.

### Os três "ids" de pedido: qual é qual

Exemplo ilustrativo (ids inventados): uma compra de funil na BuyGoods com 3 itens.

| Item | `id_transacao_gateway` (1 por linha de venda) | `id_grupo_pedido` (1 por compra de funil) | O que o cliente vê e cita |
|---|---|---|---|
| Front (Memocept 6 frascos) | `A2KZ8KVI` | `A2KZ8KVI` | `A2KZ8KVI` |
| Upsell 1 | `A2KZ8KVJ` | `A2KZ8KVI` | `A2KZ8KVJ` (no e-mail de confirmação do upsell) |
| Renovação | `A2KZ8KVI-B001` | `A2KZ8KVI` | `A2KZ8KVI` |

- **`id_transacao_gateway`**: o id de **cada linha** cobrada. Existe na silver.
- **`id_grupo_pedido`**: a **compra inteira** (front + upsells + renovações). É a unidade do nosso caso. Existe na silver.
- **`ids_pedido_citavel`**: **não é um id novo**. É a **lista** de códigos do grupo que o cliente pode escrever na conversa, **já sem sufixo** (`-B001`, `-L001`). Serve só para achar o grupo quando o cliente cita qualquer um deles: `A2KZ8KVJ` → grupo `A2KZ8KVI`. No exemplo, `ids_pedido_citavel = [A2KZ8KVI, A2KZ8KVJ]`.
  - Na CartPanda o cliente vê outro número (`#301372`), que fica para depois.

### Colunas

| Coluna | Tipo | O que é |
|---|---|---|
| `cd_gateway` | string | PK 1/2 |
| `id_grupo_pedido` | string | PK 2/2 (ver acima) |
| `id_cliente` | string | sha256(lower(trim(email))), igual à `dim_cliente`. Chave de busca |
| `hs_telefone10` | string | sha256 dos últimos 10 dígitos do telefone. Chave de busca |
| `ids_pedido_citavel` | array<string> | Ver acima |
| `id_produto_casa` / `nm_produto_casa` | string | Produto do front |
| `dt_compra_utc` | timestamp | Data do front |
| `qt_itens` | int | Linhas do grupo |
| `vl_em_jogo_usd` | decimal(12,2) | Σ `vl_coletado_usd` das linhas do grupo (silver) |
| `vl_estornado_usd` | decimal(12,2) | Σ `vl_evento_usd` dos eventos das linhas do grupo, **sem imposto**, como está na silver |
| `vl_estornado_iva_usd` | decimal(12,2) | Imposto devolvido = Σ `vl_evento_iva_usd` (0 quando a silver não traz) |
| `vl_estornado_total_usd` | decimal(12,2) | Estornado **com imposto** = sem imposto + imposto. Mesma base do `vl_em_jogo_usd`, que vem com imposto |
| `pc_estornado` | decimal(6,4) | % **devolvido ao cliente** = `vl_estornado_total_usd / vl_em_jogo_usd` |
| `vl_retido_usd` | decimal(12,2) | O que **ficou com a Gex** = `vl_em_jogo_usd − vl_estornado_total_usd` |
| `cd_desfecho_financeiro` | string | `sem_estorno` · `estorno_parcial` · `estorno_com_restocking` (80% ± 1) · `estorno_total` · `disputa` (nomes da 002, FR-010b; antes `retido_integral` · `retido_parcial` · `restocking` · `reembolso_total`) |
| `fl_disputa` | boolean | Algum chargeback ou alerta |
| `eventos` | array<struct> | A lista de eventos de dinheiro do grupo, em ordem (ver abaixo) |
| `dt_ultimo_evento_utc` | timestamp | Data do **evento de dinheiro mais recente** do grupo. É o que o motor usa para saber que o caso mudou: se essa data é mais nova do que a última vez que o motor olhou, o caso é refeito |
| `dt_atualizacao_utc` | timestamp | Quando **esta linha foi recalculada no lake**. Na consulta do MVP, é a data da última carga da silver. É controle técnico, e o motor não usa para regra |

### `eventos`: cada item da lista

| Campo | O que é | Exemplo |
|---|---|---|
| `cd_tipo_evento` | Tipo, **como está na silver** | `refund_parcial`, `refund_total`, `alerta_chargeback`, `chargeback_total` |
| `dt_evento_utc` | Quando o dinheiro saiu | `2026-10-03 14:04:22` |
| `vl_usd` | Quanto saiu **neste evento** | `46.95` |
| `pc_estornado_evento` | % do grupo que **este evento devolveu** (não é o retido) | `0.30` = este evento devolveu 30% do grupo |
| `pc_estornado_acumulado` | % do grupo devolvido **até este evento, inclusive** | `0.30`, e depois `1.00` se vier um chargeback do resto |
| `cd_autor_estorno` | Quem executou, em lista fechada (tabela abaixo) | `gex` |
| `ds_autor` | **E-mail do agente**, vindo de `customerAgentComments.email` na API BuyGoods: `@institutoexperience` (Gex), `@logicall.io` (Logicall), `@agentmail.org` (BuyGoods/HelpGrid). Sem agente humano: o texto da nota ("System", "Customer Victoria") | `agente.exemplo@institutoexperience.com.br`, `Hera Balderas`, `Logicall`, `Customer Victoria` |

Exemplo de um grupo de US$ 156,50:

```
[{cd_tipo_evento: refund_parcial,   dt: 2026-10-03, vl_usd: 46.95,  pc_estornado_evento: 0.30, pc_estornado_acumulado: 0.30, cd_autor_estorno: gex,     ds_autor: agente.exemplo@institutoexperience.com.br},
 {cd_tipo_evento: chargeback_total, dt: 2026-11-20, vl_usd: 109.55, pc_estornado_evento: 0.70, pc_estornado_acumulado: 1.00, cd_autor_estorno: disputa, ds_autor: System}]
```

### `cd_autor_estorno`: valores (lista fechada, 5 valores)

A régua detalhada está em [docs/achados-dados/2026-09-29-autor-estorno-buygoods.md](../../docs/achados-dados/2026-09-29-autor-estorno-buygoods.md).

| Valor | O que entra | % dos pedidos (BuyGoods, jun–set/2026) |
|---|---|---:|
| `gex` | Agente Gex | 3,4%* |
| `logicall` | Call center, inclusive "Martin" (conta compartilhada da Logicall) | ~9% |
| `buygoods` | **Tudo da plataforma**: agente BuyGoods/HelpGrid, Save the Sale, Agent lookup, Product Returned, Customer Victoria/Katie, sistema e nota sem autor | ~48% |
| `self_service` | O próprio cliente ("Self-service lookup") | 19,0% |
| `disputa` | Chargeback e alerta de chargeback | 21,2% |

**Decisão (Gabriel, 29/09)**: começar simples. Quando soubermos o que é Victoria/Katie e os "sem autor", o `buygoods` é aberto em categorias mais específicas.

\* % medido pela régua de nome sobre as `notes`. Refazer com o e-mail do `customerAgentComments` quando o campo estiver no lake.

**Fonte do autor (BuyGoods)**:
- **MVP**: regras de texto sobre as `notes`, com o nome da nota cruzado com os usuários do Chatwoot para obter o e-mail Gex, mais uma tabela manual de ex-agentes.
- **Depois da ingestão retroativa** do `customerAgentComments` no lake: o `email` desse campo vira a fonte principal, e as `notes` passam a ser o complemento.

ClickBank e CartPanda: `sem_informacao`, até as fontes exporem o autor.

---

## 2. Database `gex_atendimento` (MySQL 8, goose)

### 2.1 Espelho mínimo do Chatwoot (dimensões)

**`dim_conversa`**: 1 linha por conversa do escopo.
- `id_conversa` (PK, `conversations.id`)
- `id_contato`
- `id_caixa`, `nm_caixa`, `cd_canal` (`email` · `sms`)
- `dt_criacao_utc`
- `cd_status` (`open` · `resolved` · `pending` · `snoozed`)
- `fl_caso_real`: falso se tiver etiqueta de lixo; é recalculado quando a etiqueta muda
- `ds_etiquetas` (json)
- `dt_atualizacao_utc`

**`dim_contato`**: 1 linha por contato do Chatwoot.
- `id_contato` (PK)
- `id_cliente`: hash do e-mail do cadastro; nulo se não tiver e-mail
- `hs_telefone10`
- `fl_tem_email`, `fl_tem_telefone`

Não guarda e-mail nem telefone em claro.

**`dim_agente`**
- `id_agente` (PK, `users.id` do Chatwoot)
- `nm_agente`: sem o sufixo de time
- `ds_email`: e-mail interno do agente (`@institutoexperience`). Não é PII de cliente
- `cd_time`: RET, SAC, SMS, BKO, 48H, LD, tirado do sufixo do nome no Chatwoot ("Agente Exemplo - BKO")
- `fl_humano`: falso para os bots 2 e 161

**`dim_agente_trio`** (US7, P3): a qual trio o agente pertence **em cada período**.
- `id_agente`, `id_trio`, `cd_turno`, `dt_vigencia_ini`, `dt_vigencia_fim`
- **De onde vem**: o Chatwoot não tem trio. É uma tabela mantida pela operação (Tatiana/líderes), carregada por planilha ou YAML.
- **Por que vigência**: um agente muda de trio ou de turno com o tempo. A mensagem de 01/10 vale para o trio em que o agente estava em 01/10, não para o trio de hoje. Com isso, o histórico não muda quando alguém troca de trio.

**`ponte_conversa_agente`**: **quais agentes trabalharam em cada conversa**. É derivada das mensagens, então não precisa de IA.
- `id_conversa`, `id_agente` (PK)
- `qt_mensagens`, `dt_primeira_msg_utc`, `dt_ultima_msg_utc`
- `id_trio`: o trio vigente na primeira mensagem do agente (US7)
- `fl_fez_oferta`: o agente fez alguma oferta nesta conversa
- `fl_ultima_oferta_antes_aceite`: para o crédito da retenção

Ela alimenta a **lupa** do dashboard: no drill de uma conversa ou caso, aparece "3 agentes trabalharam aqui: Ana (RET, 4 msgs, fez a oferta), Bruno (SAC, 1 msg), Carla (RET, 2 msgs); trio X". A view `vw_caso` traz a lista agregada.

**`dim_mensagem`**
- `id_mensagem` (PK)
- `id_conversa`
- `cd_autor` (`cliente` · `agente`)
- `id_agente`
- `dt_envio_utc`
- `nr_ordem`: posição na conversa
- `hs_conteudo`: uma **"impressão digital"** do texto da mensagem (sha256), **não o texto**. Duas mensagens com o mesmo texto (ex.: a mesma resposta pronta) têm a mesma impressão, e o motor reaproveita a classificação sem chamar o Jev de novo. O texto fica só no Chatwoot.
- `qt_caracteres`

### 2.2 Sensor: marcas por mensagem

**`fct_mensagem_marca`** (visão atual)
- **PK**: `(id_mensagem, cd_pergunta)`
- **Resposta**:
  - `cd_tipo` (`choice` · `noul` · `score`)
  - `ds_resposta`: opção escolhida, `sim`/`nao` ou nível
  - `vl_prob_sim`: só para `noul`
  - `vl_confianca`
  - `vl_margem`: distância entre a 1ª e a 2ª opção
  - `js_probabilidades`: distribuição completa
- **`cd_faixa`**: `alta` · `a_confirmar` · `indefinido`, pelos cortes da pergunta
- **Versões e custo**: `cd_versao_catalogo`, `cd_versao_modelo`, `id_leitura`, `vl_custo_usd`, `dt_leitura_utc`
- **`hs_linha`**: hash dos campos de resposta, para detectar mudança

**`hist_mensagem_marca`**: as mesmas colunas, mais `dt_vigencia_ini` e `dt_vigencia_fim`. Só ganha linha quando `hs_linha` muda.

**`fct_extracao`**: saídas do LLM de extração.
- **PK**: `(id_mensagem ou id_conversa, cd_tipo)`
- `cd_tipo`: `identificador` · `valor_oferta` · `rastreio_devolucao`
- **Resultado**:
  - `js_resultado`: sem PII em claro; identificadores são gravados como hash, e o valor como `{vl, cd_unidade}`
  - `fl_confirmado_lake`: o identificador extraído foi encontrado no lake
- **Controle**: `cd_modelo`, `vl_custo_usd`, `dt_leitura_utc`

### 2.3 Caso e Ficha

**`dim_caso`**
- **Chave e cliente**: `id_caso` (PK, surrogate), `id_cliente` (nulo sem match)
- **Composição**: `cd_origem` (`pedido` · `conversa_sem_pedido`), `id_conversa_ancora`
- **Agrupamento** (30/09/2026): com pedido, mesmo cliente + mesmo grupo; sem pedido, a mesma pessoa (contatos ligados por hash de e-mail/telefone ou pelo mesmo cliente do lake) com até `janela_contato_dias` (30) entre um caso e o seguinte. `fct_ficha_pedido.cd_chave_match` ganha `outra_conversa` (migration 0008).
- **Status**: `cd_status_caso` ∈ `em_andamento` · `encerrado`. Encerrado = 48 h sem mensagem (`cat_parametro.caso_encerrado_horas`). Mensagem nova reabre o caso (FR-023a)
- **Datas**:
  - `dt_primeira_msg_cliente_utc`: ponto zero das regras de tempo
  - `dt_abertura_utc`, `dt_atualizacao_utc`

**`ponte_caso_conversa`**
- `(id_caso, id_conversa)` (PK)
- `dt_vinculo_utc`

**`fct_ficha_pedido`**: caso × grupo de pedido.
- **PK**: `(id_caso, cd_gateway, id_grupo_pedido)`
- **Como o pedido foi achado**:
  - `cd_chave_match`: `contato_email` · `contato_telefone` · `extracao_pedido` · `extracao_email` · `extracao_telefone`
  - `cd_regra_janela`: `citado` · `unico_do_cliente` · `na_janela_confirmado` · `caixa_padrao`
  - `vl_prob_vinculo`: a P(sim) do Jev na regra (d)
  - `fl_fora_garantia`
- **Snapshot da gold**:
  - valores: `vl_em_jogo_usd`, `vl_estornado_usd`, `pc_estornado`, `vl_retido_usd`
  - desfecho: `cd_desfecho_financeiro`, `fl_disputa`, `js_eventos`
  - datas: `dt_ultimo_evento_utc`, `dt_snapshot_utc`
- **Regras**:
  - `fl_ja_feito_antes`: estorno total de todas as linhas antes da 1ª mensagem do cliente, por autor fora da Gex (`buygoods`, `self_service`, `disputa`)
  - `cd_outro_canal_gex`: `ja_tratado` (Logicall antes da 1ª mensagem) · `migrou_na_espera` (Logicall entre a 1ª mensagem e a nossa 1ª resposta) · nulo
  - `fl_perdido_na_espera`
  - `cd_status_devolucao`: `nao_pedida` · `pedida_sem_retorno` · `rastreio_informado` · `confirmada_plataforma`

A identificação pode falhar. Nesse caso, `dim_caso.id_cliente` fica nulo e o `cd_motivo_sem_pedido` fica em `fct_caso_extrato`: `sem_chave` · `ambiguo` · `sem_grupo_na_janela`.

### 2.4 Extrato do Caso

**`fct_caso_lancamento`**: o "extrato bancário", com 1 linha por lançamento e ordem cronológica.
- **Chave**: `id_caso`, `nr_seq`, `dt_lancamento_utc`
- **Tipo e conteúdo**:
  - `cd_tipo_lancamento`: `fala_cliente` · `fala_agente` · `evento_banco` · `evento_regra`
  - `cd_evento`: ex. `pediu_reembolso`, `oferta`, `aceitou`, `recusou`, `estorno`, `chargeback`, `sumido`, `voltou`, `cobranca`, `pediu_devolucao`, `informou_devolucao`
- **Detalhe**:
  - `ds_detalhe` (json): ex. `{tipo_oferta:"parcial", pc:0.10, faixa:"10-19"}` ou `{pc_estornado:0.30, autor:"agente"}`
- **Referências**: `id_mensagem` (quando é fala), `id_agente`, `cd_faixa` (confiança da marca que gerou o lançamento)

**`fct_caso_extrato`**: cabeçalho, com a visão atual por caso.
- **Chave**: `id_caso` (PK)
- **Funil**:
  - `fl_pediu_reembolso`, `fl_teve_oportunidade`, `fl_tentou_reter`
  - `qt_min_ate_1a_oferta`, `qt_msgs_ate_1a_oferta`, `qt_rodadas`, `fl_escalonou`
  - `js_trajetoria_ofertas`: `[{seq, tipo, pc, faixa, id_agente, dt}]`
  - `cd_oferta_aceita`, `fl_aceite_confirmado_banco` (v3, 30/09: 1 = estorno equivalente na Ficha; 0 = 72 h sem estorno, flag `aceite_nao_cumprido`; NULL = não se aplica ou pendente), `cd_estagio_final`
- **Motivo**:
  - `cd_motivo_entrada`, `js_trajetoria_motivos`
  - `cd_motivo_principal`, `cd_submotivo`
  - `fl_trocou_motivo_pos_oferta`, `fl_motivo_real_diferente`
- **Fechamento**:
  - `fl_era_salvavel`, `cd_por_que_perdeu`
  - `vl_irritacao_entrada`, `vl_irritacao_saida` (0–10: Σ P(nível) × nível ÷ 4 × 10 da A4 na 1ª e na última mensagem do cliente; spec 002), `vl_satisfacao_fim`
- **Silêncio**: `cd_estado_silencio` (`ativo` · `sumido` · `voltou`), `qt_cobrancas`
- **Dinheiro**:
  - `cd_desfecho_caso`: o do grupo principal, que é o de maior valor
  - `vl_em_jogo_usd`, `vl_retido_usd`
  - `fl_ja_feito_antes`, `fl_perdido_na_espera`, `cd_outro_canal_gex`, `fl_retido_falso`
- **Devolução**: `cd_status_devolucao`
- **Qualidade**:
  - `js_flags`: incoerências entre campos e divergências texto × banco
  - `cd_faixa_min`: a pior faixa entre as marcas usadas no caso
- **Versões e controle**: `cd_versao_catalogo`, `cd_versao_regras`, `hs_linha`, `dt_atualizacao_utc`

**`hist_caso_extrato`**: as mesmas colunas com vigência (`dt_vigencia_ini`/`fim`). Só ganha linha quando `hs_linha` muda.

**`fct_episodio_silencio`**
- `id_caso`, `nr_episodio`
- `id_mensagem_agente`: a última mensagem nossa
- `cd_na_mesa` (`oferta` · `pergunta_dado` · `encerramento` · `informacao`)
- `dt_inicio_utc`, `qt_cobrancas`, `qt_min_ate_1a_cobranca`
- `cd_estado` (`ativo` · `sumido` · `voltou`), `dt_retorno_utc`, `qt_horas_retorno`

### 2.5 Catálogos (versionados)

**`cat_pergunta`**
- `cd_pergunta` + `cd_versao` (PK)
- `cd_bloco` (`A_cliente` · `B_agente` · `C_fechamento`), `cd_tipo`
- `ds_instrucao`
- `vl_corte_alto`, `vl_corte_baixo`
- `cd_status` (`em_certificacao` · `certificada`), `vl_meta_acuracia`
- `dt_publicacao`

**`cat_opcao`**
- `(cd_pergunta, cd_versao, cd_opcao)` (PK)
- `ds_criterio`, `ds_exemplos_fronteira`, `cd_pai` (submotivo → motivo)

**`cat_autor_estorno`**
- A régua do autor do estorno como tabela, em vez de código. Cada linha é "se o texto ou autor da nota contém X → categoria Y", mais o de-para manual de nomes de ex-agentes e erros de digitação.
- Exemplos: `Self-service lookup` → `self_service`; `Martin` → `logicall`; `Willlian Santos` → `gex`.
- Serve para ajustar a régua sem mexer no programa.

**`cat_faixa_oferta`**
- `cd_faixa`, `pc_min`, `pc_max`, `cd_versao`

**`cat_parametro`**
- Exemplos: `janela_garantia_dias=60`, `sumido_horas=24`, `cobranca_min=30`, `restocking_pc=0.80±0.01`

### 2.6 Gabarito e controle

**`fct_gabarito`**: rótulo humano.
- `id_rotulo` (PK)
- `cd_alvo` (`mensagem` · `caso`), `id_alvo`, `cd_pergunta`
- `ds_resposta_humana`, `ds_resposta_modelo`
- `nm_rotulador`, `dt_rotulo_utc`, `cd_versao_catalogo`

**`ctl_ciclo`**
- `id_ciclo`, `dt_ini_utc`, `dt_fim_utc`
- Marcas d'água: `id_mensagem_max`, `dt_evento_max`
- `qt_mensagens`, `qt_casos`, `qt_falhas`, `vl_custo_usd`, `cd_status`

**`ctl_falha`**
- `id_falha`, `cd_alvo`, `id_alvo`, `cd_etapa`, `ds_erro`
- `qt_tentativas`, `fl_resolvida`, `dt_ultima_utc`

### 2.7 Views de consumo (última etapa)

O dashboard lê **só por views** (`vw_*`), e nunca direto das tabelas. As views são desenhadas **no fim**, a partir do que o dashboard de Qualidade precisar, porque ele vai evoluir com a quantidade de dados nova (decisão de 29/09). Candidatas já identificadas:
- caso com agentes e trios, para a lupa;
- funil diário;
- qualidade do dado;
- fila de devolução;
- fila do rotulador.

---

## 3. Transições de estado

**Silêncio** (por episódio):

```
ativo ──24h sem resposta do cliente──► sumido ──cliente escreve──► voltou
  └──cliente responde < 24h──► (episódio fechado, sem sumiço)
```

**Negociação** (estágio, vale o último):

```
explorando → pediu_reembolso → recebeu_oferta → {contra_proposta ↺ recebeu_oferta}
          → aceitou | recusou_firme | esfriando
```

**Desfecho do caso** (muda com o banco, em qualquer tempo):

```
sem_estorno → estorno_parcial/estorno_com_restocking → (chargeback) → disputa + fl_retido_falso
sem_estorno → estorno_total → (chargeback) → disputa
```

**Pergunta do catálogo**:

```
em_certificacao ──acurácia da faixa alta ≥ meta no gabarito──► certificada
certificada ──nova versão da pergunta──► em_certificacao (versão nova)
```

## 4. Regras de validação (vindas da spec)

- `fct_ficha_pedido` só existe com `cd_regra_janela` preenchido (FR-010/011). O grupo de mais de 60 dias só entra como `citado` ou `unico_do_cliente`.
- O match ambíguo (chave → mais de um `id_cliente`) nunca cria ficha: cai em `cd_motivo_sem_pedido = ambiguo` (FR-009).
- `cd_faixa` é sempre preenchida, e marca `indefinido` nunca alimenta um flag do Extrato. Marca `a_confirmar` alimenta, mas propaga para o `cd_faixa_min` do caso.
- `hist_*` só recebe INSERT, nunca UPDATE nem DELETE.
- Nenhuma coluna guarda e-mail, telefone ou texto de mensagem em claro (princípio VII). Isso é verificado por um teste de schema.
