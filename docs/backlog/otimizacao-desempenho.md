# Backlog: otimização de desempenho do motor (vira a spec 002)

**Status**: anotado em 29/09/2026 a pedido do Gabriel, depois do primeiro processamento real. Será trabalhado como **spec própria**, via `/speckit-specify`.

## O que aconteceu em 29/09

- **Tempo de relógio:** cerca de 3 h para processar 765 casos, com 5.195 mensagens do histórico das conversas movimentadas à tarde.
- **A maior parte desse tempo não foi processamento.** Foram **6 ciclos que falharam ou foram reiniciados**, por quatro motivos:
  - array do Athena acima de 254 itens;
  - conexão caindo com transação aberta;
  - conexões mortas sem tempo limite;
  - gravação linha a linha.
- **Cada falha jogava fora o trabalho em memória.**

## Tempos medidos por etapa (depois das correções)

| Etapa | Volume | Tempo | Gargalo |
|---|---|---|---|
| Ficha: Athena + LLM + Jev (paralelo 16) | ~300 casos | ~2 min | Athena (~7 s por consulta) |
| Ficha: gravação (paralelo 4) | ~300 casos | ~4 min | **RDS**: várias idas e voltas por caso |
| Marcas (Jev, paralelo 24, gravação em lote) | ~4.400 msgs | ~3 min com o RDS saudável; 40/min com o RDS saturado | **RDS** na gravação; o Jev chegou a ~1.800 msgs/min |
| Valor da oferta (LLM, paralelo 16) | ~1.100 ofertas | ~1–2 min | LLM |
| Fechamento (Jev, paralelo 16) | ~336 casos | **16 s** | — |
| Extrato (paralelo 4) | 730 casos | 7,6 min (0,64 s/caso); sequencial seria 2,4 s/caso | **RDS**: ~10 idas e voltas por caso, a ~150 ms cada (Brasil → us-east-1) |

**Conclusão**: o Jev e os LLMs são rápidos. **O tempo está no banco**, por três causas:
1. a latência Brasil → EUA;
2. o RDS compartilhado e saturado (ver `docs/achados-dados/2026-09-29-diagnostico-rds.md`);
3. o número de idas e voltas por caso.

## Ideias para a spec 002 (a medir antes de escolher)

1. **Rodar perto do banco**: VPS ou container na us-east-1. A ida e volta cai de ~150 ms para ~1 ms. Provavelmente é o maior ganho sozinho.
2. **Extrato em lote**:
   - ler as marcas, fichas e lançamentos de **todos os casos do ciclo** em 3 consultas, e não 10 por caso;
   - calcular em memória;
   - gravar tudo em lotes: upsert do extrato, delete e insert dos lançamentos por lista de casos.
3. **Pular o que não mudou**: a ficha só regrava quando o `hs` do resultado muda (hoje ela regrava ~300 fichas por ciclo); o Extrato só é refeito quando uma marca, a ficha ou o fechamento mudou.
4. **Robustez de conexão**: keepalive TCP, `pool_recycle` curto e nova tentativa em 2006/2013 (conexão perdida). Uma conexão morta nunca pode travar o ciclo.
5. **Checkpoint por etapa**: cada etapa grava o que terminou, e um ciclo reiniciado não refaz o que já foi feito.
6. **Instância própria** (ou banco próprio fora do RDS compartilhado) para o `gex_atendimento`, ou uma réplica de leitura para os dashboards do RDS atual.
7. **Backfill em blocos** (por dia), com as mesmas otimizações e limite de custo.

**Meta sugerida para a spec 002** (a validar):
- ciclo horário (~400 mensagens) em menos de 2 minutos;
- backfill de 30 dias em menos de 2 horas;
- nenhuma conexão morta travando o ciclo.

## Custo (medido no backfill local, 30/09)

- **Dia normal (~4 mil mensagens): ~US$ 2,5.** Produção: ~US$ 75 por mês. Os primeiros dias do backfill custam mais porque carregam o histórico inteiro das conversas.
- **Onde vai o custo** (5 dias, US$ 24,35):

| Etapa | Custo | Volume |
|---|---|---|
| Jev por mensagem | US$ 11,64 | 58 mil mensagens, 609 mil respostas (~US$ 0,0002 por mensagem) |
| Valor da oferta (LLM) | US$ 4,74 | 11,2 mil mensagens com oferta |
| Fechamento com Ficha e histórico + identificação | ~US$ 8 | 7,5 mil casos |

**Cortes propostos (para a spec 002, sem mexer no meio do backfill):**
1. **Valor da oferta:** extrair só quando a oferta **muda** (a repetição vira reforço) e usar um modelo mais barato. Deve cortar ~70% desse item.
2. **Fechamento:** mandar o histórico de compras mais compacto e refechar só os casos que mudaram.
3. **Perguntas por mensagem que não alimentam indicador** (ex.: A4 irritação, A8 abertura): passar para o fechamento ou rodar sob demanda.

**Meta de custo:** ~US$ 1,3 a 1,6 por dia.

**Robustez (já corrigido em 30/09):**
- HTTP 402 (sem saldo) agora **para o ciclo**, como o ZDR. Antes marcava falha por item e o backfill deu dias como "ok" sem as marcas.
- Nova tentativa para os 5xx de borda (520, 522, 524).

## 01/10 — Achado na medição da spec 002: a Ficha repete leituras a cada ciclo

Na medição do dia útil com ciclos de ~250 mensagens (≈ uma hora), a etapa **Ficha** custou ~US$ 0,066 por ciclo
(US$ 1,13 em 17 ciclos), cerca de **US$ 1,6 por dia** no ritmo de hora em hora: sozinha, perto da meta inteira de US$ 2
por mil casos. Causa, no código (`motor/identificacao/etapa.py`):
- `perguntar_vinculo` (Jev, "esta conversa trata deste pedido?", com a conversa inteira) roda de novo para todo caso
  tocado e cada grupo de pedido candidato, em todo ciclo;
- `extrair_candidatos` (LLM de identificadores) roda de novo para casos ainda sem chave, em todo ciclo.

É o mesmo padrão que o fechamento tinha antes da 002. Proposta (fora do escopo da 002; decidir com o Gabriel):
guardar a resposta do vínculo por caso × grupo e só perguntar de novo quando chegar mensagem do cliente com conteúdo
(mesma regra do FR-019/020); idem para a extração de identificadores.
