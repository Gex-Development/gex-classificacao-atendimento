# Taxonomia de motivos: análise crítica da v2 e proposta v3

**Data:** 2026-09-29 · **Status:** rascunho para revisão do Gabriel · **Máquina:** `catalogo/v3-rascunho/taxonomia_motivos.yaml`
**Escopo:** motivo de CONTATO (por que o cliente nos procurou), para o Jev (lista fechada, critério curto, sem raciocínio longo).
**Nada foi publicado no banco. `catalogo/v1` e `v2` intactos.**

## Fontes usadas

| Fonte | O que deu |
|---|---|
| `fct_caso_extrato` × `dim_caso` × `dim_conversa` (`fl_caso_real=1`) | 765 casos reais, motivo/submotivo, faixa, trajetória, motivo de entrada |
| `fct_mensagem_marca` A12 (2.433 mensagens) | distribuição por mensagem e pares confundidos (top-1 vs top-2 com margem < 0,30) |
| Cardápio v7 (9.445 conversas) | volume histórico por submotivo |
| Memória `gex-cw-contact-classifier` | taxonomia antiga 12×66, achado Upsell 12,9% |
| `legado/prova/resultado_cliente_motivo.json` + rótulos do Gabriel | 13 discordâncias Jev × gabarito (17/30 acertos no motivo) |
| Chatwoot (só leitura, em memória) | ~110 casos lidos, estratificados por motivo, com viés para `a_confirmar`, e varredura por padrão de texto nos 765 |

Os exemplos abaixo são paráfrases curtas e anonimizadas.

---

## a) Diagnóstico da v2

### a.1 Distribuição hoje (765 casos reais)

| Motivo v2 | Casos | % | % em `a_confirmar`* |
|---|---:|---:|---:|
| Cobrança & Preço | 101 | 13,2 | 64% |
| Devolução em Andamento | 83 | 10,8 | 63% |
| Saúde | 83 | 10,8 | 60% |
| Cancelamento sem motivo declarado | 81 | 10,6 | 47% |
| Confiança & Fraude | 77 | 10,1 | 57% |
| Produto Não Funcionou | 70 | 9,2 | 54% |
| Entrega & Logística | 60 | 7,8 | 53% |
| Sem Motivo Identificado | 55 | 7,2 | 15% |
| Arrependimento da Compra | 36 | 4,7 | **67%** |
| Pedido Errado & Kit | 26 | 3,4 | 62% |
| Dúvida & Uso | 26 | 3,4 | 42% |
| **NULL (sem motivo gravado)** | 23 | 3,0 | — |
| Compra & Checkout | 16 | 2,1 | 56% |
| Conta & Comunicações | 16 | 2,1 | 50% |
| Ruído / Não É Cliente | 8 | 1,0 | 50% |
| outro | 4 | 0,5 | 0% |

\* `cd_faixa_min` é a faixa MÍNIMA entre todos os campos do caso, não só a do C1. Serve como sinal de incerteza, não como medida exata da confiança do motivo. No total, 401/765 (52%) estão em `a_confirmar`.

Outros sinais do banco:
- **119 casos (15,6%) trocaram de motivo depois da oferta** (`fl_trocou_motivo_pos_oferta`). Os que mais trocam são Saúde (30), Cobrança (24) e Confiança (20).
- Motivo de entrada "Cancelamento sem motivo" que termina em outro: Confiança 11, Cobrança 8, Arrependimento 7, Saúde 5. Em parte isso é correto (o motivo aparece quando perguntamos). Em parte é objeção à oferta sendo lida como motivo (ver a.4).
- 210 casos não têm motivo de entrada. A primeira mensagem do cliente não declarou motivo.

### a.2 Pares que o modelo confunde (A12, margem top-1/top-2 < 0,30)

| Par | Mensagens | Leitura |
|---|---:|---|
| Cancelamento sem motivo × Devolução em Andamento | 40 | "Devolução" é etapa do processo, não motivo, e colide com todo pedido de reembolso |
| Devolução em Andamento × nenhum | 36 | mesma causa |
| Cobrança & Preço × Devolução | 27 | idem |
| Conta & Comunicações × nenhum | 27 | Conta tem a menor confiança média (0,60) e é um balde vago |
| Confiança × Devolução | 25 | idem |
| Devolução × Saúde | 23 | idem |
| Sem Motivo Identificado × nenhum | 22 | "Sem motivo" e "nenhum" são a mesma coisa para o modelo |
| Cobrança × Confiança | 21 | "cobrado 3 vezes / não autorizei" pode ser upsell ou compra não reconhecida |
| Cobrança × Dúvida | 10 | perguntar se a cobrança está certa × contestar |
| Arrependimento × Cobrança | 7 | "caro" × "não tenho como pagar"; upsell × mudou de ideia |

No nível da mensagem, "Devolução em Andamento" é a resposta nº 1 do A12 (516 de 2.433). **Ela funciona como estado do caso, não como motivo.**

### a.3 As 13 discordâncias da prova (Jev × gabarito)

