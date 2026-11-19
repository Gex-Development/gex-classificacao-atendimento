# Contrato: chamada ao Jev (OpenRouter Decisions API)

**Endpoint**: `POST https://openrouter.ai/api/alpha/decisions`, com `Authorization: Bearer ${OPENROUTER_API_KEY}` (vinda do Secrets Manager ou do env, nunca do código).

A API é `alpha` e pode mudar. Toda chamada passa por um único adaptador (`motor/sensor/jev.py`), e o motor só conhece o formato interno descrito em §3.

## 1. Request: mensagem-alvo (blocos A ou B)

```json
{
  "model": "typesafe/jev-1.13",
  "provider": { "zdr": true, "data_collection": "deny", "allow_fallbacks": false },
  "session_id": "caso-<id_caso>",
  "state": {
    "channel": "email | sms",
    "inbox_product": "Memocept",
    "order_summary": {                       // resumo da Ficha; ausente se não identificado
      "identified": true, "platform": "buygoods",
      "purchase_days_before_contact": 12, "items": 3,
      "amount_at_stake_usd": 157.00, "refunded_pct": 0.0, "dispute": false
    },
    "conversation": [
      { "i": 1, "from": "customer", "t": "2026-10-01T10:02Z", "text": "..." },
      { "i": 2, "from": "agent",    "t": "2026-10-01T14:40Z", "text": "..." },
      { "i": 3, "from": "customer", "t": "2026-10-01T15:05Z", "text": "...", "target": true }
    ]
  },
  "questions": {
    "A2": { "type": "noul",   "instructions": "...", "criteria": { "true": "...", "false": "..." } },
    "A3": { "type": "choice", "instructions": "...", "criteria": { "exploring": "...", "...": "..." } },
    "A4": { "type": "score",  "instructions": "...", "criteria": ["0 calm", "...", "10 furious"] }
  }
}
```

Regras do `state`:
- **Conteúdo da conversa**: vai inteira **até a mensagem-alvo, inclusive**. As mensagens posteriores **não** entram, para que a classificação de uma mensagem não mude quando chegam mensagens novas.
- **Limpeza do texto**: remove o e-mail citado (`\n>.*`) e as assinaturas, e trunca cada mensagem em 3.000 caracteres.
- **PII**: e-mail e telefone são **mascarados** (`[EMAIL]`, `[PHONE]`), e os números de pedido também (`[ORDER]`). O pedido chega ao Jev como resumo, via `order_summary`.
- **Tamanho**: se o `state` passar de cerca de 28 mil tokens, as mensagens mais antigas do caso são resumidas por posição e só as últimas 30 vão integrais. Isso é raro: o máximo medido foi de 47 mensagens.
- **Mesmo conteúdo, mesma resposta**: a chamada guarda o hash de (conteúdo da mensagem-alvo + versão da pergunta + contexto relevante). O cache usa esse hash para templates repetidos.

## 2. Request: fechamento do caso (bloco C)

É o mesmo formato, sem `target` e com a conversa inteira do caso. Com várias conversas, elas entram concatenadas e separadas por `{"from":"system","text":"--- new conversation (email|sms) ---"}`. Vai também um `case_timeline` resumido, com os lançamentos já derivados pelas regras (ofertas, estornos, sumido/voltou), para que o fechamento veja a história montada.

## 3. Response → formato interno

Resposta do Jev (medida em 29/09):

```json
{ "id": "gen-dec-…", "model": "typesafe/jev-1.13-20260917", "provider": "TypeSafe",
  "answers": {
    "A2": { "type": "noul", "noul": 0.97 },
    "A3": { "type": "choice", "choice": "asked_refund", "probabilities": {"…": 0.0}, "confidence": 0.91 },
    "A4": { "type": "score", "score": 6.2, "probabilities": {"0": 0.0}, "legend": {}, "confidence": 0.74 }
  },
  "usage": { "input_tokens": 4733, "output_tokens": 1774, "cost": 0.000198 } }
```

Formato interno, uma linha por pergunta, que vira `fct_mensagem_marca`:

| Campo interno | noul | choice | score |
|---|---|---|---|
| `ds_resposta` | `sim` se `noul ≥ 0,5`, senão `nao` | `choice` | nível mais provável |
| `vl_prob_sim` | `noul` | — | — |
| `vl_confianca` | `max(noul, 1−noul)` | `confidence` | `confidence` |
| `vl_margem` | `abs(2·noul − 1)` | p1 − p2 | p1 − p2 |
| `js_probabilidades` | `{sim: noul, nao: 1−noul}` | `probabilities` | `probabilities` |
| `cd_faixa` | ver as regras de faixa em [catalogo-perguntas.md](./catalogo-perguntas.md) | ← | ← |

- **Versão e leitura**: o `model` devolvido vai em `cd_versao_modelo`, e o `id` vai em `id_leitura`.
- **Custo**: o `usage.cost` é dividido igualmente entre as perguntas da chamada e gravado em `vl_custo_usd`.

## 4. Erros

| Situação | Ação |
|---|---|
| 429 / 502 / 503 | Backoff de 2 s × n, até 4 tentativas. Depois, `ctl_falha`, e o próximo ciclo reprocessa |
| 400 (schema) | `ctl_falha` sem retry, e alerta. Indica erro de catálogo |
| Erro de ZDR ou nenhum provider elegível | **Para o ciclo** e alerta. Nunca cai para um provider sem ZDR |
| Pergunta ausente na resposta | A marca fica `indefinido` com `js_probabilidades = null`, e a falha é registrada |

## 5. Concorrência

Começa com 8 workers e reduz para 4 ao primeiro 429 persistente. O limite da TypeSafe (1.200 requisições por minuto) está longe do volume diário (cerca de 10 mil chamadas).
