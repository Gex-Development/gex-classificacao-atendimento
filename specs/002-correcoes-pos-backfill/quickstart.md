# Quickstart: validar a feature 002 no backfill local

**Pré-requisitos**
- Ambiente local da 001 no ar: `deploy/local-backfill` com MySQL (53306) e Postgres (55432) "healthy", lake em `~/gex-lake-local`, `.env` apontando para os bancos locais.
- Saldo no OpenRouter para ~US$ 20 (reprocessamento até US$ 15 + testes).
- Snapshot do banco local **antes** das mudanças, para o relatório: `mysqldump` do `gex_atendimento` local para `legado/backfill/snapshot_pre_002.sql.gz`.

## 1. Catálogo v3.1 e teste da A7

```bash
uv run python -m motor prova pergunta --codigo A7 --comparar v3,v3.1 --amostra 2000
```
**Esperado**: A7 nova com ≥ 88% em faixa alta; A13 sem cair abaixo de 89%. Se não bater, não publicar e voltar à redação.

```bash
uv run python -m motor catalogo validar --versao v3.1 && uv run python -m motor catalogo publicar --versao v3.1
```
**Esperado**: sem C4, B6, B7 e A1; `VERSAO_CATALOGO = v3.1`.

## 2. Migrations e renomeação

```bash
GOOSE_DSN=... goose -dir db/migrations mysql "$GOOSE_DSN" up   # 0011 a 0013
```
**Esperado**: `SELECT cd_desfecho_caso, COUNT(*) FROM fct_caso_extrato GROUP BY 1` só mostra `sem_estorno`, `estorno_parcial`, `estorno_com_restocking`, `estorno_total`, `disputa` e NULL. `cd_oferta_aceita` ainda tem `reembolso_total` onde tinha.

## 3. Medir o custo antes de reprocessar tudo

```bash
uv run python -m motor reprocessar --spec 002 --limite 1000
```
**Esperado**: custo projetado para os 17 mil casos ≤ US$ 15 (SC-010). Se passar, parar e avisar o Gabriel.

## 4. Reprocessar os 17 mil casos

```bash
uv run python -m motor reprocessar --spec 002
```
**Esperado**:
- nenhuma chamada ao Jev para mensagens (`ctl_ciclo_etapa` com `qt_chamadas_ia = 0` na etapa sensor);
- 100% dos casos reais com mensagem do cliente com linha vigente em `fct_caso_indicador` para cada indicador (SC-001);
- irritação de entrada e saída preenchida em 100% desses casos (SC-004);
- ofertas sem valor < 0,5% (SC-009).

## 5. Relatório antes e depois

```bash
uv run python -m motor relatorio antes-depois --base legado/backfill/snapshot_pre_002.sql.gz
```
**Esperado** (no HTML em `docs/diagnostico/`):
- fatia por faixa de cada indicador: "só alta" mantém ≥ 90% em pediu reembolso, disputa, saúde e acusou golpe (SC-002);
- distribuição do resultado do pedido de reembolso, sem nenhum `sumiu` ou `aceitou_aguardando_banco` na taxa de retenção (SC-003);
- A7 nova ≥ 88% alta (SC-008).

## 6. Amostras de conferência humana

- 35 casos de resultado do reembolso (5 de cada valor) contra conversa e lake: ≥ 33 corretos (SC-003).
- 20 indicadores calculados à mão contra `fct_caso_indicador` (US1).
- 20 irritações conferidas à mão (US3).
- 20 ofertas reaproveitadas e 20 restockings (US7, R8).

## 7. Custo por mil casos num dia útil (SC-005) e fechamento sob demanda (SC-006, SC-007)

Banco local separado (`gex_atendimento_medicao`, mesmas migrations), rodando 15 e 16/09 do zero com o código novo:
```bash
uv run python scripts/backfill_local.py --inicio 2026-09-15 --fim 2026-09-16
uv run python -m motor custo --dia 2026-09-16
```
**Esperado**:
- custo do dia 16/09 < US$ 2 por mil casos (o atual está em `ctl_ciclo` do banco do backfill);
- releituras de motivo −60% ou mais contra o backfill atual do mesmo dia;
- motivo final igual em ≥ 97% dos casos do dia;
- todo caso com mensagem do cliente tem motivo no mesmo ciclo da 1ª mensagem (SC-006).