- **4× Arrependimento "Sem Motivo Declarado" → Jev: Cancelamento sem motivo.** O Jev está certo pela regra atual. O gabarito é anterior à regra, e a própria v2 ainda tem o submotivo `Arrependimento / Sem Motivo Declarado`, que contradiz a regra. Nos casos de hoje ele não saiu nenhuma vez, mas no Cardápio v7 era o **maior submotivo de toda a base (1.188 conversas, 12,6%)**.
- **3× Arrependimento → Cobrança.** Um é "caro demais com o câmbio, sou pensionista", que pela nova fronteira é Cobrança e o gabarito está velho. Dois são "cancelei minutos depois, quando o vídeo disse para tomar 3x ao dia e comprar mais". Esse padrão não tem casa clara na v2: está citado ao mesmo tempo em Arrependimento, Cobrança e Confiança.
- **2× → Confiança.** Um é "fiquei desconfiado quando o vídeo empurrou dose dobrada", o mesmo padrão acima. O outro é "3 pedidos na minha conta, cancelem todos, abri disputa". A disputa é alavanca, e o fato é cobrança múltipla.
- **1× Cobrança Duplicada × Confiança/Compra não reconhecida:** "tentei 1 pedido e apareceram 7". O modelo não tem como saber se a duplicidade é técnica ou upsell.
- **1× Dúvida × Cobrança:** o cliente só queria confirmar se a segunda cobrança estava certa, sem contestar.
- **1× Arrependimento → Devolução:** o motivo ("não temos como pagar") aparece, mas o caso vira acompanhamento da devolução e o C1 escolheu a etapa.

### a.4 Problemas estruturais

1. **A v2 mistura três eixos numa lista só.** O motivo (por quê), o pedido (o que o cliente quer: cancelar, devolver, perguntar) e a etapa (devolução em andamento, reembolso parcial já feito) disputam a mesma escolha. "Cancelamento sem motivo" é um pedido sem motivo, "Devolução em Andamento" é etapa, e os outros 12 são motivos. Por isso Devolução colide com tudo.
2. **Os submotivos não têm critério.** Em todo `C2_*` do `bloco_c_fechamento.yaml` o critério é o próprio nome (`Upsell Não Intencional: Upsell Não Intencional`). O Jev escolhe submotivo só pelo rótulo. Esta é a correção de maior retorno.
3. **"Não declarou" foi anexado a todos os C2**, inclusive onde não faz sentido. Em "Sem Motivo Identificado" saiu 20 vezes. Em Arrependimento ele convive com "Sem Motivo Declarado", o que dá dois nomes para a mesma coisa, e as duas contradizem a regra do dono.
4. **"Saúde vence qualquer outro motivo quando saúde é mencionada."** É forte demais. Exemplo: a cliente com estoque sobrando, reclamando da assinatura e das ligações de venda, que cita a saúde de passagem, virou Saúde. O correto é Saúde só quando a saúde é a razão para parar.
5. **Objeção à oferta lida como motivo.** Em 239/765 casos (31%) o cliente cita a garantia de 100%, a taxa de reestoque ou o reembolso parcial. Isso quase sempre é reação à nossa oferta, mas vira "Anúncio Enganoso" ("propaganda falsa: a garantia dizia 100%") ou "Reembolso Menor". A v2 não tem regra de âncora temporal.
6. **O mesmo fato aparece em três motivos.** "Veio mais frasco ou produto do que eu queria" aparece em Cobrança (Upsell, Upgrade Não Abateu, Duplicada), em Pedido Errado (Quantidade Maior, Item Extra, Recebeu Sem Ter Pedido) e em Confiança (Compra Não Reconhecida). O cliente descreve o mesmo evento do funil (upsell ou pedido extra) pelo lado que viu: a fatura ou a caixa.
7. **Exemplos que se contradizem.** "Meu marido não autorizou" é exemplo de Arrependimento, e "cartão usado por familiar" é submotivo de Confiança.

### a.5 Submotivos redundantes, vazios ou no lugar errado

| Submotivo v2 | Casos hoje / Cardápio | Problema | Destino v3 |
|---|---|---|---|
| Arrependimento / Sem Motivo Declarado | 0 / 1.188 | contradiz a regra do dono | Cancelamento sem motivo |
| Cobrança / Cobrança Após Cancelamento | 7 / 2 | é acompanhamento de pedido anterior | Acompanhamento / cancelamento_nao_respeitado |
| Entrega / Enviado Após Cancelamento | 6 / 12 | mesmo fato que o anterior | idem |
| Cobrança / Upgrade Não Abateu | 19 / 35 | variação de upsell, indistinguível pelo texto | Cobrança / upsell_nao_intencional |
| Cobrança / Taxa Não Informada, Preço Maior Que o Anunciado | 1+9 / 18+174 | mesma ideia: "valor diferente do esperado" | preco_inesperado |
| Cobrança / Achou Mais Barato | 0 / 5 | quase vazio, e é um julgamento de preço | achou_caro |
| Confiança / Comprador Vulnerável, Cartão Usado por Familiar, Descriptor Estranho | 3 / 19 | variações de "não reconheço a compra" | compra_nao_reconhecida |
| Confiança / Ligação de Terceiros Vendendo | 1 / 15 | não é fraude, é contato comercial insistente | Comunicação / excesso_contato |
| Saúde / Evento Grave | 1 / 1 | severidade, não motivo | efeito_colateral + flag de gravidade |
| Saúde / Médico Desaconselhou × Interação com Medicamento | 31+20 | discordância no gabarito; o cliente diz as duas coisas | regra: remédio citado → interacao_medicamento |
| Produto / Uso Curto Demais | 2 / 11 | argumento do agente, não motivo do cliente | sem_resultado |
| Entrega / Entrega Incompleta × Pedido Errado / Item Faltando | 4+6 | mesmo fato em dois motivos | Entrega / conteudo_errado |
| Entrega / Dúvida de Status × Atraso × Não Chegou | 13+5+10 | fronteira impossível ("where is my order?") | onde_esta_pedido |
| Pedido Errado / Recebeu Sem Ter Pedido | 7 / 12 | nos lidos, era add-on do mesmo checkout | Cobrança/upsell (ou Confiança se não houve compra) |
| Conta / Correção de Endereço | 1 / 28 | é logística | Entrega / endereco |
| Conta / 2ª Via de Recibo | 3 / 28 | é confirmação de pedido | Compra / confirmacao_pedido |
| Ruído / E-mail Marketing Ingerido, Produto de Outra Empresa | 3 | nos lidos, eram "Yes" respondendo ao NOSSO e-mail de boas-vindas | Sem demanda / resposta_curta |
| Devolução / Status do Estorno × Devolvi e o Crédito Não Caiu | 16+26 | as duas querem dizer "cadê meu dinheiro" | reembolso_nao_recebido |

