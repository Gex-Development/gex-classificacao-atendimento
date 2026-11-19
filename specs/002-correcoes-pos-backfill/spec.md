# Feature Specification: Correções e otimização do motor depois do backfill

**Feature Branch**: `002-correcoes-pos-backfill`

**Created**: 2026-10-01

**Status**: Draft

**Input**: Decisões do Gabriel em 30/09 e 01/10/2026, depois do backfill local de 30 dias (31/08 a 30/09). Base: `docs/diagnostico/2026-10-01-backfill-30-dias.html`, `docs/backlog/plano-correcao-pos-backfill.md`, `docs/backlog/otimizacao-desempenho.md` e a spec 001.

## Problema

O backfill de 30 dias rodou inteiro (17.214 casos reais, 145,7 mil mensagens, US$ 94,42) e mostrou que a maior parte da spec 001 foi entregue: os dados do banco estão corretos depois de duas correções, e os principais indicadores lidos pelo Jev têm confiança alta (pediu reembolso, ameaçou disputa, saúde, acusou golpe, oferta). O diagnóstico também mostrou seis problemas que impedem abrir o dashboard com segurança:

1. **A confiança do caso é um selo único**, igual à **pior** das ~90 respostas do Jev no caso. Uma resposta indefinida numa mensagem qualquer faz o caso inteiro virar "indefinido" (76% dos casos). O filtro "só alta confiança" esconderia quase tudo, e a confiança do motivo e do submotivo nem chega a ser gravada.
2. **"Retido integral" parece reversão sem ser** (o valor quer dizer só "nenhum dinheiro saiu"). Dos 7.143 casos com o dinheiro retido, só 447 (6%) pediram reembolso e aceitaram ficar. 2.162 (30%) pediram reembolso e **sumiram**, e 3.574 (50%) nem pediram reembolso.
3. **A irritação do cliente nunca chega ao caso.** O Jev responde em toda mensagem (70 mil respostas gravadas), mas o valor de entrada e de saída do caso está vazio nos 17 mil casos.
4. **Perguntas sem uso ou subjetivas demais**: "era salvável", "tom do agente", "respondeu o perguntado" e "intenção da mensagem" custam em toda leitura e não sustentam nenhum indicador confiável. "Não reconhece a compra" mistura dois assuntos e fica em 81% de confiança alta.
5. **O custo está 2,4 vezes acima da meta** (~US$ 4,7 por mil casos contra US$ 2). 62% vem do fechamento, que rodou 70.687 vezes para 19.958 casos, e o motivo só mudou em 3% dessas releituras, o mesmo nível do ruído do próprio Jev.
6. **Motivo e submotivo** têm 64% e 74% dos casos com confiança alta. Quando a confiança é alta, o motivo não errou nenhuma vez nos rótulos humanos, mas ainda há muitos casos fora dessa faixa.

## Princípio

Nada muda na origem dos dados nem no que a spec 001 definiu como fato: **o dinheiro vem do banco, a negociação vem do texto**. Esta spec muda **como a confiança é guardada**, **como o resultado do caso é contado**, **quais perguntas o Jev responde** e **quando ele relê o caso**. As 1,49 milhão de respostas por mensagem que já estão gravadas são reaproveitadas: nenhuma mensagem precisa ser lida de novo para aplicar as mudanças nos casos do backfill.

## Clarifications

### Session 2026-10-01

- Q: Se o reembolso total já tinha sido feito antes de o cliente falar com a gente, como fica o resultado? → A: Continua sendo **"Reembolsado"**: é reembolso e está na ficha. A diferença é que fica marcado **sem oportunidade**, porque o agente não teve chance de reter (regra "Já feito antes de atender" da spec 001: estorno total de tudo o que estava em jogo antes da 1ª mensagem do cliente).
- Q: O cliente aceitou reembolso parcial ou restocking e o banco ainda não mostra o estorno; qual é o resultado? → A: Fica **"Aceitou, aguardando o banco"**, sem prazo, até o banco mostrar o estorno, e não conta na retenção. No dashboard é um **alerta**: são clientes que aceitaram e ainda não receberam o que foi combinado. O time precisa processar o quanto antes, e a meta é esse número tender a zero.
- Q: O cliente não pediu reembolso na conversa, mas o dinheiro saiu (estorno ou disputa) mesmo assim; entra no funil? → A: **Não.** Ele não pediu reembolso no atendimento: o resultado do pedido de reembolso fica vazio e o caso não entra na taxa de retenção. O dinheiro continua aparecendo no desfecho do dinheiro. O dashboard ganha a contagem **"dinheiro saiu sem pedido na conversa"**, por motivo e por quem estornou, para mostrar a disputa sem aviso (o cliente falou de outra coisa e foi ao banco) e o pedido que o Jev não pegou.
- Q: Aceite de troca de produto, prazo ou outra oferta sem dinheiro de volta conta como "Manteve a compra"? → A: **Sim.** Toda oferta de retenção aceita que não devolve dinheiro (bônus, produto grátis, reenvio, desconto na próxima, troca, prazo para o produto fazer efeito, outra) é retenção: vira "Manteve a compra" quando o banco não mostra estorno em 72 h.

### Session 2026-10-02 (validação no backfill)

