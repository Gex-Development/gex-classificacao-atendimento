"""T030 — medir o impacto de seguir a silver COMO ESTÁ na Ficha do Pedido.

Roda `motor/fontes/sql/pedido_destino.sql` (modo :todos, jun–set/2026) como subconsulta e
agrega no próprio Athena (só volta uma tabelinha). Somente leitura.

Mede:
  1. BuyGoods: grupos com `cancelamento` legado junto de refund em fct_eventos_pos_venda, e
     quantos mudariam de desfecho se o `cancelamento` fosse excluído da soma.
  2. CartPanda: eventos com vl_evento_usd < 0; grupos com pc_estornado < 0 ou > 1 por causa
     disso; quantos mudariam de desfecho com abs().
  3. Qualquer grupo com pc_estornado > 1, por gateway, com a causa provável.

Uso (da raiz do projeto):
    uv run python -m motor.prova.impacto_silver [--dt-ini 2026-06-01] [--dt-fim 2026-09-30]
"""

from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path

import pandas as pd

from motor.fontes.lake import consulta

SQL_PEDIDO = Path(__file__).resolve().parents[1] / "fontes" / "sql" / "pedido_destino.sql"
GATEWAYS = ["buygoods", "clickbank", "cartpanda"]


def _desfecho(disputa: str, soma: str, em_jogo: str) -> str:
    """Mesma régua do pedido_destino.sql, sobre uma soma alternativa."""
    pc = f"({soma}) / nullif({em_jogo}, 0)"
    return f"""CASE
        WHEN {disputa} THEN 'disputa'
        WHEN {pc} >= 0.995 THEN 'reembolso_total'
        WHEN {pc} BETWEEN 0.79 AND 0.81 THEN 'restocking'
        WHEN {pc} > 0 THEN 'retido_parcial'
        ELSE 'retido_integral' END"""


def montar_sql() -> str:
    base = SQL_PEDIDO.read_text()
    return f"""
WITH pd AS (
    SELECT * FROM (
{base}
    )
),
ev AS (
    SELECT pd.cd_gateway, pd.id_grupo_pedido, e.cd_tipo_evento, e.id_pedido,
           CAST(e.vl_usd AS DECIMAL(12, 2)) AS vl_usd
    FROM pd
    CROSS JOIN UNNEST(CAST(json_parse(pd.eventos) AS ARRAY(ROW(cd_tipo_evento VARCHAR, vl_usd DOUBLE, id_pedido VARCHAR)))) AS u (e)
    WHERE pd.eventos IS NOT NULL
),
g AS (
    SELECT
        cd_gateway, id_grupo_pedido,
        sum(abs(vl_usd)) AS s_abs,
        sum(CASE WHEN cd_tipo_evento = 'cancelamento' THEN 0 ELSE vl_usd END) AS s_sem_cancel,
        max(CASE WHEN vl_usd < 0 THEN 1 ELSE 0 END) AS fl_neg,
        count_if(vl_usd < 0) AS qt_ev_neg,
        max(CASE WHEN cd_tipo_evento = 'cancelamento' THEN 1 ELSE 0 END) AS fl_cancel,
        max(CASE WHEN cd_tipo_evento LIKE 'refund%' THEN 1 ELSE 0 END) AS fl_refund,
        max(CASE WHEN cd_tipo_evento LIKE '%chargeback%' THEN 1 ELSE 0 END) AS fl_cb,
        -- a mesma linha (id_pedido) com mais de um evento de dinheiro
        count(*) - count(DISTINCT id_pedido) AS qt_ev_extra_mesma_linha
    FROM ev
    GROUP BY 1, 2
),
j AS (
    SELECT pd.cd_gateway, pd.id_grupo_pedido, pd.vl_em_jogo_usd, pd.vl_estornado_usd, pd.pc_estornado,
           pd.cd_desfecho_financeiro, pd.fl_disputa,
           coalesce(g.fl_neg, 0) AS fl_neg, coalesce(g.qt_ev_neg, 0) AS qt_ev_neg,
           coalesce(g.fl_cancel, 0) AS fl_cancel, coalesce(g.fl_refund, 0) AS fl_refund,
           coalesce(g.fl_cb, 0) AS fl_cb, coalesce(g.qt_ev_extra_mesma_linha, 0) AS qt_extra,
           {_desfecho('pd.fl_disputa', 'coalesce(g.s_abs, 0)', 'pd.vl_em_jogo_usd')} AS desf_abs,
           {_desfecho('pd.fl_disputa', 'coalesce(g.s_sem_cancel, 0)', 'pd.vl_em_jogo_usd')} AS desf_sem_cancel
    FROM pd LEFT JOIN g ON g.cd_gateway = pd.cd_gateway AND g.id_grupo_pedido = pd.id_grupo_pedido
)
SELECT
    cd_gateway,
    count(*) AS grupos,
    count_if(vl_estornado_usd <> 0) AS grupos_com_evento,
    -- (1) cancelamento legado BuyGoods
    count_if(fl_cancel = 1) AS g_cancelamento,
    count_if(fl_cancel = 1 AND fl_refund = 1) AS g_cancel_e_refund,
    count_if(desf_sem_cancel <> cd_desfecho_financeiro) AS g_muda_sem_cancel,
    -- (2) valor negativo
    sum(qt_ev_neg) AS ev_negativos,
    count_if(fl_neg = 1) AS g_com_negativo,
    count_if(fl_neg = 1 AND pc_estornado < 0) AS g_neg_pc_lt0,
    count_if(fl_neg = 1 AND pc_estornado > 1) AS g_neg_pc_gt1,
    count_if(desf_abs <> cd_desfecho_financeiro) AS g_muda_com_abs,
    -- (3) pc > 1 em geral
    count_if(pc_estornado < 0) AS g_pc_lt0,
    count_if(pc_estornado > 1) AS g_pc_gt1,
    count_if(pc_estornado > 1.01) AS g_pc_gt1_01,
    count_if(pc_estornado > 1 AND fl_refund = 1 AND fl_cb = 1) AS g_pc_gt1_refund_e_cb,
    count_if(pc_estornado > 1 AND qt_extra > 0) AS g_pc_gt1_linha_2ev,
    count_if(pc_estornado > 1 AND NOT fl_disputa) AS g_pc_gt1_sem_disputa,
    max(pc_estornado) AS pc_max
FROM j
GROUP BY 1
ORDER BY 1
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dt-ini", default="2026-06-01")
    ap.add_argument("--dt-fim", default="2026-09-30")
    a = ap.parse_args()
    params = dict(
        gateways=GATEWAYS,
        dt_ini=dt.date.fromisoformat(a.dt_ini),
        dt_fim=dt.date.fromisoformat(a.dt_fim),
        ids_cliente=[],
        hs_telefones=[],
        codigos=[],
        todos=True,
    )
    df = consulta(montar_sql(), params)
    gb = df.query_metadata["Statistics"]["DataScannedInBytes"] / 1e9
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 50)
    print(f"Janela de compra {a.dt_ini}..{a.dt_fim} · gateways {GATEWAYS} · {gb:.2f} GB escaneados")
    print(df.set_index("cd_gateway").T.to_string())


if __name__ == "__main__":
    main()