### a.6 O que o `outro` e o "Sem Motivo Identificado" escondem

- **"Sem Motivo Identificado" (55) + NULL (23) = 78 casos (10,2%).** Eles escondem três coisas:
  - (i) **casos sem mensagem do cliente**. São contatos ativos nossos sem resposta: os 23 NULL, mais 20 marcados como "Sem Mensagem do Cliente". Isso deveria ser resolvido por regra, antes do modelo.
  - (ii) **"Yes" / "Ok" / "Thanks" respondendo ao e-mail automático de boas-vindas** ("se tiver dúvida, responda este e-mail"). Na varredura, 84 casos começam com resposta curta desse tipo. Eles se espalham por Sem Motivo (21), **Cancelamento sem motivo (10)**, Confiança (9), Devolução (9) e até "Produto de Outra Empresa".
  - (iii) assinatura ou encaminhamento sem texto.
  - O C2 "Não declarou" dentro de Sem Motivo (20) não informa nada.
- **`outro` no C1 (4):** um golpe tipo "herança de falecido", que é Ruído; "o 3x ao dia só foi revelado depois da compra", que é o padrão do pitch pós-compra e hoje não tem casa; um widget sem texto; e uma pergunta de retirada. Ou seja, não falta categoria. Falta a regra do pitch.
- **`outro` nos C2 (25).** Os maiores são Dúvida/outro (10: origem do produto, "o que eu ganho de brinde") e Cobrança/outro (6). Cabem em `informacao_produto` e nos novos submotivos de Cobrança.

### a.7 Padrões de texto nos 765 casos (varredura por regex, só contagem)

| Padrão | Casos | Onde a v2 colocou (top) |
|---|---:|---|
| garantia / reestoque / parcial / 100% | 239 | Saúde 53, Cobrança 37, Devolução 34, Produto 34 |
| assinatura / auto-ship / recorrente | 143 | Cobrança 26, Sem Motivo 22, Confiança 17 |
| disputa / banco / advogado / BBB | 85 | espalhado: é alavanca, não motivo |
| resposta curta ao nosso e-mail | 84 | Sem Motivo 21, Cancelamento 10, Confiança 9 |
| "scam / fraud" | 73 | Confiança 36, Cobrança 11, Saúde 9 |
| "can't afford / budget / pension" | 71 | Cobrança 20, Saúde 11, Produto 10, Arrependimento só 7 |
| template do widget ("I have a few questions… ticket RCV48H") | 28 | espalhado: o texto útil vem depois do template |
| "3x ao dia / 2x ao dia" | 12 | Produto 6, Confiança 2, outro 1 |

---

## b) Motivos v3 (13)

A v3 tem 13 motivos. **Princípio:** um eixo só, o motivo declarado. A etapa do caso vira um campo separado (já existe `cd_status_devolucao`), e o pedido também (já existe `fl_pediu_reembolso`). Os motivos que não são motivo (Cancelamento sem motivo, Acompanhamento, Sem demanda) ficam, com regras explícitas de quando não usar.

**Regras gerais (entram no `instrucao` do C1):**
- **R1, âncora.** Vale o motivo que o cliente dá para o pedido. Um motivo que aparece só como objeção à nossa oferta ("parcial é insulto", "reestoque", "a garantia dizia 100%", "vou abrir disputa") não muda o motivo. Motivo dado quando perguntamos "por quê?" conta.
- **R2, caso × acompanhamento.** Se o motivo original aparece em qualquer ponto do caso, use-o. Acompanhamento só vale quando o caso não mostra motivo original.
- **R3, alavanca.** Disputa, chargeback, advogado e BBB nunca são motivo.
- **R4, regra antes do modelo.** Caso sem nenhuma mensagem do cliente vai para `sem_demanda/sem_mensagem_cliente` sem chamar o Jev.
- **R5, empate (proposta para o pipeline).** Se top-1 e top-2 ficarem a menos de 0,10, aplicar a precedência: Saúde > Confiança/compra_nao_reconhecida > Cobrança > Entrega > Produto não funcionou > Confiança (anúncio/golpe) > Arrependimento > Cancelamento sem motivo.

| # | Código | Nome PT | Definição (1 linha) |
|---|---|---|---|
| 1 | `cancelamento_sem_motivo` | Cancelamento sem motivo declarado | Pede cancelar, devolver ou reembolsar e não dá motivo nenhum, nem quando perguntado |
| 2 | `arrependimento` | Arrependimento (motivo pessoal) | Desiste por motivo pessoal declarado, sem culpar produto, cobrança, entrega ou saúde |
| 3 | `cobranca_preco` | Cobrança & Preço | Contesta o que foi cobrado ou o preço |
| 4 | `confianca_fraude` | Confiança & Fraude | Diz que foi enganado ou que é golpe, ou não reconhece a compra |
| 5 | `saude` | Saúde | Não pode ou não quer usar por motivo de saúde |
| 6 | `produto_nao_funcionou` | Produto não funcionou | Usou e não funcionou, não conseguiu usar, ou não é o descrito |
| 7 | `acompanhamento_reembolso` | Acompanhamento de devolução/reembolso | Só acompanha pedido já feito, sem motivo original visível |
| 8 | `entrega_pedido` | Entrega & Pedido recebido | Problema para receber ou com o conteúdo da caixa |
| 9 | `duvida_uso` | Dúvida sobre produto ou uso | Pergunta sem reclamação |
| 10 | `compra_checkout` | Compra & Checkout | Quer comprar, falhou o pagamento, ou não acha o pedido |
| 11 | `comunicacao_cadastro` | Comunicação & Cadastro | Excesso de contato, canal de atendimento, dados, elogio |
| 12 | `sem_demanda` | Sem demanda do cliente | Sem mensagem, só "yes/ok" ao nosso e-mail, vazio ou ilegível |
| 13 | `ruido` | Ruído / Não é cliente | Spam, proposta comercial, produto de outra empresa |

