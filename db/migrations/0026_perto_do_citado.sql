-- +goose Up
-- Compra feita até 7 dias antes ou depois da citada entra junto (`perto_do_citado`; decisão do Gabriel em 02/10/2026).
ALTER TABLE fct_ficha_pedido DROP CHECK ck_fct_ficha_pedido_janela;
ALTER TABLE fct_ficha_pedido ADD CONSTRAINT ck_fct_ficha_pedido_janela CHECK (cd_regra_janela IN
    ('citado','unico_do_cliente','na_janela_confirmado','caixa_padrao','na_duvida_todos','confirmado_antigo','mais_recente',
     'perto_do_citado'));

-- +goose Down
DELETE FROM fct_ficha_pedido WHERE cd_regra_janela = 'perto_do_citado';
ALTER TABLE fct_ficha_pedido DROP CHECK ck_fct_ficha_pedido_janela;
ALTER TABLE fct_ficha_pedido ADD CONSTRAINT ck_fct_ficha_pedido_janela CHECK (cd_regra_janela IN
    ('citado','unico_do_cliente','na_janela_confirmado','caixa_padrao','na_duvida_todos','confirmado_antigo','mais_recente'));