- Q: A 002 vira uma spec nova para as correções que a validação achou? → A: **Não.** As correções seguem na 002, item por item.
- Q: "Abertura para manter" (A8) e "promessa fora da política" (B5) ficam? → A: **Saem** (catálogo v3.2). A8 é vaga e nenhuma regra depende dela; B5 volta quando o playbook definir o que é fora da política. "Motivo real diferente" (C3) também sai: a trajetória do motivo cobre.
- Q: Como fica o "por que perdeu"? → A: Só quando o dinheiro voltou (Reembolsado ou Abriu disputa). Primeiro por regra: já tinha disputa (chargeback antes da 1ª mensagem), demorou a responder (perdido na espera), não ofertou (pediu reembolso e ninguém tentou reter). O Jev decide só o resto: problema real, irredutível, oferta fraca, ofertou tarde, outro (catálogo v3.3).
- Q: Rodadas de negociação com oferta em % e em dólar? → A: Comparar os dois. Com pedido identificado, o dólar vira % do valor do pedido e tudo se compara na mesma base; sem pedido, ofertas com valores diferentes (10%, US$ 60, US$ 80) são rodadas diferentes e dólar se compara com dólar.
- Q: O histórico de compras do cliente fica gravado? → A: **Sim**, completo: todos os pedidos da pessoa no lake, com o desfecho do dinheiro e a fonte de tráfego (não só o pedido do caso).
- Q: Confiança da irritação e da satisfação? → A: **"±1 nível"**: a chance somada dos níveis a até 1 degrau do valor calculado (ex.: 38% irritado + 59% bravo, valor 6,5 de 10 → 97%).
- Q: Chargeback meses depois, com a conversa parada no Chatwoot, atualiza o caso? → A: **Sim, sempre** (relógio do dinheiro, D-1). Estava na spec 001 (T077) e não tinha sido implementado; entra na 002.
- Q: Busca de pedidos no lake para os casos sem pedido? → A: **Sim**: atualizar o recorte do lake local e reidentificar os casos sem pedido.
- Q: Motivo/submotivo indefinidos (Jev dividido entre dois motivos)? → A: O Gabriel vê os casos dos pares mais frequentes, com a sugestão de fronteira já escrita, e confirma ou corrige; a fronteira entra na pergunta.

### Session 2026-10-01 (revisão caso a caso, `docs/revisao-casos/casos.md`)

- Q: Achar o cliente por e-mail ou por telefone? → A: **Pelos dois, sempre** (C1). O telefone do cadastro achado, no lake, junta os outros cadastros da mesma pessoa (um passo, sem cadeia), com trava contra telefone lixo: 10 dígitos ou mais e até 3 e-mails no telefone. E-mails diferentes com o mesmo telefone, até o limite, são a mesma pessoa e deixam de ser ambíguos. Todos os cadastros entram no histórico.
- Q: Código de pedido escrito na conversa quando o contato já achou o cliente? → A: **Vale** (C3), só pelo padrão de código (sem LLM), escrito pelo cliente ou pelo agente: o pedido entra como citado, mesmo de outro cadastro.
- Q: Pedido único do cliente fora da garantia? → A: **Fica como está** (C2, descartada): um pedido só é desse pedido que o cliente fala.
- Q: "Motivo não declarado" na trajetória? → A: Só quando não há motivo para encaixar; nunca antes nem depois de um motivo de verdade, nem como troca (C5).
- Q: Upsell comprado depois do vídeo? → A: Cobrança & Preço / Upsell; Confiança & Fraude só para quem desistiu pelo vídeo sem comprar a mais (C6, catálogo v3.4).
- Q: Sinais com pouca confiança e devolução? → A: Sinal com faixa indefinida responde "indefinido"; "informou devolução" só com devolução feita (rastreio, RMA), intenção é "não"; "não reconhece a compra" é "não" para quem só se confundiu com o upsell (C7, v3.4).
- Q: Satisfação de 0 a 4? → A: **De 0 a 10**, como a irritação (C8).
- Q: Marca do cliente com o caso inteiro (todas as conversas)? → A: **Não** (C9, descartada): mudou muito sem melhora clara no teste.
- Q: Oferta diferente sem resposta do cliente no meio? → A: **Rodada nova** (C10); a mesma oferta repetida continua sendo reforço.
- Q: Percentual da oferta em dólar sobre o valor sem imposto? → A: **Não** (C11, descartada): continua sobre o valor com imposto.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Cada indicador com a sua própria confiança (Priority: P1)

Quem olha o dashboard filtra por "só alta confiança" e vê, para cada indicador, os casos em que **aquele indicador** foi decidido com segurança. Um caso pode ter "pediu reembolso" com confiança alta e "motivo" a confirmar ao mesmo tempo. O que vem do banco (dinheiro, desfecho, tempos) não tem faixa de confiança, porque é fato.

**Why this priority**: sem isso, o filtro de confiança do dashboard (FR-018b da spec 001) não funciona. Hoje ele esconderia 76% dos casos por causa de respostas que nem fazem parte do indicador.

**Independent Test**: escolher 20 casos, comparar a confiança gravada de cada indicador com a calculada à mão a partir das respostas das mensagens daquele indicador, e conferir que o filtro "só alta" de cada indicador traz os casos certos.

**Acceptance Scenarios**:

1. **Given** um caso com 3 mensagens do cliente em que o Jev deu 2%, 5% e 97% de probabilidade de pedido de reembolso, **When** o caso é montado, **Then** "pediu reembolso" fica "sim" com confiança 97% (faixa alta), sem influência de outras perguntas.
2. **Given** um caso cuja única resposta indefinida é o "estágio" de uma mensagem "ok, obrigado", **When** o caso é montado, **Then** só os indicadores que dependem daquela resposta são afetados; "pediu reembolso", "ameaçou disputa" e o motivo mantêm as suas faixas.
3. **Given** um caso fechado pelo Jev, **When** o resultado é gravado, **Then** motivo, submotivo, "por que perdeu", satisfação e "motivo real diferente" guardam cada um a sua confiança e faixa.
4. **Given** os indicadores de dinheiro, desfecho e tempos, **When** aparecem no dashboard, **Then** não exibem faixa de confiança e não somem com o filtro "só alta".

---

### User Story 2 - Resultado do pedido de reembolso, confirmado pelo banco (Priority: P1)

