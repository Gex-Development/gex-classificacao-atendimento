"""Histórico completo de compras da pessoa no banco (spec 002, correções da validação; T: histórico de compras).

Para cada `id_cliente` (dos casos tocados no ciclo), grava em `fct_cliente_pedido` todos os grupos de pedido do lake
desde jan/2025, com o desfecho do dinheiro pela mesma regra da Ficha (SQL `pedido_destino.sql`) e as fontes de tráfego
dos itens. Uma consulta ao lake por lote de clientes. Sem PII (id_cliente é hash).
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime

from sqlalchemy import text

from motor.fontes.lake import consulta, pedidos_por_chaves

DESDE = "2025-01-01"
LOTE = 300
COLUNAS = ["id_cliente", "cd_gateway", "id_grupo_pedido", "id_produto_casa", "nm_produto_casa", "dt_compra_utc", "qt_itens",
           "vl_em_jogo_usd", "vl_estornado_total_usd", "pc_estornado", "vl_retido_usd", "cd_desfecho_financeiro",
           "fl_disputa", "js_fontes_trafego", "js_ids_pedido", "dt_ultimo_evento_utc", "dt_atualizacao_utc"]


def _v(x):
    if x is None:
        return None
    try:
        if x != x:  # NaN
            return None
    except TypeError:
        pass
    return x


def _dt(x):
    x = _v(x)
    if x is None:
        return None
    d = x if isinstance(x, datetime) else datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    return d.replace(tzinfo=None)


def _fontes(ids: list[str]) -> dict[tuple[str, str], list[str]]:
    lista = "','".join(i for i in ids if "'" not in i)
    df = consulta(f"""SELECT t.cd_gateway, t.id_grupo_pedido, o.cd_fonte_trafego
                      FROM fct_transacoes t LEFT JOIN dim_oferta o ON o.id_oferta = t.id_oferta
                      WHERE t.dt_dia >= DATE '{DESDE}' AND coalesce(t.fl_teste, 0) = 0 AND t.id_cliente IN ('{lista}')""")
    out: dict[tuple[str, str], set] = defaultdict(set)
    for r in df.itertuples():
        if _v(r.cd_fonte_trafego):
            out[(r.cd_gateway, r.id_grupo_pedido)].add(r.cd_fonte_trafego)
    return {k: sorted(v) for k, v in out.items()}


def atualizar(conn, ids_cliente: Iterable[str], hoje: date | None = None) -> int:
    """Regrava o histórico desses clientes (upsert por id_cliente × gateway × grupo). Devolve quantos grupos gravou."""
    ids = sorted({i for i in ids_cliente if i})
    hoje = hoje or datetime.now(UTC).date()
    agora = datetime.now(UTC).replace(tzinfo=None)
    n = 0
    for i in range(0, len(ids), LOTE):
        parte = ids[i:i + LOTE]
        df = pedidos_por_chaves(parte, [], [], DESDE, hoje.isoformat())
        if not len(df):
            continue
        fontes = _fontes(parte)
        linhas = []
        for r in df.to_dict("records"):
            if r.get("id_cliente") not in parte:
                continue
            g = (r["cd_gateway"], r["id_grupo_pedido"])
            ids_cit = _v(r.get("ids_pedido_citavel"))
            linhas.append({
                "id_cliente": r["id_cliente"], "cd_gateway": g[0], "id_grupo_pedido": g[1],
                "id_produto_casa": _v(r.get("id_produto_casa")), "nm_produto_casa": _v(r.get("nm_produto_casa")),
                "dt_compra_utc": _dt(r.get("dt_compra_utc")), "qt_itens": _v(r.get("qt_itens")),
                "vl_em_jogo_usd": _v(r.get("vl_em_jogo_usd")), "vl_estornado_total_usd": _v(r.get("vl_estornado_total_usd")),
                "pc_estornado": _v(r.get("pc_estornado")), "vl_retido_usd": _v(r.get("vl_retido_usd")),
                "cd_desfecho_financeiro": _v(r.get("cd_desfecho_financeiro")), "fl_disputa": _v(r.get("fl_disputa")),
                "js_fontes_trafego": json.dumps(fontes.get(g, [])),
                "js_ids_pedido": ids_cit if isinstance(ids_cit, str) else json.dumps(ids_cit or []),
                "dt_ultimo_evento_utc": _dt(r.get("dt_ultimo_evento_utc")), "dt_atualizacao_utc": agora,
            })
        if linhas:
            cols = ", ".join(COLUNAS)
            vals = ", ".join(f":{c}" for c in COLUNAS)
            upd = ", ".join(f"{c} = VALUES({c})" for c in COLUNAS[3:])
            conn.execute(text(f"INSERT INTO fct_cliente_pedido ({cols}) VALUES ({vals}) ON DUPLICATE KEY UPDATE {upd}"), linhas)
            n += len(linhas)
    return n


def clientes_dos_casos(conn, ids_caso: Iterable[int]) -> list[str]:
    """id_cliente dos casos: o principal (dim_caso) e os outros cadastros da mesma pessoa (C1/C3, fct_caso_cliente)."""
    ids = sorted(set(ids_caso))
    if not ids:
        return []
    lista = ",".join(map(str, ids))
    rows = conn.execute(text(f"SELECT id_cliente FROM dim_caso WHERE id_caso IN ({lista}) AND id_cliente IS NOT NULL "
                             f"UNION SELECT id_cliente FROM fct_caso_cliente WHERE id_caso IN ({lista})")).fetchall()
    return sorted({r[0] for r in rows})


# --- granularidade completa: transação e evento (pedido do Gabriel, 02/10) -----------------------------------------

COLS_TX = ["id_transacao", "id_cliente", "cd_gateway", "id_conta", "id_grupo_pedido", "id_transacao_gateway",
           "dt_transacao_utc", "cd_tipo_item", "cd_tipo_venda", "fl_recorrente", "nr_ciclo", "id_produto_casa",
           "nm_produto_casa", "nm_produto", "id_oferta", "nm_oferta", "cd_fonte_trafego", "qt_unidades", "vl_preco_usd",
           "vl_iva_usd", "vl_coletado_usd", "vl_taxa_gateway_usd", "vl_comissao_afiliado_usd", "vl_frete_cobrado_usd",
           "vl_cupom_desconto_usd", "ds_cupom", "cd_metodo_pagamento", "dt_atualizacao_utc"]
COLS_EV = ["id_evento", "id_transacao", "id_cliente", "cd_gateway", "id_grupo_pedido", "cd_tipo_evento", "dt_evento_utc",
           "vl_evento_usd", "vl_evento_iva_usd", "vl_multa_usd", "dt_carga_utc", "dt_atualizacao_utc"]
DATAS = {"dt_transacao_utc", "dt_evento_utc", "dt_carga_utc"}


def _upsert(conn, tabela: str, cols: list[str], linhas: list[dict]) -> None:
    if not linhas:
        return
    upd = ", ".join(f"{c} = VALUES({c})" for c in cols[1:])
    conn.execute(text(f"INSERT INTO {tabela} ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)}) "
                      f"ON DUPLICATE KEY UPDATE {upd}"), linhas)


def atualizar_transacoes(conn, ids_cliente: Iterable[str]) -> tuple[int, int]:
    """Grava todas as transações e eventos pós-venda desses clientes (upsert). Devolve (transações, eventos)."""
    ids = sorted({i for i in ids_cliente if i and "'" not in i})
    agora = datetime.now(UTC).replace(tzinfo=None)
    n_tx = n_ev = 0
    for i in range(0, len(ids), LOTE):
        lista = "','".join(ids[i:i + LOTE])
        tx = consulta(f"""SELECT t.id_transacao, t.id_cliente, t.cd_gateway, t.id_conta, t.id_grupo_pedido,
                                 t.id_transacao_gateway, t.dt_transacao_utc, t.cd_tipo_item, t.cd_tipo_venda, t.fl_recorrente,
                                 t.nr_ciclo, t.id_produto_casa, p.nm_produto_casa, t.nm_produto, t.id_oferta, t.nm_oferta,
                                 o.cd_fonte_trafego, t.qt_unidades, t.vl_preco_usd, t.vl_iva_usd, t.vl_coletado_usd,
                                 t.vl_taxa_gateway_usd, t.vl_comissao_afiliado_usd, t.vl_frete_cobrado_usd,
                                 t.vl_cupom_desconto_usd, t.ds_cupom, t.cd_metodo_pagamento
                          FROM fct_transacoes t
                          LEFT JOIN dim_oferta o ON o.id_oferta = t.id_oferta
                          LEFT JOIN dim_produto p ON p.id_produto_casa = t.id_produto_casa
                          WHERE t.dt_dia >= DATE '{DESDE}' AND coalesce(t.fl_teste, 0) = 0 AND t.id_cliente IN ('{lista}')""")
        ev = consulta(f"""SELECT e.id_evento, e.id_transacao, t.id_cliente, e.cd_gateway, t.id_grupo_pedido, e.cd_tipo_evento,
                                 e.dt_evento_utc, e.vl_evento_usd, e.vl_evento_iva_usd, e.vl_multa_usd,
                                 CAST(e._extracted_at AS VARCHAR) AS dt_carga_utc
                          FROM fct_eventos_pos_venda e
                          JOIN fct_transacoes t ON t.id_transacao = e.id_transacao
                          WHERE t.dt_dia >= DATE '{DESDE}' AND coalesce(t.fl_teste, 0) = 0 AND t.id_cliente IN ('{lista}')""")
        lt = [{**{c: (_dt(r.get(c)) if c in DATAS else _v(r.get(c))) for c in COLS_TX if c != "dt_atualizacao_utc"},
               "dt_atualizacao_utc": agora} for r in tx.to_dict("records")]
        le = [{**{c: (_dt(r.get(c)) if c in DATAS else _v(r.get(c))) for c in COLS_EV if c != "dt_atualizacao_utc"},
               "dt_atualizacao_utc": agora} for r in ev.to_dict("records")]
        _upsert(conn, "fct_cliente_transacao", COLS_TX, lt)
        _upsert(conn, "fct_cliente_evento", COLS_EV, le)
        n_tx += len(lt)
        n_ev += len(le)
    return n_tx, n_ev



def atualizar_nomes(conn, ids_cliente: Iterable[str]) -> int:
    """Nome do cliente (dim_cliente do lake) para o dashboard. No modo local, só se o recorte trouxer `dim_cliente`."""
    ids = sorted({i for i in ids_cliente if i and "'" not in i})
    agora = datetime.now(UTC).replace(tzinfo=None)
    n = 0
    for i in range(0, len(ids), LOTE):
        lista = "','".join(ids[i:i + LOTE])
        df = consulta(f"SELECT id_cliente, nm_cliente FROM dim_cliente WHERE id_cliente IN ('{lista}')")
        linhas = [{"id_cliente": r["id_cliente"], "nm_cliente": _v(r.get("nm_cliente")), "dt_atualizacao_utc": agora}
                  for r in df.to_dict("records")]
        if linhas:
            conn.execute(text("INSERT INTO dim_cliente (id_cliente, nm_cliente, dt_atualizacao_utc) VALUES "
                              "(:id_cliente, :nm_cliente, :dt_atualizacao_utc) ON DUPLICATE KEY UPDATE "
                              "nm_cliente = VALUES(nm_cliente), dt_atualizacao_utc = VALUES(dt_atualizacao_utc)"), linhas)
            n += len(linhas)
    return n
