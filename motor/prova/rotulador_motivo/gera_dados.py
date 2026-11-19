"""Gera os dados do Rotulador de Motivo: ~60 casos reais estratificados pelo motivo que o Jev deu.

Conversa lida do Chatwoot só em memória → limpa, mascarada e traduzida para PT pelo LLM (ZDR).
Saída em `legado/` (gitignored, contém texto de conversa): `legado/prova/rotulador_motivo_dados.json`.
Metade dos casos leva a sugestão do Jev (para medir viés de ancoragem); a outra metade vai "cega".
"""

from __future__ import annotations

import json
import random
from concurrent.futures import ThreadPoolExecutor

import httpx
from sqlalchemy import text

from motor.config import RAIZ
from motor.fontes import chatwoot
from motor.identificacao.extracao import MODELO_PADRAO, _chamar, _schema
from motor.persistencia.db import engine
from motor.sensor.state import limpar, mascarar

SAIDA = RAIZ / "legado/prova/rotulador_motivo_dados.json"
POR_MOTIVO = 5
MAX_MSGS = 30
MAX_CHARS = 1500
SEMENTE = 20260929

_PROMPT = """You receive a customer-support conversation as a JSON list of messages (customer or agent).
For EACH message, in the same order, return:
- en: the original English text with personal data removed: replace people's names (customer and agent \
signatures, greetings) with [NAME], street addresses with [ADDRESS]; keep everything else verbatim \
(keep [EMAIL], [ORDER], [PHONE] placeholders).
- pt: a faithful Brazilian Portuguese translation of that masked text (same placeholders, no summary, \
keep money values and product names).
Return exactly one item per input message."""
_ITEM = {"type": "object", "properties": {"en": {"type": "string"}, "pt": {"type": "string"}},
         "required": ["en", "pt"], "additionalProperties": False}
SCHEMA = _schema("translation", {"msgs": {"type": "array", "items": _ITEM}})


def amostrar() -> list[dict]:
    sql = text("""
      SELECT d.id_caso, e.cd_motivo_principal, e.cd_submotivo, e.cd_faixa_min, e.js_trajetoria_motivos,
             v.nr_display, v.cd_canal, v.nm_caixa
      FROM dim_caso d JOIN dim_conversa v ON v.id_conversa = d.id_conversa_ancora
      JOIN fct_caso_extrato e ON e.id_caso = d.id_caso
      WHERE v.fl_caso_real = 1 AND e.cd_motivo_principal IS NOT NULL""")
    with engine().connect() as c:
        linhas = [dict(r._mapping) for r in c.execute(sql)]
        ponte = {}
        for r in c.execute(text("SELECT id_caso, id_conversa FROM ponte_caso_conversa")):
            ponte.setdefault(r.id_caso, []).append(r.id_conversa)
    rnd = random.Random(SEMENTE)
    por: dict[str, list[dict]] = {}
    for r in linhas:
        por.setdefault(r["cd_motivo_principal"], []).append(r)
    escolhidos = []
    for motivo, rs in sorted(por.items()):
        rnd.shuffle(rs)
        # metade com confiança baixa (fronteira), metade alta
        baixa = [r for r in rs if r["cd_faixa_min"] != "alta"]
        alta = [r for r in rs if r["cd_faixa_min"] == "alta"]
        pega = (baixa[: (POR_MOTIVO + 1) // 2] + alta)[:POR_MOTIVO]
        if len(pega) < POR_MOTIVO:
            pega += [r for r in baixa if r not in pega][: POR_MOTIVO - len(pega)]
        escolhidos += pega
    for r in escolhidos:
        r["conversas"] = sorted(ponte.get(r["id_caso"], []))
    rnd.shuffle(escolhidos)
    for i, r in enumerate(escolhidos):
        r["mostra_jev"] = i % 2 == 0
    return escolhidos


def traduzir(msgs: list[dict], http: httpx.Client) -> tuple[list[dict], float]:
    entrada = json.dumps([{"from": m["q"], "text": m["x"]} for m in msgs], ensure_ascii=False)
    saida, uso = _chamar(_PROMPT, entrada, SCHEMA, MODELO_PADRAO, http, max_tokens=16000)
    itens = saida.get("msgs") or []
    if len(itens) != len(msgs):
        raise RuntimeError(f"tradução devolveu {len(itens)} itens para {len(msgs)} mensagens")
    for m, t in zip(msgs, itens):
        m["x"], m["pt"] = t["en"], t["pt"]
    return msgs, uso.vl_custo_usd


def main() -> None:
    casos = amostrar()
    ids = sorted({cv for c in casos for cv in c["conversas"]})
    with chatwoot.conexao() as cn:
        msgs = chatwoot.mensagens_das_conversas(cn, ids)
    for c in casos:
        todas = sorted((m for cv in c["conversas"] for m in msgs.get(cv, [])), key=lambda m: (m.dt_utc, m.id))
        c["msgs"] = [{"q": "c" if m.autor == "cliente" else "a", "t": m.dt_utc[5:16].replace("T", " "),
                      "x": mascarar(limpar(m.texto))[:MAX_CHARS]} for m in todas if limpar(m.texto)]
        c["qt_msgs_total"] = len(c["msgs"])
        c["msgs"] = c["msgs"][:MAX_MSGS]
    custo = 0.0
    with httpx.Client(timeout=180) as http, ThreadPoolExecutor(12) as ex:
        futs = {ex.submit(traduzir, c["msgs"], http): c for c in casos}
        for f, c in futs.items():
            try:
                c["msgs"], cu = f.result()
                custo += cu
            except Exception as e:  # sem tradução, o caso fica só em EN com nomes não mascarados → descarta
                print(f"caso {c['id_caso']}: {e}")
                c["msgs"] = None
    casos = [c for c in casos if c["msgs"]]
    out = {"versao": "rotulador-motivo 2026-09-29", "casos": [{
        "caso": str(c["id_caso"]), "display": c["nr_display"], "canal": c["cd_canal"], "caixa": c["nm_caixa"],
        "qt_conversas": len(c["conversas"]), "qt_msgs_total": c["qt_msgs_total"],
        "jev": {"motivo": c["cd_motivo_principal"], "sub": c["cd_submotivo"], "faixa": c["cd_faixa_min"]}
        if c["mostra_jev"] else None,
        "jev_oculto": {"motivo": c["cd_motivo_principal"], "sub": c["cd_submotivo"], "faixa": c["cd_faixa_min"]},
        "msgs": c["msgs"]} for c in casos]}
    SAIDA.write_text(json.dumps(out, ensure_ascii=False))
    print(f"{len(casos)} casos, custo US$ {custo:.3f} → {SAIDA}")


if __name__ == "__main__":
    main()
