from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text

from motor.persistencia import ciclo as ctl
from motor.persistencia.repositorio import gravar_com_historico, gravar_lote_com_historico, hs_linha, upsert

CAMPOS = ["ds_resposta", "vl_prob_sim", "vl_confianca", "js_probabilidades", "cd_faixa"]
CHAVE = ["id_mensagem", "cd_pergunta"]
COLS = """id_mensagem INTEGER, cd_pergunta TEXT, ds_resposta TEXT, vl_prob_sim REAL, vl_confianca REAL,
          js_probabilidades TEXT, cd_faixa TEXT, vl_custo_usd REAL, hs_linha TEXT"""


@pytest.fixture
def conn():
    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(text(f"CREATE TABLE fct_marca ({COLS}, PRIMARY KEY (id_mensagem, cd_pergunta))"))
        c.execute(
            text(f"CREATE TABLE hist_marca ({COLS}, dt_vigencia_ini TIMESTAMP, dt_vigencia_fim TIMESTAMP)")
        )
        c.execute(
            text(
                """CREATE TABLE ctl_ciclo (id_ciclo INTEGER PRIMARY KEY AUTOINCREMENT, dt_ini_utc TIMESTAMP,
                dt_fim_utc TIMESTAMP, id_mensagem_max INTEGER, dt_evento_max TIMESTAMP, qt_mensagens INTEGER,
                qt_casos INTEGER, qt_falhas INTEGER, vl_custo_usd REAL, cd_status TEXT)"""
            )
        )
        c.execute(
            text(
                """CREATE TABLE ctl_falha (id_falha INTEGER PRIMARY KEY AUTOINCREMENT, cd_alvo TEXT,
                id_alvo INTEGER, cd_etapa TEXT, ds_erro TEXT, qt_tentativas INTEGER, fl_resolvida INTEGER,
                dt_ultima_utc TIMESTAMP, UNIQUE (cd_alvo, id_alvo, cd_etapa))"""
            )
        )
        yield c


def _linha(**kw):
    d = {
        "id_mensagem": 10,
        "cd_pergunta": "B1",
        "ds_resposta": "sim",
        "vl_prob_sim": 0.94,
        "vl_confianca": 0.94,
        "js_probabilidades": {"sim": 0.94, "nao": 0.06},
        "cd_faixa": "alta",
        "vl_custo_usd": 0.001,
    }
    d.update(kw)
    return d


def test_hs_linha_deterministico():
    a = hs_linha(_linha(), CAMPOS)
    assert a == hs_linha(_linha(js_probabilidades={"nao": 0.06, "sim": 0.94}), CAMPOS)
    assert a == hs_linha(_linha(js_probabilidades='{"nao":0.06, "sim":0.94}'), CAMPOS)
    assert a == hs_linha(_linha(vl_prob_sim=Decimal("0.94")), CAMPOS)
    assert a == hs_linha(_linha(vl_custo_usd=9.9), CAMPOS)  # campo de controle fora do hash
    assert a != hs_linha(_linha(cd_faixa="a_confirmar"), CAMPOS)
    assert len(a) == 64


def _conta(conn, sql):
    return conn.execute(text(sql)).scalar()


def test_noop_quando_igual_e_historico_quando_muda(conn):
    t1, t2, t3 = datetime(2026, 9, 1), datetime(2026, 9, 2), datetime(2026, 9, 3)
    assert gravar_com_historico(conn, "fct_marca", "hist_marca", CHAVE, _linha(), CAMPOS, t1) is True
    assert (
        gravar_com_historico(conn, "fct_marca", "hist_marca", CHAVE, _linha(vl_custo_usd=0.5), CAMPOS, t2)
        is False
    )
    assert _conta(conn, "select count(*) from hist_marca") == 1
    assert _conta(conn, "select vl_custo_usd from fct_marca") == pytest.approx(0.001)  # no-op de verdade

    assert gravar_com_historico(
        conn, "fct_marca", "hist_marca", CHAVE, _linha(cd_faixa="a_confirmar"), CAMPOS, t3
    )
    assert _conta(conn, "select count(*) from fct_marca") == 1
    assert _conta(conn, "select cd_faixa from fct_marca") == "a_confirmar"
    hist = conn.execute(
        text("select cd_faixa, dt_vigencia_ini, dt_vigencia_fim from hist_marca order by dt_vigencia_ini")
    ).all()
    assert [h[0] for h in hist] == ["alta", "a_confirmar"]
    assert hist[0][2] is not None and hist[1][2] is None
    assert _conta(conn, "select count(*) from hist_marca where dt_vigencia_fim is null") == 1


