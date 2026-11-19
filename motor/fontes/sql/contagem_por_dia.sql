-- Relógio do dinheiro e busca contínua (revisão caso a caso, A5, 01/10/2026): linhas por plataforma e dia nas tabelas
-- de eventos pós-venda e de transações. A marca d'água por `_extracted_at` não pega carga atrasada da silver (os estornos
-- da BuyGoods de 30/09 entraram em 01/10 22:54 UTC com `_extracted_at` de 01/10 00:19, antes da marca): o motor compara
-- estas contagens com as do ciclo anterior, e dia cuja contagem mudou é tratado como dado novo.
SELECT 'eventos' AS cd_tabela, e.cd_gateway, CAST(e.dt_dia AS VARCHAR) AS dt_dia, count(*) AS qt_linhas
FROM fct_eventos_pos_venda e
WHERE e.dt_dia >= :desde
GROUP BY 1, 2, 3
UNION ALL
SELECT 'transacoes' AS cd_tabela, t.cd_gateway, CAST(t.dt_dia AS VARCHAR) AS dt_dia, count(*) AS qt_linhas
FROM fct_transacoes t
WHERE t.dt_dia >= :desde AND contains(CAST(:gateways AS ARRAY(VARCHAR)), t.cd_gateway)
GROUP BY 1, 2, 3
