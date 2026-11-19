"""Match do cliente pelo cadastro do contato (T053) — parte pura.

Usa o e-mail e/ou o telefone do contato (o que houver, independente do canal). A busca no lake é
injetada (`buscar`), então esta função não fala com o Athena.

E-mail E telefone, sempre os dois (C1, decisão do Gabriel em 01/10): o e-mail acha o cadastro principal e o telefone
junta os outros cadastros da mesma pessoa. Telefone só junta cadastro se passar na trava contra telefone lixo
(`tel_ok`: 10 dígitos ou mais e até 3 e-mails no lake); e-mails diferentes com o mesmo telefone, até o limite, são a
mesma pessoa e deixam de ser "ambiguo". Sem e-mail no lake, o telefone sozinho: 1 cadastro → match; até o limite →
match com todos; acima do limite → "ambiguo" (FR-009). Nenhuma chave com match → "sem_chave" (o chamador segue para
a extração, T054).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from motor.identificacao.normaliza import hs_telefone10, id_cliente

MATCH = "match"
AMBIGUO = "ambiguo"
SEM_CHAVE = "sem_chave"

# (cd_tipo_chave, hash) -> ids de cliente distintos achados no lake.
# cd_tipo_chave ∈ {"email", "telefone"}; hash = id_cliente (email) ou hs_telefone10 (telefone).
Buscar = Callable[[str, str], Sequence[str]]


@dataclass(frozen=True)
class ResultadoMatch:
    cd_status: str  # match · ambiguo · sem_chave
    id_cliente: str | None = None  # cadastro principal
    cd_chave_match: str | None = None  # contato_email · contato_telefone
    fl_tinha_chave: bool = False  # o contato tinha e-mail/telefone utilizável?
    outros: tuple[tuple[str, str], ...] = ()  # outros cadastros da mesma pessoa: (id_cliente, como foi ligado)


def resolver_cliente(email: str | None, telefone: str | None, buscar: Buscar,
                     tel_ok: Callable[[str], bool] = lambda h: False) -> ResultadoMatch:
    h_e, h_t = id_cliente(email), hs_telefone10(telefone)
    tinha = bool(h_e or h_t)
    ids_e = sorted(set(buscar("email", h_e))) if h_e else []
    if len(ids_e) > 1:
        return ResultadoMatch(AMBIGUO, None, "contato_email", True)
    ids_t = sorted(set(buscar("telefone", h_t))) if h_t else []
    if ids_e:
        juntar = [(i, "contato_telefone") for i in ids_t if i != ids_e[0]] if tel_ok(h_t) else []
        return ResultadoMatch(MATCH, ids_e[0], "contato_email", True, tuple(juntar))
    if len(ids_t) == 1:
        return ResultadoMatch(MATCH, ids_t[0], "contato_telefone", True)
    if ids_t and tel_ok(h_t):
        return ResultadoMatch(MATCH, ids_t[0], "contato_telefone", True, tuple((i, "contato_telefone") for i in ids_t[1:]))
    if ids_t:
        return ResultadoMatch(AMBIGUO, None, "contato_telefone", True)
    return ResultadoMatch(SEM_CHAVE, None, None, tinha)