**O que muda em relação à v2:**
- **Pedido Errado & Kit é dissolvido.** Excesso vai para Cobrança/upsell, falta ou item trocado vai para Entrega, e "sem compra nenhuma" vai para Confiança.
- **Devolução em Andamento vira Acompanhamento**, com a regra R2.
- **Sem Motivo Identificado vira Sem demanda**, com os casos NULL entrando por regra.
- Conta & Comunicações passa a se chamar Comunicação & Cadastro e absorve as ligações de venda.

A seguir, o critério em inglês (o texto exato que vai para o Jev), as fronteiras e os exemplos de cada motivo. O YAML tem a versão completa.

### 1. `cancelamento_sem_motivo` · Cancelamento sem motivo declarado
- **Critério EN:** Asks to cancel, return or refund and gives NO reason anywhere in the case, even when asked. NOT this: any stated reason, however short (changed my mind → Arrependimento; add-on → Cobrança; doctor → Saúde) · only "yes/ok/thanks" or an empty message (Sem demanda) · asking where a refund already requested is (Acompanhamento).
- **Fronteiras:**
  - × Arrependimento: basta uma frase pessoal ("mudei de ideia", "não preciso") para sair daqui.
  - × Sem demanda: o pedido de cancelar precisa estar escrito.
  - × Acompanhamento: se o caso começa já cobrando um estorno, é Acompanhamento.
- **Exemplos:** "cancele meu pedido, não envie"; "quero devolver tudo e ter reembolso total"; "cancele" e, depois da oferta, "a garantia dizia 100%" (continua aqui, pela R1).

### 2. `arrependimento` · Arrependimento (motivo pessoal)
- **Critério EN:** The customer STATES a personal reason to give up: changed my mind, made a mistake buying, second thoughts, spouse or family objected, no longer needs it, cannot afford it (own situation). NOT this: no reason at all (Cancelamento sem motivo) · extra bottles or add-on they did not want (Cobrança) · "too expensive", price or currency (Cobrança) · doctor, medication, side effect (Saúde) · says the ad lied or it is a scam (Confiança) · used it and it did not work (Produto).
- **Fronteiras:**
  - × Cobrança: "não tenho como pagar" fica aqui; "é caro / o câmbio encarece" vai para Cobrança.
  - × Confiança: "desisti quando o vídeo pediu 3x ao dia" fica aqui se o cliente não diz que é mentira; "o vídeo mentiu" vai para Confiança.
  - × Cobrança/upsell: se foi cobrado pelos frascos extras, é upsell.
- **Exemplos:** "comprei por engano, cancele"; "meu marido não aprovou"; "faleceu a pessoa para quem comprei".

### 3. `cobranca_preco` · Cobrança & Preço
- **Critério EN:** Contests WHAT WAS CHARGED or the price: extra bottles, add-on, upgrade or second order they did not mean to buy; charged twice; subscription not agreed; total, fee or currency not expected; too expensive. NOT this: only ASKING whether a charge is right (Dúvida) · does not recognize the purchase at all (Confiança) · refund already made came smaller (Acompanhamento) · cannot afford it without judging the price (Arrependimento).
- **Fronteiras:**
  - × Entrega: "vieram 18, pedi 6" fica aqui.
  - × Confiança: "não fiz compra nenhuma" vai para Confiança; "fiz uma e cobraram três" fica aqui.
  - × Acompanhamento: "cobraram depois que cancelei" vai para Acompanhamento.
- **Exemplos:** "fiz upgrade para 6 e cobraram 6 além dos 3"; "não percebi que era em dólar"; "não sabia que era add-on".

### 4. `confianca_fraude` · Confiança & Fraude
- **Critério EN:** Distrust stated as such: says it is a scam, the ad LIED or used a fake celebrity, or does NOT recognize the purchase or charge (someone else used the card, buyer confused per a relative). NOT this: bank-dispute threat while asking to cancel · "false advertising" said only about our refund policy after an offer (keep original reason) · used it and it did not work as advertised (Produto) · polite question whether the product is original (Dúvida).
- **Fronteiras:**
  - × Produto: se usou, é Produto, mesmo que o cliente chame de "fake".
  - × Cobrança: se o cliente reconhece que comprou algo, é Cobrança.
  - × Dúvida: perguntar "vocês são o original?" sem acusar é Dúvida.
- **Exemplos:** "acho que o vídeo com a celebridade é falso, cancele"; "isso é golpe, cancele tudo"; "meu marido não lembra de ter comprado isso".

### 5. `saude` · Saúde
- **Critério EN:** Health is the reason to stop or not use it: doctor advised against it, a medication they take, a condition, surgery, allergy, or a reaction after taking it. NOT this: health mentioned only in passing while the reason is something else · "no results" without a reaction (Produto).
- **Fronteiras:**
  - × Produto: com reação física, é Saúde.
  - × Arrependimento: estoque ou assinatura com a saúde citada de passagem não é Saúde.
- **Exemplos:** "o cardiologista não liberou"; "tomo anticoagulante"; "me deu diarreia forte".

### 6. `produto_nao_funcionou` · Produto não funcionou
- **Critério EN:** Used the product and saw no result or the opposite effect, could not use it, or it is not what was described. NOT this: never used it · a bodily reaction (Saúde) · damaged or missing on arrival (Entrega).
- **Fronteiras:**
  - × Saúde: com reação física, é Saúde.
  - × Entrega: lacre aberto ou produto quebrado na chegada vai para Entrega.
  - × Confiança: se usou, fica aqui.
