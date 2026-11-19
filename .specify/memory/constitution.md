<!--
Sync Impact Report
- Versão: 1.1.0 → 1.2.0 (MINOR: princípio IV ampliado de forma material: escopo e tamanho da amostra
  da certificação; emenda proposta em 2026-09-30, docs/backlog/emenda-certificacao.md, aprovada pelo
  Gabriel em 2026-10-07)
- Princípio modificado: IV. Confiança explícita e certificação contínua (novo item "Escopo e amostra
  da certificação"; nome mantido)
- Seções adicionadas: nenhuma. Seções removidas: nenhuma
- Afetados (revisar na mesma rodada, regra de Governança): spec 001 SC-005 (exigia 200 exemplos por
  pergunta); templates não mudam (leem a constituição em tempo de execução)
- TODOs pendentes: nenhum
- Histórico: template (sem versão) → 1.0.0 em 2026-09-29 → 1.1.0 em 2026-09-29 (princípio IV ampliado:
  dois níveis de certificação, faixas de confiança, ciclo de melhoria, filtro de confiança)
- Princípios: 10 novos (I–X), substituindo os 5 placeholders do template
- Seções adicionadas: "Restrições de Escopo e Stack", "Fluxo de Desenvolvimento e Quality Gates", "Governança"
- Seções removidas: nenhuma (placeholders preenchidos)
- Templates: nenhum alterado. plan-template, spec-template e tasks-template leem a constituição em tempo
  de execução; o "Constitution Check" do plan deve verificar os princípios I–X
- TODOs pendentes: nenhum
-->

# Constituição — GEX Classificação de Atendimentos

## Core Principles

### I. Dinheiro vem do banco, negociação vem do texto

Fatos financeiros MUST vir do data lake: estorno, valor, %, autor, disputa, valor retido, desfecho
financeiro.
- O texto da conversa MUST NOT decidir fato financeiro. O cliente pode escrever "já me prometeram o
  total", e o agente pode prometer sem executar.
- A classificação MUST tentar identificar o pedido **antes** de ler o texto, e MUST passar a Ficha
  como contexto.
- Onde não há match, os campos de dinheiro gravam "pedido não identificado". Não se estima.

**Rationale**: os campos de dinheiro eram os que mais erravam lidos só pelo texto (23–27%). O banco é
exato onde há match.

### II. Nada é descartado

Toda conversa e toda mensagem do escopo MUST ser classificada e gravada, inclusive spam, duplicado e
sem pedido identificado.
- O filtro ("casos reais", conta, caixa) é aplicado **na leitura**, nunca na gravação.
- Falhas (IA fora do ar, sem match, baixa confiança) MUST ser registradas e reprocessadas. É proibido
  perder uma conversa silenciosamente.

**Rationale**: um recorte feito na gravação não se desfaz. Um recorte feito na leitura se revê a
qualquer momento.

### III. Sensor + Regras

O trabalho é dividido em duas partes:
- **A IA classifica.** Cada pergunta tem opções fechadas e mutuamente exclusivas, sempre com
  "outro/indefinido", e a resposta é uma distribuição de probabilidades.
- **As regras montam a história.** Contagem, sequência, tempo, trajetória, estado e desfecho são
  regra determinística sobre as marcas e a Ficha. É proibido pedir ao modelo para contar ou
  reconstruir uma sequência que as regras conseguem derivar.

A IA MUST NOT gerar texto livre como rótulo. A evidência de um rótulo é a mensagem que o gerou.

**Rationale**: o modelo acerta muito menos quando conta (46% em rodadas) do que quando classifica. A
regra acerta por definição.

### IV. Confiança explícita e certificação contínua

Toda pergunta do catálogo e toda opção da taxonomia MUST ter versão. A certificação acontece em
dois níveis:
- **Classificação individual**: **toda** classificação é gravada, com a distribuição completa de
  probabilidades. Os cortes de confiança da pergunta dividem as classificações em alta (certa),
  média ("a confirmar") e baixa ("indefinido"). É proibido apresentar uma classificação média ou
  baixa como certa, e é proibido apagá-la.
- **Pergunta**: fica "em certificação" até que a acurácia da faixa alta, medida contra o
  **gabarito** humano, atinja a meta. Até lá, as métricas dela aparecem com esse aviso.
- **Escopo e amostra da certificação** (emenda de 2026-10-07):
  - Só as perguntas que alimentam o dashboard principal MUST ser certificadas: pediu reembolso (A2),
    fez oferta (B1), tipo de oferta (B2), aceitou (A3), motivo (C1), submotivo (C2), ameaçou disputa
    (A5), acusou golpe (A13), e a parte do "por que perdeu" decidida pelo modelo (C5). As demais
    ficam "em certificação" até alguém precisar delas.
  - Mede-se só a faixa alta (a que acende indicador): **50 itens sorteados por pergunta**; nas
    perguntas sim/não, 25 "sim" e 25 "não". Referência: 50/50 certos ≈ acurácia ≥ 93% (95% de
    confiança); 48/50 ≈ ≥ 87%.
  - Revisão no esquema "bater o olho": o sistema mostra a resposta do motor e o humano confirma ou
    corrige. Rótulos humanos que já existem contam.
- **Ciclo de melhoria**: uma amostra priorizada das incertas vai para rotulagem humana. Os rótulos
  viram gabarito e recalibram os cortes e as perguntas. A fração "a confirmar" é um indicador
  visível e MUST cair com o tempo.
- **Dashboards**: oferecem o filtro "tudo" / "só alta confiança" e mostram a cobertura de cada
  recorte.

**Rationale**: fingir certeza destrói a confiança no dashboard, e sem versão o histórico quebra.

### V. Rastreabilidade de ponta a ponta

Todo número exibido MUST poder ser explicado até o caso, a mensagem e a leitura que o geraram, com
link para o Chatwoot.
- O **Extrato do Caso** registra cada lançamento com data: fala classificada, evento do banco e
  evento de regra.
- Toda leitura MUST registrar o modelo, a versão do catálogo e da taxonomia, a data em UTC e o custo.
- O **histórico** só acrescenta linhas e ganha linha nova apenas quando algo muda. A visão atual é o
  último estado.

**Rationale**: um número que a liderança não consegue auditar não muda o comportamento do time.

### VI. Classifica e mede, nunca age

O sistema MUST NOT tomar nenhuma ação sobre o cliente ou o dinheiro: não responde, não nega nem
concede reembolso, não muda prioridade nem atribuição, não escreve no Chatwoot.
- Ações (fila, roteamento, sugestão de resposta) pertencem ao projeto **Assistente de IA**
  (`docs/backlog/assistente-ia-copiloto.md`). Nele, decisões sobre dinheiro são sempre humanas.

**Rationale**: separar medir de agir protege o cliente, a relação com as plataformas e a
credibilidade da medição.

### VII. PII e segurança

E-mail, telefone, nome e texto de conversa são PII.
- Texto de conversa MUST NOT ir para o data lake. No lake, só dado de pedido, com chaves de busca
  normalizadas.
- E-mail e telefone MUST ser mascarados no texto enviado a modelos externos de classificação. A
  única exceção é a etapa de extração de identificadores.
- Credenciais MUST NOT ficar em código, repositório ou documento. O lugar delas é variável de
  ambiente no MVP e gerenciador de segredos em produção.
- Credencial exposta é rotacionada imediatamente.

**Rationale**: o texto de atendimento é o dado mais sensível da empresa, e já houve credencial em
texto puro.

### VIII. UTC por baixo, BRT só na tela

Todo timestamp é gravado e calculado em UTC: regras de tempo, janelas e episódios. A conversão para
America/Sao_Paulo acontece só na apresentação.

**Rationale**: o Chatwoot e o lake gravam em UTC, e misturar fusos gera erros silenciosos de horas.

### IX. Simplicidade com erro medido

Começar pela regra mais simples que resolve e **medir** o erro que ela deixa, em vez de complicar de
antemão.
- Uma regra mais complexa só entra quando a medição mostra que o erro passou do limite combinado.
  Exemplo: casos sem pedido são revistos se passarem de 5%.
- Mudança de arquitetura (ex.: classificação por mensagem) MUST ser **provada** no gabarito contra
  a alternativa antes de ser construída.
- Riscos conhecidos e aceitos MUST ser registrados com o critério de revisão.

**Rationale**: complexidade não medida vira manutenção sem ganho comprovado.

### X. Agnóstico de plataforma

A lógica de identificação, Ficha e desfecho MUST funcionar sobre o **modelo canônico** do lake, sem
código específico por gateway (BuyGoods, ClickBank, CartPanda, PerfectPay…).
- O que varia por plataforma (padrão de código de pedido, disponibilidade do autor do estorno) MUST
  ficar em **catálogo configurável**.
- A unidade de pedido é o **grupo de pedido** (front + upsells + bumps).

**Rationale**: a operação roda em várias plataformas, e novas entram sem aviso.

## Restrições de Escopo e Stack

- **Escopo**: conta GEX Corporation do Chatwoot. Ficam fora a Gex Affiliate, a Launch X, o outbound
  de WhatsApp (Sarah Williams) e toda a operação Brasil (caixa "Atendimento | Brasil", Pagar.me).
- **Mensagem real**: `message_type IN (0,1) AND private = false`. Os bots (Sarah Williams, Copilot)
  não contam como agente humano.
- **Armazenamento**: database próprio `gex_atendimento` no RDS, separado do `instituto_experience`.
  A tabela `cw_contact_classifier` é substituída, sem compatibilidade com ela.
- **Data lake**:
  - O que for do lake segue as convenções do repo `gex-infra-aws` (skill `gex-datalake`):
    Iceberg, Terraform, Step Functions e nomenclatura `fct_`/`dim_`/`met_`.
  - O canônico mora na silver.
  - Todo job passa por **dev antes de prod**, porque o merge em `main` aplica em prod
    automaticamente.
- **Modelos**:
  - Classificação: modelo de decisão com probabilidade calibrada (Jev, via OpenRouter).
  - Extração de identificadores e valores: LLM generativo, escolhido por bake-off.
  - Trocar de modelo exige recertificação (princípio IV).
- **Documentação**: em português.

## Fluxo de Desenvolvimento e Quality Gates

- **Fluxo**: Spec Kit, na ordem `specify` → `clarify` → `plan` → `tasks` → `implement`.
  - Regras de negócio moram na `spec.md`.
  - Stack e desenho técnico moram no `plan` e nos documentos de apoio da feature.
- **Gates obrigatórios antes de publicar no dashboard**:
  1. Regressão contra o gabarito, por pergunta, dentro do corte definido.
  2. Teste de reconciliação sem rotular (ofertado × executado no banco).
  3. Checagem de PII: nada de texto de conversa no lake, nada de credencial no repositório.
  4. Canário: 4 semanas dentro das metas antes de retirar o aviso "em certificação".
- **Prova antes de arquitetura**: uma mudança estrutural só é construída depois de vencer a
  alternativa no gabarito.
- **Plano**: todo `plan.md` MUST ter um "Constitution Check" que verifica os princípios I–X e
  justifica qualquer violação na tabela de complexidade.

## Governança

- Esta constituição prevalece sobre preferências de implementação. Em conflito, ela vence ou é
  emendada.
- **Emenda**:
  - Proposta escrita com o motivo, aprovada pelo Gabriel (dono do projeto), registrada com data e
    com o Sync Impact Report.
  - Specs e plans afetados são revisados na mesma rodada.
- **Versionamento semântico**:
  - MAJOR: remove ou redefine um princípio.
  - MINOR: acrescenta um princípio ou seção, ou amplia a orientação de forma material.
  - PATCH: redação e esclarecimentos.
- **Conformidade**: todo `plan` e toda revisão de código verificam os princípios. Uma violação só
  entra com justificativa registrada.

**Version**: 1.2.0 | **Ratified**: 2026-09-29 | **Last Amended**: 2026-10-07
