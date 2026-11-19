-- Grupos de pedido com evento pós-venda nos dias (plataforma|dia) cuja contagem mudou (ver contagem_por_dia.sql).
SELECT DISTINCT t.cd_gateway, t.id_grupo_pedido
FROM fct_eventos_pos_venda e
JOIN fct_transacoes t ON t.id_transacao = e.id_transacao
WHERE contains(CAST(:dias AS ARRAY(VARCHAR)), e.cd_gateway || '|' || CAST(e.dt_dia AS VARCHAR))
