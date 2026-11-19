"""Parâmetros de regra (`cat_parametro`), lidos uma vez por processo. Sem a tabela ou sem a linha, vale o padrão."""

from __future__ import annotations

from functools import lru_cache

from sqlalchemy import text


@lru_cache
def _todos() -> dict[str, float]:
    from motor.persistencia.db import engine

    try:
        with engine().connect() as c:
            return {r[0]: float(r[1]) for r in c.execute(text("SELECT cd_parametro, vl_parametro FROM cat_parametro"))}
    except Exception:  # noqa: BLE001 — testes sem banco: usa o padrão
        return {}


def parametro(nome: str, padrao: float) -> float:
    return _todos().get(nome, padrao)
