# Feature Specification: Classificação de Atendimentos (Motor v2 — Ficha do Pedido)

**Feature Branch**: `001-classificacao-atendimentos`

**Created**: 2026-09-29 · **Revisado**: 2026-09-29 (rodadas 1 e 2 com o Gabriel)

**Status**: Draft

**Input**: User description: "Sistema de classificação de atendimentos do suporte GEX: unificar dados de texto das conversas do Chatwoot com a camada gold do data lake, classificar cada conversa com um modelo de IA para identificar padrões (motivo de contato, etc.) e alimentar o dashboard de análise quantitativa do suporte."

**Origem das regras**:
- Design "Motor v2 — Ficha do Pedido" (28/09/2026) e revisão ponto a ponto com o Gabriel (29/09/2026).
- Stack e contexto técnico: [contexto-tecnico.md](./contexto-tecnico.md).
- Triagem das ideias de uso do Jev e catálogo de perguntas: [jev-triagem-e-catalogo.md](./jev-triagem-e-catalogo.md).

## Problema

O Atendimento opera **sem visibilidade**: o problema número 1 da área é não ter métrica.

Hoje a classificação lê só o texto da conversa inteira, de uma vez. Contra o gabarito humano, os campos de **dinheiro** são os que mais erram:

| Campo | Erro |
|---|---|
| Já feito antes de atender | 23% |
| Desfecho | 27% |
| Restocking × parcial | 9% |

Os campos de **contagem e sequência** também erram muito: rodadas de oferta têm 46% de acerto no Jev. O motivo é que o modelo tenta reconstruir a história inteira numa leitura só.

Sem uma classificação confiável, não dá para mapear o cliente em cada etapa da retenção:
- por que chega;
- se pediu reembolso;
- se o agente tentou reter, com que oferta e em que momento;
- como o cliente reagiu;
- o que o banco mostra que aconteceu com o dinheiro;
- se o produto voltou.

## Princípio

> **Negociação vem do texto, lida mensagem a mensagem. Dinheiro vem do banco. A história vem das regras sobre as duas. Nada é descartado.**

| Camada | Decide | Erro esperado |
|---|---|---|
| **Sensor: IA por mensagem** | O que cada mensagem do cliente e do agente *é*: intenção, estágio da negociação, oferta e tipo, irritação, sinais de risco. Lista fechada, com probabilidade por opção | Medido pergunta a pergunta contra o gabarito |
| **Banco (lake)** | Estorno: quando, quanto, %, autor · restocking/parcial/total/disputa · valor retido · devolução física quando a plataforma registra | Exato onde há match |
| **Regras** | A história a partir das duas camadas acima: 1ª oferta e tempo até ela, escalonamento, rodadas, sumido, cobrança, já feito, perdido na espera, desfecho do caso | Zero, por definição |
| **IA no fechamento do caso** | Julgamentos que só fazem sentido com o caso inteiro: motivo e submotivo, era salvável, por que perdeu, checklist do playbook | Medido contra o gabarito |

**Por que por mensagem:** contar e sequenciar é trabalho de regra, não de modelo. Se cada mensagem do agente é marcada com "fez oferta? de que tipo?", o tempo até a 1ª oferta, o número de rodadas e o escalonamento saem por conta. Isso resolve o 46% de rodadas. A evidência de cada rótulo passa a ser **a mensagem que o gerou**, com o link no Chatwoot, e não uma frase reescrita pela IA.

**"Por mensagem" não significa "sem contexto".** Cada mensagem é lida junto com **toda a conversa até ela** e com a Ficha, e a pergunta é sobre *o papel daquela mensagem* dentro da conversa. Exemplo:
1. Cliente: "quero cancelar, me dê meu reembolso".
2. Agente: "claro, pode me dizer o porquê?".
3. Cliente: "estou com problema financeiro".

Ao ler a mensagem 3, o modelo vê a 1 e a 2 e marca "responde ao pedido de motivo, dentro de um pedido de reembolso". Os julgamentos que dependem do caso inteiro, como **motivo**, submotivo, era salvável e por que perdeu, **não** são perguntados por mensagem: ficam no fechamento do caso.

**Riscos desta escolha** (ver [jev-triagem-e-catalogo.md](./jev-triagem-e-catalogo.md) §2.1): erro que se soma nas regras, contexto de e-mails longos, uma mensagem com vários atos, custo maior de rotulagem. Por isso a troca só é confirmada depois de uma prova comparativa (SC-012).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Cada mensagem classificada, cada caso com motivo (Priority: P1)

A liderança do Atendimento (Tatiana, Léo, chief leaders) e a análise de qualidade abrem o dashboard e veem:
- por que os clientes entram em contato, em motivo e submotivo;
- em que estágio da negociação cada caso chegou;
- a mensagem exata que sustenta cada rótulo.

Isso vale para todas as conversas da GEX Corporation, com atualização **a cada hora**.

**Why this priority**: é a base de tudo. Sem as marcas por mensagem não há funil de retenção, e sem motivo não há leitura de padrão. Já entrega valor sem o lake.

**Independent Test**: classificar as conversas do gabarito e comparar pergunta a pergunta com os rótulos humanos. Depois, rodar um dia inteiro e conferir que 100% das mensagens reais do escopo ganharam marcas e que 100% dos casos ganharam o Extrato do Caso.

**Acceptance Scenarios**:

1. **Given** uma mensagem do cliente, **When** o ciclo roda, **Then** ela recebe, cada uma com a distribuição completa de probabilidades e a confiança:
   - intenção;
   - pedido de reembolso ou cancelamento (sim/não);
   - estágio da negociação;
   - irritação de 0 a 10 (no caso: média ponderada das 5 opções do Jev, 0–4, convertida para 0–10, na 1ª e na última mensagem do cliente; spec 002, FR-011 a FR-013);
   - ameaça de disputa;
   - relato de problema de saúde (sinal para a trajetória do motivo);
   - "não reconheço a compra";
   - motivo declarado nesta mensagem, com a opção "nenhum".
2. **Given** uma mensagem do agente, **When** o ciclo roda, **Then** ela recebe, com probabilidades e confiança:
   - fez oferta concreta (sim/não);
   - tipo de oferta;
   - pediu a devolução do produto (sim/não);
   - o que ficou na mesa (oferta · pergunta ou pedido de dado · encerramento);
   - promessa fora da política (sim/não).
