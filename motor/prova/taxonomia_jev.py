"""Teste da taxonomia no Jev: roda C1/C2 da lista atual (v2) e da proposta (v3) em todos os casos reais.

Mede o que importa para a lista ser boa para o Jev: confiança, margem entre a 1ª e a 2ª opção, e quais PARES de
opções disputam entre si (sinal de fronteira mal definida → fundir ou reescrever). Não grava nada no banco;
saída bruta (sem texto) em `legado/prova/taxonomia_jev.json`. Uso: `uv run python -m motor.prova.taxonomia_jev`.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx
import yaml
from sqlalchemy import text

from motor.config import RAIZ
from motor.fechamento import _slug
from motor.fontes import chatwoot
from motor.persistencia.db import engine
from motor.sensor import jev
from motor.sensor.etapa import perguntas
from motor.sensor.state import Msg, montar

COM_FICHA = "--com-ficha" in sys.argv
SAIDA = RAIZ / ("legado/prova/taxonomia_jev_ficha.json" if COM_FICHA else "legado/prova/taxonomia_jev.json")
FRASE_FICHA = (" Use order_summary (bank data) to check facts: whether an upsell/extra was actually bought, what was "
               "purchased and when; the text decides the reason, the order data only disambiguates. An upsell in "
               "order_summary is NOT a reason by itself: use Cobrança/Upsell only if the customer's text complains about "
               "extra bottles, an extra product, an extra charge or the amount. If the text is about something else "
               "(no reason, health, results, delivery, being pushed by our sales messages), ignore the upsell. "
               "customer_purchase_history lists ALL purchases of this person (any account), with traffic_source "
               "(e.g. sms_monetizacao, email, call center, afiliado); `linked` marks the order of this case. Use it only "
               "as context to understand which purchase the customer is talking about.")
TAXO_V3 = RAIZ / "catalogo/v3-rascunho/taxonomia_motivos.yaml"
PARALELO = 16
GOLPE_YAML = RAIZ / "catalogo/v3-rascunho/pergunta_acusou_golpe.yaml"


def _golpe() -> dict:
    """A13 (acusou de golpe) adaptada para o caso inteiro, só para medir a frequência no teste."""
    q = yaml.safe_load(GOLPE_YAML.read_text())[0]
    return {"tipo": "noul", "criterios": q["criterios"],
            "instrucao": "Read the WHOLE case. Anywhere in it, does the customer accuse us of being a scam, fraud, "
                         "theft or of deceiving them (e.g. 'this is a scam', 'you are stealing my money', "
                         "'fraudulent charge', 'you tricked me')?"}


def questoes_v3() -> tuple[dict, dict]:
    t = yaml.safe_load(TAXO_V3.read_text())
    regras = " ".join(v.strip() for v in (t.get("regras_gerais") or {}).values())
    c1 = {"tipo": "choice", "instrucao": t["instrucao_c1_en"].strip() + " " + regras,
          "criterios": {m["nome"]: m["criterio_en"].strip() for m in t["motivos"]}}
    c2 = {}
    for m in t["motivos"]:
        subs = m.get("submotivos") or []
        if len(subs) < 2:
            continue
        c2[m["nome"]] = {"tipo": "choice",
                         "instrucao": f"The main contact reason of this case is '{m['nome']}'. Which sub-reason "
                                      "best describes why the customer contacted us? Read the WHOLE case.",
                         "criterios": {s["nome"]: s["criterio_en"].strip() for s in subs}}
    return c1, c2


def casos() -> list[dict]:
    with engine().connect() as c:
        rs = [dict(r._mapping) for r in c.execute(text("""
          SELECT d.id_caso, v.cd_canal, v.nm_caixa, e.cd_motivo_principal, e.cd_submotivo
          FROM dim_caso d JOIN dim_conversa v ON v.id_conversa = d.id_conversa_ancora
          LEFT JOIN fct_caso_extrato e ON e.id_caso = d.id_caso WHERE v.fl_caso_real = 1"""))]
        ponte: dict[int, list[int]] = {}
        for r in c.execute(text("SELECT id_caso, id_conversa FROM ponte_caso_conversa")):
            ponte.setdefault(r.id_caso, []).append(r.id_conversa)
    for r in rs:
        r["conversas"] = ponte.get(r["id_caso"], [])
    return rs


def _m(mk: jev.Marca) -> dict:
    return {"r": mk.ds_resposta, "conf": mk.vl_confianca, "margem": mk.vl_margem, "p": mk.js_probabilidades}


GOLPE = None


def rodar_caso(c: dict, msgs: list, q2v: dict, c1v3: dict, c2v3: dict, http: httpx.Client,
               resumo: dict | None = None) -> dict:
    st = montar(msgs, None, c["cd_canal"], c["nm_caixa"], order_summary=resumo)
    r1 = jev.decidir(st, {"C1v2": q2v["C1"], "C1v3": c1v3, "GOLPE": GOLPE}, session_id=f"tax-{c['id_caso']}", cliente=http)
    out = {"caso": c["id_caso"], "qt_msgs": len(msgs), "qt_msgs_cliente": sum(m.autor == "cliente" for m in msgs),
           "C1v2": _m(r1.marcas["C1v2"]), "C1v3": _m(r1.marcas["C1v3"]),
           "golpe": r1.marcas["GOLPE"].vl_prob_sim, "custo": r1.vl_custo_usd}
    q = {}
    mv2, mv3 = out["C1v2"]["r"], out["C1v3"]["r"]
    cod2 = f"C2_{_slug(mv2)}" if mv2 else None
    if cod2 in q2v:
        q["C2v2"] = q2v[cod2]
    if mv3 in c2v3:
        q["C2v3"] = c2v3[mv3]
    if q:
        r2 = jev.decidir(st, q, session_id=f"tax-{c['id_caso']}", cliente=http)
        out.update({k: _m(v) for k, v in r2.marcas.items()})
        out["custo"] += r2.vl_custo_usd
    return out


def main() -> None:
    feitos = {}
    if SAIDA.exists() and "--refazer" not in sys.argv:
        feitos = {r["caso"]: r for r in json.loads(SAIDA.read_text())["casos"]}
    qs = perguntas("C_fechamento")
    q2v = {k: {kk: v[kk] for kk in ("tipo", "instrucao", "criterios")} for k, v in qs.items()}
    c1v3, c2v3 = questoes_v3()
    if COM_FICHA:
        c1v3 = {**c1v3, "instrucao": c1v3["instrucao"] + FRASE_FICHA}
    global GOLPE
    GOLPE = _golpe()
    todos = [c for c in casos() if c["id_caso"] not in feitos]
    ids = sorted({cv for c in todos for cv in c["conversas"]})
    with chatwoot.conexao() as cn:
        cw = chatwoot.mensagens_das_conversas(cn, ids)
    trabalho = []
    for c in todos:
        ms = sorted((m for cv in c["conversas"] for m in cw.get(cv, [])), key=lambda m: (m.dt_utc, m.id))
        if any(m.autor == "cliente" for m in ms):
            trabalho.append((c, [Msg(m.autor, m.dt_utc, m.texto) for m in ms]))
    resumos: dict = {}
    if COM_FICHA:
        from motor.prova.resumo_pedido import historico_cliente, historico_para_jev, resumos as _resumos
        with engine().connect() as cn:
            resumos = _resumos(cn, [c["id_caso"] for c, _ in trabalho])
            hist = historico_cliente(cn, [c["id_caso"] for c, _ in trabalho])
        for k, h in hist.items():  # contexto: outras compras da pessoa (qualquer conta), com fonte de tráfego
            if k in resumos and h:
                resumos[k]["customer_purchase_history"] = historico_para_jev(h)
        print(f"order_summary: {sum(r['identified'] for r in resumos.values())} com pedido de {len(resumos)}", flush=True)
    print(f"{len(trabalho)} casos com mensagem do cliente (já feitos: {len(feitos)})", flush=True)
    res = dict(feitos)
    erros = 0
    with httpx.Client(timeout=120) as http, ThreadPoolExecutor(PARALELO) as ex:
        futs = [ex.submit(rodar_caso, c, ms, q2v, c1v3, c2v3, http, resumos.get(c["id_caso"])) for c, ms in trabalho]
        for i, f in enumerate(as_completed(futs), 1):
            try:
                r = f.result()
                res[r["caso"]] = r
            except Exception as e:
                erros += 1
                print("erro:", str(e)[:150], flush=True)
            if i % 100 == 0:
                print(f"{i}/{len(futs)}", flush=True)
    SAIDA.write_text(json.dumps({"casos": list(res.values())}, ensure_ascii=False))
    print(f"{len(res)} casos, {erros} erros, custo US$ {sum(r['custo'] for r in res.values()):.2f}")


if __name__ == "__main__":
    main()