Para todo caso em que o cliente **pediu reembolso**, o motor grava **o que aconteceu com esse pedido**, em linguagem de negócio. O resultado final **segue o banco**: o texto só define um resultado provisório enquanto o lake não mostra nada. Casos em que o cliente não pediu reembolso ficam fora deste indicador.

| Resultado | Quando | Quem decide |
|---|---|---|
| **Manteve a compra** | aceitou ficar sem dinheiro de volta (bônus, produto grátis, reenvio, desconto na próxima, troca, prazo, outra oferta sem reembolso, ou desistiu) e o lake não mostra estorno, chargeback nem alerta em 72 h | texto + banco |
| **Manteve com desconto** | o lake mostra **reembolso parcial** e nada maior depois (inclui devolução com taxa de restocking, que é retenção) | banco |
| **Reembolsado** | o lake mostra **reembolso total** | banco |
| **Abriu disputa** | o lake mostra **chargeback** (total ou parcial) ou **alerta de chargeback** | banco |
| **Aceitou, aguardando o banco** | o texto mostra aceite e o banco ainda não confirmou: aceite sem dinheiro de volta dentro das 72 h (ou lake atrasado), **ou** aceite de reembolso parcial/restocking que ainda não aparece no lake (sem prazo, até aparecer). É **alerta** no dashboard | texto, provisório |
| **Sumiu** | pediu reembolso, parou de responder por 24 h ou mais, nada no banco | texto, provisório |
| **Em negociação** | pediu reembolso, a conversa continua, nada no banco | texto, provisório |

**Regra de precedência**: o banco manda. Abriu disputa > Reembolsado > Manteve com desconto > Manteve a compra > Aceitou, aguardando o banco > Sumiu > Em negociação. Quando o banco traz um evento novo, o resultado muda e o anterior fica no histórico.

**Taxa de retenção** = (Manteve a compra + Manteve com desconto) ÷ casos que pediram reembolso. Só entra o que o banco confirmou.

**Why this priority**: hoje "retido integral" soma reversão real (6%) com cliente que sumiu (30%) e com quem nem pediu reembolso (50%). E um "aceito" no texto sem o banco não prova reversão (princípio da spec 001: o dinheiro vem do banco, a negociação vem do texto).

**Independent Test**: pegar 35 casos, 5 de cada resultado, e conferir contra a conversa e os eventos do lake.

**Acceptance Scenarios**:

1. **Given** um cliente que pediu reembolso e aceitou um bônus, **When** passam 72 h depois do aceite e o lake (com carga posterior ao aceite) não mostra estorno, chargeback nem alerta, **Then** o resultado é **"Manteve a compra"**.
2. **Given** o mesmo cliente antes das 72 h, ou com o lake sem carga posterior ao aceite, **When** o caso é montado, **Then** o resultado é **"Aceitou, aguardando o banco"** e ele não entra na taxa de retenção.
3. **Given** um cliente que aceitou 30% de reembolso parcial, **When** o lake mostra o reembolso parcial, **Then** o resultado é **"Manteve com desconto"**, com o valor retido vindo do lake.
4. **Given** esse mesmo cliente, **When** dias depois o lake mostra **reembolso total**, **Then** o resultado muda para **"Reembolsado"** (o acordo não se sustentou), e o histórico guarda "Manteve com desconto → Reembolsado".
5. **Given** esse mesmo cliente, **When** o lake mostra um **chargeback** do restante, **Then** o resultado muda para **"Abriu disputa"**, e o histórico guarda "Manteve com desconto → Abriu disputa".
6. **Given** um cliente que pediu reembolso e não respondeu mais por 24 h, sem nada no banco, **When** o caso é montado, **Then** o resultado é **"Sumiu"** e ele não entra na taxa de retenção, mesmo com o dinheiro retido.
7. **Given** um cliente que só tirou dúvida de entrega, **When** o caso é montado, **Then** o caso não tem resultado de reembolso e fica fora do funil.
8. **Given** um pedido com reembolso total de tudo o que estava em jogo **antes** da 1ª mensagem do cliente, e o cliente escreve pedindo reembolso, **When** o caso é montado, **Then** o resultado é **"Reembolsado"**, marcado **sem oportunidade** (regra "Já feito antes de atender" da spec 001).
9. **Given** um cliente que aceitou 30% de reembolso parcial há 5 dias, **When** o lake ainda não mostra nenhum estorno, **Then** o resultado continua **"Aceitou, aguardando o banco"**, fora da retenção, e o caso aparece no alerta do dashboard até o estorno aparecer no lake (aí vira "Manteve com desconto").

---

### User Story 3 - Irritação do cliente na entrada e na saída, de 0 a 10 (Priority: P1)

Quem analisa a experiência vê como o cliente chegou e como saiu, numa escala de 0 (calmo) a 10 (furioso), por caso, por agente e por motivo.

**Why this priority**: é um dos indicadores da spec 001 (curva de irritação, "como chega" e "como termina") e hoje está vazio em todos os casos, apesar de o Jev já ter respondido.

**Independent Test**: em 20 casos, calcular à mão a média ponderada das respostas da 1ª e da última mensagem do cliente e conferir com o valor gravado; ler 10 conversas e ver se a nota faz sentido.

**Acceptance Scenarios**:

1. **Given** a 1ª mensagem do cliente com 30% "irritado" (2) e 70% "bravo" (3) na escala do Jev, **When** o caso é montado, **Then** a irritação de entrada é 6,75 em 10 ((0,3·2 + 0,7·3)/4 · 10).
2. **Given** um caso com uma só mensagem do cliente, **When** o caso é montado, **Then** entrada e saída têm o mesmo valor.
3. **Given** um caso sem mensagem do cliente, **When** o caso é montado, **Then** a irritação fica vazia, e não zero.

---

### User Story 4 - Catálogo enxuto: só perguntas que sustentam indicador (Priority: P2)

