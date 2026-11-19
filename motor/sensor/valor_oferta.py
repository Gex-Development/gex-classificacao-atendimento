"""Valor da oferta (FR-021a, T066): nas mensagens de agente marcadas como oferta (B1 ≥ corte), o LLM de extração
lê o valor citado ("30%", "US$ 15"). O Jev só classifica; número quem lê é o LLM.

Grava fct_extracao (cd_alvo='mensagem', cd_tipo='valor_oferta', js_resultado={vl, cd_unidade}).
Uma vez por mensagem (não reextrai). PII mascarada antes de sair (e-mail/telefone; valores ficam).
Spec 002 (FR-022): a mesma oferta repetida na conversa (mesmo tipo B2 e mesmos números no texto) reaproveita o valor
da anterior, sem chamar o LLM (`cd_modelo = 'reaproveitado'`, custo 0, `id_alvo_origem` no resultado).
"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from sqlalchemy import bindparam, text

from motor.config import paralelo
from motor.identificacao.extracao import MODELO_PADRAO, ErroZDRExtracao, extrair_valor_oferta
from motor.persistencia import ciclo as ctl
from motor.persistencia.db import tx
from motor.persistencia.repositorio import upsert
from motor.sensor.state import _EMAIL, _FONE, limpar

CORTE_OFERTA = 0.7  # calibrado na prova SC-012


def _mask(t: str) -> str:
    return _FONE.sub("[PHONE]", _EMAIL.sub("[EMAIL]", limpar(t)))


_PC = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:%|percent)", re.I)
_USD = re.compile(r"(?:US\$|USD|\$)\s*(\d+(?:[.,]\d+)?)|(\d+(?:[.,]\d+)?)\s*(?:usd|dollars?)\b", re.I)


def assinatura(tipo: str | None, texto: str) -> tuple:
    """Tipo da oferta (B2) + números citados (percentuais e dinheiro), sobre o texto já mascarado (002/FR-022)."""
    t = _mask(texto or "")
    pcs = {f"{float(x.replace(',', '.')):g}%" for x in _PC.findall(t)}
    usd = {f"${float((a or b).replace(',', '.')):g}" for a, b in _USD.findall(t)}
    return (tipo or "outro", tuple(sorted(pcs | usd)))


def planejar(conversas: dict[int, list], b1: dict[int, float], b2: dict[int, str], alvo: set[int]
             ) -> tuple[list[tuple[int, int, int]], dict[int, int]]:
    """Quais ofertas extrair e quais reaproveitar. Uma oferta (B1 ≥ corte) com a mesma assinatura da oferta anterior da
    mesma conversa reaproveita o valor dela. Devolve ([(id_conversa, índice, id_mensagem) a extrair],
    {id_mensagem: id_mensagem_origem}), com a origem já resolvida até a 1ª da cadeia."""
    extrair, reaproveitar = [], {}
    for idc, msgs in conversas.items():
        anterior: tuple[int, tuple] | None = None
        for i, m in enumerate(msgs):
            if m.autor != "agente" or (b1.get(m.id) or 0) < CORTE_OFERTA:
                continue
            sig = assinatura(b2.get(m.id), m.texto)
            if m.id in alvo:
                if anterior is not None and anterior[1] == sig:
                    reaproveitar[m.id] = reaproveitar.get(anterior[0], anterior[0])
                else:
                    extrair.append((idc, i, m.id))
            anterior = (m.id, sig)
    return extrair, reaproveitar


TAXA_MAX_RESTOCKING = 35.0  # restocking lido como ≤ 35% é a taxa, não o reembolso (FR-030)


def pos_validar(valor: dict, tipo: str | None) -> dict:
    """Restocking: o valor ofertado é o que VOLTA para o cliente (100% − taxa). Se a leitura trouxe a taxa, converte."""
    vl = valor.get("vl")
    if tipo == "restocking" and valor.get("cd_unidade") == "pc" and vl is not None and vl <= TAXA_MAX_RESTOCKING:
        return {**valor, "vl": round(100 - float(vl), 2), "fl_convertido_taxa": True}
    return valor


def extrair(ctx, eng) -> None:
    ids_agente = [m.id for msgs in ctx.historico.values() for m in msgs if m.autor == "agente"]
    if not ids_agente:
        return
    q = text("SELECT m.id_mensagem, m.cd_pergunta, m.vl_prob_sim, m.ds_resposta, x.id_alvo FROM fct_mensagem_marca m "
             "LEFT JOIN fct_extracao x ON x.cd_alvo='mensagem' AND x.id_alvo=m.id_mensagem AND x.cd_tipo='valor_oferta' "
             "WHERE m.cd_pergunta IN ('B1', 'B2') AND m.id_mensagem IN :ids").bindparams(bindparam("ids", expanding=True))
    b1, b2, alvo = {}, {}, set()
    with tx(eng) as conn:
        for idm, cod, p, resp, ja in conn.execute(q, {"ids": ids_agente}):
            if cod == "B1":
                b1[idm] = float(p) if p is not None else 0.0
                if b1[idm] >= CORTE_OFERTA and ja is None:
                    alvo.add(idm)
            else:
                b2[idm] = resp
    plano, reaproveitar = planejar(ctx.historico, b1, b2, alvo)
    tarefas = []
    for idc, i, _ in plano:
        msgs = ctx.historico[idc]
        contexto = "\n".join(f"{'CUSTOMER' if x.autor == 'cliente' else 'AGENT'}: {_mask(x.texto)[:800]}"
                             for x in msgs[max(0, i - 4):i])
        tarefas.append((msgs[i], idc, contexto))

    def um(t):
        m, idc, contexto = t
        return t, extrair_valor_oferta(_mask(m.texto), contexto)

    linhas, valores = [], {}
    agora = datetime.now(UTC).replace(tzinfo=None)
    with ThreadPoolExecutor(paralelo(16)) as ex:
        futuros = [ex.submit(um, t) for t in tarefas]
        for fut, t in zip(futuros, tarefas, strict=True):
            try:
                (m, idc, _), v = fut.result()
            except ErroZDRExtracao:
                raise
            except Exception as e:  # noqa: BLE001
                with tx(eng) as _c:
                    ctl.registrar_falha(_c, "mensagem", t[0].id, "valor_oferta", repr(e))
                ctx.qt_falhas += 1
                continue
            custo = float(getattr(v.uso, "vl_custo_usd", 0) or 0) if v.uso else 0.0
            ctx.vl_custo_usd += custo
            ctx.contar(itens=1, chamadas=1)
            valores[m.id] = pos_validar(v.como_dict(), b2.get(m.id))
            linhas.append({"cd_alvo": "mensagem", "id_alvo": m.id, "cd_tipo": "valor_oferta", "id_conversa": idc,
                           "js_resultado": json.dumps(valores[m.id]), "fl_confirmado_lake": False,
                           "cd_modelo": (v.uso.cd_modelo if v.uso else None) or MODELO_PADRAO, "vl_custo_usd": custo,
                           "dt_leitura_utc": agora})
    if reaproveitar:  # repetição da mesma oferta: copia o valor da origem, sem chamar o LLM (FR-022)
        faltam = sorted({o for o in reaproveitar.values() if o not in valores})
        if faltam:
            with tx(eng) as conn:
                for ida, js in conn.execute(text(
                        "SELECT id_alvo, js_resultado FROM fct_extracao WHERE cd_alvo='mensagem' AND cd_tipo='valor_oferta' "
                        "AND id_alvo IN :ids").bindparams(bindparam("ids", expanding=True)), {"ids": faltam}):
                    valores[ida] = json.loads(js or "{}")
        conv_de = {m.id: idc for idc, msgs in ctx.historico.items() for m in msgs}
        for idm, origem in reaproveitar.items():
            if origem not in valores:  # a origem falhou: fica para o próximo ciclo
                continue
            ctx.contar(itens=1, reaproveitados=1)
            linhas.append({"cd_alvo": "mensagem", "id_alvo": idm, "cd_tipo": "valor_oferta", "id_conversa": conv_de[idm],
                           "js_resultado": json.dumps({**{k: valores[origem].get(k) for k in ("vl", "cd_unidade")},
                                                       "id_alvo_origem": origem}),
                           "fl_confirmado_lake": False, "cd_modelo": "reaproveitado", "vl_custo_usd": 0.0,
                           "dt_leitura_utc": agora})
    if linhas:
        with tx(eng) as conn:
            upsert(conn, "fct_extracao", ["cd_alvo", "id_alvo", "cd_tipo"], linhas)
