"""Leva dos pares (spec 002, correções da validação; T072): os motivos que o Jev mais confunde no backfill.

Fonte: a distribuição do motivo (C1) gravada no reprocessamento (`legado/prova/c2_reprocesso_002.jsonl`). Pega os casos
"indefinidos" (confiança < 0,65), agrupa pelo PAR que disputa e leva 5 casos de cada um dos 8 pares mais frequentes, com
a SUGESTÃO de fronteira já escrita. O Gabriel confirma ou corrige; a fronteira vira regra na pergunta (C1).
Saída no formato do rotulador (modo "ambiguos"): `legado/prova/rotulador_motivo_dados.json`.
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

ENTRADA = RAIZ / "legado/prova/c2_reprocesso_002.jsonl"
PARES, POR_PAR = 8, 5

# sugestões de fronteira (para o Gabriel confirmar ou corrigir, caso a caso)
SUGESTOES = {
    frozenset({"Acompanhamento de devolução/reembolso", "Motivo não declarado"}):
        "Se o cliente pergunta do andamento de um reembolso ou devolução que JÁ pediu antes (por qualquer canal), é "
        "Acompanhamento. Motivo não declarado só quando ele pede o reembolso agora, sem dizer por quê.",
    frozenset({"Cobrança & Preço", "Compra & Checkout"}):
        "Cobrança & Preço quando reclama de uma cobrança que já aconteceu (valor, cobrado a mais, item extra). "
        "Compra & Checkout quando o problema é no ato da compra (não conseguiu finalizar, quer confirmar ou mudar o "
        "pedido antes de ser cobrado).",
    frozenset({"Arrependimento (motivo pessoal)", "Motivo não declarado"}):
        "Arrependimento quando o cliente dá qualquer razão pessoal (mudou de ideia, não precisa mais, comprou por "
        "impulso, alguém da família não quer). Motivo não declarado só quando pede cancelar sem razão nenhuma.",
    frozenset({"Cobrança & Preço", "Motivo não declarado"}):
        "Se ele menciona valor, cobrança ou preço, é Cobrança & Preço; se não fala de dinheiro nem de outra razão, é "
        "Motivo não declarado.",
    frozenset({"Motivo não declarado", "Sem demanda do cliente"}):
        "Sem demanda quando o cliente não pede nada (resposta automática, 'ok', agradecimento). Motivo não declarado "
        "quando ele pede cancelar ou reembolso sem dizer por quê.",
    frozenset({"Cobrança & Preço", "Confiança & Fraude"}):
        "A causa vence o rótulo: se o problema é o valor cobrado (cobrado a mais, upsell), é Cobrança, mesmo que ele "
        "chame de golpe. Confiança & Fraude quando a queixa é o anúncio, a empresa ou o produto serem enganosos.",
    frozenset({"Arrependimento (motivo pessoal)", "Cobrança & Preço"}):
        "Se a razão é o dinheiro (achou caro, não esperava pagar isso, quer o valor de volta pela cobrança), é "
        "Cobrança & Preço; se é uma mudança pessoal, é Arrependimento.",
    frozenset({"Compra & Checkout", "Entrega & Pedido recebido"}):
        "Antes do envio (confirmar, mudar, cancelar pedido ainda não enviado) é Compra & Checkout; depois do envio "
        "(rastreio, não chegou, chegou errado) é Entrega.",
}


def _top(p: dict) -> list[tuple[str, float]]:
    return sorted(p.items(), key=lambda x: -x[1])


def selecionar() -> list[dict]:
    vistos = {}
    for linha in ENTRADA.read_text().splitlines():
        r = json.loads(linha)
        vistos[r["caso"]] = r
    por_par = defaultdict(list)
    for r in vistos.values():
        c1 = r.get("C1") or {}
        if not c1.get("probs") or (c1.get("conf") or 0) >= 0.65:
            continue
        t = _top(c1["probs"])
        por_par[frozenset((t[0][0], t[1][0]))].append(r)
    pares = sorted(por_par.items(), key=lambda kv: -len(kv[1]))[:PARES]
    out = []
    for i, (par, casos) in enumerate(pares):
        casos.sort(key=lambda r: abs(_top(r["C1"]["probs"])[0][1] - _top(r["C1"]["probs"])[1][1]))  # mais 50/50 primeiro
        for r in casos[:POR_PAR]:
            t = _top(r["C1"]["probs"])
            probs = {"motivo": [[k, round(v, 3)] for k, v in t]}
            if r.get("C2") and r["C2"].get("probs"):
                probs["sub_de"] = r["C1"]["resp"]
                probs["sub"] = [[k, round(v, 3)] for k, v in _top(r["C2"]["probs"])]
            out.append({"id_caso": r["caso"], "par": sorted(par), "qt_par": len(casos), "rank_par": i + 1,
                        "disputa": [[t[0][0], round(t[0][1], 2)], [t[1][0], round(t[1][1], 2)]], "probs": probs,
                        "sugestao": SUGESTOES.get(par)})
    print(f"{sum(len(c) for _, c in pares)} indefinidos nos {len(pares)} pares → {len(out)} casos para rotular")
    return out


def main() -> None:
    sel = selecionar()
    with engine().connect() as c:
        ids = ",".join(str(s["id_caso"]) for s in sel)
        info = {r.id_caso: r for r in c.execute(text(f"""SELECT d.id_caso, v.nr_display, v.cd_canal FROM dim_caso d
            JOIN dim_conversa v ON v.id_conversa = d.id_conversa_ancora WHERE d.id_caso IN ({ids})""")).all()}
        ponte = defaultdict(list)
        for r in c.execute(text(f"SELECT id_caso, id_conversa FROM ponte_caso_conversa WHERE id_caso IN ({ids})")):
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
                except Exception as e:  # noqa: BLE001
                    if tentativa == 1:
                        print(f"caso {s['id_caso']}: {e}")
                        s["msgs"] = None
    sel = [s for s in sel if s["msgs"]]
    out = {"versao": "rotulador-motivo-pares 2026-10-02", "modo": "ambiguos", "casos": [{
        "caso": str(s["id_caso"]), "display": info[s["id_caso"]].nr_display, "canal": info[s["id_caso"]].cd_canal,
        "qt_conversas": s["qt_conversas"], "qt_msgs_total": s["qt_msgs_total"], "jev": None, "jev_oculto": None,
        "disputa": s["disputa"], "probs": s["probs"], "par": s["par"], "qt_par": s["qt_par"], "rank_par": s["rank_par"],
        "sugestao": s["sugestao"], "msgs": s["msgs"]} for s in sel]}
    SAIDA.write_text(json.dumps(out, ensure_ascii=False))
    print(f"{len(sel)} casos, tradução US$ {custo:.3f} → {SAIDA}")


if __name__ == "__main__":
    main()
