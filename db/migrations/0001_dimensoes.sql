-- 0001: espelho mínimo do Chatwoot (data-model.md §2.1).
-- Princípio VII: nenhuma coluna guarda e-mail/telefone de cliente nem texto de mensagem.
-- dim_agente_trio (US7) fica para uma migration posterior.

-- +goose Up
CREATE TABLE dim_conversa (
    id_conversa        BIGINT       NOT NULL COMMENT 'conversations.id do Chatwoot',
    id_contato         BIGINT       NULL,
    id_caixa           BIGINT       NULL,
    nm_caixa           VARCHAR(255) NULL,
    cd_canal           VARCHAR(10)  NULL,
    dt_criacao_utc     DATETIME(3)  NOT NULL,
    cd_status          VARCHAR(10)  NOT NULL,
    fl_caso_real       BOOLEAN      NOT NULL DEFAULT TRUE COMMENT 'falso se tiver etiqueta de lixo',
    ds_etiquetas       JSON         NULL,
    dt_atualizacao_utc DATETIME(3)  NOT NULL,
    PRIMARY KEY (id_conversa),
    KEY ix_dim_conversa_contato (id_contato),
    KEY ix_dim_conversa_atualizacao (dt_atualizacao_utc),
    CONSTRAINT ck_dim_conversa_canal  CHECK (cd_canal IN ('email','sms')),
    CONSTRAINT ck_dim_conversa_status CHECK (cd_status IN ('open','resolved','pending','snoozed'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE dim_contato (
    id_contato      BIGINT   NOT NULL,
    id_cliente      CHAR(64) NULL COMMENT 'hash do e-mail normalizado; nulo sem e-mail',
    hs_telefone10   CHAR(64) NULL COMMENT 'hash dos 10 últimos dígitos do telefone',
    fl_tem_email    BOOLEAN  NOT NULL DEFAULT FALSE,
    fl_tem_telefone BOOLEAN  NOT NULL DEFAULT FALSE,
    PRIMARY KEY (id_contato),
    KEY ix_dim_contato_cliente (id_cliente),
    KEY ix_dim_contato_telefone (hs_telefone10)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE dim_agente (
    id_agente BIGINT       NOT NULL COMMENT 'users.id do Chatwoot',
    nm_agente VARCHAR(255) NOT NULL COMMENT 'sem o sufixo de time',
    ds_email  VARCHAR(255) NULL COMMENT 'e-mail interno do agente (não é PII de cliente)',
    cd_time   VARCHAR(3)   NULL,
    fl_humano BOOLEAN      NOT NULL DEFAULT TRUE COMMENT 'falso para os bots 2 e 161',
    PRIMARY KEY (id_agente),
    CONSTRAINT ck_dim_agente_time CHECK (cd_time IN ('RET','SAC','SMS','BKO','48H','LD'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE dim_mensagem (
    id_mensagem   BIGINT      NOT NULL COMMENT 'messages.id do Chatwoot',
    id_conversa   BIGINT      NOT NULL,
    cd_autor      VARCHAR(7)  NOT NULL,
    id_agente     BIGINT      NULL,
    dt_envio_utc  DATETIME(3) NOT NULL,
    nr_ordem      INT         NOT NULL COMMENT 'posição na conversa',
    hs_conteudo   CHAR(64)    NOT NULL COMMENT 'sha256 do texto; o texto fica só no Chatwoot',
    qt_caracteres INT         NOT NULL,
    PRIMARY KEY (id_mensagem),
    KEY ix_dim_mensagem_conversa (id_conversa, nr_ordem),
    KEY ix_dim_mensagem_hash (hs_conteudo),
    KEY ix_dim_mensagem_agente (id_agente),
    CONSTRAINT ck_dim_mensagem_autor CHECK (cd_autor IN ('cliente','agente'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE ponte_conversa_agente (
    id_conversa                   BIGINT      NOT NULL,
    id_agente                     BIGINT      NOT NULL,
    qt_mensagens                  INT         NOT NULL DEFAULT 0,
    dt_primeira_msg_utc           DATETIME(3) NULL,
    dt_ultima_msg_utc             DATETIME(3) NULL,
    id_trio                       VARCHAR(50) NULL COMMENT 'trio vigente na 1a mensagem (US7)',
    fl_fez_oferta                 BOOLEAN     NOT NULL DEFAULT FALSE,
    fl_ultima_oferta_antes_aceite BOOLEAN     NOT NULL DEFAULT FALSE,
    PRIMARY KEY (id_conversa, id_agente),
    KEY ix_ponte_conversa_agente_agente (id_agente)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- +goose Down
DROP TABLE IF EXISTS ponte_conversa_agente;
DROP TABLE IF EXISTS dim_mensagem;
DROP TABLE IF EXISTS dim_agente;
DROP TABLE IF EXISTS dim_contato;
DROP TABLE IF EXISTS dim_conversa;
