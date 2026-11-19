# Plano de correção depois do backfill de 30 dias (01/10/2026)

Base: o diagnóstico em `docs/diagnostico/2026-10-01-backfill-30-dias.html` e a revisão do Gabriel (01/10). "Baixa confiança" aqui quer dizer **menos de 80% dos casos com confiança alta**.

## P1: bloqueia o dashboard

| # | Item | Causa | Correção | Custo |
|---|---|---|---|---|
| 1 | **Confiança por indicador** | O caso guarda um selo único, a **pior** faixa entre todas as marcas usadas (não é média). Basta uma marca indefinida em qualquer mensagem para o caso inteiro virar "indefinido" (76%). | Gravar a confiança de cada indicador no Extrato, calculada a partir das marcas do lado certo (ex.: "pediu reembolso" = a mensagem do cliente com maior probabilidade). Recalcular das marcas já gravadas. | sem IA |
| 2 | **Confiança do motivo, do submotivo e das perguntas do fechamento (C3, C4, C5, C13)** | O fechamento calcula a faixa e ela é descartada depois de entrar no selo único. | Gravar a faixa de cada pergunta do fechamento e refazer só o fechamento dos casos (depois do item 9, que barateia). | ~US$ 15, ou menos depois do item 9 |
| 3 | **Irritação do cliente** | O Jev responde a A4 em toda mensagem do cliente (70 mil respostas gravadas), mas a regra que leva o valor ao caso (`vl_irritacao_entrada`/`saida`) nunca foi escrita. As colunas estão vazias nos 17 mil casos. | Entrada = 1ª mensagem do cliente; saída = última. Valor = média ponderada das probabilidades na escala 0–4; confiança = concentração da distribuição. Obs.: a spec fala em 0–10 e o catálogo usa 0–4; alinhar a spec. | sem IA |
| 4 | **Aceite "não cumprido" (727 casos)** | **Não é atraso do lake**: casos antes de 22/09 têm 41% de não cumpridos, e os de depois, 38%. Dos 727: 407 tiveram estorno parcial que não bateu com o valor ofertado (±10%/±US$ 5), 169 nenhum estorno, 60 acabaram em reembolso total, 58 em disputa, 33 em restocking. A regra de comparação está apertada (provável: % aplicado ao grupo inteiro, com upsell, quando a oferta foi sobre um item; ou valor com e sem imposto). | Confirmar quando houver estorno parcial depois do aceite; divergência de valor vira um alerta separado ("valor diferente do combinado"); "não cumprido" só sem nenhum estorno depois de 72 h. Conferir 20 casos. | sem IA |

## P2: qualidade das perguntas

| # | Item | Causa | Correção |
|---|---|---|---|
| 5 | **Não reconhece a compra (A7): 81% alta** | A pergunta junta duas coisas: "não reconhece a compra" e "suspeita de fraude". Desde a v3 isso está separado: motivo Compra não reconhecida e pergunta A13 "acusou golpe". | Reescrever a A7 só como "não reconhece ou não autorizou a compra" e testar no Jev antes de publicar. |
| 6 | **Valor ofertado: 782 de 24.815 (3%) sem valor** | O LLM devolveu resposta fora do formato (JSON inválido). | Uma nova tentativa e, se falhar de novo, um modelo alternativo; reprocessar os 782 (centavos). |
| 7 | **Tirar o tom do agente (B7) e "respondeu o perguntado" (B6)** | Decisão do Gabriel (01/10): não interessam. | Remover do catálogo (v3.1). Reduz custo do sensor. |
| 8 | **A1, A8, A9, B5, B8: decidir** | Estão no catálogo para os dashboards de Qualidade e upstream, que ainda não foram construídos (views T085–T088). | Proposta: manter A8 (abertura para manter o produto → "oportunidade perdida"), A9 (promessa do anúncio → time de criativos), B5 (promessa fora da política → auditoria, ex.: o caso Gelagen) e B8 (argumento da oferta → o que funciona). Cortar A1 (intenção), que repete A2/A3/A12. |

## P3: custo (meta SC-008: < US$ 2 por mil casos; hoje ~US$ 4,7)

