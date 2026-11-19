"""Rotulador por IA (segunda opinião ao Jev), decisão do Gabriel em 30/09.

Um LLM forte com ZDR (Claude Opus 4.5) lê o caso inteiro + a Ficha + o histórico de compras, aplica a taxonomia v3
(critérios e regras gerais do YAML) e devolve motivo, submotivo, certeza e justificativa curta em PT.
Uso: `uv run python -m motor.prova.rotulador_ia --teste` (mede contra os rótulos do Gabriel) ou `--duvidas`
(roda nos casos em que o Jev ficou em dúvida). Nada vai para o banco; saída em legado/prova/rotulos_ia.json.
Os casos rotulados pelo Gabriel NUNCA entram no prompt como exemplo (senão o teste fica contaminado).
"""

from __future__ import annotations

import glob
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx
import yaml
from sqlalchemy import text

from motor.config import RAIZ
from motor.fontes import chatwoot
from motor.identificacao.extracao import _chamar, _schema
from motor.persistencia.db import engine
from motor.prova.resumo_pedido import historico_cliente, historico_para_jev, resumos
from motor.sensor.state import limpar, mascarar

MODELO = "anthropic/claude-opus-4.5"
TAXO = RAIZ / "catalogo/v3-rascunho/taxonomia_motivos.yaml"
SAIDA = RAIZ / "legado/prova/rotulos_ia.json"
JEV = RAIZ / "legado/prova/taxonomia_jev_ficha.json"
ROT = ("/private/tmp/claude-501/-Users-gabrielbngomes-Documents-gex-classificacao-atendimento/"
       "d015de96-4c42-4a96-afa7-89021193cad1/scratchpad/rotulos/rotulos_motivo_amb/")
MAX_MSG, MAX_CONV = 1500, 30000


def _sistema(t: dict) -> str:
    regras = "\n".join(f"- {k}: {' '.join(v.split())}" for k, v in (t.get("regras_gerais") or {}).items())
    motivos = []
    for m in t["motivos"]:
        subs = "\n".join(f"    * {s['nome']}: {' '.join(s['criterio_en'].split())}" for s in (m.get("submotivos") or []))
        motivos.append(f"## {m['nome']}\n{' '.join(m['criterio_en'].split())}\n" + (f"  Sub-reasons:\n{subs}" if subs else "  (no sub-reason)"))
    return f"""You are a senior customer-support quality analyst for a US nutraceutical e-commerce company.
Classify WHY the customer contacted us (the contact reason), reading the WHOLE case: all customer and agent messages,
plus order_summary (bank data: what was bought, refunds, dates) and customer_purchase_history (all purchases of this
person, any account, with traffic source). {' '.join(t['instrucao_c1_en'].split())}

General rules:
{regras}
- Bank data only disambiguates facts; the customer's text decides the reason.
- Ask yourself "why does the customer want what they ask for?". The answer is the reason, wherever it appears in the case.

Reasons and sub-reasons (pick exactly one reason; pick the sub-reason by its name, or "" if the reason has none):
{chr(10).join(motivos)}

Answer in JSON. `justificativa` in Brazilian Portuguese, max 2 short sentences, NO names, emails, phones or order codes.
`certeza`: "alta" if the case clearly fits, "media" if two reasons compete but one is better, "baixa" if unclear."""


