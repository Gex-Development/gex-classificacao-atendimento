-- 0002: sensor, marcas por mensagem e extrações (data-model.md §2.2).

-- +goose Up
CREATE TABLE fct_mensagem_marca (
    id_mensagem        BIGINT        NOT NULL,
    cd_pergunta        VARCHAR(64)   NOT NULL,
    cd_tipo            VARCHAR(6)    NOT NULL,
    ds_resposta        VARCHAR(128)  NULL COMMENT 'opção, sim/nao ou nível',
    vl_prob_sim        DECIMAL(6,5)  NULL COMMENT 'só para noul',
    vl_confianca       DECIMAL(6,5)  NULL,
    vl_margem          DECIMAL(6,5)  NULL COMMENT 'distância entre a 1a e a 2a opção',
    js_probabilidades  JSON          NULL,
    cd_faixa           VARCHAR(11)   NOT NULL,
    cd_versao_catalogo VARCHAR(32)   NOT NULL,
    cd_versao_modelo   VARCHAR(64)   NOT NULL,
    id_leitura         VARCHAR(64)   NULL,
    vl_custo_usd       DECIMAL(12,6) NULL,
    dt_leitura_utc     DATETIME(3)   NOT NULL,
    hs_linha           CHAR(64)      NOT NULL COMMENT 'hash dos campos de resposta',
    PRIMARY KEY (id_mensagem, cd_pergunta),
    KEY ix_fct_mensagem_marca_pergunta_faixa (cd_pergunta, cd_faixa),
    KEY ix_fct_mensagem_marca_leitura (dt_leitura_utc),
    CONSTRAINT ck_fct_mensagem_marca_tipo  CHECK (cd_tipo IN ('choice','noul','score')),
    CONSTRAINT ck_fct_mensagem_marca_faixa CHECK (cd_faixa IN ('alta','a_confirmar','indefinido'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Só INSERT; ganha linha quando hs_linha muda.
CREATE TABLE hist_mensagem_marca (
    id_mensagem        BIGINT        NOT NULL,
    cd_pergunta        VARCHAR(64)   NOT NULL,
    dt_vigencia_ini    DATETIME(3)   NOT NULL,
    dt_vigencia_fim    DATETIME(3)   NULL,
    cd_tipo            VARCHAR(6)    NOT NULL,
    ds_resposta        VARCHAR(128)  NULL,
    vl_prob_sim        DECIMAL(6,5)  NULL,
    vl_confianca       DECIMAL(6,5)  NULL,
    vl_margem          DECIMAL(6,5)  NULL,
    js_probabilidades  JSON          NULL,
    cd_faixa           VARCHAR(11)   NOT NULL,
    cd_versao_catalogo VARCHAR(32)   NOT NULL,
    cd_versao_modelo   VARCHAR(64)   NOT NULL,
    id_leitura         VARCHAR(64)   NULL,
    vl_custo_usd       DECIMAL(12,6) NULL,
    dt_leitura_utc     DATETIME(3)   NOT NULL,
    hs_linha           CHAR(64)      NOT NULL,
    PRIMARY KEY (id_mensagem, cd_pergunta, dt_vigencia_ini),
    CONSTRAINT ck_hist_mensagem_marca_tipo  CHECK (cd_tipo IN ('choice','noul','score')),
    CONSTRAINT ck_hist_mensagem_marca_faixa CHECK (cd_faixa IN ('alta','a_confirmar','indefinido'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- PK = (alvo, cd_tipo): a extração é por mensagem ou por conversa.
CREATE TABLE fct_extracao (
    cd_alvo            VARCHAR(8)    NOT NULL,
    id_alvo            BIGINT        NOT NULL COMMENT 'id_mensagem ou id_conversa, conforme cd_alvo',
    cd_tipo            VARCHAR(20)   NOT NULL,
    id_conversa        BIGINT        NOT NULL,
    js_resultado       JSON          NULL COMMENT 'sem PII em claro: identificadores em hash; valor como {vl, cd_unidade}',
    fl_confirmado_lake BOOLEAN       NULL,
    cd_modelo          VARCHAR(64)   NOT NULL,
    vl_custo_usd       DECIMAL(12,6) NULL,
    dt_leitura_utc     DATETIME(3)   NOT NULL,
    PRIMARY KEY (cd_alvo, id_alvo, cd_tipo),
    KEY ix_fct_extracao_conversa (id_conversa),
    CONSTRAINT ck_fct_extracao_alvo CHECK (cd_alvo IN ('mensagem','conversa')),
    CONSTRAINT ck_fct_extracao_tipo CHECK (cd_tipo IN ('identificador','valor_oferta','rastreio_devolucao'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- +goose Down
DROP TABLE IF EXISTS fct_extracao;
DROP TABLE IF EXISTS hist_mensagem_marca;
DROP TABLE IF EXISTS fct_mensagem_marca;
