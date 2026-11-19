"""Backfill no ambiente LOCAL (deploy/local-backfill), em blocos de UM DIA, retomável.

Roda o ciclo normal do motor (motor.pipeline: espelho → ficha → casos → sensor → valor_oferta → fechamento → extrato)
com o teto de cada ciclo no último message.id de cada dia. O ponto de retomada é a própria marca d'água do
ctl_ciclo: se cair no meio, rodar de novo continua de onde parou (dia e mensagem), sem refazer o que fechou.

Travas: só roda com o .env apontando para os bancos LOCAIS (Chatwoot 55432, MySQL 53306) — nunca escreve no RDS.
Uso:
  uv run python scripts/backfill_local.py --inicio 2026-09-01 --fim 2026-09-01     # 1 dia (teste)
  uv run python scripts/backfill_local.py --dias 30                                   # últimos 30 dias
"""

from __future__ import annotations

import argparse
import time
from datetime import UTC, date, datetime, timedelta

from motor.config import config


def _travas() -> None:
    c = config()
    if "53306" not in c.gex_atendimento_dsn.get_secret_value():
        raise SystemExit("GEX_ATENDIMENTO_DSN não é o MySQL local (53306): o backfill local NÃO escreve no RDS")
    if "55432" not in c.chatwoot_dsn.get_secret_value():
        raise SystemExit("CHATWOOT_DSN não é o Postgres local (55432): rode o recorte do Chatwoot antes")
    if c.lake_modo != "duckdb":
        print("aviso: LAKE_MODO=athena — a Ficha vai consultar o Athena (mais lento); o normal aqui é duckdb")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int, default=30)
    ap.add_argument("--inicio")
    ap.add_argument("--fim")
    ap.add_argument("--lote", type=int, default=5000)
    a = ap.parse_args()
    _travas()

    import motor.pipeline  # noqa: F401  (registra as etapas)
    from motor.ciclo import rodar
    from motor.fontes import chatwoot
    from motor.persistencia import ciclo as ctl
    from motor.persistencia.db import engine

    from sqlalchemy import text

    hoje = datetime.now(UTC).date()
    inicio = date.fromisoformat(a.inicio) if a.inicio else hoje - timedelta(days=a.dias)
    fim = date.fromisoformat(a.fim) if a.fim else hoje
    eng = engine()
    # checkpoint POR DIA (a marca d'água global não serve: processar o dia 29 antes do dia 5 marcaria o 5 como feito)
    with eng.begin() as conn:
        conn.execute(text("""CREATE TABLE IF NOT EXISTS ctl_backfill_dia (
            dt_dia DATE PRIMARY KEY, id_ultimo BIGINT NOT NULL, id_teto BIGINT NOT NULL,
            cd_status VARCHAR(12) NOT NULL, dt_fim_utc DATETIME(3) NULL)"""))
    dia = inicio
    t_total = time.monotonic()
    while dia <= fim:
        with chatwoot.conexao() as cn:
            piso = (chatwoot.primeiro_id_desde(cn, f"{dia.isoformat()}T00:00:00Z") or 1) - 1
            prox = chatwoot.primeiro_id_desde(cn, f"{(dia + timedelta(days=1)).isoformat()}T00:00:00Z")
            teto = (prox - 1) if prox else chatwoot.max_id_mensagem(cn)
        with eng.connect() as conn:
            ck = conn.execute(text("SELECT id_ultimo, cd_status FROM ctl_backfill_dia WHERE dt_dia = :d"), {"d": dia}).first()
        if ck and ck.cd_status == "ok":
            print(f"{dia}: já processado", flush=True)
            dia += timedelta(days=1)
            continue
        cur = max(ck.id_ultimo if ck else piso, piso)
        t0 = time.monotonic()
        ciclos = 0
        while cur < teto:
            status = rodar(ate_id=teto, desde_id=cur, lote=a.lote)
            ciclos += 1
            if status == "falhou":
                raise SystemExit(f"{dia}: ciclo falhou — corrigir e rodar de novo (retoma deste ponto)")
            with eng.connect() as conn:
                ult = conn.execute(text("SELECT id_mensagem_max, qt_mensagens FROM ctl_ciclo ORDER BY id_ciclo DESC LIMIT 1")).first()
            novo = ult.id_mensagem_max or cur
            with eng.begin() as conn:
                conn.execute(text("""REPLACE INTO ctl_backfill_dia (dt_dia, id_ultimo, id_teto, cd_status) VALUES (:d, :u, :t, 'rodando')"""),
                             {"d": dia, "u": novo, "t": teto})
            if (ult.qt_mensagens or 0) == 0 or novo <= cur:
                break
            cur = novo
        with eng.begin() as conn:
            conn.execute(text("""REPLACE INTO ctl_backfill_dia (dt_dia, id_ultimo, id_teto, cd_status, dt_fim_utc)
                                 VALUES (:d, :u, :t, 'ok', UTC_TIMESTAMP(3))"""), {"d": dia, "u": cur, "t": teto})
        print(f"{dia}: ok em {time.monotonic() - t0:.0f}s ({ciclos} ciclo(s))", flush=True)
        dia += timedelta(days=1)
    print(f"backfill {inicio}..{fim} concluído em {(time.monotonic() - t_total) / 60:.1f} min")


if __name__ == "__main__":
    main()
