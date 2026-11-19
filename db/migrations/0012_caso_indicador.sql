-- +goose Up
-- Confiança por indicador (feature 002, US1): uma linha por caso × indicador, com vigência.
-- Substitui o selo único (cd_faixa_min) como base do filtro "só alta" do dashboard (FR-001 a FR-007).
-- Indicadores do banco (dinheiro, desfecho, tempos, silêncio, resultado do reembolso) NÃO entram aqui (FR-005).
CREATE TABLE fct_caso_indicador (
    id_caso            BIGINT        NOT NULL,
    cd_indicador       VARCHAR(40)   NOT NULL COMMENT 'ver specs/002-correcoes-pos-backfill/contracts/indicadores-caso.md',
    ds_resposta        VARCHAR(80)   NULL COMMENT 'sim/nao, opção escolhida, valor 0-10 (irritação) ou nao_se_aplica',
    vl_valor           DECIMAL(8,4)  NULL COMMENT 'P(sim) nos sim/não; 0-10 na irritação',
    vl_confianca       DECIMAL(6,4)  NULL COMMENT '0-1; NULL quando nao_se_aplica',
    cd_faixa           VARCHAR(12)   NULL COMMENT 'pelos cortes da pergunta de origem; NULL quando nao_se_aplica',
    id_mensagem_origem BIGINT        NULL COMMENT 'mensagem que decidiu (NULL nas perguntas de caso)',
    cd_pergunta        VARCHAR(64)   NOT NULL,
    cd_versao_catalogo VARCHAR(20)   NOT NULL,
    dt_vigencia_ini    DATETIME(3)   NOT NULL,
    dt_vigencia_fim    DATETIME(3)   NULL COMMENT 'NULL = vigente',
    hs_linha           CHAR(64)      NOT NULL,
    PRIMARY KEY (id_caso, cd_indicador, dt_vigencia_ini),
    KEY ix_fct_caso_indicador_filtro (cd_indicador, cd_faixa, dt_vigencia_fim),
    KEY ix_fct_caso_indicador_vigente (id_caso, dt_vigencia_fim),
    CONSTRAINT fk_fct_caso_indicador_caso FOREIGN KEY (id_caso) REFERENCES dim_caso (id_caso),
    CONSTRAINT ck_fct_caso_indicador_faixa CHECK (cd_faixa IN ('alta','a_confirmar','indefinido'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- +goose Down
DROP TABLE IF EXISTS fct_caso_indicador;
