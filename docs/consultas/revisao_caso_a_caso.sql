-- =====================================================================================
-- Revisão caso a caso — database gex_atendimento (MySQL)
-- Troque o número em @nr (o da URL do Chatwoot: .../conversations/744998) e rode o SCRIPT INTEIRO
-- na mesma sessão (as variáveis @ valem só na sessão).
-- SELECT * de propósito: traz toda coluna, inclusive as que entrarem em migrations novas.
-- Datas em UTC. Texto de mensagem não fica no banco: abra no Chatwoot.
-- Blocos 4 e 6 leem tabelas que só existem no backfill local (spec 002). No RDS de prod eles devolvem
-- uma linha de aviso em vez de dar erro (por isso rodam via PREPARE).
-- O bloco 13 roda no ATHENA, não aqui: é o que acha compra da mesma pessoa feita com outro e-mail.
-- =====================================================================================
SET @nr := 744998;
SET @caso := (SELECT ponte_caso_conversa.id_caso FROM dim_conversa
              JOIN ponte_caso_conversa ON ponte_caso_conversa.id_conversa = dim_conversa.id_conversa
              WHERE dim_conversa.nr_display = @nr LIMIT 1);
-- Tem o número do CASO (id_caso, ex.: "Caso 743247") e não o da URL? Troque a linha acima por: SET @caso := 743247;
SET @cliente := (SELECT id_cliente FROM dim_caso WHERE id_caso = @caso);
SELECT @nr AS nr_display, @caso AS id_caso, @cliente AS id_cliente;  -- copie o id_cliente para o bloco 13


-- 1) CASO + EXTRATO — 1 linha
SELECT dim_caso.*, fct_caso_extrato.*
FROM dim_caso
LEFT JOIN fct_caso_extrato ON fct_caso_extrato.id_caso = dim_caso.id_caso
WHERE dim_caso.id_caso = @caso;


-- 2) CONVERSAS DO CASO + CONTATO — 1 linha por conversa
SELECT ponte_caso_conversa.*, dim_conversa.*, dim_contato.*
FROM ponte_caso_conversa
JOIN dim_conversa     ON dim_conversa.id_conversa = ponte_caso_conversa.id_conversa
LEFT JOIN dim_contato ON dim_contato.id_contato = dim_conversa.id_contato
WHERE ponte_caso_conversa.id_caso = @caso
ORDER BY dim_conversa.dt_criacao_utc;


-- 3) PEDIDOS LIGADOS AO CASO (Ficha) — 1 linha por grupo de pedido
--    cd_chave_match = como achou o cliente; cd_regra_janela = por que esse pedido entrou.
SELECT * FROM fct_ficha_pedido WHERE id_caso = @caso;


-- 4) TODAS AS COMPRAS DO id_cliente DO CASO (só backfill local) — 1 linha por grupo de pedido
--    Colunas da Ficha preenchidas = o pedido está ligado ao caso.
--    Compra feita com OUTRO e-mail da mesma pessoa não aparece aqui: veja o bloco 13.
SET @q := IF((SELECT COUNT(*) FROM information_schema.tables
              WHERE table_schema = DATABASE() AND table_name = 'fct_cliente_pedido') = 0,
  'SELECT ''fct_cliente_pedido não existe neste banco (só no backfill local)'' AS aviso',
  'SELECT fct_cliente_pedido.*, fct_ficha_pedido.cd_chave_match, fct_ficha_pedido.cd_regra_janela
   FROM fct_cliente_pedido
   LEFT JOIN fct_ficha_pedido ON fct_ficha_pedido.id_caso = @caso
                             AND fct_ficha_pedido.cd_gateway = fct_cliente_pedido.cd_gateway
                             AND fct_ficha_pedido.id_grupo_pedido = fct_cliente_pedido.id_grupo_pedido
   WHERE fct_cliente_pedido.id_cliente = @cliente
   ORDER BY fct_cliente_pedido.dt_compra_utc');
PREPARE q FROM @q;
EXECUTE q;
DEALLOCATE PREPARE q;


-- 5) TODAS AS CONVERSAS DA MESMA PESSOA (mesmo e-mail ou telefone, em hash) — 1 linha por conversa
SELECT dim_conversa.nr_display, dim_conversa.dt_criacao_utc, dim_conversa.nm_caixa, dim_conversa.cd_status,
       ponte_caso_conversa.id_caso, dim_caso.cd_origem, dim_caso.id_cliente, dim_contato.*
