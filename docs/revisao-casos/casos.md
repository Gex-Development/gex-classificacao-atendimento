# Revisão caso a caso: erros achados

Registro da revisão manual que começou em 01/10/2026. Cada caso que o Gabriel manda vira uma entrada aqui, com o problema e a causa. As correções decididas são aplicadas à medida que entram (outra sessão do Claude); o que foi feito, onde e com que resultado fica na seção [Aplicação](#aplicação-registro-de-desenvolvimento), no fim.

- Consulta para ver tudo de um caso: [`docs/consultas/revisao_caso_a_caso.sql`](../consultas/revisao_caso_a_caso.sql). Troque `@nr` pelo número da conversa (o da URL). O bloco 13 roda no Athena.
- **Número do caso ≠ número da URL.** O `id_caso` é o id interno da 1ª conversa no Chatwoot; a URL usa o `nr_display`. Ex.: caso 743247 = conversa 736346 na URL.
- Status: `aberto` (anotado, sem correção) · `a decidir` (depende do Gabriel) · `em reprocesso` (corrigido no código, reprocessando o backfill) · `resolvido` (corrigido e reprocessado no backfill local).

## Resumo

| # | Conversa | Tipo | Problema | Status |
|---|---|---|---|---|
| 001 | [744998](https://chat.institutoexperience.com/app/accounts/1/conversations/744998) | identificação do pedido | Compra BuyGoods feita com e-mail digitado errado não entrou, mesmo com o código do pedido escrito na conversa. O motor ligou um pedido ClickBank antigo. | resolvido · C1, C3 (`AIJZA213` entra como citado; o ClickBank sai) |
| 002 | [743358](https://chat.institutoexperience.com/app/accounts/1/conversations/743358) | motivo e sinais | Motivo e submotivo certos, mas a trajetória traz "Confiança" e "Motivo não declarado" sobrando, marca troca de motivo depois da oferta que não houve, e os sinais "informou devolução" e "não reconhece a compra" estão errados. | resolvido · C5–C8 (trajetória só Cobrança, sem troca; sinais certos; satisfação 7,5 de 10) |
| 003 | [736346](https://chat.institutoexperience.com/app/accounts/1/conversations/736346) (caso 743247) | negociação | Duas ofertas diferentes (10% e US$ 31,05) viraram uma rodada só, a de 10% sumiu da trajetória, e o percentual saiu 13,6% em vez de 15% (conta sobre o valor com imposto). | resolvido · C10 (2 rodadas + 1 reforço); C11 descartada |
| 004 | [744973](https://chat.institutoexperience.com/app/accounts/1/conversations/744973) | pedido fora do escopo | Compra pela PagAmerican: o motor não procura nessa plataforma, o caso fica sem pedido e o "aceitou, aguardando o banco" nunca se resolve. | aberto · C12, C13, A2 |
| 005 | [744937](https://chat.institutoexperience.com/app/accounts/1/conversations/744937) | identificação do pedido | A agente cita os 3 pedidos SodaSlim com os valores dos estornos, e o campo "Número do Pedido" da conversa tem os códigos; mesmo assim o Jev recusou todos os pedidos e o caso ficou sem pedido. O cliente sumiu do caso, sem histórico de compras. O dinheiro já tinha voltado antes do contato. | resolvido · C14, C15, C16 (os 3 SodaSlim do campo entram como citados; o Lipo Flow A7FZ3AL4 entra pelo vínculo com os itens, P 0,52); C13 a decidir |
| 006 | [745349](https://chat.institutoexperience.com/app/accounts/1/conversations/745349) | dinheiro | Cliente aceitou US$ 150 e o estorno está no lake desde 01/10, mas a cópia local do lake foi tirada 5 minutos antes de os estornos da BuyGoods de 30/09 chegarem na silver. Caso segue "aguardando o banco". | resolvido · A4 (cópia atualizada; agora "manteve com desconto"); expôs o A5 |
| A1 | (630 casos) | caso real | Conversas só nossas, sem nenhuma mensagem do cliente, contavam como caso real (sem pedido e sem motivo). | resolvido · não são caso real (Gabriel, 02/10) |
| A4 | (dados) | cópia local do lake | A cópia do backfill não tem os estornos da BuyGoods de 30/09 (10 contra 2.791 no Athena). | aberto · refazer a cópia e reprocessar o dinheiro |
| A2 | (dados) | carga do lake | A PagAmerican parou de entrar na silver em 27/09 (última venda 26/09 23:17). | aberto · levar ao Davi |
| A3 | (1.413 casos) | caso real | Caso com a conversa-âncora marcada `duplicado` fica fora de "casos reais" inteiro, mesmo com outras conversas reais (é o caso 002). | resolvido · caso real = alguma conversa real (Gabriel, 01/10) |
| A5 | (relógio) | relógio do dinheiro | Estorno que chega atrasado na silver vem com `_extracted_at` antigo, anterior à marca d'água: o relógio do dinheiro e a busca contínua nunca o veriam. | resolvido · contagem por plataforma e dia |
| A6 | (229 casos) | identificação do pedido | O resultado da Ficha dependia dos outros casos do mesmo lote: a busca no lake ia da 1ª mensagem mais antiga do LOTE − 180 dias. Cliente com compras só antigas nem era achado. | resolvido · histórico todo na busca; 180 dias por caso (etapa 14) |

---

## 001 · 744998: pedido BuyGoods com e-mail digitado errado ficou de fora

- **Caso:** 751993 (conversas 744998 e 745040, de 29/09). Contato do Chatwoot só com e-mail, sem telefone.
- **Histórico no Chatwoot:** 5 conversas. A de 11/04 (400058, sobre o ClickBank) não está na base do backfill, que só trouxe conversas com atividade recente. As duas de 16/09 (728620, 728661) não têm mensagem do cliente. A 1ª mensagem do caso é a de 29/09.
- **Pedido certo:** BuyGoods `AIJZA213`. SodaSlim 6 frascos, US$ 294,00, comprado em 13/08/2026. Estorno parcial de US$ 29,40 no mesmo dia. RMA aberto pela Logicall em 28/09 (a cliente pediu para não cobrar a restocking fee). O número 169018 da tela da BuyGoods não é o código do pedido no lake.
- **O que o motor ligou:** ClickBank `KF3YMVKE`. Gelatide 3 frascos, US$ 221,49, comprado em 06/04/2026, com chargeback total em 14/04. Entrou por `contato_email` + `unico_do_cliente`, fora da garantia.
- **Causa (verificada no lake):**
  1. A compra na BuyGoods foi gravada com o e-mail com uma letra trocada (domínio `ail.com` no lugar de `aol.com`). No lake ela fica num `id_cliente` diferente (`2200e369…`) do e-mail do Chatwoot (`ccee86b9…`).
  2. Os dois cadastros do lake têm o **mesmo telefone**. Só que o motor acha o cliente pelo e-mail do contato e para ali: não usa o telefone do cadastro do lake para achar os outros cadastros da mesma pessoa.
  3. Como sobrou um pedido só no `id_cliente`, a regra `unico_do_cliente` ligou o pedido de abril, mesmo fora da garantia. A regra em si está certa (ver C2, descartada): o problema é que o motor não achou o outro pedido.
  4. **A cliente escreveu o código.** A 1ª mensagem das duas conversas diz "the RMA # AIJZA213" (padrão da BuyGoods: o RMA leva o código do pedido). O motor ignorou porque só procura código citado entre os pedidos do cliente já achado (`codigos_no_texto` em `motor/identificacao/etapa.py`), e a extração por LLM só roda quando o contato não dá match.
- **Correções:** [C1](#c1--achar-o-cliente-por-e-mail-e-telefone-juntos) (telefone) ou [C3](#c3--código-de-pedido-escrito-na-conversa-é-ignorado-quando-o-contato-já-deu-match) (código citado) já trariam o pedido certo. Com as duas, o `AIJZA213` entra como `citado`, sem depender da pergunta do Jev. O bloco 13 da consulta acha o `AIJZA213` com `cd_ligacao = 'mesmo telefone'`.

## 002 · 743358: trajetória do motivo e sinais com ruído

- **Caso:** 750308. Três conversas em 28/09: 743329 (Customer CS), 743358 (Flash Burn) e 743714 (SMS). A cliente comprou Gelagen e foi levada a comprar mais produtos (upsell). Chegou furiosa, pediu reembolso total, aceitou 20% e agradeceu três vezes.
- **Certo:** motivo Cobrança & Preço, submotivo Upsell/add-on não intencional. Oferta aceita (parcial), resultado `manteve_com_desconto`. Irritação de entrada 9,68 (furiosa), irritação de saída 0 (calma, última mensagem "Thank you, you too!"), satisfação no fim 3 = "satisfied".
- **Errado:**
  1. **Trajetória** `[Cobrança & Preço, Confiança & Fraude, Motivo não declarado]`. Para o Gabriel é só Cobrança & Preço do começo ao fim: a cliente não muda de motivo depois da oferta, só repete a reclamação.
     - A A12 marca cada mensagem do cliente lendo a conversa até ela, mas **só a conversa da mensagem**, não as outras conversas do caso (`motor/sensor/etapa.py::marcar`). As três conversas foram abertas no mesmo dia, por canais diferentes.
     - "Confiança & Fraude" veio da 1ª mensagem da 743358 (faixa `a_confirmar`): "o pedido foi confuso, depois de pedir 6 frascos sugeriram que idosos deviam pedir 9". Era a 1ª mensagem daquela conversa, então o modelo não viu a reclamação de cobrança da 743329. Sozinha, a frase cai no critério de Confiança do catálogo ("o vídeo disse para comprar mais frascos depois da compra"). Ver C6 e C9.
     - "Motivo não declarado" veio da única mensagem da cliente no SMS (743714): "só aceito reembolso total, vou devolver tudo". O contexto dessa conversa era só essa mensagem, sem o motivo dito nas outras duas. Ver C5 e C9.
  2. **Trocou de motivo depois da oferta = sim.** Consequência do item 1: depois da 1ª oferta, a marca passou de Confiança para Cobrança e de Cobrança para Não declarado.
  3. **Informou devolução = sim** (A10, P = 0,62, faixa `indefinido`), da mensagem "I am RETURNING ALL 3 orders". É intenção, não devolução: ela não disse que devolveu nem deu rastreio ou RMA. Ver C7.
  4. **Não reconhece a compra = sim** (A7, P = 0,86, faixa `alta`), da 1ª mensagem da 743358. Ela reconhece que comprou, só ficou confusa com o upsell. O critério da A7 já diz que isso é "não". Erro do sensor. Ver C7.
- **Irritação de saída:** no banco está certa (calma, satisfeita). A satisfação vai de 0 a 4 e a irritação de 0 a 10: um "3" na satisfação parece ruim, mas é "satisfied". Ver C8.
- **Rótulos para o gabarito:** A7 da mensagem 6383610 = não; A10 da mensagem 6389263 = não; A12 da mensagem 6383610 = Cobrança & Preço.

## 003 · 736346 (caso 743247): rodadas e valor da 1ª oferta

- **Caso:** 743247 (conversa 736346, Customer CS, e-mail). Cliente da Austrália, BreathiZen 3 frascos, US$ 227,70 = US$ 207,00 + 10% de GST. Pediu para cancelar porque não percebeu que era em dólar. Sumiu depois das ofertas.
- **O que a agente fez:** três e-mails com oferta, sem resposta da cliente no meio:
  1. 25/09: reembolso parcial de **US$ 20,70** (10% de US$ 207);
  2. 27/09: reembolso parcial de **US$ 31,05** (15% de US$ 207);
  3. 28/09: a mesma de US$ 31,05, de novo.
- **O que o motor gravou:** 1 rodada, trajetória só com a de US$ 31,05, a **13,64%**. As três mensagens foram marcadas como oferta (B1 = sim) e os três valores foram extraídos certos.
- **Certo (Gabriel):** 2 rodadas (10%, depois US$ 31,05); a 3ª é reforço.
- **Causa:**
  1. Regra em `motor/regras/negociacao.py`: "ofertas diferentes seguidas sem mensagem do cliente no meio são UMA rodada, e a última substitui as anteriores (inclusive na trajetória)". A oferta de 10% foi substituída pela de US$ 31,05. Ver C10.
  2. O percentual da oferta em dólar é `valor ÷ valor em jogo` (`motor/extrato.py::_pc`), e o valor em jogo vem **com imposto** (US$ 227,70). A agente calcula sobre o preço sem imposto (US$ 207): 31,05 ÷ 227,70 = 13,64%, contra os 15% oferecidos. Ver C11 (descartada: o percentual fica sobre o valor com imposto).

## 004 · 744973: compra pela PagAmerican, reembolso nunca confirma

- **Caso:** 751968 (conversa 744973, SMS, 29/09). Cliente comprou SodaPeak **pela PagAmerican, pedido #206596** (escrito na 1ª mensagem). Pediu reembolso (mudou de ideia), recusou 10%, aceitou US$ 50. A agente disse que o estorno foi processado.
- **O que o motor gravou:** caso sem pedido (`sem_chave`), resultado `aceitou_aguardando_banco`. Sem pedido ligado, nenhum evento do banco pode confirmar o estorno: o caso fica no alerta para sempre.
- **Causa (verificada no Athena):**
  1. O motor só procura pedido em BuyGoods, ClickBank e Cartpanda (`motor/fontes/lake.py::pedidos_por_chaves`). PerfectPay e PagAmerican esperam o DH-09 (spec 001, `research.md`). Ver C12.
  2. Mesmo no escopo, o pedido não está no lake: a carga da PagAmerican na silver parou em 27/09 18:57, com a última venda em 26/09 23:17 (pedido 203070). O #206596 é posterior. Ver A2.
  3. Caso sem pedido entra como "aceitou, aguardando o banco" mesmo sem ter como o banco confirmar. Ver C13.
- E-mail e telefone do contato não acham cliente no lake em nenhuma plataforma (conferido no Athena).
- **Gabriel (01/10):** neste caso tem que esperar a PagAmerican entrar no lake (A2).

## 005 · 744937: pedidos no lake, mas nenhum ligado ao caso

- **Caso:** 751932 (conversa 744937, Customer CS, e-mail, 29/09 19:51). "Estou devolvendo 24 frascos fechados de Lipo Flow para reembolso total." Aceitou 35%. Depois a agente disse que não conseguiu estornar porque os pedidos "foram cancelados direto no banco do cartão".
- **O que o motor gravou:** caso sem pedido (`sem_grupo_na_janela`), resultado `aceitou_aguardando_banco`. Fica no alerta para sempre (C13).
- **O que a agente escreveu (30/09 14:56):** "seus pedidos SodaSlim estão cancelados e totalmente reembolsados", com os três estornos de 23/08: US$ 384,80, US$ 288,15 e US$ 335,36. São exatamente os pedidos `ANHZ3LUQ`, `ANHZ3LUY` e `ANHZ3LUU`. A mensagem não traz o código, só os valores.
- **Campos da conversa no Chatwoot:** `order_number` = "ANHZ3LUY, ANHZ3LUU, ANHZ3LUQ", produtos SodaSlim, plataforma Buygoods, data do reembolso 23/08, e-mail do cliente. Ver C16.
- **O que o lake mostra:** a cliente tem 6 pedidos nos 60 dias antes do contato. Os 3 SodaSlim de 23/08 foram estornados por inteiro em 23/08. Os de 28/09 têm Lipo Flow (o produto que a cliente cita): `A3MZ95LR` (SugarReset + upsells, um deles Lipo Flow 9 frascos) e `A7FZ3AL4` (Lipo Flow 6 frascos). **Todos os pedidos de 28/09 foram estornados por inteiro no próprio 28/09, ~14:45** (BuyGoods, motivo "DidNotReceiveProduct"), antes da 1ª mensagem. No lake é estorno, não chargeback. Com o pedido ligado, o resultado certo seria "Reembolsado, sem oportunidade" (spec 002, FR-010d).
- **Causa (simulada com o Jev, 01/10):** o e-mail achou a cliente. Com vários pedidos na janela, cada um vai para a pergunta "esta conversa trata deste pedido?" e só entra com P ≥ 0,5:

| Pedido | Produtos | P(sim) hoje | P(sim) com os itens |
|---|---|---|---|
| A7FZ3AL4 | Lipo Flow | 0,46 | 0,47 |
| A3MZ95LR | SugarReset + upsell Lipo Flow | 0,05 | 0,23 |
| ANHZ3LUQ/LUU/LUY | SodaSlim | 0,22–0,26 | 0,21 |
| A7FZ3AKV | SugarReset | 0,05 | 0,05 |

  1. Mesmo vendo a mensagem da agente com os três valores, o Jev deu 0,21–0,26 para cada pedido SodaSlim.
  2. A pergunta mostra ao Jev só o produto principal do pedido (`perguntar_vinculo` em `motor/identificacao/etapa.py`). O Lipo Flow do A3MZ95LR, que era upsell, ficou invisível.
  3. A cliente fala de 24 frascos de Lipo Flow espalhados em mais de um pedido, e a agente trata dos SodaSlim. Perguntando um pedido de cada vez, o Jev fica em dúvida em todos.
  4. Nada passou do corte. A saída de emergência (pedido do produto da caixa) não vale: a caixa é Customer CS, sem produto.
- **Cliente apagado do caso:** como nenhum pedido entrou, o motor tirou a cliente do caso (`dim_caso.id_cliente` vazio) e o histórico de compras não gravou nenhum dos 6 pedidos. Ver C15.
- **Para o time de atendimento:** a agente fez oferta de retenção (35%) em pedidos que já tinham sido estornados por inteiro.

## 006 · 745349: estorno aceito está no lake, mas não na cópia do backfill

- **Caso:** 752349 (conversa 745349, Suporte Web SodaPeak, 30/09 02:24). Pedido BuyGoods `AUQZ5EBW` (citado), US$ 906,82: SodaPeak + AlphaMax (upsell). Duas ofertas (10%, depois US$ 150); aceitou US$ 150 às 02:48.
- **O que o motor gravou:** Ficha sem nenhum estorno, desfecho `sem_estorno`, resultado `aceitou_aguardando_banco`.
- **O que o Athena mostra hoje:**
  - 30/09 02:13: estorno total do upsell AlphaMax, US$ 190,70 com imposto ("OrderedByMistake"), **11 minutos antes da 1ª mensagem**;
  - 30/09 03:14: estorno parcial de US$ 150,01 com imposto ("PartialRefundSavedSale"), o combinado na conversa.
  - Com isso, o resultado certo é "Manteve com desconto", e o upsell estornado antes do contato.
- **Causa (verificada nos snapshots do Iceberg):** a carga de estornos da BuyGoods estava atrasada (ver `docs/achados-dados/2026-09-30-atendimento-estorno-informado-errado.md`: parou em 29/09). Os estornos de 30/09 só entraram na silver em **01/10 às 22:54 UTC**. A cópia local do lake do backfill foi tirada às 22:49 UTC. Ver A4.

---

# Correções propostas

Cada correção junta os casos que ela resolve. Os limites marcados "a decidir" são do Gabriel. O que já foi aplicado está na seção [Aplicação](#aplicação-registro-de-desenvolvimento).

## C1 · Achar o cliente por e-mail e telefone juntos

**Casos:** 001. **Status:** decidida (Gabriel, 01/10). **Aplicada (01/10)**: ver [Aplicação](#aplicação-registro-de-desenvolvimento). Efeito colateral a decidir: [T091](#a-decidir-depois-da-aplicação).
- Decidido: buscar sempre por e-mail **e** telefone, não um ou outro (itens 1 e 2 abaixo).
- Decidido: trava contra telefone lixo (10 dígitos ou mais, até 3 e-mails por telefone).
- Decidido: o passo a passo abaixo, inclusive o passo único (item 3).
- Decidido: e-mails diferentes com o mesmo telefone (até o limite) são a mesma pessoa e deixam de ser `ambiguo`.

**Hoje** (`motor/identificacao/match.py::resolver_cliente`): o motor tenta o e-mail do contato. Se acha, para ali. O telefone só é usado quando o e-mail não acha nada, e só o telefone do contato do Chatwoot.

**Proposta:**
1. Usar o e-mail **e** o telefone do contato, sempre os dois.
2. Com o cadastro achado, pegar o telefone dele **no lake** e juntar os outros `id_cliente` com o mesmo telefone. É isso que pega o e-mail digitado errado na compra, mesmo quando o contato do Chatwoot não tem telefone, como no 001.
3. Um passo só: e-mail → telefone → outros e-mails. Sem continuar em cadeia, para não juntar desconhecidos.
4. Os pedidos dos outros cadastros passam pela janela normal: garantia de 60 dias e pergunta do Jev. No 001, com 2 pedidos, o pedido deixa de ser único: o ClickBank sai (175 dias, fora da garantia) e o BuyGoods (47 dias) vai para a pergunta do Jev.
5. **Histórico de compras da pessoa:** todos os cadastros juntados entram no histórico (`fct_cliente_pedido` e `customer_purchase_history` do Jev). Pedido que não foi ligado ao caso continua aparecendo ali, como contexto. Hoje `motor/historico.py::clientes_dos_casos` só grava o `id_cliente` do caso. Sem ajustar, no 001 o BuyGoods seria ligado à Ficha mas não apareceria no histórico gravado.

**Trava contra telefone lixo:** o telefone `1` está em 4.156 cadastros do lake. Só juntar telefone com 10 dígitos ou mais que esteja em até 3 e-mails. Distribuição no lake local:

| E-mails no mesmo telefone | Telefones |
|---|---|
| 1 | 1.674.404 |
| 2 | 53.165 |
| 3 | 3.475 |
| 4–5 | 572 |
| 6–10 | 94 |
| 11+ | 68 |

**Impacto medido no backfill local (01/10):**
- **~150 casos** de ~13,7 mil com cliente identificado (1,1%) ganhariam pedido de outro cadastro, dentro da garantia. O 001 está entre eles.
- **70** desses estão hoje como `unico_do_cliente`. São o padrão do 001: em 30 deles, o pedido ligado está fora da garantia.
- **73** estão como `citado`. O pedido citado continua; o pedido a mais vai para a pergunta do Jev.
- **9** estão como `na_janela_confirmado`.
- Só 2 casos têm cliente com telefone dividido por mais de 5 e-mails. A trava quase não tira nada.

**Muda a regra do ambíguo (FR-009):** hoje, telefone que leva a 2 e-mails vira `ambiguo`, sem Ficha. Com a C1, até o limite, isso vira a mesma pessoa. Hoje são só 13 casos `ambiguo`.

**Não recomendado:** casar e-mail "parecido" (1 letra de diferença). O risco de juntar pessoas diferentes é alto, e o telefone já pega o caso.

**Onde mexer:** `motor/identificacao/match.py` (as duas chaves juntas) e `motor/identificacao/etapa.py::processar` (expandir pelo telefone do lake antes da janela). `motor/fontes/sql/pedido_destino.sql` já traz `hs_telefone10` por cadastro.

## C2 · Pedido único fora da garantia entra sem checagem

**Casos:** 001. **Status:** descartada (Gabriel, 01/10). A regra fica como está. **Atualizado (02/10):** a compra única conta no histórico todo, não só nos últimos 180 dias: "mesmo que a compra única tenha mais de seis meses, é o pedido que ela quer tratar"; o atendimento trata como fora da garantia.

**Por quê:** se o cliente tem um pedido só e volta a falar com a gente, é desse pedido que ele está falando. No 001 o erro não foi a regra: foi o motor não achar o pedido da BuyGoods (C1 e C3). Com o segundo pedido achado, o ClickBank deixa de ser único e sai pela garantia de 60 dias.

**Para referência (backfill local, 01/10):** 754 casos (5,4% dos ~13,9 mil com pedido) estão ligados a um pedido único fora da garantia: 198 entre 61 e 90 dias, 116 entre 91 e 120, 113 entre 121 e 180 e 211 com mais de 180 dias.

## C3 · Código de pedido escrito na conversa é ignorado quando o contato já deu match

**Casos:** 001. **Status:** decidida (Gabriel, 01/10): fazer, só com regex no código, sem LLM. **Aplicada (01/10).**

**Hoje** (`motor/identificacao/etapa.py`):
- `codigos_no_texto` procura no texto só os códigos dos pedidos **do cliente já achado** pelo contato. Código de pedido de outro cadastro (outro e-mail) não é reconhecido.
- A extração por LLM (pedido, e-mail, telefone escritos na conversa) só roda quando o contato **não** dá match.

No 001 o contato deu match pelo e-mail, então nenhuma das duas achou o `AIJZA213`.

**Proposta (sem LLM):** procurar no texto, com uma expressão regular, palavras com cara de código de pedido (8 letras e números) e mandar esses códigos na **mesma** consulta ao lake que já roda para o e-mail e o telefone (`pedido_destino.sql` já aceita `:codigos`). O pedido do código citado entra como `citado`, mesmo sendo de outro cadastro. Custo: nenhuma chamada a mais ao LLM nem ao lake. A extração por LLM continua como está, só quando o contato não dá match.

**Tamanho no backfill local (01/10):** códigos de 8 caracteres com letra e número (padrão BuyGoods/ClickBank) escritos na conversa e que existem no lake. A Cartpanda (código só com número) não foi medida.
- 8.138 casos têm código de pedido escrito. Em 7.780, o pedido citado já está na Ficha.
- **304 casos reais** têm código citado que não está na Ficha: **53** com outro pedido ligado no lugar (padrão do 001) e **251** sem pedido nenhum.
- Escritos pelo próprio cliente são 40 desses casos (34 com outro pedido ligado, 6 sem pedido). O resto foi o agente que escreveu o código.

**Decidido (Gabriel, 01/10):** código escrito pelo agente também vale como citado, igual ao do cliente.

## C4 · `dt_abertura_utc` repete `dt_primeira_msg_cliente_utc`

**Status:** descartada (Gabriel, 01/10). As duas ficam.

As duas datas nascem com o mesmo valor: a 1ª mensagem do cliente na conversa que abriu o caso (`motor/casos.py::cria_caso_por_conversa`). Só se separam quando dois casos se fundem: a primeira mensagem vira a mais antiga dos dois, e a abertura fica a do caso que sobra, que já é o mais antigo. Resultado: diferem em 6 de 19.958 casos no local (no máximo 6 dias) e em nenhum no RDS.

**Proposta:** ficar só com `dt_primeira_msg_cliente_utc` (é o ponto zero das regras) e trocar os dois usos de `dt_abertura_utc` (`motor/pipeline.py`, `motor/__main__.py`) por ela.

## C5 · "Motivo não declarado" só entra na trajetória se for o único motivo

**Casos:** 002. **Status:** decidida (Gabriel, 01/10): "Motivo não declarado" só existe quando não há motivo para encaixar; não pode vir antes nem depois de um motivo de verdade. **Aplicada (01/10).**

**Hoje** (`motor/regras/motivo.py::trajetoria_motivo`): a trajetória junta a A12 de cada mensagem do cliente e só pula `nenhum`. Quando a marca não acha motivo no contexto que recebeu (no 002, a única mensagem do SMS, sem as outras conversas: ver C9), ela dá "Motivo não declarado", que entra na trajetória depois do motivo de verdade e conta como troca de motivo depois da oferta.

**Proposta:** tratar "Motivo não declarado" como `nenhum` na trajetória e na troca de motivo, e só gravar "Motivo não declarado" quando o caso não tiver nenhum outro motivo. `motor/fechamento.py` já tem `A12_SEM_MOTIVO = {"nenhum", "Motivo não declarado"}` para isso, mas a trajetória não usa.

**Tamanho no backfill local (01/10):**
- 1.702 casos têm "Motivo não declarado" junto com outro motivo na trajetória; em 463 ele vem depois de outro motivo.
- "Trocou de motivo depois da oferta" cai de 2.740 para 2.293 casos.

**Descartado (Gabriel, 01/10):** contar só as marcas com faixa `alta`. Troca de motivo de verdade tem que continuar aparecendo; o que precisa é corrigir a causa do erro (C9).

## C6 · Upsell confundido com Confiança & Fraude

**Casos:** 002. **Status:** decidida (Gabriel, 01/10). **Aplicada (01/10)**: catálogo v3.4.

**Hoje** (catálogo v3.3, A12, critério de Confiança & Fraude): "desistiu logo depois de comprar porque o vídeo disse para tomar 2–3 doses por dia ou **comprar mais frascos** (a oferta mudou depois da compra)". O critério de Arrependimento repete a regra. No 002 a cliente disse isso, mas **comprou** os produtos a mais e reclama da cobrança: para o Gabriel, é Cobrança & Preço / Upsell. O fechamento (C1, que lê o caso inteiro) acertou; a marca por mensagem errou.

**Proposta:** separar no critério: se o cliente **comprou** o que o vídeo sugeriu (tem upsell no pedido) e reclama disso, é Cobrança & Preço / Upsell. Confiança & Fraude fica para quem desistiu por causa do vídeo **sem** ter comprado a mais.

## C7 · Sinais errados: "informou devolução" e "não reconhece a compra"

**Casos:** 002. **Status:** decidida (Gabriel, 01/10): ajustar os critérios (itens 1 e 3) e sinal sem confiança fica `indefinido` (item 2). **Aplicada (01/10)**: itens 1 e 3 no catálogo v3.4, item 2 na regra.

1. **Informou devolução (A10):** "I am RETURNING / I will return" é intenção, não devolução. Proposta: o critério da A10 diz que intenção ou ameaça de devolver é "não"; só vale "sim" quem diz que já mandou de volta ou dá rastreio/RMA.
2. **Sinal com faixa `indefinido` aparece como "sim":** no 002, a A10 deu P = 0,62 (abaixo do corte de 0,65) e o indicador ficou "sim" com faixa `indefinido`. Decidido: a resposta do sinal vira `indefinido` quando a faixa é `indefinido` (`motor/indicadores.py`).
3. **Não reconhece a compra (A7):** P = 0,86, faixa `alta`, contra o próprio critério ("reconhece a compra, mesmo chamando de golpe = não"). Erro do sensor numa pergunta ainda em certificação. Proposta: acrescentar ao critério "confuso com upsell, frascos ou produtos a mais, mas reconhece que comprou = não" e entrar com os rótulos do 002 no gabarito.

## C8 · Satisfação na escala de 0 a 10, como a irritação

**Casos:** 002. **Status:** decidida (Gabriel, 01/10): toda nota de escala fica de 0 a 10. **Aplicada (01/10)**, com os casos já gravados convertidos.

**Hoje:** a irritação (A4) já é 0–10 (média das chances dos 5 níveis ÷ 4 × 10, `motor/indicadores.py`). A satisfação no fim (C13) grava o nível cru de 0 a 4 (`motor/fechamento.py::_nivel`): no 002, "3" quer dizer "satisfied" e parece nota baixa.

**Proposta:** mesma conta da irritação para a C13, com a confiança "±1 nível" que já existe (FR-012). São as duas únicas perguntas de escala do catálogo (A4 e C13). Converter também os casos já gravados.

## C9 · Marca do cliente sem o contexto das outras conversas do caso

**Casos:** 002. **Status:** descartada (Gabriel, 01/10): fica como está. O teste abaixo mostrou que muda muita coisa sem melhora clara; o risco de piorar é maior que o ganho. A trajetória do 002 fica por conta da C5.

**Hoje** (`motor/sensor/etapa.py::marcar`): a mensagem do cliente é marcada lendo a conversa inteira até ela, mas só a conversa dela. Quando o cliente abre várias conversas (e-mail para duas caixas e SMS, no 002), a 1ª mensagem de cada conversa nova é lida sem o que ele já disse nas outras. A marca erra o motivo e a trajetória ganha trocas que não aconteceram. O fechamento (C1), que lê o caso inteiro, acerta.

**Tamanho no backfill local (01/10):**
- 2.505 casos têm marcas de motivo em 2 ou mais conversas.
- Das 8.396 trocas de motivo entre mensagens seguidas, **1.911 acontecem na virada de uma conversa para outra** (61% das trocas nos casos com mais de uma conversa).

**Proposta:** nas perguntas do cliente (bloco A), o contexto passa a ser o caso inteiro até a mensagem: as conversas anteriores do caso, em ordem, marcadas por canal, e depois a conversa atual. A etapa `casos` já roda antes do `sensor`, então o caso é conhecido na hora da marca.

**Ônus (medido no backfill local, 01/10):**
- **Dinheiro: pequeno.** As marcas de todas as mensagens do cliente do backfill custaram US$ 16,38 (74 mil mensagens; corrigido: antes estava US$ 1,90 por erro de soma). No teste, as mensagens afetadas ficaram 28% mais caras: cerca de US$ 1 a mais a cada 30 dias. Remarcar as afetadas custa ~US$ 4.
- **Mensagens afetadas:** 17.975 mensagens do cliente (24,5%), em 3.869 casos. Contexto mediano de ~2,6 mil para ~15,6 mil caracteres (contagem crua, antes de tirar o texto citado dos e-mails).
- **Caso muito longo estoura o Jev:** o maior chega a 668 mil caracteres crus. Usar o mesmo corte do fechamento (`motor/fechamento.py::_cortar`: 30 primeiras + 30 últimas mensagens, até 4.000 caracteres cada), que existe porque e-mail com histórico citado já estourou o Jev em 01/10.
- **Tempo:** chamada mais lenta só nessas mensagens; o sensor já roda em paralelo.
- **Muda mais que a trajetória:** todas as perguntas do bloco A dessas mensagens são relidas (pediu reembolso, irritação, sinais etc.). O bloco B (agente) fica como está, com as últimas N mensagens (FR-023).
- **Fusão depois da marca:** caso que se funde depois teve contexto menor. Remarcar as conversas do caso na fusão (poucas chamadas).

**Teste antes/depois (rodado em 01/10, sem gravar nada):** 201 casos com mais de uma conversa (o 002, os 20 com motivo rotulado por humano e 180 sorteados), 866 mensagens afetadas. Cada mensagem foi relida duas vezes: com o contexto de hoje (controle, para medir o ruído do modelo) e com o caso inteiro. Script: `teste_c9.py` (scratchpad da sessão).

| | Hoje | Hoje + C5 | Caso inteiro | Caso inteiro + C5 |
|---|---|---|---|---|
| Trajetória com 2+ motivos | 57% | 51% | 54% | 50% |
| Trocou de motivo depois da oferta | 29% | 27% | 25% | 26% |
| Trocas de motivo na virada de conversa | 124 | 85 | 98 | 75 |
| Motivo de entrada = motivo do fechamento | 72% | 72% | 72% | 73% |

- **O efeito é real:** com o caso inteiro, a resposta muda em 14% das mensagens no motivo (A12), 15% no estágio (A3) e 14% na irritação (A4). Relendo com o mesmo contexto de hoje, muda só 3%.
- **Melhora pequena na trajetória:** a C5 sozinha faz a maior parte. Por cima dela, a C9 tira mais 10 trocas na virada de conversa (85 → 75) e quase não mexe no "trocou depois da oferta" (27% → 26%).
- **Contra o gabarito humano, empate:** a marca de motivo das mensagens bate com o motivo rotulado pelo Gabriel em 25% (controle) e 26% (caso inteiro), 140 mensagens de 20 casos. É uma base pequena.
- **Confiança cai:** marcas de motivo com faixa `alta` caem de 34% para 29%.
- **O 002 sai certo:** as três mensagens viram Cobrança & Preço (mas com faixa `indefinido`), e a trajetória fica só Cobrança & Preço, sem troca.
- **Custo:** +28% de tokens nessas mensagens (US$ 0,19 → US$ 0,24 nas 866).

**Leitura:** a C9 muda bastante coisa (motivo, estágio, irritação), mas no agregado não mostrou melhora clara. Falta saber se as mudanças são acertos. Próximo passo antes de decidir: o Gabriel julgar à mão ~30 mensagens em que as duas leituras discordam.

## C10 · Oferta diferente sem resposta do cliente vira rodada nova

**Casos:** 003. **Status:** decidida (Gabriel, 01/10): oferta diferente é rodada nova, mesmo sem resposta do cliente no meio; a mesma oferta repetida continua sendo reforço. **Aplicada (01/10).**

**Por quê:** é comum o agente subir a oferta no silêncio (10%, sem resposta; 15%, sem resposta; 20%) e o cliente responder justo na rodada que agradou. Substituir apaga esse escalonamento.

**Hoje** (`motor/regras/negociacao.py`, regra herdada da prova `motor/prova/por_mensagem.py::derivar`): oferta diferente sem mensagem do cliente no meio substitui a anterior na mesma rodada e some da trajetória.

**Proposta:** toda oferta diferente da anterior abre rodada nova e fica na trajetória. Reforço (mesma oferta) não muda.

**Tamanho no backfill local (01/10):** 1.979 dos 7.862 casos com oferta (25%) têm pelo menos uma substituição. Nesses casos, as rodadas sobem de 2,28 para 3,70 em média.

**Cuidado na implementação:** a regra antiga pode estar escondendo ruído: a mesma oferta lida com tipo ou valor um pouco diferente vira "oferta diferente". Antes de aplicar, conferir à mão uma amostra desses 1.979: quantos são aumento de oferta de verdade (como no 003) e quantos são a mesma oferta lida diferente.

## C11 · Percentual da oferta sobre o valor sem imposto

**Casos:** 003. **Status:** descartada (Gabriel, 01/10): o percentual continua sobre o valor com imposto.

**Hoje** (`motor/extrato.py::_pc`): oferta em dólar → `valor ÷ valor em jogo com imposto`. No 003: 31,05 ÷ 227,70 = 13,64%. A agente ofereceu 15% sobre US$ 207, o preço sem imposto (10% de GST).

**Tamanho:** desde agosto, 61% das vendas da BuyGoods, 53% da Cartpanda e 100% da ClickBank têm imposto, em média 6–8% do preço. Toda oferta em dólar nesses pedidos sai com percentual menor, e pode cair na faixa de valor de baixo (`cat_faixa_oferta`).

**Proposta:** percentual da oferta em dólar = `valor ÷ valor em jogo sem imposto`, a mesma base da agente. O valor em jogo com imposto continua igual para o dinheiro (spec 002). Oferta dita em percentual ("10%") não muda.

## C12 · PagAmerican (e PerfectPay) no escopo do motor

**Casos:** 004. **Status:** esperar o lake (Gabriel, 01/10: "faz parte do lake, tem que esperar"; é o DH-09 da spec 001 e o A2).

**Hoje:** só BuyGoods, ClickBank e Cartpanda. As duas estão na silver (`fct_transacoes`): PagAmerican com 848 linhas em setembro (até 26/09), PerfectPay com 137 em agosto.

**Tamanho no backfill local (01/10):** 159 casos citam PagAmerican na conversa: 130 estão sem pedido e 29 estão ligados a um pedido de outra plataforma (conferir se é o certo). Só 2 citam PerfectPay.

**Proposta:** incluir `pagamerican` (e `perfectpay`, se o Gabriel quiser) na lista de plataformas da busca. O código do pedido da PagAmerican é só número (ex.: 206596): a regex da C3 precisa aceitar esse formato para essa plataforma.

## C13 · "Aceitou, aguardando o banco" em caso sem pedido

**Casos:** 004. **Status:** descartada (Gabriel, 02/10): fica como está; com o "aguardando o banco" de hoje já dá para ver esses casos e investigar se o problema é o lake ou a identificação.

**Hoje:** o resultado do pedido de reembolso vira `aceitou_aguardando_banco` quando o cliente aceita, tenha o caso pedido ligado ou não. Sem pedido, o banco nunca confirma, e o alerta (spec 002, FR-010a: "a meta é tender a zero") fica com casos que nunca vão sair dele.

**Tamanho no backfill local (01/10):** dos 881 casos em `aceitou_aguardando_banco`, **337 (38%) não têm pedido**. 24 deles citam PagAmerican ou PerfectPay.

**Proposta:** separar esses casos num resultado próprio (ex.: "aceitou, sem pedido identificado"), fora do alerta de "aguardando o banco", para o alerta só mostrar o que o banco ainda pode confirmar.

## C14 · Na dúvida do Jev, entram todos os pedidos da janela

**Casos:** 005. **Status:** decidida (Gabriel, 01/10). **Aplicada (01/10)**; dúvida de interpretação em [A decidir depois da aplicação](#a-decidir-depois-da-aplicação).

**Hoje** (`motor/identificacao/janela.py` + `etapa.py::perguntar_vinculo`, spec 001 FR-011): com mais de um pedido nos 60 dias e nenhum citado, cada um entra só se o Jev disser P ≥ 0,5 para "esta conversa trata deste pedido?". A pergunta mostra só o produto principal. Se nada passa, entra só o pedido do produto da caixa do Chatwoot (`caixa_padrao`); sem produto na caixa, o caso fica sem pedido.

**Decidido:**
1. Código citado continua entrando direto (com a C3 e a C16).
2. Sem código, a pergunta do Jev continua, agora com todos os itens do pedido (principal, upsell, downsell), não só o principal.
3. **Se nenhum pedido passar do corte, entram todos os pedidos da janela de 60 dias**, no lugar do pedido do produto da caixa. Motivo (Gabriel): todo esse dinheiro está em jogo e pode ser disputado; se a pessoa fez 7 ou 10 compras na janela, todas contam.

**Tamanho no backfill local (01/10):** dos 399 casos reais `sem_grupo_na_janela` com e-mail, 180 têm pedido nos 60 dias antes do contato e o Jev recusou todos: esses passam a ter pedido. Hoje `caixa_padrao` decide 1 caso só.

## C15 · Cliente achado continua no caso, com histórico de compras, mesmo sem pedido ligado

**Casos:** 005. **Status:** decidida (Gabriel, 01/10: "era para estar registrado no banco"). **Aplicada (01/10).**

**Hoje** (`motor/identificacao/etapa.py::gravar`): quando nenhum pedido entra, o motor grava `dim_caso.id_cliente = NULL`. O histórico de compras (`motor/historico.py::clientes_dos_casos`) só grava cliente que está no caso: a cliente achada pelo e-mail some, junto com todas as compras dela.

**Tamanho no backfill local (01/10):** os 414 casos reais `sem_grupo_na_janela` estão sem cliente e sem histórico.

**Proposta:** o caso guarda o cliente achado (`id_cliente`) mesmo sem pedido ligado, e o histórico grava as compras dele. Com a C14, `sem_grupo_na_janela` passa a ser só quem não tem nenhum pedido nos 60 dias.

## C16 · Usar os campos da conversa do Chatwoot (nº do pedido, e-mail, plataforma)

**Casos:** 005. **Status:** decidida (Gabriel, 01/10: usar para identificar e enriquecer o cliente). **Aplicada (01/10)**, itens 1, 2 e 4; o item 3 (plataforma) espera a C12.

**O que existe:** a conversa do Chatwoot tem campos personalizados ("Informação da conversa"), preenchidos em quase todas as conversas (não se sabe se por automação ou pelo agente): `order_number`, `customer_email`, `plataforma_de_vendas`, `produtos`, `data_do_reembolso`, `data_limite_garantia`, `tipo_de_retencao_de_reembolso`. O motor não lê nenhum, e a cópia local do Chatwoot (backfill) nem trouxe a coluna `custom_attributes`.

**Tamanho (conversas do backfill, campos lidos no Chatwoot de produção, 01/10):**
- `customer_email` em 19.949 conversas, `order_number` em 19.118, `plataforma_de_vendas` em 19.062.
- Casos reais sem pedido: 5.473. Desses, 3.107 têm nº de pedido no campo e **785 têm um nº que existe no lake**.
- 1.629 casos têm no campo um e-mail **diferente** do e-mail do contato (294 deles sem pedido).

**Proposta:**
1. `order_number` (pode ter vários, separados por vírgula) entra como código citado: mesma busca e mesma regra da C3.
2. `customer_email` entra como mais uma chave de e-mail, junto com a do contato (mesma lógica da C1).
3. `plataforma_de_vendas` ajuda a achar pedido de plataforma fora do escopo (C12).
4. Ler `custom_attributes` em `motor/fontes/chatwoot.py::conversas` e incluir a coluna no recorte do Chatwoot (`scripts/recorte_chatwoot.py`).

**Cuidado:** o campo é anotação, não verdade. No 005 ele lista os pedidos SodaSlim, e a cliente fala de Lipo Flow. Como código citado, entra; o dinheiro continua vindo do lake.

---

# Achados laterais (a investigar)

- **A1 · 560 casos reais sem pedido e sem motivo.** Entrou no resumo como caso a resolver (Gabriel, 01/10). Não têm Ficha e estão com `cd_motivo_sem_pedido` nulo: o certo seria `sem_chave`, `ambiguo` ou `sem_grupo_na_janela`. Em 240 deles há código de pedido do lake escrito na conversa. Achado ao medir a C3 (backfill local, 01/10). **Diagnóstico (01/10, 630 casos com a regra do A3):** nenhum tem mensagem do cliente: só e-mails do agente, de 1 ou 2 mensagens (585 na Customer CS, 43 na PayReversal). Lendo o texto: **479 são iniciativa nossa** (confirmar endereço antes de enviar, entregar bônus / 3D Plan, aviso da transportadora, aviso de estorno, "responda só neste e-mail para centralizar o suporte"); **151 respondem um pedido que o cliente fez fora desta conversa** ("recebemos seu pedido sobre os bônus"), quase sempre por telefone ou formulário: só 62 deles têm conversa do cliente no Chatwoot a até 7 dias, e essa conversa já é um caso real à parte. Sem texto do cliente não há o que classificar (motivo, pedido de reembolso). Por que entram como reais: a regra de caso real só tira etiqueta de lixo (spam, duplicado…); estes não têm nenhuma. A Ficha só roda a partir da 1ª mensagem do cliente, por isso ficam sem motivo. **Recomendação:** caso sem nenhuma mensagem do cliente não é caso real; se o cliente responder depois, o caso vira real sozinho. Gabriel (01/10): "se a gente iniciou a conversa, nem é caso real"; falta o ok final.
- **A2 · Carga da PagAmerican parada desde 27/09.** Na silver (`fct_transacoes`, `cd_gateway = 'pagamerican'`), a última venda é de 26/09 23:17 (pedido 203070) e a última carga, de 27/09 18:57. O pedido #206596 do caso 004 é posterior. Levar ao Davi (time de Dados). Achado no caso 004 (01/10).
- **A4 · Cópia local do lake sem os estornos da BuyGoods de 30/09.** A cópia (`~/gex-lake-local`, `scripts/recorte_lake.py`) foi tirada em 01/10 às 22:49 UTC. A silver recebeu os estornos atrasados da BuyGoods às 22:54 UTC (de novo às 01:04 de 02/10). Estornos da BuyGoods na cópia × no Athena: 28/09 2.803 × 2.931; 29/09 2.843 × 2.958; **30/09 10 × 2.791**; 01/10 0 × 21. Cartpanda e ClickBank batem. Há ~150 casos de 28/09 a 01/10 com pedido BuyGoods em `aceitou_aguardando_banco`, muitos provavelmente só por isso. **Fazer:** refazer a cópia de `fct_eventos_pos_venda` (e `fct_transacoes`) e reprocessar a Ficha e o dinheiro, combinando com a sessão que está reprocessando (a troca dos arquivos no meio de um reprocesso mistura dados). Achado no caso 006 (01/10). **Aplicado (01/10):** cópia de `fct_eventos_pos_venda` e `fct_transacoes` refeita (BuyGoods 30/09: 10 → 2.791 estornos). Comparando, pedido a pedido ligado a caso, os eventos do lake com os gravados na Ficha: 630 pedidos BuyGoods de 562 casos tinham evento a mais no lake. Ficha e Extrato refeitos (US$ 0,04): 168 saíram de "aceitou, aguardando o banco" para "manteve com desconto", 74 de "sumiu" para "reembolsado", 59 de "sumiu" para "abriu disputa", 53 de "sumiu" para "manteve com desconto". Caso 006: "manteve com desconto". Expôs o A5.
- **A3 · Caso real decidido só pela conversa-âncora.** O caso 002 (750308) tem 3 conversas: a âncora, na Customer CS, tem a etiqueta `duplicado` (a cliente escreveu para duas caixas), e as outras duas (Flash Burn e SMS) são reais. O motor decide "caso real" pela âncora (`motor/pipeline.py` encerramento, `motor/identificacao/etapa.py` nova tentativa e busca contínua, `motor/casos.py`, consultas de medição), então o caso inteiro fica fora. **1.413 casos** estão assim (1.405 com `duplicado` na âncora), 7,8% a mais que os 18.209 reais de hoje. A spec 001 (US1 cenário 5) define a etiqueta de lixo na conversa, não diz o que vale para o caso. Achado ao medir a C5 (01/10). **Decidido (Gabriel, 01/10): caso real = alguma conversa do caso é real** ("muitos clientes abrem várias conversas; não dá para eliminar o cliente inteiro"). **Aplicado:** ver Aplicação.
- **A5 · Relógio do dinheiro cego para carga atrasada da silver.** O relógio do dinheiro (FR-043) e a busca contínua do pedido (FR-041) pegam o que entrou no lake depois da marca d'água, e a marca é o `_extracted_at` (hora da extração na origem). Não há coluna com a hora em que a linha chegou à silver. Quando a silver atrasa, a linha chega com `_extracted_at` antigo: os estornos da BuyGoods de 30/09 entraram em 01/10 22:54 UTC com `_extracted_at` de 01/10 00:19, antes da marca (06:31). Nenhum dos dois os veria, nunca: só os casos com mensagem nova (a Ficha relê o pedido inteiro). **Aplicado (01/10):** a cada ciclo o motor conta as linhas por plataforma e dia em eventos e transações (`motor/fontes/sql/contagem_por_dia.sql`, 0,1 s) e compara com o ciclo anterior (`ctl_lake_contagem`, migration 0022, `motor/contagem_lake.py`). Dia cuja contagem mudou = dado novo: os pedidos com evento nesse dia passam pelo relógio do dinheiro e os comprados ou com evento nesse dia entram na busca contínua, qualquer que seja o `_extracted_at`. A marca d'água continua valendo para o resto. Achado no caso 006 (01/10).
- **A6 · Resultado da Ficha dependia do lote.** A busca no lake ia de "1ª mensagem mais antiga do lote − 180 dias" até hoje (`JANELA_BUSCA_DIAS`, limite técnico do código, não está em nenhuma spec). O mesmo caso achava ou não um pedido antigo conforme os outros casos que caíam no mesmo lote: ao refazer a Ficha com lotes diferentes (etapa 14), 229 casos perderam o pedido, 176 deles porque o pedido ligado antes tinha mais de 180 dias e só aparecia por sorte do lote (ex.: 712034, Cartpanda de 08/01 num caso de 21/08). E o cliente com compras só antigas nem era achado (virava "sem chave"), contra a C15. **Aplicado (01/10):** a busca cobre o histórico todo (desde jan/2025, como a busca contínua e o histórico de compras), então o cliente é sempre achado; os 180 dias passam a valer por caso (da 1ª mensagem do caso) para pedido NÃO citado; citado entra com qualquer idade (regra que já existia). O "pedido único do cliente" olha os pedidos desses 180 dias. Achado ao medir a etapa 14 (01/10).

---

# Aplicação (registro de desenvolvimento)

Feito pela sessão de implementação, no backfill local (MySQL 53306, cópias de 01/10). Tarefas na spec 002, fase 13 (`specs/002-correcoes-pos-backfill/tasks.md`, T080–T092). Testes: `uv run pytest tests/unit` (279 verdes).

| Correção | Status | Onde mexeu | Reprocesso no backfill | Resultado medido |
|---|---|---|---|---|
| C1 · e-mail e telefone juntos | resolvido | `motor/identificacao/match.py` (`resolver_cliente`), `motor/identificacao/etapa.py` (`resolver_contatos`, expansão pelo telefone do lake, `IndiceLake.telefone_juntavel`), `pedido_destino.sql` (`fl_telefone_10dig`, `qt_clientes_telefone`), `scripts/recorte_lake.py` (`cli_tel`), migration 0020 (`fct_caso_cliente`), `motor/historico.py` | etapa 11: simulação sem IA em 18.209 casos reais, Ficha refeita nos 654 afetados (US$ 0,03) | 204 casos ganharam outro cadastro da pessoa (157 pelo telefone do lake, 60 pelo telefone do contato); 2 deixaram de ser ambíguos. **10 perderam o pedido** (ver abaixo) |
| C3 · código escrito na conversa | resolvido | 1ª consulta ao lake leva os códigos do padrão de todo caso; sem match pelo contato, o código acha o cliente sem chamar a extração por LLM; pedido de outro cadastro entra só ele, como citado | junto com a C1 (etapa 11) | 386 casos agora acham o cliente pelo código sem LLM (antes pela extração); 62 trouxeram pedido de outro cadastro; caso 001 certo |
| C5 · "não declarado" na trajetória | resolvido | `motor/regras/motivo.py` | etapa 7 (remontar todos, sem IA) | casos reais: "não declarado" junto com outro motivo 1.383 → 0; trajetória com 2+ motivos 4.488 → 3.614; "trocou de motivo depois da oferta" 2.525 → 2.112. Caso 002: só Cobrança, sem troca |
| C6 · upsell × Confiança | resolvido | catálogo v3.4 (`scripts/gera_catalogo_v34.py`): A12 e C1 | etapa 12: A12 relida nas 4.276 marcas Confiança; motivo (C1 + C2) relido em 993 casos | amostra de 100 marcas Confiança: 3% mudam com o critério novo (2 para Cobrança) |
| C7 · sinais | resolvido | itens 1 e 3: catálogo v3.4 (A10, A7); item 2: `max_sim` em `motor/indicadores.py` | etapa 12: A7/A10 relidas nas marcas "sim" (`remarcar` em `motor/sensor/etapa.py`, só as perguntas mudadas); item 2 na etapa 7 | A10: 8% dos "sim" viram "não" pelo critério novo. **A7: as marcas antigas ainda eram da definição da v3** (antes da reescrita da v3.1, que nunca foi aplicada às marcas do backfill): ~70% dos "sim" viram "não". Casos reais com "não reconhece a compra" = sim: 2.539 → 793. Item 2 (sinal indefinido): 312 "pediu reembolso" e 790 "não reconhece" foram para `indefinido`; nos 9 sinais, 4.932 respostas de baixa confiança deixaram de aparecer como sim/não |
| C8 · satisfação 0–10 | resolvido | `escala_0a10` em `motor/indicadores.py`, `satisfacao_0a10` em `motor/fechamento.py` | conversão sem IA: 15.181 casos pela distribuição, 4.139 pelo nível, histórico ×2,5 | caso 002: 7,5 de 10 |
| C10 · rodada nova sem resposta | resolvido | `motor/regras/negociacao.py` | etapa 7 | 1.712 dos 7.038 casos com oferta mudaram de número de rodadas; média 2,22 → 2,57. Caso 003: 2 rodadas (US$ 20,70 e US$ 31,05) e 1 reforço |
| Casos grandes demais (pedido de 01/10) | resolvido | `_decidir` em `motor/fechamento.py` relê com 40, 20 e 10 mensagens; falha de caso fundido se resolve sozinha | 63 falhas abertas: 5 relidas (US$ 0,01), 58 eram de casos que sumiram em fusões | 0 falhas abertas |
| A3 · caso real = alguma conversa real | resolvido | `motor/caso_real.py` (regra única), visão `vw_caso_real` (migration 0021); `motor/pipeline.py` (encerramento), `motor/identificacao/etapa.py` (nova tentativa, busca contínua), `motor/casos.py`, `motor/reprocesso_002.py`, scripts de medição e `docs/consultas/visao_geral.sql` | etapa 13: só os 1.413 casos que passaram a ser reais — Ficha de quem nunca foi fichado, C1/C3 (59 afetados), motivo Confiança relido (93), encerramento lido nos encerrados sem leitura (US$ 0,22) | casos reais 18.209 → 19.622; dos 1.123 encerrados que passaram a ser reais, 1.119 agora têm "por que perdeu" e satisfação (antes, 3). Caso 002: satisfação 7,35, "manteve com desconto" |
| A4 · cópia do lake sem os estornos de 30/09 | resolvido | `scripts/recorte_lake.py` (eventos e transações) | 562 casos com evento a mais no lake refeitos (US$ 0,04) | 168 "aguardando o banco" → "manteve com desconto"; caso 006 certo |
| A5 · relógio cego para carga atrasada | resolvido | `contagem_por_dia.sql`, `eventos_dos_dias.sql`, `motor/contagem_lake.py`, migration 0022, `_dinheiro`/`_buscar_pendentes` em `motor/pipeline.py`, `buscar_pendentes` em `motor/identificacao/etapa.py`; testes em `tests/unit/test_contagem_lake.py` | base da contagem gravada (2.625 dias × plataforma) | estorno atrasado como o de 30/09 passa a ser visto no ciclo seguinte à chegada |
| C14 · na dúvida, todos da janela | resolvido | `pedido_destino.sql` (itens do pedido), `perguntar_vinculo` (`line_items`), `aplicar_janela` (`na_duvida_todos` no lugar de `caixa_padrao`), migration 0023 | etapa 14: Ficha refeita em todos os casos reais com mensagem do cliente (18.992 casos, US$ 3,17) | 134 pedidos entram por `na_duvida_todos`; "sem pedido na janela" 449 → 389. Caso 005: Lipo Flow A7FZ3AL4 confirmado com os itens (0,46 → 0,52) |
| C15 · cliente fica no caso sem pedido | resolvido | `gravar` em `motor/identificacao/etapa.py` (`dim_caso.id_cliente` mantido); histórico pelos cadastros da pessoa (`fct_caso_cliente`) | etapa 14 | os 389 casos sem pedido na janela têm o cliente e o histórico; histórico de compras: 15.451 clientes, 22.143 pedidos (antes 12,3 mil e 17,3 mil) |
| C16 · campos da conversa do Chatwoot | resolvido | `motor/fontes/chatwoot.py` (`custom_attributes` → `atributos`, só em memória), `scripts/recorte_chatwoot.py --atributos` (só a coluna, sem mensagens novas: 32.003 conversas), `casos_do_ciclo` (e-mail do campo = mais um contato; nº do pedido = código citado), chave `campo_conversa`, busca contínua com as chaves do campo | etapa 14 | 1.010 pedidos citados pelo campo; "sem chave" 4.390 → 4.147. Caso 005: os 3 SodaSlim entram como citados |
| A6 · resultado dependia do lote | resolvido | `processar` (busca desde jan/2025, `DESDE_HISTORICO`), `montar_ficha` (180 dias por caso para pedido não citado), pergunta de vínculo com o corte de caso grande (`decidir_com_corte`) | etapa 14 refeita | caso 712034: cliente achado, sem pedido (o único tem 225 dias), histórico gravado |
| **Total da etapa 14** (C14, C15, C16, A6) | | | 18.992 casos reais com mensagem do cliente, US$ 3,17, 0 falhas | com pedido 14.150 → 14.452 (501 ganharam, 199 perderam: 197 porque a compra mais recente do cliente tem mais de 180 dias, o A6; o cliente fica no caso); "aguardando o banco" 696 → 655; em jogo US$ 7,09 mi → 7,61 mi; casos com 2+ pedidos 1.799 → 2.090 |

Custo do dia na aplicação: ~US$ 2,70 (etapa 12: US$ 2,59; etapa 11: US$ 0,03; amostras de teste: US$ 0,12).

## A decidir depois da aplicação

**Decidido em 02/10 (Gabriel) e aplicado:**
- **A1 / T092:** conversa só nossa, sem nenhuma mensagem do cliente, **não é caso real** (`motor/caso_real.py`, visão `vw_caso_real` na migration 0024). Se o cliente responder depois, vira real sozinho. Casos reais 19.622 → 18.992.
- **T091 (compras só antigas):** sem compra nos 60 dias e com várias antigas, o Jev recebe a pergunta de vínculo em todas; entra a que ele confirmar (`confirmado_antigo`); sem confirmação, **entra a compra mais recente** (`mais_recente`). Caso 718096: MemoCept com 97%.
- **C2 (compra única):** conta no **histórico todo**: a única compra entra mesmo com mais de 6 meses, como fora da garantia (`unico_do_cliente`). Caso 712034: compra de 225 dias entra. "Única" = a única até a 1ª mensagem do cliente (compra feita depois do contato não conta).
- Reprocesso dos 1.583 casos afetados (sem pedido com cliente + compra única), US$ 0,08: **332 passaram a ter pedido**; 60 entraram por `confirmado_antigo` e 108 por `mais_recente`. Regras em `motor/identificacao/janela.py` (c, e), migration 0025.
- **C13:** descartada, fica como está.
- **C16:** já estava aplicada (campos da conversa do Chatwoot: nº do pedido e e-mail).
- **C14 com pedido citado (item 3):** compra feita **até 7 dias antes ou depois da citada entra junto** (`perto_do_citado`, `aplicar_janela` regra a2, migration 0026): o cliente cita um código, mas fala da compra como um todo (ex.: outro produto comprado um dia depois). Mais longe que isso é outra leva e segue as regras normais (só entra se o Jev confirmar). Toda compra continua no histórico de compras da pessoa de qualquer jeito; a regra só decide o dinheiro do caso. Reprocesso: 318 casos, **422 compras entraram em 297 casos** (US$ 145 mil em jogo), US$ 0,003.

**Ainda a decidir:**
- **C12:** esperar o lake (PagAmerican; A2 com o Davi).

**Cenário depois de atualizar as cópias (02/10, lake de 02/10 06:15 UTC, Chatwoot até 02/10 16:20):** 19.431 casos reais; **com pedido 15.212 (78,3%)**; sem pedido 4.219, quase todos (4.158) porque o e-mail, o telefone e os códigos do cliente não estão no lake (plataformas e contas fora da ingestão, com o Davi). 11.399 pediram reembolso; **retenção 26,2%** (manteve com desconto 2.877, manteve a compra 105); sumiu 4.040; reembolsado 1.516; disputa 1.157; em negociação 1.060; aguardando o banco 644 (366 com pedido, 278 sem). Rodada das mensagens novas: 4.881 mensagens, US$ 2,60, 0 falhas; o relógio do dinheiro refez 4.105 casos com dado novo no lake. Histórico de compras: 16.017 clientes, 22.945 pedidos.