O Jev deixa de responder perguntas subjetivas ou sem uso, e a pergunta "não reconhece a compra" passa a tratar de um assunto só.

**Why this priority**: reduz custo em toda mensagem e tira do dashboard números que ninguém consegue validar.

**Independent Test**: publicar o catálogo novo, rodar 1 dia do backfill e conferir que as perguntas removidas não aparecem mais e que a nova "não reconhece a compra" tem a fatia de confiança alta maior que os 81% atuais, sem cair a de "acusou golpe".

**Acceptance Scenarios**:

1. **Given** o catálogo novo, **When** o fechamento roda, **Then** não pergunta mais "era salvável".
2. **Given** o catálogo novo, **When** uma mensagem do agente é lida, **Then** não há mais resposta para "tom do agente" nem "respondeu o perguntado".
3. **Given** o catálogo novo, **When** uma mensagem do cliente é lida, **Then** não há mais resposta para "intenção da mensagem".
4. **Given** a mensagem "acho que isso é golpe" de um cliente que reconhece a compra, **When** é lida, **Then** "acusou golpe" é sim e "não reconhece a compra" é não.
5. **Given** as perguntas de abertura do cliente, promessa do anúncio, promessa fora da política e argumento da oferta, **When** o catálogo é publicado, **Then** elas continuam sendo respondidas.

---

### User Story 5 - Custo dentro da meta sem atrasar o motivo (Priority: P2)

O motor custa menos de US$ 2 por mil casos num dia normal, e o motivo continua aparecendo no mesmo ciclo em que o cliente escreve pela primeira vez.

**Why this priority**: é a meta SC-008 da spec 001, e o custo atual inviabiliza manter o ciclo de hora em hora sem ganho de qualidade. As releituras do caso não mudaram o motivo em 97% das vezes.

**Independent Test**: rodar o mesmo dia útil do backfill antes e depois das mudanças e comparar custo por mil casos, motivo de cada caso e o tempo até o motivo aparecer.

**Acceptance Scenarios**:

1. **Given** a 1ª mensagem de um cliente chega, **When** o ciclo roda, **Then** motivo e submotivo do caso são decididos no mesmo ciclo.
2. **Given** um caso com motivo já decidido com confiança alta, **When** chega uma mensagem nova só do agente ou um "ok, obrigado" do cliente, **Then** o caso não é relido para o motivo.
3. **Given** um caso com motivo a confirmar ou indefinido, **When** chega uma mensagem nova do cliente com conteúdo, **Then** o caso é relido para o motivo.
4. **Given** um caso com motivo de confiança alta, **When** uma mensagem nova do cliente declara um motivo diferente do atual, **Then** o caso é relido.
5. **Given** um caso que acabou de encerrar (48 h sem atividade), **When** o ciclo roda, **Then** "por que perdeu" e satisfação são decididos uma única vez, lendo o caso inteiro.
6. **Given** um agente que repete a mesma oferta em três mensagens, **When** as mensagens são lidas, **Then** o valor da oferta é extraído uma vez e reaproveitado nas repetições.

---

### User Story 6 - Motivo e submotivo com mais casos de confiança alta (Priority: P2)

A fatia de casos com motivo e submotivo em confiança alta cresce, sem perder acerto.

**Why this priority**: o motivo é o indicador central do dashboard de Qualidade, e hoje 36% dos casos ficam fora da faixa alta.

**Independent Test**: depois de cada mudança, medir a fatia "alta" nos 17 mil casos do backfill e o acerto na faixa alta contra os rótulos humanos existentes.

**Acceptance Scenarios**:

1. **Given** rótulos humanos suficientes de uma pergunta (ver Assumptions), **When** o acerto por faixa de confiança é medido, **Then** o corte de "alta" daquela pergunta passa a ser o menor valor em que o acerto ainda bate a meta, e o novo corte fica registrado com a data e a amostra que o justificou.
2. **Given** um caso cuja pessoa tem conversas anteriores na janela, **When** o motivo é decidido, **Then** o Jev lê o caso com o histórico completo da pessoa e o histórico de compras.
3. **Given** dois submotivos que o Jev confunde entre si com frequência (margem pequena entre o 1º e o 2º), **When** a lista é revisada, **Then** eles são fundidos ou ganham uma regra de fronteira, e o teste no Jev confirma a melhora antes de publicar.

---

### User Story 7 - Valor da oferta sem buracos (Priority: P3)

Toda oferta com valor tem o valor **ofertado** gravado. Isto é a leitura do **texto do agente** (o que foi oferecido); o que foi de fato estornado continua vindo do lake. A comparação entre os dois fica para a investigação do aceite que não bate (fora do escopo, FR-010c).

**Why this priority**: hoje 3% das ofertas (782 de 24.815) ficam sem valor por resposta mal formatada do LLM. E na oferta de restocking ("devolvemos com 20% de taxa"), a leitura do texto grava os 20% da taxa como se fossem o valor ofertado, quando a oferta é devolver 80%. Isso faz o aceite nunca bater com o estorno do lake.

**Independent Test**: reprocessar as 782 ofertas e conferir 20 ofertas de restocking contra o texto.

**Acceptance Scenarios**:

1. **Given** o LLM devolve uma resposta fora do formato, **When** o valor é extraído, **Then** o motor tenta de novo e, persistindo o erro, usa um modelo reserva antes de registrar falha.
2. **Given** "vamos reembolsar com taxa de restocking de 20%", **When** o valor é extraído, **Then** a oferta grava 80% de reembolso.

---

### User Story 8 - Aplicar tudo no backfill e medir antes e depois (Priority: P1)

Os 17 mil casos do backfill local recebem todas as mudanças sem reler as mensagens, e um relatório mostra o antes e o depois.

**Why this priority**: é a validação desta spec e a base que vai para o RDS. Sem o antes e depois, não dá para saber se as mudanças entregaram o que prometem.

