-- =====================================================================================
-- Visão geral do motor — database gex_atendimento (datas gravadas em UTC; aqui em BRT)
-- Abra o link_chatwoot para conferir a conversa lado a lado.
-- =====================================================================================

-- -------------------------------------------------------------------------------------
-- A) UM CASO POR LINHA — tudo que o motor sabe do caso
-- -------------------------------------------------------------------------------------
SELECT
    CONCAT('https://chat.institutoexperience.com/app/accounts/1/conversations/', v.nr_display) AS link_chatwoot,
    d.id_caso,
    v.nr_display                                   AS conversa,
    (SELECT COUNT(*) FROM ponte_caso_conversa pc WHERE pc.id_caso = d.id_caso) AS qt_conversas_no_caso,
    v.nm_caixa, v.cd_canal, v.cd_status            AS status_chatwoot,
    (d.id_caso IN (SELECT id_caso FROM vw_caso_real)) AS fl_caso_real,   -- alguma conversa do caso é real (A3, 01/10)
    v.ds_etiquetas,
    d.cd_status_caso,                                              -- em_andamento | encerrado (48 h)
    d.dt_primeira_msg_cliente_utc - INTERVAL 3 HOUR AS primeira_msg_cliente_brt,
    (SELECT COUNT(*) FROM dim_mensagem m JOIN ponte_caso_conversa pc ON pc.id_conversa = m.id_conversa
      WHERE pc.id_caso = d.id_caso)               AS qt_mensagens,
    (SELECT GROUP_CONCAT(DISTINCT CONCAT(a.nm_agente, ' (', COALESCE(a.cd_time, '-'), ', ', p.qt_mensagens, ' msgs)')
             ORDER BY p.dt_primeira_msg_utc SEPARATOR ' | ')
       FROM ponte_caso_conversa pc JOIN ponte_conversa_agente p ON p.id_conversa = pc.id_conversa
       JOIN dim_agente a ON a.id_agente = p.id_agente WHERE pc.id_caso = d.id_caso) AS agentes,

    -- motivo (fechamento do caso + trajetória por mensagem)
    e.cd_motivo_principal, e.cd_submotivo, e.cd_motivo_entrada, e.js_trajetoria_motivos,
    e.fl_trocou_motivo_pos_oferta, e.fl_motivo_real_diferente,
    -- confiança por indicador (002/US1): cada indicador tem a sua faixa; o filtro "só alta" é por indicador (consulta D)
    (SELECT i.cd_faixa FROM fct_caso_indicador i WHERE i.id_caso = d.id_caso AND i.cd_indicador = 'motivo'
        AND i.dt_vigencia_fim IS NULL)            AS faixa_motivo,
    (SELECT i.cd_faixa FROM fct_caso_indicador i WHERE i.id_caso = d.id_caso AND i.cd_indicador = 'submotivo'
        AND i.dt_vigencia_fim IS NULL)            AS faixa_submotivo,
    (SELECT i.cd_faixa FROM fct_caso_indicador i WHERE i.id_caso = d.id_caso AND i.cd_indicador = 'pediu_reembolso'
        AND i.dt_vigencia_fim IS NULL)            AS faixa_pediu_reembolso,
    e.vl_irritacao_entrada, e.vl_irritacao_saida,                  -- 0 (calmo) a 10 (furioso), 002/US3

    -- funil de retenção (regras sobre as marcas por mensagem)
    e.fl_pediu_reembolso, e.fl_teve_oportunidade, e.fl_tentou_reter,
    ROUND(e.qt_min_ate_1a_oferta / 60, 1)          AS horas_ate_1a_oferta,
    e.qt_msgs_ate_1a_oferta, e.qt_rodadas, e.fl_escalonou,
    e.js_trajetoria_ofertas, e.cd_oferta_aceita, e.cd_estagio_final,
    e.fl_era_salvavel, e.cd_por_que_perdeu, e.vl_satisfacao_fim,

    -- silêncio
    e.cd_estado_silencio, e.qt_cobrancas,

    -- dinheiro (Ficha do Pedido, vem do lake)
    d.cd_origem,                                                   -- pedido | conversa_sem_pedido
    e.cd_motivo_sem_pedido,                                        -- sem_chave | ambiguo | sem_grupo_na_janela
    (SELECT GROUP_CONCAT(CONCAT(f.cd_gateway, ':', f.id_grupo_pedido, ' [', f.cd_regra_janela, ', ', f.cd_chave_match, ']')
             SEPARATOR ' | ') FROM fct_ficha_pedido f WHERE f.id_caso = d.id_caso) AS pedidos,
    e.cd_desfecho_caso, e.vl_em_jogo_usd, e.vl_retido_usd,         -- desfecho: sem_estorno | estorno_parcial | estorno_com_restocking | estorno_total | disputa
    e.cd_resultado_reembolso,                                      -- 002/US2: o banco manda (vazio = não pediu reembolso)
    e.dt_resultado_reembolso_utc - INTERVAL 3 HOUR AS resultado_desde_brt,
    e.fl_ja_feito_antes, e.fl_perdido_na_espera, e.cd_outro_canal_gex, e.fl_retido_falso,
    e.cd_status_devolucao,

    -- qualidade
    e.cd_faixa_min,                                                -- só qualidade: NÃO usar como filtro (002/FR-006)
    e.js_flags,                                                    -- incoerências (texto × banco etc.)
    e.cd_versao_catalogo, e.cd_versao_regras,
    e.dt_atualizacao_utc - INTERVAL 3 HOUR         AS atualizado_brt
