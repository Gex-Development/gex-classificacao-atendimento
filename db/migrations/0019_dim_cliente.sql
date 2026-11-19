-- +goose Up
-- Nome do cliente para o dashboard (pedido do Gabriel em 02/10/2026). A constituição (princípio VII) não proíbe o nome
-- no banco do motor: proíbe texto de conversa no lake e e-mail/telefone sem máscara no texto enviado a IA externa.
-- Fonte: dim_cliente da silver, pelo id_cliente (hash) que já liga cliente → pedidos → transações → eventos.
CREATE TABLE dim_cliente (
    id_cliente         CHAR(64)      NOT NULL,
    nm_cliente         VARCHAR(255)  NULL,
    dt_atualizacao_utc DATETIME(3)   NOT NULL,
    PRIMARY KEY (id_cliente)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- +goose Down
DROP TABLE IF EXISTS dim_cliente;
