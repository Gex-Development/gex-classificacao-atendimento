"""Leva 3 do Rotulador de Motivo (Gabriel, 30/09): a IA rotula, o Gabriel só bate o olho.

Casos em dúvida do Jev com rótulo da IA (`legado/prova/rotulos_ia.json`), sem os já rotulados pelo Gabriel.
Ordem: IA ≠ Jev primeiro (onde o olho humano vale mais), depois IA com certeza baixa/média, depois o resto.
"""

import json
from collections import defaultdict

from motor.config import RAIZ
from motor.prova.rotulador_ia import JEV, SAIDA as IA, rotulos_gabriel
from motor.prova.rotulador_motivo.gera_ambiguos import _probs, _top

ORDEM_CERTEZA = {"baixa": 0, "media": 1, "alta": 2}


def selecionar() -> list[dict]:
    ia = json.loads(IA.read_text())
    rot = rotulos_gabriel()
    rs = {str(r["caso"]): r for r in json.loads(JEV.read_text())["casos"]}
    out = []
    for k, r in rs.items():
        if k in rot or k not in ia or not (r["C1v3"]["conf"] < 0.65 or r["C1v3"]["margem"] < 0.3):
            continue
        t = _top(r["C1v3"]["p"])
        out.append({"id_caso": int(k), "ia": ia[k], "diverge": ia[k].get("motivo") != r["C1v3"]["r"],
                    "disputa": [[t[0][0], round(t[0][1], 2)], [t[1][0], round(t[1][1], 2)]], "probs": _probs(r),
                    "par": sorted([t[0][0], t[1][0]]), "qt_par": 0})
    out.sort(key=lambda x: (not x["diverge"], ORDEM_CERTEZA.get(x["ia"].get("certeza"), 3)))
    print(f"{len(out)} casos; IA ≠ Jev em {sum(x['diverge'] for x in out)}")
    return out


def main() -> None:
    import httpx
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy import text

    from motor.fontes import chatwoot
    from motor.persistencia.db import engine
    from motor.prova.rotulador_motivo.gera_dados import MAX_CHARS, MAX_MSGS, SAIDA, traduzir
    from motor.sensor.state import limpar, mascarar

    sel = selecionar()
    ids = tuple(s["id_caso"] for s in sel)
    with engine().connect() as c:
        info = {r.id_caso: r for r in c.execute(text("""SELECT d.id_caso, v.nr_display, v.cd_canal FROM dim_caso d
            JOIN dim_conversa v ON v.id_conversa = d.id_conversa_ancora WHERE d.id_caso IN :i""").bindparams(i=ids))}
        ponte = defaultdict(list)
        for r in c.execute(text("SELECT id_caso, id_conversa FROM ponte_caso_conversa WHERE id_caso IN :i").bindparams(i=ids)):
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
            for tentativa in range(2):
                try:
                    s["msgs"], cu = f.result() if tentativa == 0 else traduzir(s["msgs"], http)
                    custo += cu
                    break
                except Exception:
                    if tentativa == 1:
                        s["msgs"] = [dict(m, pt=m["x"]) for m in s["msgs"]]  # sem tradução: mostra o original (já mascarado)
    out = {"versao": "rotulador-motivo-leva3-ia 2026-09-30", "modo": "ambiguos", "casos": [{
        "caso": str(s["id_caso"]), "display": info[s["id_caso"]].nr_display, "canal": info[s["id_caso"]].cd_canal,
        "qt_conversas": s["qt_conversas"], "qt_msgs_total": s["qt_msgs_total"], "jev": None, "jev_oculto": None,
        "disputa": s["disputa"], "probs": s["probs"], "par": s["par"], "qt_par": 0, "rank_par": i + 1,
        "resolvido": False, "conf": None, "ordem": i, "ia": s["ia"], "diverge": s["diverge"], "msgs": s["msgs"]}
        for i, s in enumerate(sel)]}
    SAIDA.write_text(json.dumps(out, ensure_ascii=False))
    print(f"{len(sel)} casos, tradução US$ {custo:.3f} → {SAIDA}")


if __name__ == "__main__":
    main()
