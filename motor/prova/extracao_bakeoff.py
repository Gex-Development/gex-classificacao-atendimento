"""Bake-off do LLM de extração (T016, research R5) — `motor prova extracao --modelos a,b,c`.

(a) Identificadores: cada modelo lê as 40 conversas da prova (motor/prova/dataset.py) e devolve candidatos.
    Os candidatos são testados no lake (Athena, `pedidos_por_chaves`, janela 2026-03-01..2026-09-30):
    e-mail/telefone só como hash (normaliza), código de pedido como está. Mede:
    conversas com candidato confirmado, candidatos falsos (extraídos e ausentes do lake), custo e latência.
(b) Valor da oferta: mensagens do agente com B1 = sim no gabarito humano
    (legado/prova/gabarito_mensagens.json)
    contra a saída do modelo.

Nada de PII sai daqui: candidatos ficam em memória; o JSON de resultado só tem contagens, ids de conversa,
valores de oferta e custos.
"""

from __future__ import annotations

import json
import re
import statistics
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from motor.config import RAIZ
from motor.identificacao import extracao
from motor.identificacao.normaliza import hs_telefone10, id_cliente
from motor.prova.dataset import LEGADO, Caso, carregar

MODELOS_PADRAO = ("google/gemini-2.5-flash", "openai/gpt-4.1-mini", "anthropic/claude-haiku-4.5")
JANELA = ("2026-03-01", "2026-09-30")
SAIDA = LEGADO / "prova/resultado_extracao.json"
GABARITO = LEGADO / "prova/gabarito_mensagens.json"
RESEARCH = RAIZ / "specs/001-classificacao-atendimentos/research.md"
ORCAMENTO_USD = 1.0
PARALELO = 6


# ---------------------------------------------------------------------------------- gabarito de oferta


def valor_esperado(txt: str | None) -> tuple[float | None, str | None]:
    """'30%' → (30, pc); '$15' / '47,04' / '300' → usd (sem % no rotulador é dólar); '' → (None, None)."""
    t = (txt or "").strip()
    if not t:
        return None, None
    un = "pc" if "%" in t else "usd"
    num = re.sub(r"[^0-9,.]", "", t)
    if "," in num and "." not in num:
        num = num.replace(",", ".")
    num = num.replace(",", "")
    try:
        return float(num), un
    except ValueError:
        return None, None


def _contexto(c: Caso, idx: int, n: int = 4) -> str:
    ant = c.msgs[max(0, idx - n) : idx]
    return "\n\n".join(f"[{'CUSTOMER' if m.autor == 'cliente' else 'AGENT'}] {m.texto[:1000]}" for m in ant)


# ------------------------------------------------------------------------------------------ execução


def _identificadores(modelo: str, casos: list[Caso]) -> dict[str, dict[str, Any]]:
    def um(c: Caso) -> tuple[str, dict[str, Any]]:
        try:
            r = extracao.extrair_identificadores(c.msgs, modelo=modelo)
            return c.conv, {"cand": r, "custo": r.uso.vl_custo_usd, "lat": r.uso.vl_latencia_s, "erro": None}
        except extracao.ErroExtracao as e:
            return c.conv, {"cand": None, "custo": 0.0, "lat": None, "erro": str(e)[:80]}

    with ThreadPoolExecutor(PARALELO) as ex:
        return dict(ex.map(um, casos))


def _ofertas(modelo: str, itens: list[tuple[Caso, int, dict]]) -> list[dict[str, Any]]:
    def um(item: tuple[Caso, int, dict]) -> dict[str, Any]:
        c, idx, rot = item
        esp_vl, esp_un = valor_esperado(rot.get("valor"))
        base = {"conv": c.conv, "idx": idx, "b2": rot.get("b2"), "esp_vl": esp_vl, "esp_un": esp_un}
        try:
            r = extracao.extrair_valor_oferta(c.msgs[idx].texto, _contexto(c, idx), modelo=modelo)
            return base | {
                "vl": r.vl,
                "un": r.cd_unidade,
                "custo": r.uso.vl_custo_usd,
                "lat": r.uso.vl_latencia_s,
                "erro": None,
            }
        except extracao.ErroExtracao as e:
            return base | {"vl": None, "un": None, "custo": 0.0, "lat": None, "erro": str(e)[:80]}

    with ThreadPoolExecutor(PARALELO) as ex:
        return list(ex.map(um, itens))


