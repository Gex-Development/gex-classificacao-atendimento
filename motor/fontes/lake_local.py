"""Modo local do lake (ambiente de backfill, deploy/local-backfill): o mesmo SQL do Athena rodando no DuckDB.

O recorte (scripts/recorte_lake.py) grava um parquet por tabela em LAKE_LOCAL_DIR, mais `<tabela>.timestamps.json`
com as colunas timestamp(6) exportadas como texto (o UNLOAD do Athena não aceita µs) — aqui elas voltam a TIMESTAMP.
Tradução: parâmetros "named" do awswrangler viram literais Trino → sqlglot (trino → duckdb) → ajustes pontuais.
O telefone em claro NÃO vem para a máquina: a CTE `cli_tel` do pedido_destino.sql é trocada pela tabela local
`cli_tel` (id_cliente, hs_telefone10, fl_telefone_10dig), calculada no Athena com a mesma regra.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import date, datetime
from pathlib import Path

import duckdb
import pandas as pd
import sqlglot

from motor.config import config

_local = threading.local()  # uma conexão DuckDB por thread (a Ficha consulta em paralelo)
ESQUEMAS = ("gex_db_prod_silver", "gex_db_prod_bronze")


def _dir() -> Path:
    return Path(config().lake_local_dir).expanduser()


def _conexao() -> duckdb.DuckDBPyConnection:
    cn = getattr(_local, "cn", None)
    if cn is not None:
        return cn
    cn = duckdb.connect()
    for sch in ESQUEMAS:
        cn.execute(f"CREATE SCHEMA IF NOT EXISTS {sch}")
    for arq in sorted(_dir().glob("*.parquet")):
        nome = arq.stem
        meta = arq.with_name(f"{nome}.timestamps.json")
        ts = json.loads(meta.read_text()) if meta.exists() else []
        troca = f" REPLACE ({', '.join(f'TRY_CAST({c} AS TIMESTAMP) AS {c}' for c in ts)})" if ts else ""
        corpo = f"SELECT *{troca} FROM read_parquet('{arq}')"
        cn.execute(f"CREATE OR REPLACE VIEW {nome} AS {corpo}")
        for sch in ESQUEMAS:
            cn.execute(f"CREATE OR REPLACE VIEW {sch}.{nome} AS SELECT * FROM main.{nome}")
    _local.cn = cn
    return cn


# ------------------------------------------------------------------------------------------ tradução


def _literal(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, datetime):
        return f"TIMESTAMP '{v.isoformat(sep=' ')}'"
    if isinstance(v, date):
        return f"DATE '{v.isoformat()}'"
    if isinstance(v, (list, tuple)):
        return "ARRAY[" + ", ".join(_literal(x) for x in v) + "]"
    return "'" + str(v).replace("'", "''") + "'"


def com_parametros(sql: str, params: dict | None) -> str:
    """Mesmo contrato do awswrangler paramstyle='named': `:nome` vira literal."""
    if not params:
        return sql
    for k in sorted(params, key=len, reverse=True):
        sql = re.sub(rf"(?<![:\w]):{k}\b", lambda _m, v=params[k]: _literal(v), sql)
    return sql


_CTE_CLI_TEL = re.compile(r"cli_tel AS \(.*?\n\),\n", re.S)


def _sem_comentarios(sql: str) -> str:
    return "\n".join(re.sub(r"--.*$", "", linha) for linha in sql.splitlines())


def traduzir(sql_trino: str) -> str:
    sql = _sem_comentarios(sql_trino)
    # 1) cli_tel vem pronta do recorte (sem telefone em claro)
    sql = _CTE_CLI_TEL.sub("cli_tel_hash AS (SELECT id_cliente, hs_telefone10, fl_telefone_10dig, count(*) OVER "
                           "(PARTITION BY hs_telefone10) AS qt_clientes_telefone FROM main.cli_tel),\n", sql, count=1)
    sql = re.sub(r"\bFROM cli_tel\b", "FROM cli_tel_hash", sql)
    # 2) array vazio tipado: ARRAY[] sem tipo quebra o contains no DuckDB
    sql = re.sub(r"CAST\(ARRAY\[\]\s+AS\s+ARRAY\(VARCHAR\)\)", "CAST([] AS VARCHAR[])", sql)
    out = sqlglot.transpile(sql, read="trino", write="duckdb")[0]
    # 3) ajustes que o sqlglot não cobre
    out = re.sub(r"\bJSON_FORMAT\(CAST\((\w+) AS JSON\)\)", r"CAST(TO_JSON(\1) AS VARCHAR)", out, flags=re.I)
    return out


def consulta(sql: str, params: dict | None = None) -> pd.DataFrame:
    q = traduzir(com_parametros(sql, params))
    return _conexao().execute(q).df()
