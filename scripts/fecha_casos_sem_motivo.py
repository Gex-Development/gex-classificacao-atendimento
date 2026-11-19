"""Roda o fechamento (bloco C) para casos sem motivo e refaz o Extrato deles. Jev em paralelo (16), gravação em 4."""
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from motor.extrato import montar
from motor.fechamento import fechar
from motor.fontes import chatwoot
from motor.persistencia.db import engine

eng = engine()
with eng.connect() as c:
    casos = c.execute(text("""SELECT e.id_caso FROM fct_caso_extrato e WHERE e.cd_motivo_principal IS NULL
                              AND e.fl_pediu_reembolso IS NOT NULL""")).scalars().all()
    convs = {}
    for cs in casos:
        convs[cs] = c.execute(text("SELECT id_conversa FROM ponte_caso_conversa WHERE id_caso=:c"), {"c": cs}).scalars().all()
print(len(casos), "casos sem motivo", flush=True)
todas = sorted({v for vs in convs.values() for v in vs})
with chatwoot.conexao() as cn:
    hist = chatwoot.mensagens_das_conversas(cn, todas)
    metas = chatwoot.conversas(cn, todas)
t0 = time.time()


def um(cs):
    msgs = sorted((m for v in convs[cs] for m in hist.get(v, [])), key=lambda m: (m.dt_utc, m.id))
    if not any(m.autor == "cliente" for m in msgs):
        return cs, None
    meta = metas.get(convs[cs][0], {})
    res, _ = fechar(msgs, meta.get("cd_canal", "email"), meta.get("nm_caixa"), cs)
    return cs, res


with ThreadPoolExecutor(16) as ex:
    resultados = list(ex.map(um, casos))
print(f"fechamento: {time.time() - t0:.0f}s", flush=True)
agora = datetime.now(UTC)


def grava(par):
    cs, res = par
    if res is None:
        return
    for n in range(1, 5):
        try:
            with eng.begin() as conn:
                montar(conn, cs, res, agora)
            return
        except OperationalError as e:
            if n == 4 or not any(k in str(e.orig) for k in ("1213", "1205")):
                raise
            time.sleep(0.4 * n)


with ThreadPoolExecutor(4) as ex:
    list(ex.map(grava, resultados))
print(f"fim: {sum(1 for _, r in resultados if r)} casos com motivo, {time.time() - t0:.0f}s", flush=True)
