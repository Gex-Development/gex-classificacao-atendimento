# Jev: triagem das ideias, catálogo de perguntas v0 e mapa da jornada de retenção

**Uso**: insumo da [spec.md](./spec.md) e do `/speckit-plan`.

Este documento parte da conversa do Gabriel no Claude web sobre aplicações do Jev no fluxo de retenção (29/09/2026) e do bake-off de 28/09. As ideias foram separadas em três destinos:
- **Classificador**: esta spec;
- **Assistente**: o futuro projeto do assistente de IA dos agentes;
- **Consumo**: análises e dashboards que usam a saída do classificador, sem mudar o motor.

## 1. Triagem

| Ideia do documento | Destino | Nota |
|---|---|---|
| Três camadas: sensor (Jev), cérebro (regras + gold), voz (LLM) | **Classificador** (sensor + cérebro) · **Assistente** (voz) | O classificador não escreve texto |
| §2A: perguntas em toda mensagem do cliente | **Classificador** | Rodam em lote, não em tempo real. É a mudança principal da spec: classificar por mensagem |
| §2B: perguntas em toda mensagem do agente | **Classificador** | Resolve a contagem de rodadas, o escalonamento e o tempo até a 1ª oferta por regra |
| §2C: ficha no encerramento | **Classificador**, como Extrato do Caso | Fechamento por **caso**, não por conversa |
| "Muita métrica sai das tags sem chamar o Jev de novo" | **Classificador** (regras) | É o princípio "a história vem das regras" |
| §3: triagem de SMS/e-mail fora do Chatwoot, tickets ClickBank/BuyGoods | **Assistente** / depois | Muda o fluxo operacional; o classificador só lê o que está no Chatwoot |
| §3: rastreio atrasado + intenção, abordagem proativa | **Assistente** | Ação. O dado de "rastreio parado" pode entrar na Ficha depois |
| §3: follow-up pós-retenção | **Assistente** | A *medição* do "retido falso" entra no classificador (US4) |
| §4: fila P0–P3, prioridade no Chatwoot, roteamento | **Assistente** | Ação sobre o atendimento, e a spec proíbe ação automática (FR-032). Mas a fórmula pode ser **simulada** sobre o histórico classificado, para calibrar antes de ligar |
| §4: deflexão de rastreio | **Assistente** | O classificador mede o tamanho da oportunidade: % dos casos com intenção "rastreio" |
| §4: próxima melhor oferta (NBO) | **Consumo → Assistente** | A tabela submotivo × perfil × oferta → retenção real **sai do classificador** (matriz "o que funciona"). A sugestão ao agente é do Assistente |
| §4: checagem antes de enviar | **Assistente** | As mesmas perguntas da §2B ("fora da política?", "total sem tentar parcial?") rodam antes do envio, e o catálogo é compartilhado |
| §4: alertas ao supervisor | **Assistente** | O classificador pode entregar a versão diária em lote ("ontem: 40 casos pediram reembolso e ninguém ofertou") como consumo |
| §5: funil por motivo, retenção real, matriz do que funciona, comportamentos vencedores, auditoria de 100%, top 3 / bottom 3 para coaching | **Consumo** | Tudo sai da saída do classificador. É o dashboard de Qualidade |
| §6: upstream (submotivo × afiliado, promessa do anúncio, × página do funil, × SKU, entrega) | **Consumo** + 1 pergunta no classificador | A pergunta "cita promessa do anúncio?" entra no catálogo. Os cruzamentos usam o lake (`dim_afiliado`, `fct_parametros_url`, `dim_produto`) |
| §7: métricas do cockpit qualitativo | **Consumo** | Encaixam no mapa da jornada (§4 abaixo) |
| §8: webhooks + função na AWS + escrita de volta no Chatwoot | **Assistente** | O classificador roda em lote diário. O desenho por mensagem deixa pronto para migrar para webhook depois |
| §8: normalização (e-mail minúsculo, telefone E.164) | **Classificador** | FR-006 |
| §9: regras de ouro das perguntas | **Classificador** | Viraram FR-015 a FR-019 |
| §10: riscos (acurácia, manipulação por contexto, humano no dinheiro) | **Classificador** | 200 exemplos por pergunta (SC-005); o texto não decide dinheiro; FR-032 proíbe ação automática |
| §11: roadmap | Parcial | As semanas 1–4 são esta spec. Os meses 2–3 são o Assistente |

**Ajustes ao documento:**

