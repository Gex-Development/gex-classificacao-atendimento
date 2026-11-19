# Achado: autor do estorno na BuyGoods (mapeamento e distribuição)

**Data**: 2026-09-29
**Status**: para revisão do Gabriel, depois vai para o time de Dados.

**Fonte**: `gex_db_prod_bronze.tb_bronze_buygoods_orders_raw`, campo `notes` (JSON), com o snapshot mais recente de cada pedido. Recorte: `year_month` de 2026-06 a 2026-09. A consulta escaneou 0,08 GB.

**Recorte das notas**: só as notas de ação sobre dinheiro, ou seja, "canceled by", "refunded by", "partial refund" e "chargeback". Deu **157.171 notas** em **103.503 pedidos**.


## 0. Atualização (29/09, tarde): o e-mail do agente EXISTE, no `customerAgentComments`

Correção do Gabriel, confirmada na API (`/public/v2/orders.php`, 5 contas, 01–28/09, 5.602 pedidos):

- **Existe um campo `customerAgentComments`** (lista JSON) que **não está no lake**: não é coluna do `tb_bronze_buygoods_orders_raw`.
- **Cada item** traz `text`, `author`, `created_at` e, quando é um agente, **`email`** (629 dos 6.257 comentários).
- **Domínios dos e-mails de agente**:

  | Domínio | Comentários | Quem é |
  |---|---:|---|
  | `agentmail.org` | 318 | Agentes BuyGoods / HelpGrid |
  | `logicall.io` + `logicallcs.io` | 250 | Logicall |
  | `institutoexperience.com.br` | 61 | Gex |

  Com isso, **a régua por domínio funciona**: `@institutoexperience` → gex; `@logicall*` → logicall; qualquer outro domínio de agente → buygoods.
- **O agente Gex registra a negociação em texto estruturado**, por exemplo: `Refund: Partial (25%) · Company: GEX · Agent: Ana Godinho · Reason: …`. Isso dá o **% concedido e o motivo**, escritos pelo próprio agente, e é ouro para a reconciliação "ofertado × executado".
- **Cobertura**: 266 dos 988 pedidos com refund (27%) têm comentário de agente com e-mail. O restante são estornos sem agente humano: sistema, self-service e disputa, que continuam classificados pelo `notes`.

**Decisão (Gabriel, 29/09)**:
- **Agora (MVP)**: o motor usa a régua **por nome** sobre as `notes` (§2), cruzando com os usuários do Chatwoot, mais uma tabela manual de ex-agentes e erros de digitação.
- **Depois**: ingestão **retroativa** do `customerAgentComments` no lake. Provavelmente é um campo novo na API da BuyGoods e nunca foi ingerido. Quando isso for feito, o motor troca para o e-mail, na ordem abaixo, sem mudar mais nada.

**Régua-alvo (depois da ingestão)**:
1. Se houver `customerAgentComments.email` próximo da data do estorno, classificar pelo **domínio** e gravar o **e-mail** como `ds_autor`.
2. Senão, usar as regras de `notes` abaixo (self-service, disputa, Victoria/Katie, Save the Sale, sistema). O casamento por nome com o Chatwoot vira só um **fallback**.

**Pedido ao time de Dados**: ingerir `customerAgentComments` no bronze, como lista ou uma linha por comentário, com `email` e `created_at`, e levar tratado para a silver junto com as `notes`.

**Achado extra**: o `author` dos comentários traz a empresa entre parênteses: `(BuyGoods)`, `(HelpGrid)`, `(Radu Luputu SPI)`, `(Yomali)`. A **HelpGrid** é o suporte terceirizado da BuyGoods, e "Keisha Bravo (HelpGrid)" é de lá.

## Decisão de agrupamento (Gabriel, 29/09)

No MVP, o autor fica em **5 valores**: `gex` · `logicall` (inclusive "Martin") · `buygoods` · `self_service` · `disputa`. Entram em `buygoods` todas as subcategorias abaixo: agente BuyGoods, Victoria/Katie, Save the Sale, Agent lookup, Product Returned e sistema/sem autor. O motivo: "não tem como não ter sido eles". A tabela da §3 fica como detalhe para abrir essas categorias depois.

## 1. O que a nota traz de fato (campo `notes`)

- **O `notes` não traz e-mail**, mas o `customerAgentComments` traz (ver §0). Cada nota vem como `{"text": "...", "author": "...", "created_at": "..."}`, e o `author` é **nome** ("Maria Moura", "Logicall", "System"). Por isso, a regra "classificar pelo domínio do e-mail" **não dá para aplicar direto**.
- **Saída adotada:** cruzar o nome da nota com os **usuários do Chatwoot**, que têm e-mail `@institutoexperience.com.br`. No Chatwoot o nome vem com o time como sufixo, por exemplo "Maria Moura - BKO" ou "Ana Godinho - SMS". Removido o sufixo, o nome bate com a nota.
  - Bônus: o sufixo dá o **time do agente** (RET, SAC, SMS, BKO, 48H, LD), útil para a US7.
  - Com isso, o e-mail do autor Gex vem do Chatwoot, e não da nota.

## 2. Regra de classificação (primeira nota de ação de cada pedido = quem iniciou)

A ordem importa: a primeira regra que bater decide.

