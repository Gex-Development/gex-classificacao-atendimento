"""Resumo da Ficha do Pedido para o Jev (`order_summary` do state), por caso. Sem PII, chaves em inglês.

Produção desde o catálogo v3 (30/09): o fechamento (C1/C2) lê este resumo + o histórico de compras do cliente.

Fonte: `fct_ficha_pedido` (grupos do caso, dinheiro e desfecho) + itens do lake (`fct_transacoes`). Reutilizável pelo
fechamento de produção: `resumos(conn, ids_caso)` devolve {id_caso: order_summary}.
Regra (constituição I): o texto decide o motivo; o banco só desempata fatos (o que foi comprado, se houve upsell).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from sqlalchemy import bindparam, text

from motor.fontes.lake import consulta

LOTE = 200

# Frase anexada à instrução de C1/C2 no catálogo v3 (scripts/gera_catalogo_v3.py): como usar o order_summary.
FRASE_ORDER_SUMMARY = (
    "Use order_summary (bank data) to check facts: whether an upsell/extra was actually bought, what was "
    "purchased and when, and whether a refund was already done before the customer wrote; the text decides the "
    "reason, the order data only disambiguates. An upsell in order_summary is NOT a reason by itself: use "
    "Cobrança/Upsell only if the customer's text complains about extra bottles, an extra product, an extra charge "
    "or the amount. If the text is about something else (no reason, health, results, delivery, being pushed by our "
    "sales messages), ignore the upsell. customer_purchase_history lists ALL purchases of this person (any account), "
    "with traffic_source (e.g. sms_monetizacao, email, call center, afiliado); `linked` marks the order of this case. "
    "Use it only as context to understand which purchase the customer is talking about.")
DESDE_HISTORICO = "2025-01-01"  # histórico COMPLETO do cliente, sem janela (Gabriel, 30/09): contexto, não dinheiro
MAX_GRUPOS_DETALHE = 15  # para o Jev: os 15 mais recentes detalhados + totais da vida do cliente


def tipo_item(cd: str | None) -> str | None:
    """front → main purchase; upsell_1/up1 → upsell 1; downsell_2 → downsell 2; bump → bump."""
    if not cd:
        return cd
    if cd == "front":
        return "main purchase"
    for pre, nome in (("upsell", "upsell"), ("up", "upsell"), ("downsell", "downsell"), ("dw", "downsell")):
        if cd.startswith(pre):
            n = cd[len(pre):].strip("_")
            return f"{nome} {n}".strip()
    return cd


def _itens(grupos: list[tuple[str, str]]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    out: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for i in range(0, len(grupos), LOTE):
        parte = grupos[i:i + LOTE]
        cond = " OR ".join(f"(cd_gateway='{g}' AND id_grupo_pedido='{p}')" for g, p in parte
                           if "'" not in g + p)
        if not cond:
            continue
        df = consulta(f"""SELECT t.cd_gateway, t.id_grupo_pedido, t.cd_tipo_item, t.id_produto_casa,
                                 date_format(t.dt_transacao_utc, '%Y-%m-%d') dt, t.vl_coletado_usd, o.cd_fonte_trafego
                          FROM fct_transacoes t LEFT JOIN dim_oferta o ON o.id_oferta = t.id_oferta
                          WHERE t.dt_dia >= DATE '2026-01-01' AND coalesce(t.fl_teste,0)=0 AND ({cond.replace('cd_gateway', 't.cd_gateway').replace('id_grupo_pedido', 't.id_grupo_pedido')})
                          ORDER BY t.dt_transacao_utc""")
        df = df.astype(object).where(df.notna(), None)  # NA do pandas não serializa em JSON
        for r in df.itertuples():
            out[(r.cd_gateway, r.id_grupo_pedido)].append({
                "type": tipo_item(r.cd_tipo_item), "product": r.id_produto_casa,
                "amount_usd": round(float(r.vl_coletado_usd or 0), 2), "date": r.dt,
                "traffic_source": r.cd_fonte_trafego})
    return out


def resumos(conn, ids_caso: list[int]) -> dict[int, dict[str, Any]]:
    if not ids_caso:
        return {}
    ids = tuple(ids_caso)
    fichas: dict[int, list[dict]] = defaultdict(list)
    for r in conn.execute(text("""
        SELECT id_caso, cd_gateway, id_grupo_pedido, vl_em_jogo_usd,
               coalesce(vl_estornado_total_usd, vl_estornado_usd) vl_estornado_usd, cd_desfecho_financeiro,
               fl_disputa, fl_ja_feito_antes, cd_status_devolucao
        FROM fct_ficha_pedido WHERE id_caso IN :ids""").bindparams(bindparam("ids", expanding=True)),
            {"ids": list(ids)}).mappings():
        fichas[r["id_caso"]].append(dict(r))
    extra = {r.id_caso: (r.dt, r.sem) for r in conn.execute(text("""
        SELECT d.id_caso, d.dt_primeira_msg_cliente_utc dt, e.cd_motivo_sem_pedido sem
        FROM dim_caso d LEFT JOIN fct_caso_extrato e ON e.id_caso = d.id_caso
        WHERE d.id_caso IN :ids""").bindparams(bindparam("ids", expanding=True)), {"ids": list(ids)})}
    itens = _itens(sorted({(f["cd_gateway"], f["id_grupo_pedido"]) for fs in fichas.values() for f in fs}))
    out = {}
    for k in ids_caso:
        dt1, sem = extra.get(k, (None, None))
        fs = fichas.get(k, [])
        if not fs:
            out[k] = {"identified": False, "reason": sem or "not_processed"}
            continue
        orders = []
        for f in fs:
            its = itens.get((f["cd_gateway"], f["id_grupo_pedido"]), [])
            compra = min((i["date"] for i in its if i["date"]), default=None)
            dias = None
            if compra and isinstance(dt1, datetime):
                dias = (dt1.date() - datetime.strptime(compra, "%Y-%m-%d").date()).days
            orders.append({
                "platform": f["cd_gateway"], "purchase_date": compra, "days_before_first_customer_message": dias,
                "items": its, "charged_usd": float(f["vl_em_jogo_usd"] or 0),
                "refunded_usd": float(f["vl_estornado_usd"] or 0), "status": f["cd_desfecho_financeiro"],
                "dispute": bool(f["fl_disputa"]), "refund_done_before_contact": bool(f["fl_ja_feito_antes"]),
                "return_status": f["cd_status_devolucao"]})
        out[k] = {"identified": True, "orders": orders}
    return out


def historico_cliente(conn, ids_caso: list[int]) -> dict[int, list[dict[str, Any]]]:
    """Todas as compras da MESMA pessoa (id_cliente do lake, qualquer conta/gateway) na janela, como CONTEXTO.

    O dinheiro do caso continua vindo só do(s) grupo(s) vinculado(s) na Ficha; aqui é para o humano e o Jev
    entenderem a história (ex.: comprou SugarReset por afiliado e, 4 h depois, LipoFlow pelo SMS). Cada grupo traz
    `linked` (é o pedido do caso?) e a fonte de tráfego de cada item (`dim_oferta.cd_fonte_trafego`).
    """
    if not ids_caso:
        return {}
    rows = conn.execute(text("""
        SELECT d.id_caso, d.id_cliente, d.dt_primeira_msg_cliente_utc dt,
               GROUP_CONCAT(CONCAT(f.cd_gateway, '|', f.id_grupo_pedido)) grupos
        FROM dim_caso d LEFT JOIN fct_ficha_pedido f ON f.id_caso = d.id_caso
        WHERE d.id_caso IN :ids GROUP BY d.id_caso, d.id_cliente, d.dt_primeira_msg_cliente_utc
        """).bindparams(bindparam("ids", expanding=True)), {"ids": list(ids_caso)}).all()
    casos = {r.id_caso: r for r in rows}
    vinc = {r.id_caso: {tuple(g.split("|", 1)) for g in (r.grupos or "").split(",") if "|" in g} for r in rows}
    # clientes do lake: o id_cliente do caso + o dono de cada grupo vinculado (e-mail de compra pode ser outro)
    grupos = sorted({g for gs in vinc.values() for g in gs})
    donos: dict[tuple[str, str], str] = {}
    for i in range(0, len(grupos), LOTE):
        cond = " OR ".join(f"(cd_gateway='{g}' AND id_grupo_pedido='{p}')" for g, p in grupos[i:i + LOTE] if "'" not in g + p)
        if cond:
            for r in consulta(f"""SELECT DISTINCT cd_gateway, id_grupo_pedido, id_cliente FROM fct_transacoes
                                  WHERE dt_dia >= DATE '2026-01-01' AND ({cond})""").itertuples():
                if r.id_cliente:
                    donos[(r.cd_gateway, r.id_grupo_pedido)] = r.id_cliente
    clientes_do_caso = {k: ({casos[k].id_cliente} if casos[k].id_cliente else set()) | {donos[g] for g in vinc[k] if g in donos}
                        for k in casos}
    todos = sorted({c for cs in clientes_do_caso.values() for c in cs if c and "'" not in c})
    linhas = defaultdict(list)
    for i in range(0, len(todos), LOTE):
        lista = "','".join(todos[i:i + LOTE])
        df = consulta(f"""SELECT t.id_cliente, t.cd_gateway, t.id_grupo_pedido, t.cd_tipo_item, t.id_produto_casa,
                                 t.dt_transacao_utc, date_format(t.dt_transacao_utc, '%Y-%m-%d') dt, t.vl_coletado_usd,
                                 o.cd_fonte_trafego
                          FROM fct_transacoes t LEFT JOIN dim_oferta o ON o.id_oferta = t.id_oferta
                          WHERE t.dt_dia >= DATE '{DESDE_HISTORICO}' AND coalesce(t.fl_teste,0)=0 AND t.id_cliente IN ('{lista}')""")
        df = df.astype(object).where(df.notna(), None)
        for r in df.itertuples():
            linhas[r.id_cliente].append(r)
    out = {}
    for k in casos:
        por_grupo: dict[tuple[str, str], list] = defaultdict(list)
        for c in clientes_do_caso[k]:
            for x in linhas.get(c, []):
                por_grupo[(x.cd_gateway, x.id_grupo_pedido)].append(x)
        hist = []
        for (g, p), xs in sorted(por_grupo.items(), key=lambda kv: min(x.dt for x in kv[1])):
            hist.append({"platform": g, "linked": (g, p) in vinc[k], "date": min(x.dt for x in xs),
                         "items": [{"type": tipo_item(x.cd_tipo_item), "product": x.id_produto_casa, "date": x.dt,
                                    "amount_usd": round(float(x.vl_coletado_usd or 0), 2),
                                    "traffic_source": x.cd_fonte_trafego} for x in sorted(xs, key=lambda x: x.dt)]})
        out[k] = hist
    return out


def historico_para_jev(hist: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Versão compacta para o state do Jev: totais da vida do cliente + os grupos mais recentes detalhados."""
    if not hist:
        return None
    itens = [i for g in hist for i in g["items"]]
    return {"first_purchase": hist[0]["date"], "orders": len(hist),
            "total_spent_usd": round(sum(i["amount_usd"] for i in itens), 2),
            "traffic_sources": sorted({i["traffic_source"] for i in itens if i["traffic_source"]}),
            "recent_orders": hist[-MAX_GRUPOS_DETALHE:]}


def resumos_com_historico(conn, ids_caso: list[int]) -> dict[int, dict[str, Any]]:
    """order_summary completo por caso (uma chamada por ciclo): Ficha + histórico de compras compacto."""
    res = resumos(conn, ids_caso)
    for k, h in historico_cliente(conn, ids_caso).items():
        if h and k in res:
            res[k]["customer_purchase_history"] = historico_para_jev(h)
    return res