3. **Given** um rótulo decidido com confiança abaixo do corte daquela pergunta, **When** é gravado, **Then** aparece como "a confirmar" e entra na fila do rotulador, nunca como certo.
4. **Given** um caso com a primeira mensagem do cliente sem motivo declarado, **When** o Extrato do Caso é gerado, **Then** recebe "Sem Motivo Identificado / não declarou", sem motivo inferido.
5. **Given** uma conversa com etiqueta `spam`, `duplicado`, `redirecionamento-clickbank` ou `automacao-clickbank`, **When** o dashboard filtra "casos reais", **Then** ela fica fora, mas continua gravada e classificada.

---

### User Story 2 - Ficha do Pedido: o dinheiro vem do banco, em qualquer plataforma (Priority: P1)

Quando o cliente escreve, o Chatwoot cria ou atualiza o **contato**. O cadastro do contato pode ter e-mail, telefone ou os dois, independente do canal por onde a mensagem chegou. O sistema usa o que houver para achar o cliente no lake.
- **Se deu match**, anexa a Ficha.
- **Se não deu**, o sistema olha a **pessoa inteira** (decisão de 30/09/2026): os outros contatos da mesma pessoa e o cliente do lake já achado em outra conversa dela, dentro da janela da pessoa (30 dias). O cliente que escreve por SMS de um telefone sem pedido, mas já escreveu por e-mail, é achado pelo e-mail.
- **Se ainda não deu**, uma IA de extração lê a conversa inteira, do cliente e do agente, e levanta os identificadores citados (nº do pedido, outro e-mail, telefone). Cada um é testado em sequência até o primeiro que der match.
- **Sem pedido, a Ficha tenta de novo a cada ciclo** enquanto o caso está em andamento (48 h): o cliente costuma escrever minutos depois de comprar, antes de o pedido chegar ao lake.

A Ficha funciona em **qualquer plataforma** internacional presente no modelo canônico: BuyGoods, ClickBank, CartPanda e, quando entrar no lake, PerfectPay. A operação Brasil (Pagar.me, caixa "Atendimento | Brasil") fica fora.

**Pedido = grupo de pedido.** No lake, uma compra de funil (front + upsells + bumps) é um grupo (`id_grupo_pedido`). Achar qualquer item do grupo traz o grupo inteiro, porque o cliente que pede reembolso do principal normalmente quer os upsells junto.

**Why this priority**: os campos de dinheiro são os que mais erram hoje. Retido em US$, perdido antes e perdido na espera dependem deles.

**Independent Test**: gerar a ficha para as conversas do gabarito. Onde há match, não pode haver divergência com a correção humana, e cada divergência restante precisa de explicação.

**Acceptance Scenarios**:

1. **Given** um contato do Chatwoot com e-mail e/ou telefone no cadastro, **When** a identificação roda, **Then** busca o cliente no lake com o que houver:
   - e-mail normalizado (minúsculo, sem espaços);
   - telefone normalizado (só dígitos, com DDI).
2. **Given** que os dados do contato não deram match, **When** a mesma pessoa tem outra conversa na janela (outro contato com o mesmo e-mail/telefone, ou cliente do lake já achado), **Then** esses identificadores são usados (chave `outra_conversa`), antes da IA de extração.
3. **Given** que nem o contato nem a pessoa deram match, **When** a identificação continua, **Then**:
   - a IA de extração lê a conversa inteira (cliente e agente) e devolve os identificadores citados: nº de pedido, e-mail, telefone;
   - cada candidato extraído é **confirmado no próprio lake**: se o código ou o e-mail existe lá, é válido.
4. **Given** vários identificadores extraídos (ex.: um nº de pedido e um e-mail), **When** são testados, **Then**:
   - vão na ordem nº de pedido → e-mail → telefone;
   - o primeiro que der match é usado e os demais não são testados;
   - se nenhum der match, o caso fica "pedido não identificado".
5. **Given** um nome de cliente que bate com um cadastro, **When** não há outra chave, **Then** o nome **não** abre match. Só confirma um match feito por outra chave.
6. **Given** uma chave que leva a **mais de um cliente**, **When** a identificação roda, **Then** a conversa fica "pedido não identificado — ambíguo", sem escolher um cliente arbitrário.
6. **Given** um cliente identificado, **When** os pedidos são ligados ao caso, **Then** o sistema lista todos os grupos de pedido do cliente e aplica a **janela de relevância**:
   - **(a)** o grupo que contém o pedido citado entra sempre, com todos os itens;
   - **(b)** grupos criados **depois** da 1ª mensagem do caso ficam fora;
   - **(c)** grupos com mais de **60 dias** (prazo de garantia) antes da 1ª mensagem ficam fora, **exceto** em dois casos:
     - quando são o grupo citado;
     - quando são o **único** grupo de pedido do cliente. Se ele só comprou uma vez, a conversa é sobre esse pedido, mesmo fora do prazo.

     Nas duas exceções o caso ganha a marca "fora do prazo de garantia";
   - **(d)** cada grupo restante na janela recebe a pergunta "esta conversa trata deste pedido (produto, data, valor)?". Entram os que derem sim, podendo ser mais de um. Na dúvida, entra o grupo do produto da caixa do Chatwoot.

   Exemplo: o cliente escreve em 01/10 na caixa Memocept e cita A1. No lake:
   - A1 pertence ao grupo 1234, de Memocept, comprado em 25/09 (A1 front + A2 e A3 upsells). → Entra inteiro pela regra (a), e o valor em jogo = A1 + A2 + A3.
   - O grupo 123, de Memory Lift, foi comprado em março. → Fica fora pela regra (c).
   - Se esse Memory Lift tivesse sido comprado em 15/09, estaria na janela. → Pela regra (d), o Jev **classifica** a pergunta sim/não "esta conversa trata do pedido Memory Lift de 15/09, US$ 69?" e devolve a probabilidade de sim ("cancel everything" → 0,9; "where is my Memocept?" → 0,05). Acima do corte, o grupo entra.
7. **Given** um caso sem pedido identificado, **When** é classificado, **Then** o texto é lido normalmente, os campos de dinheiro gravam "pedido não identificado" e o caso nunca é descartado.
8. **Given** um pedido com estorno total de **todas** as linhas antes da 1ª mensagem do cliente, por autor **fora da Gex** (plataforma/BuyGoods, self-service ou disputa), **When** as regras rodam, **Then** o caso é "Já feito antes de atender" e sai do denominador de Tentou Reter.
9. **Given** um estorno feito por fora entre a 1ª mensagem do cliente e a nossa 1ª resposta, **When** as regras rodam, **Then** o caso é "Perdido na espera" e **permanece** no denominador, porque a demora é nossa.
10. **Given** um estorno feito pela **Logicall** (call center, operação da Gex) antes da 1ª mensagem do cliente no Chatwoot, **When** as regras rodam, **Then**:
    - o caso é "**Já tratado por outro canal Gex**";
    - sai do denominador do time de chat, que não teve oportunidade;
    - **não** é perda por fora;
    - na visão da empresa, conta como resultado da Logicall.