- **Exemplos:** "um mês e não perdi nada"; "não segura o apetite"; "os ingredientes do frasco não são os anunciados".

### 7. `acompanhamento_reembolso` · Acompanhamento de devolução/reembolso
- **Critério EN:** The case only follows up a cancellation, return or refund ALREADY requested: where is my refund, send the label, here is my return tracking, refund came smaller, charged or shipped after I cancelled. NOT this: the original reason appears anywhere in the case (use it) · first request to cancel with no reason · complaints about the partial-refund offer.
- **Fronteiras:**
  - × todos os motivos: pela R2, o motivo original vence.
  - × Cancelamento sem motivo: o primeiro pedido de cancelar, sem motivo, é Cancelamento sem motivo.
- **Exemplos:** "devolvi há 3 semanas e nada"; "segue o rastreio da devolução"; "estornaram e depois tiraram de novo".

### 8. `entrega_pedido` · Entrega & Pedido recebido
- **Critério EN:** Problem receiving the order or with what arrived: not arrived, late, delivered-not-received, address, damaged/opened/empty, missing item or wrong product. NOT this: "not shipped yet, cancel it" (Cancelamento sem motivo) · MORE than intended (Cobrança/upsell) · package with no purchase at all (Confiança) · shipped after cancelling (Acompanhamento).
- **Exemplos:** "consta entregue em outra cidade"; "faltou 1 frasco"; "chegou sem lacre".

### 9. `duvida_uso` · Dúvida sobre produto ou uso
- **Critério EN:** A question with NO complaint and no request to cancel: dosage, duration, ingredients, origin, subscription or not, bonuses, whether a charge is correct. NOT this: contests a charge (Cobrança) · asks where the order is (Entrega) · wants to buy more (Compra).
- **Exemplos:** "tomo quanto por dia e por quanto tempo?"; "isso é assinatura?"; "onde é fabricado?".

### 10. `compra_checkout` · Compra & Checkout
- **Critério EN:** Wants to buy or add something, payment or checkout failed, promotion not applied, or cannot find or confirm the order. NOT this: contests a charge (Cobrança) · order found but not delivered (Entrega).
- **Exemplos:** "cartão recusado, me mande o link"; "não recebi confirmação"; "quero adicionar o outro produto".

### 11. `comunicacao_cadastro` · Comunicação & Cadastro
- **Critério EN:** About our communication or their data: too many emails, SMS or sales calls, unsubscribe, cannot reach support as the main complaint, change email or name, praise. NOT this: "no one answered, cancel my order" (Cancelamento sem motivo) · address change (Entrega) · only "yes/ok" (Sem demanda).
- **Exemplos:** "parem de ligar oferecendo mais"; "tire meu e-mail da lista"; "meu nome está errado no cadastro".

### 12. `sem_demanda` · Sem demanda do cliente
- **Critério EN:** No request and no reason: no customer message, only "yes/ok/thanks" replying to our email, a signature, a forwarded email with no text, or unreadable text. NOT this: any request to cancel or refund · a question · spam.
- **Exemplos:** "Yes" respondendo ao e-mail de boas-vindas; só a assinatura do celular; um e-mail da plataforma encaminhado sem comentário.

### 13. `ruido` · Ruído / Não é cliente
- **Critério EN:** Not a customer of ours: spam or phishing, B2B or affiliate proposal, another company's product, out of scope. NOT this: a customer replying "yes" to our email (Sem demanda) · a customer who distrusts us (Confiança).
- **Exemplos:** oferta de backlink; "quero ser afiliado"; phishing de "manutenção da caixa de e-mail".

---

## c) Submotivos v3 (63 no total, 3–6 por motivo)

O critério em inglês de cada um está no YAML. **Todo C2 passa a ter critério próprio, não o nome repetido.** `nao_declarou` só existe onde faz sentido (em Cancelamento sem motivo, como "etapa não dá para saber"). Os demais motivos, pela definição, já exigem um motivo declarado.

| Motivo | Submotivos (código · regra de fronteira) |
|---|---|
| cancelamento_sem_motivo | `antes_do_envio` (acabou de comprar ou não enviou) · `devolver_produto_recebido` (já recebeu) · `nao_declarou` (não dá para saber) |
| arrependimento | `mudou_de_ideia` (inclui "comprei por engano") · `desistiu_no_pitch` (vídeo pediu 2–3x/dia ou comprar mais, sem cobrança extra e sem dizer "mentira") · `decisao_de_terceiro` (cônjuge ou família se opôs; ≠ "não lembra de ter comprado") · `nao_precisa_mais` · `aperto_financeiro` (sem julgar preço) · `outro` |
| cobranca_preco | `upsell_nao_intencional` (cita produto, frasco, upgrade ou pedido extra) · `cobranca_repetida` (cita só nº de cobranças, sem produto extra) · `recorrencia_nao_autorizada` · `preco_inesperado` (total, taxa, frete ou moeda diferente do visto) · `achou_caro` (julgamento, câmbio, mais barato fora) · `outro` |
| confianca_fraude | `anuncio_enganoso` (anúncio mentiu ou celebridade falsa, antes de usar) · `parece_golpe` (sem apontar o anúncio) · `compra_nao_reconhecida` (inclui terceiro com o cartão e comprador vulnerável) · `outro` |
| saude | `interacao_medicamento` (qualquer remédio citado vence) · `medico_ou_condicao` · `efeito_colateral` (tomou e reagiu, inclui alergia manifestada e evento grave) · `alergia_ingrediente` (sem ter tomado) · `outro` |
| produto_nao_funcionou | `sem_resultado` (inclui uso curto) · `efeito_contrario` (sem reação física) · `dificil_de_usar` · `nao_corresponde_descricao` · `outro` |
| acompanhamento_reembolso | `reembolso_nao_recebido` (junta Status do Estorno e Devolvi e Não Caiu) · `instrucoes_devolucao` · `informa_devolucao` · `reembolso_menor` · `cancelamento_nao_respeitado` · `outro` |
| entrega_pedido | `onde_esta_pedido` (junta Status, Atraso e Não Chegou) · `consta_entregue_nao_recebeu` · `endereco` · `avariado` · `conteudo_errado` (falta item ou produto trocado) · `outro` |
| duvida_uso | `dosagem_uso` · `informacao_produto` · `assinatura_ou_cobranca` (sem contestar) · `bonus_conteudo` · `outro` |
| compra_checkout | `quer_comprar` · `falha_pagamento` · `confirmacao_pedido` (inclui recibo) · `promocao_nao_aplicada` · `outro` |
| comunicacao_cadastro | `excesso_contato` (e-mails, SMS e ligações de venda) · `canal_atendimento` · `dados_cadastrais` · `elogio_feedback` · `outro` |
| sem_demanda | `sem_mensagem_cliente` (por regra) · `resposta_curta` · `vazio_ilegivel` |
| ruido | `spam_phishing` · `proposta_comercial` · `produto_outra_empresa` · `fora_do_escopo` |

