"""Pessoa = o mesmo cliente por trás de vários contatos e conversas do Chatwoot (decisão do Gabriel, 30/09/2026).

Duas regras usam a pessoa, sempre dentro de `janela_contato_dias` (cat_parametro, padrão 30):

1. **Identificação**: a Ficha de uma conversa usa os identificadores de TODAS as conversas da mesma pessoa na janela
   (hashes de e-mail/telefone dos outros contatos dela e o cliente do lake já achado em outro caso dela).
2. **Caso sem pedido**: conversas sem pedido da mesma pessoa em até 30 dias da PRIMEIRA conversa formam UM caso
   (antes: um caso por conversa). Sem cadeia: passou da janela, abre caso novo.

Quem é a mesma pessoa: contatos ligados por e-mail (hash), telefone (hash, 10 dígitos) ou pelo mesmo cliente do lake
já achado em algum caso. A ligação é transitiva (e-mail liga A e B; telefone liga B e C → A, B e C são a mesma pessoa).
Só hashes: nada de e-mail/telefone em claro (constituição VII).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta

from sqlalchemy import text

JANELA_CONTATO_DIAS = 30


class _UF:
    def __init__(self) -> None:
        self.pai: dict = {}

    def raiz(self, x):
        self.pai.setdefault(x, x)
        while self.pai[x] != x:
            self.pai[x] = self.pai[self.pai[x]]
            x = self.pai[x]
        return x

    def unir(self, a, b) -> None:
        ra, rb = self.raiz(a), self.raiz(b)
        if ra != rb:
            self.pai[max(ra, rb, key=str)] = min(ra, rb, key=str)


def agrupar_pessoas(
    contatos: Iterable[tuple[int, str | None, str | None]],
    clientes_lake: Iterable[tuple[int, str]] = (),
) -> dict[int, int]:
    """`contatos`: (id_contato, hash e-mail, hash telefone); `clientes_lake`: (id_contato, id_cliente do lake).

    Devolve {id_contato: chave da pessoa}; a chave é o menor id_contato da pessoa.
    """
    uf = _UF()
    ids: set[int] = set()
    for k, email, tel in contatos:
        ids.add(k)
        uf.raiz(("k", k))
        if email:
            uf.unir(("k", k), ("e", email))
        if tel:
            uf.unir(("k", k), ("t", tel))
    for k, cli in clientes_lake:
        ids.add(k)
        if cli:
            uf.unir(("k", k), ("e", cli))  # id_cliente do lake = hash do e-mail (mesmo espaço)
    por_raiz: dict = {}
    for k in ids:
        por_raiz.setdefault(uf.raiz(("k", k)), []).append(k)
    return {k: min(ks) for ks in por_raiz.values() for k in ks}


def ligacoes_sem_pedido(itens: Iterable[tuple[int, int, datetime]], dias: int) -> list[tuple[int, int]]:
    """`itens`: (id_caso sem pedido, chave da pessoa, 1ª mensagem). Casos da mesma pessoa com até `dias` desde a
    PRIMEIRA conversa do caso viram um caso só; passou disso, abre caso novo, que vira a nova âncora
    (decisão do Gabriel, 30/09: o caso não cresce em cadeia — quem escreve a cada 20 dias não vira um caso eterno)."""
    por_pessoa: dict[int, list[tuple[datetime, int]]] = {}
    for caso, pessoa, dt in itens:
        if pessoa is not None and dt is not None:
            por_pessoa.setdefault(pessoa, []).append((dt, caso))
    out = []
    for lst in por_pessoa.values():
        lst.sort()
        dt_ancora, ancora = lst[0]
        for dt, caso in lst[1:]:
            if dt - dt_ancora <= timedelta(days=dias):
                out.append((ancora, caso))
            else:
                dt_ancora, ancora = dt, caso
    return out


# ---------------------------------------------------------------- banco


def _dt(v) -> datetime | None:
    if v is None or isinstance(v, datetime):
        return v
    return datetime.fromisoformat(str(v).replace("Z", ""))


def janela_contato_dias(conn) -> int:
    try:
        v = conn.execute(
            text("SELECT vl_parametro FROM cat_parametro WHERE cd_parametro = 'janela_contato_dias'")
        ).scalar()
    except Exception:  # noqa: BLE001 — banco sem a migration 0008 (testes): usa o padrão
        v = None
    return int(v) if v is not None else JANELA_CONTATO_DIAS


def carregar_pessoas(conn) -> dict[int, int]:
    contatos = conn.execute(text("SELECT id_contato, id_cliente, hs_telefone10 FROM dim_contato")).fetchall()
    lake = conn.execute(
        text("""
        SELECT DISTINCT v.id_contato, d.id_cliente
        FROM dim_caso d JOIN ponte_caso_conversa p ON p.id_caso = d.id_caso
        JOIN dim_conversa v ON v.id_conversa = p.id_conversa
        WHERE d.id_cliente IS NOT NULL AND v.id_contato IS NOT NULL""")
    ).fetchall()
    return agrupar_pessoas([tuple(r) for r in contatos], [tuple(r) for r in lake])


def pool_da_pessoa(
    conn,
    casos: dict[int, tuple[list[int], datetime]],
    pessoas: dict[int, int] | None = None,
    dias: int | None = None,
) -> dict[int, tuple[set[str], set[str]]]:
    """Identificadores das OUTRAS conversas da mesma pessoa na janela, por caso: (hashes de e-mail/cliente do lake,
    hashes de telefone). `casos`: {id_caso: ([id_contato das conversas do caso], 1ª mensagem do cliente)}."""
    if not casos:
        return {}
    pessoas = pessoas if pessoas is not None else carregar_pessoas(conn)
    dias = dias if dias is not None else janela_contato_dias(conn)
    rows = conn.execute(
        text("""
        SELECT v.id_contato, v.dt_criacao_utc, k.id_cliente, k.hs_telefone10, p.id_caso, d.id_cliente AS cli_lake
        FROM dim_conversa v
        LEFT JOIN dim_contato k ON k.id_contato = v.id_contato
        LEFT JOIN ponte_caso_conversa p ON p.id_conversa = v.id_conversa
        LEFT JOIN dim_caso d ON d.id_caso = p.id_caso
        WHERE v.id_contato IS NOT NULL""")
    ).fetchall()
    por_pessoa: dict[int, list] = {}
    for r in rows:
        pk = pessoas.get(r.id_contato)
        if pk is not None:
            por_pessoa.setdefault(pk, []).append(r)
    out: dict[int, tuple[set[str], set[str]]] = {}
    for caso, (contatos, dt0) in casos.items():
        ids, tels = set(), set()
        for pk in {pessoas.get(k) for k in contatos} - {None}:
            for r in por_pessoa.get(pk, []):
                if r.id_caso == caso:
                    continue
                dt = _dt(r.dt_criacao_utc)
                if dt0 is not None and dt is not None and abs(dt - _dt(dt0)) > timedelta(days=dias):
                    continue
                if r.id_cliente:
                    ids.add(r.id_cliente)
                if r.cli_lake:
                    ids.add(r.cli_lake)
                if r.hs_telefone10:
                    tels.add(r.hs_telefone10)
        if ids or tels:
            out[caso] = (ids, tels)
    return out


def ligacoes_sem_pedido_do_banco(
    conn, pessoas: dict[int, int] | None = None, dias: int | None = None
) -> list[tuple[int, int]]:
    pessoas = pessoas if pessoas is not None else carregar_pessoas(conn)
    dias = dias if dias is not None else janela_contato_dias(conn)
    rows = conn.execute(
        text("""
        SELECT d.id_caso, MIN(v.id_contato) AS id_contato, d.dt_primeira_msg_cliente_utc
        FROM dim_caso d JOIN ponte_caso_conversa p ON p.id_caso = d.id_caso
        JOIN dim_conversa v ON v.id_conversa = p.id_conversa
        WHERE d.cd_origem = 'conversa_sem_pedido' AND v.id_contato IS NOT NULL
        GROUP BY d.id_caso, d.dt_primeira_msg_cliente_utc""")
    ).fetchall()
    return ligacoes_sem_pedido(
        [(r.id_caso, pessoas.get(r.id_contato), _dt(r.dt_primeira_msg_cliente_utc)) for r in rows], dias
    )