11. **Given** um estorno feito pela Logicall **entre** a 1ª mensagem do cliente e a nossa 1ª resposta, **When** as regras rodam, **Then**:
    - o caso é "**Migrou de canal na espera**";
    - permanece no denominador do chat, porque a demora foi nossa;
    - não conta como perda por fora, porque o resultado é da Logicall.

---

### User Story 3 - Caso: o mesmo cliente com o mesmo problema vira uma coisa só (Priority: P1)

Um cliente pode abrir o mesmo problema várias vezes:
- manda 30 e-mails, e cada e-mail novo vira uma thread nova;
- escreve por e-mail e por SMS.

O sistema agrupa essas conversas em **Casos**, e as métricas de retenção são contadas por caso, para que um cliente insistente não valha 30 tentativas.

**Regra** (revista em 30/09/2026 com o Gabriel): o caso é da **pessoa**, não da conversa.
- Caso = **mesmo cliente + mesmo grupo de pedido**, em qualquer canal e intervalo.
- A identificação usa a pessoa inteira na janela (US2): o pedido achado em uma conversa vale para as outras conversas dela, e o agrupamento acima junta tudo.
- **Sem pedido identificado**, as conversas da **mesma pessoa** (mesmo contato, ou contatos ligados por e-mail/telefone) com até **30 dias contados da primeira conversa do caso** formam **um caso só**. O cliente que manda 30 e-mails sem nº de pedido é um caso, não 30. Sem cadeia (decisão de 30/09): passou de 30 dias da primeira, abre caso novo, e quem escreve a cada 20 dias não vira um caso eterno.
- O que sobra (conversa sem pedido de quem tem outro caso na janela) é **medido** como "possível caso duplicado", com limite de 5% dos casos reais.

**Why this priority**: sem isso, as métricas de retenção ficam infladas. Tentou Reter, Sumiu e Retido dependem do grão certo.

**Independent Test**: pegar 20 clientes com várias conversas no período e conferir, contra a leitura humana, que as conversas sobre o mesmo pedido caíram no mesmo caso e que um contato sobre outro pedido abriu caso novo.

**Acceptance Scenarios**:

1. **Given** várias conversas do mesmo cliente sobre o mesmo grupo de pedido, em qualquer canal e em qualquer intervalo de tempo, **When** o agrupamento roda, **Then** caem no mesmo Caso.
2. **Given** várias conversas sem pedido identificado da mesma pessoa, com até 30 dias desde a primeira conversa do caso, **When** o agrupamento roda, **Then** caem no mesmo Caso. A conversa com mais de 30 dias desde a primeira abre um caso novo, mesmo que esteja a menos de 30 dias da anterior.
3. **Given** um cliente que fala de outro grupo de pedido, **When** o agrupamento roda, **Then** abre um Caso novo.
4. **Given** um caso sem pedido de uma pessoa que tem outro caso na janela, **When** o ciclo roda, **Then** ele entra na medição "possível caso duplicado" (conferência residual). Se passar de 5% dos casos reais, a regra é revista.
4. **Given** um e-mail e um SMS da mesma pessoa, **When** os dois dão match no mesmo cliente do lake, **Then** são reconhecidos como o mesmo cliente, mesmo sendo contatos diferentes no Chatwoot.
5. **Given** um caso com várias conversas, **When** o dashboard mostra volume e SLA (quantitativo), **Then** conta por conversa. **When** mostra retenção (qualidade), **Then** conta por caso.

---

### User Story 4 - Funil de retenção medido etapa por etapa (Priority: P2)

O card "Dia a Dia" e a análise semanal do dashboard de Qualidade mostram o funil:

contatos → pediu reembolso → teve oportunidade → recebeu oferta → aceitou → retido no banco

E também:
- tempo e número de mensagens até a 1ª oferta;
- escalonamento;
- sumido na oferta;
- cobrou o silêncio;
- perdido antes e perdido na espera;
- era salvável;
- por que perdeu;
- o que funciona por submotivo × tipo de oferta × momento.

**Why this priority**: é o uso que justifica o motor. Hoje, em 57,3% dos pedidos de reembolso a oferta de parcial nunca é feita. Depende das US1–US3.

**Independent Test**:
- Calcular o funil de um período fechado e reconciliar com a leitura manual de uma amostra.
- Aplicar os testes de qualidade sem rotular:
  - aceitou X% ⇒ estorno ≈ X%;
  - **aceite confirmado pelo banco** (decisão de 30/09): o texto aponta o aceite, a Ficha confirma com estorno desde a oferta a ±10% do ofertado ou ±US$ 5 (o maior). Confirmado → `fl_aceite_confirmado_banco` = 1; passou 72 h sem estorno equivalente → 0 e flag `aceite_nao_cumprido`;
  - restocking ⇒ 80%;
  - concedeu total ⇒ 100% por agente nosso;
  - nenhuma oferta ⇒ nenhum parcial por agente nosso.

**Acceptance Scenarios**:

1. **Given** uma mensagem do agente marcada como oferta concreta (parcial, restocking, troca, bônus ou prazo), **When** as regras montam o caso, **Then** "Tentou Reter" = sim, apontando a mensagem da oferta. Sondagem, pedido de dados e explicação de garantia não são oferta.
2. **Given** uma última mensagem nossa sem resposta do cliente por 24 h, **When** as regras rodam, **Then** o cliente fica no estado **Sumido**, esteja a conversa resolvida ou não. Se ele voltar a escrever depois, por exemplo em 25 h, o estado passa a **Voltou**, com o tempo de retorno registrado. O desfecho passa a ser o que acontecer dali em diante. O fato de ter passado 24 h calado continua registrado, para a régua de cobrança.
3. **Given** um episódio sumido, **When** as métricas são calculadas, **Then** ele é qualificado pelo que ficou na mesa na última mensagem nossa: **oferta** (sumido na oferta), **pergunta ou pedido de dado**, ou **encerramento**.
4. **Given** uma nova mensagem nossa 30 min ou mais depois de um silêncio sem resposta, **When** as regras rodam, **Then** conta uma cobrança daquele episódio.
5. **Given** um estorno de 80% ± 1 no pedido, **When** a ficha é montada, **Then** é Restocking, que **conta como retenção**.
6. **Given** um chargeback **ou** um alerta de chargeback no pedido, **When** a ficha é montada, **Then** o desfecho financeiro é **Disputa**, contado como perda.
7. **Given** um agente que oferta parcial de 10%, depois de 30% e por fim concede o total, **When** as regras montam o caso, **Then** a trajetória é "parcial 10% → parcial 30% → total", com 3 rodadas e escalonamento = sim. A análise "o que funciona" usa a trajetória, não só a última oferta.
8. **Given** um caso retido (parcial ou restocking) que depois recebe chargeback, em qualquer tempo, **When** o lake registra o evento, **Then** o desfecho passa a Disputa e o caso ganha a marca **"retido falso"**.

