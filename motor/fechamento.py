"""Fechamento do caso (T046): bloco C no Jev, com o caso inteiro.

Spec 002 (US5): duas leituras. Motivo = C1 + C3 (e C2_<motivo> numa 2ª chamada), na 1ª mensagem do cliente e
de novo só quando a regra de releitura manda. Encerramento = C5 + C13, uma vez, quando o caso encerra. O fechamento
completo (as duas juntas) fica para o reprocessamento. C4 (era salvável) saiu na v3.1.
Catálogo v3 (30/09): o state leva o `order_summary` (Ficha do Pedido + histórico de compras do cliente), montado
uma vez por ciclo por `motor.identificacao.resumo_pedido.resumos_com_historico` e passado aqui por caso.
Só roda para casos tocados no ciclo. Sem motivo declarado → "Sem Motivo Identificado"/"Não declarou" vem do
próprio catálogo (opções), não de inferência fora dele.
"""

from __future__ import annotations

import re
import unicodedata

from motor.sensor import jev
from motor.sensor.etapa import perguntas
from motor.sensor.faixas import faixa
from motor.sensor.state import Msg, montar

MOTIVO = ["C1"]  # leitura do motivo (C2 do motivo escolhido vem numa 2ª chamada); C3 saiu na v3.2
ENCERRAMENTO = ["C5", "C13"]  # por que perdeu e satisfação: só quando o caso encerra (FR-021)
PRINCIPAIS = MOTIVO + ENCERRAMENTO  # catálogo v3.1: sem C4 (era salvável)


def _slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def _fx(m: jev.Marca, q: dict) -> str:
    base = m.vl_prob_sim if m.cd_tipo == "noul" else m.vl_confianca
    return faixa(m.cd_tipo, base, q["alto"], q["baixo"]) if base is not None else "indefinido"


MAX_MSGS_FECHAMENTO = 60  # caso gigante estoura o limite de entrada do Jev (HTTP 400 max_tokens_exceeded, 30/09)


def _cortar(msgs: list) -> list:
    """Casos muito longos: mantém as 30 primeiras mensagens (o motivo nasce no começo) e as 30 últimas (o desfecho),
    com um aviso no meio de quantas foram omitidas."""
    if len(msgs) <= MAX_MSGS_FECHAMENTO:
        return msgs
    meio = MAX_MSGS_FECHAMENTO // 2
    omitidas = len(msgs) - 2 * meio
    aviso = Msg("agente", msgs[meio].ts_utc, f"[{omitidas} messages omitted from the middle of this long case]")
    return msgs[:meio] + [aviso] + msgs[-meio:]


MAX_CHARS_MSG_FECHAMENTO = 4000  # e-mail com histórico citado estoura o Jev mesmo com 60 mensagens (01/10)


def _state(msgs_caso: list, canal: str, caixa: str | None, order_summary: dict | None) -> dict:
    smsgs = [m if isinstance(m, Msg) else Msg(m.autor, m.dt_utc, m.texto) for m in msgs_caso]
    smsgs = [Msg(m.autor, m.ts_utc, (m.texto or "")[:MAX_CHARS_MSG_FECHAMENTO]) for m in smsgs]
    return montar(_cortar(smsgs), None, canal, caixa, order_summary=order_summary)


# caso grande demais para o Jev (HTTP 400 max_tokens_exceeded): lê de novo com menos mensagens e textos mais curtos
NIVEIS_CORTE = [(40, 2000), (20, 1000), (10, 600)]  # (mensagens: metade do começo + metade do fim, caracteres por mensagem)


