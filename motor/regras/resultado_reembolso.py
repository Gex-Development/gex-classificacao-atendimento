"""Resultado do pedido de reembolso (feature 002, US2; FR-008 a FR-010e; Clarifications de 01/10/2026).

Só para casos em que o cliente pediu reembolso na conversa. O banco manda; o texto só dá resultado provisório.

Precedência: abriu_disputa > reembolsado > manteve_com_desconto > manteve_a_compra > aceitou_aguardando_banco
> sumiu > em_negociacao.

- abriu_disputa: o lake mostra chargeback ou alerta de chargeback (desfecho `disputa`).
- reembolsado: o lake mostra estorno total (inclui o feito antes do contato: "sem oportunidade", flag da 001).
- manteve_com_desconto: o lake mostra estorno parcial, inclusive devolução com restocking (é retenção).
- manteve_a_compra: aceitou oferta SEM dinheiro de volta (bônus, reenvio, desconto na próxima, troca, prazo, outro)
  e o lake, com carga posterior ao prazo, não mostra estorno em 72 h.
- aceitou_aguardando_banco: aceitou e o banco ainda não confirmou. Oferta sem dinheiro: até o prazo (ou lake
  atrasado). Oferta com dinheiro (parcial, restocking, reembolso total): sem prazo, até o estorno aparecer — é o
  ALERTA do dashboard (cliente que aceitou e ainda não recebeu o combinado).
- sumiu: pediu, não aceitou nada, parou de responder por 24 h ou mais (estado de silêncio `sumido`), nada no banco.
- em_negociacao: o resto (inclui cliente esperando resposta nossa).
Sem pedido no lake, só os resultados do texto (nunca manteve_a_compra).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from motor.regras.dinheiro import DISPUTA, ESTORNO_COM_RESTOCKING, ESTORNO_PARCIAL, ESTORNO_TOTAL
from motor.regras.negociacao import Negociacao, para_utc

ABRIU_DISPUTA = "abriu_disputa"
REEMBOLSADO = "reembolsado"
MANTEVE_COM_DESCONTO = "manteve_com_desconto"
MANTEVE_A_COMPRA = "manteve_a_compra"
AGUARDANDO_BANCO = "aceitou_aguardando_banco"
SUMIU = "sumiu"
EM_NEGOCIACAO = "em_negociacao"
RESULTADOS = (ABRIU_DISPUTA, REEMBOLSADO, MANTEVE_COM_DESCONTO, MANTEVE_A_COMPRA, AGUARDANDO_BANCO, SUMIU,
              EM_NEGOCIACAO)
RETENCAO = frozenset({MANTEVE_A_COMPRA, MANTEVE_COM_DESCONTO})

OFERTAS_COM_DINHEIRO = frozenset({"parcial", "restocking", "reembolso_total"})
PRAZO_PADRAO_H = 72


def resultado(
    neg: Negociacao,
    *,
    cd_desfecho: str | None,
    fl_ja_feito_antes: bool | None,
    cd_estado_silencio: str | None,
    tem_ficha: bool,
    agora: datetime | str,
    dt_ultima_carga_lake: datetime | str | None,
    prazo_h: float = PRAZO_PADRAO_H,
) -> str | None:
    if not neg.fl_pediu_reembolso:
        return None  # fora do funil (FR-008, FR-010e)
    del fl_ja_feito_antes  # reembolso antes do contato continua "reembolsado"; a marca "sem oportunidade" é a flag da 001
    if tem_ficha:
        if cd_desfecho == DISPUTA:
            return ABRIU_DISPUTA
        if cd_desfecho == ESTORNO_TOTAL:
            return REEMBOLSADO
        if cd_desfecho in (ESTORNO_PARCIAL, ESTORNO_COM_RESTOCKING):
            return MANTEVE_COM_DESCONTO
    of, dt_aceite = neg.oferta_aceita, neg.dt_aceite
    if of is not None and dt_aceite is not None:
        if of.tipo in OFERTAS_COM_DINHEIRO:
            return AGUARDANDO_BANCO
        prazo = para_utc(dt_aceite) + timedelta(hours=prazo_h)
        carga = para_utc(dt_ultima_carga_lake) if dt_ultima_carga_lake is not None else None
        if tem_ficha and para_utc(agora) >= prazo and carga is not None and carga > prazo:
            return MANTEVE_A_COMPRA
        return AGUARDANDO_BANCO
    if cd_estado_silencio == "sumido":
        return SUMIU
    return EM_NEGOCIACAO