**Recomendação separada: a gravidade vira flag, não submotivo.** Hoje o Evento Grave teve 1 caso em 765 e perde a disputa com Efeito Colateral. Um flag `fl_evento_grave` (o legado tinha `severe_health_event`) captura melhor.

---

## d) Mapa v2 → v3 e distribuição esperada

### d.1 Motivo

| v2 | → v3 | Observação |
|---|---|---|
| Cancelamento sem motivo declarado | `cancelamento_sem_motivo` | "Yes" e mensagens vazias saem para `sem_demanda` |
| Arrependimento da Compra | `arrependimento` | o submotivo "Sem Motivo Declarado" vai para `cancelamento_sem_motivo` |
| Cobrança & Preço | `cobranca_preco` | "Após Cancelamento" vai para `acompanhamento_reembolso` |
| Confiança & Fraude | `confianca_fraude` | "Ligação de Terceiros" vai para `comunicacao_cadastro`; "propaganda falsa" dita só sobre a política pós-oferta volta ao motivo original |
| Saúde | `saude` | menções de passagem voltam ao motivo real |
| Produto Não Funcionou | `produto_nao_funcionou` | — |
| Devolução em Andamento | `acompanhamento_reembolso` | quando o motivo original aparece no caso, ele vence (R2) |
| Entrega & Logística | `entrega_pedido` | "Enviado Após Cancelamento" vai para `acompanhamento_reembolso` |
| Pedido Errado & Kit | **dissolvido** | Quantidade Maior e Item Extra → `cobranca_preco/upsell`; Item Faltando e Mix Trocado → `entrega_pedido/conteudo_errado`; Recebeu Sem Ter Pedido → upsell ou `confianca/compra_nao_reconhecida` |
| Dúvida & Uso | `duvida_uso` | — |
| Compra & Checkout | `compra_checkout` | recebe "2ª Via de Recibo" |
| Conta & Comunicações | `comunicacao_cadastro` | "Correção de Endereço" vai para Entrega; "2ª Via" vai para Compra |
| Sem Motivo Identificado (+ NULL) | `sem_demanda` | "Motivo Claro Sem Categoria" é reclassificado pelo conteúdo |
| Ruído / Não É Cliente | `ruido` | "E-mail Marketing Ingerido" e os "Yes" vão para `sem_demanda` |
| outro | reclassificar | o padrão 3x/dia vai para `arrependimento/desistiu_no_pitch`; o golpe de herança vai para `ruido` |

### d.2 Submotivo (só o que muda de lugar ou se funde)