| # | Se o texto da nota… | Categoria | Exemplo real |
|---|---|---|---|
| 1 | contém "Save the Sale" | `buygoods_save_the_sale` (parcial automático da BuyGoods) | "Customer opted for partial refund through Save the Sale" |
| 2 | contém chargeback / MerchantDispute / RDR / (VE) / (ET) / CBNA / (CBN) / CB911 | `disputa` | "canceled by Customer (System - (MerchantDispute-RDR))", "…refunded by System (…) (ET)" |
| 3 | contém "TestOrder" | `teste` (descartar) | "canceled by Customer TestOrder" |
| 4 | contém "Self-service lookup" | `self_service` (o próprio cliente) | "canceled by Customer (Self-service lookup)" |
| 5 | contém "Customer Victoria", "Customer Katie" ou "Agent Victoria" | `buygoods_victoria_katie` | "canceled by Customer Victoria" |
| 6 | contém "Product Returned" | `devolucao_produto` ⭐ | "canceled by Customer Product Returned" |
| 7 | contém "Agent lookup" | `buygoods_agent_lookup` | "canceled by Customer (Agent lookup)" |
| 8 | contém "blacklisting" | `sistema` | "Order canceled automatically due to blacklisting the customer." |
| 9 | autor = "Logicall" | `logicall` | "canceled by Logicall (Customer Manager system)" |
| 10 | nome de pessoa que bate com um usuário do Chatwoot | `gex` (o e-mail vem do Chatwoot) | "canceled by Maria Moura (Customer Manager system)" |
| 11 | nome de pessoa que não bate | `buygoods_agente` | "canceled by Hera Balderas (Customer Manager system)" |
| 12 | "canceled by" sem nome, "System System" ou "refunded by System" sem código de disputa | `sistema_sem_autor` | "canceled by " |

## 3. Distribuição: 103.503 pedidos com estorno ou cancelamento (jun–set/2026)

| Categoria | Pedidos | % | Leitura |
|---|---:|---:|---|
| `buygoods_victoria_katie` | 25.317 | 24,5% | ❓ Não se sabe o que é. É a **maior** fatia |
| `disputa` | 21.981 | 21,2% | Chargeback e alertas (RDR, Ethoca?, Verifi?) |
| `self_service` | 19.657 | 19,0% | O cliente se reembolsou sozinho |
| `sistema_sem_autor` | 11.037 | 10,7% | ⚠️ 10.389 são "canceled by " com o nome **vazio** |
| `buygoods_agente` | 10.682 | 10,3% | 158 nomes. "Martin" sozinho tem 4.695 notas ❓ |
| `logicall` | 5.005 | 4,8% | Call center |
| `buygoods_save_the_sale` | 4.896 | 4,7% | Parcial automático da plataforma |
| `gex` | 3.517 | 3,4% | 37 agentes. Por time (notas): RET 4.410 · BKO 1.449 · SMS 970 · 48H 213 · LD 95 · SAC 28 |
| `buygoods_agent_lookup` | 1.211 | 1,2% | ❓ |
| `devolucao_produto` | 103 | 0,1% | ⭐ Sinal de devolução física registrado pela plataforma |
| `teste` | 84 | 0,1% | Pedidos de teste |

**Leitura rápida**:
- Com essa régua, **a Gex aparece como autora de só 3,4% dos estornos da BuyGoods.** O grosso vem de três fontes: plataforma (Victoria/Katie, agentes BuyGoods, Save the Sale, cerca de 41%), disputa (21%) e self-service (19%).
- **Esse número depende de duas dúvidas abertas**: o que são "Victoria/Katie" e quem é "Martin".
- **Isso afeta direto** a métrica "já feito antes de atender": com essa régua, cerca de 3/4 dos estornos são "fora da Gex".

## 4. Dúvidas para o Gabriel (bloqueiam a régua final)

1. **Customer Victoria / Customer Katie** (24,5%): o Gabriel acha que é self-service. ➜ **Pergunta a enviar à BuyGoods**: "What do 'Customer Victoria' and 'Customer Katie' mean in order notes (e.g. 'canceled by Customer Victoria')? Is it a self-service flow, an AI agent, or a BuyGoods support team?"
2. ✅ **"Martin"** = **Logicall**. É a conta que os agentes da Logicall compartilham (Gabriel, 29/09). Passa para `logicall`, que sobe para cerca de 9,3%, e `buygoods_agente` cai para cerca de 5,8%.
3. **"canceled by " com o nome vazio** (10.389 notas): alguém sabe o que gera isso? Parece falha da fonte.
4. **Códigos de disputa**: confirmar o significado de `(ET)` (Ethoca?), `(VE)` (Verifi?), `RDR`, `CBNA`, `CB911A` e `(PP)` (PayPal?).
5. **"Agent lookup"**: é um agente BuyGoods buscando o pedido para o cliente?
6. **Nomes com cara de ex-agente Gex, fora do Chatwoot atual**: "Gabriela Penha" (377 notas), "Willlian Santos" (133, provável erro de digitação de "Willian Santos - RET"), "Luana Alves" (90), "Arthur Cardoso" (24), "Emerson Lima / Gabriel Bitaraes Neto instituto expe" (18). **Proposta**: uma tabela de-para manual de nomes → Gex, para ex-agentes e erros de digitação.

## 5. Para o time de Dados (ao levar as notes para a silver)

- Gravar cada nota como linha própria (pedido, data, texto, autor) e não só o JSON cru.
- Guardar o **código de disputa** num campo próprio: ET, VE, RDR, CBNA, CB911A, PP.
- Investigar os 10.389 "canceled by " sem nome.
- Existe o sinal "Product Returned" (devolução física), que pode alimentar a US5.
- Da nossa parte, o motor usa esta régua sobre o bronze até a silver ficar pronta.
