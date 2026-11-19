# Banco `gex_atendimento` (MySQL 8, goose)

Migrations em `db/migrations/`, no formato SQL do [goose](https://github.com/pressly/goose)
(`-- +goose Up` / `-- +goose Down`). Modelo: `specs/001-classificacao-atendimentos/data-model.md` §2.

## Instalar

```bash
brew install goose
```

## DSN

O `.env` tem `GEX_ATENDIMENTO_DSN` no formato SQLAlchemy
(`mysql+pymysql://user:senha@host:3306/gex_atendimento?charset=utf8mb4`, senha URL-encoded).
O goose usa o driver go-mysql, que espera outro formato:

```
user:senha@tcp(host:3306)/gex_atendimento?parseTime=true&multiStatements=true
```

`multiStatements=true` é obrigatório: cada migration tem vários `CREATE TABLE`/`INSERT`.
A senha vai **decodificada** (sem `%xx`). Para montar sem digitar a senha:

```bash
set -a; source .env; set +a
export GOOSE_DSN=$(python3 -c '
import os, urllib.parse as u
p = u.urlparse(os.environ["GEX_ATENDIMENTO_DSN"])
print(f"{u.unquote(p.username)}:{u.unquote(p.password)}@tcp({p.hostname}:{p.port or 3306}){p.path}?parseTime=true&multiStatements=true")')
```

## Rodar

```bash
goose -dir db/migrations mysql "$GOOSE_DSN" up        # aplica tudo
goose -dir db/migrations mysql "$GOOSE_DSN" status    # o que está aplicado
goose -dir db/migrations mysql "$GOOSE_DSN" down      # desfaz a última
```

Nunca imprima o DSN (tem a senha).

## Convenções

- `ENGINE=InnoDB`, `utf8mb4_unicode_ci`; timestamps `DATETIME(3)` em UTC (`*_utc`).
- Dinheiro `DECIMAL(12,2)`; custo de LLM `DECIMAL(12,6)`; percentuais `DECIMAL(6,4)`; probabilidades `DECIMAL(6,5)`.
- Enumerações com `CHECK`. Nenhuma coluna guarda e-mail, telefone ou texto de mensagem de cliente (constituição VII).
- `hist_*` só recebe INSERT.
