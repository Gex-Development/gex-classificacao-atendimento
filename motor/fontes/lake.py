"""Leitura do data lake via Athena (somente leitura).

Regras (research R8): nunca e-mail ou telefone em claro no SQL — só hashes e códigos;
limite de bytes escaneados por consulta.
"""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import awswrangler as wr
import boto3
import pandas as pd

from motor.config import config

LIMITE_BYTES = 20 * 1024**3  # 20 GB por consulta: trava contra scan acidental


def _sessao() -> boto3.Session:
    c = config()
    return boto3.Session(profile_name=c.aws_profile, region_name=c.aws_region)


SQL_DIR = Path(__file__).parent / "sql"


def sql_do_arquivo(nome: str) -> str:
    return (SQL_DIR / nome).read_text()


def consulta(sql: str, params: dict | None = None) -> pd.DataFrame:
    """Roda SQL no Athena. Recusa se passar do limite de bytes (trava contra scan acidental).

    Com LAKE_MODO=duckdb (ambiente local de backfill), roda o MESMO SQL no DuckDB sobre o recorte em parquet
    (scripts/recorte_lake.py) — ver motor/fontes/lake_local.py.
    """
    c = config()
    if c.lake_modo == "duckdb":
        from motor.fontes import lake_local

        return lake_local.consulta(sql, params)
    df = wr.athena.read_sql_query(
        sql,
        database="gex_db_prod_silver",
        params=params,
        paramstyle="qmark" if isinstance(params, list) else "named",
        s3_output=c.athena_output,
        workgroup=c.athena_workgroup,
        ctas_approach=False,
        data_source="AwsDataCatalog",
        boto3_session=_sessao(),
        athena_query_wait_polling_delay=1.0,
    )
    lido = (df.query_metadata or {}).get("Statistics", {}).get("DataScannedInBytes", 0) if hasattr(df, "query_metadata") else 0
    if lido > LIMITE_BYTES:
        raise RuntimeError(f"consulta escaneou {lido / 1e9:.1f} GB, acima do limite de {LIMITE_BYTES / 1e9:.0f} GB")
    return df


def pedidos_por_chaves(ids_cliente: list[str], hs_telefones: list[str], codigos: list[str],
                       dt_ini: str, dt_fim: str, gateways: tuple[str, ...] = ("buygoods", "clickbank", "cartpanda")) -> pd.DataFrame:
    """Grupos de pedido que casam com qualquer chave (hashes ou códigos). Nunca recebe e-mail/telefone em claro."""
    return consulta(sql_do_arquivo("pedido_destino.sql"), {
        "gateways": list(gateways), "dt_ini": date.fromisoformat(dt_ini), "dt_fim": date.fromisoformat(dt_fim), "ids_cliente": ids_cliente,
        "hs_telefones": hs_telefones, "codigos": codigos, "todos": False})


def contagem_por_dia(desde: str = "2025-01-01",
                     gateways: tuple[str, ...] = ("buygoods", "clickbank", "cartpanda")) -> pd.DataFrame:
    """Linhas por plataforma e dia em eventos e transações (A5): detecta carga atrasada da silver."""
    return consulta(sql_do_arquivo("contagem_por_dia.sql"), {"desde": date.fromisoformat(desde),
                                                            "gateways": list(gateways)})


def grupos_com_evento_nos_dias(dias: list[str], lote: int = 250) -> pd.DataFrame:
    """Grupos de pedido com evento nos dias ('plataforma|AAAA-MM-DD') cuja contagem mudou."""
    partes = [consulta(sql_do_arquivo("eventos_dos_dias.sql"), {"dias": dias[i:i + lote]})
              for i in range(0, len(dias), lote)]
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=["cd_gateway", "id_grupo_pedido"])


def ultima_carga_eventos(dias: int = 7) -> datetime | None:
    """Última carga de `fct_eventos_pos_venda` (UTC). Uma consulta por ciclo (002, FR-009)."""
    df = consulta(sql_do_arquivo("ultima_carga_eventos.sql"), {"dt_ini": date.today() - timedelta(days=dias)})
    v = df.iloc[0]["dt_ultima_carga"] if len(df) else None
    if v is None or (isinstance(v, float) and v != v):
        return None
    dt = datetime.fromisoformat(str(v).replace("Z", "+00:00").replace(" UTC", ""))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
