"""Controle de execução: `ctl_ciclo` (marca d'água) e `ctl_falha` (T032; princípio II).

- Uma linha em `ctl_ciclo` por execução: abre como `rodando`, fecha com contagens, custo e status
  (`ok` · `parcial` · `falhou`).
- A marca d'água (`id_mensagem_max`, `dt_evento_max`) é lida do último ciclo concluído (`ok` ou
  `parcial`). Um ciclo `parcial` avança a marca porque tudo que falhou está em `ctl_falha` e é
  reprocessado por lá; um `falhou` ou `rodando` (morto no meio) não avança.
- `ctl_falha`: uma linha por (alvo, etapa) — `UNIQUE (cd_alvo, id_alvo, cd_etapa)` na migração 0004.
  Registrar de novo soma tentativa e, se a falha estava resolvida, reabre a mesma linha.

O texto do erro é truncado e tem credenciais em URL mascaradas; nunca vai segredo para o banco/log.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import Connection, text

StatusCiclo = Literal["ok", "parcial", "falhou"]
MAX_ERRO = 2000
_CRED_URL = re.compile(r"(\w+://)[^/\s:@]+:[^/\s@]+@")
_CHAVE = re.compile(r"(?i)(bearer\s+|api[_-]?key[=:\s]+|password[=:\s]+|sk-or-[\w-]*)[\w.\-]+")


def _agora(agora: datetime | None = None) -> datetime:
    return (agora or datetime.now(UTC)).astimezone(UTC).replace(tzinfo=None)


def limpar_erro(erro: BaseException | str) -> str:
    msg = erro if isinstance(erro, str) else f"{type(erro).__name__}: {erro}"
    msg = _CRED_URL.sub(r"\1***:***@", msg)
    msg = _CHAVE.sub(lambda m: m.group(1) + "***", msg)
    return msg[:MAX_ERRO]


# ---------------------------------------------------------------- ctl_ciclo


@dataclass(frozen=True)
class MarcaDagua:
    id_mensagem_max: int | None
    dt_evento_max: datetime | None


def abrir_ciclo(conn: Connection, agora: datetime | None = None) -> int:
    r = conn.execute(
        text("INSERT INTO ctl_ciclo (dt_ini_utc, cd_status) VALUES (:dt, 'rodando')"), {"dt": _agora(agora)}
    )
    return int(r.lastrowid)


def ultima_marca_dagua(conn: Connection) -> MarcaDagua:
    row = conn.execute(
        text(
            "SELECT id_mensagem_max, dt_evento_max FROM ctl_ciclo "
            "WHERE cd_status IN ('ok', 'parcial') ORDER BY id_ciclo DESC LIMIT 1"
        )
    ).first()
    if row is None:
        return MarcaDagua(None, None)
    dt = row[1]
    if isinstance(dt, str):  # SQLite dos testes
        dt = datetime.fromisoformat(dt)
    return MarcaDagua(row[0], dt)


def fechar_ciclo(
    conn: Connection,
    id_ciclo: int,
    status: StatusCiclo,
    *,
    marca: MarcaDagua,
    qt_mensagens: int = 0,
    qt_casos: int = 0,
    qt_falhas: int = 0,
    vl_custo_usd: float = 0.0,
    agora: datetime | None = None,
) -> None:
    """Fecha o ciclo. `marca` é a marca d'água alcançada (repita a anterior se nada avançou)."""
    if status not in ("ok", "parcial", "falhou"):
        raise ValueError(f"status de ciclo inválido: {status}")
    conn.execute(
        text(
            "UPDATE ctl_ciclo SET dt_fim_utc = :dt, cd_status = :st, id_mensagem_max = :idm, "
            "dt_evento_max = :dte, qt_mensagens = :qm, qt_casos = :qc, qt_falhas = :qf, "
            "vl_custo_usd = :custo WHERE id_ciclo = :id"
        ),
        {
            "dt": _agora(agora),
            "st": status,
            "idm": marca.id_mensagem_max,
            "dte": marca.dt_evento_max,
            "qm": qt_mensagens,
            "qc": qt_casos,
            "qf": qt_falhas,
            "custo": vl_custo_usd,
            "id": id_ciclo,
        },
    )