FROM dim_caso d
JOIN dim_conversa v          ON v.id_conversa = d.id_conversa_ancora
LEFT JOIN fct_caso_extrato e ON e.id_caso = d.id_caso
ORDER BY d.dt_primeira_msg_cliente_utc DESC;


-- -------------------------------------------------------------------------------------
-- B) UMA MENSAGEM POR LINHA — todas as marcas do Jev (resposta + confiança)
--    Filtre por conversa: troque o NULL por um número de conversa (o "conversa" da consulta A).
-- -------------------------------------------------------------------------------------
SET @conversa = NULL;   -- ex.: SET @conversa = 722686;

SELECT
    CONCAT('https://chat.institutoexperience.com/app/accounts/1/conversations/', v.nr_display) AS link_chatwoot,
    v.nr_display AS conversa, m.nr_ordem, m.cd_autor, a.nm_agente,
    m.dt_envio_utc - INTERVAL 3 HOUR AS enviada_brt, m.qt_caracteres,
    -- lado do CLIENTE
    MAX(CASE WHEN k.cd_pergunta='A1'  THEN CONCAT(k.ds_resposta,' · ',k.cd_faixa) END) AS A1_intencao,
    MAX(CASE WHEN k.cd_pergunta='A2'  THEN CONCAT(k.ds_resposta,' ',ROUND(k.vl_prob_sim,2),' · ',k.cd_faixa) END) AS A2_pediu_reembolso,
    MAX(CASE WHEN k.cd_pergunta='A3'  THEN CONCAT(k.ds_resposta,' · ',k.cd_faixa) END) AS A3_estagio,
    MAX(CASE WHEN k.cd_pergunta='A4'  THEN CONCAT(k.ds_resposta,' · ',k.cd_faixa) END) AS A4_irritacao_0a4,
    MAX(CASE WHEN k.cd_pergunta='A5'  THEN CONCAT(k.ds_resposta,' ',ROUND(k.vl_prob_sim,2)) END) AS A5_ameaca_disputa,
    MAX(CASE WHEN k.cd_pergunta='A6'  THEN CONCAT(k.ds_resposta,' ',ROUND(k.vl_prob_sim,2)) END) AS A6_saude,
    MAX(CASE WHEN k.cd_pergunta='A7'  THEN CONCAT(k.ds_resposta,' ',ROUND(k.vl_prob_sim,2)) END) AS A7_nao_reconhece,
    MAX(CASE WHEN k.cd_pergunta='A8'  THEN CONCAT(k.ds_resposta,' ',ROUND(k.vl_prob_sim,2)) END) AS A8_abertura,
    MAX(CASE WHEN k.cd_pergunta='A9'  THEN CONCAT(k.ds_resposta,' ',ROUND(k.vl_prob_sim,2)) END) AS A9_promessa_anuncio,
    MAX(CASE WHEN k.cd_pergunta='A10' THEN CONCAT(k.ds_resposta,' ',ROUND(k.vl_prob_sim,2)) END) AS A10_informou_devolucao,
    MAX(CASE WHEN k.cd_pergunta='A11' THEN CONCAT(k.ds_resposta,' ',ROUND(k.vl_prob_sim,2)) END) AS A11_ja_recebeu_estorno,
    MAX(CASE WHEN k.cd_pergunta='A12' THEN CONCAT(k.ds_resposta,' · ',k.cd_faixa) END) AS A12_motivo_declarado,
    -- lado do AGENTE
    MAX(CASE WHEN k.cd_pergunta='B1'  THEN CONCAT(k.ds_resposta,' ',ROUND(k.vl_prob_sim,2),' · ',k.cd_faixa) END) AS B1_fez_oferta,
    MAX(CASE WHEN k.cd_pergunta='B2'  THEN CONCAT(k.ds_resposta,' · ',k.cd_faixa) END) AS B2_tipo_oferta,
    MAX(JSON_UNQUOTE(JSON_EXTRACT(x.js_resultado,'$.vl')))         AS valor_oferta,
    MAX(JSON_UNQUOTE(JSON_EXTRACT(x.js_resultado,'$.cd_unidade'))) AS unidade_oferta,
    MAX(CASE WHEN k.cd_pergunta='B3'  THEN CONCAT(k.ds_resposta,' · ',k.cd_faixa) END) AS B3_o_que_ficou_na_mesa,
    MAX(CASE WHEN k.cd_pergunta='B4'  THEN CONCAT(k.ds_resposta,' ',ROUND(k.vl_prob_sim,2)) END) AS B4_pediu_devolucao,
    MAX(CASE WHEN k.cd_pergunta='B5'  THEN CONCAT(k.ds_resposta,' ',ROUND(k.vl_prob_sim,2)) END) AS B5_fora_da_politica,
    MAX(CASE WHEN k.cd_pergunta='B6'  THEN CONCAT(k.ds_resposta,' ',ROUND(k.vl_prob_sim,2)) END) AS B6_respondeu_o_perguntado,
    MAX(CASE WHEN k.cd_pergunta='B7'  THEN CONCAT(k.ds_resposta,' · ',k.cd_faixa) END) AS B7_tom_0a4,
    MAX(CASE WHEN k.cd_pergunta='B8'  THEN CONCAT(k.ds_resposta,' · ',k.cd_faixa) END) AS B8_justificativa,
    MAX(k.cd_versao_catalogo) AS versao_catalogo