---

### User Story 5 - Devolução do produto (Priority: P2)

Nos casos em que o dinheiro saiu (reembolso total, restocking ou disputa), o sistema mede se o agente pediu a devolução física do produto e se o cliente mandou o rastreio da devolução. Isso gera uma fila de cobrança de devolução.

**Why this priority**: depois que o reembolso total foi concedido, o que ainda dá para recuperar é o produto. Hoje ninguém mede se isso é cobrado.

**Independent Test**: em 30 casos de reembolso total, conferir contra a leitura humana:
- se o agente pediu a devolução;
- se o cliente mandou o rastreio;
- se a fila "sem devolução" lista exatamente os que faltam.

**Acceptance Scenarios**:

1. **Given** uma mensagem do agente pedindo que o cliente devolva o produto ou envie o rastreio da devolução, **When** é classificada, **Then** ganha a marca "pediu devolução".
2. **Given** uma mensagem do cliente com um código de rastreio de devolução, ou informando que devolveu, **When** é classificada, **Then** ganha a marca "informou devolução". O código é extraído pela IA de extração.
3. **Given** um caso com reembolso total, restocking ou disputa, **When** o Extrato é montado, **Then** o status de devolução é um destes:
   - não pedida;
   - pedida sem retorno;
   - rastreio informado;
   - confirmada pela plataforma (quando ela registra).
4. **Given** um caso com dinheiro devolvido e status "não pedida" ou "pedida sem retorno", **When** a fila é gerada, **Then** o caso entra na fila de cobrança de devolução.

---

### User Story 6 - Reavaliação quando muda algo real, com histórico (Priority: P2)

A classificação é refeita **só** quando algo real muda:
- o cliente ou o agente mandam mensagem nova;
- o banco registra um evento financeiro novo no pedido (estorno, chargeback, alerta), **em qualquer tempo**.

O analista consegue ver como a leitura mudou e por quê.

**Why this priority**: um caso dura dias, a oferta aparece no follow-up, e o chargeback pode chegar meses depois, até depois de um parcial aceito. Sem reavaliação, o número envelhece. Sem histórico, não dá para explicar um número que mudou.

**Independent Test**: adicionar uma mensagem nova a um caso já classificado e rodar o ciclo. Deve aparecer uma linha nova de histórico **só** se algum rótulo mudou.

**Acceptance Scenarios**:

1. **Given** uma mensagem nova numa conversa, **When** o ciclo roda, **Then** a mensagem nova é classificada e o Extrato do Caso é refeito. As mensagens antigas não são reclassificadas.
2. **Given** uma conversa que mudou só de etiqueta, status ou atribuição, sem mensagem nova e sem evento financeiro, **When** o ciclo roda, **Then** nenhuma leitura é refeita. A única coisa que muda é o marcador "caso real", quando entra ou sai uma etiqueta de lixo (spam, duplicado etc.).
3. **Given** um evento financeiro novo num pedido ligado a um caso, mesmo que o caso esteja parado há meses, **When** o lake atualiza, **Then** a ficha e o desfecho do caso são refeitos, e o Dia a Dia daquele dia de criação é recalculado.
4. **Given** um Extrato refeito que ficou **idêntico** ao anterior, **When** é gravado, **Then** nenhuma linha nova entra no histórico. O histórico guarda só versões diferentes.

---

### User Story 7 - Atribuição por ação a pessoa e trio (Priority: P3)

Com o suporte em três turnos e agentes em trios, o crédito de cada resultado vai para quem agiu (oferta, retenção, cobrança, execução). O ranking sai por pessoa, por papel, e por trio, pelo caso inteiro.

**Why this priority**: necessário para a gestão por turnos, mas depende de uma tabela agente → trio com datas e de uma decisão de política ainda pendente sobre o SAC que encaminha.

**Independent Test**: num caso passado por três agentes, conferir que a retenção foi para o autor da última oferta antes do aceite e que sumido, perdido e disputa foram para o trio.

**Acceptance Scenarios**:

1. **Given** uma oferta aceita, **When** a atribuição roda, **Then** a retenção e o valor retido vão para o autor da **última oferta antes do aceite**.
2. **Given** um agente que entra depois do aceite ou do estorno, **When** a atribuição roda, **Then** ele não tem oportunidade e não entra em denominador.
3. **Given** um desfecho sumido, perdido antes, perdido na espera ou disputa, **When** a atribuição roda, **Then** o crédito é do trio.

---

### Edge Cases

- **Só mensagens nossas**, sem mensagem do cliente (o pedido veio por formulário ou telefone): nenhuma oferta é contada e o caso ganha um aviso no rotulador.
- **Outro canal da Gex (Logicall)**: o estorno feito pelo call center é "nós", mas com autor próprio. Ele nunca vira "já feito antes de atender" nem "perdido na espera", que são só para dinheiro que saiu por fora. O volume de "já tratado por outro canal" também mede o **retrabalho**: clientes que escrevem no chat sobre algo que outro canal nosso já resolveu.
- **Estorno de só parte das linhas**, por exemplo o principal estornado e o upsell vivo: o caso é **negociável**, e o valor em jogo é o que sobrou.
- **Alerta de chargeback**: no lake, significa que um reembolso **já foi executado** por causa de uma tentativa de disputa (RDR, Verifi, Ethoca). É tratado como estorno na data do evento, com desfecho Disputa.
- **Caso com vários pedidos**:
  - Exemplo: o cliente comprou Memory Lift no pedido A1111111 (front US$ 69 + upsell US$ 49) e, duas semanas depois, mais um frasco no pedido A2222222 (US$ 39). Ele escreve "cancelem tudo".
  - O caso tem **duas fichas**:
    - A1111111 recebeu parcial de 50% → retidos US$ 59;
    - A2222222 foi reembolsado total → retidos US$ 0.
  - O caso retém **US$ 59 de US$ 157 em jogo**.
  - O desfecho do caso é o do pedido principal (maior valor), e a quebra por pedido fica visível no drill.
