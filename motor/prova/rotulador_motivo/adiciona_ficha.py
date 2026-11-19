"""Anexa a Ficha do Pedido (resumo do banco) a cada caso do rotulador: grupos do caso + itens do lake.

Sem PII: produto, tipo do item, data e valores; o código do pedido é mascarado (só os 3 últimos caracteres).
"""

import json
from collections import defaultdict

from sqlalchemy import text

from motor.config import RAIZ
from motor.fontes.lake import consulta
from motor.persistencia.db import engine

DADOS = RAIZ / "legado/prova/rotulador_motivo_dados.json"


TIPO_PT = {"front": "Compra principal", "bump": "Bump"}


def _nome_item(cd: str | None) -> str:
    if not cd:
        return "Item"
    if cd in TIPO_PT:
        return TIPO_PT[cd]
    return cd.replace("_", " ").replace("upsell", "Upsell").replace("downsell", "Downsell")


def _linha(f: dict, its: list[dict], envio: dict) -> list[dict]:
    """Eventos do pedido em ordem: compra de cada item, estornos (valor com imposto, quem fez) e envio/entrega."""
    ev = []
    nome_tx = {}
    for i in its:
        nome_tx[i.get("id_tx")] = _nome_item(i["tipo"])
        ev.append({"dt": i["dt"], "tipo": "compra", "txt": f"{_nome_item(i['tipo'])} · {i['produto']}", "vl": i["vl"],
                   "extra": ("via " + i["fonte"].replace("_", " ")) if i.get("fonte") else None})
        for e in envio.get(i.get("id_tx"), []):
            if e["dt"]:
                ev.append({"dt": e["dt"], "tipo": "envio", "txt": f"{(e['status'] or 'envio').replace('_', ' ')} · {_nome_item(i['tipo'])}",
                           "vl": None, "extra": e["transportadora"]})
    for e in json.loads(f.get("js_eventos") or "[]"):
        tipo = (e.get("cd_tipo_evento") or "").replace("_", " ")
        autor = e.get("ds_autor") or ""
        quem = {"gex": "GEX", "logicall": "Logicall", "buygoods": "BuyGoods", "self_service": "o próprio cliente",
                "disputa": "disputa"}.get(e.get("cd_autor_estorno"), e.get("cd_autor_estorno") or "")
        ev.append({"dt": (e.get("dt_evento_utc") or "").replace("T", " ")[:16], "tipo": "disputa" if "chargeback" in tipo else "estorno",
                   "txt": {"refund total": "Estorno total", "refund parcial": "Estorno parcial"}.get(tipo, tipo.capitalize()), "vl": e.get("vl_total_usd", e.get("vl_usd")),
                   "extra": "por " + (f"{autor} ({quem})" if autor and autor != "System" else quem or "sistema")})
    return sorted(ev, key=lambda x: x["dt"] or "")


