"""Modo local do lake (DuckDB sobre parquet): o SQL do Athena roda igual, com dados sintéticos (sem PII)."""

import json
from datetime import date, datetime
from types import SimpleNamespace

import pandas as pd
import pytest

from motor.fontes import lake_local
from motor.fontes.lake import sql_do_arquivo


@pytest.fixture()
def lake_dir(tmp_path, monkeypatch):
    ts = lambda s: s  # noqa: E731  (timestamps exportados como texto, como o recorte faz)
    tx = pd.DataFrame([
        dict(id_transacao="t1", cd_gateway="buygoods", id_grupo_pedido="G1", id_transacao_gateway="AAA111",
             dt_transacao_utc=ts("2026-09-10 10:00:00.123456"), dt_dia=date(2026, 9, 10), cd_tipo_item="front",
             id_produto_casa="sodatide", id_cliente="c1", vl_coletado_usd=100.0, fl_teste=0,
             _extracted_at=ts("2026-09-11 00:00:00.000000")),
        dict(id_transacao="t2", cd_gateway="buygoods", id_grupo_pedido="G1", id_transacao_gateway="AAA222",
             dt_transacao_utc=ts("2026-09-10 10:05:00.000000"), dt_dia=date(2026, 9, 10), cd_tipo_item="upsell_1",
             id_produto_casa="sodatide", id_cliente="c1", vl_coletado_usd=50.0, fl_teste=0,
             _extracted_at=ts("2026-09-11 00:00:00.000000")),
        dict(id_transacao="t3", cd_gateway="buygoods", id_grupo_pedido="G2", id_transacao_gateway="BBB333",
             dt_transacao_utc=ts("2026-09-12 09:00:00.000000"), dt_dia=date(2026, 9, 12), cd_tipo_item="front",
             id_produto_casa="gelagen", id_cliente="c2", vl_coletado_usd=200.0, fl_teste=0,
             _extracted_at=ts("2026-09-13 00:00:00.000000")),
    ])
    tx["vl_coletado_usd"] = tx["vl_coletado_usd"].astype("float64")
    tx["nm_produto"] = ["Sodatide 6 Bottles", "Sodatide 3 Bottles (Upgrade)", "Gelagen 3 Bottles"]
    ev = pd.DataFrame([
        dict(id_evento="e1", id_transacao="t1", cd_gateway="buygoods", cd_tipo_evento="refund_total",
             dt_evento_utc=ts("2026-09-15 12:00:00.000000"), dt_dia=date(2026, 9, 15), vl_evento_usd=92.0,
             vl_evento_iva_usd=8.0, _extracted_at=ts("2026-09-16 00:00:00.000000")),
        dict(id_evento="e2", id_transacao="t2", cd_gateway="buygoods", cd_tipo_evento="refund_total",
             dt_evento_utc=ts("2026-09-15 12:01:00.000000"), dt_dia=date(2026, 9, 15), vl_evento_usd=46.0,
             vl_evento_iva_usd=4.0, _extracted_at=ts("2026-09-16 00:00:00.000000")),
    ])
    tabelas = {
        "fct_transacoes": (tx, ["dt_transacao_utc", "_extracted_at"]),
        "fct_eventos_pos_venda": (ev, ["dt_evento_utc", "_extracted_at"]),
        "cli_tel": (pd.DataFrame([dict(id_cliente="c2", hs_telefone10="h2", fl_telefone_10dig=True)]), []),
        "dim_produto": (pd.DataFrame([dict(id_produto_casa="sodatide", nm_produto_casa="SodaTide")]), []),
        "tb_bronze_buygoods_orders_raw": (pd.DataFrame([dict(
            order_id_global="AAA111", year_month="2026-09", _extracted_at="2026-09-16 00:00:00.000000",
            notes=json.dumps([{"text": "Order refunded by Maria Souza (agent)", "author": "Maria Souza",
                               "created_at": "2026-09-15 08:00:00"},
                              {"text": "customer note", "author": "System", "created_at": "2026-09-14 08:00:00"}]))]),
            ["_extracted_at"]),
    }
    for nome, (df, cols_ts) in tabelas.items():
        df.to_parquet(tmp_path / f"{nome}.parquet", index=False)
        (tmp_path / f"{nome}.timestamps.json").write_text(json.dumps(cols_ts))
    monkeypatch.setattr(lake_local, "config", lambda: SimpleNamespace(lake_local_dir=str(tmp_path)))
    lake_local._local.__dict__.pop("cn", None)
    yield tmp_path
    lake_local._local.__dict__.pop("cn", None)


