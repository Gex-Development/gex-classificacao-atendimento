-- +goose Up
-- Canais reais da conta 1: Email, TwilioSms, Api (a caixa "[GEX] SMS Support" é SMS via API), Whatsapp, WebWidget.
ALTER TABLE dim_conversa DROP CHECK ck_dim_conversa_canal;
ALTER TABLE dim_conversa ADD CONSTRAINT ck_dim_conversa_canal CHECK (cd_canal IN ('email','sms','whatsapp','widget','api'));

-- +goose Down
ALTER TABLE dim_conversa DROP CHECK ck_dim_conversa_canal;
ALTER TABLE dim_conversa ADD CONSTRAINT ck_dim_conversa_canal CHECK (cd_canal IN ('email','sms'));
