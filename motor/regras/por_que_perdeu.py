"""Por que perdemos o cliente (spec 002, correções da validação; decisão do Gabriel em 02/10/2026).

Só se aplica quando o dinheiro voltou: resultado do pedido de reembolso "reembolsado" ou "abriu disputa". Primeiro as
regras, com o que o banco e os tempos já dizem; o Jev (pergunta C5) decide só o resto.

Ordem:
1. `ja_tinha_disputa` — o lake mostra chargeback ou alerta antes da 1ª mensagem do cliente;
2. `demorou_responder` — estorno feito por fora entre a 1ª mensagem do cliente e a nossa 1ª resposta (perdido na espera);
3. `nao_ofertou` — o cliente pediu reembolso e ninguém tentou reter;
4. senão, a leitura do Jev: `problema_real`, `irredutivel`, `oferta_fraca`, `ofertou_tarde` ou `outro`.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from motor.regras.negociacao import EventoBanco, Negociacao, para_utc
from motor.regras.resultado_reembolso import ABRIU_DISPUTA, REEMBOLSADO

APLICA = frozenset({REEMBOLSADO, ABRIU_DISPUTA})
POR_REGRA = ("ja_tinha_disputa", "demorou_responder", "nao_ofertou")
OPCOES_JEV = frozenset({"problema_real", "irredutivel", "oferta_fraca", "ofertou_tarde", "outro"})
JEV = "jev"  # a regra não decide: vale a leitura do Jev


def decidir(resultado: str | None, eventos: Iterable[EventoBanco], dt_primeira_msg_cliente: datetime | str | None,
            fl_perdido_na_espera: bool | None, neg: Negociacao) -> str | None:
    """None = não se aplica (o dinheiro não voltou); uma das regras; ou `JEV`."""
    if resultado not in APLICA:
        return None
    t0 = para_utc(dt_primeira_msg_cliente) if dt_primeira_msg_cliente is not None else None
    if t0 is not None and any(e.disputa and e.dt_utc < t0 for e in eventos):
        return "ja_tinha_disputa"
    if fl_perdido_na_espera:
        return "demorou_responder"
    if neg.fl_pediu_reembolso and not neg.fl_tentou_reter:
        return "nao_ofertou"
    return JEV