- **"Idioma EN/ES" e "pediu humano / frustrado com o bot"**: não entram. Hoje não há bot atendendo nem fila por idioma, e isso só faz sentido no Assistente.
- **"Retenção real em 60 dias"**: vira **sem corte**. O caso é atualizado sempre que o banco registra evento. O dashboard mostra o recorte em 60 dias como leitura, não como regra.
- **O doc fala em R$**: a operação é em **US$**.
- **Desfecho "disputa aberta"**: o lake só registra a disputa quando já virou evento. Desfecho = **Disputa**, para chargeback e alerta (decisão do Gabriel, 29/09).

## 2. Por que classificar por mensagem

1. **Contagem e sequência passam a ser regra.** O Jev acertou 46% nas rodadas contra 69% da cascata, porque perguntas independentes não contam. Com a marca "fez oferta? tipo? valor?" em cada mensagem do agente, rodadas, escalonamento e tempo até a 1ª oferta viram conta exata.
2. **Evidência sem texto livre.** O Jev não cita. A evidência vira *a mensagem com maior probabilidade*, com link. Isso substitui a "frase citada" do desenho antigo.
3. **Curva, não foto.** Irritação por mensagem dá o delta entrada → saída e mostra onde o caso virou.
4. **O mesmo catálogo serve ao Assistente** em tempo real, sem retrabalho.
5. **O custo é irrelevante.** Com o Jev a US$ 0,042 por milhão de tokens de entrada, uma mensagem com contexto de cerca de 2 mil tokens custa cerca de US$ 0,0001. Um caso com 10 mensagens mais o fechamento sai a cerca de US$ 0,002.

### 2.1 Os pontos fracos (o risco de mudar a arquitetura)

| # | Risco | O que pode dar errado | Mitigação |
|---|---|---|---|
| 1 | **Falta de contexto** | Ler "estou com problema financeiro" sem o que veio antes e errar o papel da mensagem | Cada mensagem é lida com **a conversa inteira até ela** + a Ficha. O Jev aceita até 32 mil tokens, o que cobre quase todas as conversas. Motivo e submotivo **não** são perguntados por mensagem, só no fechamento do caso |
| 2 | **Erro que se soma** | As regras confiam nas marcas. Uma oferta falsa em qualquer uma das 10 mensagens já faz "tentou reter = sim": com 2% de falso positivo por mensagem, o caso erra cerca de 18% das vezes. Uma oferta real perdida muda rodadas e 1ª oferta | Corte de confiança alto nas perguntas que alimentam regras de "qualquer uma" (B1). Uma pergunta de conferência no fechamento ("houve oferta concreta no caso?"), e divergência vira flag. O banco confirma o que foi executado |
| 3 | **Mensagem com vários atos** | Um e-mail com oferta + pergunta + pedido de devolução. Pergunta de escolha única força um só | Atos viram perguntas **sim/não separadas** (B1, B4…). Escolha única só onde é mesmo exclusivo (B3: o que ficou na mesa) |
| 4 | **E-mail longo e histórico citado** | Thread com 30 respostas citadas repete o texto e confunde o modelo | Remover o histórico citado antes da leitura (já é regra). Resumir as conversas anteriores do caso |
| 5 | **Rotular dá mais trabalho** | O gabarito passa a ser por mensagem: 200 exemplos por pergunta é mais do que 30 conversas | Aprendizado ativo: o rotulador mostra primeiro as mensagens em que o modelo está em dúvida. Um caso rotulado rende cerca de 10 mensagens |
| 6 | **Incoerência na sequência** | A mensagem 3 diz "aceitou" e a 5 diz "recusou firme" | É vida real (o cliente muda de ideia). A regra usa o **último estado**, e a oscilação vira dado: "voltou atrás" |
| 7 | **Custo de reprocessar** | Trocar uma pergunta obriga a reclassificar todas as mensagens do histórico | Reprocessa só a pergunta que mudou, porque as perguntas são independentes. O custo por mensagem é de centésimos de centavo |
| 8 | **Respostas prontas** | O mesmo template do agente é classificado milhares de vezes | Cache por texto normalizado (mesmo texto + mesmo contexto relevante → mesma marca) |

**Decisão (Gabriel, 29/09)**: o risco 2 é **aceito**. Deve afetar uma minoria dos casos, e as mitigações acima bastam. Revisitar só se a prova SC-012 mostrar impacto relevante.

**Conclusão**: o risco maior é o 2 (erro que se soma), e ele é mensurável. Por isso a spec exige a prova SC-012 antes de construir o resto: por mensagem + regras contra conversa inteira, no gabarito. Se perder, volta-se ao desenho por conversa **só nos campos que pioraram**.

## 3. Catálogo de perguntas v0

Os tipos são: **C** = escolha fechada (sempre com "outro/indefinido"), **N** = sim/não com probabilidade, **S** = escala. O contexto é as últimas N mensagens + o resumo da Ficha em JSON, com a PII mascarada.