PARAMS = {"gateways": ["buygoods", "clickbank", "cartpanda"], "dt_ini": date(2026, 9, 1), "dt_fim": date(2026, 9, 30),
          "ids_cliente": [], "hs_telefones": [], "codigos": [], "todos": False}


def test_pedido_por_cliente_soma_estorno_com_imposto(lake_dir):
    df = lake_local.consulta(sql_do_arquivo("pedido_destino.sql"), {**PARAMS, "ids_cliente": ["c1"]})
    assert len(df) == 1
    r = df.iloc[0]
    assert r["id_grupo_pedido"] == "G1" and r["id_produto_casa"] == "sodatide" and r["nm_produto_casa"] == "SodaTide"
    assert float(r["vl_em_jogo_usd"]) == 150.0
    assert float(r["vl_estornado_usd"]) == 138.0 and float(r["vl_estornado_iva_usd"]) == 12.0
    assert float(r["vl_estornado_total_usd"]) == 150.0 and r["cd_desfecho_financeiro"] == "estorno_total"
    assert json.loads(r["ids_pedido_citavel"]) == ["AAA111", "AAA222"]
    ev = json.loads(r["eventos"])
    assert [e["id_evento"] for e in ev] == ["e1", "e2"]
    assert float(ev[-1]["pc_estornado_acumulado"]) == 1.0
    assert r["dt_compra_utc"] == datetime(2026, 9, 10, 10, 0, 0, 123456)  # µs preservados (texto → TIMESTAMP)


def test_pedido_por_codigo_com_sufixo_e_telefone(lake_dir):
    por_cod = lake_local.consulta(sql_do_arquivo("pedido_destino.sql"), {**PARAMS, "codigos": ["AAA222"]})
    assert list(por_cod["id_grupo_pedido"]) == ["G1"]
    por_tel = lake_local.consulta(sql_do_arquivo("pedido_destino.sql"), {**PARAMS, "hs_telefones": ["h2"]})
    assert list(por_tel["id_grupo_pedido"]) == ["G2"]
    assert por_tel.iloc[0]["cd_desfecho_financeiro"] == "sem_estorno"


def test_janela_de_compra_e_listas_vazias(lake_dir):
    fora = lake_local.consulta(sql_do_arquivo("pedido_destino.sql"),
                               {**PARAMS, "ids_cliente": ["c1"], "dt_ini": date(2026, 9, 11), "dt_fim": date(2026, 9, 30)})
    assert fora.empty
    todos = lake_local.consulta(sql_do_arquivo("pedido_destino.sql"), {**PARAMS, "todos": True})
    assert sorted(todos["id_grupo_pedido"]) == ["G1", "G2"]


def test_autor_estorno_notas(lake_dir):
    df = lake_local.consulta(sql_do_arquivo("autor_estorno.sql"),
                             {"ym_ini": "2026-06", "ym_fim": "2026-09", "pedidos": ["AAA111"], "todos": False})
    assert len(df) == 1
    r = df.iloc[0]
    assert r["nm_executor"] == "Maria Souza" and r["id_pedido_base"] == "AAA111" and r["nr_ordem_nota"] == 1


def test_parametros_nao_mexem_em_nomes_parecidos():
    sql = lake_local.com_parametros("SELECT :a, :ab FROM t WHERE x = :a", {"a": 1, "ab": [1, 2]})
    assert sql == "SELECT 1, ARRAY[1, 2] FROM t WHERE x = 1"


def test_itens_do_pedido_para_a_pergunta_de_vinculo(lake_dir):
    """C14 (01/10, caso 005): o pedido traz todos os itens, o upsell incluso."""
    import json

    df = lake_local.consulta(sql_do_arquivo("pedido_destino.sql"), {
        "gateways": ["buygoods"], "dt_ini": date(2026, 9, 1), "dt_fim": date(2026, 9, 30),
        "ids_cliente": ["c1"], "hs_telefones": [], "codigos": [], "todos": False})
    itens = json.loads(df.iloc[0]["itens"])
    assert itens == ["front: Sodatide 6 Bottles (US$ 100.00)", "upsell_1: Sodatide 3 Bottles (Upgrade) (US$ 50.00)"]
