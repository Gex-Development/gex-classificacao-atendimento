# Achado: pontos conhecidos da silver que afetam a Ficha do Pedido

**Data**: 2026-09-29
**Status**: para decisão do Gabriel. Vai para o time de Dados corrigir nesta semana.

**Regra**: o motor segue a silver como ela é. Cada item abaixo pede uma decisão: **(a)** manter como está até o time de Dados corrigir, ou **(b)** aplicar um ajuste provisório na consulta SQL do motor, documentado e com data para ser removido.

**Fonte**: os contratos do vault canônico (`gex-canonico-gateway/03_Contratos/entidades/*.md`). Ainda **não foram medidos** no dado. Eu meço cada um antes da fase 2.

| # | Gateway | O que acontece | Efeito na Ficha | Ajuste provisório possível | Decisão |
|---|---|---|---|---|---|
| 1 | CartPanda | `vl_evento_usd` vem **negativo** e **com IVA** (reprocesso pendente) | O % estornado fica negativo ou inflado, e o desfecho sai errado | `abs()` e separar o IVA | ☐ a · ☐ b |
| 2 | BuyGoods | Existem cerca de 239 mil linhas de `cancelamento` legado em `fct_eventos_pos_venda` | Se somadas, contam o estorno duas vezes | Excluir `cd_tipo_evento = 'cancelamento'` na BuyGoods | ☐ a · ☐ b |
| 3 | BuyGoods | `id_grupo_pedido` em prod pode ainda usar a regra antiga (EXEC-B3): mistura funis em 7,3% dos grupos e separa as `-B00n` | Valor em jogo e % estornado errados nesses grupos | Derivar o grupo do `parent_order_id` do bronze | ☐ a · ☐ b |
| 4 | BuyGoods | O autor do estorno só existe nas `notes` do bronze (JSON, sem e-mail) | Sem autor na silver | Ler do bronze com a régua de [2026-09-29-autor-estorno-buygoods.md](./2026-09-29-autor-estorno-buygoods.md) | ☐ a · ☐ b |

## Medição (2026-09-29)

**Como**: `uv run python -m motor.prova.impacto_silver` (T030). Roda a própria consulta do motor (`motor/fontes/sql/pedido_destino.sql`, modo `:todos`) sobre as compras de **2026-06-01 a 2026-09-30**, gateways `buygoods`, `clickbank`, `cartpanda`, e agrega no Athena. **0,63 GB escaneados.**

| Medida | BuyGoods | CartPanda | ClickBank |
|---|---:|---:|---:|
| Grupos de pedido | 534.939 | 13.798 | 643 |
| Grupos com algum evento de dinheiro | 117.268 | 2.383 | 130 |
| **(1)** Grupos com `cancelamento` legado | **0** | 0 | 0 |
| (1) … com `cancelamento` **e** refund juntos | 0 | 0 | 0 |
| (1) Grupos que mudariam de desfecho sem o `cancelamento` | 0 | 0 | 0 |
| **(2)** Eventos com `vl_evento_usd` < 0 | 0 | **1** | 0 |
| (2) Grupos com evento negativo | 0 | 1 | 0 |
| (2) … com `pc_estornado` < 0 por causa disso | 0 | 1 | 0 |
| (2) … com `pc_estornado` > 1 por causa disso | 0 | 0 | 0 |
| (2) Grupos que mudariam de desfecho com `abs()` | 0 | 1 | 0 |
| **(3)** Grupos com `pc_estornado` > 1 (qualquer causa) | **65** | 0 | 0 |
| (3) … > 1,01 | 64 | 0 | 0 |
| (3) … sem disputa (só refund) | 36 | 0 | 0 |
| (3) … com refund **e** chargeback/alerta no mesmo grupo | 3 | 0 | 0 |
| (3) … com a mesma linha tendo 2+ eventos | 4 | 0 | 0 |
| (3) `pc_estornado` máximo | 2,00 | 1,00 | 1,00 |

**Leitura**:
- **Item 2 da tabela acima (`cancelamento` legado BuyGoods): não existe mais.** `fct_eventos_pos_venda` não tem **nenhuma** linha com `cd_tipo_evento = 'cancelamento'`, em nenhuma data e em nenhum gateway (conferido na tabela inteira). O ponto pode ser fechado: seguir a silver como está não conta estorno em dobro por esse motivo.
- **Item 1 (CartPanda negativo): impacto desprezível no recorte.** Só 1 evento negativo em jun–set (um `refund_total` de −294,00), que deixa 1 grupo com `pc_estornado` < 0 (sai `retido_integral`; com `abs()` sairia outro desfecho). No histórico inteiro da CartPanda o problema pode ser maior — o recorte jun–set tem só 2.383 grupos com evento.
- **Achado novo — `pc_estornado` > 1 na BuyGoods (65 grupos, 0,06% dos grupos com evento).** A maior parte é um grupo de **1 linha** com **1 evento** maior que o `vl_coletado_usd` da linha (36 só com refund, 25 só com `alerta_chargeback`); poucos casos vêm de refund + chargeback no mesmo grupo (3) ou da mesma linha com 2+ eventos (4). O padrão é repetido: linhas de US$ 97,00 com evento de ~126–128 (+30%) e linhas de US$ 169,00 com evento de ~200,5–201 (+19%). Hipótese: o `vl_evento_usd` inclui imposto/IVA ou frete que o `vl_coletado_usd` não inclui — **a investigar pelo time de Dados**. Há também 1 caso de `chargeback_total` com o dobro do valor da linha (207 → 414). Efeito na Ficha: o desfecho sai certo (≥ 0,995 → `reembolso_total`, ou `disputa`), mas o `vl_retido_usd` fica negativo.

**Achado de 30/09 — imposto: coletado vem COM, estorno vem SEM.** `fct_transacoes.vl_coletado_usd` inclui o imposto (ex.: 318,11 = 294,00 + 24,11), mas `fct_eventos_pos_venda.vl_evento_usd` vem **sem** ele; o imposto do estorno está em `vl_evento_iva_usd` (`fl_iva_decomposto_usd`). Somar só `vl_evento_usd` fazia o reembolso total aparecer como ~92–94% (32 grupos entre 0,88 e 0,97 em 29/09; nos 10 conferidos, somar o IVA dá exatamente 1,000) e contava o imposto devolvido como retido. Correção no motor (migration 0009): a Ficha guarda sem imposto, imposto e total, e % / retido / desfecho usam o total. Pode explicar parte do "pc > 1" acima, no sentido inverso (a investigar pelo time de Dados).

**Outros achados do schema real (29/09)**:
- `fct_transacoes.fl_teste` é **integer** (0/1), não boolean como diz o contrato (`fl_teste = false`).
- **ClickBank em `fct_transacoes` está parada em 2026-08-19** (últimas linhas), enquanto os eventos da ClickBank seguem até 2026-09-28. Não há evento órfão (todos os eventos de jun–set acham a linha, com transações desde 2025), mas compras ClickBank depois de 19/08 não aparecem na Ficha.
- `perfectpay` usa `cd_tipo_evento = 'chargeback'` (sem `_total`/`_parcial`).
- As `notes` do bronze BuyGoods vêm **da mais nova para a mais antiga** no array (39.161 pedidos com 2+ notas em ordem decrescente, 0 em ordem crescente). A "primeira nota de ação" do achado do autor tem de ser a de menor `created_at`, não a primeira do array — ver `motor/fontes/sql/autor_estorno.sql`.
