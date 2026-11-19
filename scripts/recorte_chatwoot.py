"""Recorte do Chatwoot de PRODUÇÃO para o Postgres local do backfill (deploy/local-backfill). SOMENTE LEITURA na origem.

Copia só as tabelas e colunas que o motor lê (motor/fontes/chatwoot.py e espelho.py):
  conversations da conta 1 (sem as caixas excluídas) com alguma mensagem nos últimos N dias (--dias, padrão 30)
  + TODAS as mensagens dessas conversas (o sensor lê a conversa inteira como contexto)
  + contacts, inboxes, users/account_users, taggings/tags referenciados.
Streaming com COPY (SELECT ...) TO STDOUT → COPY ... FROM STDIN. CONTÉM PII (texto, e-mail, telefone): os dados
ficam só no volume Docker local; FileVault ligado e `docker compose down -v` depois da validação (README).

Origem: CHATWOOT_DSN_PROD (ou CHATWOOT_DSN se ainda apontar para produção). Destino: --destino (DSN do Postgres local).
Uso:
  uv run python scripts/recorte_chatwoot.py --contar            # só conta o que seria copiado (não escreve nada)
  uv run python scripts/recorte_chatwoot.py --destino postgresql://gex:...@127.0.0.1:55432/chatwoot_local
"""

from __future__ import annotations

import argparse
import time

import psycopg
from psycopg.types.json import Jsonb

from motor.config import config

# tabela → colunas lidas pelo motor (o resto do schema do Chatwoot não vem)
COLUNAS: dict[str, list[str]] = {
    "inboxes": ["id", "account_id", "name", "channel_type"],
    "conversations": ["id", "account_id", "inbox_id", "display_id", "status", "contact_id", "created_at", "updated_at",
                      "custom_attributes"],
    "messages": ["id", "account_id", "conversation_id", "message_type", "sender_type", "sender_id", "created_at",
                 "content", "private"],
    "contacts": ["id", "email", "phone_number"],
    "users": ["id", "name", "email"],
    "account_users": ["id", "user_id", "account_id"],
    "tags": ["id", "name"],
    "taggings": ["id", "tag_id", "taggable_type", "taggable_id"],
}


def _selecoes(dias: int) -> dict[str, str]:
    c = config()
    excl = ", ".join("'" + x.replace("'", "''") + "'" for x in c.caixas_excluidas)
    conv = f"""SELECT c.id FROM conversations c JOIN inboxes i ON i.id = c.inbox_id
               WHERE c.account_id = {c.chatwoot_account_id} AND i.name NOT IN ({excl})
                 AND EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id = c.id
                             AND m.created_at >= now() - interval '{int(dias)} days')"""
    cols = lambda t, a="": ", ".join(f"{a}{x}" for x in COLUNAS[t])  # noqa: E731
    return {
        "inboxes": f"SELECT {cols('inboxes')} FROM inboxes WHERE account_id = {c.chatwoot_account_id}",
        "conversations": f"SELECT {cols('conversations')} FROM conversations WHERE id IN ({conv})",
        # só o que o motor lê: mensagem real (cliente/agente) e pública — sem nota interna nem atividade
        "messages": f"SELECT {cols('messages')} FROM messages WHERE conversation_id IN ({conv}) AND message_type IN (0,1) AND private = false",
        "contacts": f"SELECT {cols('contacts')} FROM contacts WHERE id IN (SELECT contact_id FROM conversations WHERE id IN ({conv}))",
        "users": f"SELECT {cols('users', 'u.')} FROM users u WHERE u.id IN (SELECT user_id FROM account_users WHERE account_id = {c.chatwoot_account_id})",
        "account_users": f"SELECT {cols('account_users')} FROM account_users WHERE account_id = {c.chatwoot_account_id}",
        "tags": "SELECT id, name FROM tags",
        "taggings": f"SELECT {cols('taggings')} FROM taggings WHERE taggable_type = 'Conversation' AND taggable_id IN ({conv})",
    }