def main() -> None:
    d = json.loads(DADOS.read_text())
    with engine().connect() as cn:
        # caso fundido depois do reagrupamento: segue a conversa-âncora até o caso atual (o rótulo fica no id antigo)
        atual = {}
        for c in d["casos"]:
            k = int(c["caso"])
            r = cn.execute(text("SELECT id_caso FROM ponte_caso_conversa WHERE id_conversa = :k"), {"k": k}).first()
            atual[k] = r.id_caso if r else k
        ids = sorted(set(atual.values()))
        fichas = defaultdict(list)
        for r in cn.execute(text("""
            SELECT f.id_caso, f.cd_gateway, f.id_grupo_pedido, f.cd_chave_match, f.cd_regra_janela, f.fl_fora_garantia,
                   f.vl_em_jogo_usd, f.vl_estornado_usd, f.vl_estornado_total_usd, f.cd_desfecho_financeiro, f.fl_disputa, f.cd_status_devolucao,
                   f.fl_ja_feito_antes, f.js_eventos
            FROM fct_ficha_pedido f WHERE f.id_caso IN :ids""").bindparams(ids=tuple(ids))).mappings():
            fichas[r["id_caso"]].append(dict(r))
        sem = {r.id_caso: r.cd_motivo_sem_pedido for r in cn.execute(text(
            "SELECT id_caso, cd_motivo_sem_pedido FROM fct_caso_extrato WHERE id_caso IN :ids").bindparams(ids=tuple(ids)))}
        primeira = {r.id_caso: r.dt for r in cn.execute(text(
            "SELECT id_caso, dt_primeira_msg_cliente_utc dt FROM dim_caso WHERE id_caso IN :ids").bindparams(ids=tuple(ids)))}
    grupos = sorted({(f["cd_gateway"], f["id_grupo_pedido"]) for fs in fichas.values() for f in fs})
    itens = defaultdict(list)
    if grupos:
        cond = " OR ".join(f"(cd_gateway='{g}' AND id_grupo_pedido='{p}')" for g, p in grupos)
        df = consulta(f"""SELECT t.cd_gateway, t.id_grupo_pedido, t.id_transacao, t.cd_tipo_item, t.id_produto_casa,
                              date_format(t.dt_transacao_utc, '%Y-%m-%d %H:%i') dt, t.vl_coletado_usd, o.cd_fonte_trafego
                          FROM fct_transacoes t LEFT JOIN dim_oferta o ON o.id_oferta = t.id_oferta
                          WHERE t.dt_dia >= DATE '2026-06-01' AND coalesce(t.fl_teste,0)=0
                            AND ({cond.replace('cd_gateway', 't.cd_gateway').replace('id_grupo_pedido', 't.id_grupo_pedido')})
                          ORDER BY t.dt_transacao_utc""")
        df = df.astype(object).where(df.notna(), None)  # NA do pandas (tipo de item vazio) quebra os testes de verdade
        for r in df.itertuples():
            itens[(r.cd_gateway, r.id_grupo_pedido)].append(
                {"tipo": r.cd_tipo_item, "produto": r.id_produto_casa, "dt": r.dt, "vl": float(r.vl_coletado_usd or 0),
                 "fonte": r.cd_fonte_trafego if isinstance(r.cd_fonte_trafego, str) else None, "id_tx": r.id_transacao})
        # envio/entrega (fct_fulfillment): status, data e transportadora por item — sem código de rastreio
        txs = sorted({i["id_tx"] for v in itens.values() for i in v})
        envio = defaultdict(list)
        for i in range(0, len(txs), 200):
            lista = "','".join(txs[i:i + 200])
            ff = consulta(f"""SELECT id_transacao, cd_status_entrega, date_format(dt_fulfillment_utc, '%Y-%m-%d %H:%i') dt,
                                      nm_transportadora FROM fct_fulfillment WHERE id_transacao IN ('{lista}')""")
            ff = ff.astype(object).where(ff.notna(), None)
            for r in ff.itertuples():
                envio[r.id_transacao].append({"status": r.cd_status_entrega, "dt": r.dt, "transportadora": r.nm_transportadora})
    from motor.prova.resumo_pedido import historico_cliente
    with engine().connect() as cn:
        hist = historico_cliente(cn, sorted(set(atual.values())))
    n = 0
    for c in d["casos"]:
        k = atual[int(c["caso"])]
        c["caso_atual"] = str(k)
        fs = fichas.get(k, [])
        c["ficha"] = {
            "dt_1a_msg": primeira[k].strftime("%Y-%m-%d %H:%M") if primeira.get(k) else None,
            "sem_pedido": None if fs else (sem.get(k) or "nao_processado"),
            "grupos": [{
                "gateway": f["cd_gateway"], "pedido": "…" + str(f["id_grupo_pedido"])[-3:],
                "achado_por": f["cd_chave_match"], "regra": f["cd_regra_janela"], "fora_garantia": bool(f["fl_fora_garantia"]),
                "vl_em_jogo": float(f["vl_em_jogo_usd"] or 0), "vl_estornado": float(f["vl_estornado_total_usd"] if f.get("vl_estornado_total_usd") is not None else (f["vl_estornado_usd"] or 0)),
                "desfecho": f["cd_desfecho_financeiro"], "disputa": bool(f["fl_disputa"]),
                "devolucao": f["cd_status_devolucao"], "ja_feito_antes": bool(f["fl_ja_feito_antes"]),
                "itens": itens.get((f["cd_gateway"], f["id_grupo_pedido"]), []),
                "linha_do_tempo": _linha(f, itens.get((f["cd_gateway"], f["id_grupo_pedido"]), []), envio)} for f in fs]}
        c["ficha"]["historico"] = hist.get(k, [])
        n += bool(fs)
    DADOS.write_text(json.dumps(d, ensure_ascii=False))
    print(f"{len(d['casos'])} casos; {n} com pedido; {sum(len(v) for v in itens.values())} itens do lake")


if __name__ == "__main__":
    main()
