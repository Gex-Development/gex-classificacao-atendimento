-- +goose Up
-- Feature 002: custo por etapa de cada ciclo (FR-025), metadados da calibração do corte por pergunta (FR-026)
-- e parâmetros novos (prazo do aceite, conteúdo da mensagem, contexto do agente, lote do encerramento).
CREATE TABLE ctl_ciclo_etapa (
    id_ciclo          BIGINT        NOT NULL,
    cd_etapa          VARCHAR(30)   NOT NULL COMMENT 'espelho, ficha, casos, sensor, valor_oferta, fechamento, encerramento, extrato',
    qt_itens          INT           NOT NULL DEFAULT 0,
    qt_chamadas_ia    INT           NOT NULL DEFAULT 0 COMMENT 'reaproveitamentos não contam',
    qt_reaproveitados INT           NOT NULL DEFAULT 0 COMMENT 'leituras evitadas',
    vl_custo_usd      DECIMAL(12,6) NOT NULL DEFAULT 0,
    qt_segundos       DECIMAL(10,2) NOT NULL DEFAULT 0,
    PRIMARY KEY (id_ciclo, cd_etapa),
    CONSTRAINT fk_ctl_ciclo_etapa_ciclo FOREIGN KEY (id_ciclo) REFERENCES ctl_ciclo (id_ciclo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

ALTER TABLE cat_pergunta
    ADD COLUMN cd_origem_corte VARCHAR(12) NOT NULL DEFAULT 'padrao' COMMENT 'padrao (0,85/0,65) ou calibrado',
    ADD COLUMN dt_calibracao_utc DATETIME(3) NULL,
    ADD COLUMN qt_amostra_calibracao INT NULL COMMENT 'rótulos usados (mínimo 50 entre 0,65 e 0,85)',
    ADD COLUMN vl_acuracia_alta DECIMAL(6,4) NULL COMMENT 'acerto na faixa alta com o corte vigente',
    ADD CONSTRAINT ck_cat_pergunta_origem_corte CHECK (cd_origem_corte IN ('padrao','calibrado'));

INSERT INTO cat_parametro (cd_parametro, vl_parametro, ds_unidade, ds_descricao) VALUES
    ('prazo_confirmacao_aceite_h',          72,   'horas',      'Aceite sem dinheiro de volta vira "Manteve a compra" após N h sem estorno no lake (FR-009)'),
    ('fechamento_min_caracteres_conteudo',  40,   'caracteres', 'Mensagem do cliente com pelo menos N caracteres tem conteúdo (FR-019/020)'),
    ('contexto_msgs_agente',                10,   'mensagens',  'Contexto das perguntas sobre mensagens do agente (FR-023)'),
    ('encerramento_max_casos_ciclo',        2000, 'casos',      'Máximo de leituras de encerramento por ciclo (FR-021)');

-- +goose Down
DELETE FROM cat_parametro WHERE cd_parametro IN
    ('prazo_confirmacao_aceite_h', 'fechamento_min_caracteres_conteudo', 'contexto_msgs_agente', 'encerramento_max_casos_ciclo');
ALTER TABLE cat_pergunta
    DROP CHECK ck_cat_pergunta_origem_corte,
    DROP COLUMN vl_acuracia_alta, DROP COLUMN qt_amostra_calibracao, DROP COLUMN dt_calibracao_utc, DROP COLUMN cd_origem_corte;
DROP TABLE IF EXISTS ctl_ciclo_etapa;
