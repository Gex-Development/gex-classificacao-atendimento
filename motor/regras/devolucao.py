"""Devolução física do produto (US5, T074).

Status (só faz sentido quando o dinheiro saiu: reembolso total, restocking ou disputa):
  confirmada_plataforma  — a plataforma registrou ("Product Returned" nas notas da BuyGoods)
  rastreio_informado     — o cliente informou a devolução ou o rastreio (A10)
  pedida_sem_retorno     — o agente pediu a devolução (B4) e o cliente não informou
  nao_pedida             — ninguém pediu
Nenhuma plataforma registra devolução de forma estruturada; o texto é a fonte principal (research R7).
"""

from __future__ import annotations

from collections.abc import Sequence

from motor.regras.dinheiro import DISPUTA, ESTORNO_COM_RESTOCKING, ESTORNO_TOTAL
from motor.regras.negociacao import Mensagem

DESFECHOS_COM_DINHEIRO_DEVOLVIDO = {ESTORNO_TOTAL, ESTORNO_COM_RESTOCKING, DISPUTA}


def status_devolucao(msgs: Sequence[Mensagem], cd_desfecho: str | None, fl_confirmada_plataforma: bool = False) -> str | None:
    if cd_desfecho not in DESFECHOS_COM_DINHEIRO_DEVOLVIDO:
        return None
    if fl_confirmada_plataforma:
        return "confirmada_plataforma"
    informou = any(m.autor == "cliente" and (a := m.marca("A10")) is not None and a.sim for m in msgs)
    if informou:
        return "rastreio_informado"
    pediu = any(m.autor == "agente" and (b := m.marca("B4")) is not None and b.sim for m in msgs)
    return "pedida_sem_retorno" if pediu else "nao_pedida"


def entra_na_fila_de_cobranca(status: str | None) -> bool:
    return status in ("nao_pedida", "pedida_sem_retorno")
