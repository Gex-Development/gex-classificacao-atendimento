"""Prova de pergunta reescrita no Jev (feature 002, US4, FR-016): A7 antiga × A7 nova × A13 na MESMA chamada.

Amostra por caso (a régua da SC-008 é por caso): metade dos casos com algum sinal de A7 ou A13 = sim na v3, metade
sem. Todas as mensagens do cliente desses casos vão ao Jev com as três perguntas. Por caso, cada pergunta usa a regra
`max_sim` (maior P entre as mensagens do cliente). A fatia "alta" é ponderada pelo tamanho real de cada estrato.

Critério de publicação (SC-008): A7 nova ≥ 88% alta e A13 ≥ 89% alta.
Saída sem texto: `legado/prova/a7_v31.json`. Uso: uv run python -m motor prova pergunta
"""

from __future__ import annotations

import json
import random
from concurrent.futures import ThreadPoolExecutor

import yaml
from sqlalchemy import text

from motor.config import RAIZ, paralelo
from motor.fontes import chatwoot
from motor.persistencia.db import engine
from motor.sensor import jev
from motor.sensor.state import Msg, montar

SAIDA = RAIZ / "legado/prova/a7_v31.json"
CORTE = 0.85


def _q(versao: str, cod: str) -> dict:
    for q in yaml.safe_load((RAIZ / f"catalogo/{versao}/bloco_a_cliente.yaml").read_text()):
        if q["codigo"] == cod:
            return {"tipo": q["tipo"], "instrucao": q["instrucao"], "criterios": q["criterios"]}
    raise KeyError(cod)


def _amostra(n_por_estrato: int, semente: int) -> tuple[list[int], list[int], dict]:
    sql = """SELECT p.id_caso,
                MAX(CASE WHEN k.cd_pergunta = 'A7' THEN k.vl_prob_sim END) AS a7,
                MAX(CASE WHEN k.cd_pergunta = 'A13' THEN k.vl_prob_sim END) AS a13
             FROM ponte_caso_conversa p JOIN dim_caso d ON d.id_caso = p.id_caso
             JOIN dim_conversa va ON va.id_conversa = d.id_conversa_ancora AND va.fl_caso_real = 1
             JOIN dim_mensagem m ON m.id_conversa = p.id_conversa AND m.cd_autor = 'cliente'
             JOIN fct_mensagem_marca k ON k.id_mensagem = m.id_mensagem AND k.cd_pergunta IN ('A7', 'A13')
             GROUP BY p.id_caso"""
    with engine().connect() as c:
        rows = c.execute(text(sql)).fetchall()
    sinal = [r[0] for r in rows if (r[1] or 0) >= 0.5 or (r[2] or 0) >= 0.5]
    resto = [r[0] for r in rows if not ((r[1] or 0) >= 0.5 or (r[2] or 0) >= 0.5)]
    rnd = random.Random(semente)
    return (rnd.sample(sinal, min(n_por_estrato, len(sinal))), rnd.sample(resto, min(n_por_estrato, len(resto))),
            {"com_sinal": len(sinal), "sem_sinal": len(resto)})


def _conversas(casos: list[int]) -> tuple[dict[int, list[int]], dict[int, dict]]:
    with engine().connect() as c:
        rows = c.execute(text(f"""SELECT p.id_caso, p.id_conversa, v.cd_canal, v.nm_caixa FROM ponte_caso_conversa p
            JOIN dim_conversa v ON v.id_conversa = p.id_conversa WHERE p.id_caso IN ({",".join(map(str, casos))})""")).fetchall()
    por_caso: dict[int, list[int]] = {}
    meta = {}
    for caso, conv, canal, caixa in rows:
        por_caso.setdefault(caso, []).append(conv)
        meta[conv] = {"cd_canal": canal or "email", "nm_caixa": caixa}
    return por_caso, meta


def rodar(n_por_estrato: int = 150, semente: int = 2026) -> dict:
    com, sem, pop = _amostra(n_por_estrato, semente)
    casos = com + sem
    por_caso, meta = _conversas(casos)
    with chatwoot.conexao() as cn:
        hist = chatwoot.mensagens_das_conversas(cn, sorted({c for cs in por_caso.values() for c in cs}))
    qs = {"A7_antiga": _q("v3", "A7"), "A7_nova": _q("v3.1", "A7"), "A13": _q("v3", "A13")}
    tarefas = []
    for caso, convs in por_caso.items():
        for conv in convs:
            msgs = hist.get(conv, [])
            smsgs = [Msg(m.autor, m.dt_utc, m.texto) for m in msgs]
            for i, m in enumerate(msgs):
                if m.autor == "cliente" and m.texto.strip():
                    tarefas.append((caso, conv, i, smsgs))

    def um(t):
        caso, conv, i, smsgs = t
        st = montar(smsgs, i, meta[conv]["cd_canal"], meta[conv]["nm_caixa"])
        r = jev.decidir(st, qs, session_id=f"prova-a7-{conv}")
        return caso, {k: r.marcas[k].vl_prob_sim for k in qs}, r.vl_custo_usd

    p: dict[int, dict[str, float]] = {}
    custo = falhas = 0
    with ThreadPoolExecutor(paralelo(16)) as ex:
        for fut in [ex.submit(um, t) for t in tarefas]:
            try:
                caso, ps, c = fut.result()
            except jev.ErroZDR:
                raise
            except Exception:  # noqa: BLE001
                falhas += 1
                continue
            custo += c or 0
            atual = p.setdefault(caso, {})
            for k, v in ps.items():
                if v is not None:
                    atual[k] = max(atual.get(k, 0.0), v)

    def alta(ids: list[int], k: str) -> float | None:
        vals = [max(p[c][k], 1 - p[c][k]) for c in ids if c in p and k in p[c]]
        return round(sum(v >= CORTE for v in vals) / len(vals), 4) if vals else None

    peso = {"com": pop["com_sinal"] / (pop["com_sinal"] + pop["sem_sinal"])}
    out: dict = {"populacao_casos": pop, "amostra": {"com_sinal": len(com), "sem_sinal": len(sem)},
                 "mensagens": len(tarefas), "falhas": falhas, "vl_custo_usd": round(custo, 4), "pc_alta": {}}
    for k in qs:
        a_com, a_sem = alta(com, k), alta(sem, k)
        pond = round(peso["com"] * a_com + (1 - peso["com"]) * a_sem, 4) if a_com is not None and a_sem is not None else None
        out["pc_alta"][k] = {"com_sinal": a_com, "sem_sinal": a_sem, "ponderado": pond}
    sim = lambda c, k: p[c].get(k, 0) >= 0.5  # noqa: E731
    ok = [c for c in casos if c in p]
    saiu = [c for c in ok if sim(c, "A7_antiga") and not sim(c, "A7_nova")]
    out["trocas"] = {
        "a7_antiga_sim": sum(sim(c, "A7_antiga") for c in ok), "a7_nova_sim": sum(sim(c, "A7_nova") for c in ok),
        "antiga_sim_nova_nao": len(saiu), "destes_a13_sim": sum(sim(c, "A13") for c in saiu),
        "antiga_nao_nova_sim": sum(sim(c, "A7_nova") and not sim(c, "A7_antiga") for c in ok),
    }
    a7n, a13 = out["pc_alta"]["A7_nova"]["ponderado"], out["pc_alta"]["A13"]["ponderado"]
    out["publicar"] = bool(a7n is not None and a13 is not None and a7n >= 0.88 and a13 >= 0.89)
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    SAIDA.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return out


if __name__ == "__main__":
    print(json.dumps(rodar(), ensure_ascii=False, indent=1))
