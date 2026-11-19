# Atendimento: estorno informado ao cliente diferente do processado (30/09/2026)

**Status:** anotado a pedido do Gabriel, que vai tratar com o time de atendimento. Não é problema do motor.

## O caso

- **Conversa:** Chatwoot 743939 (caso 750925). **Conta BuyGoods:** 13086 (produto Gelagen).
- **Pedidos:** compra principal de 6 frascos (US$ 318,11 com imposto) e upsell 1 de 12 frascos (US$ 376,54 com imposto), os dois em 28/09.
- A cliente comprou 6 frascos quando queria 3 e clicou no upgrade de 12 frascos sem querer. Aceitou a oferta de US$ 50.

## O que o agente disse e o que a BuyGoods mostra

| | Agente para a cliente | BuyGoods (Transactions / API) |
|---|---|---|
| Upsell de 12 frascos | "completamente cancelado e **totalmente reembolsado**" (US$ 376,54) | estorno de **US$ 87,00** em 28/09, igual a 25% de US$ 348 (valor sem imposto), com autor "System" |
| Compra principal | reembolso parcial de US$ 50 | estorno de **US$ 50,00** em 29/09 |
| **Total devolvido** | US$ 426,54 | **US$ 137,00** |

- A etiqueta "Refunded" nos depósitos da tela Transactions quer dizer que houve **algum** estorno ligado àquele pagamento, não estorno total.
- A cliente já reclamou: "vi os US$ 50, eu precisava dos 376,54".
- **Risco:** chargeback. Falta processar ~US$ 289,54 do upsell, ou ela recebeu informação errada.

## Para o time

1. Conferir com o agente e com a BuyGoods se falta um estorno a processar.
2. Orientar o time: a etiqueta "Refunded" não quer dizer estorno total. O valor devolvido está nas linhas "Refunded $X to CreditCard".

## Achados de dados ligados

- A carga de estornos da BuyGoods para a silver (`fct_eventos_pos_venda`) parou em 29/09 às 00:19. Os US$ 50 estão no bronze (`tb_bronze_buygoods_orders_raw`), mas não na silver. Levar ao Davi.
- A conta 13086 não está no arquivo de tokens da API (`~/.claude/buygoods-api/contas.csv`, 106 contas).
- O estorno na silver vem **sem imposto** e o valor cobrado vem **com imposto**. Isso fazia reembolso total aparecer como ~93%. A correção está em andamento (Ficha com estorno sem imposto, imposto e total).