| Peso | De onde vem | Correção | Economia estimada |
|---|---|---|---|
| **62%** (US$ 59) | Fechamento rodou **70.687 vezes para 19.958 casos** (3,5× por caso): todo caso tocado no ciclo é refechado com a conversa inteira + Ficha + histórico. Inclui também o vínculo da Ficha e a extração de identificadores. | Fechar quando o caso encerra (48 h sem atividade) + no máximo 1 fechamento provisório por dia para casos em andamento. | ~60–70% do item |
| **27%** (US$ 26) | Sensor: cada mensagem é lida com a conversa **inteira** até ela. Uma conversa de 30 mensagens custa ~16× uma curta (medido: 6.941 contra 424 tokens). | Mandar só as últimas ~10 mensagens como contexto; tirar B6, B7 e A1. | ~35–45% do item |
| **10%** (US$ 10) | Valor da oferta: 24.815 extrações em 7.821 conversas (~3,2 por conversa), a mesma oferta lida de novo a cada repetição. | Extrair só quando o texto da oferta muda (o reforço reaproveita o valor). | ~60% do item |

**Estimativa depois dos cortes: ~US$ 1,5 a 2 por mil casos.** Medir num dia de backfill antes e depois.

## P4: certificação (aguarda a emenda em `docs/backlog/emenda-certificacao.md`)

- 50 casos por pergunta, só na faixa alta, no esquema "bater o olho": pediu reembolso, fez oferta, tipo, aceitou, motivo, submotivo, ameaçou disputa, acusou golpe, não reconhece, saúde.
- Era salvável e por que perdeu: decidir se ficam no dashboard; se ficarem, 50 rótulos cada.

## P5: depende do lake (Davi)

- Carga de estornos parada desde 29/09 e pedidos de call center fora do lake.
- Quando normalizar: refazer a Ficha dos casos sem pedido (os casos encerrados não entram na nova tentativa automática). Esperado: pedido identificado de 72% para perto de 79%.

## Investigações de 01/10 (depois da revisão do Gabriel)

### Aceite "não cumprido": 727 casos, por causa

| Casos | Causa | Correção |
|---|---|---|
| 229 | Nenhum estorno depois do aceite (189 BuyGoods, 32 CartPanda, 8 ClickBank; 192 há mais de 72 h) | Candidatos a falha real. Revisar 20: o cliente aceitou de fato, ou o "aceitou" do texto estava errado? |
| 113 | O % da oferta foi sobre **um item** e a regra compara com o pedido inteiro (ex.: 70% de um item de US$ 372 = US$ 260 estornados, 30% do pedido) | Comparar também contra cada item e combinações de itens |
| 70 | Terminou em reembolso total: o cliente voltou atrás depois | Não é falha: o desfecho mudou |
| 64 | Estornou **mais** que o aceito (o agente cedeu depois) | Não é falha: alerta "estorno acima do combinado" |
| 59 | Bate pela soma, mas um estorno caiu fora da janela de tempo | Ajustar a janela |
| 59 | Valor perto do combinado, fora da tolerância de 10% | Tolerância maior para valores pequenos |
| 56 | Restocking: o % gravado é a **taxa** (20%), não o reembolso (80%) | Bug na leitura do valor da oferta de restocking |
| 49 | Estorno final de 60–90%: terminou em devolução com restocking, não no parcial aceito | Não é falha: o desfecho mudou |
| 44 | Estorno com horário anterior à oferta aceita | Tolerância de horário (fuso da BuyGoods) |
| 40 | Estornou **menos** que o aceito | Candidatos a falha real |
| 30 | Bate com outra oferta da negociação | A regra escolheu a oferta errada como "aceita" |

**Conclusão:** só ~270 (229 + 40) são candidatos a "não cumprido" de verdade. O resto é a regra.

### "Retido integral" mistura situações diferentes (7.143 casos)

| Casos | Situação |
|---|---|
| 3.574 (50%) | Não pediu reembolso (dúvida, entrega…). Não houve o que reter |
| 2.162 (30%) | Pediu reembolso e **sumiu**: o dinheiro ainda está com a GEX, mas não foi revertido |
| 912 (13%) | Pediu, caso ainda em andamento |
| 447 (6%) | Pediu e aceitou uma oferta: este é o revertido |
| 48 (1%) | Pediu, conversa encerrada sem aceite |

**Correção:** separar o desfecho do dinheiro (fato do banco) da situação do caso: revertido / sumiu sem resolver / em andamento / não pediu. O indicador de retenção conta só o revertido.