def _lake(cands: list[extracao.Candidatos]) -> tuple[set[str], set[str], set[str]]:
    """Uma consulta só, com a união dos candidatos de todos os modelos. Devolve os conjuntos confirmados."""
    from motor.fontes.lake import pedidos_por_chaves

    ids = sorted({h for c in cands for e in c.emails if (h := id_cliente(e))})
    tels = sorted({h for c in cands for t in c.telefones if (h := hs_telefone10(t))})
    cods = sorted({p for c in cands for p in c.pedidos})
    if not (ids or tels or cods):
        return set(), set(), set()
    df = pedidos_por_chaves(ids, tels, cods, *JANELA)
    lake_ids = set(df["id_cliente"].dropna()) & set(ids)
    lake_tels = set(df["hs_telefone10"].dropna()) & set(tels)
    lake_cods = {x for v in df["ids_pedido_citavel"].dropna() for x in json.loads(v)} & set(cods)
    return lake_ids, lake_tels, lake_cods


def _pct(a: int, b: int) -> float | None:
    return round(100 * a / b, 1) if b else None


def _metricas_ids(res: dict[str, dict], conf: tuple[set[str], set[str], set[str]]) -> dict[str, Any]:
    lake_ids, lake_tels, lake_cods = conf
    n = len(res)
    com_cand = confirmadas = tot = falsos = erros = 0
    por_tipo = {k: {"extraidos": 0, "confirmados": 0} for k in ("pedido", "email", "telefone")}
    conv_conf: list[str] = []
    for conv, r in res.items():
        c = r["cand"]
        if c is None:
            erros += 1
            continue
        chaves = (
            [("pedido", p in lake_cods) for p in c.pedidos]
            + [("email", id_cliente(e) in lake_ids) for e in c.emails]
            + [("telefone", hs_telefone10(t) in lake_tels) for t in c.telefones]
        )
        for tipo, ok in chaves:
            por_tipo[tipo]["extraidos"] += 1
            por_tipo[tipo]["confirmados"] += int(ok)
        tot += len(chaves)
        falsos += sum(1 for _, ok in chaves if not ok)
        if chaves:
            com_cand += 1
        if any(ok for _, ok in chaves):
            confirmadas += 1
            conv_conf.append(conv)
    lats = [r["lat"] for r in res.values() if r["lat"] is not None]
    custo = sum(r["custo"] for r in res.values())
    return {
        "n_conversas": n,
        "erros": erros,
        "conversas_com_candidato": com_cand,
        "conversas_confirmadas": confirmadas,
        "pc_conversas_confirmadas": _pct(confirmadas, n),
        "candidatos": tot,
        "candidatos_falsos": falsos,
        "pc_precisao_candidatos": _pct(tot - falsos, tot),
        "por_tipo": por_tipo,
        "custo_usd": round(custo, 5),
        "custo_por_conversa_usd": round(custo / n, 6) if n else None,
        "latencia_p50_s": round(statistics.median(lats), 2) if lats else None,
        "latencia_p95_s": round(sorted(lats)[max(0, int(0.95 * len(lats)) - 1)], 2) if lats else None,
        "_conv_confirmadas": conv_conf,
    }


def _metricas_oferta(res: list[dict]) -> dict[str, Any]:
    com = [r for r in res if r["esp_vl"] is not None]
    sem = [r for r in res if r["esp_vl"] is None]
    certo = sum(
        1
        for r in com
        if r["un"] == r["esp_un"] and r["vl"] is not None and abs(r["vl"] - r["esp_vl"]) <= 0.01
    )
    un_certa = sum(1 for r in com if r["un"] == r["esp_un"])
    lats = [r["lat"] for r in res if r["lat"] is not None]
    return {
        "n_mensagens": len(res),
        "com_valor_no_gabarito": len(com),
        "acertos_valor_e_unidade": certo,
        "pc_acerto": _pct(certo, len(com)),
        "pc_unidade_certa": _pct(un_certa, len(com)),
        "sem_valor_no_gabarito": len(sem),
        "sem_valor_modelo_devolveu_nulo": sum(1 for r in sem if r["vl"] is None),
        "erros": sum(1 for r in res if r["erro"]),
        "custo_usd": round(sum(r["custo"] for r in res), 5),
        "latencia_p50_s": round(statistics.median(lats), 2) if lats else None,
    }