def _ddl(origem: psycopg.Connection, tabela: str) -> str:
    """CREATE TABLE local com os tipos da produção (só as colunas copiadas) + chave primária em id."""
    rows = origem.execute(
        """SELECT column_name, data_type, udt_name, character_maximum_length FROM information_schema.columns
           WHERE table_schema = 'public' AND table_name = %s""", (tabela,)).fetchall()
    tipo = {r[0]: (r[1] if r[1] not in ("USER-DEFINED", "ARRAY") else "text") for r in rows}
    cols = ", ".join(f'"{c}" {tipo[c]}' for c in COLUNAS[tabela])
    return f'DROP TABLE IF EXISTS "{tabela}"; CREATE TABLE "{tabela}" ({cols}, PRIMARY KEY (id))'


def _dsn_origem() -> str:
    c = config()
    return (c.chatwoot_dsn_prod or c.chatwoot_dsn).get_secret_value()


def contar(dias: int) -> None:
    with psycopg.connect(_dsn_origem(), connect_timeout=20) as o:
        o.read_only = True
        for t, sql in _selecoes(dias).items():
            n = o.execute(f"SELECT count(*) FROM ({sql}) x").fetchone()[0]
            print(f"{t}: {n:,}", flush=True)


def copiar(dias: int, destino: str) -> None:
    if "55432" not in destino and "127.0.0.1" not in destino and "localhost" not in destino:
        raise SystemExit("destino não parece o Postgres LOCAL (porta 55432) — por segurança, nada foi copiado")
    if "55432" in _dsn_origem():
        raise SystemExit("a ORIGEM aponta para o Postgres local: defina CHATWOOT_DSN_PROD com o Chatwoot de produção")
    with psycopg.connect(_dsn_origem(), connect_timeout=20) as o, psycopg.connect(destino) as d:
        o.read_only = True
        for t, sql in _selecoes(dias).items():
            t0 = time.monotonic()
            d.execute(_ddl(o, t))
            n = 0
            with o.cursor().copy(f"COPY ({sql}) TO STDOUT") as src, d.cursor().copy(
                    f'COPY "{t}" ({", ".join(COLUNAS[t])}) FROM STDIN') as dst:
                for bloco in src:
                    dst.write(bloco)
                    n += bytes(bloco).count(b"\n")
            d.commit()
            print(f"{t}: {n:,} linhas em {time.monotonic() - t0:.0f}s", flush=True)
        # índices que o motor usa nas consultas
        for sql in ("CREATE INDEX ON messages (conversation_id, created_at)", "CREATE INDEX ON messages (account_id, id)",
                    "CREATE INDEX ON messages (account_id, created_at)", "CREATE INDEX ON conversations (contact_id)",
                    "CREATE INDEX ON taggings (taggable_type, taggable_id)"):
            d.execute(sql)
        d.commit()


def atributos(destino: str) -> None:
    """Só os campos da conversa (`custom_attributes`, C16) das conversas que JÁ estão na cópia local, sem trazer
    mensagens novas (a base do backfill não muda). Lê a produção em modo só leitura."""
    if "55432" not in destino and "127.0.0.1" not in destino and "localhost" not in destino:
        raise SystemExit("destino não parece o Postgres LOCAL (porta 55432) — por segurança, nada foi copiado")
    with psycopg.connect(_dsn_origem(), connect_timeout=20) as o, psycopg.connect(destino) as d:
        o.read_only = True
        ids = [r[0] for r in d.execute("SELECT id FROM conversations").fetchall()]
        d.execute("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS custom_attributes jsonb")
        n = 0
        for i in range(0, len(ids), 5000):
            rows = o.execute("SELECT id, custom_attributes FROM conversations WHERE id = ANY(%s)", (ids[i:i + 5000],)).fetchall()
            with d.cursor() as cur:
                cur.executemany("UPDATE conversations SET custom_attributes = %s WHERE id = %s",
                                [(Jsonb(ca or {}), cid) for cid, ca in rows])
            n += len(rows)
        d.commit()
        print(f"conversations.custom_attributes: {n:,} conversas", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int, default=30)
    ap.add_argument("--contar", action="store_true")
    ap.add_argument("--atributos", action="store_true", help="só os campos da conversa (custom_attributes), C16")
    ap.add_argument("--destino")
    a = ap.parse_args()
    if a.atributos and a.destino:
        atributos(a.destino)
    elif a.contar or not a.destino:
        contar(a.dias)
    else:
        copiar(a.dias, a.destino)


if __name__ == "__main__":
    main()
