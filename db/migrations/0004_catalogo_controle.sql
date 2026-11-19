-- 0004: catálogos versionados, gabarito e controle (data-model.md §2.5 e §2.6).

-- +goose Up
CREATE TABLE cat_pergunta (
    cd_pergunta      VARCHAR(64)  NOT NULL,
    cd_versao        VARCHAR(32)  NOT NULL,
    cd_bloco         VARCHAR(12)  NOT NULL,
    cd_tipo          VARCHAR(6)   NOT NULL,
    ds_instrucao     TEXT         NOT NULL COMMENT 'instrução do catálogo (não é texto de cliente)',
    vl_corte_alto    DECIMAL(6,5) NULL,
    vl_corte_baixo   DECIMAL(6,5) NULL,
    cd_status        VARCHAR(15)  NOT NULL DEFAULT 'em_certificacao',
    vl_meta_acuracia DECIMAL(6,4) NULL,
    dt_publicacao    DATETIME(3)  NULL,
    PRIMARY KEY (cd_pergunta, cd_versao),
    CONSTRAINT ck_cat_pergunta_bloco  CHECK (cd_bloco IN ('A_cliente','B_agente','C_fechamento')),
    CONSTRAINT ck_cat_pergunta_tipo   CHECK (cd_tipo IN ('choice','noul','score')),
    CONSTRAINT ck_cat_pergunta_status CHECK (cd_status IN ('em_certificacao','certificada'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE cat_opcao (
    cd_pergunta           VARCHAR(64) NOT NULL,
    cd_versao             VARCHAR(32) NOT NULL,
    cd_opcao              VARCHAR(64) NOT NULL,
    ds_criterio           TEXT        NULL,
    ds_exemplos_fronteira TEXT        NULL COMMENT 'exemplos sintéticos/anonimizados, sem PII',
    cd_pai                VARCHAR(64) NULL COMMENT 'submotivo -> motivo',
    PRIMARY KEY (cd_pergunta, cd_versao, cd_opcao)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Régua do autor do estorno como dado: "se o campo contém ds_padrao -> cd_autor_estorno".
CREATE TABLE cat_autor_estorno (
    id_regra         INT          NOT NULL AUTO_INCREMENT,
    cd_versao        VARCHAR(32)  NOT NULL,
    cd_gateway       VARCHAR(20)  NOT NULL DEFAULT 'buygoods',
    cd_tipo_regra    VARCHAR(14)  NOT NULL COMMENT 'texto_nota = contém no texto; nome_autor = de-para manual de nome',
    ds_padrao        VARCHAR(255) NOT NULL,
    cd_autor_estorno VARCHAR(12)  NOT NULL,
    nr_prioridade    INT          NOT NULL DEFAULT 100 COMMENT 'menor vence',
    fl_ativo         BOOLEAN      NOT NULL DEFAULT TRUE,
    ds_observacao    VARCHAR(255) NULL,
    PRIMARY KEY (id_regra),
    UNIQUE KEY uq_cat_autor_estorno (cd_versao, cd_gateway, cd_tipo_regra, ds_padrao),
    CONSTRAINT ck_cat_autor_estorno_tipo  CHECK (cd_tipo_regra IN ('texto_nota','nome_autor')),
    CONSTRAINT ck_cat_autor_estorno_autor CHECK (cd_autor_estorno IN ('gex','logicall','buygoods','self_service','disputa'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Intervalo fechado [pc_min, pc_max], em fração (0.10 = 10%).
CREATE TABLE cat_faixa_oferta (
    cd_versao VARCHAR(32)  NOT NULL,
    cd_faixa  VARCHAR(10)  NOT NULL,
    pc_min    DECIMAL(6,4) NOT NULL,
    pc_max    DECIMAL(6,4) NOT NULL,
    PRIMARY KEY (cd_versao, cd_faixa),
    CONSTRAINT ck_cat_faixa_oferta_intervalo CHECK (pc_min <= pc_max)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE cat_parametro (
    cd_parametro       VARCHAR(64)   NOT NULL,
    vl_parametro       DECIMAL(12,4) NOT NULL,
    ds_unidade         VARCHAR(16)   NULL,
    ds_descricao       VARCHAR(255)  NULL,
    dt_atualizacao_utc DATETIME(3)   NOT NULL DEFAULT (UTC_TIMESTAMP(3)),
    PRIMARY KEY (cd_parametro)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT INTO cat_faixa_oferta (cd_versao, cd_faixa, pc_min, pc_max) VALUES
    ('v1', '1-9',    0.0100, 0.0999),
    ('v1', '10-19',  0.1000, 0.1999),
    ('v1', '20-29',  0.2000, 0.2999),
    ('v1', '30-49',  0.3000, 0.4999),
    ('v1', '50-79',  0.5000, 0.7999),
    ('v1', '80',     0.8000, 0.8099),
    ('v1', '81-99',  0.8100, 0.9999),
    ('v1', '100',    1.0000, 1.0000);

INSERT INTO cat_parametro (cd_parametro, vl_parametro, ds_unidade, ds_descricao) VALUES
    ('caso_encerrado_horas',   48,     'horas',  'Caso encerrado após N horas sem mensagem (FR-023a)'),
    ('janela_garantia_dias',   60,     'dias',   'Janela de garantia do pedido'),
    ('sumido_horas',           24,     'horas',  'Cliente sumido após N horas sem responder'),
    ('cobranca_min',           30,     'minutos','Tempo mínimo até a cobrança'),
    ('restocking_pc',          0.80,   'fracao', 'Percentual de restocking'),
    ('restocking_tolerancia',  0.01,   'fracao', 'Tolerância do restocking (0.80 ± 0.01)');

CREATE TABLE fct_gabarito (
    id_rotulo          BIGINT       NOT NULL AUTO_INCREMENT,
    cd_alvo            VARCHAR(8)   NOT NULL,
    id_alvo            BIGINT       NOT NULL,
    cd_pergunta        VARCHAR(64)  NOT NULL,
    ds_resposta_humana VARCHAR(128) NOT NULL,
    ds_resposta_modelo VARCHAR(128) NULL,
    nm_rotulador       VARCHAR(128) NOT NULL,
    dt_rotulo_utc      DATETIME(3)  NOT NULL,
    cd_versao_catalogo VARCHAR(32)  NULL,
    PRIMARY KEY (id_rotulo),
    KEY ix_fct_gabarito_alvo (cd_alvo, id_alvo, cd_pergunta),
    KEY ix_fct_gabarito_pergunta (cd_pergunta),
    CONSTRAINT ck_fct_gabarito_alvo CHECK (cd_alvo IN ('mensagem','caso'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE ctl_ciclo (
    id_ciclo        BIGINT        NOT NULL AUTO_INCREMENT,
    dt_ini_utc      DATETIME(3)   NOT NULL,
    dt_fim_utc      DATETIME(3)   NULL,
    id_mensagem_max BIGINT        NULL COMMENT 'marca d''água do Chatwoot',
    dt_evento_max   DATETIME(3)   NULL COMMENT 'marca d''água do lake (relógio do dinheiro)',
    qt_mensagens    INT           NOT NULL DEFAULT 0,
    qt_casos        INT           NOT NULL DEFAULT 0,
    qt_falhas       INT           NOT NULL DEFAULT 0,
    vl_custo_usd    DECIMAL(12,6) NOT NULL DEFAULT 0,
    cd_status       VARCHAR(20)   NOT NULL,
    PRIMARY KEY (id_ciclo),
    KEY ix_ctl_ciclo_status (cd_status, dt_ini_utc)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE ctl_falha (
    id_falha       BIGINT       NOT NULL AUTO_INCREMENT,
    cd_alvo        VARCHAR(20)  NOT NULL,
    id_alvo        BIGINT       NOT NULL,
    cd_etapa       VARCHAR(40)  NOT NULL,
    ds_erro        TEXT         NULL COMMENT 'mensagem técnica; nunca texto de conversa',
    qt_tentativas  INT          NOT NULL DEFAULT 1,
    fl_resolvida   BOOLEAN      NOT NULL DEFAULT FALSE,
    dt_ultima_utc  DATETIME(3)  NOT NULL,
    PRIMARY KEY (id_falha),
    UNIQUE KEY uq_ctl_falha_alvo (cd_alvo, id_alvo, cd_etapa),
    KEY ix_ctl_falha_pendente (fl_resolvida, dt_ultima_utc)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- +goose Down
DROP TABLE IF EXISTS ctl_falha;
DROP TABLE IF EXISTS ctl_ciclo;
DROP TABLE IF EXISTS fct_gabarito;
DROP TABLE IF EXISTS cat_parametro;
DROP TABLE IF EXISTS cat_faixa_oferta;
DROP TABLE IF EXISTS cat_autor_estorno;
DROP TABLE IF EXISTS cat_opcao;
DROP TABLE IF EXISTS cat_pergunta;
