-- +goose Up
-- Estorno com e sem imposto (decisão do Gabriel, 30/09/2026). Na silver, vl_coletado_usd (logo vl_em_jogo_usd)
-- vem COM imposto e vl_evento_usd vem SEM; o imposto do estorno está em vl_evento_iva_usd. A Ficha passa a guardar
-- os três valores, e pc_estornado / vl_retido_usd / cd_desfecho_financeiro usam o total (mesma base do em jogo).
ALTER TABLE fct_ficha_pedido
    ADD COLUMN vl_estornado_iva_usd DECIMAL(12,2) NULL COMMENT 'Imposto (IVA/sales tax) dos estornos do grupo' AFTER vl_estornado_usd,
    ADD COLUMN vl_estornado_total_usd DECIMAL(12,2) NULL COMMENT 'Estornado COM imposto = base de pc_estornado e vl_retido_usd' AFTER vl_estornado_iva_usd;

-- +goose Down
ALTER TABLE fct_ficha_pedido DROP COLUMN vl_estornado_total_usd, DROP COLUMN vl_estornado_iva_usd;
