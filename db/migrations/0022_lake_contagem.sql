-- +goose Up
-- Contagem de linhas do lake por plataforma e dia (revisão caso a caso, A5, 01/10/2026). O relógio do dinheiro e a busca
-- contínua do pedido comparam com a do ciclo anterior: dia que mudou = dado novo, mesmo com `_extracted_at` antigo
-- (carga atrasada da silver). Sem PII.
CREATE TABLE ctl_lake_contagem (
    cd_tabela        VARCHAR(12)  NOT NULL COMMENT 'eventos · transacoes',
    cd_gateway       VARCHAR(20)  NOT NULL,
    dt_dia           DATE         NOT NULL,
    qt_linhas        BIGINT       NOT NULL,
    dt_registro_utc  DATETIME(3)  NOT NULL,
    PRIMARY KEY (cd_tabela, cd_gateway, dt_dia)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- +goose Down
DROP TABLE IF EXISTS ctl_lake_contagem;
