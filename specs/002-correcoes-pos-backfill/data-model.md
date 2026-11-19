# Data Model: Correções e otimização do motor depois do backfill

**Feature**: 002-correcoes-pos-backfill · **Base**: `specs/001-classificacao-atendimentos/data-model.md` (só as mudanças aparecem aqui)

Convenções da 001 mantidas: datas em UTC (`dt_*_utc`), hash em vez de PII, histórico por vigência, migrations goose em `db/migrations/`.

## Migrations

| Migration | Conteúdo |
|---|---|
| `0011_desfecho_resultado.sql` | renomeia os valores do desfecho do dinheiro (dados e CHECKs); novas colunas no Extrato |
| `0012_caso_indicador.sql` | tabela `fct_caso_indicador` |
| `0013_custo_etapa_corte.sql` | tabela `ctl_ciclo_etapa`; metadados de calibração em `cat_pergunta`; parâmetros novos em `cat_parametro` |

## 1. Desfecho do dinheiro: valores renomeados (FR-010b)

Campos: `fct_ficha_pedido.cd_desfecho_financeiro`, `fct_caso_extrato.cd_desfecho_caso` e as cópias em `hist_caso_extrato`. A regra de cálculo não muda (ordem: disputa → ≥ 99,5% → 79–81% → > 0 → 0).

| Antes | Depois | Significa |
|---|---|---|
| `retido_integral` | `sem_estorno` | nada foi estornado |
| `retido_parcial` | `estorno_parcial` | estorno entre 0% e 99,5%, fora da faixa de restocking |
| `restocking` | `estorno_com_restocking` | estorno entre 79% e 81% |
| `reembolso_total` | `estorno_total` | estorno ≥ 99,5% |
| `disputa` | `disputa` | houve chargeback ou alerta de chargeback |

**Não muda**: `reembolso_total` como **tipo de oferta** (B2, `cd_oferta_aceita`, `js_trajetoria_ofertas`).

## 2. `fct_caso_extrato`: colunas novas e alteradas

| Coluna | Tipo | Regra |
|---|---|---|
| `cd_resultado_reembolso` | VARCHAR(30) NULL | Só para casos com pedido de reembolso. Valores: `abriu_disputa`, `reembolsado`, `manteve_com_desconto`, `manteve_a_compra`, `aceitou_aguardando_banco`, `sumiu`, `em_negociacao`. NULL = não pediu reembolso |
| `dt_resultado_reembolso_utc` | DATETIME(3) NULL | quando o resultado atual passou a valer |
| `vl_irritacao_entrada` | DECIMAL(6,4) | **passa a 0–10** (antes nunca preenchida) |
| `vl_irritacao_saida` | DECIMAL(6,4) | **passa a 0–10** |
| `id_mensagem_ult_leitura_motivo` | BIGINT NULL | última mensagem já considerada na leitura do motivo (FR-019) |
| `dt_leitura_encerramento_utc` | DATETIME(3) NULL | quando "por que perdeu" e satisfação foram lidos (FR-021) |
| `fl_era_salvavel` | (existente) | fica nulo a partir da v3.1 (C4 removida); sai das views |
| `cd_faixa_min` | (existente) | continua gravado só como informação de qualidade; não alimenta filtro (FR-006) |

### Resultado do pedido de reembolso: precedência e transições

```text
            (evento no lake prevalece sobre o texto)
abriu_disputa > reembolsado > manteve_com_desconto > manteve_a_compra
              > aceitou_aguardando_banco > sumiu > em_negociacao
```

| Resultado | Condição |
|---|---|
| `abriu_disputa` | Ficha com chargeback ou alerta (qualquer momento depois do pedido) |
| `reembolsado` | desfecho `estorno_total` |
| `manteve_com_desconto` | desfecho `estorno_parcial` ou `estorno_com_restocking` (os dois são reembolso parcial no lake) |
| `manteve_a_compra` | aceite no texto de oferta sem dinheiro de volta (todo tipo exceto `parcial`, `restocking` e `reembolso_total`), ou A3 = desistiu, **e** desfecho `sem_estorno` **e** aceite + 72 h ≤ agora **e** última carga do lake > aceite + 72 h |
| `aceitou_aguardando_banco` | aceite no texto e o banco ainda não confirmou: (a) oferta sem dinheiro de volta, desfecho `sem_estorno`, janela de 72 h ou carga do lake ainda não satisfeita; ou (b) oferta aceita de reembolso parcial ou restocking, desfecho `sem_estorno` (sem prazo: fica até o estorno aparecer). É **alerta** no dashboard |
| `sumiu` | pediu reembolso, sem aceite, desfecho `sem_estorno`, estado de silêncio `sumido` (24 h+) |
| `em_negociacao` | pediu reembolso e nenhuma das anteriores |

- **Sem oportunidade**: `reembolsado` com `fl_ja_feito_antes = 1` (regra da spec 001) é reembolso sem oportunidade; o flag já existe no Extrato e é exibido junto do resultado.
- O resultado é recalculado em todo `montar` do Extrato. Mudanças vão para `hist_caso_extrato` (mesmo mecanismo da 001).
- Caso sem pedido no lake (`cd_origem = conversa_sem_pedido`): só os resultados do texto (`aceitou_aguardando_banco`, `sumiu`, `em_negociacao`). Sem banco, nunca vira `manteve_a_compra`.

## 3. `fct_ficha_pedido`

Sem coluna nova. Só os valores do desfecho mudam de nome (§1).

## 4. `fct_caso_indicador` (nova)

Uma linha por caso × indicador vigente; histórico por vigência.