def _encolher(st: dict, n_msgs: int, n_chars: int) -> dict:
    conv = st["conversation"]
    if len(conv) > n_msgs:
        meio = n_msgs // 2
        aviso = {"i": conv[meio]["i"], "from": "agent", "t": conv[meio]["t"],
                 "text": f"[{len(conv) - 2 * meio} messages omitted from the middle of this long case]"}
        conv = conv[:meio] + [aviso] + conv[-meio:]
    out = {**st, "conversation": [{**m, "text": (m.get("text") or "")[:n_chars]} for m in conv]}
    resumo = st.get("order_summary")
    if isinstance(resumo, dict):  # caso com centenas de pedidos ligados também estoura (07/10): só os n_msgs primeiros
        out["order_summary"] = {k: (v[:n_msgs] + [f"[{len(v) - n_msgs} more omitted]"] if isinstance(v, list)
                                    and len(v) > n_msgs else v) for k, v in resumo.items()}
    return out


def decidir_com_corte(st: dict, perguntas_api: dict, id_caso: int | None = None, session_id: str | None = None):
    """Chama o Jev; se o caso estoura o limite de entrada, tenta de novo com o caso encolhido (casos grandes, 02/10).
    Encolhe a conversa (o começo e o fim ficam; a mensagem-alvo da marcação é sempre a última) e a lista de pedidos."""
    session_id = session_id or f"caso-{id_caso}"
    try:
        return jev.decidir(st, perguntas_api, session_id=session_id)
    except jev.ErroJev as e:
        if "max_tokens_exceeded" not in str(e):
            raise
        erro = e
    for n_msgs, n_chars in NIVEIS_CORTE:
        try:
            return jev.decidir(_encolher(st, n_msgs, n_chars), perguntas_api, session_id=session_id)
        except jev.ErroJev as e:
            if "max_tokens_exceeded" not in str(e):
                raise
            erro = e
    raise erro


def _ler(st: dict, codigos: list[str], id_caso: int) -> tuple[dict, dict, float]:
    """Uma chamada ao Jev com as perguntas do fechamento pedidas. Devolve (campos, metadados, custo)."""
    qs = perguntas("C_fechamento")
    cods = [k for k in codigos if k in qs]
    r = decidir_com_corte(st, {k: {kk: qs[k][kk] for kk in ("tipo", "instrucao", "criterios")} for k in cods}, id_caso)
    mk = r.marcas
    out: dict = {"_faixas": {k: _fx(mk[k], qs[k]) for k in cods}, "_respostas": {k: _resp(mk[k]) for k in cods}}
    if "C1" in mk:
        out["cd_motivo_principal"] = mk["C1"].ds_resposta
    if "C3" in mk:
        out["fl_motivo_real_diferente"] = mk["C3"].ds_resposta == "sim" if mk["C3"].ds_resposta else None
    if "C5" in mk:
        out["cd_por_que_perdeu"] = mk["C5"].ds_resposta
    if "C13" in mk:
        out["vl_satisfacao_fim"] = satisfacao_0a10(mk["C13"])
    return out, r.vl_custo_usd


def _submotivo(st: dict, out: dict, id_caso: int) -> tuple[float, int]:
    qs = perguntas("C_fechamento")
    motivo = out.get("cd_motivo_principal")
    out["cd_submotivo"] = None
    cod_sub = f"C2_{_slug(motivo)}" if motivo and motivo != "outro" else None
    if not (cod_sub and cod_sub in qs):
        return 0.0, 0
    r2 = decidir_com_corte(st, {cod_sub: {kk: qs[cod_sub][kk] for kk in ("tipo", "instrucao", "criterios")}}, id_caso)
    out["cd_submotivo"] = r2.marcas[cod_sub].ds_resposta
    out["_faixas"]["C2"] = _fx(r2.marcas[cod_sub], qs[cod_sub])
    out["_respostas"][cod_sub] = _resp(r2.marcas[cod_sub])
    return r2.vl_custo_usd, 1


def ler_motivo(msgs_caso: list, canal: str, caixa: str | None, id_caso: int,
               order_summary: dict | None = None) -> tuple[dict, float, int]:
    """Leitura do motivo (002/US5): C1 + C3 numa chamada e C2 do motivo escolhido. Devolve (campos, custo, chamadas)."""
    st = _state(msgs_caso, canal, caixa, order_summary)
    out, custo = _ler(st, MOTIVO, id_caso)
    c2, n2 = _submotivo(st, out, id_caso)
    return out, custo + c2, 1 + n2


