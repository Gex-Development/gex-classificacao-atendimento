-- +goose Up
-- Feature 002 (decisões do Gabriel, 01/10/2026).
-- 1) Desfecho do dinheiro com nomes que dizem só o que dizem (FR-010b). A regra não muda.
--    retido_integral → sem_estorno · retido_parcial → estorno_parcial · restocking → estorno_com_restocking
--    reembolso_total → estorno_total · disputa → disputa
--    ATENÇÃO: `reembolso_total` como TIPO DE OFERTA (cd_oferta_aceita, js_trajetoria_ofertas) NÃO muda.
-- 2) Resultado do pedido de reembolso (US2): o banco manda; o texto só define resultado provisório.
-- 3) Controle do fechamento sob demanda (US5): última mensagem lida para o motivo e data da leitura de encerramento.
ALTER TABLE fct_ficha_pedido MODIFY COLUMN cd_desfecho_financeiro VARCHAR(30) NULL;

UPDATE fct_ficha_pedido SET cd_desfecho_financeiro = CASE cd_desfecho_financeiro
    WHEN 'retido_integral' THEN 'sem_estorno' WHEN 'retido_parcial' THEN 'estorno_parcial'
    WHEN 'restocking' THEN 'estorno_com_restocking' WHEN 'reembolso_total' THEN 'estorno_total'
    ELSE cd_desfecho_financeiro END
WHERE cd_desfecho_financeiro IN ('retido_integral', 'retido_parcial', 'restocking', 'reembolso_total');

UPDATE fct_caso_extrato SET cd_desfecho_caso = CASE cd_desfecho_caso
    WHEN 'retido_integral' THEN 'sem_estorno' WHEN 'retido_parcial' THEN 'estorno_parcial'
    WHEN 'restocking' THEN 'estorno_com_restocking' WHEN 'reembolso_total' THEN 'estorno_total'
    ELSE cd_desfecho_caso END
WHERE cd_desfecho_caso IN ('retido_integral', 'retido_parcial', 'restocking', 'reembolso_total');

UPDATE hist_caso_extrato SET cd_desfecho_caso = CASE cd_desfecho_caso
    WHEN 'retido_integral' THEN 'sem_estorno' WHEN 'retido_parcial' THEN 'estorno_parcial'
    WHEN 'restocking' THEN 'estorno_com_restocking' WHEN 'reembolso_total' THEN 'estorno_total'
    ELSE cd_desfecho_caso END
WHERE cd_desfecho_caso IN ('retido_integral', 'retido_parcial', 'restocking', 'reembolso_total');

ALTER TABLE fct_caso_extrato
    ADD COLUMN cd_resultado_reembolso VARCHAR(30) NULL
        COMMENT 'abriu_disputa · reembolsado · manteve_com_desconto · manteve_a_compra · aceitou_aguardando_banco · sumiu · em_negociacao; NULL = não pediu reembolso',
    ADD COLUMN dt_resultado_reembolso_utc DATETIME(3) NULL COMMENT 'quando o resultado atual passou a valer',
    ADD COLUMN id_mensagem_ult_leitura_motivo BIGINT NULL COMMENT 'última mensagem considerada na leitura do motivo (FR-019)',
    ADD COLUMN dt_leitura_encerramento_utc DATETIME(3) NULL COMMENT 'leitura de por que perdeu e satisfação (FR-021)',
    ADD CONSTRAINT ck_fct_caso_extrato_resultado CHECK (cd_resultado_reembolso IN
        ('abriu_disputa','reembolsado','manteve_com_desconto','manteve_a_compra','aceitou_aguardando_banco','sumiu','em_negociacao'));

ALTER TABLE hist_caso_extrato
    ADD COLUMN cd_resultado_reembolso VARCHAR(30) NULL,
    ADD COLUMN dt_resultado_reembolso_utc DATETIME(3) NULL,
    ADD COLUMN id_mensagem_ult_leitura_motivo BIGINT NULL,
    ADD COLUMN dt_leitura_encerramento_utc DATETIME(3) NULL;

-- +goose Down
ALTER TABLE hist_caso_extrato
    DROP COLUMN dt_leitura_encerramento_utc, DROP COLUMN id_mensagem_ult_leitura_motivo,
    DROP COLUMN dt_resultado_reembolso_utc, DROP COLUMN cd_resultado_reembolso;
ALTER TABLE fct_caso_extrato
    DROP CHECK ck_fct_caso_extrato_resultado,
    DROP COLUMN dt_leitura_encerramento_utc, DROP COLUMN id_mensagem_ult_leitura_motivo,
    DROP COLUMN dt_resultado_reembolso_utc, DROP COLUMN cd_resultado_reembolso;

UPDATE hist_caso_extrato SET cd_desfecho_caso = CASE cd_desfecho_caso
    WHEN 'sem_estorno' THEN 'retido_integral' WHEN 'estorno_parcial' THEN 'retido_parcial'
    WHEN 'estorno_com_restocking' THEN 'restocking' WHEN 'estorno_total' THEN 'reembolso_total'
    ELSE cd_desfecho_caso END
WHERE cd_desfecho_caso IN ('sem_estorno', 'estorno_parcial', 'estorno_com_restocking', 'estorno_total');
UPDATE fct_caso_extrato SET cd_desfecho_caso = CASE cd_desfecho_caso
    WHEN 'sem_estorno' THEN 'retido_integral' WHEN 'estorno_parcial' THEN 'retido_parcial'
    WHEN 'estorno_com_restocking' THEN 'restocking' WHEN 'estorno_total' THEN 'reembolso_total'
    ELSE cd_desfecho_caso END
WHERE cd_desfecho_caso IN ('sem_estorno', 'estorno_parcial', 'estorno_com_restocking', 'estorno_total');
UPDATE fct_ficha_pedido SET cd_desfecho_financeiro = CASE cd_desfecho_financeiro
    WHEN 'sem_estorno' THEN 'retido_integral' WHEN 'estorno_parcial' THEN 'retido_parcial'
    WHEN 'estorno_com_restocking' THEN 'restocking' WHEN 'estorno_total' THEN 'reembolso_total'
    ELSE cd_desfecho_financeiro END
WHERE cd_desfecho_financeiro IN ('sem_estorno', 'estorno_parcial', 'estorno_com_restocking', 'estorno_total');
ALTER TABLE fct_ficha_pedido MODIFY COLUMN cd_desfecho_financeiro VARCHAR(20) NULL;
