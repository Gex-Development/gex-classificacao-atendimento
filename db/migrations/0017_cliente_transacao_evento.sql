-- +goose Up
-- Histórico completo de compras na granularidade de transação e de evento (pedido do Gabriel em 02/10/2026).
-- Cliente (id_cliente, hash) → pedido (fct_cliente_pedido) → transação (esta) → evento pós-venda (fct_cliente_evento).
-- Fonte: silver do lake (fct_transacoes, fct_eventos_pos_venda, dim_oferta, dim_produto), desde jan/2025, sem teste.
-- Sem PII: nada de nome, e-mail ou telefone; id_cliente é hash e o código do pedido é da plataforma.
CREATE TABLE fct_cliente_transacao (
    id_transacao              VARCHAR(80)   NOT NULL,
    id_cliente                CHAR(64)      NOT NULL,
    cd_gateway                VARCHAR(20)   NOT NULL,
    id_conta                  VARCHAR(64)   NULL,
    id_grupo_pedido           VARCHAR(64)   NOT NULL,
    id_transacao_gateway      VARCHAR(64)   NULL COMMENT 'código do pedido que o cliente cita',
    dt_transacao_utc          DATETIME(3)   NULL,
    cd_tipo_item              VARCHAR(30)   NULL COMMENT 'front · upsell · downsell · bump …',
    cd_tipo_venda             VARCHAR(30)   NULL,
    fl_recorrente             BOOLEAN       NULL,
    nr_ciclo                  INT           NULL,
    id_produto_casa           VARCHAR(64)   NULL,
    nm_produto_casa           VARCHAR(128)  NULL,
    nm_produto                VARCHAR(255)  NULL COMMENT 'nome do produto na plataforma',
    id_oferta                 VARCHAR(80)   NULL,
    nm_oferta                 VARCHAR(255)  NULL,
    cd_fonte_trafego          VARCHAR(40)   NULL,
    qt_unidades               INT           NULL,
    vl_preco_usd              DECIMAL(12,2) NULL,
    vl_iva_usd                DECIMAL(12,2) NULL,
    vl_coletado_usd           DECIMAL(12,2) NULL COMMENT 'com imposto (mesma base do valor em jogo)',
    vl_taxa_gateway_usd       DECIMAL(12,2) NULL,
    vl_comissao_afiliado_usd  DECIMAL(12,2) NULL,
    vl_frete_cobrado_usd      DECIMAL(12,2) NULL,
    vl_cupom_desconto_usd     DECIMAL(12,2) NULL,
    ds_cupom                  VARCHAR(80)   NULL,
    cd_metodo_pagamento       VARCHAR(40)   NULL,
    dt_atualizacao_utc        DATETIME(3)   NOT NULL,
    PRIMARY KEY (id_transacao),
    KEY ix_fct_cliente_transacao_cliente (id_cliente, dt_transacao_utc),
    KEY ix_fct_cliente_transacao_grupo (cd_gateway, id_grupo_pedido),
    KEY ix_fct_cliente_transacao_codigo (id_transacao_gateway)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE fct_cliente_evento (
    id_evento          VARCHAR(80)   NOT NULL,
    id_transacao       VARCHAR(80)   NOT NULL,
    id_cliente         CHAR(64)      NOT NULL,
    cd_gateway         VARCHAR(20)   NOT NULL,
    id_grupo_pedido    VARCHAR(64)   NOT NULL,
    cd_tipo_evento     VARCHAR(40)   NOT NULL COMMENT 'refund_total · refund_parcial · chargeback_total · chargeback_parcial · alerta_chargeback',
    dt_evento_utc      DATETIME(3)   NULL,
    vl_evento_usd      DECIMAL(12,2) NULL COMMENT 'sem imposto, como na silver',
    vl_evento_iva_usd  DECIMAL(12,2) NULL,
    vl_multa_usd       DECIMAL(12,2) NULL,
    dt_carga_utc       DATETIME(3)   NULL COMMENT 'quando o evento entrou no lake (_extracted_at)',
    dt_atualizacao_utc DATETIME(3)   NOT NULL,
    PRIMARY KEY (id_evento),
    KEY ix_fct_cliente_evento_transacao (id_transacao),
    KEY ix_fct_cliente_evento_cliente (id_cliente, dt_evento_utc),
    KEY ix_fct_cliente_evento_grupo (cd_gateway, id_grupo_pedido)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- +goose Down
DROP TABLE IF EXISTS fct_cliente_evento;
DROP TABLE IF EXISTS fct_cliente_transacao;
