# Backlog: Assistente de IA / Copiloto do Atendimento

**Status**: ideia guardada, para começar **depois** que o classificador (spec 001) estiver rodando e certificado.

**Origem**: triagem de 29/09/2026 da conversa do Gabriel sobre aplicações do Jev no fluxo de retenção. Ver [jev-triagem-e-catalogo.md](../../specs/001-classificacao-atendimentos/jev-triagem-e-catalogo.md).

**Por que depois**: o copiloto reaproveita o **mesmo catálogo de perguntas** do classificador, rodando em tempo real, e a **matriz do que funciona** que o classificador gera. Sem o classificador certificado, o copiloto sugeriria às cegas.

## Arquitetura

Três camadas:
- **Sensor**: o Jev, com as mesmas perguntas do classificador.
- **Cérebro**: regras, Ficha e gold, que decidem fila, rota e oferta.
- **Voz**: um LLM que escreve o rascunho, e o agente aprova.

Como roda:
- Webhooks do Chatwoot (mensagem criada, conversa resolvida) chamam uma função na AWS.
- A função devolve prioridade, labels e atributos via API do Chatwoot.
- Sem tela nova: a fila aparece na interface nativa do agente.

## Funcionalidades

### Durante o contato (tempo real)

- **Fila inteligente P0–P3**. A pontuação é a soma de:

  | Fator | Pontos |
  |---|---|
  | Valor do bundle inteiro | 0–40 |
  | Ainda não reembolsado | +20 |
  | Já reembolsado total | −30 |
  | Ameaça de disputa com confiança ≥ 0,7 | +30 |
  | Irritação × 2 | 0–20 |
  | Irritação subindo por 3 mensagens | +10 |
  | Cada minuto acima do SLA | +1 |

  - Fraude ("não reconheço a compra") sai da pontuação e vai para uma fila própria. Saúde **não** tem fluxo especial (decisão de 29/09).
  - O resultado vira a prioridade nativa do Chatwoot.
  - **Calibrar simulando sobre o histórico do classificador antes de ligar.**
- **Roteamento**:
  - P0 vai para os closers com maior retenção real;
  - cada motivo vai para o agente que mais retém naquele motivo.
- **Deflexão de rastreio**: intenção "rastreio" com confiança alta faz o bot responder com o tracking da gold. É talvez o maior 80/20 de capacidade. O classificador mede o tamanho dessa oportunidade antes.
- **Próxima melhor oferta**:
  - A tabela submotivo × perfil (valor, dias desde a compra, uso) × oferta → retenção real vem do classificador.
  - O copiloto sugere a oferta e o LLM escreve.
  - Quem escolhe a oferta é a tabela, não o Jev.
- **Checagem antes de enviar**: as perguntas B5 e B1 do catálogo rodam sobre o rascunho do agente e avisam antes do envio. Exemplos: "promete fora da política?", "oferece o total sem tentar parcial?", "tom agressivo?".
- **Alertas ao supervisor**:
  - pediu reembolso há N mensagens e ninguém ofertou;
  - irritação ≥ 8 e subindo;
  - P0 sem resposta acima do SLA;
  - estágio "esfriando".

### Antes do contato

- **Triagem de respostas de SMS e e-mail** fora do Chatwoot: um pedido de reembolso ou uma ameaça de disputa abre uma conversa já priorizada.
- **Tickets de ClickBank e BuyGoods** na mesma fila única.
- **Rastreio atrasado + intenção**: abordagem proativa antes de o cliente ir para o cartão.

### Depois do contato

- **Follow-up pós-retenção**: quem aceitou parcial entra num follow-up curto monitorado pelo Jev. Ataca o "retido falso", que o classificador já mede.
- **Coaching semanal**: as 3 melhores e as 3 piores conversas de cada agente, escolhidas pelo classificador.

## Questões de organização em aberto

- **O papel do SAC**: com o copiloto, boa parte do SAC pode virar IA, e os agentes mudam de papel (SAC hoje, retenção amanhã). A atribuição do classificador já é **independente do papel** (FR-035 da spec 001). O copiloto deve seguir a mesma régua.

## Regras de ouro

- Decisão que mexe no dinheiro do cliente **sempre com humano**. Negar reembolso nunca é automático.
- O texto do cliente não decide dinheiro, porque o cliente pode tentar enviesar ("já me prometeram o total"). Quem decide é a gold.
