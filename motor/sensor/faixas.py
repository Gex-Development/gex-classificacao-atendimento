"""Faixa de confiança de uma marca (contrato catalogo-perguntas.md, regra 4; princípio IV).

- `noul`: c = max(P, 1-P), com P = P(sim).
- `choice` / `score`: c = `confidence` devolvido pelo Jev.
- c >= corte_alto -> `alta`; c < corte_baixo -> `indefinido`; senão -> `a_confirmar`.
"""

from collections.abc import Mapping, Sequence
from typing import Literal

Tipo = Literal["noul", "choice", "score"]
Faixa = Literal["alta", "a_confirmar", "indefinido"]


def confianca(tipo: Tipo, resposta: float) -> float:
    """`resposta` é P(sim) no `noul` e o `confidence` no `choice`/`score`."""
    if not 0.0 <= resposta <= 1.0:
        raise ValueError(f"probabilidade/confiança fora de [0,1]: {resposta}")
    if tipo == "noul":
        return max(resposta, 1.0 - resposta)
    if tipo in ("choice", "score"):
        return resposta
    raise ValueError(f"tipo de pergunta desconhecido: {tipo!r}")


def faixa(tipo: Tipo, resposta: float, corte_alto: float, corte_baixo: float) -> Faixa:
    if not 0.0 < corte_baixo < corte_alto < 1.0:
        raise ValueError(f"cortes inválidos: alto={corte_alto} baixo={corte_baixo}")
    c = confianca(tipo, resposta)
    if c >= corte_alto:
        return "alta"
    if c < corte_baixo:
        return "indefinido"
    return "a_confirmar"


def margem(tipo: Tipo, resposta: float | Mapping[str, float] | Sequence[float]) -> float:
    """Distância entre a 1ª e a 2ª opção.

    - `noul`: `resposta` = P(sim); margem = |2P - 1| (= P(sim) - P(não) em módulo).
    - `choice`/`score`: `resposta` = distribuição (dict opção->p ou lista de p); margem = p1 - p2.
    """
    if tipo == "noul":
        if not isinstance(resposta, int | float):
            raise TypeError("noul espera P(sim) numérico")
        return abs(2.0 * float(resposta) - 1.0)
    if isinstance(resposta, int | float):
        raise TypeError(f"{tipo} espera a distribuição completa")
    probs = sorted(resposta.values() if isinstance(resposta, Mapping) else resposta, reverse=True)
    if not probs:
        return 0.0
    return float(probs[0]) - (float(probs[1]) if len(probs) > 1 else 0.0)
