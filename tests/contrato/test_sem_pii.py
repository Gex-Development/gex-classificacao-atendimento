"""Gate de PII (constituição VII, SC-010): nada de e-mail/telefone de cliente nem texto de mensagem no banco.

Roda contra o gex_atendimento real (somente leitura). Pula se o banco não estiver acessível.
"""

import re

import pytest
from sqlalchemy import text

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
FONE = re.compile(r"\+?\d[\d\s().-]{9,}\d")
DATA = re.compile(r"\d{4}-\d{2}-\d{2}[T ]?[\d:.]*(?:Z|[+-]\d{2}:?\d{2})?")
PERMITIDO = {("dim_agente", "ds_email")}  # e-mail interno do agente, não é PII de cliente
NOMES_PROIBIDOS = re.compile(r"(^|_)(email|telefone|phone|texto|conteudo|content|mensagem_txt|nm_cliente)($|_)")


@pytest.fixture(scope="module")
def conn():
    try:
        from motor.persistencia.db import engine

        c = engine().connect()
        c.execute(text("select 1"))
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"banco indisponível: {type(e).__name__}")
    yield c
    c.close()


def _colunas(conn):
    return conn.execute(text(
        "select table_name, column_name, data_type from information_schema.columns "
        "where table_schema = database() and table_name <> 'goose_db_version'")).fetchall()


def test_schema_sem_colunas_de_pii(conn):
    ruins = [(t, c) for t, c, _ in _colunas(conn)
             if NOMES_PROIBIDOS.search(c.lower()) and (t, c) not in PERMITIDO and not c.startswith(("fl_", "hs_"))]
    assert not ruins, f"colunas com cara de PII: {ruins}"


def test_amostra_sem_email_nem_telefone(conn):
    achados = []
    for t, c, tipo in _colunas(conn):
        if (t, c) in PERMITIDO or tipo not in ("varchar", "text", "json", "longtext", "mediumtext"):
            continue
        for (v,) in conn.execute(text(f"select `{c}` from `{t}` where `{c}` is not null limit 200")):
            s = DATA.sub("", str(v))  # datas ISO não são telefone
            if EMAIL.search(s) or (FONE.search(s) and not c.startswith(("hs_", "id_", "js_prob", "cd_versao"))):
                achados.append((t, c))
                break
    assert not achados, f"valores com cara de e-mail/telefone: {achados}"