- **Oferta seguida de outra oferta sem resposta no meio**: a primeira é substituída, e a resposta do cliente vale para a última. Isso conta como escalonamento se o valor subiu.
- **Agente que muda de abordagem no meio** (ex.: começou com "só informação", consultou o dashboard de Qualidade e passou a ofertar parcial): não existe uma "abordagem" única por caso. O que se grava é a **trajetória**, com cada oferta, sua faixa e o momento. A análise compara trajetórias ("começou com parcial baixa e escalou" contra "foi direto no total").
- **Cliente com vários motivos** (ex.: "quero cancelar" → "estou com problema financeiro" → "tive reação no estômago"): cada mensagem que declara motivo é marcada (pergunta A12). O caso guarda o motivo de entrada, a sequência de motivos e o **motivo principal**, escolhido no fechamento olhando tudo. Motivo que muda depois de uma oferta ganha a marca "trocou de motivo".
- **Relato de saúde**: é um motivo como qualquer outro, e um dos que mais convertem em retenção. **Não** há fluxo especial nem flag de compliance, e o caso continua no denominador de retenção.
- **Cliente que tenta enviesar** ("já me prometeram reembolso total"): o texto não decide dinheiro. O banco e as mensagens reais do agente decidem.
- **Timestamps**: o Chatwoot e o lake gravam em UTC. Toda regra de tempo é calculada em UTC, e o BRT só é aplicado na tela.
- **Dados recentes**: os últimos dias da coorte aparecem como "ainda mudando" no dashboard, porque o estorno leva dias para ser executado e a disputa pode vir muito depois. **Não há corte fixo de maturidade**: o caso é atualizado sempre que o banco mudar.
- **Mensagens de atividade do sistema** (cerca de 2/3 das linhas): não são mensagens. Só entram como sinal de resolvida, adiada ou reaberta.
- **E-mail antigo citado dentro da mensagem**: é removido antes da leitura.
- **IA fora do ar ou baixa confiança**: a mensagem fica "a confirmar", e o ciclo seguinte reprocessa as falhas.

## Requirements *(mandatory)*

### Functional Requirements

**Escopo e ingestão**

- **FR-001**: O sistema MUST processar somente a conta **GEX Corporation** do Chatwoot. Ficam fora a Gex Affiliate, a Launch X, a conta de outbound de WhatsApp (Sarah Williams) e a caixa "Atendimento | Brasil".
- **FR-002**: O sistema MUST considerar mensagem só a de entrada ou saída não privada. Eventos de sistema entram apenas como sinal de estado.
- **FR-003**: O sistema MUST tratar o bot Sarah Williams e o Copilot como agentes não humanos.
- **FR-004**: O sistema MUST, a cada ciclo, processar:
  - as mensagens novas desde o último ciclo;
  - os casos cujos pedidos tiveram evento financeiro novo no lake.
- **FR-005**: O sistema MUST classificar todas as conversas do escopo, inclusive as etiquetadas como lixo. O filtro "casos reais" é aplicado na leitura.

**Identificação do pedido (Ficha)**

- **FR-006**: O sistema MUST identificar o cliente em duas etapas:
  1. Tentar os dados do cadastro do contato no Chatwoot: e-mail e/ou telefone, o que houver, normalizados.
  2. Sem match, usar os identificadores da **mesma pessoa** na janela (`janela_contato_dias`, 30): outros contatos ligados por e-mail/telefone e o cliente do lake já achado em outra conversa dela (chave `outra_conversa`).
  3. Ainda sem match, extrair por IA os identificadores citados na conversa inteira (cliente e agente) e testá-los na ordem nº de pedido → e-mail → telefone, parando no primeiro que der match.

  Caso sem pedido em andamento MUST ter a Ficha refeita a cada ciclo, sem nova extração (o pedido pode chegar ao lake depois da mensagem).
- **FR-007**: O sistema MUST ser agnóstico de plataforma: a Ficha usa o modelo canônico do lake, qualquer que seja o gateway internacional. Não há regra por formato de código de pedido: quem valida um identificador extraído é o próprio lake.
- **FR-007a**: A unidade de pedido MUST ser o **grupo de pedido** (front + upsells + bumps). Achar qualquer item traz o grupo inteiro.
- **FR-008**: O sistema MUST NOT abrir match por nome. O nome só confirma um match feito por outra chave.
- **FR-009**: Quando uma chave levar a mais de um cliente, o sistema MUST marcar "ambíguo" e não escolher nenhum.
- **FR-010**: O sistema MUST aplicar a janela de relevância aos grupos de pedido do cliente:
  - o grupo citado entra sempre;
  - grupos posteriores à 1ª mensagem ficam fora;
  - grupos anteriores a 60 dias (parâmetro) ficam fora, exceto o citado ou o único grupo do cliente (ambos marcados "fora do prazo de garantia").
- **FR-011**: Para cada grupo restante na janela, o sistema MUST decidir se a conversa trata dele. Pode ligar mais de um grupo ao caso. Na dúvida, fica o grupo do produto da caixa do Chatwoot.
- **FR-012**: O sistema MUST montar, por pedido ligado, uma Ficha com:
  - valor (front + upsells);
  - estornos (tipo, data em UTC, valor, % do pedido, autor quando a plataforma informa);
  - disputas (chargeback e alerta);
  - % reembolsado;
  - valor retido;
  - desfecho financeiro;
  - devolução física, quando a plataforma registra.

**Casos**

- **FR-013**: O sistema MUST agrupar as conversas em Casos:
  - mesmo cliente + mesmo grupo de pedido ⇒ mesmo caso;
  - sem pedido identificado: conversas da mesma pessoa com até 30 dias desde a primeira conversa do caso ⇒ mesmo caso (sem cadeia).

  O fechamento MUST ler o caso inteiro (todas as conversas dele), não só as que chegaram no ciclo.
  O sistema MUST medir os "possíveis casos duplicados" (caso sem pedido de pessoa com outro caso na janela), em % dos casos reais.
