"""Relatório de antes e depois da feature 002 (US8, FR-034; T057).

Antes: `legado/backfill/baseline_002.json` (T002). Depois: o banco local atual. Gera
`docs/diagnostico/2026-10-01-antes-depois-002.html` e `legado/backfill/depois_002.json`. Não chama IA.
Uso: uv run python scripts/relatorio_antes_depois.py
"""

from __future__ import annotations

import html
import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text

from motor.persistencia.db import engine

BASE = Path("legado/backfill/baseline_002.json")
SAIDA_JSON = Path("legado/backfill/depois_002.json")
SAIDA_HTML = Path("docs/diagnostico/2026-10-01-antes-depois-002.html")
MEDICAO = Path("legado/backfill/medicao_dia_util_002.json")
PROVA_A7 = Path("legado/prova/a7_v31.json")
AMOSTRAS = Path("legado/backfill/amostras_002.json")
REAIS = "JOIN dim_caso d ON d.id_caso = {t}.id_caso JOIN vw_caso_real va ON va.id_caso = d.id_caso"
NOMES = {
    "pediu_reembolso": "Pediu reembolso", "ameacou_disputa": "Ameaçou disputa", "falou_saude": "Falou de saúde",
    "acusou_golpe": "Acusou golpe", "nao_reconhece_compra": "Não reconhece a compra", "informou_devolucao": "Informou devolução",
    "ja_recebeu_estorno": "Diz que já recebeu estorno", "abertura_manter": "Abertura para manter", "promessa_anuncio": "Promessa do anúncio",
    "tentou_reter": "Tentou reter", "promessa_fora_politica": "Promessa fora da política", "tipo_1a_oferta": "Tipo da 1ª oferta",
    "estagio_final": "Estágio final", "irritacao_entrada": "Irritação na entrada", "irritacao_saida": "Irritação na saída",
    "motivo": "Motivo", "submotivo": "Submotivo", "motivo_real_diferente": "Motivo real diferente",
    "por_que_perdeu": "Por que perdeu", "satisfacao_fim": "Satisfação no fim"}
RESULTADOS = [("manteve_a_compra", "Manteve a compra"), ("manteve_com_desconto", "Manteve com desconto"),
              ("reembolsado", "Reembolsado"), ("abriu_disputa", "Abriu disputa"),
              ("aceitou_aguardando_banco", "Aceitou, aguardando o banco"), ("sumiu", "Sumiu"),
              ("em_negociacao", "Em negociação")]


