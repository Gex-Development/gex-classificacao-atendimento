# Contrato: `gex_db_prod_gold.met_pedido_destino`

**Para**: time de Dados (Léo/Davi), repo `gex-infra-aws`.
**Consumidor**: motor da classificação de atendimentos, via Athena, workgroup `gex-atendimento`.
**Esquema de colunas**: [../data-model.md §1](../data-model.md).

## Grão e chave

- 1 linha por `(cd_gateway, id_grupo_pedido)`, onde o grupo é front + upsells + downsells + bumps.
- Renovações `-B00n` pertencem ao grupo da venda inicial.
- Multi-pedido `-L00n` da BuyGoods pertence ao grupo do pedido puro.
- Escopo: gateways do canônico, **exceto a operação Brasil**. PerfectPay entra quando o DH-09 for decidido.

## Origem

| Campo | Fonte |
|---|---|
| Linhas, valores, cliente | `gex_db_prod_silver.fct_transacoes` (filtrar `fl_teste = false`) |
| Eventos | `gex_db_prod_silver.fct_eventos_pos_venda`, **como está na silver** (sem correção no motor). Problemas conhecidos ficam em `docs/achados-dados/`, para decisão do Gabriel |
| `hs_telefone10` | `dim_cliente.ds_telefone` → últimos 10 dígitos → sha256. NULL se vazio ou `^0+$` |
| `ids_pedido_citavel` | BuyGoods: `order_id_global` sem sufixo. ClickBank: receipt sem sufixo. CartPanda: `number` do bronze (**adiado**, volume baixo) |
| Grupo BuyGoods | `coalesce(nullif(trim(parent_order_id),''), order_id_global)` do bronze, **até o EXEC-B3 fechar**; depois, `fct_transacoes.id_grupo_pedido` |
| Autor do estorno | BuyGoods: as `notes` **tratadas na silver** (o time de Dados vai levar; até lá, o JSON `notes` do bronze `tb_bronze_buygoods_orders_raw`), casadas com o evento pela data mais próxima. CartPanda e ClickBank: `desconhecido` |

Classificação do autor (5 valores): `gex` · `logicall` · `buygoods` · `self_service` · `disputa`. A régua está em `docs/achados-dados/2026-09-29-autor-estorno-buygoods.md`. Tudo que é da plataforma ou fica sem autor identificado entra em `buygoods`.

## Regras de cálculo

- `vl_em_jogo_usd` = Σ `vl_coletado_usd` das linhas do grupo. **Vem com imposto.**
- Estornado, em três valores (decisão do Gabriel, 30/09/2026), porque na silver o `vl_evento_usd` vem **sem** imposto e o imposto do estorno está em `vl_evento_iva_usd`:
  - `vl_estornado_usd` = Σ `vl_evento_usd` (**sem imposto**, como está na silver);
  - `vl_estornado_iva_usd` = Σ `coalesce(vl_evento_iva_usd, 0)` (o imposto devolvido);
  - `vl_estornado_total_usd` = soma dos dois (**com imposto**, mesma base do `vl_em_jogo_usd`).
- `pc_estornado` = `vl_estornado_total_usd / nullif(vl_em_jogo_usd, 0)`. `vl_retido_usd` = `vl_em_jogo_usd − vl_estornado_total_usd`. Os `pc_*` de cada evento também usam o valor com imposto. Antes da correção, o reembolso total aparecia como ~92–94% e caía em `retido_parcial`, e o imposto devolvido contava como retido.
- `cd_desfecho_financeiro`, **na ordem**:
  1. qualquer chargeback ou alerta → `disputa`;
  2. `pc ≥ 0,995` → `estorno_total`;
  3. `0,79 ≤ pc ≤ 0,81` → `estorno_com_restocking`;
  4. `pc > 0` → `estorno_parcial`;
  5. senão → `sem_estorno`.

  Nomes renomeados na feature 002 (FR-010b, 01/10/2026). Antes: `reembolso_total`, `restocking`, `retido_parcial` e `retido_integral`.
- `eventos`: array ordenado por `dt_evento_utc`, com o % de cada evento sobre o grupo.

## Escrita e orquestração

- **Formato**: Iceberg em `s3://gex-datalake-gold-prod/canonical/`, particionado por `day(dt_compra_utc)`.
- **Incremental diário**:
  1. grupos com evento em `fct_eventos_pos_venda` com `dt_dia` ≥ hoje − 3, ou com transação nova no mesmo período;
  2. recalcular esses grupos **inteiros**;
  3. gravar com `MERGE INTO` pela chave, com `localCheckpoint(eager=True)` antes e cast para `decimal`.
- **Sem janela de idade**: um evento novo num pedido antigo atualiza a linha (decisão de 29/09: disputa pode vir meses depois).
- **Rebuild total**: `TARGET_DATE=full`, com `overwritePartitions`.
- **Orquestração**: estágio 3 da `gex-canonical-daily-prod`. Deploy em `develop` → validação → `main`.
- **Job**: `gex-canonical-met-pedido-destino-<env>` (módulo `glue_iceberg`).

## Garantias ao consumidor

- Nenhuma coluna com e-mail, telefone ou nome em claro. `nm_autor` guarda só o nome de agente, nunca de cliente.
- `dt_atualizacao_utc` é sempre preenchido, e o motor usa `dt_ultimo_evento_utc` como marca d'água.
- **Validação de aceite**: nos 30 casos do gabarito com pedido, o desfecho da gold bate com a correção humana (SC-003).