FROM dim_contato
JOIN dim_conversa             ON dim_conversa.id_contato = dim_contato.id_contato
LEFT JOIN ponte_caso_conversa ON ponte_caso_conversa.id_conversa = dim_conversa.id_conversa
LEFT JOIN dim_caso            ON dim_caso.id_caso = ponte_caso_conversa.id_caso
WHERE dim_contato.id_cliente = @cliente
   OR dim_caso.id_cliente = @cliente
   OR dim_contato.hs_telefone10 IN (
        SELECT k.hs_telefone10 FROM ponte_caso_conversa p
        JOIN dim_conversa v ON v.id_conversa = p.id_conversa
        JOIN dim_contato k  ON k.id_contato = v.id_contato
        WHERE p.id_caso = @caso AND k.hs_telefone10 IS NOT NULL)
ORDER BY dim_conversa.dt_criacao_utc;


-- 6) INDICADORES VIGENTES DO CASO (só backfill local) — 1 linha por indicador
SET @q := IF((SELECT COUNT(*) FROM information_schema.tables
              WHERE table_schema = DATABASE() AND table_name = 'fct_caso_indicador') = 0,
  'SELECT ''fct_caso_indicador não existe neste banco (só no backfill local)'' AS aviso',
  'SELECT * FROM fct_caso_indicador WHERE id_caso = @caso AND dt_vigencia_fim IS NULL ORDER BY cd_indicador');
PREPARE q FROM @q;
EXECUTE q;
DEALLOCATE PREPARE q;


-- 7) AGENTES — 1 linha por conversa × agente
SELECT ponte_conversa_agente.*, dim_agente.*
FROM ponte_conversa_agente
JOIN ponte_caso_conversa ON ponte_caso_conversa.id_conversa = ponte_conversa_agente.id_conversa
LEFT JOIN dim_agente     ON dim_agente.id_agente = ponte_conversa_agente.id_agente
WHERE ponte_caso_conversa.id_caso = @caso
ORDER BY ponte_conversa_agente.dt_primeira_msg_utc;


-- 8) MENSAGENS × MARCAS — 1 linha por mensagem × pergunta do catálogo (é daqui que saem os flags do extrato)
SELECT dim_mensagem.*, fct_mensagem_marca.*
FROM dim_mensagem
JOIN ponte_caso_conversa     ON ponte_caso_conversa.id_conversa = dim_mensagem.id_conversa
LEFT JOIN fct_mensagem_marca ON fct_mensagem_marca.id_mensagem = dim_mensagem.id_mensagem
WHERE ponte_caso_conversa.id_caso = @caso
ORDER BY dim_mensagem.dt_envio_utc, dim_mensagem.id_mensagem, fct_mensagem_marca.cd_pergunta;


-- 9) EXTRAÇÕES DO LLM (valor de oferta etc.) — 1 linha por extração
SELECT * FROM fct_extracao
WHERE id_conversa IN (SELECT id_conversa FROM ponte_caso_conversa WHERE id_caso = @caso)
ORDER BY dt_leitura_utc;


-- 10) LINHA DO TEMPO DO CASO — 1 linha por lançamento (fala, regra, evento do banco)
SELECT * FROM fct_caso_lancamento WHERE id_caso = @caso ORDER BY dt_lancamento_utc, nr_seq;


-- 11) EPISÓDIOS DE SILÊNCIO — de onde saem cd_estado_silencio e qt_cobrancas
SELECT * FROM fct_episodio_silencio WHERE id_caso = @caso ORDER BY nr_episodio;


-- 12) VERSÕES DO EXTRATO + FALHAS — o que mudou entre reprocessamentos e o que deu erro
SELECT * FROM hist_caso_extrato WHERE id_caso = @caso ORDER BY dt_vigencia_ini;
SELECT * FROM ctl_falha
WHERE (cd_alvo = 'caso' AND id_alvo = @caso)
   OR (cd_alvo = 'mensagem' AND id_alvo IN (
        SELECT m.id_mensagem FROM dim_mensagem m
        JOIN ponte_caso_conversa p ON p.id_conversa = m.id_conversa WHERE p.id_caso = @caso))