### A. Toda mensagem do cliente

| # | Pergunta | Tipo | Opções / escala | Alimenta |
|---|---|---|---|---|
| A1 | Intenção desta mensagem | C | rastreio · dúvida de uso · pedido de reembolso · cancelamento de assinatura · reclamação · confirmação/resposta a oferta · quer comprar mais · outro | Intenção inicial, funil |
| A2 | Pede reembolso ou cancelamento? | N | — | Funil: "pediu" |
| A3 | Estágio da negociação | C | explorando · pediu reembolso · recebeu oferta (respondendo) · contra-proposta · aceitou · recusou firme · esfriando · n/a | Estágio final, aceite |
| A4 | Irritação | S | 0–10 | Curva e delta de sentimento |
| A5 | Ameaça de disputa (banco, cartão, plataforma, PayPal, advogado, review público)? | N | — | Risco, era salvável |
| A6 | Relata problema de saúde ou reação ao produto? | N | — | Sinal para a trajetória do motivo (Saúde). Sem fluxo especial: é um dos motivos que mais convertem |
| A7 | "Não reconheço a compra" / suspeita de fraude? | N | — | Fluxo próprio, upstream (afiliado) |
| A8 | Sinal de abertura (hesita, pergunta "e se…", pergunta do produto)? | N | — | Oportunidade perdida: abertura sem oferta |
| A9 | Cita promessa do anúncio? | N | — | Upstream: afiliado/criativo que promete demais |
| A10 | Informa devolução ou rastreio de devolução? | N | — | Status de devolução (US5) |
| A11 | Diz que já recebeu reembolso ou estorno por fora? | N | — | Reconciliação com o banco |
| A12 | Motivo declarado **nesta** mensagem | C | 14 motivos do Cardápio + "nenhum" | Trajetória do motivo, "trocou de motivo depois da oferta" |

### B. Toda mensagem do agente

| # | Pergunta | Tipo | Opções / escala | Alimenta |
|---|---|---|---|---|
| B1 | Fez oferta concreta? | N | — | Tentou reter, rodadas, tempo até a 1ª oferta |
| B2 | Tipo de oferta | C | parcial (fica com o produto + % ou valor de volta) · restocking · troca · produto grátis/bônus · desconto na próxima · prazo · reembolso total · nenhuma | Trajetória, matriz do que funciona |
| B3 | O que fica na mesa ao fim da mensagem | C | oferta · pergunta/pedido de dado · encerramento/conclusão · informação sem pergunta | Qualifica o Sumiu |
| B4 | Pede a devolução do produto ou o rastreio? | N | — | Status de devolução (US5) |
| B5 | Promete algo fora da política? | N | — | Auditoria |
| B6 | Responde o que o cliente perguntou? | N | — | Qualidade da resposta |
| B7 | Tom e empatia | S | 1–5 | Qualidade, coaching |
| B8 | Justificativa da oferta | C | as 8 opções do Cardápio | O que funciona |

**O valor da oferta não é pergunta do Jev**, porque os agentes ofertam qualquer número (7%, 8%, 10%…) e às vezes em valor absoluto (US$ 15). Funciona assim:
1. Nas mensagens com B1 = sim, a **IA de extração** lê o valor citado e a unidade (% ou US$).
2. Uma **regra** converte para % do valor em jogo, usando a Ficha.
3. Outra **regra** põe o valor numa **faixa configurável**. Faixas iniciais: 1–9% · 10–19% · 20–29% · 30–49% · 50–79% · 80% (restocking) · 81–99% · 100%. São recalibradas pela distribuição real.

O executado vem do banco, e "ofertado × executado" é checado por regra.

### C. Fechamento do caso (Extrato do Caso)

| # | Pergunta | Tipo | Nota |
|---|---|---|---|
| C1 | Motivo | C | 14 do Cardápio, com descrições e exemplos de fronteira |
| C2 | Submotivo | C | Condicional ao motivo; reconstruído por cluster |
| C3 | Motivo real diferente do declarado? | N | Ex.: diz "não funcionou", mas o problema é financeiro |
| C4 | Era salvável? | N | Não era com disputa já aberta ou produto que nunca chegou. Protege o agente |
| C5 | Por que perdeu | C | não ofertou · ofertou tarde · oferta fraca · demorou a responder · problema real não resolvido · irredutível · já tinha disputa · outro. Só em caso perdido |
| C6–C12 | Checklist do playbook | N × 6–8 | **Fora do MVP.** Entra depois da análise do material de playbook que a Tatiana vai mandar |
| C13 | Satisfação no fim | S | 0–10, que é o "como termina" |