- **FR-014**: O sistema MUST reconhecer como a mesma pessoa os contatos diferentes do Chatwoot (e-mail, SMS) que dão match no mesmo cliente do lake **ou** que compartilham e-mail ou telefone (só por hash).

**Classificação por mensagem (Sensor)**

- **FR-015**: O sistema MUST classificar cada mensagem do cliente e cada mensagem do agente com o **catálogo de perguntas** vigente. Cada pergunta é de um de três tipos:
  - escolha entre opções fechadas;
  - sim/não com probabilidade;
  - escala.

  A mensagem é lida com **a conversa inteira até ela** (e as conversas anteriores do mesmo caso, resumidas) e com o resumo da Ficha. Motivo e submotivo não são perguntados por mensagem.
- **FR-016**: Toda pergunta MUST ter opções mutuamente exclusivas, incluindo sempre "outro/indefinido".
- **FR-017**: O sistema MUST gravar, por pergunta:
  - a **distribuição completa** de probabilidades, não só a opção vencedora;
  - a confiança;
  - a distância entre a 1ª e a 2ª opção.
- **FR-018**: **Toda** classificação MUST ser gravada, qualquer que seja a confiança. Cada pergunta tem dois cortes próprios, calibrados no gabarito, que dividem as classificações em três faixas de confiança:
  - **alta** = conta como certa;
  - **média** = "a confirmar";
  - **baixa** = "indefinido": gravada, mas sem valor para a métrica daquela pergunta.

  Nada é apagado; a faixa só diz como a classificação é usada. A **resposta** continua sendo a da pergunta (sim/não, a opção escolhida, o nível da escala); a **faixa** mede o quanto o modelo tem certeza dela.

  Exemplo, na pergunta sim/não "fez oferta?":
  - P(sim) = 0,94 → **sim**, confiança alta;
  - P(sim) = 0,06 → **não**, confiança alta;
  - P(sim) = 0,68 → provável sim, "a confirmar";
  - P(sim) = 0,51 → indefinido.
- **FR-018a**: Uma **amostra priorizada** das classificações "a confirmar" e "indefinido" MUST ir para o Rotulador, onde um humano confirma ou corrige. As mais incertas e as de maior valor em jogo vêm primeiro. Não é tudo, porque nenhum time rotula 100%.

  Cada rótulo humano vira gabarito e é usado para recalibrar os cortes e melhorar as perguntas. Com isso, a fração "a confirmar" deve **cair com o tempo**.
- **FR-018b**: Os dashboards MUST ter um **filtro de confiança**: "tudo" (padrão) ou "só alta confiança". Junto de cada número, MUST mostrar que fração da base ele representa naquele filtro. A qualidade do dado ("% a confirmar" por pergunta, e a tendência) MUST ser um indicador visível.
- **FR-018c**: Cada **pergunta** tem um status: **em certificação** ou **certificada**. Enquanto está em certificação, as métricas dela aparecem no dashboard com o aviso "em certificação". Ela passa a certificada quando a acurácia na faixa alta, medida contra o gabarito, atinge a meta da pergunta.
- **FR-019**: A evidência de cada rótulo MUST ser a mensagem que o gerou, com link para ela no Chatwoot. Não há texto reescrito pela IA.

**Regras (história do caso)**

- **FR-020**: O sistema MUST derivar por regra, a partir das marcas por mensagem e da Ficha:
  - teve oportunidade;
  - tentou reter;
  - tempo e nº de mensagens até a 1ª oferta;
  - nº de rodadas: quantas ofertas o agente fez no caso. Ofertas seguidas sem reação do cliente no meio contam como **uma** rodada, e a última substitui as anteriores;
  - escalonamento (oferta menor → maior, ou direto no total);
  - **trajetória das ofertas**: 1ª oferta, cada oferta seguinte, última oferta e oferta aceita, cada uma com tipo, faixa e autor. Exemplo: parcial 10% → parcial 30% → total;
  - **trajetória do motivo**: motivo de entrada, motivos declarados ao longo do caso, em ordem, e se o motivo mudou depois de uma oferta;
  - estágio final da negociação (o **último estado** vale);
  - já feito antes de atender (autor fora da Gex);
  - perdido na espera (autor fora da Gex);
  - já tratado por outro canal Gex / migrou de canal na espera (autor Logicall);
  - concedeu o total direto;
  - retido falso.
- **FR-021**: O sistema MUST aplicar as regras de silêncio:
  - **sumido** = 24 h sem resposta do cliente depois da nossa última mensagem, independente de a conversa estar resolvida, qualificado pelo que ficou na mesa (oferta · pergunta ou pedido de dado · encerramento);
  - **cobrança** = nova mensagem nossa 30 min ou mais depois de um silêncio;
  - **sumido → voltou**: se o cliente escreve depois das 24 h, o estado passa de Sumido para Voltou, com o tempo de retorno.
  - O "o que ficou na mesa" é uma marca da IA (pergunta B3) na última mensagem do agente antes do silêncio.
- **FR-021a**: O sistema MUST medir o **valor ofertado** em cada oferta:
  - a IA de extração lê o valor citado, absoluto (US$ 15) ou relativo (10%), só nas mensagens marcadas como oferta;
  - uma regra converte o valor em % do valor em jogo, usando a Ficha;
  - outra regra classifica em **faixas configuráveis**.

  Sem pedido identificado, grava o valor como citado, sem %.
- **FR-022**: O sistema MUST calcular o desfecho financeiro:
  - 0% = retido integral;
  - 80% ± 1 = restocking (retenção);
  - outro % parcial = retido com parcial;
  - 100% = reembolso total;
  - chargeback ou alerta de chargeback = **Disputa** (perda).
- **FR-023**: O sistema MUST calcular o valor retido como `valor em jogo − Σ estornos`, por pedido e somado por caso.

**Fechamento do caso (Extrato do Caso)**

