"""Recorte do data lake para o ambiente local de backfill (deploy/local-backfill), SOMENTE LEITURA.

Exporta do Athena para parquet em `LAKE_LOCAL_DIR` (padrão ~/gex-lake-local, fora do repositório) as tabelas que
o motor lê (pedido_destino.sql, autor_estorno.sql, motor/prova/resumo_pedido.py):
  silver: fct_transacoes, fct_eventos_pos_venda (gateways do escopo, desde 2025-01-01), dim_oferta, dim_produto,
          fct_fulfillment (gateways do escopo)
  cli_tel: SÓ (id_cliente, hs_telefone10, fl_telefone_10dig) calculado no Athena com a MESMA regra do pedido_destino.sql —
           o telefone em claro da dim_cliente não sai do lake
  bronze:  tb_bronze_buygoods_orders_raw → só o snapshot mais recente de cada pedido com notes
           (order_id_global, notes, _extracted_at, year_month) — o que o autor_estorno.sql usa
Usa UNLOAD (parquet direto no S3 do Athena) e baixa os arquivos. Uso: `uv run python scripts/recorte_lake.py [--so tabela]`.
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path

import awswrangler as wr

from motor.config import config
from motor.fontes.lake import _sessao

G = "('buygoods','clickbank','cartpanda')"
DESDE = "2025-01-01"

TABELAS: dict[str, str] = {
    "fct_transacoes": f"SELECT * FROM gex_db_prod_silver.fct_transacoes WHERE cd_gateway IN {G} AND dt_dia >= DATE '{DESDE}'",
    "fct_eventos_pos_venda": f"SELECT * FROM gex_db_prod_silver.fct_eventos_pos_venda WHERE cd_gateway IN {G} AND dt_dia >= DATE '{DESDE}'",
    "dim_oferta": "SELECT * FROM gex_db_prod_silver.dim_oferta",
    "dim_produto": "SELECT * FROM gex_db_prod_silver.dim_produto",
    "fct_fulfillment": f"SELECT * FROM gex_db_prod_silver.fct_fulfillment WHERE cd_gateway IN {G}",
    "cli_tel": """
        SELECT id_cliente, hs_telefone10, fl_telefone_10dig FROM (
            SELECT c.id_cliente,
                   CASE WHEN d.dig = '' OR regexp_like(d.dig, '^0+$') THEN NULL
                        ELSE lower(to_hex(sha256(to_utf8(substr(d.dig, greatest(length(d.dig) - 9, 1)))))) END AS hs_telefone10,
                   length(d.dig) >= 10 AS fl_telefone_10dig
            FROM gex_db_prod_silver.dim_cliente c
            CROSS JOIN UNNEST(ARRAY[regexp_replace(coalesce(c.ds_telefone, ''), '[^0-9]', '')]) AS d (dig)
        ) x WHERE hs_telefone10 IS NOT NULL""",
    # nome do cliente para o dashboard (decisão do Gabriel em 02/10); e-mail e telefone em claro continuam fora
    "dim_cliente": "SELECT id_cliente, nm_cliente FROM gex_db_prod_silver.dim_cliente",
    "tb_bronze_buygoods_orders_raw": """
        SELECT order_id_global, notes, _extracted_at, year_month FROM (
            SELECT order_id_global, notes, _extracted_at, year_month,
                   row_number() OVER (PARTITION BY order_id_global ORDER BY _extracted_at DESC) rn
            FROM gex_db_prod_bronze.tb_bronze_buygoods_orders_raw
            WHERE year_month >= '2025-01' AND notes IS NOT NULL AND notes NOT IN ('', '[]')
        ) x WHERE rn = 1""",
}


def _colunas(schema: str, tabela: str) -> list[tuple[str, str]]:
    df = wr.athena.read_sql_query(
        f"SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = '{schema}' "
        f"AND table_name = '{tabela}' ORDER BY ordinal_position",
        database=schema, s3_output=config().athena_output, workgroup=config().athena_workgroup,
        ctas_approach=False, boto3_session=_sessao())
    return list(df.itertuples(index=False, name=None))


def _sem_timestamp6(sql: str, cols: list[tuple[str, str]]) -> tuple[str, list[str]]:
    """UNLOAD em parquet não aceita timestamp(6): exporta como texto e o DuckDB converte de volta (sem perder µs)."""
    ts = [c for c, t in cols if t.startswith("timestamp")]
    lista = ", ".join(f'CAST("{c}" AS VARCHAR) AS "{c}"' if c in ts else f'"{c}"' for c, _ in cols)
    return f"SELECT {lista} FROM ({sql}) q", ts


def exportar(nome: str, sql: str, destino: Path) -> tuple[int, int]:
    c = config()
    schema = "gex_db_prod_bronze" if nome.startswith("tb_bronze") else "gex_db_prod_silver"
    if nome in ("cli_tel", "dim_cliente"):  # só as colunas pedidas (sem e-mail/telefone em claro)
        ts: list[str] = []
    elif nome.startswith("tb_bronze"):
        sql, ts = f"SELECT order_id_global, notes, CAST(_extracted_at AS VARCHAR) AS _extracted_at, year_month FROM ({sql}) q", ["_extracted_at"]
    else:
        sql, ts = _sem_timestamp6(sql, _colunas(schema, nome))
    s3 = c.athena_output.rstrip("/") + f"/gex-recorte-local/{nome}/{uuid.uuid4().hex}/"
    sess = _sessao()
    q = wr.athena.unload(sql=sql, path=s3, file_format="PARQUET", compression="snappy", database="gex_db_prod_silver",
                         workgroup=c.athena_workgroup, boto3_session=sess)
    lido = int((q.raw_payload or {}).get("Statistics", {}).get("DataScannedInBytes", 0)) if hasattr(q, "raw_payload") else 0
    # a pasta do UNLOAD também tem o manifest (.csv) e o .metadata do Athena: lê só os arquivos de dados
    arquivos = [o for o in wr.s3.list_objects(s3, boto3_session=sess) if not o.endswith((".csv", ".metadata"))]
    df = wr.s3.read_parquet(path=arquivos, boto3_session=sess)
    destino.mkdir(parents=True, exist_ok=True)
    arq = destino / f"{nome}.parquet"
    df.to_parquet(arq, index=False)
    (destino / f"{nome}.timestamps.json").write_text(json.dumps(ts))  # colunas a converter de volta no DuckDB
    # a cópia do UNLOAD fica no bucket de resultados do Athena (igual aos resultados de qualquer consulta):
    # o usuário gabriel-claude não tem s3:DeleteObject — limpeza depende do lifecycle do bucket / do Davi
    return len(df), lido


def main() -> None:
    destino = Path(config().lake_local_dir).expanduser()
    so = sys.argv[sys.argv.index("--so") + 1] if "--so" in sys.argv else None
    total = 0
    for nome, sql in TABELAS.items():
        if so and nome != so:
            continue
        t0 = time.monotonic()
        n, lido = exportar(nome, sql, destino)
        total += lido
        mb = (destino / f"{nome}.parquet").stat().st_size / 1e6
        print(f"{nome}: {n:,} linhas · {mb:.1f} MB local · {lido / 1e9:.2f} GB escaneados · {time.monotonic() - t0:.0f}s", flush=True)
    print(f"total escaneado: {total / 1e9:.2f} GB (~US$ {total / 1e12 * 5:.2f} no Athena) → {destino}")


if __name__ == "__main__":
    main()
