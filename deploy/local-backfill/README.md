# Backfill local (Gabriel + Davi, 30/09/2026)

Três cópias locais e o motor no meio, **sem latência de rede**. O processamento dos 30 dias roda na sua máquina;
o RDS de produção só é lido (catálogos) e nunca recebe escrita daqui.

| Peça | Onde | Conteúdo |
|---|---|---|
| Chatwoot | Postgres 16 em Docker (`127.0.0.1:55432`) | conversas com atividade nos últimos N dias + todas as mensagens delas (**tem PII**) |
| Lake | parquet em `~/gex-lake-local` + DuckDB (sem container) | transações, estornos, ofertas, fulfillment, produtos, hash de telefone, notas da BuyGoods (desde 2025-01) |
| Destino | MySQL 8.0 em Docker (`127.0.0.1:53306`) | `gex_atendimento` com as mesmas migrations do RDS |

## 1. Docker (uma vez)

```bash
brew install colima docker docker-compose
colima start --cpu 4 --memory 8
docker run --rm hello-world          # deve imprimir "Hello from Docker!"
```

## 2. Subir os bancos locais

```bash
cd deploy/local-backfill
docker compose up -d
docker compose ps                    # os dois com "healthy"
```

## 3. Apontar o motor para o local (`.env`)

1. Copie as DSNs de produção de hoje para `CHATWOOT_DSN_PROD` e `GEX_ATENDIMENTO_DSN_PROD` (os recortes leem delas, somente leitura).
2. Troque `CHATWOOT_DSN`, `GEX_ATENDIMENTO_DSN`, `LAKE_MODO` e `LAKE_LOCAL_DIR` pelas linhas de `.env.local.example`.

Para voltar à produção, é só desfazer o passo 2.

## 4. Preparar e recortar

```bash
uv run python scripts/prepara_destino_local.py          # migrations no MySQL local + catálogos cat_* do RDS
uv run python scripts/recorte_chatwoot.py --contar       # quanto vai ser copiado (só lê a produção)
uv run python scripts/recorte_chatwoot.py --destino "postgresql://gex:gex_local_2026@127.0.0.1:55432/chatwoot_local"
uv run python scripts/recorte_lake.py                    # já rodado em 30/09; rode de novo para atualizar
```

## 5. Rodar

```bash
uv run python -m motor saude                                          # tudo respondendo?
uv run python scripts/backfill_local.py --inicio 2026-09-29 --fim 2026-09-29   # 1 dia: teste e medição
uv run python scripts/backfill_local.py --dias 30                      # 30 dias, dia a dia
```

- **Retomável:** se cair, rode o mesmo comando de novo. A marca d'água do `ctl_ciclo` continua de onde parou.
- **Travas:** o backfill só roda com o `.env` apontando para os bancos locais (55432 e 53306).

## 6. Depois da validação

- **Levar o resultado para o RDS** é um passo à parte, combinado com o Davi (dump do MySQL local → import), fora do horário de pico.
- **Apagar os dados com PII:**
  ```bash
  cd deploy/local-backfill && docker compose down -v    # apaga os volumes (Chatwoot e destino)
  rm -rf ~/gex-lake-local                               # apaga o recorte do lake
  ```
- Mantenha o **FileVault ligado** enquanto os dados estiverem na máquina.

## Pontos de atenção

- **Paridade Athena × DuckDB conferida** (`scripts/paridade_lake_local.py`): mesmo `pedido_destino.sql` e `autor_estorno.sql` com chaves reais, resultado idêntico.
- **O telefone em claro não sai do lake.** A `cli_tel` vem só com o hash, calculado no Athena com a mesma regra.
- **O recorte do lake também deixa uma cópia** no bucket de resultados do Athena (`gex-recorte-local/`). O usuário `gabriel-claude` não tem permissão para apagar: pedir ao Davi, ou deixar o lifecycle do bucket limpar.
- **O backfill usa o relógio de agora** (silêncio de 24 h, encerramento em 48 h, janela da Ficha). O resultado é o estado **de hoje** de cada caso, que é o que se quer depois do backfill.
