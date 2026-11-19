-- +goose Up
-- Janela (decisões do Gabriel em 02/10/2026): sem compra nos 60 dias e várias antigas, o Jev escolhe (`confirmado_antigo`);
-- se não confirmar nenhuma, entra a mais recente (`mais_recente`). Compra única entra com qualquer idade.
ALTER TABLE fct_ficha_pedido DROP CHECK ck_fct_ficha_pedido_janela;
ALTER TABLE fct_ficha_pedido ADD CONSTRAINT ck_fct_ficha_pedido_janela CHECK (cd_regra_janela IN
    ('citado','unico_do_cliente','na_janela_confirmado','caixa_padrao','na_duvida_todos','confirmado_antigo','mais_recente'));

-- +goose Down
DELETE FROM fct_ficha_pedido WHERE cd_regra_janela IN ('confirmado_antigo', 'mais_recente');
ALTER TABLE fct_ficha_pedido DROP CHECK ck_fct_ficha_pedido_janela;
ALTER TABLE fct_ficha_pedido ADD CONSTRAINT ck_fct_ficha_pedido_janela CHECK (cd_regra_janela IN
    ('citado','unico_do_cliente','na_janela_confirmado','caixa_padrao','na_duvida_todos'));
