"""Leva 2 do Rotulador de Motivo (Gabriel, 30/09): sem repetir padrão já decidido.

Parte da rodada mais recente do Jev (lista v3 + Ficha). Pega só os casos ainda ambíguos, tira os já rotulados e os
PARES de dúvida que os rótulos do Gabriel já resolveram (par rotulado em que o Jev agora concorda com ele), e fica
com no máximo 2 casos por par restante, priorizando pares nunca rotulados.
"""

import glob
import json
from collections import defaultdict

import yaml

from motor.config import RAIZ
from motor.prova.rotulador_motivo.gera_ambiguos import _probs, _top

JEV = RAIZ / "legado/prova/taxonomia_jev_ficha.json"
DADOS1 = RAIZ / "legado/prova/rotulador_motivo_dados_leva1.json"
ROT = "/private/tmp/claude-501/-Users-gabrielbngomes-Documents-gex-classificacao-atendimento/d015de96-4c42-4a96-afa7-89021193cad1/scratchpad/rotulos/rotulos_motivo_amb/"
POR_PAR = 1
MIN_CASOS_PAR = 2  # dúvida que aparece 1 vez só não vira regra


def selecionar() -> list[dict]:
    nome = {m["codigo"]: m["nome"] for m in yaml.safe_load((RAIZ / "catalogo/v3-rascunho/taxonomia_motivos.yaml").read_text())["motivos"]}
    leva1 = {c["caso"]: c for c in json.loads(DADOS1.read_text())["casos"]}
    rs = {str(r["caso"]): r for r in json.loads(JEV.read_text())["casos"]}
    rot = {}
    for f in glob.glob(ROT + "*.json"):
        x = json.load(open(f)); x = x.get("data", x)
        if x.get("motivo"):
            rot[leva1.get(x["caso"], {}).get("caso_atual") or x["caso"]] = nome.get(x["motivo"], x["motivo"])
    par = lambda r: tuple(sorted(k for k, _ in _top(r["C1v3"]["p"])[:2]))  # noqa: E731
    amb = lambda r: r["C1v3"]["conf"] < 0.65 or r["C1v3"]["margem"] < 0.3  # noqa: E731
    # par resolvido = Gabriel rotulou caso desse par E o Jev agora acerta todos os rotulados desse par
    rotulados_por_par = defaultdict(list)
    for k, g in rot.items():
        if k in rs:
            rotulados_por_par[par(rs[k])].append(rs[k]["C1v3"]["r"] == g)
    resolvidos = {p for p, oks in rotulados_por_par.items() if all(oks)}
    ja = set(rot) | set(leva1)
    cand = defaultdict(list)
    for k, r in rs.items():
        if k not in ja and amb(r) and r["qt_msgs_cliente"] > 0 and par(r) not in resolvidos:
            cand[par(r)].append(r)
    out = []
    cand = {p: c for p, c in cand.items() if len(c) >= MIN_CASOS_PAR}
    for p, casos in sorted(cand.items(), key=lambda kv: (kv[0] in rotulados_por_par, -len(kv[1]))):
        casos.sort(key=lambda r: r["C1v3"]["margem"])
        for r in casos[:POR_PAR]:
            t = _top(r["C1v3"]["p"])
            out.append({"id_caso": r["caso"], "par": list(p), "qt_par": len(casos), "nunca_rotulado": p not in rotulados_por_par,
                        "disputa": [[t[0][0], round(t[0][1], 2)], [t[1][0], round(t[1][1], 2)]], "probs": _probs(r)})
    print(f"{sum(map(amb, rs.values()))} ambíguos; {len(resolvidos)} pares já resolvidos pelos rótulos; "
          f"{len(cand)} pares restantes → {len(out)} casos (máx {POR_PAR}/par, pares com ≥{MIN_CASOS_PAR})")
    return out


def main() -> None:
    """Monta `legado/prova/rotulador_motivo_dados.json` com a leva 2 (a leva 1 fica em `..._leva1.json`)."""
    import httpx
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy import text

    from motor.fontes import chatwoot
    from motor.persistencia.db import engine
    from motor.prova.rotulador_motivo.gera_dados import MAX_CHARS, MAX_MSGS, SAIDA, traduzir
    from motor.sensor.state import limpar, mascarar

    sel = selecionar()
    with engine().connect() as c:
        ids = tuple(int(s["id_caso"]) for s in sel)
        info = {r.id_caso: r for r in c.execute(text("""SELECT d.id_caso, v.nr_display, v.cd_canal FROM dim_caso d
            JOIN dim_conversa v ON v.id_conversa = d.id_conversa_ancora WHERE d.id_caso IN :i""").bindparams(i=ids))}
        ponte = defaultdict(list)
        for r in c.execute(text("SELECT id_caso, id_conversa FROM ponte_caso_conversa WHERE id_caso IN :i").bindparams(i=ids)):
            ponte[r.id_caso].append(r.id_conversa)
    with chatwoot.conexao() as cn:
        cw = chatwoot.mensagens_das_conversas(cn, sorted({cv for s in sel for cv in ponte[int(s["id_caso"])]}))
    for s in sel:
        k = int(s["id_caso"])
        ms = sorted((m for cv in ponte[k] for m in cw.get(cv, [])), key=lambda m: (m.dt_utc, m.id))
        s["msgs"] = [{"q": "c" if m.autor == "cliente" else "a", "t": m.dt_utc[5:16].replace("T", " "),
                      "x": mascarar(limpar(m.texto))[:MAX_CHARS]} for m in ms if limpar(m.texto)]
        s["qt_msgs_total"], s["qt_conversas"] = len(s["msgs"]), len(ponte[k])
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
                except Exception as e:
                    if tentativa == 1:
                        print(f"caso {s['id_caso']}: {e}")
                        s["msgs"] = None
    sel = [s for s in sel if s["msgs"]]
    out = {"versao": "rotulador-motivo-leva2 2026-09-30", "modo": "ambiguos", "casos": [{
        "caso": str(s["id_caso"]), "display": info[int(s["id_caso"])].nr_display, "canal": info[int(s["id_caso"])].cd_canal,
        "qt_conversas": s["qt_conversas"], "qt_msgs_total": s["qt_msgs_total"], "jev": None, "jev_oculto": None,
        "disputa": s["disputa"], "probs": s["probs"], "par": s["par"], "qt_par": s["qt_par"], "rank_par": i + 1,
        "resolvido": False, "conf": None, "ordem": i, "msgs": s["msgs"]} for i, s in enumerate(sel)]}
    SAIDA.write_text(json.dumps(out, ensure_ascii=False))
    print(f"{len(sel)} casos, tradução US$ {custo:.3f} → {SAIDA}")


if __name__ == "__main__":
    main()
