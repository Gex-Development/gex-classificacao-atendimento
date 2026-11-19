-- +goose Up
-- Distribuição completa dos indicadores de escala (irritação e satisfação, 0–4), para recalcular a confiança sem
-- reler o caso (spec 002, correções da validação: confiança "±1 nível", decisão do Gabriel em 02/10/2026).
ALTER TABLE fct_caso_indicador
    ADD COLUMN js_probabilidades JSON NULL COMMENT 'só indicadores de escala: {nível: probabilidade}' AFTER vl_confianca;

-- +goose Down
ALTER TABLE fct_caso_indicador DROP COLUMN js_probabilidades;
