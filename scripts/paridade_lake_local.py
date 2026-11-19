"""Paridade Athena × DuckDB local: roda o pedido_destino.sql e o autor_estorno.sql com chaves REAIS nos dois
modos e compara linha a linha (valores, desfecho, eventos). Uso: `uv run python scripts/paridade_lake_local.py [n]`."""

from __future__ import annotations

import json
import sys
from datetime import date

from sqlalchemy import text

from motor.fontes import lake, lake_local
from motor.persistencia.db import engine

GW = ["buygoods", "clickbank", "cartpanda"]


def _norm_eventos(v):
    if v is None or not isinstance(v, str):  # None / NaN / pd.NA
        return []
    return [(e.get("id_evento"), e.get("cd_tipo_evento"), round(float(e.get("vl_total_usd") or 0), 2),
             round(float(e.get("pc_estornado_acumulado") or 0), 4)) for e in json.loads(v)]


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    with engine().connect() as c:
        clientes = [r[0] for r in c.execute(text(
            "SELECT DISTINCT id_cliente FROM dim_caso WHERE id_cliente IS NOT NULL ORDER BY id_cliente LIMIT :n"), {"n": n})]
        codigos = [r[0] for r in c.execute(text(
            "SELECT DISTINCT id_grupo_pedido FROM fct_ficha_pedido ORDER BY id_grupo_pedido LIMIT :n"), {"n": n // 2})]
    p = {"gateways": GW, "dt_ini": date(2026, 6, 1), "dt_fim": date(2026, 9, 30), "ids_cliente": clientes,
         "hs_telefones": [], "codigos": codigos, "todos": False}
    sql = lake.sql_do_arquivo("pedido_destino.sql")
    a = lake.consulta(sql, p) if lake.config().lake_modo == "athena" else None
    if a is None:
        raise SystemExit("rode com LAKE_MODO=athena no .env (o script chama o DuckDB direto)")
    d = lake_local.consulta(sql, p)
    ka = {(r.cd_gateway, r.id_grupo_pedido): r for r in a.itertuples()}
    kd = {(r.cd_gateway, r.id_grupo_pedido): r for r in d.itertuples()}
    print(f"grupos: athena {len(ka)} · duckdb {len(kd)} · só athena {len(ka.keys() - kd.keys())} · só duckdb {len(kd.keys() - ka.keys())}")
    difs = 0
    for k in ka.keys() & kd.keys():
        ra, rd = ka[k], kd[k]
        campos = {
            "id_cliente": (ra.id_cliente, rd.id_cliente),
            "hs_telefone10": (ra.hs_telefone10 or None, rd.hs_telefone10 or None),
            "vl_em_jogo": (round(float(ra.vl_em_jogo_usd), 2), round(float(rd.vl_em_jogo_usd), 2)),
            "estornado_total": (round(float(ra.vl_estornado_total_usd), 2), round(float(rd.vl_estornado_total_usd), 2)),
            "pc": (round(float(ra.pc_estornado or 0), 4), round(float(rd.pc_estornado or 0), 4)),
            "desfecho": (ra.cd_desfecho_financeiro, rd.cd_desfecho_financeiro),
            "citavel": (sorted(json.loads(ra.ids_pedido_citavel)), sorted(json.loads(rd.ids_pedido_citavel))),
            "eventos": (_norm_eventos(ra.eventos), _norm_eventos(rd.eventos)),
            "dt_compra": (str(ra.dt_compra_utc)[:19], str(rd.dt_compra_utc)[:19]),
        }
        ruins = {c: v for c, v in campos.items() if v[0] != v[1]}
        if ruins:
            difs += 1
            if difs <= 5:
                print("DIF", k, ruins)
    print(f"grupos em comum: {len(ka.keys() & kd.keys())} · com diferença: {difs}")
    pedidos = sorted({c for r in a.itertuples() for c in json.loads(r.ids_pedido_citavel)})[:250]
    pa = {"ym_ini": "2026-06", "ym_fim": "2026-09", "pedidos": pedidos, "todos": False}
    sa = lake.sql_do_arquivo("autor_estorno.sql")
    na, nd = lake.consulta(sa, pa), lake_local.consulta(sa, pa)
    ta = sorted(zip(na.order_id_global, na.nr_ordem_nota, na.nm_executor.fillna(""), strict=True))
    td = sorted(zip(nd.order_id_global, nd.nr_ordem_nota, nd.nm_executor.fillna(""), strict=True))
    print(f"notas de ação: athena {len(ta)} · duckdb {len(td)} · iguais: {ta == td}")


if __name__ == "__main__":
    main()