# ---------------------------------------------------------------- ctl_falha


@dataclass(frozen=True)
class Falha:
    id_falha: int
    cd_alvo: str
    id_alvo: int
    cd_etapa: str
    ds_erro: str
    qt_tentativas: int


def gravar_etapas(conn: Connection, id_ciclo: int, etapas: dict[str, dict]) -> None:
    """Custo, volume e tempo de cada etapa do ciclo (FR-025). Regrava o ciclo inteiro (idempotente)."""
    conn.execute(text("DELETE FROM ctl_ciclo_etapa WHERE id_ciclo = :id"), {"id": id_ciclo})
    for nome, c in etapas.items():
        if not nome:
            continue
        conn.execute(text(
            "INSERT INTO ctl_ciclo_etapa (id_ciclo, cd_etapa, qt_itens, qt_chamadas_ia, qt_reaproveitados, vl_custo_usd, qt_segundos) "
            "VALUES (:id, :e, :i, :ch, :r, :v, :s)"),
            {"id": id_ciclo, "e": nome, "i": int(c.get("qt_itens", 0)), "ch": int(c.get("qt_chamadas_ia", 0)),
             "r": int(c.get("qt_reaproveitados", 0)), "v": round(float(c.get("vl_custo_usd", 0.0)), 6),
             "s": round(float(c.get("qt_segundos", 0.0)), 2)})


def registrar_falha(
    conn: Connection,
    cd_alvo: str,
    id_alvo: int,
    cd_etapa: str,
    erro: BaseException | str,
    agora: datetime | None = None,
) -> int:
    """Registra a falha (ou soma tentativa/reabre a do mesmo alvo+etapa). Devolve o `id_falha`."""
    params = {
        "alvo": cd_alvo,
        "id": int(id_alvo),
        "etapa": cd_etapa,
        "erro": limpar_erro(erro),
        "dt": _agora(agora),
    }
    aberta = conn.execute(
        text(
            "SELECT id_falha FROM ctl_falha WHERE cd_alvo = :alvo AND id_alvo = :id AND cd_etapa = :etapa "
            "ORDER BY id_falha DESC LIMIT 1"
        ),
        params,
    ).first()
    if aberta:
        conn.execute(
            text(
                "UPDATE ctl_falha SET qt_tentativas = qt_tentativas + 1, ds_erro = :erro, "
                "fl_resolvida = 0, dt_ultima_utc = :dt "
                "WHERE id_falha = :id_falha"
            ),
            {**params, "id_falha": aberta[0]},
        )
        return int(aberta[0])
    r = conn.execute(
        text(
            "INSERT INTO ctl_falha (cd_alvo, id_alvo, cd_etapa, ds_erro, qt_tentativas, fl_resolvida, "
            "dt_ultima_utc) VALUES (:alvo, :id, :etapa, :erro, 1, 0, :dt)"
        ),
        params,
    )
    return int(r.lastrowid)


def falhas_pendentes(conn: Connection, limite: int = 500, cd_etapa: str | None = None) -> list[Falha]:
    """Falhas não resolvidas, mais antigas primeiro (para reprocessar no ciclo)."""
    filtro = " AND cd_etapa = :etapa" if cd_etapa else ""
    rows = conn.execute(
        text(
            "SELECT id_falha, cd_alvo, id_alvo, cd_etapa, ds_erro, qt_tentativas FROM ctl_falha "
            f"WHERE fl_resolvida = 0{filtro} ORDER BY dt_ultima_utc, id_falha LIMIT :lim"
        ),
        {"lim": int(limite), "etapa": cd_etapa},
    )
    return [Falha(int(r[0]), r[1], int(r[2]), r[3], r[4], int(r[5])) for r in rows]


def resolver_falha(conn: Connection, id_falha: int, agora: datetime | None = None) -> None:
    conn.execute(
        text("UPDATE ctl_falha SET fl_resolvida = 1, dt_ultima_utc = :dt WHERE id_falha = :id"),
        {"id": id_falha, "dt": _agora(agora)},
    )
