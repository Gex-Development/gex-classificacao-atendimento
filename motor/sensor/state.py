"""Montagem do `state` enviado ao Jev (contracts/jev-decisions.md §1).

- Conversa até a mensagem-alvo, inclusive (mensagens posteriores nunca entram).
- Remove histórico de e-mail citado e trunca cada mensagem.
- Mascara e-mail, telefone e nº de pedido (constituição VII). O pedido chega via `order_summary`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

MAX_CHARS = 3000

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_FONE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{7,}\d(?!\w)")
# códigos de pedido: 8 alfanuméricos com letra e dígito (BuyGoods/ClickBank) ou #número (CartPanda)
_PEDIDO = re.compile(r"(?<![\w#])(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*\d)[A-Z0-9]{8}(?:-[BL]\d{2,3})?(?!\w)|#\d{5,7}\b")
# linhas citadas de e-mail ("> ...") e cabeçalhos "On ... wrote:"
_CITADO = re.compile(r"(?m)^\s*>.*$")
_WROTE = re.compile(r"(?is)\n\s*On .{0,200}?wrote:.*$")


@dataclass(frozen=True)
class Msg:
    autor: str  # "cliente" | "agente"
    ts_utc: str  # ISO
    texto: str


def limpar(texto: str | None) -> str:
    t = texto or ""
    t = _WROTE.sub("", t)
    t = _CITADO.sub("", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t[:MAX_CHARS]


def mascarar(texto: str) -> str:
    t = _EMAIL.sub("[EMAIL]", texto)
    t = _PEDIDO.sub("[ORDER]", t)
    t = _FONE.sub("[PHONE]", t)
    return t


def montar(
    msgs: list[Msg],
    idx_alvo: int | None,
    canal: str,
    produto_caixa: str | None = None,
    order_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """`idx_alvo=None` monta o state do fechamento (conversa inteira, sem alvo)."""
    fim = len(msgs) if idx_alvo is None else idx_alvo + 1
    conv = []
    for i, m in enumerate(msgs[:fim]):
        item: dict[str, Any] = {"i": i + 1, "from": "customer" if m.autor == "cliente" else "agent",
                                "t": m.ts_utc, "text": mascarar(limpar(m.texto))}
        if idx_alvo is not None and i == idx_alvo:
            item["target"] = True
        conv.append(item)
    state: dict[str, Any] = {"channel": canal, "conversation": conv}
    if produto_caixa:
        state["inbox_product"] = produto_caixa
    state["order_summary"] = order_summary or {"identified": False}
    return state