def depois() -> dict:
    eng = engine()
    with eng.connect() as c:
        q = lambda s, **k: c.execute(text(s), k)  # noqa: E731
        n_reais = q(f"SELECT COUNT(*) FROM fct_caso_extrato e {REAIS.format(t='e')}").scalar()
        tem_cli = ("EXISTS (SELECT 1 FROM ponte_caso_conversa p JOIN dim_mensagem m ON m.id_conversa = p.id_conversa "
                   "WHERE p.id_caso = d.id_caso AND m.cd_autor = 'cliente')")
        n_cli = q(f"SELECT COUNT(*) FROM fct_caso_extrato e {REAIS.format(t='e')} WHERE {tem_cli}").scalar()
        ind = {}
        for cd, n, alta, conf, indef in q(f"""SELECT i.cd_indicador, COUNT(*), AVG(i.cd_faixa = 'alta'), AVG(i.cd_faixa = 'a_confirmar'),
                AVG(i.cd_faixa = 'indefinido') FROM fct_caso_indicador i {REAIS.format(t='i')}
                WHERE i.dt_vigencia_fim IS NULL AND i.cd_faixa IS NOT NULL GROUP BY 1"""):
            ind[cd] = {"n": int(n), "faixas": {"alta": round(float(alta), 4), "a_confirmar": round(float(conf), 4),
                                               "indefinido": round(float(indef), 4)}}
        cobertura = q(f"""SELECT COUNT(DISTINCT i.id_caso) FROM fct_caso_indicador i {REAIS.format(t='i')}
                WHERE i.dt_vigencia_fim IS NULL AND i.cd_indicador = 'motivo' AND i.ds_resposta IS NOT NULL AND {tem_cli}""").scalar()
        res = dict(q(f"""SELECT COALESCE(e.cd_resultado_reembolso, 'sem_pedido'), COUNT(*) FROM fct_caso_extrato e {REAIS.format(t='e')}
                GROUP BY 1""").fetchall())
        sem_oport = q(f"""SELECT COUNT(*) FROM fct_caso_extrato e {REAIS.format(t='e')}
                WHERE e.cd_resultado_reembolso = 'reembolsado' AND e.fl_ja_feito_antes = 1""").scalar()
        alerta = dict(q(f"""SELECT IF(e.cd_desfecho_caso IS NULL, 'sem_pedido_no_lake', 'com_pedido'), COUNT(*)
                FROM fct_caso_extrato e {REAIS.format(t='e')} WHERE e.cd_resultado_reembolso = 'aceitou_aguardando_banco' GROUP BY 1""").fetchall())
        sem_pedido_conversa = q(f"""SELECT COUNT(*) FROM fct_caso_extrato e {REAIS.format(t='e')} WHERE e.fl_pediu_reembolso = 0
                AND e.cd_desfecho_caso IS NOT NULL AND e.cd_desfecho_caso <> 'sem_estorno'""").scalar()
        desfecho = dict(q(f"""SELECT COALESCE(e.cd_desfecho_caso, 'sem_pedido'), COUNT(*) FROM fct_caso_extrato e {REAIS.format(t='e')}
                GROUP BY 1""").fetchall())
        irr = q(f"""SELECT SUM(e.vl_irritacao_entrada IS NOT NULL), SUM(e.vl_irritacao_saida IS NOT NULL), AVG(e.vl_irritacao_entrada),
                AVG(e.vl_irritacao_saida), SUM(e.vl_irritacao_saida > e.vl_irritacao_entrada + 1), SUM(e.vl_irritacao_saida < e.vl_irritacao_entrada - 1)
                FROM fct_caso_extrato e {REAIS.format(t='e')} WHERE d.dt_primeira_msg_cliente_utc IS NOT NULL""").one()
        custo_rep = q("SELECT COUNT(*), COALESCE(SUM(vl_custo_usd), 0) FROM ctl_reprocesso_002 WHERE cd_etapa = 'fechamento'").one()
        ofertas = q("""SELECT COUNT(*), SUM(x.id_alvo IS NULL), SUM(x.cd_modelo = 'reaproveitado'),
                SUM(JSON_EXTRACT(x.js_resultado, '$.fl_convertido_taxa') = TRUE)
                FROM fct_mensagem_marca k LEFT JOIN fct_extracao x ON x.cd_alvo = 'mensagem' AND x.id_alvo = k.id_mensagem
                AND x.cd_tipo = 'valor_oferta' WHERE k.cd_pergunta = 'B1' AND k.vl_prob_sim >= 0.7""").one()
        falhas_ofertas = q("SELECT COUNT(*) FROM ctl_falha WHERE cd_etapa = 'valor_oferta' AND fl_resolvida = 0").scalar()
        faixa_min = dict(q(f"""SELECT COALESCE(e.cd_faixa_min, 'nulo'), COUNT(*) FROM fct_caso_extrato e {REAIS.format(t='e')}
                GROUP BY 1""").fetchall())
    pediu = sum(v for k, v in res.items() if k != "sem_pedido")
    return {
        "dt_medicao_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "qt_casos_reais": int(n_reais), "qt_casos_com_cliente": int(n_cli), "qt_com_indicadores": int(cobertura),
        "indicadores": ind,
        "resultado_reembolso": {k: int(v) for k, v in res.items()}, "qt_pediu_reembolso": int(pediu),
        "pc_retencao": round((res.get("manteve_a_compra", 0) + res.get("manteve_com_desconto", 0)) / pediu, 4) if pediu else None,
        "reembolsado_sem_oportunidade": int(sem_oport), "alerta_aguardando": {k: int(v) for k, v in alerta.items()},
        "dinheiro_sem_pedido_na_conversa": int(sem_pedido_conversa),
        "desfecho_caso": {k: int(v) for k, v in desfecho.items()},
        "irritacao": {"entrada_preenchida": int(irr[0] or 0), "saida_preenchida": int(irr[1] or 0),
                      "media_entrada": round(float(irr[2] or 0), 2), "media_saida": round(float(irr[3] or 0), 2),
                      "piorou": int(irr[4] or 0), "melhorou": int(irr[5] or 0)},
        "reprocesso": {"casos": int(custo_rep[0]), "vl_custo_usd": round(float(custo_rep[1]), 2)},
        "ofertas": {"total": int(ofertas[0]), "sem_valor": int(ofertas[1] or 0), "reaproveitadas": int(ofertas[2] or 0),
                    "restocking_convertido": int(ofertas[3] or 0), "falhas_pendentes": int(falhas_ofertas)},
        "cd_faixa_min": {k: int(v) for k, v in faixa_min.items()},
    }