| v2 (motivo / sub) | v3 (motivo / sub) |
|---|---|
| Arrependimento / Mudou de Ideia | arrependimento / mudou_de_ideia (ou desistiu_no_pitch se citar o vídeo pedindo mais) |
| Arrependimento / Não Precisa Mais / Produto Inadequado | arrependimento / nao_precisa_mais |
| Arrependimento / Aperto Financeiro | arrependimento / aperto_financeiro (se julgar preço ou câmbio → cobranca / achou_caro) |
| Arrependimento / Sem Motivo Declarado, Não declarou | cancelamento_sem_motivo / (etapa) |
| Cobrança / Upsell, Upgrade Não Abateu | cobranca / upsell_nao_intencional |
| Cobrança / Cobrança Duplicada Técnica | cobranca / cobranca_repetida (upsell se citar produto extra) |
| Cobrança / Preço Maior Que o Anunciado, Taxa Não Informada | cobranca / preco_inesperado |
| Cobrança / Preço Alto, Achou Mais Barato | cobranca / achou_caro |
| Cobrança / Recorrência Não Autorizada | cobranca / recorrencia_nao_autorizada |
| Cobrança / Após Cancelamento; Entrega / Enviado Após Cancelamento | acompanhamento / cancelamento_nao_respeitado |
| Confiança / Anúncio Enganoso-Deepfake | confianca / anuncio_enganoso |
| Confiança / Desconfiança Genérica | confianca / parece_golpe |
| Confiança / Compra Não Reconhecida, Cartão Usado por Familiar, Comprador Vulnerável, Descriptor Estranho | confianca / compra_nao_reconhecida |
| Confiança / Ligação de Terceiros Vendendo | comunicacao / excesso_contato |
| Saúde / Interação com Medicamento | saude / interacao_medicamento |
| Saúde / Médico Desaconselhou, Condição Preexistente | saude / medico_ou_condicao |
| Saúde / Efeito Colateral, Evento Grave | saude / efeito_colateral (+ flag de gravidade) |
| Saúde / Alergia-Intolerância | saude / alergia_ingrediente (se reagiu → efeito_colateral) |
| Produto / Sem Resultado, Uso Curto Demais | produto / sem_resultado |
| Produto / Efeito Contrário, Dificuldade de Uso | produto / efeito_contrario, dificil_de_usar |
| Devolução / Status do Estorno, Devolvi e o Crédito Não Caiu | acompanhamento / reembolso_nao_recebido |
| Devolução / Aguardando Instrução-RMA | acompanhamento / instrucoes_devolucao |
| Devolução / Rastreio da Devolução Exigido | acompanhamento / informa_devolucao |
| Devolução / Reembolso Menor Que o Devido | acompanhamento / reembolso_menor |
| Entrega / Dúvida de Status, Atraso, Não Chegou | entrega / onde_esta_pedido |
| Entrega / Entrega Incompleta; Pedido Errado / Item Faltando, Mix Trocado | entrega / conteudo_errado |
| Entrega / Danificado-Violado-Vazio | entrega / avariado |
| Entrega / Falha de Endereço; Conta / Correção de Endereço | entrega / endereco |
| Pedido Errado / Quantidade Maior, Item Extra | cobranca / upsell_nao_intencional |
| Dúvida / Como Funciona a Assinatura | duvida / assinatura_ou_cobranca |
| Dúvida / Bônus, Personalização-Coaching | duvida / bonus_conteudo |
| Conta / Descadastro-Excesso de E-mail | comunicacao / excesso_contato |
| Conta / 2ª Via de Recibo | compra / confirmacao_pedido |
| Conta / Troca de E-mail-Dados | comunicacao / dados_cadastrais |
| Sem Motivo / Sem Mensagem do Cliente (+ NULL) | sem_demanda / sem_mensagem_cliente |
| Sem Motivo / Contato Vazio, Ilegível | sem_demanda / vazio_ilegivel ou resposta_curta |
| Ruído / E-mail Marketing Ingerido | sem_demanda / resposta_curta |

### d.3 Distribuição esperada nos 765 casos (estimativa)

A estimativa aplica o mapa acima e os fluxos observados na leitura (por exemplo, cerca de 20% de Devolução voltando ao motivo original). É uma ordem de grandeza, não uma medição. Só a reclassificação dá o número real.

| v3 | Casos (est.) | % | Hoje (v2 equivalente) |
|---|---:|---:|---:|
| cobranca_preco | ~108 | 14,1 | 101 |
| sem_demanda | ~89 | 11,6 | 55 + 23 NULL |
| saude | ~84 | 11,0 | 83 |
| cancelamento_sem_motivo | ~81 | 10,6 | 81 |
| acompanhamento_reembolso | ~79 | 10,3 | 83 |
| confianca_fraude | ~76 | 9,9 | 77 |
| produto_nao_funcionou | ~73 | 9,5 | 70 |
| entrega_pedido | ~71 | 9,3 | 60 + 26 Pedido Errado |
| arrependimento | ~38 | 5,0 | 36 |
| duvida_uso | ~27 | 3,5 | 26 |
| compra_checkout | ~19 | 2,5 | 16 |
| comunicacao_cadastro | ~14 | 1,8 | 16 |
| ruido | ~6 | 0,8 | 8 |
| outro | ~0 | 0 | 4 |

**Como validar antes de adotar:**
1. Rodar o C1 v3 em sombra nos 765 casos, sem gravar, e comparar com a v2. Estimar a matriz de transição.
2. Rotular 60 casos novos nos pares de fronteira: Cancelamento × Arrependimento; Cobrança × Confiança; Acompanhamento × original; pitch 3x/dia.
3. Medir a margem média do C1 por motivo. Meta: menos de 30% dos casos em `a_confirmar` no C1.

---

## e) Perguntas abertas para o Gabriel

1. **Pitch pós-compra.** O cliente cancela minutos depois porque o vídeo passou a pedir 3x/dia ou mais frascos, sem cobrança extra e sem chamar de mentira. A proposta é `arrependimento/desistiu_no_pitch`, que segue seus rótulos. Prefere `confianca/anuncio_enganoso`, ou um motivo próprio "Oferta/pitch pós-compra"? É o padrão mais ambíguo da prova (3 das 13 discordâncias).
2. **Caso × acompanhamento.** Quando o caso começa com um motivo (por exemplo, Saúde) e depois só cobra o estorno, confirma que o motivo do caso é o original e que Acompanhamento fica só para casos sem motivo visível? A alternativa é gravar os dois: motivo original e motivo do último contato.
3. **Objeção pós-oferta.** Confirma que "a garantia dizia 100%", a reclamação da taxa de reestoque e a ameaça de disputa depois da nossa oferta nunca mudam o motivo? Quer um flag separado (`fl_contesta_politica_reembolso`)? O tema aparece em 31% dos casos.
4. **Cobrado duas vezes.** Mantemos `cobranca_repetida` separado de `upsell_nao_intencional` (a fronteira é o cliente citar ou não produto extra), ou funde tudo em "levou/pagou mais do que pretendia"? O cliente quase nunca sabe se foi erro técnico ou upsell.
5. **Template do widget BuyGoods** ("I would like to request a refund — I changed my mind", pré-preenchido). Conta como Arrependimento/mudou_de_ideia, ou, por ser escolha de formulário, como Cancelamento sem motivo até o cliente escrever algo próprio?
6. **Saúde.** Médico e remédio: basta a regra "remédio citado → interação", ou prefere um só `nao_pode_tomar`? E o Evento Grave vira flag?
7. **Dissolver Pedido Errado & Kit.** Aceita que "vieram frascos ou produto a mais" seja sempre Cobrança/upsell, mesmo quando o cliente não fala de cobrança?
8. **Sem demanda.** Os casos sem mensagem do cliente e os "Yes" ao e-mail de boas-vindas (cerca de 11% da base) devem continuar contando como "caso" nas métricas de motivo, ou saem do denominador como Ruído?