| Coluna | Tipo | Regra |
|---|---|---|
| `id_caso` | BIGINT | FK `dim_caso` |
| `cd_indicador` | VARCHAR(40) | ver lista em `contracts/indicadores-caso.md` |
| `ds_resposta` | VARCHAR(80) NULL | `sim`/`nao`, opção escolhida, valor 0–10 em texto (irritação) ou `nao_se_aplica` |
| `vl_valor` | DECIMAL(8,4) NULL | valor numérico, quando houver (irritação 0–10; P(sim) nos indicadores de sim/não) |
| `vl_confianca` | DECIMAL(6,4) NULL | 0–1; NULL quando `nao_se_aplica` |
| `cd_faixa` | VARCHAR(12) NULL | `alta` / `a_confirmar` / `indefinido`; NULL quando `nao_se_aplica` |
| `id_mensagem_origem` | BIGINT NULL | mensagem que decidiu (NULL nas perguntas de caso) |
| `cd_pergunta` | VARCHAR(64) | pergunta do catálogo de origem (ex.: `A2`, `C1`, `C2_saude`) |
| `cd_versao_catalogo` | VARCHAR(20) | versão do catálogo da leitura |
| `dt_vigencia_ini` / `dt_vigencia_fim` | DATETIME(3) | vigência; a linha atual tem `dt_vigencia_fim` NULL |
| `hs_linha` | CHAR(64) | hash do conteúdo, para só gravar quando muda |

Chave: (`id_caso`, `cd_indicador`, `dt_vigencia_ini`). Índice: (`cd_indicador`, `cd_faixa`) nas linhas vigentes, para o filtro do dashboard.

**Regras de validação**:
- `cd_faixa` vem dos cortes **da pergunta de origem** (`cat_pergunta`), não de um corte global.
- Indicadores do banco (dinheiro, desfecho, autor, tempos, silêncio, resultado do reembolso) **não** entram nesta tabela (FR-005).

## 5. `ctl_ciclo_etapa` (nova)

| Coluna | Tipo | Regra |
|---|---|---|
| `id_ciclo` | BIGINT | FK `ctl_ciclo` |
| `cd_etapa` | VARCHAR(30) | espelho, ficha, casos, sensor, valor_oferta, fechamento, encerramento, extrato |
| `qt_itens` | INT | mensagens, casos ou ofertas processados |
| `qt_chamadas_ia` | INT | chamadas ao Jev ou ao LLM (reaproveitamentos não contam) |
| `qt_reaproveitados` | INT | leituras evitadas (fechamento não refeito, oferta reaproveitada) |
| `vl_custo_usd` | DECIMAL(12,6) | custo da etapa |
| `qt_segundos` | DECIMAL(10,2) | duração |

## 6. `cat_pergunta`: colunas novas

| Coluna | Tipo | Regra |
|---|---|---|
| `cd_origem_corte` | VARCHAR(12) | `padrao` (0,85/0,65) ou `calibrado` |
| `dt_calibracao_utc` | DATETIME(3) NULL | quando o corte foi calibrado |
| `qt_amostra_calibracao` | INT NULL | rótulos usados (mínimo 50 na faixa 0,65–0,85) |
| `vl_acuracia_alta` | DECIMAL(6,4) NULL | acerto medido na faixa alta com o corte vigente |

Os valores também ficam no YAML do catálogo (fonte versionada); a tabela é o espelho publicado.

## 7. `fct_extracao` (valor da oferta): convenções novas

Sem migration. Mudanças só no conteúdo:
- `cd_modelo = 'reaproveitado'` e `vl_custo_usd = 0` quando a oferta repete a anterior da conversa; `js_resultado.id_alvo_origem` aponta a extração copiada.
- `js_resultado.fl_convertido_taxa = true` quando um restocking foi gravado como 100 − taxa.

## 8. `cat_parametro`: parâmetros novos

| Parâmetro | Valor inicial |
|---|---|
| `prazo_confirmacao_aceite_h` | 72 |
| `fechamento_min_caracteres_conteudo` | 40 |
| `contexto_msgs_agente` | 10 |
| `encerramento_max_casos_ciclo` | 2000 |

## 9. `fct_caso_cliente` (nova, migration 0020; revisão caso a caso C1/C3, 01/10)

Cadastros do lake da mesma pessoa ligados ao caso. `dim_caso.id_cliente` continua sendo o principal; o histórico de compras (`fct_cliente_pedido`, `fct_cliente_transacao`, `fct_cliente_evento`) é gravado para todos.

| Coluna | Tipo | Regra |
|---|---|---|
| `id_caso` | BIGINT | FK `dim_caso`, ON DELETE CASCADE |
| `id_cliente` | CHAR(64) | hash do e-mail (sem PII) |
| `cd_ligacao` | VARCHAR(17) | chave do principal (`contato_email`, `contato_telefone`, `extracao_*`, `outra_conversa`, `codigo_no_texto`) · outros: `contato_telefone` (telefone do contato), `mesmo_telefone` (telefone do cadastro no lake), `codigo_no_texto` (código escrito na conversa) |
| `fl_principal` | BOOLEAN | um por caso |
| `dt_registro_utc` | DATETIME(3) | refeito a cada Ficha |

`fct_ficha_pedido.cd_chave_match` ganha `mesmo_telefone` e `codigo_no_texto`: o grupo de outro cadastro diz como entrou. O `pedido_destino.sql` devolve `fl_telefone_10dig` e `qt_clientes_telefone` por cadastro (trava: só junta telefone com 10+ dígitos em até 3 cadastros).

Satisfação no fim (`vl_satisfacao_fim`, indicador `satisfacao_fim`): de 0 a 10 desde 01/10 (C8), como a irritação.
