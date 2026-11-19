-- +goose Up
-- Número de exibição da conversa no Chatwoot (o que aparece na URL e na tela do agente).
ALTER TABLE dim_conversa ADD COLUMN nr_display BIGINT NULL AFTER id_conversa;

-- +goose Down
ALTER TABLE dim_conversa DROP COLUMN nr_display;