def _entrada(msgs: list, resumo: dict) -> str:
    linhas = [f"[{'CUSTOMER' if m.autor == 'cliente' else 'AGENT'} {m.dt_utc[:16]}] {mascarar(limpar(m.texto))[:MAX_MSG]}"
              for m in msgs if limpar(m.texto)]
    conv = "\n\n".join(linhas)
    if len(conv) > MAX_CONV:
        conv = conv[:MAX_CONV // 2] + "\n\n[...]\n\n" + conv[-MAX_CONV // 2:]
    return f"CASE MESSAGES:\n{conv}\n\nORDER DATA:\n{json.dumps(resumo, ensure_ascii=False)}"


def _com_conexao(fn, ids):
    c = engine().connect()
    try:
        return fn(c, ids)
    finally:
        try:
            c.invalidate()
        except Exception:
            pass


def rotular(ids: list[int], paralelo: int = 8) -> dict[str, dict]:
    t = yaml.safe_load(TAXO.read_text())
    nomes = [m["nome"] for m in t["motivos"]]
    schema = _schema("rotulo", {"motivo": {"type": "string", "enum": nomes}, "submotivo": {"type": "string"},
                                "certeza": {"type": "string", "enum": ["alta", "media", "baixa"]},
                                "justificativa": {"type": "string"}})
    sistema = _sistema(t)
    with engine().connect() as c:
        ponte: dict[int, list[int]] = {}
        for r in c.execute(text("SELECT id_caso, id_conversa FROM ponte_caso_conversa WHERE id_caso IN :i").bindparams(i=tuple(ids))):
            ponte.setdefault(r.id_caso, []).append(r.id_conversa)
    # resumos/histórico leem o banco e depois o lake (minutos): conexão própria e descartável, para o RDS não derrubar
    # uma conexão parada no meio e quebrar o rollback de saída
    res = _com_conexao(resumos, ids)
    hist = _com_conexao(historico_cliente, ids)
    for k, h in hist.items():
        if h and k in res:
            res[k]["customer_purchase_history"] = historico_para_jev(h)
    with chatwoot.conexao() as cn:
        cw = chatwoot.mensagens_das_conversas(cn, sorted({cv for k in ids for cv in ponte.get(k, [])}))
    out, custo = {}, 0.0

    def um(k: int, http: httpx.Client):
        ms = sorted((m for cv in ponte.get(k, []) for m in cw.get(cv, [])), key=lambda m: (m.dt_utc, m.id))
        return _chamar(sistema, _entrada(ms, res.get(k, {"identified": False})), schema, MODELO, http, max_tokens=600)

    with httpx.Client(timeout=180) as http, ThreadPoolExecutor(paralelo) as ex:
        futs = {ex.submit(um, k, http): k for k in ids}
        for f in as_completed(futs):
            k = futs[f]
            try:
                r, uso = f.result()
                out[str(k)] = r
                custo += uso.vl_custo_usd
            except Exception as e:
                print(f"caso {k}: {str(e)[:120]}")
    print(f"{len(out)} casos rotulados pela IA, custo US$ {custo:.2f}")
    return out


def rotulos_gabriel() -> dict[str, str]:
    nome = {m["codigo"]: m["nome"] for m in yaml.safe_load(TAXO.read_text())["motivos"]}
    dados = {}
    for f in ("legado/prova/rotulador_motivo_dados_leva1.json", "legado/prova/rotulador_motivo_dados.json"):
        for c in json.loads((RAIZ / f).read_text())["casos"]:
            dados[c["caso"]] = c
    rot = {}
    for f in glob.glob(ROT + "*.json"):
        x = json.load(open(f)); x = x.get("data", x)
        if x.get("motivo"):
            rot[dados.get(x["caso"], {}).get("caso_atual") or x["caso"]] = nome.get(x["motivo"], x["motivo"])
    return rot


def main() -> None:
    feitos = json.loads(SAIDA.read_text()) if SAIDA.exists() else {}
    if "--teste" in sys.argv:
        rot = rotulos_gabriel()
        falta = [int(k) for k in rot if k not in feitos]
        feitos.update(rotular(falta))
        SAIDA.write_text(json.dumps(feitos, ensure_ascii=False))
        jev = {str(r["caso"]): r["C1v3"] for r in json.loads(JEV.read_text())["casos"]}
        ok = [k for k, g in rot.items() if feitos.get(k, {}).get("motivo") == g]
        print(f"IA concorda com o Gabriel em {len(ok)}/{len(rot)}; Jev concorda em {sum(jev.get(k, {}).get('r') == g for k, g in rot.items())}/{len(rot)}")
        for k, g in rot.items():
            ia = feitos.get(k, {})
            if ia.get("motivo") != g:
                print(f"  {k}: Gabriel={g} | IA={ia.get('motivo')} ({ia.get('certeza')}) — {ia.get('justificativa')}")
    if "--duvidas" in sys.argv:
        rs = json.loads(JEV.read_text())["casos"]
        amb = [r["caso"] for r in rs if (r["C1v3"]["conf"] < 0.65 or r["C1v3"]["margem"] < 0.3) and str(r["caso"]) not in feitos]
        feitos.update(rotular(amb))
        SAIDA.write_text(json.dumps(feitos, ensure_ascii=False))


if __name__ == "__main__":
    main()