**Independent Test**: rodar o reprocessamento no ambiente local e gerar o relatório comparativo.

**Acceptance Scenarios**:

1. **Given** o banco local com as respostas por mensagem já gravadas, **When** o reprocessamento roda, **Then** confiança por indicador, irritação, resultado do pedido de reembolso e cálculos de dinheiro são refeitos sem nenhuma chamada ao Jev para mensagens.
2. **Given** o reprocessamento, **When** o fechamento precisa ser refeito para gravar as faixas do motivo, **Then** ele roda uma vez por caso, no catálogo novo, com o histórico completo.
3. **Given** o fim do reprocessamento, **When** o relatório é gerado, **Then** mostra, para cada indicador, a fatia por faixa antes e depois, o custo do reprocessamento e a distribuição dos resultados do pedido de reembolso.

---

### Edge Cases

- **Indicador sem mensagem do lado certo** (ex.: "tentou reter" num caso sem mensagem de agente): fica "não se aplica", sem faixa, e não conta como indefinido.
- **Indicador com respostas conflitantes** (uma mensagem 95% sim, outra 95% não): vale a regra do indicador ("aconteceu em alguma mensagem" usa a maior probabilidade); a confiança é a da mensagem decisiva.
- **Caso que reabre depois de encerrado**: volta a "em andamento", o motivo pode ser relido pelas regras da US5, e "por que perdeu" e satisfação são decididos de novo no novo encerramento.
- **Cliente que sumiu e volta depois de 30 dias**: se cair no mesmo caso pela regra de agrupamento da spec 001, o resultado muda de "Sumiu" para o novo; se abrir caso novo, o antigo continua como estava.
- **Oferta repetida com valor diferente** (30%, depois 35%): é oferta nova e o valor é extraído de novo.
- **Dinheiro saiu sem pedido na conversa** (no backfill, 924 casos: plataforma, self-service, disputa no banco, Logicall; parte antes do contato): sem resultado do pedido de reembolso, fora da retenção, contado à parte (FR-010e).
- **Pergunta removida do catálogo**: as respostas antigas ficam no banco com a versão antiga do catálogo e não alimentam indicadores; nada é apagado.
- **Calibração com amostra pequena**: sem rótulos suficientes, a pergunta mantém o corte padrão de 85%.
- **Sem saldo no provedor durante o reprocessamento**: o reprocessamento para e retoma do ponto, como o backfill (já implementado).

## Requirements *(mandatory)*

### Functional Requirements

**Confiança por indicador**

- **FR-001**: O sistema MUST gravar, para cada caso, a confiança (0 a 1) e a faixa (alta, a confirmar, indefinido) de **cada indicador lido pelo Jev**: pediu reembolso, ameaçou disputa, falou de saúde, acusou golpe, não reconhece a compra, informou devolução, diz que já recebeu estorno, tentou reter, tipo da 1ª oferta, estágio final do cliente, motivo, submotivo, por que perdeu, satisfação final e motivo real diferente.
- **FR-002**: Indicadores do tipo "aconteceu em alguma mensagem" MUST usar a mensagem do lado certo (cliente ou agente) com a maior probabilidade de "sim"; a confiança é a distância dessa probabilidade até 50% (ex.: 97% sim → 97%; 4% como máximo → 96% de confiança no "não").
- **FR-003**: Indicadores ligados a uma mensagem específica (tipo da 1ª oferta, estágio final) MUST usar a confiança da resposta daquela mensagem.
- **FR-004**: As perguntas do fechamento MUST ter a sua confiança e faixa gravadas no caso, uma por pergunta.
- **FR-005**: Indicadores que vêm do banco ou de regra sobre o banco (dinheiro, desfecho, autor do estorno, tempos, silêncio) MUST NOT ter faixa de confiança.
- **FR-006**: O selo único por caso (pior faixa entre todas as respostas) MUST deixar de alimentar qualquer filtro do dashboard. Pode continuar gravado como informação de qualidade.
- **FR-007**: O filtro "só alta confiança" do dashboard MUST operar **por indicador**.

**Resultado do pedido de reembolso**

- **FR-008**: Para todo caso com pedido de reembolso, o sistema MUST gravar o **resultado do pedido de reembolso**, com os valores e a precedência da tabela da US2: Abriu disputa, Reembolsado, Manteve com desconto, Manteve a compra, Aceitou aguardando o banco, Sumiu, Em negociação. Casos sem pedido de reembolso ficam sem resultado.
- **FR-009**: "Manteve a compra" MUST exigir aceite no texto **e** 72 h sem estorno, chargeback ou alerta no lake, contadas só a partir de uma carga do lake posterior ao aceite. Prazo parametrizável. Lake atrasado mantém "Aceitou, aguardando o banco".
- **FR-010**: Os resultados vindos do banco (Abriu disputa, Reembolsado, Manteve com desconto) MUST prevalecer sobre os vindos do texto. Um evento novo no lake MUST atualizar o resultado, com histórico de mudanças.
- **FR-010a**: A **taxa de retenção** MUST ser (Manteve a compra + Manteve com desconto) ÷ casos com pedido de reembolso. "Aceitou, aguardando o banco" e "Sumiu" MUST aparecer como indicadores próprios, com o valor em jogo. "Aceitou, aguardando o banco" MUST ser destacado como **alerta** (clientes que aceitaram e ainda não receberam o combinado; a meta é tender a zero), com o tipo da oferta aceita e o tempo desde o aceite.
- **FR-010b**: O desfecho do dinheiro da spec 001 MUST continuar existindo, com a mesma regra, mas com os valores **renomeados** para dizerem só o que dizem (decisão do Gabriel, 01/10): `retido_integral` → **`sem_estorno`**, `retido_parcial` → **`estorno_parcial`**, `restocking` → **`estorno_com_restocking`**, `reembolso_total` → **`estorno_total`**, `disputa` → **`disputa`**. A renomeação vale para a Ficha e o Extrato, inclusive nos casos já gravados, e para as views e o contrato da gold. O resultado do pedido de reembolso é um campo novo ao lado dele.
- **FR-010c**: Nesta versão, qualquer reembolso parcial depois do pedido conta como "Manteve com desconto", sem comparar com o valor aceito. A divergência entre valor aceito e valor estornado (727 casos já diagnosticados) fica fora do escopo.
- **FR-010d**: Reembolso total feito antes da 1ª mensagem do cliente (regra "Já feito antes de atender" da spec 001) MUST gravar o resultado "Reembolsado" marcado como **sem oportunidade**.
- **FR-010e**: Caso sem pedido de reembolso na conversa cujo desfecho do dinheiro não é `sem_estorno` MUST ficar sem resultado do pedido de reembolso e fora da taxa de retenção, e MUST entrar na contagem "dinheiro saiu sem pedido na conversa", por motivo e por autor do estorno.

