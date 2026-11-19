-- +goose Up
-- Caso sem pedido é procurado de novo no lake por N dias depois da última mensagem (spec 002, correções da validação).
INSERT INTO cat_parametro (cd_parametro, vl_parametro, ds_unidade, ds_descricao) VALUES
    ('reidentificar_sem_pedido_dias', 7, 'dias', 'Caso sem pedido volta à Ficha por N dias depois da última mensagem');

-- +goose Down
DELETE FROM cat_parametro WHERE cd_parametro = 'reidentificar_sem_pedido_dias';
