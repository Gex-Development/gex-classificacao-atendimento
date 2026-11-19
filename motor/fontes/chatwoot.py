"""Leitura do Chatwoot (Postgres, usuário READ-ONLY) — T024.

Regras (constituição e research):
- só `account_id = 1`, sem a caixa "Atendimento | Brasil";
- mensagem real = `message_type IN (0,1) AND private = false`; atividade (2) só como sinal de estado;
- tempo sempre calculado e devolvido em UTC pelo SQL (`to_char` evita o deslocamento de timezone do driver);
- `[[:space:]]+` e nunca `E'\\s+'` (o segundo já apagou todos os "s" do texto no legado);
- o texto é lido só em memória; nada daqui é persistido em claro.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass

import psycopg
from psycopg.rows import dict_row

from motor.config import config

STATUS = {0: "open", 1: "resolved", 2: "pending", 3: "snoozed"}
CANAL = {"Channel::Email": "email", "Channel::TwilioSms": "sms", "Channel::Sms": "sms", "Channel::Whatsapp": "whatsapp",
         "Channel::WebWidget": "widget", "Channel::Api": "api"}
ETIQUETAS_LIXO = ("spam", "duplicado", "redirecionamento-clickbank", "automacao-clickbank")
_UTC = "to_char({c} AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"')"


@dataclass(frozen=True)
class MensagemCW:
    id: int
    id_conversa: int
    autor: str  # "cliente" | "agente"
    id_agente: int | None
    dt_utc: str
    texto: str


@contextmanager
def conexao() -> Iterator[psycopg.Connection]:
    with psycopg.connect(config().chatwoot_dsn.get_secret_value(), connect_timeout=20, row_factory=dict_row) as cn:
        cn.read_only = True
        yield cn


def _filtro_escopo() -> tuple[str, list]:
    c = config()
    return ("c.account_id = %s AND i.name <> ALL(%s)", [c.chatwoot_account_id, list(c.caixas_excluidas)])


def _msg(r: dict) -> MensagemCW:
    autor = "cliente" if r["message_type"] == 0 else "agente"
    return MensagemCW(r["id"], r["conversation_id"], autor,
                      r["sender_id"] if autor == "agente" and r["sender_type"] == "User" else None,
                      r["dt_utc"], r["texto"] or "")


def max_id_mensagem(cn: psycopg.Connection) -> int:
    return cn.execute("SELECT coalesce(max(id),0) AS m FROM messages WHERE account_id = %s",
                      (config().chatwoot_account_id,)).fetchone()["m"]


def primeiro_id_desde(cn: psycopg.Connection, desde_utc: str) -> int:
    """Maior message.id ANTES de `desde_utc` — ponto de partida quando ainda não há ciclo anterior."""
    r = cn.execute("SELECT coalesce(max(id),0) AS m FROM messages WHERE account_id = %s AND created_at < %s::timestamp",
                   (config().chatwoot_account_id, desde_utc.replace("Z", ""))).fetchone()
    return r["m"]


def novas_mensagens(cn: psycopg.Connection, desde_id: int, ate_id: int | None = None,
                    limite: int = 5000) -> list[MensagemCW]:
    """Mensagens reais com id > desde_id (marca d'água), em ordem de id."""
    filtro, params = _filtro_escopo()
    sql = f"""
      SELECT m.id, m.conversation_id, m.message_type, m.sender_type, m.sender_id,
             {_UTC.format(c='m.created_at')} AS dt_utc,
             regexp_replace(coalesce(m.content,''), '[[:space:]]+$', '') AS texto
      FROM messages m
      JOIN conversations c ON c.id = m.conversation_id
      JOIN inboxes i ON i.id = c.inbox_id
      WHERE {filtro} AND m.account_id = c.account_id
        AND m.id > %s {"AND m.id <= %s" if ate_id else ""}
        AND m.message_type IN (0,1) AND m.private = false
      ORDER BY m.id LIMIT %s"""
    p = [*params, desde_id] + ([ate_id] if ate_id else []) + [limite]
    return [_msg(r) for r in cn.execute(sql, p).fetchall()]


def mensagens_das_conversas(cn: psycopg.Connection, ids: Sequence[int]) -> dict[int, list[MensagemCW]]:
    """Todas as mensagens reais das conversas (contexto do sensor), em ordem cronológica."""
    if not ids:
        return {}
    sql = f"""
      SELECT m.id, m.conversation_id, m.message_type, m.sender_type, m.sender_id,
             {_UTC.format(c='m.created_at')} AS dt_utc, coalesce(m.content,'') AS texto
      FROM messages m
      WHERE m.conversation_id = ANY(%s) AND m.message_type IN (0,1) AND m.private = false
      ORDER BY m.conversation_id, m.created_at, m.id"""
    out: dict[int, list[MensagemCW]] = {}
    for r in cn.execute(sql, (list(ids),)).fetchall():
        out.setdefault(r["conversation_id"], []).append(_msg(r))
    return out


def conversas(cn: psycopg.Connection, ids: Sequence[int]) -> dict[int, dict]:
    if not ids:
        return {}
    sql = f"""
      SELECT c.id, c.display_id, c.inbox_id, i.name AS nm_caixa, i.channel_type, c.status, c.contact_id,
             c.custom_attributes,
             {_UTC.format(c='c.created_at')} AS dt_criacao_utc,
             {_UTC.format(c='c.updated_at')} AS dt_atualizacao_utc,
             coalesce((SELECT array_agg(t.name ORDER BY t.name) FROM taggings tg JOIN tags t ON t.id = tg.tag_id
                       WHERE tg.taggable_type = 'Conversation' AND tg.taggable_id = c.id), '{{}}') AS etiquetas
      FROM conversations c JOIN inboxes i ON i.id = c.inbox_id
      WHERE c.id = ANY(%s)"""
    out = {}
    for r in cn.execute(sql, (list(ids),)).fetchall():
        canal = CANAL.get(r.pop("channel_type"), "api")
        if canal == "api" and "sms" in (r["nm_caixa"] or "").lower():
            canal = "sms"  # "[GEX] SMS Support" é SMS entregue via integração API
        r["cd_canal"] = canal
        r["cd_status"] = STATUS.get(r.pop("status"), "open")
        r["etiquetas"] = list(r["etiquetas"] or [])
        r["fl_caso_real"] = not any(e in ETIQUETAS_LIXO for e in r["etiquetas"])
        # campos da conversa (C16, 01/10): nº do pedido e e-mail do cliente — SÓ em memória (o e-mail vira hash na Ficha)
        ca = r.pop("custom_attributes", None) or {}
        r["atributos"] = {"order_number": ca.get("order_number"), "customer_email": ca.get("customer_email")}
        out[r["id"]] = r
    return out


def contatos(cn: psycopg.Connection, ids: Sequence[int]) -> dict[int, dict]:
    """E-mail e telefone do cadastro — SÓ em memória, para gerar hashes. Nunca persistir."""
    if not ids:
        return {}
    rows = cn.execute("SELECT id, email, phone_number FROM contacts WHERE id = ANY(%s)", (list(ids),)).fetchall()
    return {r["id"]: {"email": r["email"], "telefone": r["phone_number"]} for r in rows}


def agentes(cn: psycopg.Connection) -> list[dict]:
    sql = """SELECT u.id, u.name, u.email FROM users u
             JOIN account_users au ON au.user_id = u.id AND au.account_id = %s"""
    return cn.execute(sql, (config().chatwoot_account_id,)).fetchall()


def conversas_com_etiqueta_alterada(cn: psycopg.Connection, desde_utc: str) -> list[int]:
    """Conversas atualizadas desde `desde_utc` (troca de etiqueta/status) — só recalcula fl_caso_real."""
    filtro, params = _filtro_escopo()
    sql = f"""SELECT c.id FROM conversations c JOIN inboxes i ON i.id = c.inbox_id
              WHERE {filtro} AND c.updated_at > %s::timestamp"""
    return [r["id"] for r in cn.execute(sql, [*params, desde_utc.replace("Z", "")]).fetchall()]
