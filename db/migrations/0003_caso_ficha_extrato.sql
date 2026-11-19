-- 0003: caso, ficha do pedido e extrato do caso (data-model.md §2.3 e §2.4).
-- CHECK com coluna NULL passa (NULL = "não se aplica"), então os enums opcionais aceitam nulo.

-- +goose Up
CREATE TABLE dim_caso (
    id_caso                     BIGINT      NOT NULL AUTO_INCREMENT,
    id_cliente                  CHAR(64)    NULL COMMENT 'hash do e-mail; nulo sem match',
    cd_origem                   VARCHAR(19) NOT NULL,
    id_conversa_ancora          BIGINT      NOT NULL,
    cd_status_caso              VARCHAR(12) NOT NULL DEFAULT 'em_andamento' COMMENT 'encerrado = cat_parametro.caso_encerrado_horas sem mensagem (FR-023a)',
    dt_primeira_msg_cliente_utc DATETIME(3) NULL COMMENT 'ponto zero das regras de tempo',
    dt_abertura_utc             DATETIME(3) NOT NULL,
    dt_atualizacao_utc          DATETIME(3) NOT NULL,
    PRIMARY KEY (id_caso),
    KEY ix_dim_caso_cliente (id_cliente),
    KEY ix_dim_caso_ancora (id_conversa_ancora),
    KEY ix_dim_caso_status (cd_status_caso, dt_atualizacao_utc),
    CONSTRAINT ck_dim_caso_origem CHECK (cd_origem IN ('pedido','conversa_sem_pedido')),
    CONSTRAINT ck_dim_caso_status CHECK (cd_status_caso IN ('em_andamento','encerrado'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE ponte_caso_conversa (
    id_caso        BIGINT      NOT NULL,
    id_conversa    BIGINT      NOT NULL,
    dt_vinculo_utc DATETIME(3) NOT NULL,
    PRIMARY KEY (id_caso, id_conversa),
    KEY ix_ponte_caso_conversa_conversa (id_conversa)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE fct_ficha_pedido (
    id_caso                BIGINT        NOT NULL,
    cd_gateway             VARCHAR(20)   NOT NULL,
    id_grupo_pedido        VARCHAR(64)   NOT NULL,
    cd_chave_match         VARCHAR(17)   NOT NULL,
    cd_regra_janela        VARCHAR(20)   NOT NULL,
    vl_prob_vinculo        DECIMAL(6,5)  NULL COMMENT 'P(sim) do Jev na regra (d)',
    fl_fora_garantia       BOOLEAN       NOT NULL DEFAULT FALSE,
    vl_em_jogo_usd         DECIMAL(12,2) NULL,
    vl_estornado_usd       DECIMAL(12,2) NULL,
    pc_estornado           DECIMAL(6,4)  NULL,
    vl_retido_usd          DECIMAL(12,2) NULL,
    cd_desfecho_financeiro VARCHAR(20)   NULL,
    fl_disputa             BOOLEAN       NULL,
    js_eventos             JSON          NULL,
    dt_ultimo_evento_utc   DATETIME(3)   NULL,
    dt_snapshot_utc        DATETIME(3)   NOT NULL,
    fl_ja_feito_antes      BOOLEAN       NULL,
    cd_outro_canal_gex     VARCHAR(16)   NULL,
    fl_perdido_na_espera   BOOLEAN       NULL,
    cd_status_devolucao    VARCHAR(21)   NULL,
    PRIMARY KEY (id_caso, cd_gateway, id_grupo_pedido),
    KEY ix_fct_ficha_pedido_grupo (cd_gateway, id_grupo_pedido),
    KEY ix_fct_ficha_pedido_evento (dt_ultimo_evento_utc),
    CONSTRAINT ck_fct_ficha_pedido_chave  CHECK (cd_chave_match IN ('contato_email','contato_telefone','extracao_pedido','extracao_email','extracao_telefone')),
    CONSTRAINT ck_fct_ficha_pedido_janela CHECK (cd_regra_janela IN ('citado','unico_do_cliente','na_janela_confirmado','caixa_padrao')),
    CONSTRAINT ck_fct_ficha_pedido_outro_canal CHECK (cd_outro_canal_gex IN ('ja_tratado','migrou_na_espera')),
    CONSTRAINT ck_fct_ficha_pedido_devolucao CHECK (cd_status_devolucao IN ('nao_pedida','pedida_sem_retorno','rastreio_informado','confirmada_plataforma'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE fct_caso_lancamento (
    id_caso            BIGINT      NOT NULL,
    nr_seq             INT         NOT NULL,
    dt_lancamento_utc  DATETIME(3) NOT NULL,
    cd_tipo_lancamento VARCHAR(12) NOT NULL,
    cd_evento          VARCHAR(40) NOT NULL,
    ds_detalhe         JSON        NULL,
    id_mensagem        BIGINT      NULL COMMENT 'quando é fala',
    id_agente          BIGINT      NULL,
    cd_faixa           VARCHAR(11) NULL COMMENT 'confiança da marca que gerou o lançamento',
    PRIMARY KEY (id_caso, nr_seq),
    KEY ix_fct_caso_lancamento_data (id_caso, dt_lancamento_utc),
    KEY ix_fct_caso_lancamento_evento (cd_evento),
    CONSTRAINT ck_fct_caso_lancamento_tipo  CHECK (cd_tipo_lancamento IN ('fala_cliente','fala_agente','evento_banco','evento_regra')),
    CONSTRAINT ck_fct_caso_lancamento_faixa CHECK (cd_faixa IN ('alta','a_confirmar','indefinido'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE fct_caso_extrato (
    id_caso                     BIGINT        NOT NULL,
    fl_pediu_reembolso          BOOLEAN       NULL,
    fl_teve_oportunidade        BOOLEAN       NULL,
    fl_tentou_reter             BOOLEAN       NULL,
    qt_min_ate_1a_oferta        INT           NULL,
    qt_msgs_ate_1a_oferta       INT           NULL,
    qt_rodadas                  INT           NULL,
    fl_escalonou                BOOLEAN       NULL,
    js_trajetoria_ofertas       JSON          NULL COMMENT '[{seq, tipo, pc, faixa, id_agente, dt}]',
    cd_oferta_aceita            VARCHAR(40)   NULL,
    cd_estagio_final            VARCHAR(40)   NULL,
    cd_motivo_entrada           VARCHAR(64)   NULL,
    js_trajetoria_motivos       JSON          NULL,
    cd_motivo_principal         VARCHAR(64)   NULL,
    cd_submotivo                VARCHAR(64)   NULL,
    fl_trocou_motivo_pos_oferta BOOLEAN       NULL,
    fl_motivo_real_diferente    BOOLEAN       NULL,
    fl_era_salvavel             BOOLEAN       NULL,
    cd_por_que_perdeu           VARCHAR(64)   NULL,
    vl_irritacao_entrada        DECIMAL(6,4)  NULL,
    vl_irritacao_saida          DECIMAL(6,4)  NULL,
    vl_satisfacao_fim           DECIMAL(6,4)  NULL,
    cd_estado_silencio          VARCHAR(6)    NULL,
    qt_cobrancas                INT           NOT NULL DEFAULT 0,
    cd_desfecho_caso            VARCHAR(40)   NULL COMMENT 'o do grupo principal (maior valor)',
    vl_em_jogo_usd              DECIMAL(12,2) NULL,
    vl_retido_usd               DECIMAL(12,2) NULL,
    fl_ja_feito_antes           BOOLEAN       NULL,
    fl_perdido_na_espera        BOOLEAN       NULL,
    cd_outro_canal_gex          VARCHAR(16)   NULL,
    fl_retido_falso             BOOLEAN       NULL,
    cd_motivo_sem_pedido        VARCHAR(20)   NULL,
    cd_status_devolucao         VARCHAR(21)   NULL,
    js_flags                    JSON          NULL,
    cd_faixa_min                VARCHAR(11)   NULL COMMENT 'pior faixa entre as marcas usadas no caso',
    cd_versao_catalogo          VARCHAR(32)   NOT NULL,
    cd_versao_regras            VARCHAR(32)   NOT NULL,
    hs_linha                    CHAR(64)      NOT NULL,
    dt_atualizacao_utc          DATETIME(3)   NOT NULL,
    PRIMARY KEY (id_caso),
    KEY ix_fct_caso_extrato_atualizacao (dt_atualizacao_utc),
    CONSTRAINT ck_fct_caso_extrato_silencio   CHECK (cd_estado_silencio IN ('ativo','sumido','voltou')),
    CONSTRAINT ck_fct_caso_extrato_outro_canal CHECK (cd_outro_canal_gex IN ('ja_tratado','migrou_na_espera')),
    CONSTRAINT ck_fct_caso_extrato_sem_pedido CHECK (cd_motivo_sem_pedido IN ('sem_chave','ambiguo','sem_grupo_na_janela')),
    CONSTRAINT ck_fct_caso_extrato_devolucao  CHECK (cd_status_devolucao IN ('nao_pedida','pedida_sem_retorno','rastreio_informado','confirmada_plataforma')),
    CONSTRAINT ck_fct_caso_extrato_faixa_min  CHECK (cd_faixa_min IN ('alta','a_confirmar','indefinido'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Só INSERT; ganha linha quando hs_linha muda.
CREATE TABLE hist_caso_extrato (
    id_caso                     BIGINT        NOT NULL,
    dt_vigencia_ini             DATETIME(3)   NOT NULL,
    dt_vigencia_fim             DATETIME(3)   NULL,
    fl_pediu_reembolso          BOOLEAN       NULL,
    fl_teve_oportunidade        BOOLEAN       NULL,
    fl_tentou_reter             BOOLEAN       NULL,
    qt_min_ate_1a_oferta        INT           NULL,
    qt_msgs_ate_1a_oferta       INT           NULL,
    qt_rodadas                  INT           NULL,
    fl_escalonou                BOOLEAN       NULL,
    js_trajetoria_ofertas       JSON          NULL COMMENT '[{seq, tipo, pc, faixa, id_agente, dt}]',
    cd_oferta_aceita            VARCHAR(40)   NULL,
    cd_estagio_final            VARCHAR(40)   NULL,
    cd_motivo_entrada           VARCHAR(64)   NULL,
    js_trajetoria_motivos       JSON          NULL,
    cd_motivo_principal         VARCHAR(64)   NULL,
    cd_submotivo                VARCHAR(64)   NULL,
    fl_trocou_motivo_pos_oferta BOOLEAN       NULL,
    fl_motivo_real_diferente    BOOLEAN       NULL,
    fl_era_salvavel             BOOLEAN       NULL,
    cd_por_que_perdeu           VARCHAR(64)   NULL,
    vl_irritacao_entrada        DECIMAL(6,4)  NULL,
    vl_irritacao_saida          DECIMAL(6,4)  NULL,
    vl_satisfacao_fim           DECIMAL(6,4)  NULL,
    cd_estado_silencio          VARCHAR(6)    NULL,
    qt_cobrancas                INT           NOT NULL DEFAULT 0,
    cd_desfecho_caso            VARCHAR(40)   NULL COMMENT 'o do grupo principal (maior valor)',
    vl_em_jogo_usd              DECIMAL(12,2) NULL,
    vl_retido_usd               DECIMAL(12,2) NULL,
    fl_ja_feito_antes           BOOLEAN       NULL,
    fl_perdido_na_espera        BOOLEAN       NULL,
    cd_outro_canal_gex          VARCHAR(16)   NULL,
    fl_retido_falso             BOOLEAN       NULL,
    cd_motivo_sem_pedido        VARCHAR(20)   NULL,
    cd_status_devolucao         VARCHAR(21)   NULL,
    js_flags                    JSON          NULL,
    cd_faixa_min                VARCHAR(11)   NULL COMMENT 'pior faixa entre as marcas usadas no caso',
    cd_versao_catalogo          VARCHAR(32)   NOT NULL,
    cd_versao_regras            VARCHAR(32)   NOT NULL,
    hs_linha                    CHAR(64)      NOT NULL,
    dt_atualizacao_utc          DATETIME(3)   NOT NULL,
    PRIMARY KEY (id_caso, dt_vigencia_ini),
    CONSTRAINT ck_hist_caso_extrato_silencio   CHECK (cd_estado_silencio IN ('ativo','sumido','voltou')),
    CONSTRAINT ck_hist_caso_extrato_outro_canal CHECK (cd_outro_canal_gex IN ('ja_tratado','migrou_na_espera')),
    CONSTRAINT ck_hist_caso_extrato_sem_pedido CHECK (cd_motivo_sem_pedido IN ('sem_chave','ambiguo','sem_grupo_na_janela')),
    CONSTRAINT ck_hist_caso_extrato_devolucao  CHECK (cd_status_devolucao IN ('nao_pedida','pedida_sem_retorno','rastreio_informado','confirmada_plataforma')),
    CONSTRAINT ck_hist_caso_extrato_faixa_min  CHECK (cd_faixa_min IN ('alta','a_confirmar','indefinido'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE fct_episodio_silencio (
    id_caso                BIGINT      NOT NULL,
    nr_episodio            INT         NOT NULL,
    id_mensagem_agente     BIGINT      NOT NULL COMMENT 'a última mensagem nossa',
    cd_na_mesa             VARCHAR(13) NOT NULL,
    dt_inicio_utc          DATETIME(3) NOT NULL,
    qt_cobrancas           INT         NOT NULL DEFAULT 0,
    qt_min_ate_1a_cobranca INT         NULL,
    cd_estado              VARCHAR(6)  NOT NULL,
    dt_retorno_utc         DATETIME(3) NULL,
    qt_horas_retorno       DECIMAL(10,2) NULL,
    PRIMARY KEY (id_caso, nr_episodio),
    KEY ix_fct_episodio_silencio_estado (cd_estado, dt_inicio_utc),
    CONSTRAINT ck_fct_episodio_silencio_mesa   CHECK (cd_na_mesa IN ('oferta','pergunta_dado','encerramento','informacao')),
    CONSTRAINT ck_fct_episodio_silencio_estado CHECK (cd_estado IN ('ativo','sumido','voltou'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- +goose Down
DROP TABLE IF EXISTS fct_episodio_silencio;
DROP TABLE IF EXISTS hist_caso_extrato;
DROP TABLE IF EXISTS fct_caso_extrato;
DROP TABLE IF EXISTS fct_caso_lancamento;
DROP TABLE IF EXISTS fct_ficha_pedido;
DROP TABLE IF EXISTS ponte_caso_conversa;
DROP TABLE IF EXISTS dim_caso;
