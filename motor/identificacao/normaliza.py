"""Normalização das chaves de busca do cliente (T051).

Tem que bater EXATAMENTE com o lake:
- `id_cliente` = sha256(lower(trim(email))) em hex minúsculo (= dim_cliente.id_cliente);
- `hs_telefone10` = sha256 dos últimos 10 dígitos do telefone, em hex minúsculo, com a mesma regra
  de motor/fontes/sql/pedido_destino.sql: só dígitos [0-9]; NULL se vazio ou ^0+$; com menos de
  10 dígitos usa todos.

E-mail e telefone em claro nunca saem daqui: só os hashes.
"""

from __future__ import annotations

import hashlib
import re

_NAO_DIGITO = re.compile(r"[^0-9]")
_SO_ZEROS = re.compile(r"^0+$")


def _sha256(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def email_normalizado(email: str | None) -> str | None:
    e = (email or "").strip().lower()
    return e or None


def id_cliente(email: str | None) -> str | None:
    """sha256(lower(trim(email))). None para e-mail vazio."""
    e = email_normalizado(email)
    return _sha256(e) if e else None


def telefone_digitos10(telefone: str | None) -> str | None:
    """Só dígitos, últimos 10 (ou todos, se houver menos). None se vazio ou só zeros."""
    dig = _NAO_DIGITO.sub("", telefone or "")
    if not dig or _SO_ZEROS.match(dig):
        return None
    return dig[-10:]


def hs_telefone10(telefone: str | None) -> str | None:
    d = telefone_digitos10(telefone)
    return _sha256(d) if d else None
