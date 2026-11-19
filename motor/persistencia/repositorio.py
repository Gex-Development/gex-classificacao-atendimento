"""Gravação idempotente no `gex_atendimento` (T031; princípios II e V).

Regras:
- Visão atual (`fct_*`, `dim_*`, `cat_*`): upsert pela chave natural
  (`INSERT ... ON DUPLICATE KEY UPDATE` no MySQL; `ON CONFLICT ... DO UPDATE` no SQLite dos testes).
- `hs_linha` = sha256 do JSON canônico dos campos de **resposta** (o chamador diz quais). Campos de
  controle (custo, data da leitura, id da leitura) ficam de fora, para que reler e obter a mesma
  resposta não gere histórico.
- `hist_*` é só-acréscimo: ganha INSERT apenas quando o `hs_linha` muda e **nunca** tem DELETE.
  A ÚNICA atualização permitida numa `hist_*` é fechar a vigência da linha anterior
  (`SET dt_vigencia_fim = agora WHERE <chave> AND dt_vigencia_fim IS NULL`). Nenhum outro campo de
  uma linha histórica é alterado, jamais.

As funções recebem uma `Connection` do SQLAlchemy; a transação é do chamador (`engine().begin()`).
"""

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")
LOTE = 500


# ---------------------------------------------------------------- hash


def _normalizar(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, datetime):
        if v.tzinfo is not None:
            v = v.astimezone(UTC).replace(tzinfo=None)
        return v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, bytes):
        return v.hex()
    if isinstance(v, set | frozenset):
        return sorted(v)
    return str(v)


def hs_linha(linha: Mapping[str, Any], campos_hash: Sequence[str]) -> str:
    """sha256 (hex, 64) do JSON canônico de `campos_hash` (chaves ordenadas, sem espaços).

    Campo ausente conta como `null`. Strings JSON (ex.: `js_probabilidades` já serializado) são
    decodificadas antes, para que a ordem das chaves não mude o hash.
    """
    dados = {}
    for campo in campos_hash:
        v = linha.get(campo)
        if isinstance(v, str) and campo.startswith("js_"):
            try:
                v = json.loads(v)
            except ValueError:
                pass
        dados[campo] = v
    canonico = json.dumps(
        dados, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=_normalizar
    )
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- SQL helpers


def _id(nome: str) -> str:
    if not _IDENT.match(nome):
        raise ValueError(f"identificador SQL inválido: {nome!r}")
    return nome


def _param(v: Any) -> Any:
    if isinstance(v, dict | list):
        return json.dumps(v, ensure_ascii=False, sort_keys=True, default=_normalizar)
    return v


def _sql_upsert(dialeto: str, tabela: str, colunas: Sequence[str], chave: Sequence[str]) -> str:
    cols = ", ".join(_id(c) for c in colunas)
    vals = ", ".join(f":{c}" for c in colunas)
    atualizar = [c for c in colunas if c not in chave]
    base = f"INSERT INTO {_id(tabela)} ({cols}) VALUES ({vals})"
    if dialeto == "mysql":
        if not atualizar:  # só chave: no-op idempotente
            atualizar = [chave[0]]
        # `VALUES(c)` (deprecado no 8.0.20, mas suportado) mantém o executemany do PyMySQL em um
        # único INSERT multi-linha; a forma com alias (`AS novo`) cairia para 1 round-trip por linha.
        sets = ", ".join(f"{c} = VALUES({c})" for c in atualizar)
        return f"{base} ON DUPLICATE KEY UPDATE {sets}"
    if dialeto == "sqlite":
        alvo = ", ".join(_id(c) for c in chave)
        if not atualizar:
            return f"{base} ON CONFLICT ({alvo}) DO NOTHING"
        sets = ", ".join(f"{c} = excluded.{c}" for c in atualizar)
        return f"{base} ON CONFLICT ({alvo}) DO UPDATE SET {sets}"
    raise NotImplementedError(f"upsert não suportado no dialeto {dialeto}")


def _lotes(itens: Sequence[Any], n: int = LOTE) -> Iterable[Sequence[Any]]:
    for i in range(0, len(itens), n):
        yield itens[i : i + n]


# ---------------------------------------------------------------- upsert


def upsert(conn: Connection, tabela: str, chave: Sequence[str], linhas: Sequence[Mapping[str, Any]]) -> int:
    """Upsert idempotente em lote pela chave natural. Todas as linhas devem ter as mesmas colunas."""
    if not linhas:
        return 0
    colunas = list(linhas[0].keys())
    faltando = [c for c in chave if c not in colunas]
    if faltando:
        raise ValueError(f"linha sem as colunas da chave {faltando}")
    sql = text(_sql_upsert(conn.dialect.name, tabela, colunas, chave))
    for lote in _lotes(linhas):
        conn.execute(sql, [{c: _param(ln[c]) for c in colunas} for ln in lote])
    return len(linhas)


