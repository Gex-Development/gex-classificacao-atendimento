"""Espelho mínimo do Chatwoot no `gex_atendimento` (T027 agentes; T045 conversas/mensagens/contatos).

Nunca grava texto de mensagem nem e-mail/telefone de cliente (constituição VII).
"""

from __future__ import annotations

import re

from motor.config import config
from motor.fontes import chatwoot
from motor.persistencia.db import engine
from motor.persistencia.repositorio import upsert

TIMES = {"RET", "SAC", "SMS", "BKO", "48H", "LD"}
_SUFIXO = re.compile(r"\s*-\s*([A-Za-z0-9]{2,4})\s*$")


def separar_time(nome: str) -> tuple[str, str | None]:
    """"Maria Moura - BKO" → ("Maria Moura", "BKO"). Sufixo fora da lista de times → None."""
    nome = (nome or "").strip()
    m = _SUFIXO.search(nome)
    if not m:
        return re.sub(r"\s+", " ", nome), None
    time = m.group(1).upper()
    return re.sub(r"\s+", " ", nome[: m.start()]).strip(), (time if time in TIMES else None)


def linhas_agentes(usuarios: list[dict]) -> list[dict]:
    nao_humanos = set(config().agentes_nao_humanos)
    out = []
    for u in usuarios:
        nome, time = separar_time(u["name"])
        out.append({"id_agente": u["id"], "nm_agente": nome, "ds_email": (u.get("email") or "").lower() or None,
                    "cd_time": time, "fl_humano": u["id"] not in nao_humanos})
    return out


def carregar_agentes() -> int:
    with chatwoot.conexao() as cn:
        linhas = linhas_agentes(chatwoot.agentes(cn))
    with engine().begin() as conn:
        upsert(conn, "dim_agente", ["id_agente"], linhas)
    return len(linhas)


# ---------------------------------------------------------------- US1 (T044): conversas e mensagens
def hs_conteudo(texto: str) -> str:
    """Impressão digital do texto normalizado (cache de respostas prontas). Não é reversível."""
    import hashlib

    t = re.sub(r"\s+", " ", (texto or "").strip().lower())
    return hashlib.sha256(t.encode()).hexdigest()


def linhas_conversas(conversas: dict[int, dict]) -> list[dict]:
    import json

    return [{"id_conversa": c["id"], "nr_display": c.get("display_id"), "id_contato": c["contact_id"], "id_caixa": c["inbox_id"], "nm_caixa": c["nm_caixa"],
             "cd_canal": c["cd_canal"], "dt_criacao_utc": _dt(c["dt_criacao_utc"]), "cd_status": c["cd_status"],
             "fl_caso_real": c["fl_caso_real"], "ds_etiquetas": json.dumps(c["etiquetas"], ensure_ascii=False),
             "dt_atualizacao_utc": _dt(c["dt_atualizacao_utc"])} for c in conversas.values()]


def linhas_mensagens(historico: dict[int, list]) -> list[dict]:
    out = []
    for msgs in historico.values():
        for ordem, m in enumerate(msgs, 1):
            out.append({"id_mensagem": m.id, "id_conversa": m.id_conversa, "cd_autor": m.autor, "id_agente": m.id_agente,
                        "dt_envio_utc": _dt(m.dt_utc), "nr_ordem": ordem, "hs_conteudo": hs_conteudo(m.texto),
                        "qt_caracteres": len(m.texto or "")})
    return out


def linhas_ponte_agentes(historico: dict[int, list]) -> list[dict]:
    agg: dict[tuple[int, int], dict] = {}
    for msgs in historico.values():
        for m in msgs:
            if m.autor != "agente" or m.id_agente is None:
                continue
            k = (m.id_conversa, m.id_agente)
            a = agg.setdefault(k, {"id_conversa": k[0], "id_agente": k[1], "qt_mensagens": 0,
                                   "dt_primeira_msg_utc": _dt(m.dt_utc), "dt_ultima_msg_utc": _dt(m.dt_utc)})
            a["qt_mensagens"] += 1
            a["dt_ultima_msg_utc"] = _dt(m.dt_utc)
    return list(agg.values())


def _dt(iso: str | None):
    from datetime import datetime

    return datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ") if iso else None


def gravar_espelho(conn, conversas: dict[int, dict], historico: dict[int, list]) -> None:
    upsert(conn, "dim_conversa", ["id_conversa"], linhas_conversas(conversas))
    upsert(conn, "dim_mensagem", ["id_mensagem"], linhas_mensagens(historico))
    upsert(conn, "ponte_conversa_agente", ["id_conversa", "id_agente"], linhas_ponte_agentes(historico))


def linhas_contatos(contatos: dict[int, dict]) -> list[dict]:
    """Só hashes: e-mail → id_cliente, telefone → hs_telefone10. O e-mail/telefone em claro nunca sai daqui."""
    from motor.identificacao.normaliza import hs_telefone10, id_cliente

    return [{"id_contato": k, "id_cliente": id_cliente(v.get("email")), "hs_telefone10": hs_telefone10(v.get("telefone")),
             "fl_tem_email": bool((v.get("email") or "").strip()), "fl_tem_telefone": bool((v.get("telefone") or "").strip())}
            for k, v in contatos.items()]


def gravar_contatos(conn, contatos: dict[int, dict]) -> None:
    upsert(conn, "dim_contato", ["id_contato"], linhas_contatos(contatos))
