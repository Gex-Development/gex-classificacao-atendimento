-- +goose Up
-- Cadastros do lake da mesma pessoa (revisão caso a caso, C1 e C3; decisão do Gabriel em 01/10/2026).
-- A Ficha acha o cliente por e-mail E telefone, junta os cadastros com o mesmo telefone no lake (trava: 10+ dígitos e
-- até 3 e-mails) e o cadastro do código de pedido escrito na conversa. Todos entram no histórico de compras da pessoa;
-- dim_caso.id_cliente continua sendo o cadastro principal. Sem PII: id_cliente é hash do e-mail.
CREATE TABLE fct_caso_cliente (
    id_caso          BIGINT       NOT NULL,
    id_cliente       CHAR(64)     NOT NULL,
    cd_ligacao       VARCHAR(17)  NOT NULL COMMENT 'como o cadastro foi ligado: chave do principal, contato_telefone, mesmo_telefone, codigo_no_texto',
    fl_principal     BOOLEAN      NOT NULL,
    dt_registro_utc  DATETIME(3)  NOT NULL,
    PRIMARY KEY (id_caso, id_cliente),
    KEY ix_fct_caso_cliente_cliente (id_cliente),
    CONSTRAINT fk_fct_caso_cliente_caso FOREIGN KEY (id_caso) REFERENCES dim_caso (id_caso) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- grupo de outro cadastro da pessoa: a linha da Ficha diz como ele entrou
ALTER TABLE fct_ficha_pedido DROP CHECK ck_fct_ficha_pedido_chave;
ALTER TABLE fct_ficha_pedido ADD CONSTRAINT ck_fct_ficha_pedido_chave CHECK (cd_chave_match IN
    ('contato_email','contato_telefone','extracao_pedido','extracao_email','extracao_telefone','outra_conversa',
     'mesmo_telefone','codigo_no_texto'));

-- +goose Down
DELETE FROM fct_ficha_pedido WHERE cd_chave_match IN ('mesmo_telefone', 'codigo_no_texto');
ALTER TABLE fct_ficha_pedido DROP CHECK ck_fct_ficha_pedido_chave;
ALTER TABLE fct_ficha_pedido ADD CONSTRAINT ck_fct_ficha_pedido_chave CHECK (cd_chave_match IN
    ('contato_email','contato_telefone','extracao_pedido','extracao_email','extracao_telefone','outra_conversa'));
DROP TABLE IF EXISTS fct_caso_cliente;