### Contexto das últimas 10 mensagens × conversa inteira (300 mensagens de conversas longas)

- Custo nessas mensagens: −37%. A confiança média **não cai** (sobe 0,01 a 0,02).
- Mesma resposta: 98–100% em disputa, saúde, golpe, devolução, oferta (B1/B2), mas só **91–96%** em estágio (A3), motivo por mensagem (A12), irritação (A4), intenção (A1) e pediu reembolso (A2).
- Como 80% das mensagens estão nas posições 1–10, a economia total do sensor seria só ~10%.
- **Decisão sugerida:** não cortar o contexto das perguntas do cliente; cortar só nas do agente (onde bate 95–99%). Ganho pequeno: o custo está no fechamento.

## 01/10 — Prova da A7 reescrita (spec 002, FR-016)

Teste no Jev com A7 antiga × A7 nova × A13 na mesma chamada: 300 casos reais do backfill (150 com sinal de A7/A13 na
v3, 150 sem), 1.332 mensagens do cliente, US$ 0,15, 0 falhas. Fatia "alta" por caso (regra `max_sim`), ponderada
pelo tamanho real de cada estrato (3.315 com sinal / 13.337 sem). Saída: `legado/prova/a7_v31.json`.

| Pergunta | Alta (ponderado) | Com sinal | Sem sinal |
|---|---|---|---|
| A7 antiga (v3) | 77,9% | 43% | 86% |
| **A7 nova (v3.1)** | **92,2%** | 77% | 96% |
| A13 (igual nas duas versões) | 88,1% | 65% | 94% |

- A A13 não piorou: nos mesmos 300 casos, as marcas de produção (v3) dão 87,9%. A amostra é que está um pouco abaixo
  da população (90,1% no backfill inteiro).
- Dos 117 casos com A7 antiga = sim, 82 passaram para não na A7 nova, e 61 desses são A13 = sim: o golpe saiu da A7 e
  ficou na A13, como decidido. Só 2 casos foram de não para sim.
- Decisão: publicar a v3.1 (FR-016 atendido: a A7 melhorou e a A13 não piorou).
- No backfill, "não reconhece a compra" continua vindo das marcas da v3 (as mensagens não são relidas); o indicador
  grava a versão das marcas que o geraram.

## 01/10 — Spec 002 aplicada no backfill local (reprocessamento)

Reprocessamento sem reler nenhuma mensagem: fechamento completo (catálogo v3.1) uma vez por caso real, Extrato e
indicadores de todos os casos. **16.653 casos por US$ 5,73** (SC-010: teto de US$ 15). 1 falha (caso 717468, grande
demais para o Jev mesmo cortado). Relatório: `docs/diagnostico/2026-10-01-antes-depois-002.html`.

| Indicador | Alta antes | Alta depois |
|---|---|---|
| Pediu reembolso | 91% | 90,7% |
| Ameaçou disputa | 94% | 93,7% |
| Falou de saúde | 91% | 91,0% |
| Acusou golpe | 90% | 90,1% |
| Não reconhece a compra (marcas da v3) | 81% | 81,1% |
| Motivo | ~64% (amostra) | 62,4% |
| Submotivo | ~74% (amostra) | 69,6% |
| Por que perdeu | — | 24,5% |
| Satisfação no fim | — | 31,4% |
| Selo único (pior de todas) | 3,1% | 4,7% (só referência) |

- **Resultado do pedido de reembolso** (9.650 pediram): sumiu 4.234 · manteve com desconto 2.218 · reembolsado 1.177
  (183 sem oportunidade) · abriu disputa 864 · aceitou aguardando o banco 646 (358 com pedido no lake, 288 sem) ·
  em negociação 420 · manteve a compra 91. **Retenção confirmada: 23,9%.**
- Dinheiro saiu sem pedido na conversa: 925 casos (fora do funil).
- Irritação: 16.652 casos com entrada e saída (média 2,4 → 2,5); 3.418 saíram mais irritados, 3.078 mais calmos.
- Ofertas: 0 sem valor (as 782 de antes: 774 eram falta de saldo, 8 formato); 368 restockings corrigidos.
- Calibração do motivo: 30 rótulos humanos casam, só 4 na faixa 65–85% (mínimo 50) → corte fica em 85%.
  Na faixa alta, 8 de 8 certos.
