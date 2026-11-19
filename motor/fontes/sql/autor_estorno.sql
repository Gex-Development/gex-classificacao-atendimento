-- =====================================================================================
-- autor_estorno.sql — notas de ação de dinheiro da BuyGoods (parte SQL do T028)
-- =====================================================================================
-- Fonte: gex_db_prod_bronze.tb_bronze_buygoods_orders_raw, campo `notes` (JSON array de
-- {"text","author","created_at"}), snapshot MAIS RECENTE de cada order_id_global.
-- Enquanto o time de Dados não leva as notes tratadas para a silver (contrato gold-met-pedido-destino).
--
-- Esta consulta NÃO classifica. Ela só devolve as notas de ação (cancelamento, refund, parcial,
-- Save the Sale, chargeback/disputa, blacklisting). A classificação nos 5 valores
-- (gex · logicall · buygoods · self_service · disputa) é DADO: catalogo/v1/autor_estorno.yaml,
-- aplicado em motor/identificacao/autor.py (casamento de nome com dim_agente em runtime).
--
-- Régua medida: docs/achados-dados/2026-09-29-autor-estorno-buygoods.md.
--
-- PARÂMETROS (estilo "named" do awswrangler: `:nome` vira literal no cliente):
--   :ym_ini   str        partição year_month inicial, 'YYYY-MM' (≈ mês do pedido). Ex.: '2026-06'
--   :ym_fim   str        partição year_month final,   'YYYY-MM'. Ex.: '2026-09'
--   :pedidos  list[str]  order_id_global a buscar (com ou sem sufixo -B00n/-L00n; casa pelo exato
--                        ou pela base). Lista vazia [] + :todos = true para o recorte inteiro.
--   :todos    bool       true = todas as notas de ação da janela (medição). Motor online: false.
--
-- Colunas de saída (1 linha por nota de ação):
--   order_id_global  código do pedido (como está no bronze)
--   id_pedido_base   order_id_global sem sufixo -X000 (casa com ids_pedido_citavel / eventos.id_pedido)
--   dt_nota_utc      created_at da nota, convertido a timestamp. ⚠️ fuso: a API da BuyGoods usa
--                    GMT-4; aqui o texto é lido como está (sem shift). O casamento com o evento é
--                    "pela data mais próxima", então o desvio de 4h não muda o par na prática.
--   ds_created_at    created_at original (texto)
--   ds_author        author da nota (nome de agente, "System", "Logicall", "Martin"...)
--   ds_texto         texto da nota (texto de ação; não contém e-mail/telefone do cliente)
--   nm_executor      nome extraído de "canceled by X (" / "refunded by X (" — é o que casa com
--                    dim_agente (nome do Chatwoot sem o sufixo de time)
--   nr_ordem_nota    ordem CRONOLÓGICA da nota de ação no pedido (1 = mais antiga = quem iniciou).
--                    ⚠️ O array `notes` do bronze vem do MAIS NOVO para o MAIS ANTIGO (medido 29/09:
--                    39.161 pedidos com >1 nota em ordem decrescente, 0 em ordem crescente). Por isso
--                    a ordem é recalculada por created_at (desempate: posição no array, invertida).
--   dt_snapshot      _extracted_at do snapshot usado
-- =====================================================================================
WITH
snap AS (
    SELECT
        order_id_global,
        notes,
        _extracted_at,
        row_number() OVER (PARTITION BY order_id_global ORDER BY _extracted_at DESC) AS rn
    FROM gex_db_prod_bronze.tb_bronze_buygoods_orders_raw
    WHERE year_month BETWEEN :ym_ini AND :ym_fim
      AND notes IS NOT NULL
      AND notes NOT IN ('', '[]')
      AND (
            :todos
         OR contains(CAST(:pedidos AS ARRAY(VARCHAR)), order_id_global)
         OR contains(CAST(:pedidos AS ARRAY(VARCHAR)), regexp_replace(order_id_global, '-[A-Z][0-9]+$', ''))
      )
),
nota AS (
    SELECT
        s.order_id_global,
        s._extracted_at AS dt_snapshot,
        u.nr_pos_array,
        json_extract_scalar(u.j, '$.created_at') AS ds_created_at,
        json_extract_scalar(u.j, '$.author')     AS ds_author,
        json_extract_scalar(u.j, '$.text')       AS ds_texto
    FROM snap s
    CROSS JOIN UNNEST(try(CAST(json_parse(s.notes) AS ARRAY(JSON)))) WITH ORDINALITY AS u (j, nr_pos_array)
    WHERE s.rn = 1
)
SELECT
    order_id_global,
    regexp_replace(order_id_global, '-[A-Z][0-9]+$', '') AS id_pedido_base,
    try(CAST(ds_created_at AS TIMESTAMP)) AS dt_nota_utc,
    ds_created_at,
    ds_author,
    ds_texto,
    nullif(trim(regexp_extract(ds_texto, '(?i)(?:canceled|refunded) by ([^(]*)', 1)), '') AS nm_executor,
    CAST(row_number() OVER (
        PARTITION BY order_id_global
        ORDER BY try(CAST(ds_created_at AS TIMESTAMP)), nr_pos_array DESC
    ) AS INTEGER) AS nr_ordem_nota,
    dt_snapshot
FROM nota
WHERE regexp_like(
        lower(ds_texto),
        'canceled by|refunded by|partial refund|save the sale|chargeback|merchantdispute|blacklisting'
      )
ORDER BY order_id_global, nr_ordem_nota