**Irritação**

- **FR-011**: O sistema MUST gravar a irritação do cliente **na entrada** (1ª mensagem do cliente) e **na saída** (última mensagem do cliente), de 0 a 10, como média ponderada das probabilidades da escala do Jev, convertida para 0–10.
- **FR-012**: A confiança da irritação e da satisfação (escalas de 5 níveis) MUST ser a chance de o nível estar a no máximo 1 degrau do valor calculado ("±1 nível", decisão de 02/10): dividido entre níveis vizinhos é alta; dividido entre os extremos é baixa. A distribuição fica gravada com o indicador. As duas são notas de 0 a 10 (média dos níveis pesada pelas chances ÷ 4 × 10; satisfação incluída em 01/10, C8).
- **FR-013**: A spec 001 MUST ser atualizada: a escala da irritação passa a ser 0–10 no caso, a partir das 5 opções do Jev.

**Catálogo**

- **FR-014**: O catálogo MUST ganhar uma nova versão sem as perguntas: era salvável (fechamento), tom do agente, respondeu o perguntado e intenção da mensagem.
- **FR-015**: A pergunta "não reconhece a compra" MUST passar a perguntar só se o cliente diz que não fez ou não autorizou a compra. Suspeita de fraude ou golpe fica com "acusou golpe".
- **FR-016**: A nova pergunta "não reconhece a compra" MUST ser testada no Jev antes de publicar (mesmo método da lista de motivos: confiança e respostas em casos reais), e só é publicada se a fatia de confiança alta melhorar sem piorar "acusou golpe".
- **FR-017**: As perguntas abertura do cliente, promessa do anúncio, promessa fora da política e argumento da oferta MUST continuar no catálogo.

**Custo e momento do fechamento**

- **FR-018**: Motivo e submotivo MUST ser decididos no **mesmo ciclo** da 1ª mensagem do cliente no caso.
- **FR-019**: O caso MUST ser relido para o motivo só quando: (a) o motivo atual não tem confiança alta e chegou mensagem nova do cliente com conteúdo; ou (b) uma mensagem nova do cliente declara um motivo diferente do atual (pergunta "motivo declarado" por mensagem); ou (c) o caso reabriu depois de encerrado.
- **FR-020**: Mensagem nova só do agente, ou do cliente sem conteúdo ("ok", "obrigado", assinatura), MUST NOT provocar releitura do motivo.
- **FR-021**: "Por que perdeu" e satisfação MUST ser decididos uma vez, quando o caso encerra (48 h sem atividade, regra da spec 001), e de novo só se o caso reabrir e encerrar outra vez.
- **FR-022**: O valor da oferta MUST ser extraído só quando a oferta é nova ou muda (tipo ou texto do valor); a repetição da mesma oferta reaproveita o valor já extraído.
- **FR-023**: As perguntas sobre mensagens do agente MUST receber como contexto só as últimas 10 mensagens da conversa. As perguntas sobre mensagens do cliente MUST continuar recebendo a conversa inteira até a mensagem (teste de 01/10: nas perguntas do cliente a resposta mudou em 4% a 9% dos casos com contexto curto).
- **FR-024**: O número de chamadas simultâneas às IAs MUST ser configurável, sem mudar código.
- **FR-025**: O custo por mil casos MUST ser medido e registrado por ciclo e por etapa (marcas por mensagem, valor da oferta, Ficha, fechamento).

**Motivo e submotivo**

- **FR-026**: O corte de confiança "alta" MUST poder ser definido **por pergunta** (hoje é 85% para todas), a partir do acerto medido em rótulos humanos, com a data e a amostra registradas no catálogo.
- **FR-027**: O fechamento MUST ler o histórico completo da pessoa disponível no banco (conversas anteriores agrupadas pela regra da spec 001) e o histórico de compras.
- **FR-028**: A lista de submotivos MUST ser revisada com o método da spec 001 (teste no Jev, pares que dividem a probabilidade): pares que se confundem com frequência são fundidos ou ganham regra de fronteira antes da publicação.

**Valor da oferta**

- **FR-029**: Uma resposta do LLM fora do formato MUST ter uma nova tentativa e, se falhar de novo, ir para um modelo reserva, que também cumpre retenção zero de dados, antes de registrar falha.
- **FR-030**: Na leitura do texto de uma oferta de restocking, o valor ofertado MUST ser gravado como o percentual que volta para o cliente (100% menos a taxa citada). O valor efetivamente estornado continua vindo só do lake.
- **FR-031**: As 782 ofertas que ficaram sem valor no backfill MUST ser reprocessadas.

**Reprocessamento e medição**

