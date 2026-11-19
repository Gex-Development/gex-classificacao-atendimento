-- +goose Up
-- Histórico completo de compras da pessoa (spec 002, correções da validação; pedido do Gabriel em 02/10/2026).
-- Antes só ficavam gravados os pedidos ligados ao caso (fct_ficha_pedido); o histórico era montado na hora a partir do
-- lake, para o Jev, e descartado. Aqui fica todo pedido do id_cliente (qualquer conta e plataforma do lake, desde
-- jan/2025), com o desfecho do dinheiro pela mesma regra da Ficha. Ligação com o caso: fct_ficha_pedido (mesmo grupo).
-- Sem PII: id_cliente é hash; ids de pedido são códigos da plataforma.
CREATE TABLE fct_cliente_pedido (
    id_cliente             CHAR(64)      NOT NULL,
    cd_gateway             VARCHAR(20)   NOT NULL,
    id_grupo_pedido        VARCHAR(64)   NOT NULL,
    id_produto_casa        VARCHAR(64)   NULL,
    nm_produto_casa        VARCHAR(128)  NULL,
    dt_compra_utc          DATETIME(3)   NULL,
    qt_itens               INT           NULL,
    vl_em_jogo_usd         DECIMAL(12,2) NULL COMMENT 'com imposto (mesma base da Ficha)',
    vl_estornado_total_usd DECIMAL(12,2) NULL,
    pc_estornado           DECIMAL(6,4)  NULL,
    vl_retido_usd          DECIMAL(12,2) NULL,
    cd_desfecho_financeiro VARCHAR(30)   NULL COMMENT 'sem_estorno · estorno_parcial · estorno_com_restocking · estorno_total · disputa',
    fl_disputa             BOOLEAN       NULL,
    js_fontes_trafego      JSON          NULL COMMENT 'fontes de tráfego dos itens (dim_oferta.cd_fonte_trafego)',
    js_ids_pedido          JSON          NULL COMMENT 'códigos que o cliente pode citar',
    dt_ultimo_evento_utc   DATETIME(3)   NULL,
    dt_atualizacao_utc     DATETIME(3)   NOT NULL,
    PRIMARY KEY (id_cliente, cd_gateway, id_grupo_pedido),
    KEY ix_fct_cliente_pedido_grupo (cd_gateway, id_grupo_pedido),
    KEY ix_fct_cliente_pedido_compra (dt_compra_utc)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- +goose Down
DROP TABLE IF EXISTS fct_cliente_pedido;
