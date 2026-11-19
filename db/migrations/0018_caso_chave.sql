-- +goose Up
-- Chaves de busca do pedido que vêm do TEXTO da conversa (spec 002, correções da validação; decisão do Gabriel em
-- 02/10/2026: caso sem pedido é procurado no lake para sempre). As chaves do contato já estão em dim_contato.
-- A cada carga nova do lake, o motor cruza as chaves de todos os casos sem pedido com o lake (uma consulta).
-- Sem PII: e-mail e telefone só em hash (mesma regra da Ficha); código do pedido é da plataforma.
CREATE TABLE fct_caso_chave (
    id_caso          BIGINT       NOT NULL,
    cd_tipo_chave    VARCHAR(10)  NOT NULL COMMENT 'codigo · email (hash = id_cliente) · telefone (hash 10 dígitos)',
    ds_valor         VARCHAR(64)  NOT NULL,
    cd_origem        VARCHAR(10)  NOT NULL COMMENT 'texto (padrão de código) · extracao (modelo)',
    dt_registro_utc  DATETIME(3)  NOT NULL,
    PRIMARY KEY (id_caso, cd_tipo_chave, ds_valor),
    KEY ix_fct_caso_chave_valor (cd_tipo_chave, ds_valor),
    CONSTRAINT fk_fct_caso_chave_caso FOREIGN KEY (id_caso) REFERENCES dim_caso (id_caso) ON DELETE CASCADE,
    CONSTRAINT ck_fct_caso_chave_tipo CHECK (cd_tipo_chave IN ('codigo', 'email', 'telefone'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- a busca contínua substitui a nova tentativa de 7 dias (que repetia a busca caso a caso a cada hora)
DELETE FROM cat_parametro WHERE cd_parametro = 'reidentificar_sem_pedido_dias';

-- +goose Down
INSERT INTO cat_parametro (cd_parametro, vl_parametro, ds_unidade, ds_descricao) VALUES
    ('reidentificar_sem_pedido_dias', 7, 'dias', 'Caso sem pedido volta à Ficha por N dias depois da última mensagem');
DROP TABLE IF EXISTS fct_caso_chave;