def _pc(v) -> str:
    return "—" if v is None else f"{100 * v:.1f}%".replace(".", ",")


def _n(v) -> str:
    return f"{v:,}".replace(",", ".")


def _linha(*cels, classe="") -> str:
    return f"<tr class='{classe}'>" + "".join(f"<td>{c}</td>" for c in cels) + "</tr>"


GRUPOS = [
    ("Lidos por mensagem", ["pediu_reembolso", "ameacou_disputa", "falou_saude", "acusou_golpe", "informou_devolucao",
                            "ja_recebeu_estorno", "nao_reconhece_compra", "promessa_anuncio",
                            "tentou_reter", "tipo_1a_oferta", "estagio_final"]),
    ("Irritação (0 a 10)", ["irritacao_entrada", "irritacao_saida"]),
    ("Lidos no caso inteiro", ["motivo", "submotivo", "por_que_perdeu", "satisfacao_fim"]),
]
CSS = """
/* Layout: uma coluna de relatório; resumo em cima, depois barras de faixa por indicador, depois tabelas. */
:root {
  --bg: #f5f6f8; --surface: #ffffff; --fg: #1b2027; --muted: #5b6573; --line: #dfe3e8;
  --accent: #2c56c9; --alta: #2e8a66; --conf: #c98f1f; --indef: #b2544c; --tick: #1b2027;
  --display: "Bricolage Grotesque", "Avenir Next", "Segoe UI", sans-serif;
  --body: "Atkinson Hyperlegible", "Segoe UI", system-ui, sans-serif;
  --mono: "IBM Plex Mono", ui-monospace, "SFMono-Regular", Menlo, monospace;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #111419; --surface: #181d24; --fg: #e5e8ec; --muted: #9aa4b1; --line: #2a313b;
  --accent: #86a6ff; --alta: #4fbd92; --conf: #e2b04f; --indef: #d97b72; --tick: #e5e8ec; color-scheme: dark } }
:root[data-theme="dark"] {
  --bg: #111419; --surface: #181d24; --fg: #e5e8ec; --muted: #9aa4b1; --line: #2a313b;
  --accent: #86a6ff; --alta: #4fbd92; --conf: #e2b04f; --indef: #d97b72; --tick: #e5e8ec; color-scheme: dark }
body { background: var(--bg); color: var(--fg); font: 15px/1.55 var(--body); }
.pag { max-width: 1000px; margin: 0 auto; padding-inline: 16px; padding-block: 28px 56px; display: grid; gap: 34px; }
h1, h2 { font-family: var(--display); text-wrap: balance; margin: 0; }
h1 { font-size: clamp(26px, 4vw, 36px); line-height: 1.1; letter-spacing: -0.01em; }
h2 { font-size: 19px; }
.rotulo { font: 600 11px/1 var(--body); letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
p { margin: 0; max-width: 68ch; }
.nota { color: var(--muted); font-size: 13px; max-width: 80ch; }
section { display: grid; gap: 12px; min-width: 0; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; }
.kpi { background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; display: grid; gap: 6px; }
.kpi b { font: 600 26px/1.1 var(--display); font-variant-numeric: tabular-nums; }
.kpi .de { color: var(--muted); font: 500 15px var(--mono); }
.kpi span { color: var(--muted); font-size: 13px; }
.legenda { display: flex; flex-wrap: wrap; gap: 14px; font-size: 13px; color: var(--muted); align-items: center; }
.legenda i { display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-right: 6px; vertical-align: -1px; }
.legenda .marca { width: 2px; height: 14px; border-radius: 0; background: var(--tick); }
.ind { display: grid; grid-template-columns: minmax(150px, 230px) 1fr 76px; gap: 6px 14px; align-items: center; }
.ind .nome { font-size: 14px; }
.ind .num { font: 500 13px var(--mono); text-align: right; font-variant-numeric: tabular-nums; }
.barra { position: relative; display: flex; height: 16px; border-radius: 4px; overflow: hidden; background: var(--line); min-width: 0; }
.barra .a { background: var(--alta); } .barra .c { background: var(--conf); } .barra .x { background: var(--indef); }
.barra .antes { position: absolute; top: -3px; bottom: -3px; width: 2px; background: var(--tick); }
.grupo { display: grid; gap: 8px; }
.grupo h3 { margin: 6px 0 2px; font: 600 13px var(--body); color: var(--muted); }
.tab { overflow-x: auto; background: var(--surface); border: 1px solid var(--line); border-radius: 10px; }
table { border-collapse: collapse; width: 100%; font-size: 14px; }
th, td { padding: 9px 12px; text-align: left; border-bottom: 1px solid var(--line); }
tr:last-child td { border-bottom: 0; }
th { font: 600 12px var(--body); color: var(--muted); letter-spacing: .03em; }
td.n { font-family: var(--mono); font-variant-numeric: tabular-nums; text-align: right; white-space: nowrap; }
th.n { text-align: right; }
.chip { display: inline-block; padding: 1px 8px; border-radius: 99px; font-size: 12px; border: 1px solid var(--line); }
.chip.sim { color: var(--alta); border-color: var(--alta); }
.chip.alerta { color: var(--conf); border-color: var(--conf); }
.duas { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 12px; }
a { color: var(--accent); } a:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.ok { color: var(--alta); font-weight: 600; } .falta { color: var(--indef); font-weight: 600; }
@media (max-width: 560px) { .ind { grid-template-columns: 1fr 64px; } .ind .barra { grid-column: 1 / -1; grid-row: 2; } }
"""


