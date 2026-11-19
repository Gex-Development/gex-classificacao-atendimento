"""Rotulador 80/20: só os casos em que o Jev ficou indeciso na lista v3 (resultado de `motor/prova/taxonomia_jev.py`).

Agrupa os casos ambíguos (confiança < 0,65 ou margem 1ª×2ª < 0,3) pelo PAR de opções que disputam e pega poucos
casos por par, dos pares mais frequentes: cada rótulo resolve a fronteira do par, não só o caso.
Saída: `legado/prova/rotulador_motivo_dados.json` (mesmo formato do gera_dados, + campo `disputa`).
"""

from __future__ import annotations

import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import httpx
from sqlalchemy import text

from motor.config import RAIZ
from motor.fontes import chatwoot
from motor.persistencia.db import engine
from motor.prova.rotulador_motivo.gera_dados import MAX_CHARS, MAX_MSGS, SAIDA, traduzir
from motor.sensor.state import limpar, mascarar

JEV = RAIZ / "legado/prova/taxonomia_jev.json"
MIN_CASOS_PAR = 4      # par só entra se tiver pelo menos 4 casos ambíguos
POR_PAR, POR_PAR_TOP, TOP = 3, 4, 3


def _top(p: dict) -> list[tuple[str, float]]:
    return sorted(p.items(), key=lambda x: -x[1])


def _probs(r: dict) -> dict:
    """Distribuição completa do Jev: motivo (C1) e submotivo (C2 do motivo que ele escolheu)."""
    out = {"motivo": [[k, round(v, 3)] for k, v in _top(r["C1v3"]["p"])]}
    if r.get("C2v3") and r["C2v3"].get("p"):
        out["sub_de"] = r["C1v3"]["r"]
        out["sub"] = [[k, round(v, 3)] for k, v in _top(r["C2v3"]["p"])]
    return out


def selecionar() -> list[dict]:
    rs = json.loads(JEV.read_text())["casos"]
    amb = [r for r in rs if r["C1v3"]["conf"] < 0.65 or r["C1v3"]["margem"] < 0.3]
    por_par = defaultdict(list)
    for r in amb:
        t = _top(r["C1v3"]["p"])
        por_par[tuple(sorted((t[0][0], t[1][0])))].append(r)
    pares = sorted((p for p in por_par.items() if len(p[1]) >= MIN_CASOS_PAR), key=lambda p: -len(p[1]))
    out = []
    for i, (par, casos) in enumerate(pares):
        casos.sort(key=lambda r: (r["C1v3"]["margem"], -r["qt_msgs_cliente"]))  # mais em cima do muro primeiro
        for r in casos[: POR_PAR_TOP if i < TOP else POR_PAR]:
            t = _top(r["C1v3"]["p"])
            out.append({"id_caso": r["caso"], "par": list(par), "qt_par": len(casos), "rank_par": i + 1,
                        "disputa": [[t[0][0], round(t[0][1], 2)], [t[1][0], round(t[1][1], 2)]],
                        "probs": _probs(r)})
    print(f"{len(amb)} ambíguos, {len(pares)} pares com ≥{MIN_CASOS_PAR} casos cobrindo "
          f"{sum(len(c) for _, c in pares)} ambíguos → {len(out)} para rotular")
    return out


def main() -> None:
    sel = selecionar()
    with engine().connect() as c:
        info = {r.id_caso: r for r in c.execute(text("""
          SELECT d.id_caso, v.nr_display, v.cd_canal FROM dim_caso d
          JOIN dim_conversa v ON v.id_conversa = d.id_conversa_ancora""")).all()}
        ponte = defaultdict(list)
        for r in c.execute(text("SELECT id_caso, id_conversa FROM ponte_caso_conversa")):
            ponte[r.id_caso].append(r.id_conversa)
    with chatwoot.conexao() as cn:
        cw = chatwoot.mensagens_das_conversas(cn, sorted({cv for s in sel for cv in ponte[s["id_caso"]]}))
    for s in sel:
        ms = sorted((m for cv in ponte[s["id_caso"]] for m in cw.get(cv, [])), key=lambda m: (m.dt_utc, m.id))
        s["msgs"] = [{"q": "c" if m.autor == "cliente" else "a", "t": m.dt_utc[5:16].replace("T", " "),
                      "x": mascarar(limpar(m.texto))[:MAX_CHARS]} for m in ms if limpar(m.texto)]
        s["qt_msgs_total"], s["qt_conversas"] = len(s["msgs"]), len(ponte[s["id_caso"]])
        s["msgs"] = s["msgs"][:MAX_MSGS]
    custo = 0.0
    with httpx.Client(timeout=180) as http, ThreadPoolExecutor(12) as ex:
        futs = {ex.submit(traduzir, s["msgs"], http): s for s in sel}
        for f, s in futs.items():
            for tentativa in range(2):  # a tradução às vezes devolve menos itens; uma nova tentativa resolve
                try:
                    s["msgs"], cu = f.result() if tentativa == 0 else traduzir(s["msgs"], http)
                    custo += cu
                    break
                except Exception as e:
                    if tentativa == 1:
                        print(f"caso {s['id_caso']}: {e}")
                        s["msgs"] = None
    sel = [s for s in sel if s["msgs"]]
    out = {"versao": "rotulador-motivo-ambiguos 2026-09-29", "modo": "ambiguos", "casos": [{
        "caso": str(s["id_caso"]), "display": info[s["id_caso"]].nr_display, "canal": info[s["id_caso"]].cd_canal,
        "qt_conversas": s["qt_conversas"], "qt_msgs_total": s["qt_msgs_total"], "jev": None, "jev_oculto": None,
        "disputa": s["disputa"], "probs": s["probs"], "par": s["par"], "qt_par": s["qt_par"], "rank_par": s["rank_par"],
        "msgs": s["msgs"]} for s in sel]}
    SAIDA.write_text(json.dumps(out, ensure_ascii=False))
    print(f"{len(sel)} casos, tradução US$ {custo:.3f} → {SAIDA}")


if __name__ == "__main__":
    main()