- Pares de submotivo para revisar juntos: `docs/taxonomia/2026-10-01-pares-submotivo.md` (67 pares).

**Pontos de atenção**
- "Por que perdeu" (24,5%) e satisfação (31,4%) têm pouca confiança alta: candidatas a revisão de pergunta.
- Irritação: 40% alta. A confiança cai quando a distribuição se espalha entre níveis (FR-012); o valor 0–10 sai em
  todos os casos.
- "Desistiu" não existe na A3: quem desiste sem oferta não vira "Manteve a compra" (pergunta aberta ao Gabriel).
- Bugs achados e corrigidos na validação: `cd_pergunta` com 20 caracteres (subiu para 64); fusão de casos sem apagar
  os indicadores do absorvido; relógio do backfill (agora é a hora da última mensagem do ciclo).

## 02/10 — Pedido não identificado (aceitos sem pedido)

- 288 casos "aceitou, aguardando o banco" estavam sem pedido; 3.833 casos reais (22%) sem chave nenhuma.
- Causas encontradas:
  1. **Recorte local desatualizado**: de 22 códigos citados nessas conversas, a produção tinha 13 e o recorte local 4.
     Recorte refeito em 02/10 (1,49 GB escaneados).
  2. **Nova tentativa curta**: caso sem pedido só voltava à Ficha enquanto estava em andamento (48 h); no backfill,
     com o relógio de hoje, nunca. Agora volta por 7 dias depois da última mensagem.
  3. **Falhas de saldo nunca refeitas**: 795 Fichas com HTTP 402 desde setembro. Refeitas; nova tentativa automática
     ligada no ciclo.
  4. **Leitura do modelo perde código às vezes** (caso 738145): o padrão de código no texto entra junto.
- Resultado: 283 casos passaram a ter pedido; sem pedido 4.891 → 4.591; aceitos sem pedido 288 → 268.
- **O que sobra é do lake**: o e-mail do cliente não tem compra nenhuma, e 9 dos 22 códigos citados não estão nem
  na bronze da BuyGoods (contas ou plataformas fora da ingestão). A PagAmerican (848 transações em setembro) também
  não entra na busca do motor. Levar ao Davi.

## 01/10 — Custo num dia útil (SC-005, SC-006, SC-007)

Banco separado (`gex_atendimento_medicao`), 15/09 como aquecimento e 16/09 medido, ciclos de ~250 mensagens (≈ uma
hora), relógio simulado na última mensagem do ciclo. Saída: `legado/backfill/medicao_dia_util_002.json`.

| Componente (só o que é do dia) | Por dia | Por mil casos |
|---|---|---|
| Ficha do pedido (fora da 002) | US$ 1,67 | US$ 2,48 |
| Sensor (5.776 mensagens) | US$ 0,90 | US$ 1,34 |
| Leitura do motivo (1.888 leituras) | US$ 0,75 | US$ 1,12 |
| Valor da oferta (1.144 ofertas, 132 reaproveitadas) | US$ 0,39 | US$ 0,59 |
| Encerramento (560 casos) | US$ 0,08 | US$ 0,12 |
| **Total em regime (671 casos)** | **US$ 3,79** | **US$ 5,65** |

- **SC-005 não batida**: US$ 5,65 por mil em regime; US$ 3,17 sem as repetições da Ficha. Do zero (banco vazio,
  marcando o histórico das conversas novas) o dia custou US$ 5,67 (US$ 8,45 por mil).
- **SC-006 ok**: nenhum caso com mensagem do cliente ficou sem motivo no ciclo.
- **SC-007 quase**: leituras do motivo 4.543 → 1.888 (−58%, meta −60%); motivo igual ao do backfill em 97,9% (meta 97%).
- O custo de antes (US$ 4,7 por mil) é a média do backfill, que rodava um ciclo por dia. No ritmo de hora em hora o
  processo antigo releria o motivo 4.543 vezes neste dia (≈ US$ 3,8 só de fechamento).
- Próximas alavancas (decidir com o Gabriel): Ficha sob demanda (ver `docs/backlog/otimizacao-desempenho.md`) e o
  sensor, que sozinho já gasta US$ 1,34 dos US$ 2 da meta.

Relatório completo (página): https://claude.ai/artifact/2W5NCcQaG1KE7Xy2osYNLh
