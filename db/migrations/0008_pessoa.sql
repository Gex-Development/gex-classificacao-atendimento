-- +goose Up
-- Identificação e agrupamento pela PESSOA (decisão do Gabriel, 30/09/2026): o pedido achado em qualquer conversa
-- da mesma pessoa vale para as outras conversas dela na janela ('outra_conversa'), e conversas sem pedido da mesma
-- pessoa na janela formam um caso só.
ALTER TABLE fct_ficha_pedido DROP CHECK ck_fct_ficha_pedido_chave;
ALTER TABLE fct_ficha_pedido ADD CONSTRAINT ck_fct_ficha_pedido_chave CHECK (cd_chave_match IN
    ('contato_email','contato_telefone','extracao_pedido','extracao_email','extracao_telefone','outra_conversa'));
INSERT INTO cat_parametro (cd_parametro, vl_parametro, ds_unidade, ds_descricao) VALUES
    ('janela_contato_dias', 30, 'dias', 'Conversas da mesma pessoa nesta janela contam juntas (identificação e caso sem pedido)')
ON DUPLICATE KEY UPDATE ds_descricao = VALUES(ds_descricao);

-- +goose Down
DELETE FROM fct_ficha_pedido WHERE cd_chave_match = 'outra_conversa';
ALTER TABLE fct_ficha_pedido DROP CHECK ck_fct_ficha_pedido_chave;
ALTER TABLE fct_ficha_pedido ADD CONSTRAINT ck_fct_ficha_pedido_chave CHECK (cd_chave_match IN
    ('contato_email','contato_telefone','extracao_pedido','extracao_email','extracao_telefone'));
DELETE FROM cat_parametro WHERE cd_parametro = 'janela_contato_dias';
