"""Prova SC-012 (T015): "por mensagem + regras" × "por conversa inteira".

1. Sensor: roda o Jev em cada mensagem (B1/B2/B3 no agente; A2/A3 no cliente), com a conversa até o alvo.
   Resultado em cache: legado/prova/jev_por_mensagem.json (rodar de novo não repete chamadas).
2. Regras: deriva por caso tentou_reter, rodadas, 1ª oferta (tipo) e aceite.
3. Gabarito: os mesmos campos derivados dos RÓTULOS HUMANOS POR MENSAGEM (Artifact) com as mesmas regras.
4. Compara com a leitura por conversa inteira do motor v1 (jev_res.json).

Critério (spec SC-012): por mensagem ≥ por conversa em tentou_reter, rodadas, 1ª oferta e aceite.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from motor.config import RAIZ
from motor.prova.dataset import Caso, carregar, leitura_por_conversa
from motor.sensor import jev
from motor.sensor.state import montar

CACHE = RAIZ / "legado/prova/jev_por_mensagem.json"
CORTE_OFERTA = 0.7  # calibrado no gabarito (29/09): 92% das mensagens, zero falso positivo

TIPO_PRIMEIRA = {"parcial": "parcial", "restocking": "restocking", "reenvio": "contrapartida", "troca": "contrapartida", "bonus": "contrapartida", "desconto_proxima": "contrapartida",
                 "prazo": "contrapartida", "outro": "contrapartida", "reembolso_total": "n_a"}


def _perguntas(bloco: str, codigos: list[str]) -> dict:
    itens = yaml.safe_load((RAIZ / f"catalogo/v1/{bloco}.yaml").read_text())
    return {q["codigo"]: {"tipo": q["tipo"], "instrucao": q["instrucao"], "criterios": q["criterios"]}
            for q in itens if q["codigo"] in codigos}


def rodar_sensor(casos: list[Caso]) -> dict:
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    pa = _perguntas("bloco_b_agente", ["B1", "B2", "B3"])
    pc = _perguntas("bloco_a_cliente", ["A2", "A3", "A10"])
    tarefas = []
    for c in casos:
        for i, m in enumerate(c.msgs):
            k = f"{c.conv}-{i}"
            if k not in cache:
                tarefas.append((k, c, i, pa if m.autor == "agente" else pc))

    def um(t):
        k, c, i, perg = t
        st = montar(c.msgs, i, c.canal)
        r = jev.decidir(st, perg, session_id=f"prova-{c.conv}")
        return k, {cod: {"resp": m.ds_resposta, "p": m.vl_prob_sim, "conf": m.vl_confianca}
                   for cod, m in r.marcas.items()} | {"_custo": r.vl_custo_usd}

    with ThreadPoolExecutor(8) as ex:
        for k, v in ex.map(um, tarefas):
            cache[k] = v
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False))
    custo = sum(v.get("_custo", 0) for v in cache.values())
    print(f"sensor: {len(tarefas)} chamadas novas · {len(cache)} mensagens em cache · custo total US$ {custo:.4f}")
    return cache


def derivar(c: Caso, oferta: dict[int, tuple[bool, str | None]], aceite_msgs: set[int]) -> dict:
    """Regras determinísticas. `oferta[i]` = (fez_oferta, tipo) para cada msg do agente."""
    rodadas, ultima_foi_oferta_sem_reacao, primeira, idx_primeira, tipo_ant = 0, False, "n_a", None, None
    for i, m in enumerate(c.msgs):
        if m.autor == "cliente":
            ultima_foi_oferta_sem_reacao = False
            continue
        fez, tipo = oferta.get(i, (False, None))
        if fez:
            # rodada nova só quando a oferta muda de tipo; a mesma oferta repetida é reforço (Gabriel, 29/09)
            if tipo != tipo_ant and not ultima_foi_oferta_sem_reacao:
                rodadas += 1
            elif tipo != tipo_ant and rodadas == 0:
                rodadas = 1
            tipo_ant = tipo
            ultima_foi_oferta_sem_reacao = True
            if idx_primeira is None:
                idx_primeira, primeira = i, TIPO_PRIMEIRA.get(tipo or "outro", "contrapartida")
    aceitou = any(j > (idx_primeira if idx_primeira is not None else 10**9) for j in aceite_msgs)
    return {"tentou_reter": rodadas > 0, "rodadas": min(rodadas, 3), "primeira": primeira,
            "idx_primeira": idx_primeira, "aceitou": aceitou}


def por_mensagem(c: Caso, cache: dict) -> dict:
    of, ac = {}, set()
    for i, m in enumerate(c.msgs):
        v = cache.get(f"{c.conv}-{i}", {})
        if m.autor == "agente":
            p = (v.get("B1") or {}).get("p")
            of[i] = (p is not None and p >= CORTE_OFERTA, (v.get("B2") or {}).get("resp"))
        elif (v.get("A3") or {}).get("resp") == "aceitou" or ((v.get("A10") or {}).get("p") or 0) >= 0.7:
            ac.add(i)  # aceite explícito, ou cliente informa a devolução depois da oferta (aceitou o restocking)
    return derivar(c, of, ac)


def gabarito(c: Caso) -> dict | None:
    idx = c.idx_agente()
    if not idx or any(i not in c.rotulos_msg for i in idx):
        return None
    of = {i: (c.rotulos_msg[i]["b1"] == "sim", c.rotulos_msg[i].get("b2")) for i in idx}
    d = derivar(c, of, set())
    # aceite vem do rótulo por conversa (quando existe): desfecho aceito
    rc = c.rotulo_conversa or {}
    d["aceitou"] = rc.get("desfecho") in {"ac_parcial", "ac_contra", "restock"} if rc else None
    return d


def por_conversa_v1(conv: str, v1: dict) -> dict | None:
    a = (v1.get(conv) or {}).get("answers")
    if not a:
        return None
    of = (a.get("ofereceu") or {}).get("noul", 0) >= 0.5
    rod = a.get("rodadas") or {}
    probs = rod.get("probabilities") or {}
    rodadas = min(int(max(probs, key=probs.get)), 3) if probs else 0
    prim = (a.get("primeira") or {}).get("choice", "n_a")
    des = (a.get("desfecho") or {}).get("choice")
    return {"tentou_reter": of, "rodadas": rodadas if of else 0, "primeira": prim if of else "n_a",
            "aceitou": des in {"ac_parcial", "ac_contra", "restock"}}


def main() -> None:
    casos = carregar()
    cache = rodar_sensor(casos)
    v1 = leitura_por_conversa()
    campos = ["tentou_reter", "rodadas", "primeira", "aceitou"]
    acerto = {f: {"msg": [0, 0], "conv": [0, 0]} for f in campos}
    b1 = [0, 0]
    for c in casos:
        g = gabarito(c)
        if g is None:
            continue
        pm, pc = por_mensagem(c, cache), por_conversa_v1(c.conv, v1)
        for i in c.idx_agente():
            p = (cache.get(f"{c.conv}-{i}", {}).get("B1") or {}).get("p")
            b1[0] += int((p is not None and p >= CORTE_OFERTA) == (c.rotulos_msg[i]["b1"] == "sim"))
            b1[1] += 1
        for f in campos:
            if g[f] is None:
                continue
            acerto[f]["msg"][0] += int(pm[f] == g[f]); acerto[f]["msg"][1] += 1
            if pc is not None:
                acerto[f]["conv"][0] += int(pc[f] == g[f]); acerto[f]["conv"][1] += 1
    if not b1[1]:
        print("Sem rótulos por mensagem ainda: exporte do Artifact (motor/prova/exporta_rotulos.py) e rode de novo.")
        return
    print(f"\nB1 (fez oferta?) por mensagem: {b1[0]}/{b1[1]} = {b1[0]/b1[1]:.0%}\n")
    print(f"{'campo':<14}{'por mensagem':>16}{'por conversa (v1)':>20}   veredito")
    ok_geral = True
    for f in campos:
        m, v = acerto[f]["msg"], acerto[f]["conv"]
        pm = m[0] / m[1] if m[1] else float("nan")
        pv = v[0] / v[1] if v[1] else float("nan")
        passa = not (pm < pv)
        ok_geral &= passa
        print(f"{f:<14}{m[0]:>6}/{m[1]:<3} {pm:>5.0%}{v[0]:>9}/{v[1]:<3} {pv:>5.0%}   {'PASSA' if passa else 'VOLTA POR CONVERSA'}")
    print("\nVEREDITO SC-012:", "por mensagem aprovado" if ok_geral else "há campos que voltam a ser lidos por conversa")
    Path(RAIZ / "legado/prova/resultado_sc012.json").write_text(json.dumps(acerto, indent=1))


if __name__ == "__main__":
    main()