def rodar(modelos: list[str], escrever_research: bool = True) -> dict[str, Any]:
    casos = carregar()
    por_conv = {c.conv: c for c in casos}
    gab = [g for g in json.loads(GABARITO.read_text()) if g.get("b1") == "sim"]
    itens = [
        (por_conv[str(g["conv"])], int(g["idx"]), g)
        for g in gab
        if str(g["conv"]) in por_conv and int(g["idx"]) < len(por_conv[str(g["conv"])].msgs)
    ]

    res_ids: dict[str, dict] = {}
    res_of: dict[str, list] = {}
    gasto = 0.0
    for m in modelos:
        if gasto >= ORCAMENTO_USD:
            print(f"orçamento de US$ {ORCAMENTO_USD} atingido; pulando {m}")
            continue
        print(f"[{m}] identificadores em {len(casos)} conversas…", flush=True)
        res_ids[m] = _identificadores(m, casos)
        print(f"[{m}] valor da oferta em {len(itens)} mensagens…", flush=True)
        res_of[m] = _ofertas(m, itens)
        gasto += sum(r["custo"] for r in res_ids[m].values()) + sum(r["custo"] for r in res_of[m])
        print(f"[{m}] gasto acumulado US$ {gasto:.4f}", flush=True)

    print("consultando o lake (uma consulta, só hashes e códigos)…", flush=True)
    conf = _lake([r["cand"] for rs in res_ids.values() for r in rs.values() if r["cand"] is not None])

    met = {
        m: {"identificadores": _metricas_ids(res_ids[m], conf), "valor_oferta": _metricas_oferta(res_of[m])}
        for m in res_ids
    }
    achaveis = (
        set().union(*(set(v["identificadores"]["_conv_confirmadas"]) for v in met.values())) if met else set()
    )
    for v in met.values():
        ids = v["identificadores"]
        ids["pc_cobertura_vs_uniao"] = _pct(len(ids.pop("_conv_confirmadas")), len(achaveis))

    rec = recomendar(met)
    resultado = {
        "gerado_em_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "janela_lake": JANELA,
        "n_conversas": len(casos),
        "n_mensagens_oferta": len(itens),
        "conversas_achaveis_uniao": len(achaveis),
        "modelos": met,
        "recomendacao": rec,
        "custo_total_usd": round(gasto, 4),
        "detalhe_oferta": {
            m: [{k: r[k] for k in ("conv", "idx", "b2", "esp_vl", "esp_un", "vl", "un")} for r in rs]
            for m, rs in res_of.items()
        },
    }
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    SAIDA.write_text(json.dumps(resultado, ensure_ascii=False, indent=1))
    print(tabela(resultado))
    print(f"\nRecomendação: {rec['modelo']} — {rec['motivo']}")
    print(f"Custo total: US$ {gasto:.4f} · resultado em {SAIDA.relative_to(RAIZ)}")
    if escrever_research:
        _anexar_research(resultado)
    return resultado


def recomendar(met: dict[str, dict]) -> dict[str, str | None]:
    """Critério R5: o identificador precisa existir no lake (conversas confirmadas), depois custo.

    Elegíveis: os que empatam (±1) no máximo de conversas confirmadas e ficam a até 10 p.p. da melhor
    precisão de candidatos (candidato falso só custa uma chave a mais na consulta ao lake, que o valida).
    Entre os elegíveis: maior acerto no valor da oferta; depois menor custo.
    """
    if not met:
        return {"modelo": None, "motivo": "nenhum modelo rodou"}
    ids = {m: v["identificadores"] for m, v in met.items()}
    max_conf = max(i["conversas_confirmadas"] for i in ids.values())
    max_prec = max(i["pc_precisao_candidatos"] or 0 for i in ids.values())
    eleg = [
        m
        for m, i in ids.items()
        if i["conversas_confirmadas"] >= max_conf - 1 and (i["pc_precisao_candidatos"] or 0) >= max_prec - 10
    ]

    def chave(m: str) -> tuple:
        o = met[m]["valor_oferta"]
        return (-(o["pc_acerto"] or 0), ids[m]["custo_usd"] + o["custo_usd"])

    melhor = min(eleg, key=chave)
    i, o = ids[melhor], met[melhor]["valor_oferta"]
    return {
        "modelo": melhor,
        "motivo": (
            f"{i['conversas_confirmadas']}/{i['n_conversas']} conversas confirmadas no lake, "
            f"precisão de candidatos {i['pc_precisao_candidatos']}%, valor da oferta {o['pc_acerto']}%, "
            f"US$ {i['custo_por_conversa_usd']}/conversa, latência p50 {i['latencia_p50_s']} s"
        ),
    }