- **FR-023a**: O caso tem um **status**:
  - **em andamento**: houve mensagem nas últimas **48 h** (parâmetro);
  - **encerrado**: passou esse tempo sem mensagem.

  **Por que 48 h** (decisão do Gabriel, 29/09): na amostra do motor v1, entre os clientes que voltam depois da nossa mensagem, 89% voltam em 24 h, 96% em 72 h e 99% em 7 dias (mediana de 1,2 h). Em 48 h, a estimativa é de cerca de 93% dos retornos (valor interpolado, não medido). Assim a leitura fecha mais rápido, e o restante reabre o caso normalmente. A fase 1 MUST medir o valor real em 48 h com os dados de 30 dias.

  **Reabertura**: uma mensagem nova num caso encerrado volta o caso para "em andamento", e as 48 h recomeçam. A mudança fica no Extrato como lançamento ("encerrado", "reaberto após 4 dias"), e a taxa de reabertura vira indicador. O caso continua sendo o mesmo (mesmo pedido) e contado uma vez só, no dia de criação.

  A leitura de fechamento (bloco C) **roda de novo sempre que o caso muda**, para o dashboard mostrar a leitura de hoje. Enquanto o caso está em andamento, essa leitura aparece como parcial. Uma mensagem nova num caso encerrado o reabre. O dinheiro pode mudar o desfecho de um caso encerrado a qualquer tempo, sem reabri-lo.
- **FR-024**: O sistema MUST gerar, por caso, o Extrato com:
  - intenção inicial;
  - **motivo principal** e submotivo (taxonomia versionada), decididos olhando o caso inteiro e a trajetória do motivo;
  - motivo de entrada (o primeiro que o cliente deu, inclusive "sem motivo declarado");
  - trocou de motivo depois da oferta (sim/não, sinal de pretexto);
  - motivo real diferente do declarado;
  - era salvável;
  - por que perdeu;
  - checklist do playbook (**fora do MVP**: entra depois da análise do material de playbook da Tatiana);
  - sentimento na entrada e na saída;
  - status de devolução;
  - desfecho.
- **FR-025**: O sistema MUST aplicar regras de coerência entre campos e entre texto × banco. Uma divergência, por exemplo "aceitou 50%" sem estorno ≈ 50%, gera flag e vai para o rotulador.

**Saída e histórico**

- **FR-026**: O sistema MUST manter duas visões:
  - **Atual**: 1 linha por caso e 1 por mensagem × pergunta. É o último estado e é a que o dashboard lê.
  - **Histórico**: só acrescenta linhas, com vigência (de/até), e ganha linha nova apenas quando algum campo muda.

  Pelo histórico dá para responder "o que o dashboard mostrava deste caso no dia X".
- **FR-027**: O sistema MUST registrar em cada leitura:
  - a versão do modelo;
  - a versão do catálogo de perguntas e da taxonomia;
  - a data da leitura em UTC;
  - o custo.
- **FR-028**: O sistema MUST expor a saída para os dashboards Quantitativo (Cockpit) e de Qualidade e para o Rotulador, com links para as conversas e mensagens no Chatwoot.
- **FR-029**: O sistema MUST permitir reprocessar um período histórico sob demanda, depois de uma troca de catálogo, de taxonomia ou de modelo.
- **FR-030**: O sistema MUST gerar a fila de cobrança de devolução (US5).

**Privacidade, segurança e limites**

- **FR-031**: O sistema MUST tratar e-mail, telefone, nome e texto das conversas como PII:
  - mascarar e-mail e telefone no texto enviado ao classificador (a IA de extração é a exceção);
  - não levar texto de conversa para o data lake;
  - manter credenciais fora do código.
- **FR-032**: O sistema MUST NOT tomar nenhuma ação automática sobre o dinheiro ou o atendimento do cliente: não nega reembolso, não responde, não muda prioridade. Esta spec só **classifica e mede**.
- **FR-033**: O sistema MUST registrar falhas por mensagem ou caso e reprocessá-las no ciclo seguinte.

**Coexistência e atribuição**

- **FR-034**: O sistema **substitui** o classificador `cw_contact_classifier`, que hoje não tem consumidor ativo e não funciona bem, sem migração nem compatibilidade com ele. A saída MUST morar num **database próprio** (`gex_atendimento`), separado do `instituto_experience`. O **reprocessamento do histórico** acontece só depois de o motor estar certificado (SC-011), e não faz parte do MVP.
- **FR-035**: O sistema MUST atribuir crédito por ação (US7), em dois grãos (pessoa e trio), **independente do papel** do agente (SAC, retenção ou qualquer outro):
  - quem escreve enquanto há oportunidade aberta (cliente pediu reembolso, sem oferta na mesa, valor não estornado) **tem a oportunidade**;
  - se encaminhar sem ofertar, conta como oportunidade não aproveitada **dele**;
  - quem só atende antes de o cliente pedir reembolso (ex.: dúvida de rastreio) não tem oportunidade;
  - agentes de IA seguem a mesma régua, segregados dos humanos.

### Key Entities *(include if feature involves data)*

- **Conversa**:
  - O que é: um atendimento no Chatwoot.
  - Atributos: canal, caixa (= produto/marca), contato, status, etiquetas, datas em UTC.
- **Mensagem**:
  - O que é: fala do cliente ou do agente, com autor e data.
  - Unidade da classificação por sensor.
- **Marca da Mensagem**:
  - O que é: a resposta a uma pergunta do catálogo para uma mensagem.
  - Conteúdo: distribuição de probabilidades, confiança, faixa de confiança (alta / a confirmar / indefinido) e versões.
- **Caso**:
  - O que é: conversas do mesmo cliente sobre o mesmo pedido ou problema.
  - Grão das métricas de retenção.
- **Cliente**:
  - O que é: a pessoa, reconhecida no lake pelo e-mail ou telefone normalizado.
  - Liga contatos diferentes do Chatwoot.
- **Pedido com Destino**:
  - O que é: uma linha por **grupo de pedido** (front + upsells + bumps) no lake (gold nova, agnóstica de plataforma).
  - Conteúdo: chaves de busca, linhas de venda, estornos com autor, disputas e destino financeiro.
  - Não contém texto de conversa.
- **Ficha do Pedido**:
  - O que é: o vínculo caso × pedido.
  - Conteúdo: a chave que deu o match (contato, código, extração), o resumo financeiro e o status de devolução.
- **Extrato do Caso**:
  - O que é: a história do caso lida como um extrato bancário. Cada lançamento tem data e é um de três tipos:
    - fala classificada ("cliente pediu reembolso", "agente ofertou parcial de 10%", "cliente recusou");
    - evento do banco ("estorno de 30% executado", "chargeback em 40 dias");
    - evento de regra ("sumido", "voltou após 26 h").
  - Tem também um **cabeçalho** com os campos de fechamento, as trajetórias (ofertas e motivos), as métricas derivadas por regra e as flags de coerência e reconciliação.
  - Tem duas visões: atual e histórico.