def test_lote(conn):
    linhas = [_linha(id_mensagem=i) for i in range(1, 6)]
    assert gravar_lote_com_historico(conn, "fct_marca", "hist_marca", CHAVE, linhas, CAMPOS) == 5
    linhas[2] = _linha(id_mensagem=3, ds_resposta="nao", vl_prob_sim=0.1)
    assert gravar_lote_com_historico(conn, "fct_marca", "hist_marca", CHAVE, linhas, CAMPOS) == 1
    assert _conta(conn, "select count(*) from hist_marca") == 6


def test_upsert_idempotente(conn):
    ln = {k: v for k, v in _linha().items()}
    upsert(conn, "fct_marca", CHAVE, [ln])
    upsert(conn, "fct_marca", CHAVE, [ln | {"ds_resposta": "nao"}])
    assert _conta(conn, "select count(*) from fct_marca") == 1
    assert _conta(conn, "select ds_resposta from fct_marca") == "nao"


def test_identificador_invalido(conn):
    with pytest.raises(ValueError):
        upsert(conn, "fct_marca; drop table x", CHAVE, [_linha()])


def test_ciclo_marca_dagua(conn):
    assert ctl.ultima_marca_dagua(conn) == ctl.MarcaDagua(None, None)
    c1 = ctl.abrir_ciclo(conn)
    ctl.fechar_ciclo(conn, c1, "ok", marca=ctl.MarcaDagua(100, datetime(2026, 9, 1, 12)), qt_mensagens=5)
    c2 = ctl.abrir_ciclo(conn)
    ctl.fechar_ciclo(conn, c2, "falhou", marca=ctl.MarcaDagua(200, datetime(2026, 9, 2)))
    ctl.abrir_ciclo(conn)  # rodando (morto no meio)
    assert ctl.ultima_marca_dagua(conn) == ctl.MarcaDagua(100, datetime(2026, 9, 1, 12))
    with pytest.raises(ValueError):
        ctl.fechar_ciclo(conn, c2, "rodando", marca=ctl.MarcaDagua(None, None))  # type: ignore[arg-type]


def test_falhas(conn):
    f1 = ctl.registrar_falha(
        conn, "mensagem", 42, "sensor", RuntimeError("mysql+pymysql://u:segredo@h/db caiu")
    )
    f1b = ctl.registrar_falha(conn, "mensagem", 42, "sensor", "de novo")
    assert f1 == f1b
    ctl.registrar_falha(conn, "caso", 7, "regras", "x")
    pend = ctl.falhas_pendentes(conn)
    assert len(pend) == 2 and pend[0].qt_tentativas == 2
    ctl.resolver_falha(conn, f1)
    assert [f.id_alvo for f in ctl.falhas_pendentes(conn)] == [7]
    # reincidência de falha resolvida reabre a mesma linha (UNIQUE alvo+etapa)
    assert ctl.registrar_falha(conn, "mensagem", 42, "sensor", "voltou") == f1
    assert len(ctl.falhas_pendentes(conn)) == 2


def test_limpar_erro_mascara_segredos():
    s = ctl.limpar_erro("falhou mysql+pymysql://user:senha123@host:3306/db Bearer sk-or-v1-abc")
    assert "senha123" not in s and "sk-or-v1-abc" not in s