def tabela(r: dict[str, Any]) -> str:
    cab = (
        f"{'modelo':30} {'conf.':>7} {'%conf':>6} {'cobert':>6} {'cand':>5} {'falsos':>6} {'prec%':>6} "
        f"{'oferta%':>7} {'unid%':>6} {'US$ ids':>8} {'US$ of.':>8} {'p50 s':>6}"
    )
    linhas = [cab, "-" * len(cab)]
    for m, v in r["modelos"].items():
        i, o = v["identificadores"], v["valor_oferta"]
        linhas.append(
            f"{m:30} {i['conversas_confirmadas']:>3}/{i['n_conversas']:<3} "
            f"{i['pc_conversas_confirmadas'] or 0:>6} "
            f"{i['pc_cobertura_vs_uniao'] or 0:>6} {i['candidatos']:>5} {i['candidatos_falsos']:>6} "
            f"{i['pc_precisao_candidatos'] or 0:>6} {o['pc_acerto'] or 0:>7} {o['pc_unidade_certa'] or 0:>6} "
            f"{i['custo_usd']:>8.4f} {o['custo_usd']:>8.4f} {i['latencia_p50_s'] or 0:>6}"
        )
    return "\n".join(linhas)


def _anexar_research(r: dict[str, Any]) -> None:
    """Anexa (ou substitui) a seção do resultado sob R5 em research.md. Só números, sem PII."""
    titulo = "### Resultado do bake-off de extração"
    linhas = [
        titulo,
        "",
        f"Rodado em {r['gerado_em_utc'][:10]} por `motor prova extracao` "
        f"({r['n_conversas']} conversas da prova; {r['n_mensagens_oferta']} mensagens de oferta do gabarito; "
        f"lake {r['janela_lake'][0]}..{r['janela_lake'][1]}; todos via OpenRouter com ZDR). "
        f"Conversas achadas por pelo menos um modelo: {r['conversas_achaveis_uniao']}. "
        f"Detalhe em `legado/prova/resultado_extracao.json`.",
        "",
        "| Modelo | Conversas confirmadas no lake | Cobertura vs. união | Candidatos (falsos) | Precisão | "
        "Valor da oferta (valor+unidade) | Custo ids US$/conv | Custo total US$ | Latência p50 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for m, v in r["modelos"].items():
        i, o = v["identificadores"], v["valor_oferta"]
        linhas.append(
            f"| {m} | {i['conversas_confirmadas']}/{i['n_conversas']} ({i['pc_conversas_confirmadas']}%) | "
            f"{i['pc_cobertura_vs_uniao']}% | {i['candidatos']} ({i['candidatos_falsos']}) | "
            f"{i['pc_precisao_candidatos']}% | {o['acertos_valor_e_unidade']}/{o['com_valor_no_gabarito']} "
            f"({o['pc_acerto']}%) | {i['custo_por_conversa_usd']} | {i['custo_usd'] + o['custo_usd']:.4f} | "
            f"{i['latencia_p50_s']} s |"
        )
    linhas += [
        "",
        "Por tipo de candidato (confirmados/extraídos): "
        + " · ".join(
            f"{m.split('/')[-1]}: "
            + ", ".join(
                f"{t} {d['confirmados']}/{d['extraidos']}"
                for t, d in v["identificadores"]["por_tipo"].items()
            )
            for m, v in r["modelos"].items()
        )
        + ".",
        "",
        "Regra de escolha (`recomendar`): elegíveis os que empatam (±1) em conversas confirmadas e "
        "ficam a até 10 p.p. da melhor precisão (candidato falso só custa uma chave a mais na consulta, "
        "e o lake o descarta); "
        "entre eles, maior acerto no valor da oferta e depois menor custo. Mensagens de oferta sem valor no "
        "gabarito (bônus, reenvio, restocking) ficam fora do acerto.",
    ]
    linhas += [
        "",
        f"**Escolhido**: `{r['recomendacao']['modelo']}` — {r['recomendacao']['motivo']}. "
        f"Custo total do bake-off: US$ {r['custo_total_usd']}.",
        "",
    ]
    bloco = "\n".join(linhas)
    txt = RESEARCH.read_text()
    ini = txt.find("## R5.")
    fim = txt.find("\n## R6.", ini)
    if ini < 0 or fim < 0:
        return
    sec = txt[ini:fim]
    if titulo in sec:
        sec = sec[: sec.index(titulo)].rstrip() + "\n\n" + bloco
    else:
        sec = sec.rstrip() + "\n\n" + bloco
    RESEARCH.write_text(txt[:ini] + sec.rstrip() + "\n" + txt[fim:])
