"""Prepara o `gex_atendimento` LOCAL (MySQL do docker-compose de deploy/local-backfill).

1. Aplica todas as migrations (goose) no MySQL local.
2. Copia do RDS (SOMENTE LEITURA) as tabelas de catálogo/parâmetro `cat_*` — o motor precisa delas para rodar.
   As tabelas de dados (dim_*, fct_*, hist_*, ctl_*) começam vazias: o backfill local preenche.
Destino: GEX_ATENDIMENTO_DSN (o .env apontando para o local, porta 53306). Origem: GEX_ATENDIMENTO_DSN_PROD.
Uso: `uv run python scripts/prepara_destino_local.py`
"""

from __future__ import annotations

import os
import subprocess
import urllib.parse as u

from sqlalchemy import create_engine, inspect, text

from motor.config import RAIZ, config


def _goose_dsn(dsn: str) -> str:
    p = u.urlparse(dsn.replace("mysql+pymysql://", "mysql://"))
    return (f"{u.unquote(p.username or '')}:{u.unquote(p.password or '')}@tcp({p.hostname}:{p.port or 3306})"
            f"{p.path}?parseTime=true&multiStatements=true")


def main() -> None:
    c = config()
    destino = c.gex_atendimento_dsn.get_secret_value()
    if "53306" not in destino:
        raise SystemExit("GEX_ATENDIMENTO_DSN não aponta para o MySQL LOCAL (porta 53306) — nada foi feito")
    if not c.gex_atendimento_dsn_prod:
        raise SystemExit("defina GEX_ATENDIMENTO_DSN_PROD (origem dos catálogos, somente leitura)")
    subprocess.run(["goose", "-dir", str(RAIZ / "db/migrations"), "mysql", _goose_dsn(destino), "up"], check=True,
                   env={**os.environ})
    orig = create_engine(c.gex_atendimento_dsn_prod.get_secret_value())
    dest = create_engine(destino)
    tabelas = [t for t in inspect(orig).get_table_names() if t.startswith("cat_")]
    with orig.connect() as o, dest.begin() as d:
        for t in tabelas:
            rows = [dict(r._mapping) for r in o.execute(text(f"SELECT * FROM `{t}`"))]
            d.execute(text(f"DELETE FROM `{t}`"))
            if rows:
                cols = list(rows[0])
                d.execute(text(f"INSERT INTO `{t}` ({', '.join(f'`{x}`' for x in cols)}) VALUES "
                               f"({', '.join(':' + x for x in cols)})"), rows)
            print(f"{t}: {len(rows)} linhas copiadas")


if __name__ == "__main__":
    main()
