-- Fila de cobrança de devolução (US5, T076): dinheiro devolvido e produto não voltou.
-- A view final (vw_fila_devolucao) é desenhada com o Gabriel na etapa das views (T087).
SELECT e.id_caso, e.cd_desfecho_caso, e.cd_status_devolucao, e.vl_em_jogo_usd, e.vl_retido_usd,
       c.dt_primeira_msg_cliente_utc, e.dt_atualizacao_utc
FROM fct_caso_extrato e
JOIN dim_caso c ON c.id_caso = e.id_caso
WHERE e.cd_desfecho_caso IN ('estorno_total', 'estorno_com_restocking', 'disputa')
  AND e.cd_status_devolucao IN ('nao_pedida', 'pedida_sem_retorno')
ORDER BY e.vl_em_jogo_usd DESC;
