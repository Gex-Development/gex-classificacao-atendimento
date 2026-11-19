"""Trajetória do motivo (T047, FR-020/FR-024) — a partir da marca A12 de cada mensagem do cliente.

- `cd_motivo_entrada`: o 1º A12 com motivo de verdade.
- "Motivo não declarado" (e o antigo "Cancelamento sem motivo declarado") conta como sem motivo: só entra na trajetória
  quando o caso não tem nenhum outro motivo, e nunca conta como troca (C5, decisão do Gabriel em 01/10: ele não pode
  vir antes nem depois de um motivo de verdade).
- `js_trajetoria_motivos`: os motivos declarados, em ordem, sem repetição (1ª ocorrência).
- `fl_trocou_motivo_pos_oferta`: o motivo corrente muda numa mensagem DEPOIS da 1ª oferta. Declarar o
  primeiro motivo só depois da oferta não é troca (não havia motivo antes para trocar).
Marca A12 `indefinido` é ignorada; `a_confirmar` conta e rebaixa o `cd_faixa_min`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from motor.regras.negociacao import Mensagem, pior_faixa

SEM_MOTIVO = "nenhum"
NAO_DECLARADO = ("Motivo não declarado", "Cancelamento sem motivo declarado")


@dataclass(frozen=True)
class TrajetoriaMotivo:
    cd_motivo_entrada: str | None
    js_trajetoria_motivos: tuple[str, ...]
    fl_trocou_motivo_pos_oferta: bool
    cd_faixa_min: str


def trajetoria_motivo(msgs: Sequence[Mensagem], idx_primeira_oferta: int | None = None) -> TrajetoriaMotivo:
    """`idx_primeira_oferta`: índice da 1ª oferta em `msgs` (`Negociacao.idx_primeira_oferta`)."""
    trajetoria: list[str] = []
    faixas: list[str] = []
    atual: str | None = None
    trocou = False
    nao_declarado: str | None = None
    for i, m in enumerate(msgs):
        if m.autor != "cliente":
            continue
        a12 = m.marca("A12")
        if a12 is None or not a12.resp or a12.resp == SEM_MOTIVO:
            continue
        if a12.resp in NAO_DECLARADO:
            nao_declarado = nao_declarado or a12.resp
            faixas.append(a12.faixa)
            continue
        faixas.append(a12.faixa)
        motivo = a12.resp
        if (atual is not None and motivo != atual and idx_primeira_oferta is not None
                and i > idx_primeira_oferta):
            trocou = True
        if motivo not in trajetoria:
            trajetoria.append(motivo)
        atual = motivo
    if not trajetoria and nao_declarado:  # só "não declarado": é o motivo do caso
        trajetoria = [nao_declarado]
    return TrajetoriaMotivo(
        cd_motivo_entrada=trajetoria[0] if trajetoria else None,
        js_trajetoria_motivos=tuple(trajetoria),
        fl_trocou_motivo_pos_oferta=trocou,
        cd_faixa_min=pior_faixa(*faixas),
    )
