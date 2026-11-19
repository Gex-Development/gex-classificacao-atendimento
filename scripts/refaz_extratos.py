"""Refaz os Extratos (regras + tudo junto, sem IA). Uso: uv run python scripts/refaz_extratos.py [--desde-min N]

Paralelo moderado (4) com nova tentativa em deadlock/lock wait; pula casos atualizados há menos de N minutos.
"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from motor.extrato import montar
from motor.persistencia.db import engine

desde = int(sys.argv[sys.argv.index("--desde-min") + 1]) if "--desde-min" in sys.argv else 0
agora = datetime.now(UTC)
eng = engine()
with eng.connect() as c:
    casos = [r[0] for r in c.execute(text(
        "SELECT d.id_caso FROM dim_caso d LEFT JOIN fct_caso_extrato e ON e.id_caso = d.id_caso "
        "WHERE e.dt_atualizacao_utc IS NULL OR e.dt_atualizacao_utc < UTC_TIMESTAMP() - INTERVAL :m MINUTE"), {"m": desde})]
print(f"{len(casos)} casos a refazer", flush=True)


def um(cs: int) -> None:
    for n in range(1, 5):
        try:
            with eng.begin() as conn:
                montar(conn, cs, None, agora)
            return
        except OperationalError as e:
            if n == 4 or not any(k in str(e.orig) for k in ("1213", "1205")):
                raise
            time.sleep(0.4 * n)


t0, ok, err = time.time(), 0, 0
with ThreadPoolExecutor(4) as ex:
    futs = {ex.submit(um, cs): cs for cs in casos}
    for i, f in enumerate(as_completed(futs), 1):
        try:
            f.result()
            ok += 1
        except Exception as e:  # noqa: BLE001
            err += 1
            print("erro", futs[f], type(e).__name__, str(e)[:100], flush=True)
        if i % 50 == 0:
            print(f"{i}/{len(casos)} em {time.time() - t0:.0f}s", flush=True)
print(f"fim: {ok} ok, {err} erros, {time.time() - t0:.0f}s", flush=True)