FROM dim_mensagem m
JOIN dim_conversa v            ON v.id_conversa = m.id_conversa
LEFT JOIN dim_agente a         ON a.id_agente = m.id_agente
LEFT JOIN fct_mensagem_marca k ON k.id_mensagem = m.id_mensagem
LEFT JOIN fct_extracao x       ON x.cd_alvo = 'mensagem' AND x.id_alvo = m.id_mensagem AND x.cd_tipo = 'valor_oferta'
WHERE (@conversa IS NULL OR v.nr_display = @conversa)
GROUP BY v.nr_display, m.id_mensagem, m.nr_ordem, m.cd_autor, a.nm_agente, m.dt_envio_utc, m.qt_caracteres
ORDER BY v.nr_display DESC, m.nr_ordem;


-- -------------------------------------------------------------------------------------
-- C) EXTRATO DE UM CASO — a história em ordem (fala, banco, regra)
-- -------------------------------------------------------------------------------------
SET @caso = NULL;   -- ex.: SET @caso = 729365;

SELECT l.id_caso, l.nr_seq, l.dt_lancamento_utc - INTERVAL 3 HOUR AS quando_brt,
       l.cd_tipo_lancamento, l.cd_evento, l.ds_detalhe, a.nm_agente, l.cd_faixa
FROM fct_caso_lancamento l
LEFT JOIN dim_agente a ON a.id_agente = l.id_agente
WHERE @caso IS NULL OR l.id_caso = @caso
ORDER BY l.id_caso, l.dt_lancamento_utc, l.nr_seq;

-- -------------------------------------------------------------------------------------
-- D) CONFIANÇA POR INDICADOR (002/US1) — quanto de cada indicador está em faixa alta
--    "nao_se_aplica" com faixa vazia = o caso não tem mensagem do lado certo (ex.: sem agente).
--    (A pergunta de estágio A3 tem uma opção chamada "nao_se_aplica"; essa vem COM faixa.)
-- -------------------------------------------------------------------------------------
SELECT i.cd_indicador,
       COUNT(*)                                                     AS casos,
       ROUND(100 * AVG(i.cd_faixa = 'alta'), 1)                     AS pc_alta,
       ROUND(100 * AVG(i.cd_faixa = 'a_confirmar'), 1)              AS pc_a_confirmar,
       ROUND(100 * AVG(i.cd_faixa = 'indefinido'), 1)               AS pc_indefinido
FROM fct_caso_indicador i
JOIN dim_caso d     ON d.id_caso = i.id_caso
JOIN vw_caso_real v ON v.id_caso = d.id_caso
WHERE i.dt_vigencia_fim IS NULL
  AND i.cd_faixa IS NOT NULL                                        -- tira os "não se aplica"
GROUP BY i.cd_indicador
ORDER BY pc_alta DESC;

