# Contrato: CLI do motor

Um único ponto de entrada: `python -m motor <comando>`, ou o executável `motor`.

A configuração vem de variáveis de ambiente (`.env` local, que não é versionado) ou do padrão de segredos da VPS, depois. Há um único `--env {local|prod}`.

Todo comando é **idempotente**: rodar de novo não duplica dado. Todo comando também registra o que fez em `ctl_ciclo` ou `ctl_falha`.

| Comando | O que faz | Saída |
|---|---|---|
| `motor ciclo [--ate AAAA-MM-DDTHH:MMZ]` | O ciclo **horário**: mensagens novas pela marca d'água, casos com evento novo na gold, falhas pendentes → identificação → caso → sensor → regras → fechamento → Extrato | 1 linha em `ctl_ciclo` (contagens e custo). Termina com código 0, ou 2 se houve falhas parciais |
| `motor catalogo publicar <versao>` | Valida os YAML ([catalogo-perguntas.md](./catalogo-perguntas.md)) e carrega em `cat_*` | Diff da versão anterior |
| `motor catalogo validar <versao>` | Só valida: exclusividade das opções, limites do Jev, presença de "outro" | Relatório |
| `motor reprocessar --pergunta <cod> --desde <data>` | Reclassifica uma pergunta num período | Contagem de marcas alteradas, com histórico |
| `motor reprocessar --casos --desde <data>` | Refaz regras e Extrato, sem chamar a IA | Idem |
| `motor prova por-mensagem` | **Fase 1 (SC-012)**: roda os dois desenhos (por mensagem + regras × por conversa) no gabarito | Relatório por campo, com o veredito |
| `motor prova extracao --modelos a,b,c` | Bake-off do LLM de extração nas conversas sem match | Precisão, cobertura e custo por modelo |
| `motor certificar [--pergunta <cod>]` | Compara a faixa alta com o `fct_gabarito`, atualiza o status e sugere cortes | Tabela por pergunta: acurácia, cobertura, corte sugerido |
| `motor backfill --dias 30` | Últimos 30 dias, **só depois de a régua bater**. Não há backfill do histórico completo | Igual ao ciclo, em lotes |
| `motor saude` | Checa as conexões (Chatwoot read-only; em produção, via túnel; RDS, Athena, OpenRouter com ZDR) sem escrever nada | OK ou falha por dependência |

Garantias:
- Nenhum comando imprime PII ou segredo no log. Identificadores aparecem sempre como `id_*` ou hash.
- `ciclo` e `backfill` recusam rodar se `motor saude` falhar em ZDR, ou no túnel quando `--env prod` (princípio VII).
