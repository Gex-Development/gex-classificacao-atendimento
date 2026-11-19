-- Relógio do dinheiro (spec 001 T077; implementado na spec 002, correções da validação).
-- Grupos de pedido com evento pós-venda (estorno, chargeback, alerta) CARREGADO no lake depois da marca d'água,
-- em qualquer data de evento: um chargeback de seis meses depois também aparece aqui. O motor cruza com os grupos
-- ligados a casos e refaz a Ficha e o Extrato deles, sem chamar o Jev nas mensagens.
SELECT t.cd_gateway, t.id_grupo_pedido, max(CAST(e._extracted_at AS VARCHAR)) AS dt_carga
FROM fct_eventos_pos_venda e
JOIN fct_transacoes t ON t.id_transacao = e.id_transacao
WHERE CAST(e._extracted_at AS VARCHAR) > :marca
GROUP BY t.cd_gateway, t.id_grupo_pedido