def _hashes_atuais(
    conn: Connection, tabela: str, chave: Sequence[str], linhas: Sequence[Mapping[str, Any]]
) -> dict[tuple, str | None]:
    """Lê o `hs_linha` atual das chaves dadas (em lote, com row-value IN)."""
    atuais: dict[tuple, str | None] = {}
    cols = ", ".join(_id(c) for c in chave)
    for lote in _lotes(linhas):
        params: dict[str, Any] = {}
        tuplas = []
        for i, ln in enumerate(lote):
            nomes = []
            for c in chave:
                p = f"k{i}_{c}"
                params[p] = ln[c]
                nomes.append(f":{p}")
            tuplas.append(f"({', '.join(nomes)})")
        alvo = f"({cols})" if len(chave) > 1 else cols
        valores = ", ".join(tuplas) if len(chave) > 1 else ", ".join(t[1:-1] for t in tuplas)
        sql = text(f"SELECT {cols}, hs_linha FROM {_id(tabela)} WHERE {alvo} IN ({valores})")
        for row in conn.execute(sql, params):
            atuais[tuple(row[: len(chave)])] = row[len(chave)]
    return atuais


def gravar_lote_com_historico(
    conn: Connection,
    tabela_atual: str,
    tabela_hist: str,
    chave: Sequence[str],
    linhas: Sequence[Mapping[str, Any]],
    campos_hash: Sequence[str],
    agora: datetime | None = None,
) -> int:
    """Grava a visão atual + histórico em lote. Devolve quantas linhas mudaram (0 = tudo igual).

    Para cada linha cujo `hs_linha` difere do atual (ou que não existe):
    1. upsert na `tabela_atual` (com `hs_linha`);
    2. fecha a vigência aberta na `tabela_hist` (única UPDATE permitida no histórico);
    3. INSERT da linha nova na `tabela_hist` com `dt_vigencia_ini = agora`, `dt_vigencia_fim = NULL`.
    """
    if not linhas:
        return 0
    agora = (agora or datetime.now(UTC)).astimezone(UTC).replace(tzinfo=None)
    com_hash = [{**ln, "hs_linha": hs_linha(ln, campos_hash)} for ln in linhas]
    # Duplicata dentro do próprio lote: vale a última.
    unicas = {tuple(ln[c] for c in chave): ln for ln in com_hash}
    atuais = _hashes_atuais(conn, tabela_atual, chave, list(unicas.values()))
    mudaram = [ln for k, ln in unicas.items() if atuais.get(k) != ln["hs_linha"]]
    if not mudaram:
        return 0

    upsert(conn, tabela_atual, chave, mudaram)

    # Só existe vigência aberta para fechar quando a linha JÁ existia (marca nova não tem histórico).
    # Um UPDATE por lote (row-value IN), não um por linha: no RDS compartilhado cada ida custa caro.
    existentes = [ln for ln in mudaram if tuple(ln[c] for c in chave) in atuais]
    cols = ", ".join(_id(c) for c in chave)
    for lote in _lotes(existentes):
        params: dict[str, Any] = {"agora": agora}
        tuplas = []
        for i, ln in enumerate(lote):
            nomes = []
            for c in chave:
                params[f"k{i}_{c}"] = ln[c]
                nomes.append(f":k{i}_{c}")
            tuplas.append(f"({', '.join(nomes)})" if len(chave) > 1 else nomes[0])
        alvo = f"({cols})" if len(chave) > 1 else cols
        conn.execute(text(f"UPDATE {_id(tabela_hist)} SET dt_vigencia_fim = :agora "
                          f"WHERE {alvo} IN ({', '.join(tuplas)}) AND dt_vigencia_fim IS NULL"), params)

    colunas = [*mudaram[0].keys(), "dt_vigencia_ini", "dt_vigencia_fim"]
    inserir = text(
        f"INSERT INTO {_id(tabela_hist)} ({', '.join(_id(c) for c in colunas)}) "
        f"VALUES ({', '.join(':' + c for c in colunas)})"
    )
    for lote in _lotes(mudaram):
        conn.execute(
            inserir,
            [
                {**{c: _param(v) for c, v in ln.items()}, "dt_vigencia_ini": agora, "dt_vigencia_fim": None}
                for ln in lote
            ],
        )
    return len(mudaram)


def gravar_com_historico(
    conn: Connection,
    tabela_atual: str,
    tabela_hist: str,
    chave: Sequence[str],
    linha: Mapping[str, Any],
    campos_hash: Sequence[str],
    agora: datetime | None = None,
) -> bool:
    """Versão de uma linha. `False` = `hs_linha` igual ao atual, nada foi escrito."""
    return gravar_lote_com_historico(conn, tabela_atual, tabela_hist, chave, [linha], campos_hash, agora) == 1
