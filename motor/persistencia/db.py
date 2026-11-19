"""Engine SQLAlchemy do `gex_atendimento` (MySQL 8).

- DSN só de `config().gex_atendimento_dsn` (SecretStr); o valor nunca é impresso nem logado.
- `pool_pre_ping` para sobreviver a conexões derrubadas pelo RDS.
- Toda sessão roda em UTC (`SET time_zone='+00:00'`), princípio VIII da constituição.
"""

from functools import lru_cache

from sqlalchemy import Engine, create_engine, event


@lru_cache
def engine() -> Engine:
    from motor.config import config

    dsn = config().gex_atendimento_dsn.get_secret_value()
    if dsn.startswith("mysql://"):
        dsn = "mysql+pymysql://" + dsn.removeprefix("mysql://")
    eng = create_engine(dsn, pool_pre_ping=True, pool_recycle=300, pool_size=20, max_overflow=10, future=True,
                        connect_args={"connect_timeout": 20, "read_timeout": 120, "write_timeout": 120})
    if eng.dialect.name == "mysql":
        event.listen(eng, "connect", _sessao_utc)
    return eng


def _sessao_utc(dbapi_conn, _registro) -> None:
    cur = dbapi_conn.cursor()
    try:
        cur.execute("SET time_zone = '+00:00'")
    finally:
        cur.close()


def tx(eng_ou_conn):
    """Transação curta. Engine → abre e fecha; Connection já aberta (testes) → usa ela.

    Regra: nunca segurar transação aberta durante chamadas externas (Athena, Jev, LLM) — a conexão ociosa cai
    e trava outras escritas (ciclos 5 e 6).
    """
    from contextlib import nullcontext

    from sqlalchemy.engine import Engine

    return eng_ou_conn.begin() if isinstance(eng_ou_conn, Engine) else nullcontext(eng_ou_conn)
