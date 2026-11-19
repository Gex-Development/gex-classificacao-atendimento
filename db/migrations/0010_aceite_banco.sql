-- +goose Up
-- Aceite confirmado pelo banco (decisão do Gabriel, 30/09/2026). O texto aponta o aceite (A3 / A10 / agente aceitou
-- a contraproposta); a Ficha confirma: estorno depois da oferta com valor ≈ ofertado (±10% ou ±US$ 5).
-- 1 = confirmado · 0 = texto diz que aceitou e em 72 h não saiu estorno equivalente (flag `aceite_nao_cumprido`)
-- · NULL = sem aceite de oferta com dinheiro, sem Ficha, ou ainda dentro das 72 h.
ALTER TABLE fct_caso_extrato
    ADD COLUMN fl_aceite_confirmado_banco BOOLEAN NULL COMMENT 'Aceite do texto confirmado por estorno equivalente na Ficha' AFTER cd_oferta_aceita;
ALTER TABLE hist_caso_extrato
    ADD COLUMN fl_aceite_confirmado_banco BOOLEAN NULL AFTER cd_oferta_aceita;

-- +goose Down
ALTER TABLE hist_caso_extrato DROP COLUMN fl_aceite_confirmado_banco;
ALTER TABLE fct_caso_extrato DROP COLUMN fl_aceite_confirmado_banco;
