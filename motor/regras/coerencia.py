"""Coerência entre campos e texto × banco (T071, FR-025, US4 "testes sem rotular").

Cada divergência vira um código em `js_flags` e manda o caso para o rotulador. Os checks texto × banco
só disparam depois do prazo (`prazo_dias` = 3 a partir do aceite/concessão), para não acusar estorno que
ainda nem teve tempo de sair.

Flags:
- `desfecho_na_com_pediu`: desfecho (leitura do texto) n/a, mas o cliente pediu reembolso.
- `aceitou_sem_estorno_equivalente`: aceitou X% (parcial/restocking) e, até 3 dias depois, não há
  estorno ≈ X% (± `tolerancia`) desde a oferta.
- `restocking_diferente_80`: aceitou restocking e o estorno executado não está em 80% ± 1.
- `concedeu_total_sem_100_gex`: a última oferta foi o total, e até 3 dias depois não há 100% estornado
  por autor `gex`.
- `parcial_gex_sem_oferta`: nenhuma oferta, mas há estorno parcial por autor `gex`.
- `aceite_nao_cumprido`: o texto diz que o cliente aceitou uma oferta com dinheiro (parcial, restocking ou total) e,
  72 h depois do aceite, a Ficha não mostra estorno equivalente desde a oferta (`confirmar_aceite`).

`confirmar_aceite` (catálogo v3, decisão do Gabriel em 30/09): o aceite do texto é confirmado pelo banco quando a
soma dos estornos desde a oferta fica a ±10% do ofertado ou a ±US$ 5, o que for maior. True = confirmado;
False = passou 72 h e não saiu; None = não se aplica (sem aceite de oferta com dinheiro, sem Ficha, sem valor da
oferta) ou ainda dentro das 72 h.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta

from motor.regras.negociacao import EventoBanco, Negociacao, para_utc

DESFECHO_NA = frozenset({"n_a", "nao_se_aplica", "na"})
PC_TOTAL = 0.995  # mesmos cortes de motor/regras/dinheiro.py
RESTOCKING_MIN, RESTOCKING_MAX = 0.79, 0.81
AUTOR_GEX = "gex"
PRAZO_ACEITE_H = 72
TOL_ACEITE_REL, TOL_ACEITE_USD = 0.10, 5.0
PC_ESPERADO_TIPO = {"reembolso_total": 1.0, "restocking": 0.8}


def _soma(evs: Iterable[EventoBanco], ini: datetime | None, fim: datetime, autor: str | None = None) -> float:
    return sum(e.pc or 0.0 for e in evs
               if (ini is None or e.dt_utc >= ini) and e.dt_utc <= fim
               and (autor is None or e.cd_autor == autor))


def flags_coerencia(
    neg: Negociacao,
    *,
    eventos_banco: Iterable[EventoBanco],
    agora: datetime | str,
    cd_desfecho: str | None = None,
    tolerancia: float = 0.02,
    prazo_dias: float = 3,
) -> list[str]:
    """`cd_desfecho`: desfecho lido do texto (C-bloco); `n_a` com pedido de reembolso é incoerente."""
    agora = para_utc(agora)
    evs = [e for e in eventos_banco if (e.pc or 0.0) > 0]
    prazo = timedelta(days=prazo_dias)
    flags: list[str] = []

    if neg.fl_pediu_reembolso and cd_desfecho in DESFECHO_NA:
        flags.append("desfecho_na_com_pediu")

    of = neg.oferta_aceita
    if of is not None and neg.dt_aceite is not None and of.tipo in ("parcial", "restocking") \
            and agora >= neg.dt_aceite + prazo:
        executado = _soma(evs, of.dt, neg.dt_aceite + prazo)
        if of.tipo == "restocking" and executado > 0:
            if not RESTOCKING_MIN <= executado <= RESTOCKING_MAX:
                flags.append("restocking_diferente_80")
        elif of.pc is not None and abs(executado - of.pc) > tolerancia:
            flags.append("aceitou_sem_estorno_equivalente")

    if neg.fl_concedeu_total and neg.trajetoria:
        limite = neg.trajetoria[-1].dt + prazo
        if agora >= limite and _soma(evs, None, limite, AUTOR_GEX) < PC_TOTAL:
            flags.append("concedeu_total_sem_100_gex")

    if not neg.fl_tentou_reter:
        gex = _soma(evs, None, agora, AUTOR_GEX)
        if 0 < gex < PC_TOTAL:
            flags.append("parcial_gex_sem_oferta")

    return flags


def confirmar_aceite(
    neg: Negociacao,
    *,
    eventos_banco: Iterable[EventoBanco],
    agora: datetime | str,
    tem_ficha: bool,
    vl_em_jogo: float | None,
) -> bool | None:
    """Aceite do texto × estorno da Ficha (ver docstring do módulo)."""
    of, dt_aceite = neg.oferta_aceita, neg.dt_aceite
    if of is None or dt_aceite is None or not tem_ficha:
        return None
    esperado = of.pc if of.pc is not None else PC_ESPERADO_TIPO.get(of.tipo)
    if of.tipo not in ("parcial", "restocking", "reembolso_total") or not esperado:
        return None
    agora = para_utc(agora)
    tol = TOL_ACEITE_REL * esperado
    if vl_em_jogo:
        tol = max(tol, TOL_ACEITE_USD / vl_em_jogo)
    executado = _soma([e for e in eventos_banco if (e.pc or 0.0) > 0 and not e.disputa], of.dt, agora)
    if abs(executado - esperado) <= tol:
        return True
    if agora >= dt_aceite + timedelta(hours=PRAZO_ACEITE_H):
        return False
    return None
