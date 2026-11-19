-- Frescor do lake (feature 002, FR-009): quando os eventos pós-venda foram carregados pela última vez.
-- "Manteve a compra" só vale se o lake tiver carga POSTERIOR ao prazo do aceite (lake atrasado não confirma nada).
-- Partição dt_dia respeitada: só olha a última semana.
SELECT max(CAST(_extracted_at AS VARCHAR)) AS dt_ultima_carga
FROM fct_eventos_pos_venda
WHERE dt_dia >= :dt_ini