ORDER BY dt_ultima_utc;


-- -------------------------------------------------------------------------------------
-- 13) ATHENA (gex_db_prod_silver) — TODAS as compras da pessoa no lake, com estornos/disputas
--     Cole o id_cliente do topo. Traz o e-mail do Chatwoot E qualquer outro cadastro do lake
--     com o MESMO telefone (e-mail digitado errado na compra, e-mail diferente por plataforma).
--     cd_ligacao = 'mesmo telefone' que não está na Ficha = pedido que o motor não enxergou.
-- -------------------------------------------------------------------------------------
/*
WITH
caso AS (SELECT 'COLE_O_ID_CLIENTE_AQUI' AS id_cliente),
tel AS (
    SELECT id_cliente,
           substr(regexp_replace(coalesce(ds_telefone, ''), '[^0-9]', ''),
                  greatest(length(regexp_replace(coalesce(ds_telefone, ''), '[^0-9]', '')) - 9, 1)) AS tel10
    FROM dim_cliente
),
pessoa AS (
    SELECT id_cliente, 'email do Chatwoot' AS cd_ligacao FROM caso
    UNION
    SELECT t2.id_cliente, 'mesmo telefone' FROM tel t1 JOIN tel t2 ON t2.tel10 = t1.tel10
    WHERE t1.id_cliente IN (SELECT id_cliente FROM caso) AND t1.tel10 <> '' AND NOT regexp_like(t1.tel10, '^0+$')
      AND t2.id_cliente NOT IN (SELECT id_cliente FROM caso)
)
SELECT p.cd_ligacao, t.id_cliente, t.cd_gateway, t.id_conta, t.id_grupo_pedido, t.id_transacao_gateway,
       t.dt_transacao_utc, t.cd_tipo_item, t.id_produto_casa, t.nm_produto, t.qt_unidades, t.vl_preco_usd,
       t.vl_iva_usd, t.vl_coletado_usd, t.id_afiliado, o.cd_fonte_trafego, t.fl_teste,
       e.cd_tipo_evento, e.dt_evento_utc, e.vl_evento_usd, e.vl_evento_iva_usd, e.vl_multa_usd, e.ds_motivo
FROM fct_transacoes t
JOIN pessoa p ON p.id_cliente = t.id_cliente
LEFT JOIN dim_oferta o ON o.id_oferta = t.id_oferta
LEFT JOIN fct_eventos_pos_venda e ON e.id_transacao = t.id_transacao AND e.dt_dia >= DATE '2025-01-01'
WHERE t.dt_dia >= DATE '2025-01-01'
ORDER BY t.dt_transacao_utc, e.dt_evento_utc;
*/


