"""`motor saude`: confere as dependências externas sem escrever nada."""

from collections.abc import Callable

import httpx

from motor.config import config


def _chatwoot() -> str:
    import psycopg

    with psycopg.connect(config().chatwoot_dsn.get_secret_value(), connect_timeout=15) as cn:
        cn.read_only = True
        n = cn.execute(
            "select count(*) from inboxes where account_id = %s", (config().chatwoot_account_id,)
        ).fetchone()[0]
    return f"ok (read-only, {n} caixas na conta {config().chatwoot_account_id})"


def _mysql() -> str:
    from sqlalchemy import create_engine, text

    eng = create_engine(config().gex_atendimento_dsn.get_secret_value(), pool_pre_ping=True)
    with eng.connect() as cn:
        db = cn.execute(text("select database()")).scalar()
    return f"ok (database {db})"


def _athena() -> str:
    from motor.fontes.lake import consulta

    df = consulta("select 1 as ok")
    return f"ok ({len(df)} linha)"


def _openrouter() -> str:
    r = httpx.get(
        "https://openrouter.ai/api/v1/key",
        headers={"Authorization": f"Bearer {config().openrouter_api_key.get_secret_value()}"},
        timeout=20,
    )
    r.raise_for_status()
    d = r.json()["data"]
    return f"ok (limite US$ {d.get('limit')}, restante US$ {d.get('limit_remaining')})"


CHECAGENS: dict[str, Callable[[], str]] = {
    "chatwoot": _chatwoot,
    "mysql": _mysql,
    "athena": _athena,
    "openrouter": _openrouter,
}


def rodar() -> bool:
    tudo_ok = True
    for nome, fn in CHECAGENS.items():
        try:
            print(f"{nome:<11} {fn()}")
        except Exception as e:  # noqa: BLE001 — relatório de saúde mostra qualquer falha
            tudo_ok = False
            print(f"{nome:<11} FALHOU: {type(e).__name__}: {str(e)[:160]}")
    return tudo_ok
