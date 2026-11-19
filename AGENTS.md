# gex-classificacao-atendimento

Motor da Qualidade do Atendimento: pipeline batch em Python 3.12 que classifica as conversas do Chatwoot com a ficha do pedido do lake e grava no MySQL `gex_atendimento`. Comece pelo [README.md](README.md).

## Antes de mudar

- Leia a constituição em `.specify/memory/constitution.md`. Ela prevalece sobre preferência de implementação.
- Regra de negócio mora na `spec.md` da feature, em `specs/`. Desenho técnico mora no `plan.md`. Mudança de regra começa na spec, não no código.
- O fluxo é Spec Kit: `specify` → `clarify` → `plan` → `tasks` → `implement`. As skills estão em `.claude/skills/`.

## Comandos

- Instalar: `uv sync`
- Testes: `uv run pytest`
- Lint: `uv run ruff check . --extend-exclude legado`
- Segredos: `./scripts/checa_segredos.sh`
- Conexões: `uv run motor saude`

## Limites

- Nunca escreva no Chatwoot nem no lake. O Chatwoot é só leitura; o motor só escreve no `gex_atendimento`.
- Texto de conversa, e-mail, telefone e nome de cliente não vão para log, teste, fixture, documento nem commit. Em teste, use dado inventado.
- Não rode `ciclo`, `reprocessar` nem `reprocessa-002` contra a produção sem combinar: eles chamam IA paga e escrevem no banco.
- Toda chamada ao Jev passa por `motor/sensor/jev.py`, com ZDR. Não crie outro caminho para o OpenRouter.
- Fato financeiro vem do lake, nunca do texto.
- Tempo é sempre UTC no código e no banco.
- `legado/` não é versionado e não deve ser lido como referência de comportamento atual.
- Migration nova vai em `db/migrations/` com número seguinte, `-- +goose Up` e `-- +goose Down`.
- Catálogo novo nasce de um script `scripts/gera_catalogo_v*.py` e ganha `manifesto.yaml` com o que mudou.