-- -------------------------------------------------------------------------------------
-- AMOSTRA (vários casos) — tabelão 1 linha por caso × conversa × pedido
--    Amostra aleatória: troque o ORDER BY por ORDER BY RAND() e ajuste o LIMIT.
-- -------------------------------------------------------------------------------------
SELECT
    -- dim_conversa
    dim_conversa.nr_display,
    dim_conversa.id_conversa,
    dim_conversa.id_caixa,
    dim_conversa.nm_caixa,
    dim_conversa.cd_canal,
    dim_conversa.cd_status,
    dim_conversa.fl_caso_real,
    dim_conversa.ds_etiquetas,
    dim_conversa.dt_criacao_utc,
    dim_conversa.dt_atualizacao_utc,
    -- ponte_caso_conversa
    ponte_caso_conversa.dt_vinculo_utc,
    -- dim_contato
    dim_contato.id_contato,
    dim_contato.id_cliente,
    dim_contato.hs_telefone10,
    dim_contato.fl_tem_email,
    dim_contato.fl_tem_telefone,
    -- dim_caso
    dim_caso.id_caso,
    dim_caso.id_cliente,
    dim_caso.cd_origem,
    dim_caso.id_conversa_ancora,
    dim_caso.cd_status_caso,
    dim_caso.dt_primeira_msg_cliente_utc,
    dim_caso.dt_abertura_utc,
    dim_caso.dt_atualizacao_utc,
    -- fct_caso_extrato
    fct_caso_extrato.cd_motivo_entrada,
    fct_caso_extrato.js_trajetoria_motivos,
    fct_caso_extrato.cd_motivo_principal,
    fct_caso_extrato.cd_submotivo,
    fct_caso_extrato.fl_trocou_motivo_pos_oferta,
    fct_caso_extrato.fl_motivo_real_diferente,
    fct_caso_extrato.fl_pediu_reembolso,
    fct_caso_extrato.fl_teve_oportunidade,
    fct_caso_extrato.fl_tentou_reter,
    fct_caso_extrato.qt_min_ate_1a_oferta,
    fct_caso_extrato.qt_msgs_ate_1a_oferta,
    fct_caso_extrato.qt_rodadas,
    fct_caso_extrato.fl_escalonou,
    fct_caso_extrato.js_trajetoria_ofertas,
    fct_caso_extrato.cd_oferta_aceita,
    fct_caso_extrato.cd_estagio_final,
    fct_caso_extrato.fl_era_salvavel,
    fct_caso_extrato.cd_por_que_perdeu,
    fct_caso_extrato.vl_irritacao_entrada,
    fct_caso_extrato.vl_irritacao_saida,
    fct_caso_extrato.vl_satisfacao_fim,
    fct_caso_extrato.cd_estado_silencio,
    fct_caso_extrato.qt_cobrancas,
    fct_caso_extrato.cd_desfecho_caso,
    fct_caso_extrato.vl_em_jogo_usd,
    fct_caso_extrato.vl_retido_usd,
    fct_caso_extrato.fl_ja_feito_antes,
    fct_caso_extrato.fl_perdido_na_espera,
    fct_caso_extrato.cd_outro_canal_gex,
    fct_caso_extrato.fl_retido_falso,
    fct_caso_extrato.cd_motivo_sem_pedido,
    fct_caso_extrato.cd_status_devolucao,
    fct_caso_extrato.js_flags,
    fct_caso_extrato.cd_faixa_min,
    fct_caso_extrato.cd_versao_catalogo,
    fct_caso_extrato.cd_versao_regras,
    fct_caso_extrato.hs_linha,
    fct_caso_extrato.dt_atualizacao_utc,
    -- fct_ficha_pedido
    fct_ficha_pedido.cd_gateway,
    fct_ficha_pedido.id_grupo_pedido,
    fct_ficha_pedido.cd_chave_match,
    fct_ficha_pedido.cd_regra_janela,
    fct_ficha_pedido.vl_prob_vinculo,
    fct_ficha_pedido.fl_fora_garantia,
    fct_ficha_pedido.vl_em_jogo_usd,
    fct_ficha_pedido.vl_estornado_usd,
    fct_ficha_pedido.vl_estornado_iva_usd,
    fct_ficha_pedido.vl_estornado_total_usd,
    fct_ficha_pedido.pc_estornado,
    fct_ficha_pedido.vl_retido_usd,
    fct_ficha_pedido.cd_desfecho_financeiro,
    fct_ficha_pedido.fl_disputa,
    fct_ficha_pedido.js_eventos,
    fct_ficha_pedido.dt_ultimo_evento_utc,
    fct_ficha_pedido.dt_snapshot_utc,
    fct_ficha_pedido.fl_ja_feito_antes,
    fct_ficha_pedido.cd_outro_canal_gex,
    fct_ficha_pedido.fl_perdido_na_espera,
    fct_ficha_pedido.cd_status_devolucao
FROM dim_caso
JOIN ponte_caso_conversa   ON ponte_caso_conversa.id_caso = dim_caso.id_caso
JOIN dim_conversa          ON dim_conversa.id_conversa = ponte_caso_conversa.id_conversa
LEFT JOIN dim_contato      ON dim_contato.id_contato = dim_conversa.id_contato
LEFT JOIN fct_caso_extrato ON fct_caso_extrato.id_caso = dim_caso.id_caso
LEFT JOIN fct_ficha_pedido ON fct_ficha_pedido.id_caso = dim_caso.id_caso
-- WHERE dim_conversa.nr_display = 737709
ORDER BY dim_caso.id_caso, dim_conversa.id_conversa, fct_ficha_pedido.id_grupo_pedido
LIMIT 500;