-- Filtro "só alta" de um indicador (exemplo: pediu reembolso)
-- SELECT i.id_caso, i.ds_resposta, i.vl_confianca FROM fct_caso_indicador i
-- WHERE i.cd_indicador = 'pediu_reembolso' AND i.dt_vigencia_fim IS NULL AND i.cd_faixa = 'alta';

-- -------------------------------------------------------------------------------------
-- E) TAXA DE RETENÇÃO (002/US2, FR-010a) — só o que o banco confirmou
--    retenção = (Manteve a compra + Manteve com desconto) ÷ casos que pediram reembolso.
--    "Sem oportunidade" = reembolso total feito antes de o cliente falar com a gente (regra da 001).
-- -------------------------------------------------------------------------------------
SELECT e.cd_resultado_reembolso,
       COUNT(*)                                                     AS casos,
       ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (), 1)             AS pc_dos_pedidos,
       SUM(e.fl_ja_feito_antes = 1)                                 AS sem_oportunidade,
       ROUND(SUM(e.vl_em_jogo_usd), 2)                              AS vl_em_jogo_usd,
       ROUND(SUM(e.vl_retido_usd), 2)                               AS vl_retido_usd
FROM fct_caso_extrato e
JOIN dim_caso d     ON d.id_caso = e.id_caso
JOIN vw_caso_real v ON v.id_caso = d.id_caso
WHERE e.cd_resultado_reembolso IS NOT NULL
GROUP BY e.cd_resultado_reembolso
ORDER BY casos DESC;

SELECT ROUND(100 * AVG(e.cd_resultado_reembolso IN ('manteve_a_compra', 'manteve_com_desconto')), 1) AS pc_retencao,
       COUNT(*)                                                     AS pediram_reembolso
FROM fct_caso_extrato e
JOIN dim_caso d     ON d.id_caso = e.id_caso
JOIN vw_caso_real v ON v.id_caso = d.id_caso
WHERE e.cd_resultado_reembolso IS NOT NULL;

-- -------------------------------------------------------------------------------------
-- F) ALERTA: ACEITOU E O BANCO AINDA NÃO MOSTROU (002/US2, Clarifications Q2) — meta: zero
--    Clientes que aceitaram e ainda não receberam o combinado. Os mais antigos primeiro.
-- -------------------------------------------------------------------------------------
SELECT CONCAT('https://chat.institutoexperience.com/app/accounts/1/conversations/', v.nr_display) AS link_chatwoot,
       d.id_caso,
       e.cd_oferta_aceita,
       COALESCE((SELECT MAX(l.dt_lancamento_utc) FROM fct_caso_lancamento l
                  WHERE l.id_caso = e.id_caso AND l.cd_evento = 'aceitou'), e.dt_resultado_reembolso_utc)
           - INTERVAL 3 HOUR                                        AS aceite_brt,
       ROUND(TIMESTAMPDIFF(MINUTE, COALESCE((SELECT MAX(l.dt_lancamento_utc) FROM fct_caso_lancamento l
                  WHERE l.id_caso = e.id_caso AND l.cd_evento = 'aceitou'), e.dt_resultado_reembolso_utc),
             UTC_TIMESTAMP()) / 60, 0)                              AS horas_desde_aceite,
       e.vl_em_jogo_usd,
       e.cd_desfecho_caso
FROM fct_caso_extrato e
JOIN dim_caso d     ON d.id_caso = e.id_caso
JOIN vw_caso_real v ON v.id_caso = d.id_caso
WHERE e.cd_resultado_reembolso = 'aceitou_aguardando_banco'
ORDER BY horas_desde_aceite DESC;

-- -------------------------------------------------------------------------------------
-- G) DINHEIRO SAIU SEM PEDIDO NA CONVERSA (002/US2, FR-010e) — fora do funil, contado à parte
--    Mostra a disputa sem aviso e o pedido de reembolso que o Jev não pegou.
-- -------------------------------------------------------------------------------------
SELECT e.cd_motivo_principal,
       ev.cd_autor_estorno,
       COUNT(DISTINCT e.id_caso)                                    AS casos
FROM fct_caso_extrato e
JOIN dim_caso d          ON d.id_caso = e.id_caso
JOIN vw_caso_real v      ON v.id_caso = d.id_caso
JOIN fct_ficha_pedido f  ON f.id_caso = e.id_caso
JOIN JSON_TABLE(f.js_eventos, '$[*]' COLUMNS (cd_autor_estorno VARCHAR(20) PATH '$.cd_autor_estorno')) ev
WHERE e.fl_pediu_reembolso = 0
  AND e.cd_desfecho_caso IS NOT NULL AND e.cd_desfecho_caso <> 'sem_estorno'
GROUP BY e.cd_motivo_principal, ev.cd_autor_estorno
ORDER BY casos DESC;
