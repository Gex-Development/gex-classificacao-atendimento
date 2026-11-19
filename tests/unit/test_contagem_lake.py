"""Carga atrasada da silver (A5, 01/10): dia cuja contagem mudou é dado novo, mesmo com _extracted_at antigo."""

from datetime import datetime

import pandas as pd
from sqlalchemy import create_engine, text

from motor.contagem_lake import dias_mudados, gravar_contagens
from motor.identificacao.etapa import _em_dia_novo


def _conn():
    c = create_engine("sqlite://").connect()
    c.execute(text("CREATE TABLE ctl_lake_contagem (cd_tabela TEXT, cd_gateway TEXT, dt_dia TEXT, qt_linhas INT, "
                   "dt_registro_utc TIMESTAMP, PRIMARY KEY (cd_tabela, cd_gateway, dt_dia))"))
    return c


def _df(linhas):
    return pd.DataFrame(linhas, columns=["cd_tabela", "cd_gateway", "dt_dia", "qt_linhas"])


def test_primeira_vez_so_grava_a_base():
    c = _conn()
    df = _df([("eventos", "buygoods", "2026-09-30", 10)])
    assert dias_mudados(c, df) == {"eventos": set(), "transacoes": set()}
    assert gravar_contagens(c, df, datetime(2026, 10, 1)) == 1


def test_caso_006_estornos_atrasados_de_30_09():
    c = _conn()
    gravar_contagens(c, _df([("eventos", "buygoods", "2026-09-30", 10), ("eventos", "clickbank", "2026-09-30", 11)]))
    novo = _df([("eventos", "buygoods", "2026-09-30", 2791), ("eventos", "clickbank", "2026-09-30", 11),
                ("transacoes", "buygoods", "2026-10-01", 5)])
    assert dias_mudados(c, novo) == {"eventos": {("buygoods", "2026-09-30")}, "transacoes": {("buygoods", "2026-10-01")}}
    gravar_contagens(c, novo)
    assert dias_mudados(c, novo) == {"eventos": set(), "transacoes": set()}


def test_busca_continua_aceita_pedido_de_dia_novo():
    r = {"cd_gateway": "buygoods", "dt_compra_utc": "2026-09-29 23:30:00", "eventos": None}
    assert _em_dia_novo(r, {("buygoods", "2026-09-30")})  # ±1 dia: a partição pode não ser o dia UTC
    assert not _em_dia_novo(r, {("buygoods", "2026-09-25")})
    com_evento = {"cd_gateway": "buygoods", "dt_compra_utc": "2026-08-01 10:00:00",
                  "eventos": '[{"dt_evento_utc": "2026-09-30 02:13:00"}]'}
    assert _em_dia_novo(com_evento, {("buygoods", "2026-09-30")}) and not _em_dia_novo(com_evento, None)
