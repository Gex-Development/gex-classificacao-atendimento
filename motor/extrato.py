"""Extrato do Caso (T074): o "extrato bancário" do caso.

Junta, para um caso: marcas por mensagem (fct_mensagem_marca) → regras do funil (negociação, silêncio,
motivo, coerência) + Ficha do Pedido (fct_ficha_pedido, dinheiro do banco) + fechamento (bloco C) e grava:
- fct_caso_lancamento: lançamentos de fala e de regra (os de banco são gravados pela etapa da Ficha);
- fct_episodio_silencio;
- fct_caso_extrato (+ hist_caso_extrato só quando algo muda).

Marca `indefinido` nunca acende indicador; `a_confirmar` acende e rebaixa cd_faixa_min (regras já garantem).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import bindparam, text

from motor.indicadores import NAO_SE_APLICA, Indicador, cortes_do_catalogo, de_fechamento, indicadores_das_mensagens
from motor.indicadores import gravar as gravar_indicadores
from motor.parametros import parametro
from motor.persistencia.repositorio import gravar_com_historico, upsert
from motor.regras.coerencia import confirmar_aceite, flags_coerencia
from motor.regras.devolucao import status_devolucao
from motor.regras.dinheiro import DISPUTA, ESTORNO_TOTAL
from motor.regras.motivo import trajetoria_motivo
from motor.regras.negociacao import EventoBanco, Mensagem, negociar, pior_faixa
from motor.regras.por_que_perdeu import JEV as PQP_JEV
from motor.regras.por_que_perdeu import OPCOES_JEV as PQP_OPCOES_JEV
from motor.regras.por_que_perdeu import decidir as por_que_perdeu
from motor.regras.resultado_reembolso import resultado as resultado_reembolso
from motor.regras.silencio import silencios
from motor.sensor.etapa import VERSAO_CATALOGO

VERSAO_REGRAS = "v3.2-2026-10-01"  # revisão caso a caso: C5 (não declarado), C7 (sinal indefinido), C8 (satisfação 0–10), C10 (rodadas)
NA_MESA = {"oferta", "pergunta_dado", "encerramento", "informacao"}
CAMPOS_FECHAMENTO = ["cd_motivo_principal", "cd_submotivo", "fl_motivo_real_diferente", "fl_era_salvavel",
                     "cd_por_que_perdeu", "vl_satisfacao_fim"]
CAMPOS_HASH = [
    "fl_pediu_reembolso", "fl_teve_oportunidade", "fl_tentou_reter", "qt_rodadas", "fl_escalonou",
    "js_trajetoria_ofertas", "cd_oferta_aceita", "fl_aceite_confirmado_banco", "cd_estagio_final", "cd_motivo_entrada", "js_trajetoria_motivos",
    "fl_trocou_motivo_pos_oferta", *CAMPOS_FECHAMENTO, "cd_estado_silencio", "qt_cobrancas", "cd_desfecho_caso",
    "vl_em_jogo_usd", "vl_retido_usd", "fl_ja_feito_antes", "fl_perdido_na_espera", "cd_outro_canal_gex",
    "fl_retido_falso", "cd_status_devolucao", "js_flags", "cd_faixa_min", "cd_status_caso",
    "vl_irritacao_entrada", "vl_irritacao_saida", "cd_resultado_reembolso",
]


def _mensagens(conn, id_caso: int, vl_em_jogo: float | None = None) -> list[Mensagem]:
    rows = conn.execute(text("""
        SELECT m.id_mensagem, m.cd_autor, m.id_agente, m.dt_envio_utc
        FROM ponte_caso_conversa p JOIN dim_mensagem m ON m.id_conversa = p.id_conversa
        WHERE p.id_caso = :c ORDER BY m.dt_envio_utc, m.id_mensagem"""), {"c": id_caso}).fetchall()
    if not rows:
        return []
    ids = [r[0] for r in rows]
    marcas: dict[int, dict] = {}
    # distribuição completa só da irritação (A4): é a única que o caso usa inteira (002/US3)
    q = text("SELECT id_mensagem, cd_pergunta, ds_resposta, vl_prob_sim, cd_faixa, vl_confianca, "
             "CASE WHEN cd_pergunta = 'A4' THEN js_probabilidades END, cd_versao_catalogo FROM fct_mensagem_marca "
             "WHERE id_mensagem IN :ids").bindparams(bindparam("ids", expanding=True))
    for idm, cod, resp, p, fx, conf, probs, ver in conn.execute(q, {"ids": ids}):
        marcas.setdefault(idm, {})[cod] = {"resp": resp, "p": float(p) if p is not None else None, "faixa": fx,
                                           "conf": float(conf) if conf is not None else None,
                                           "probs": json.loads(probs) if probs else None, "versao": ver}
    valores = {}
    qv = text("SELECT id_alvo, js_resultado FROM fct_extracao WHERE cd_alvo='mensagem' AND cd_tipo='valor_oferta' "
              "AND id_alvo IN :ids").bindparams(bindparam("ids", expanding=True))
    for idm, js in conn.execute(qv, {"ids": ids}):
        valores[idm] = json.loads(js or "{}")
    return [Mensagem(a, dt.replace(tzinfo=UTC), marcas.get(idm, {}), id_agente=ag, id_mensagem=idm,
                     pc_oferta=_pc(valores.get(idm), vl_em_jogo), vl_oferta=_vl(valores.get(idm)))
            for idm, a, ag, dt in rows]


def _vl(v: dict | None) -> tuple[float, str] | None:
    """Valor da oferta como foi lido ('US$ 60' → (60.0, 'usd')), para comparar ofertas mesmo sem pedido no lake."""
    if not v or v.get("vl") is None or v.get("cd_unidade") not in ("pc", "usd"):
        return None
    return float(v["vl"]), v["cd_unidade"]


def _pc(v: dict | None, vl_em_jogo: float | None) -> float | None:
    """'30%' → 0,30; 'US$ 15' → 15 / valor em jogo (só com pedido identificado)."""
    if not v or v.get("vl") is None:
        return None
    if v.get("cd_unidade") == "pc":
        return round(float(v["vl"]) / 100, 4)
    if v.get("cd_unidade") == "usd" and vl_em_jogo:
        return round(min(float(v["vl"]) / vl_em_jogo, 1.0), 4)
    return None


def _fichas(conn, id_caso: int) -> list[dict]:
    rows = conn.execute(text("SELECT * FROM fct_ficha_pedido WHERE id_caso = :c"), {"c": id_caso}).mappings().all()
    return [dict(r) for r in rows]


def _eventos(fichas: list[dict]) -> list[EventoBanco]:
    evs = []
    for f in fichas:
        for e in json.loads(f.get("js_eventos") or "[]"):
            evs.append(EventoBanco(e.get("dt_evento_utc") or e.get("dt"), e.get("cd_tipo_evento") or "",
                                   float(e.get("pc_estornado_evento") or 0), e.get("cd_autor_estorno")))
    return evs


def montar(conn, id_caso: int, fechamento: dict | None, agora: datetime, horas_encerra: float = 48,
           dt_ultima_carga_lake: datetime | None = None) -> dict | None:
    """`dt_ultima_carga_lake`: última carga de eventos do lake (lida uma vez por ciclo). Sem ela, nenhum aceite
    sem dinheiro de volta é confirmado como "Manteve a compra" (fica aguardando o banco, FR-009)."""
    fichas = _fichas(conn, id_caso)
    em_jogo = sum(float(f.get("vl_em_jogo_usd") or 0) for f in fichas) or None
    msgs = _mensagens(conn, id_caso, em_jogo)
    if not msgs:
        return None
    evs = _eventos(fichas)
    principal = max(fichas, key=lambda f: float(f.get("vl_em_jogo_usd") or 0), default=None)
    dt_total = next((e.dt_utc for e in sorted(evs, key=lambda e: e.dt_utc)), None) if principal and \
        principal.get("cd_desfecho_financeiro") in (ESTORNO_TOTAL, DISPUTA) else None

    neg = negociar(msgs, dt_reembolso_total=dt_total, eventos_banco=evs)
    sil = silencios(msgs, agora=agora)
    mot = trajetoria_motivo(msgs, neg.idx_primeira_oferta)
    flags = flags_coerencia(neg, eventos_banco=evs, agora=agora)
    aceite_banco = confirmar_aceite(neg, eventos_banco=evs, agora=agora, tem_ficha=bool(fichas), vl_em_jogo=em_jogo)
    if aceite_banco is False:
        flags.append("aceite_nao_cumprido")

    # leitura nova (motivo e/ou encerramento, 002/US5) por cima do último fechamento gravado
    r = conn.execute(text(f"SELECT {', '.join(CAMPOS_FECHAMENTO)} FROM fct_caso_extrato WHERE id_caso = :c"),
                     {"c": id_caso}).mappings().first()
    leitura = dict(fechamento or {})
    fx_fech = leitura.pop("_faixas", {})
    resp_fech = leitura.pop("_respostas", {})
    controle = {k: leitura.pop(k) for k in ("id_mensagem_ult_leitura_motivo", "dt_leitura_encerramento_utc")
                if leitura.get(k) is not None}
    fechamento = {**(dict(r) if r else {}), **{k: v for k, v in leitura.items() if k in CAMPOS_FECHAMENTO}}
    fechamento["fl_era_salvavel"] = None  # C4 saiu no catálogo v3.1 (002/FR-014)
    fechamento["fl_motivo_real_diferente"] = None  # C3 saiu no catálogo v3.2 (a trajetória do motivo cobre)
    cortes = cortes_do_catalogo()
    indicadores = indicadores_das_mensagens(msgs, cortes) + de_fechamento(resp_fech, cortes)
    irr = {i.cd_indicador: i.vl_valor for i in indicadores if i.cd_indicador.startswith("irritacao_")}

    desfecho = principal.get("cd_desfecho_financeiro") if principal else None
    res = resultado_reembolso(neg, cd_desfecho=desfecho, fl_ja_feito_antes=(
        all(bool(f.get("fl_ja_feito_antes")) for f in fichas) if fichas else None),
        cd_estado_silencio=sil.cd_estado_silencio, tem_ficha=bool(fichas), agora=agora,
        dt_ultima_carga_lake=dt_ultima_carga_lake, prazo_h=parametro("prazo_confirmacao_aceite_h", 72))
    # por que perdeu (correções da validação): só quando o dinheiro voltou; regra primeiro, Jev só no resto
    dt0 = next((m.dt_utc for m in msgs if m.autor == "cliente"), None)
    perdido = any(bool(f.get("fl_perdido_na_espera")) for f in fichas) if fichas else None
    pqp = por_que_perdeu(res, evs, dt0, perdido, neg)
    lido = next((i for i in indicadores if i.cd_indicador == "por_que_perdeu"), None)
    indicadores = [i for i in indicadores if i.cd_indicador != "por_que_perdeu"]
    if pqp is None:
        fechamento["cd_por_que_perdeu"] = None
        indicadores.append(Indicador("por_que_perdeu", "C5", NAO_SE_APLICA))
    elif pqp != PQP_JEV:
        fechamento["cd_por_que_perdeu"] = pqp
        indicadores.append(Indicador("por_que_perdeu", "regra", pqp, None, 1.0, "alta"))
    else:
        if fechamento.get("cd_por_que_perdeu") not in PQP_OPCOES_JEV:
            fechamento["cd_por_que_perdeu"] = None  # resposta antiga (opção que hoje é regra): o Jev relê
        if lido is not None:
            indicadores.append(lido if lido.ds_resposta in PQP_OPCOES_JEV else Indicador("por_que_perdeu", "C5", None,
                                                                                          cd_faixa="indefinido"))
    ant = conn.execute(text("SELECT cd_resultado_reembolso, dt_resultado_reembolso_utc FROM fct_caso_extrato "
                            "WHERE id_caso = :c"), {"c": id_caso}).first()
    dt_res = (ant[1] if ant and ant[0] == res else agora.replace(tzinfo=None)) if res else None

    ultima = max(m.dt_utc for m in msgs)
    status = "em_andamento" if (agora - ultima).total_seconds() < horas_encerra * 3600 else "encerrado"
    soma = lambda k: sum(float(f.get(k) or 0) for f in fichas) if fichas else None  # noqa: E731
    linha = {
        "id_caso": id_caso,
        "fl_pediu_reembolso": neg.fl_pediu_reembolso, "fl_teve_oportunidade": neg.fl_teve_oportunidade,
        "fl_tentou_reter": neg.fl_tentou_reter, "qt_min_ate_1a_oferta": neg.qt_min_ate_1a_oferta,
        "qt_msgs_ate_1a_oferta": neg.qt_msgs_ate_1a_oferta, "qt_rodadas": neg.qt_rodadas,
        "fl_escalonou": neg.fl_escalonou, "js_trajetoria_ofertas": json.dumps(neg.js_trajetoria_ofertas),
        "cd_oferta_aceita": neg.cd_oferta_aceita, "fl_aceite_confirmado_banco": aceite_banco,
        "cd_estagio_final": neg.cd_estagio_final,
        "cd_motivo_entrada": mot.cd_motivo_entrada,
        "js_trajetoria_motivos": json.dumps(list(mot.js_trajetoria_motivos), ensure_ascii=False),
        "fl_trocou_motivo_pos_oferta": mot.fl_trocou_motivo_pos_oferta,
        **{k: fechamento.get(k) for k in CAMPOS_FECHAMENTO},
        "cd_estado_silencio": sil.cd_estado_silencio, "qt_cobrancas": sil.qt_cobrancas,
        "cd_resultado_reembolso": res, "dt_resultado_reembolso_utc": dt_res,
        "cd_desfecho_caso": principal.get("cd_desfecho_financeiro") if principal else None,
        "vl_em_jogo_usd": soma("vl_em_jogo_usd"), "vl_retido_usd": soma("vl_retido_usd"),
        "fl_ja_feito_antes": all(bool(f.get("fl_ja_feito_antes")) for f in fichas) if fichas else None,
        "fl_perdido_na_espera": any(bool(f.get("fl_perdido_na_espera")) for f in fichas) if fichas else None,
        "cd_outro_canal_gex": next((f["cd_outro_canal_gex"] for f in fichas if f.get("cd_outro_canal_gex")), None),
        "fl_retido_falso": neg.fl_retido_falso,
        "cd_status_devolucao": status_devolucao(msgs, principal.get("cd_desfecho_financeiro") if principal else None,
                                               bool(principal and principal.get("cd_status_devolucao") == "confirmada_plataforma")),
        "js_flags": json.dumps(flags),
        "cd_motivo_sem_pedido": None if fichas else (conn.execute(text(
            "SELECT cd_motivo_sem_pedido FROM fct_caso_extrato WHERE id_caso = :c"), {"c": id_caso}).scalar()),
        "cd_faixa_min": pior_faixa(neg.cd_faixa_min, sil.cd_faixa_min, mot.cd_faixa_min, *fx_fech.values()),
        "cd_status_caso": status,
        "vl_irritacao_entrada": irr.get("irritacao_entrada"), "vl_irritacao_saida": irr.get("irritacao_saida"),
        "cd_versao_catalogo": VERSAO_CATALOGO, "cd_versao_regras": VERSAO_REGRAS,
        "dt_atualizacao_utc": agora.replace(tzinfo=None),
    }
    conn.execute(text("UPDATE dim_caso SET cd_status_caso = :s, dt_atualizacao_utc = :d WHERE id_caso = :c"),
                 {"s": status, "d": linha["dt_atualizacao_utc"], "c": id_caso})
    status_col = linha.pop("cd_status_caso")
    gravar_com_historico(conn, "fct_caso_extrato", "hist_caso_extrato", ["id_caso"], linha,
                         [c for c in CAMPOS_HASH if c != "cd_status_caso"])
    linha["cd_status_caso"] = status_col
    gravar_indicadores(conn, id_caso, indicadores, VERSAO_CATALOGO, agora)
    if controle:  # controle do fechamento sob demanda: fora do hash (não gera histórico)
        conn.execute(text("UPDATE fct_caso_extrato SET " + ", ".join(f"{k} = :{k}" for k in controle)
                          + " WHERE id_caso = :c"), {**{k: (v.replace(tzinfo=None) if isinstance(v, datetime) else v)
                                                         for k, v in controle.items()}, "c": id_caso})

    # episódios de silêncio (reconstruídos a cada vez: são derivados)
    conn.execute(text("DELETE FROM fct_episodio_silencio WHERE id_caso = :c"), {"c": id_caso})
    upsert(conn, "fct_episodio_silencio", ["id_caso", "nr_episodio"], [
        {"id_caso": id_caso, "nr_episodio": e.nr_episodio, "id_mensagem_agente": e.id_mensagem_agente,
         "cd_na_mesa": e.cd_na_mesa if e.cd_na_mesa in NA_MESA else "indefinido", "dt_inicio_utc": e.dt_inicio_utc.replace(tzinfo=None),
         "qt_cobrancas": e.qt_cobrancas, "qt_min_ate_1a_cobranca": e.qt_min_ate_1a_cobranca,
         "cd_estado": "ativo" if e.cd_estado == "respondido" else e.cd_estado,
         "dt_retorno_utc": e.dt_retorno_utc.replace(tzinfo=None) if e.dt_retorno_utc else None,
         "qt_horas_retorno": e.qt_horas_retorno} for e in sil.episodios])

    # lançamentos de fala e de regra (os de banco ficam com a etapa da Ficha)
    lanc = []
    for m in msgs:
        mk = m.marcas
        if m.autor == "cliente":
            if (a2 := m.marca("A2")) and a2.sim:
                lanc.append((m, "fala_cliente", "pediu_reembolso", {}, a2.faixa))
            if (a3 := m.marca("A3")) and a3.resp in ("aceitou", "recusou_firme", "contra_proposta"):
                lanc.append((m, "fala_cliente", a3.resp, {}, a3.faixa))
            if (a10 := m.marca("A10")) and a10.sim:
                lanc.append((m, "fala_cliente", "informou_devolucao", {}, a10.faixa))
        else:
            if (b1 := m.marca("B1")) and b1.sim:
                b2 = mk.get("B2")
                lanc.append((m, "fala_agente", "oferta", {"tipo": getattr(b2, "resp", None)}, b1.faixa))
            if (b4 := m.marca("B4")) and b4.sim:
                lanc.append((m, "fala_agente", "pediu_devolucao", {}, b4.faixa))
    for e in sil.episodios:
        if e.cd_estado in ("sumido", "voltou"):
            lanc.append((None, "evento_regra", "sumido", {"na_mesa": e.cd_na_mesa, "desde": e.dt_inicio_utc.isoformat()},
                         e.cd_faixa))
        if e.cd_estado == "voltou":
            lanc.append((None, "evento_regra", "voltou", {"horas": round(e.qt_horas_retorno or 0, 1)}, e.cd_faixa))
    conn.execute(text("DELETE FROM fct_caso_lancamento WHERE id_caso = :c AND cd_tipo_lancamento <> 'evento_banco'"),
                 {"c": id_caso})
    base = 1000  # nr_seq de fala/regra começa em 1000; evento_banco usa a faixa < 1000 (etapa da Ficha)
    rows = []
    for n, (m, tipo, ev, det, fx) in enumerate(sorted(lanc, key=lambda x: x[0].dt_utc if x[0] else ultima), 1):
        rows.append({"id_caso": id_caso, "nr_seq": base + n,
                     "dt_lancamento_utc": (m.dt_utc if m else ultima).replace(tzinfo=None),
                     "cd_tipo_lancamento": tipo, "cd_evento": ev, "ds_detalhe": json.dumps(det, ensure_ascii=False),
                     "id_mensagem": m.id_mensagem if m else None, "id_agente": m.id_agente if m else None,
                     "cd_faixa": fx or "alta"})
    upsert(conn, "fct_caso_lancamento", ["id_caso", "nr_seq"], rows)
    return linha