- **Episódio de Silêncio**:
  - O que é: um período sem resposta do cliente depois de mensagem nossa.
  - Conteúdo: o que ficou na mesa, as cobranças e o resultado (voltou ou sumido).
- **Catálogo de Perguntas e Taxonomia**:
  - O que é: as perguntas versionadas, com tipo, opções, descrições, exemplos de fronteira e corte de confiança.
- **Gabarito**:
  - O que é: casos e mensagens rotulados por humanos.
  - Usado para certificar cada pergunta e calibrar os cortes.
- **Agente / Trio / Turno**:
  - O que é: a base da atribuição (US7).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% das mensagens novas são classificadas em até **1 hora**, e os eventos financeiros do lake entram no ciclo seguinte à carga diária, sem mensagem perdida silenciosamente.
- **SC-002**: A identificação de cliente e pedido cobre pelo menos **79%** dos casos. É o valor medido na amostra de 300: 73% por chave e +6 p.p. pela extração.
- **SC-003**: Nos casos com pedido identificado, os campos de dinheiro têm **zero divergência** contra o gabarito:
  - já feito antes de atender;
  - perdido na espera;
  - desfecho financeiro;
  - restocking × parcial;
  - disputa.

  Cada exceção tem explicação registrada.
- **SC-004**: O número de rodadas e o tempo até a 1ª oferta concordam com o gabarito em pelo menos **95%** dos casos, porque passam a ser contagem por regra.
- **SC-005**: Cada pergunta do dashboard principal (A2, B1, B2, A3, C1, C2, A5, A13 e a parte do C5 decidida pelo modelo) só sai de "em certificação" depois de validada em **50 itens sorteados da faixa alta** (25 "sim" e 25 "não" nas perguntas sim/não), revisados no esquema "bater o olho", com acurácia dentro da meta. Referência: 50/50 ≈ ≥ 93%; 48/50 ≈ ≥ 87%. As demais perguntas ficam "em certificação". (Emenda da constituição 1.2.0, 07/10/2026; antes: 200 exemplos rotulados por pergunta.)
- **SC-006**: O motivo de contato concorda com o gabarito em pelo menos **85%** dos casos no total, e em pelo menos **90%** entre os decididos com confiança alta.
- **SC-007**: A categoria "outro / motivo claro sem categoria" fica abaixo de **10%** dos casos reais em cada motivo.
- **SC-008**: O custo de classificação fica abaixo de **US$ 2 por mil casos** no ciclo diário, somando o sensor por mensagem, a extração e o fechamento.
- **SC-009**: Qualquer número do dashboard de Qualidade pode ser explicado até o caso, a mensagem e a versão da leitura que o geraram, em menos de 2 minutos.
- **SC-010**: Nenhum e-mail, telefone ou texto de conversa é gravado no data lake, e nenhuma credencial fica em código ou em texto versionado.
- **SC-011**: O motor passa **4 semanas seguidas** dentro das metas, com canário semanal de 20 casos no rotulador, antes de o dashboard deixar de exibir o aviso "em certificação".
- **SC-012**: **Prova da classificação por mensagem**, antes de construir o resto:
  - No gabarito, a leitura por mensagem + regras precisa bater ou superar a leitura por conversa inteira em **tentou reter, rodadas, 1ª oferta e aceite**, sem piorar mais de 3 p.p. em nenhum outro campo.
  - Se não bater, volta-se ao desenho por conversa para os campos que pioraram.

## Assumptions

- **Plataformas**:
  - O modelo canônico do lake cobre hoje **BuyGoods, ClickBank e CartPanda**.
  - **PerfectPay** entra na Ficha quando for ingerida no canônico. É uma dependência do time de Dados, não bloqueia o MVP.
  - **Pagar.me** e toda a operação Brasil ficam fora do escopo.
  - O **autor do estorno** só existe onde a plataforma o expõe: hoje, BuyGoods via `notes`, entrando no canônico com o Davi.
- **Janela de relevância**: **60 dias** (prazo de garantia), parametrizável. Escolhe **qual pedido** vale.
- **Janela da pessoa**: **30 dias** (`janela_contato_dias`), parametrizável. Diz **quais conversas** da mesma pessoa contam juntas (identificação e caso sem pedido). Não confundir com a janela de relevância.
- **Idioma e canais**:
  - As conversas são majoritariamente em inglês, via e-mail e SMS.
  - No SMS, o Chatwoot tende a juntar as mensagens do mesmo contato numa conversa só, que é reaberta. No e-mail, cada thread nova é uma conversa nova. O Caso resolve os dois.
- **Ciclo**:
  - A cada hora, em lote, para as conversas. O dinheiro é D-1, porque o lake carrega uma vez por dia.
  - O objetivo é o time líder acompanhar o dia de hoje (retenção, tentativas, motivos, agentes) quase ao vivo, como numa otimização de campanha.
  - O mesmo catálogo de perguntas foi desenhado para ser reaproveitado em tempo real pelo futuro **Assistente de IA** (outro projeto).
- **Taxonomia**:
  - Parte do "Cardápio da Classificação": 14 motivos, submotivos reconstruídos por cluster e aprovados pelo Gabriel.
  - O catálogo de perguntas v0 está em [jev-triagem-e-catalogo.md](./jev-triagem-e-catalogo.md).
- **"Tentou reter"**: vale a definição atual (proposta concreta) até os exemplos pendentes do Gabriel.
- **Gabarito**:
  - Parte das 30 conversas do Gabriel e cresce em lotes.
  - As mensagens de baixa confiança são priorizadas na fila do rotulador, para chegar a 200 exemplos por pergunta com menos esforço.
- **Dependências**:
  - Postgres do Chatwoot (read-only);
  - silver canônica do lake (`dim_cliente`, `fct_transacoes`, `fct_eventos_pos_venda`) e bronze BuyGoods;
  - chave de API do provedor de IA;
  - tabela agente → trio → turno (só para a US7).
- **Fora desta spec** (vão para o projeto Assistente de IA, com o backlog em [`docs/backlog/assistente-ia-copiloto.md`](../../docs/backlog/assistente-ia-copiloto.md), ou para depois):
  - fila P0–P3 e prioridade escrita de volta no Chatwoot;
  - roteamento;
  - deflexão de rastreio pelo bot;
  - próxima melhor oferta;
  - checagem antes de enviar;
  - alertas em tempo real ao supervisor;
  - triagem de respostas de SMS e e-mail fora do Chatwoot;
  - follow-up pós-retenção;
  - redesenho visual dos dashboards.