def ler_encerramento(msgs_caso: list, canal: str, caixa: str | None, id_caso: int,
                     order_summary: dict | None = None) -> tuple[dict, float, int]:
    """Leitura do encerramento (002/US5, FR-021): "por que perdeu" (C5) e satisfação (C13), uma vez, no fim."""
    st = _state(msgs_caso, canal, caixa, order_summary)
    out, custo = _ler(st, ENCERRAMENTO, id_caso)
    return out, custo, 1


def fechar(msgs_caso: list, canal: str, caixa: str | None, id_caso: int,
           order_summary: dict | None = None) -> tuple[dict, float]:
    """Fechamento completo (motivo + encerramento) numa chamada, mais a do submotivo. Usado no reprocessamento."""
    st = _state(msgs_caso, canal, caixa, order_summary)
    out, custo = _ler(st, MOTIVO + ENCERRAMENTO, id_caso)
    c2, _ = _submotivo(st, out, id_caso)
    return out, custo + c2


# --- quando reler o motivo (002/US5, FR-018 a FR-020) ----------------------------------------------------------------

A12_SEM_MOTIVO = frozenset({"nenhum", "Motivo não declarado"})


def tem_conteudo(m: dict, min_caracteres: int = 40) -> bool:
    """Mensagem do cliente com conteúdo: declara um motivo (A12), pede reembolso (A2 ≥ 0,5) ou tem ≥ N caracteres.
    "ok", "obrigado", assinatura e resposta de uma palavra não contam (FR-020)."""
    a12 = m.get("a12")
    return bool((a12 and a12[0] and a12[0] not in A12_SEM_MOTIVO) or (m.get("a2_p") or 0) >= 0.5
                or (m.get("qt_caracteres") or 0) >= min_caracteres)


def precisa_reler_motivo(motivo_atual: str | None, faixa_motivo: str | None, novas_do_cliente: list[dict],
                         reabriu: bool, min_caracteres: int = 40) -> bool:
    """`novas_do_cliente`: mensagens novas do cliente neste ciclo, como {a12: (resp, faixa), a2_p, qt_caracteres}.
    `motivo_atual` None = o caso ainda não tem motivo lido do texto (inclui o "sem demanda" por regra)."""
    if motivo_atual is None:
        return True  # FR-018: 1ª mensagem do cliente → motivo no mesmo ciclo
    if reabriu:
        return True  # FR-019c
    if not novas_do_cliente:
        return False  # FR-020: só mensagem do agente
    if faixa_motivo != "alta" and any(tem_conteudo(m, min_caracteres) for m in novas_do_cliente):
        return True  # FR-019a
    for m in novas_do_cliente:  # FR-019b: declara outro motivo com confiança
        a12 = m.get("a12")
        if a12 and a12[0] and a12[0] not in A12_SEM_MOTIVO and a12[1] in ("alta", "a_confirmar") and a12[0] != motivo_atual:
            return True
    return False


def _resp(m: jev.Marca) -> dict:
    return {"resp": m.ds_resposta, "p": m.vl_prob_sim, "conf": m.vl_confianca, "probs": m.js_probabilidades}


def satisfacao_0a10(mk) -> float | None:
    """Satisfação no fim de 0 a 10, como a irritação (C8, 01/10): média dos níveis 0–4 pesada pelas chances."""
    from motor.indicadores import escala_0a10

    esc = escala_0a10(getattr(mk, "js_probabilidades", None))
    if esc is not None:
        return round(esc[0], 4)
    n = _nivel(mk.ds_resposta)
    return n / 4 * 10 if n is not None else None


def _nivel(resp: str | None) -> float | None:
    try:
        return float(resp) if resp is not None else None
    except ValueError:
        return None
