"""Reprocesso único do imposto no estorno (T107, 30/09/2026) — sem IA e sem refazer o vínculo.

Para cada linha de `fct_ficha_pedido` com estorno: busca no lake o `vl_evento_iva_usd` de cada evento já gravado em
`js_eventos` (casamento por pedido + data + valor sem imposto), grava `vl_iva_usd`/`vl_total_usd` no evento e
recalcula `vl_estornado_iva_usd`, `vl_estornado_total_usd`, `pc_estornado`, `vl_retido_usd`, o desfecho,
os `pc_*` de cada evento e `fl_ja_feito_antes` (que também depende do % estornado). Depois refaz o Extrato dos
casos afetados. Uso: uv run python scripts/refaz_imposto_ficha.py
"""

from __future__ import annotations

import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from motor.extrato import montar
from motor.fontes.lake import consulta
from motor.persistencia.db import engine
from motor.regras.dinheiro import desfecho_financeiro, regras_grupo

LOTE = 150
Q = Decimal("0.01")


def _d(v) -> Decimal:
    return Decimal(str(v)) if v is not None else Decimal(0)


def _chave(id_pedido, dt, vl) -> tuple:
    return (str(id_pedido), str(dt)[:19].replace("T", " "), _d(vl).quantize(Q))


def iva_do_lake(grupos: list[tuple[str, str]]) -> dict[tuple, Decimal]:
    out: dict[tuple, Decimal] = {}
    for i in range(0, len(grupos), LOTE):
        cond = " OR ".join(f"(t.cd_gateway='{g}' AND t.id_grupo_pedido='{p}')" for g, p in grupos[i:i + LOTE])
        df = consulta(f"""
            SELECT t.id_transacao_gateway AS id_pedido,
                   date_format(e.dt_evento_utc, '%Y-%m-%d %H:%i:%s') AS dt,
                   CAST(e.vl_evento_usd AS DOUBLE) AS vl, CAST(coalesce(e.vl_evento_iva_usd, 0) AS DOUBLE) AS iva
            FROM fct_transacoes t JOIN fct_eventos_pos_venda e ON e.id_transacao = t.id_transacao
            WHERE t.dt_dia >= DATE '2025-01-01' AND e.dt_dia >= DATE '2025-01-01' AND ({cond})""")
        for r in df.itertuples():
            out[_chave(r.id_pedido, r.dt, round(r.vl, 2))] = _d(round(r.iva, 2))
    return out


def main() -> None:
    t0 = time.monotonic()
    eng = engine()
    with eng.connect() as c:
        rows = [dict(r._mapping) for r in c.execute(text("""
            SELECT f.id_caso, f.cd_gateway, f.id_grupo_pedido, f.vl_em_jogo_usd, f.vl_estornado_usd, f.fl_disputa,
                   f.js_eventos, f.cd_desfecho_financeiro, d.dt_primeira_msg_cliente_utc AS dt0
            FROM fct_ficha_pedido f JOIN dim_caso d ON d.id_caso = f.id_caso"""))]
    com_ev = [r for r in rows if r["js_eventos"] and json.loads(r["js_eventos"])]
    grupos = sorted({(r["cd_gateway"], r["id_grupo_pedido"]) for r in com_ev})
    print(f"{len(rows)} linhas de Ficha; {len(com_ev)} com evento; {len(grupos)} grupos no lake", flush=True)
    iva = iva_do_lake(grupos)
    sem_par = Counter()
    upd = []
    for r in rows:
        evs = json.loads(r["js_eventos"]) if r["js_eventos"] else []
        em_jogo = _d(r["vl_em_jogo_usd"])
        acum = Decimal(0)
        for e in sorted(evs, key=lambda e: e.get("dt_evento_utc") or ""):
            k = _chave(e.get("id_pedido"), e.get("dt_evento_utc"), e.get("vl_usd"))
            if k not in iva:
                sem_par[r["cd_gateway"]] += 1
            v_iva = iva.get(k, Decimal(0))
            tot = _d(e.get("vl_usd")) + v_iva
            acum += tot
            e["vl_iva_usd"], e["vl_total_usd"] = float(v_iva), float(tot)
            e["pc_estornado_evento"] = float((tot / em_jogo).quantize(Decimal("0.0001"))) if em_jogo else 0.0
            e["pc_estornado_acumulado"] = float((acum / em_jogo).quantize(Decimal("0.0001"))) if em_jogo else 0.0
        sem = sum((_d(e.get("vl_usd")) for e in evs), Decimal(0))
        tot = sum((_d(e.get("vl_total_usd")) for e in evs), Decimal(0))
        pc = (tot / em_jogo).quantize(Decimal("0.0001")) if em_jogo else Decimal(0)
        g = regras_grupo(em_jogo, evs, r["dt0"], None) if r["dt0"] else None
        upd.append({"c": r["id_caso"], "g": r["cd_gateway"], "p": r["id_grupo_pedido"], "iva": tot - sem, "tot": tot,
                    "pc": min(pc, Decimal("99.9999")), "ret": em_jogo - tot,
                    "des": desfecho_financeiro(pc, bool(r["fl_disputa"])),
                    "ja": bool(g.fl_ja_feito_antes) if g else False,
                    "js": json.dumps(evs, ensure_ascii=False) if evs else r["js_eventos"], "antes": r["cd_desfecho_financeiro"]})
    print("eventos sem imposto no lake (ficou 0):", dict(sem_par), flush=True)

    sql = text("""UPDATE fct_ficha_pedido SET vl_estornado_iva_usd = :iva, vl_estornado_total_usd = :tot, pc_estornado = :pc,
                  vl_retido_usd = :ret, cd_desfecho_financeiro = :des, fl_ja_feito_antes = :ja, js_eventos = :js
                  WHERE id_caso = :c AND cd_gateway = :g AND id_grupo_pedido = :p""")
    for i in range(0, len(upd), 100):
        with eng.begin() as c:
            c.execute(sql, upd[i:i + 100])
    mudou = sorted({u["c"] for u in upd if u["des"] != u["antes"] or u["iva"] != 0})
    print(f"fichas atualizadas: {len(upd)}; desfecho mudou em {sum(u['des'] != u['antes'] for u in upd)}; "
          f"casos a refazer Extrato: {len(mudou)}", flush=True)

    agora = datetime.now(UTC)

    def um(cs: int) -> None:
        for n in range(1, 5):
            try:
                with eng.begin() as conn:
                    montar(conn, cs, None, agora)
                return
            except OperationalError as e:
                if n == 4 or not any(k in str(e) for k in ("1213", "1205")):
                    raise
                time.sleep(n)

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(um, mudou))
    print(f"Extratos refeitos: {len(mudou)} · {time.monotonic() - t0:.0f}s")


if __name__ == "__main__":
    main()