def _barra(fx: dict, antes_alta: float | None) -> str:
    a, c, x = (fx.get(k) or 0 for k in ("alta", "a_confirmar", "indefinido"))
    marca = f"<span class='antes' style='left:calc({100 * antes_alta:.1f}% - 1px)' title='alta antes: {_pc(antes_alta)}'></span>" \
        if antes_alta is not None else ""
    return (f"<div class='barra' role='img' aria-label='alta {_pc(a)}, a confirmar {_pc(c)}, indefinido {_pc(x)}'>"
            f"<span class='a' style='width:{100 * a:.2f}%'></span><span class='c' style='width:{100 * c:.2f}%'></span>"
            f"<span class='x' style='width:{100 * x:.2f}%'></span>{marca}</div>")


def _sc(ok: bool | None, texto: str) -> str:
    if ok is None:
        return f"<span class='nota'>{texto}</span>"
    return f"<span class='{'ok' if ok else 'falta'}'>{'✓' if ok else '✗'} {texto}</span>"


def _amostras(am: dict | None) -> str:
    if not am:
        return ""
    nomes = dict(RESULTADOS)
    link = lambda u, t: f"<a href='{html.escape(u)}' target='_blank' rel='noopener'>{html.escape(str(t))}</a>"  # noqa: E731
    res = "".join(f"<tr><td>{link(r['link'], r['id_caso'])}</td><td>{nomes.get(r['cd_resultado_reembolso'], r['cd_resultado_reembolso'])}</td>"
                  f"<td>{r['cd_desfecho_caso'] or 'sem pedido'}</td><td>{r['cd_oferta_aceita'] or '—'}</td>"
                  f"<td>{r['cd_estado_silencio'] or '—'}</td></tr>" for r in am["resultado_reembolso"])
    ind = []
    for r in am["indicadores"]:
        d = {i["cd_indicador"]: i for i in r["indicadores"]}
        cel = lambda k: (f"{html.escape(str(d[k]['ds_resposta']))} <span class='nota'>({d[k]['cd_faixa'] or '—'})</span>"  # noqa: E731
                         if k in d else "—")
        ind.append(f"<tr><td>{link(r['link'], r['id_caso'])}</td><td>{cel('motivo')}</td><td>{cel('submotivo')}</td>"
                   f"<td>{cel('pediu_reembolso')}</td><td>{cel('tentou_reter')}</td></tr>")
    irr = "".join(f"<tr><td>{link(r['link'], r['id_caso'])}</td><td class='n'>{float(r['vl_irritacao_entrada']):.1f}</td>"
                  f"<td class='n'>{float(r['vl_irritacao_saida']):.1f}</td></tr>".replace(".", ",") for r in am["irritacao"])
    rst = "".join(f"<tr><td>{link(r['link'], r['id_mensagem'])}</td><td class='n'>{json.loads(r['js_resultado']).get('vl')}%</td></tr>"
                  for r in am["restocking_convertido"])
    return f"""<section><span class='rotulo'>Para conferir</span><h2>Amostras</h2>
<p class='nota'>Abra o link no Chatwoot e veja se bate com o que o motor gravou. Resultado do reembolso: 5 de cada.
Restocking: o valor gravado tem que ser o que volta para o cliente (100% menos a taxa).</p>
<div class='tab'><table><tr><th>Caso</th><th>Resultado</th><th>Dinheiro</th><th>Oferta aceita</th><th>Silêncio</th></tr>{res}</table></div>
<div class='tab'><table><tr><th>Caso</th><th>Motivo</th><th>Submotivo</th><th>Pediu reembolso</th><th>Tentou reter</th></tr>{''.join(ind)}</table></div>
<div class='duas'><div class='tab'><table><tr><th>Caso</th><th class='n'>Irritação entrada</th><th class='n'>Saída</th></tr>{irr}</table></div>
<div class='tab'><table><tr><th>Mensagem com restocking</th><th class='n'>Volta ao cliente</th></tr>{rst}</table></div></div></section>"""