---

## Adendo — teste da lista no próprio Jev (29/09, noite)

**Método** (pedido do Gabriel: medir a lista no Jev antes de rotular). Script: `motor/prova/taxonomia_jev.py`.
- Os **742 casos reais com mensagem do cliente** foram mandados ao Jev com as duas listas, v2 (atual) e v3, na mesma chamada: C1 (motivo) e, em seguida, C2 (submotivo) do motivo escolhido.
- Para cada caso ficou guardada a distribuição completa de probabilidades. Três medidas:
  - **confiança** do Jev;
  - **margem** entre a 1ª e a 2ª opção (abaixo de 0,2 = "em cima do muro");
  - **pares disputados**: quando a margem é menor que 0,3, quais são as duas opções que dividem a probabilidade.
- Nada foi gravado no banco. Custo: US$ 0,24 por rodada.
- **Ruído do próprio Jev:** a mesma pergunta v2, rodada duas vezes, deu a mesma resposta em **97,4%** dos casos. Diferenças abaixo de ~3 pontos são ruído.

| | v2 (atual) | v3.0 | v3.1 |
|---|---|---|---|
| C1: confiança mediana | 0,89 | 0,95 | 0,94 |
| C1: % alta (≥ 0,85) | 57% | 65% | 65% |
| C1: % indefinido (< 0,65) | 22% | 20% | 20% |
| C2: % alta | 52% | 68% | 73% |
| C2: % indefinido | 27% | 17% | 16% |
| C2: em cima do muro | 13% | 8% | 6% |

**O que mudou da v3.0 para a v3.1**, por causa dos pares disputados:
1. **O primeiro pedido decide** (resposta do Gabriel à pergunta 2). "Acompanhamento" só vale quando o caso **já começa** acompanhando um pedido anterior. Com isso, 10 casos voltaram para Cancelamento sem motivo.
2. **Cancelamento sem motivo ficou sem submotivo.** "Antes ou depois do envio" era o par mais disputado (20 casos) e é fato do banco (Ficha do Pedido), não do texto (princípio I).
3. **"Cobrado duas vezes" com valores diferentes passa a ser Upsell.** Em 4 de 5 casos lidos, os dois valores eram diferentes (front + upgrade). "Cobrado duas vezes" ficou só para o mesmo valor repetido. A separação pedida pelo Gabriel se mantém.
4. **Compra & Checkout absorveu "confirmar pedido ou cobrança sem reclamar".** A confiança subiu de 0,65 para 0,87 e o "em cima do muro" caiu de 23% para 9%.
5. **"Recebi mais frascos do que queria" é Upsell, não Entrega.**

**O que continua fraco na v3.1** (próxima rodada, depois do rotulador):
- Acompanhamento × Cancelamento: 11 casos disputados.
- Cobrança × Confiança: 8 casos.
- Arrependimento com 21% em cima do muro, disputando com Cobrança.
- Comunicação & Cadastro: 8 casos, confiança mediana 0,45. Candidato a fusão.

**Limite do método:** a margem mostra onde a **lista é ambígua**, mas não mostra onde ela está **errada**. O Jev pode ter muita certeza de uma definição errada; foi o caso de "quero cancelar" virar Arrependimento na lista antiga. Por isso o rotulador continua necessário: confiança alta sem gabarito não é acerto.

### v3.2 e v3.3 — "a causa vence o rótulo de golpe" (decisão do Gabriel, 29/09)

- **Regra `causa_vence_rotulo`:** chamar de golpe por causa de um problema concreto (cobrança extra, produto que não funcionou, entrega, reembolso) é reação do cliente, não motivo. O motivo é a causa. Confiança & Fraude fica só quando a desconfiança é a própria origem do contato:
  - o anúncio ou o pitch mentiu ou mudou depois da compra;
  - o cliente nega a compra inteira ("não fui eu", conta hackeada);
  - o cliente desconfia da empresa em si.
- **Pergunta nova A13, "acusou de golpe/fraude"** (sim/não, por mensagem, como a A5): `catalogo/v3-rascunho/pergunta_acusou_golpe.yaml`. No teste por caso, **14% dos casos (104/742) acusam golpe**, 90% deles com confiança alta. Distribuição por motivo: Confiança 34, Cobrança 26, Produto 13, Saúde 11…
- **v3.3:** separa "nunca comprei / não autorizei" (Confiança/compra não reconhecida) de "comprei, mas contesto o extra ou o valor" (Cobrança).

| | v3.1 | v3.2 | v3.3 |
|---|---|---|---|
| Motivo: casos indecisos | 151 | 155 | **143** |
| Par Cobrança × Confiança indeciso | 12 | 11 | **7** |
| Submotivo: casos indecisos | 99 | 90 | **84** |
| Casos em Confiança & Fraude | 86 | 57 | 75 |


---

## Publicada (30/09/2026)

A taxonomia **v3.12** foi publicada no motor como **catálogo v3** (`catalogo/v3/`, gerado por `scripts/gera_catalogo_v3.py`).
Últimas regras incorporadas antes de publicar:
- produto ou frascos que parecem falsificados / não originais → Confiança & Fraude / Acha que é golpe;
- reembolso já feito antes do contato + pacote chegou → Acompanhamento / Cancelou e foi cobrado/enviado;
- "não é o que eu pensei" / "não entendi o que estava comprando" → Arrependimento / Mudou de ideia.
O fechamento (C1/C2) passa a ler a Ficha do Pedido e o histórico de compras do cliente. A13 ("acusou de golpe") entra
no bloco A. O reprocessamento dos casos acontece no backfill local de 30 dias.