**Por regra, não por pergunta**, saem:
- teve oportunidade;
- tentou reter;
- 1ª oferta (tempo e nº de mensagens);
- rodadas;
- escalonamento;
- aceite;
- sumiu e o que ficou na mesa;
- cobrança;
- já feito;
- perdido na espera;
- desfecho financeiro;
- retido falso;
- status de devolução;
- delta de irritação.

## 4. Mapa da jornada de retenção

Cada etapa, o que responde e de onde vem:

| # | Etapa | Pergunta de negócio | Fonte |
|---|---|---|---|
| 1 | **Chegada** | Por que veio? Irritado? Já chegou com disputa? | A1, A4, A5, C1–C3 |
| 2 | **Dinheiro antes de nós** | O dinheiro já tinha saído antes de falarmos? Por fora ou por outro canal nosso (Logicall)? | Banco: já feito antes de atender / já tratado por outro canal Gex |
| 3 | **Espera** | Quanto demoramos? Perdemos na espera? | Chatwoot + banco: perdido na espera |
| 4 | **Pedido** | Pediu reembolso ou cancelamento? | A2 |
| 5 | **Oportunidade** | Havia valor em jogo e espaço para ofertar? Houve sinal de abertura? | Regra + A8 + Ficha |
| 6 | **Oferta** | Ofertou? O quê? Quando? Escalonou? Justificou? | B1, B2, B8 + regra |
| 7 | **Reação** | Aceitou, contra-propôs, recusou ou sumiu na oferta? | A3 + regra de silêncio (B3) |
| 8 | **Cobrança do silêncio** | Cobrou antes de o cliente sumir? O cliente voltou? | Regra |
| 9 | **Execução** | O executado no banco = o ofertado? | Banco × B2 |
| 10 | **Desfecho** | Retido integral / parcial / restocking / total / disputa, em US$ | Banco |
| 11 | **Devolução** | Pediu o produto de volta? Voltou? | B4, A10, banco (quando houver) |
| 12 | **Depois** | Retido falso (disputa depois)? Voltou a contatar? Recomprou? | Banco (qualquer tempo) + Casos |

Com isso, o playbook é auditado etapa por etapa. "Não reteve" deixa de ser um número só e passa a ter causa: não ofertou, ofertou tarde, ofertou fraco, perdeu na espera, já tinha disputa, não era salvável.

## 5. Ideias a mais (além do documento)

1. **Recompra depois do atendimento.** Pelo lake, o cliente retido comprou de novo em 90 dias? Mostra se a retenção preserva o cliente ou só adia o reembolso. Custo zero de IA.
2. **Retido falso como métrica de primeira classe.** Parcial ou restocking seguido de disputa. Separa "oferta que segura" de "oferta que só atrasa". Está na US4.
3. **Oportunidade perdida por abertura.** Cliente deu sinal de abertura (A8) e a mensagem seguinte do agente não tem oferta. É o momento exato para o coaching.
4. **Assinaturas.** Para produto recorrente, "cancelamento de assinatura" é outra negociação: retido = assinatura ativa no ciclo seguinte (`fct_assinaturas`). Vale um recorte próprio no funil.
5. **Promessa × execução.** O agente prometeu X% (B2) e o banco mostra outro valor, ou nada. Isso gera a fila "prometido e não executado", que é dinheiro e reputação.
6. **Simular a fila P0–P3 sobre o histórico** antes de ligar o Assistente. Mostra quantos casos seriam P0 e qual a retenção real deles, para calibrar a fórmula com dado e não com chute.
7. **Aprendizado ativo no rotulador.** Mostrar primeiro as mensagens de menor distância entre a 1ª e a 2ª opção. Chega nos 200 exemplos por pergunta com bem menos rótulos.
8. **Instabilidade do modelo.** Reclassificar uma amostra fixa a cada troca de versão e medir quantos rótulos mudam sem informação nova. É o alarme de regressão.

## 6. Decisões pendentes

| # | Decisão | Quem / estado |
|---|---|---|
| 1 | Checklist final do playbook (C6–C12) | Adiado: depois do material da Tatiana |
| 2 | Faixas de parcial | ✅ Faixas configuráveis a partir do valor extraído, calibradas pela distribuição real (29/09) |
| 3 | Prazo de garantia | ✅ 60 dias (29/09) |
| 4 | `cw_contact_classifier` | ✅ Substituir, com database novo e dedicado (29/09) |
| 5 | Política do SAC | ✅ Crédito independente do papel (29/09) |
| 6 | Qual LLM faz a extração de chaves (GPT, Gemini, Claude) | Técnico: bake-off no plan |