- **FR-032**: O sistema MUST permitir reprocessar os casos do backfill local aplicando FR-001 a FR-013 e FR-030 **sem** chamar o Jev para mensagens: as respostas por mensagem já gravadas são reaproveitadas.
- **FR-033**: O reprocessamento MUST refazer o fechamento uma vez por caso, no catálogo novo, para gravar as faixas do motivo e do submotivo.
- **FR-034**: O sistema MUST gerar um relatório de antes e depois com: fatia por faixa de cada indicador, distribuição dos resultados do pedido de reembolso, irritação de entrada e saída, custo por mil casos de um dia útil reprocessado e custo total do reprocessamento.

**Correções da validação (02/10)**

- **FR-035**: Rodadas de negociação MUST comparar ofertas em % e em dólar: com pedido identificado, na base % do valor do pedido; sem pedido, pelo valor lido (US$ com US$), e valores diferentes são rodadas diferentes. Oferta diferente da anterior é rodada nova mesmo sem resposta do cliente no meio; a mesma oferta repetida é reforço (C10, 01/10).
- **FR-036**: O indicador "estágio final" MUST usar a mesma regra do funil (última mensagem do cliente com estágio de verdade, sem "não se aplica"/"outro" e sem resposta indefinida).
- **FR-037**: As perguntas A8 (abertura para manter), B5 (promessa fora da política) e C3 (motivo real diferente) MUST sair do catálogo (v3.2); as linhas vigentes desses indicadores são fechadas.
- **FR-038**: "Por que perdeu" MUST se aplicar só quando o resultado do pedido de reembolso é Reembolsado ou Abriu disputa, decidido primeiro por regra (já tinha disputa, demorou a responder, não ofertou) e, no resto, pela leitura do Jev entre problema real, irredutível, oferta fraca, ofertou tarde e outro (v3.3).
- **FR-039**: Falhas registradas (`ctl_falha`) MUST voltar ao ciclo automaticamente, até 5 tentativas (princípio II), e as que não falharem de novo são resolvidas.
- **FR-041**: Caso sem pedido identificado MUST ser procurado no lake **para sempre** (decisão de 02/10): as chaves de busca de cada caso (e-mail e telefone do contato, em hash; códigos de pedido e outros e-mails/telefones citados no texto, em hash) ficam gravadas, e a cada carga nova do lake o motor cruza as chaves de todos os casos sem pedido com os pedidos que chegaram ou mudaram, e refaz a Ficha dos que casam.
- **FR-042**: Os códigos de pedido citados no texto (cliente ou agente) MUST ser procurados no lake pelo padrão de código em todo caso, na mesma consulta do contato (C3, 01/10): acham o cliente quando o contato não acha (sem chamar a leitura do modelo) e trazem o pedido de outro cadastro como citado.
- **FR-045**: A Ficha MUST achar o cliente pelo e-mail e pelo telefone do contato juntos e juntar os outros cadastros da mesma pessoa pelo telefone do cadastro no lake (um passo, sem cadeia; só telefone com 10+ dígitos em até 3 cadastros). Os pedidos desses cadastros passam pela janela normal; todos os cadastros entram no histórico (C1, 01/10).
- **FR-046**: "Motivo não declarado" MUST entrar na trajetória do motivo só quando o caso não tem outro motivo, e nunca conta como troca de motivo (C5, 01/10).
- **FR-047**: Sinal do caso (pediu reembolso, ameaçou disputa etc.) com faixa indefinida MUST responder "indefinido" (C7, 01/10).
- **FR-048**: Caso real MUST ser o caso com alguma conversa real (A3, 01/10) e com ao menos uma mensagem do cliente (A1, 02/10); a etiqueta de lixo vale para a conversa, não para o caso inteiro.
- **FR-053**: Compra feita até 7 dias antes ou depois de uma compra citada MUST entrar no caso junto com ela (mesma leva; 02/10). Toda compra da pessoa continua no histórico de compras, ligada ou não ao caso.
- **FR-052**: A compra única do cliente (a única até a 1ª mensagem) MUST entrar com qualquer idade, como fora da garantia (02/10). Sem compra nos 60 dias e com várias antigas, a pergunta de vínculo MUST rodar em todas; sem confirmação, entra a mais recente (02/10).
- **FR-049**: Na janela de garantia, se nenhum pedido entrar (nem citado nem confirmado pela pergunta de vínculo), MUST entrar todos os pedidos da janela (C14, 01/10), no lugar do pedido do produto da caixa; a pergunta de vínculo MUST mostrar todos os itens do pedido (principal, upsell, downsell).
- **FR-050**: O cliente achado MUST continuar no caso mesmo sem pedido ligado, com o histórico de compras gravado (C15, 01/10).
- **FR-051**: Os campos da conversa do Chatwoot MUST entrar na identificação: o nº do pedido como código citado e o e-mail como mais uma chave de e-mail (C16, 01/10). O valor continua vindo do lake.
- **FR-043**: O relógio do dinheiro (spec 001, T077) MUST rodar em todo ciclo: todo pedido ligado a um caso que recebeu evento novo no lake (estorno, chargeback, alerta) depois da última carga vista tem a Ficha e o Extrato refeitos, em qualquer tempo e com a conversa parada, sem chamar o Jev nas mensagens. A marca d'água do lake avança para a carga mais nova. Como a silver pode carregar com atraso linhas de `_extracted_at` antigo, o motor também compara a contagem de linhas por plataforma e dia com a do ciclo anterior: dia que mudou é dado novo para o relógio do dinheiro e para a busca contínua (A5, 01/10).
- **FR-044**: Conversa que mudou só de etiqueta ou status no Chatwoot (sem mensagem nova) MUST ter o marcador "caso real", as etiquetas e o status atualizados no ciclo seguinte (`updated_at` desde o último ciclo, com 1 h de folga), sem reler nada (spec 001, US6 cenário 2; não estava ligado).
- **FR-040**: O histórico completo de compras da pessoa MUST ficar gravado no banco em três níveis, atualizado quando o caso é tocado: pedido (`fct_cliente_pedido`, com o desfecho do dinheiro), transação/item (`fct_cliente_transacao`: tipo do item, produto, oferta, fonte de tráfego, valores, cupom, pagamento) e evento pós-venda (`fct_cliente_evento`: reembolso, chargeback, alerta, com valor, imposto e multa). O nome do cliente fica em `dim_cliente` (id_cliente, nome), puxado do dim_cliente do lake (decisão de 02/10: a constituição não proíbe o nome no banco do motor; proíbe texto de conversa no lake e e-mail/telefone sem máscara no texto que vai para IA externa).

