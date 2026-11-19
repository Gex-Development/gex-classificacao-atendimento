# Contrato: comandos novos e alterados (CLI `python -m motor`)

Complementa `specs/001-classificacao-atendimentos/contracts/cli.md`.

| Comando | O que faz | IA? |
|---|---|---|
| `catalogo validar v3.1` / `catalogo publicar v3.1` | igual à 001, para a nova versão (gerada por `scripts/gera_catalogo_v31.py`) | não |
| `prova pergunta [--casos-por-estrato 150]` | A7 antiga × A7 nova × A13 na mesma chamada do Jev, por caso, ponderado pelos estratos; saída `legado/prova/a7_v31.json` | Jev, ~US$ 0,15 |
| `gabarito importar-rotulador [--origem legado/prova/rotulos_motivo] [--com-ia]` | rótulos do Rotulador de Motivo (exportados do artifact pelo ArtifactData) → `fct_gabarito`; IA entra como `ia:<modelo>` e não calibra | não |
| `calibrar --pergunta C1 [--meta 0.9] [--aplicar]` | acerto por faixa nos rótulos humanos e corte sugerido; com `--aplicar`, grava no YAML, republica e preenche os metadados em `cat_pergunta` (exige ≥ 50 rótulos entre 0,65 e 0,85) | não |
| `reprocessa-002 [--etapa 3\|4\|5] [--limite K]` | reprocessamento da US8 no backfill LOCAL, retomável (`ctl_reprocesso_002`); `--limite` mede o custo em K casos e projeta o total | Jev só no fechamento; LLM só nas ofertas que falharam |
| `custo --dia AAAA-MM-DD` | custo por etapa e por mil casos dos ciclos do dia (`ctl_ciclo_etapa`) | não |

Scripts: `scripts/medir_baseline_002.py` (linha de base), `scripts/relatorio_antes_depois.py` (relatório da US8),
`scripts/medir_dia_util_002.py` (dia útil do zero em `gex_atendimento_medicao`).

**Travas**: `reprocessa-002` e `backfill_local.py` só rodam com o `.env` apontando para os bancos locais (MySQL 53306,
Postgres 55432). Sem saldo (HTTP 402/403) ou ZDR: param e retomam de onde pararam.
