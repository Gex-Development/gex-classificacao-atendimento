-- +goose Up
-- Revisão caso a caso (decisões do Gabriel em 01/10/2026): C14 — na dúvida do Jev, entram todos os pedidos da janela
-- (`na_duvida_todos`, no lugar de `caixa_padrao`); C16 — nº do pedido e e-mail do campo da conversa do Chatwoot
-- (`campo_conversa`). `caixa_padrao` fica no CHECK para as linhas antigas.
ALTER TABLE fct_ficha_pedido DROP CHECK ck_fct_ficha_pedido_janela;
ALTER TABLE fct_ficha_pedido ADD CONSTRAINT ck_fct_ficha_pedido_janela CHECK (cd_regra_janela IN
    ('citado','unico_do_cliente','na_janela_confirmado','caixa_padrao','na_duvida_todos'));
ALTER TABLE fct_ficha_pedido DROP CHECK ck_fct_ficha_pedido_chave;
ALTER TABLE fct_ficha_pedido ADD CONSTRAINT ck_fct_ficha_pedido_chave CHECK (cd_chave_match IN
    ('contato_email','contato_telefone','extracao_pedido','extracao_email','extracao_telefone','outra_conversa',
     'mesmo_telefone','codigo_no_texto','campo_conversa'));

-- +goose Down
DELETE FROM fct_ficha_pedido WHERE cd_regra_janela = 'na_duvida_todos' OR cd_chave_match = 'campo_conversa';
ALTER TABLE fct_ficha_pedido DROP CHECK ck_fct_ficha_pedido_janela;
ALTER TABLE fct_ficha_pedido ADD CONSTRAINT ck_fct_ficha_pedido_janela CHECK (cd_regra_janela IN
    ('citado','unico_do_cliente','na_janela_confirmado','caixa_padrao'));
ALTER TABLE fct_ficha_pedido DROP CHECK ck_fct_ficha_pedido_chave;
ALTER TABLE fct_ficha_pedido ADD CONSTRAINT ck_fct_ficha_pedido_chave CHECK (cd_chave_match IN
    ('contato_email','contato_telefone','extracao_pedido','extracao_email','extracao_telefone','outra_conversa',
     'mesmo_telefone','codigo_no_texto'));