### Key Entities *(include if feature involves data)*

- **Confiança do indicador**: para cada caso e cada indicador lido pelo Jev, a resposta, a confiança (0 a 1), a faixa e a versão do catálogo. Substitui o selo único como base dos filtros.
- **Resultado do pedido de reembolso**: Abriu disputa, Reembolsado, Manteve com desconto, Manteve a compra, Aceitou aguardando o banco, Sumiu ou Em negociação, com data da última mudança e histórico. Os três primeiros vêm do banco; os outros são provisórios até o banco mostrar algo. Fica ao lado do desfecho do dinheiro, sem substituí-lo.
- **Irritação do caso**: entrada e saída de 0 a 10, com confiança de cada uma.
- **Corte de confiança por pergunta**: o par de cortes (alta e indefinido) de cada pergunta, com a origem (padrão ou calibrado), a data e o tamanho da amostra que o justificou.
- **Custo por etapa**: custo e volume de cada etapa por ciclo, para medir o custo por mil casos.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% dos casos reais com mensagem do cliente têm confiança e faixa gravadas para cada indicador lido pelo Jev que se aplica ao caso.
- **SC-002**: Com o filtro "só alta confiança", pelo menos **90%** dos casos continuam aparecendo em "pediu reembolso", "ameaçou disputa", "falou de saúde" e "acusou golpe" (hoje 90% a 94% pela medição de 01/10). Com o selo único, sobrariam só 3% dos casos (531 de 17.214).
- **SC-003**: **Nenhum** caso entra na taxa de retenção sem confirmação do lake ("Aceitou, aguardando o banco" e "Sumiu" ficam fora); numa amostra de 35 casos, o resultado gravado bate com a conversa e com os eventos do lake em pelo menos **33** (94%).
- **SC-004**: A irritação de entrada e saída fica preenchida em **100%** dos casos com mensagem do cliente.
- **SC-005**: Num dia útil reprocessado, o custo fica abaixo de **US$ 2 por mil casos** (hoje ~US$ 4,7).
- **SC-006**: Em 100% dos casos novos, o motivo aparece no mesmo ciclo da 1ª mensagem do cliente: nenhum atraso em relação a hoje.
- **SC-007**: O número de releituras do caso para o motivo cai pelo menos **60%** (hoje 70.687 releituras para 19.958 casos), e o motivo final de um mesmo dia reprocessado concorda em pelo menos **97%** dos casos com o processo atual (a diferença restante fica dentro do ruído do Jev).
- **SC-008**: A nova "não reconhece a compra" tem pelo menos **88%** dos casos em confiança alta (hoje 81%), e "acusou golpe" não cai abaixo de 89%.
- **SC-009**: Menos de **0,5%** das ofertas ficam sem valor (hoje 3,2%).
- **SC-010**: O reprocessamento dos 17 mil casos do backfill custa no máximo **US$ 15** e não chama o Jev para nenhuma mensagem.
- **SC-011**: Depois da calibração por pergunta, a fatia de motivo em confiança alta passa de 64% para pelo menos **75%**, mantendo acerto de pelo menos **90%** na faixa alta (meta SC-006 da spec 001).

## Assumptions

- **Calibração depende de rótulos**: o corte por pergunta (FR-026, SC-011) só muda quando houver pelo menos 50 rótulos humanos na faixa entre 65% e 85% da pergunta. Até lá, vale 85%. A coleta segue o esquema "bater o olho" e a proposta de emenda da certificação (`docs/backlog/emenda-certificacao.md`), que ainda aguarda decisão do Gabriel.
- **"Conteúdo" de uma mensagem do cliente** (FR-019, FR-020) é ter um pedido, pergunta, reclamação ou motivo; "ok", "obrigado", assinatura e resposta de uma palavra a uma pergunta de sim/não não contam. A pergunta por mensagem que já existe (motivo declarado e pediu reembolso) basta para essa decisão, sem pergunta nova.
- **Aceite e desistência** (FR-009) vêm da resposta de estágio do cliente que já existe ("aceitou" ou "desistiu"); não é pergunta nova. Mesmo assim, "Manteve a compra" só vale com a confirmação do lake.
- **Fusão de submotivos** (FR-028): a revisão é feita junto com o Gabriel na hora da implementação, como nas rodadas da spec 001. Nada é fundido sem essa revisão.
- **Ambiente**: tudo é validado primeiro no backfill local (Chatwoot e `gex_atendimento` em containers, lake em arquivos locais) e só depois copiado para o RDS.
- **Fora do escopo** (anotado em `docs/backlog/plano-correcao-pos-backfill.md`):
  - investigação do aceite que não bate com o estorno (727 casos, diagnóstico já feito);
  - certificação das perguntas (aguarda a emenda);
  - aumento da cobertura de pedido identificado (depende do lake: estornos parados desde 29/09 e pedidos de call center);
  - subida em VPS/Docker de produção;
  - IA de desempate para os casos em dúvida (testada e guardada).
- **Já feito durante o backfill** (não precisa de nova implementação, só registro): nova tentativa em timeout e erro 5xx, parada do ciclo sem saldo (HTTP 402/403), corte de casos com mais de 60 mensagens no fechamento, regra "sem mensagem do cliente = sem demanda", estorno com imposto separado e paralelismo configurável.
