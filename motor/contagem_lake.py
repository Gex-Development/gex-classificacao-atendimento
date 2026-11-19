"""Carga atrasada da silver (revisão caso a caso, A5, 01/10/2026).

A marca d'água do relógio do dinheiro e da busca contínua do pedido é o `_extracted_at` (hora da extração na origem).
Quando a silver atrasa, a linha chega depois com `_extracted_at` antigo, anterior à marca, e nunca seria vista: os
estornos da BuyGoods de 30/09 entraram em 01/10 22:54 UTC com `_extracted_at` de 01/10 00:19. Aqui o motor compara a
contagem de linhas por plataforma e dia com a do ciclo anterior (`ctl_lake_contagem`): dia que mudou = dado novo.
Na 1ª vez (tabela vazia) só grava a base, sem disparar nada.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import text


def dias_mudados(conn, df) -> dict[str, set[tuple[str, str]]]:
    """{tabela: {(plataforma, 'AAAA-MM-DD')}} dos dias cuja contagem mudou (ou apareceu) desde o último registro."""
    antes = {(r[0], r[1], str(r[2])[:10]): int(r[3]) for r in conn.execute(text(
        "SELECT cd_tabela, cd_gateway, dt_dia, qt_linhas FROM ctl_lake_contagem"))}
    out: dict[str, set[tuple[str, str]]] = {"eventos": set(), "transacoes": set()}
    if not antes:
        return out
    for tab, gw, dia, qt in zip(df["cd_tabela"], df["cd_gateway"], df["dt_dia"], df["qt_linhas"], strict=True):
        if antes.get((tab, gw, str(dia)[:10])) != int(qt):
            out.setdefault(tab, set()).add((gw, str(dia)[:10]))
    return out


def gravar_contagens(conn, df, agora: datetime | None = None) -> int:
    agora = (agora or datetime.now(UTC)).replace(tzinfo=None)
    linhas = [{"t": t, "g": g, "d": str(d)[:10], "q": int(q), "a": agora}
              for t, g, d, q in zip(df["cd_tabela"], df["cd_gateway"], df["dt_dia"], df["qt_linhas"], strict=True)]
    sql = ("INSERT INTO ctl_lake_contagem (cd_tabela, cd_gateway, dt_dia, qt_linhas, dt_registro_utc) "
           "VALUES (:t, :g, :d, :q, :a) ")
    sql += ("ON DUPLICATE KEY UPDATE qt_linhas = VALUES(qt_linhas), dt_registro_utc = VALUES(dt_registro_utc)"
            if conn.dialect.name == "mysql" else
            "ON CONFLICT (cd_tabela, cd_gateway, dt_dia) DO UPDATE SET qt_linhas = excluded.qt_linhas, "
            "dt_registro_utc = excluded.dt_registro_utc")
    for i in range(0, len(linhas), 1000):
        conn.execute(text(sql), linhas[i:i + 1000])
    return len(linhas)