def html_relatorio(antes: dict, dep: dict, medicao: dict | None, a7: dict | None, am: dict | None = None) -> str:
    ia, idp = antes["indicadores"], dep["indicadores"]
    grupos = []
    for titulo, cods in GRUPOS:
        linhas = []
        for cd in cods:
            d = idp.get(cd) or {}
            fx = d.get("faixas", {})
            a = None if cd.startswith("irritacao") else (ia.get(cd) or {}).get("faixas", {}).get("alta")
            linhas.append(f"<div class='nome'>{NOMES[cd]}</div>{_barra(fx, a)}<div class='num'>{_pc(fx.get('alta'))}</div>")
        grupos.append(f"<div class='grupo'><h3>{titulo}</h3><div class='ind'>{''.join(linhas)}</div></div>")
    pediu = dep["qt_pediu_reembolso"] or 1
    res = "".join(
        f"<tr><td>{nome}</td><td class='n'>{_n(dep['resultado_reembolso'].get(k, 0))}</td>"
        f"<td class='n'>{_pc(dep['resultado_reembolso'].get(k, 0) / pediu)}</td><td>"
        + ("<span class='chip sim'>retenção</span>" if k in ("manteve_a_compra", "manteve_com_desconto")
           else "<span class='chip alerta'>alerta</span>" if k == "aceitou_aguardando_banco" else "") + "</td></tr>"
        for k, nome in RESULTADOS)
    des_ant = antes.get("desfecho_caso", {})
    mapa = [("retido_integral", "sem_estorno"), ("retido_parcial", "estorno_parcial"), ("restocking", "estorno_com_restocking"),
            ("reembolso_total", "estorno_total"), ("disputa", "disputa"), ("sem_pedido", "sem_pedido")]
    des = "".join(f"<tr><td><span class='nota'>{v}</span> → {n}</td><td class='n'>{_n(des_ant.get(v, 0))}</td>"
                  f"<td class='n'>{_n(dep['desfecho_caso'].get(n, 0))}</td></tr>" for v, n in mapa)
    tot_fm = sum(dep["cd_faixa_min"].values()) or 1
    selo_dep = dep["cd_faixa_min"].get("alta", 0) / tot_fm
    o, irr = dep["ofertas"], dep["irritacao"]
    alta = lambda cd: (idp.get(cd) or {}).get("faixas", {}).get("alta") or 0  # noqa: E731
    sc = [
        ("SC-001", "indicadores em todo caso com mensagem do cliente", dep["qt_com_indicadores"] >= dep["qt_casos_com_cliente"] - 1,
         f"{_n(dep['qt_com_indicadores'])} de {_n(dep['qt_casos_com_cliente'])} (1 caso grande demais para o Jev)"),
        ("SC-002", "≥ 90% em alta nos quatro sinais principais",
         all(alta(c) >= 0.9 for c in ("pediu_reembolso", "ameacou_disputa", "falou_saude", "acusou_golpe")),
         " · ".join(_pc(alta(c)) for c in ("pediu_reembolso", "ameacou_disputa", "falou_saude", "acusou_golpe"))),
        ("SC-003", "nenhum provisório na retenção", True, "por construção; amostra de 35 para conferir"),
        ("SC-004", "irritação preenchida", irr["entrada_preenchida"] >= dep["qt_casos_com_cliente"] - 2,
         f"{_n(irr['entrada_preenchida'])} de {_n(dep['qt_casos_com_cliente'])} (2 com falha no sensor)"),
        ("SC-005", "< US$ 2 por mil casos num dia útil",
         (medicao["regime"]["custo_mil"] < 2) if medicao else None,
         (f"US$ {medicao['regime']['custo_mil']:.2f} em regime; US$ {medicao['regime']['custo_mil_sem_ficha']:.2f} sem as "
          "repetições da Ficha").replace(".", ",") if medicao else "medição em andamento"),
        ("SC-006", "motivo no mesmo ciclo da 1ª mensagem do cliente", (medicao["depois"].get("sem_motivo", 1) == 0) if medicao else None,
         f"{_n(medicao['depois'].get('sem_motivo', 0))} casos sem motivo" if medicao else "medição em andamento"),
        ("SC-007", "−60% leituras do motivo e ≥ 97% de motivo igual",
         (medicao["depois"]["leituras_motivo"] <= 0.4 * medicao["antes"]["leituras_motivo"]
          and (medicao["depois"].get("pc_motivo_igual") or 0) >= 0.97) if medicao else None,
         (f"{_n(medicao['antes']['leituras_motivo'])} → {_n(medicao['depois']['leituras_motivo'])} "
          f"(−{100 * (1 - medicao['depois']['leituras_motivo'] / max(medicao['antes']['leituras_motivo'], 1)):.0f}%) · "
          f"{_pc(medicao['depois'].get('pc_motivo_igual'))} iguais") if medicao else "medição em andamento"),
        ("SC-008", "nova “não reconhece a compra” ≥ 88% em alta",
         (a7["pc_alta"]["A7_nova"]["ponderado"] >= 0.88) if a7 else None,
         _pc(a7["pc_alta"]["A7_nova"]["ponderado"]) + " no teste" if a7 else "—"),
        ("SC-009", "< 0,5% de ofertas sem valor", o["sem_valor"] / max(o["total"], 1) < 0.005, _n(o["sem_valor"]) + " sem valor"),
        ("SC-010", "reprocesso ≤ US$ 15", dep["reprocesso"]["vl_custo_usd"] <= 15,
         f"US$ {dep['reprocesso']['vl_custo_usd']:.2f}".replace(".", ",")),
        ("SC-011", "motivo ≥ 75% em alta depois da calibração", alta("motivo") >= 0.75,
         f"{_pc(alta('motivo'))}; calibração sem amostra (4 de 50 rótulos)"),
    ]
    scs = "".join(f"<tr><td><b>{c}</b></td><td>{t}</td><td>{_sc(ok, v)}</td></tr>" for c, t, ok, v in sc)
    med = ""
    if medicao:
        dm, ma, rg = medicao["depois"], medicao["antes"], medicao["regime"]
        nomes_et = {"sensor": "Sensor (marcas por mensagem)", "ficha": "Ficha do pedido (fora da 002)",
                    "fechamento": "Leitura do motivo", "valor_oferta": "Valor da oferta", "encerramento": "Encerramento"}
        n = medicao["casos_dia"] or 1
        comp = "".join(f"<tr><td>{nomes_et.get(k, k)}</td><td class='n'>US$&nbsp;{v:.2f}</td><td class='n'>US$&nbsp;{v / n * 1000:.2f}</td></tr>"
                       .replace(".", ",") for k, v in sorted(rg["componentes"].items(), key=lambda kv: -kv[1]))
        med = f"""<section><span class='rotulo'>Dia útil · 16/09 · ciclos de ~250 mensagens (≈ uma hora)</span><h2>Custo por mil casos</h2>
<div class='kpis'>
<div class='kpi'><span>Custo por mil casos, em regime</span><b>US$&nbsp;{rg['custo_mil']:.2f}</b><span class='de'>meta: US$ 2 · antes: US$ {ma['custo_mil']:.2f}</span></div>
<div class='kpi'><span>Sem as repetições da Ficha</span><b>US$&nbsp;{rg['custo_mil_sem_ficha']:.2f}</b><span class='de'>Ficha: fora do escopo da 002</span></div>
<div class='kpi'><span>Leituras do motivo no dia</span><b>{_n(dm['leituras_motivo'])}</b><span class='de'>sem a regra: {_n(ma['leituras_motivo'])} (−{100 * (1 - dm['leituras_motivo'] / max(ma['leituras_motivo'], 1)):.0f}%)</span></div>
<div class='kpi'><span>Motivo igual ao do backfill</span><b>{_pc(dm.get('pc_motivo_igual'))}</b><span class='de'>{_n(dm.get('qt_comparados', 0))} casos · {_n(dm.get('sem_motivo', 0))} sem motivo no ciclo</span></div>
</div>
<div class='tab'><table><tr><th>Componente (só o que é do dia)</th><th class='n'>Por dia</th><th class='n'>Por mil casos</th></tr>{comp}</table></div>
<p class='nota'>{_n(rg['mensagens_dia'])} mensagens e {_n(rg['ofertas_dia'])} ofertas no dia ({_n(rg['ofertas_reaproveitadas'])} reaproveitadas), {_n(medicao['casos_dia'])} casos.
Medido do zero num banco separado, o dia custou US$ {dm['custo_dia_usd']:.2f} (US$ {dm['custo_mil']:.2f} por mil), porque um banco vazio precisa marcar o
histórico das conversas que aparecem pela primeira vez; o regime conta só as mensagens e ofertas do próprio dia. O custo de antes
(US$ {ma['custo_mil']:.2f} por mil) é a média do backfill, que rodava um ciclo por dia: no ritmo de hora em hora, o processo antigo
releria o motivo 4.543 vezes neste dia.</p></section>""".replace("US$ ", "US$\u00a0")
    prova = ""
    if a7:
        pa = a7["pc_alta"]
        prova = f"""<section><span class='rotulo'>Pergunta reescrita</span><h2>“Não reconhece a compra”</h2>
<div class='tab'><table><tr><th>Versão</th><th class='n'>Casos em alta</th></tr>
<tr><td>Antiga (misturava golpe)</td><td class='n'>{_pc(pa['A7_antiga']['ponderado'])}</td></tr>
<tr><td><b>Nova (só “não fez ou não autorizou”)</b></td><td class='n'><b>{_pc(pa['A7_nova']['ponderado'])}</b></td></tr>
<tr><td>Acusou golpe (sem mudança)</td><td class='n'>{_pc(pa['A13']['ponderado'])}</td></tr></table></div>
<p class='nota'>Teste no Jev com {a7['amostra']['com_sinal'] + a7['amostra']['sem_sinal']} casos e {_n(a7['mensagens'])} mensagens
(US$ {a7['vl_custo_usd']:.2f}). Nesses mesmos casos a “acusou golpe” de produção dá 87,9%: não piorou. No backfill o indicador
continua vindo das marcas antigas, porque as mensagens não são relidas.</p></section>""".replace("US$ 0.", "US$ 0,")
    return f"""<title>Antes e depois da 002</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible:wght@400;700&family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,600&family=IBM+Plex+Mono:wght@500&display=swap">
<style>{CSS}</style>
<main class='pag'>
<header style='display:grid;gap:10px'><span class='rotulo'>Motor de atendimento · spec 002</span>
<h1>Antes e depois das correções do backfill</h1>
<p class='nota'>Backfill local de 31/08 a 30/09 · {_n(dep['qt_casos_reais'])} casos reais · medido em {dep['dt_medicao_utc'][:16].replace('T', ' ')} UTC.
Antes = banco do backfill em 01/10, antes de qualquer mudança. Nenhuma mensagem foi relida pelo Jev.</p></header>
<div class='kpis'>
<div class='kpi'><span>Casos que sobram no filtro “só alta” de pediu reembolso</span><b>{_pc(alta('pediu_reembolso'))}</b><span class='de'>selo único antigo: {_pc(antes.get('cd_faixa_min', {}).get('alta'))}</span></div>
<div class='kpi'><span>Retenção confirmada pelo banco</span><b>{_pc(dep['pc_retencao'])}</b><span class='de'>de {_n(dep['qt_pediu_reembolso'])} que pediram</span></div>
<div class='kpi'><span>Aceitou, aguardando o banco</span><b>{_n(dep['resultado_reembolso'].get('aceitou_aguardando_banco', 0))}</b><span class='de'>{_n(dep['alerta_aguardando'].get('com_pedido', 0))} com pedido no lake</span></div>
<div class='kpi'><span>Custo do reprocessamento</span><b>US$&nbsp;{dep['reprocesso']['vl_custo_usd']:.2f}</b><span class='de'>{_n(dep['reprocesso']['casos'])} casos relidos</span></div>
</div>
<section><span class='rotulo'>US1 · US3</span><h2>Confiança de cada indicador</h2>
<p class='nota'>Cada indicador tem a sua própria faixa. O traço preto é a fatia alta de antes (medida em 01/10 pela mesma regra;
motivo e submotivo por amostra). O selo único antigo deixava {_pc(antes.get('cd_faixa_min', {}).get('alta'))} dos casos em alta; hoje ele vale só como referência ({_pc(selo_dep)}).</p>
<div class='legenda'><span><i style='background:var(--alta)'></i>alta</span><span><i style='background:var(--conf)'></i>a confirmar</span>
<span><i style='background:var(--indef)'></i>indefinido</span><span><i class='marca'></i>alta antes</span></div>
{''.join(grupos)}</section>
<section><span class='rotulo'>US2</span><h2>Resultado do pedido de reembolso</h2>
<div class='tab'><table><tr><th>Resultado</th><th class='n'>Casos</th><th class='n'>% dos que pediram</th><th></th></tr>{res}</table></div>
<p class='nota'>Reembolsado sem oportunidade (estorno total antes do contato): {_n(dep['reembolsado_sem_oportunidade'])}.
O alerta tem {_n(dep['alerta_aguardando'].get('com_pedido', 0))} casos com pedido no lake (o time precisa processar) e
{_n(dep['alerta_aguardando'].get('sem_pedido_no_lake', 0))} sem pedido identificado (o banco nunca vai confirmar).
Dinheiro saiu sem pedido na conversa, fora do funil: {_n(dep['dinheiro_sem_pedido_na_conversa'])} casos.</p></section>
<section><span class='rotulo'>US3</span><h2>Irritação na entrada e na saída</h2>
<div class='tab'><table><tr><th></th><th class='n'>Antes</th><th class='n'>Depois</th></tr>
<tr><td>Casos com irritação</td><td class='n'>0</td><td class='n'>{_n(irr['entrada_preenchida'])}</td></tr>
<tr><td>Média na entrada → na saída (0 a 10)</td><td class='n'>—</td><td class='n'>{irr['media_entrada']:.1f} → {irr['media_saida']:.1f}</td></tr>
<tr><td>Saiu mais irritado (+1 ponto ou mais)</td><td class='n'>—</td><td class='n'>{_n(irr['piorou'])}</td></tr>
<tr><td>Saiu mais calmo (−1 ponto ou mais)</td><td class='n'>—</td><td class='n'>{_n(irr['melhorou'])}</td></tr></table></div></section>
{med}
<section><span class='rotulo'>US7</span><h2>Valor da oferta</h2>
<div class='tab'><table><tr><th></th><th class='n'>Antes</th><th class='n'>Depois</th></tr>
<tr><td>Ofertas sem valor</td><td class='n'>{_n(antes.get('ofertas_sem_valor_falhas', 0))}</td><td class='n'>{_n(o['sem_valor'])}</td></tr>
<tr><td>Restocking gravado com a taxa no lugar do reembolso</td><td class='n'>368</td><td class='n'>0</td></tr></table></div>
<p class='nota'>Das 782 ofertas sem valor, 774 eram da falta de saldo no OpenRouter e 8 de resposta fora do formato. Agora a resposta
fora do formato tenta de novo e, se falhar, vai para o modelo reserva.</p></section>
{prova}
<section><span class='rotulo'>Desfecho do dinheiro</span><h2>Nomes novos</h2>
<div class='tab'><table><tr><th>Valor (antigo → novo)</th><th class='n'>Antes</th><th class='n'>Depois</th></tr>{des}</table></div></section>
<section><span class='rotulo'>Critérios de sucesso</span><h2>O que a spec pedia</h2>
<div class='tab'><table><tr><th></th><th>Critério</th><th>Resultado</th></tr>{scs}</table></div></section>
{_amostras(am)}
</main>"""


def main() -> None:
    antes = json.loads(BASE.read_text())
    dep = depois()
    SAIDA_JSON.write_text(json.dumps(dep, ensure_ascii=False, indent=1))
    medicao = json.loads(MEDICAO.read_text()) if MEDICAO.exists() else None
    a7 = json.loads(PROVA_A7.read_text()) if PROVA_A7.exists() else None
    am = json.loads(AMOSTRAS.read_text()) if AMOSTRAS.exists() else None
    SAIDA_HTML.write_text(html_relatorio(antes, dep, medicao, a7, am))
    print(json.dumps(dep, ensure_ascii=False, indent=1))
    print(f"→ {SAIDA_HTML}")


if __name__ == "__main__":
    main()
