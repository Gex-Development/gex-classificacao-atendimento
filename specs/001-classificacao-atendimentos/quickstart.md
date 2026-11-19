# Quickstart: validar o motor de ponta a ponta

Este é um guia de **validação**: como provar que cada parte funciona. A implementação fica nas tarefas (`tasks.md`). Os comandos estão em [contracts/cli.md](./contracts/cli.md).

## Pré-requisitos

| Item | Como conferir |
|---|---|
| Python 3.12 e `uv` | `python3.12 --version` |
| `.env` local (não versionado) com as variáveis `CHATWOOT_DSN` (usuário read-only), `GEX_ATENDIMENTO_DSN`, `AWS_PROFILE`, `OPENROUTER_API_KEY` (**rotacionada**) | `motor saude` |
| Database `gex_atendimento` criado pelo Davi | `goose -dir db/migrations mysql "$GEX_ATENDIMENTO_DSN" status` |
| ZDR ligado na conta do OpenRouter | `motor saude` → `openrouter: ok (zdr)` |
| Gabarito exportado do Rotulador para `fct_gabarito` | `SELECT count(*) FROM fct_gabarito` ≥ 30 |

## Cenário 1: a prova por mensagem (fase 1, SC-012)

```bash
motor catalogo validar v1
motor prova por-mensagem
```

**Esperado**: um relatório com uma linha por campo e o veredito.
- **Passa** se, em tentou reter, rodadas, 1ª oferta e aceite, a leitura por mensagem + regras empata ou supera a leitura por conversa, e nenhum outro campo piora mais de 3 pontos.
- **Se não passar**, os campos que pioraram voltam a ser lidos por conversa, e isso é registrado em `research.md` antes de seguir.

## Cenário 2: extração de identificadores

```bash
motor prova extracao --modelos gemini-2.5-flash,gpt-4.1-mini,claude-haiku-4.5
```

**Esperado**:
- o modelo escolhido mantém cobertura ≥ 79% dos casos na amostra de 300 (SC-002).

## Cenário 3: um ciclo num dia fechado

```bash
motor ciclo --ate 2026-09-16T23:59Z
```

**Esperado**, conferindo nas views:
- `ctl_ciclo` com status `ok` e custo abaixo de US$ 2 por mil casos (SC-008);
- 100% das mensagens reais do dia com marca em `vw_mensagem_marca` (SC-001);
- 100% dos casos com Extrato em `vw_caso`;
- nenhum caso sem `cd_faixa_min`;
- **rodar de novo** o mesmo comando: 0 linhas novas em `hist_*` (idempotência).

## Cenário 4: o dinheiro vem do banco

Nos casos do gabarito com pedido identificado, comparar `fct_ficha_pedido` e `fct_caso_extrato` com a correção humana em já feito antes de atender, perdido na espera, desfecho financeiro, restocking × parcial e disputa.

**Esperado**: zero divergência sem explicação (SC-003). Os testes sem rotular em `vw_qualidade_dado` também têm que bater:
- ofertado × executado;
- restocking = 80%;
- concedeu total = 100%.

## Cenário 5: reavaliação e histórico

1. Pegar um caso classificado, simular uma mensagem nova (fixture) e rodar o `ciclo`.
2. **Esperado**: só a mensagem nova ganha marcas, o Extrato é refeito, e `hist_caso_extrato` ganha linha **só se** algum campo mudou.
3. Simular só uma troca de etiqueta para `spam`.
4. **Esperado**: muda o `fl_caso_real` e nenhuma leitura é refeita.

## Cenário 6: PII e segurança (gate)

```bash
pytest tests/contrato/test_sem_pii.py
```

**Esperado**:
- nenhuma coluna do `gex_atendimento` nem da `met_pedido_destino` contém e-mail, telefone ou texto de mensagem (varredura por regex numa amostra);
- nenhum segredo no repositório (`gitleaks detect`);
- todo request ao Jev leva `provider.zdr = true` (teste do adaptador).

## Cenário 7: certificação e canário

```bash
motor certificar
```

**Esperado**: uma tabela por pergunta com acurácia na faixa alta, cobertura e corte sugerido.
- Perguntas acima da meta passam a `certificada`.
- O dashboard só perde o aviso "em certificação" depois de 4 semanas de canário dentro das metas (SC-011).
