-- =====================================================================================
-- pedido_destino.sql — "Pedido com Destino" (T026), 1 linha por (cd_gateway, id_grupo_pedido)
-- =====================================================================================
-- Formato de saída: data-model.md §1 / contracts/gold-met-pedido-destino.md.
-- Regra de fidelidade (Gabriel, 29/09): segue a silver COMO ESTÁ. Sem abs(), sem somar IVA,
-- sem excluir tipo de evento. Problemas conhecidos: docs/achados-dados/2026-09-29-silver-pontos-conhecidos.md
--
-- Database padrão: gex_db_prod_silver (motor/fontes/lake.py::consulta).
--
-- PARÂMETROS (estilo "named" do awswrangler: `:nome` vira literal no cliente; lista → ARRAY [...]).
-- Todos obrigatórios; passe lista vazia [] para "não filtrar por essa chave".
--   :gateways      list[str]  gateways no escopo. Padrão do motor: ['buygoods','clickbank','cartpanda']
--                             (operação Brasil fora; perfectpay/pagamerican só após DH-09).
--   :dt_ini        date       início da janela de COMPRA (dt_dia do fct_transacoes). Também é o piso de
--                             partição das linhas do grupo e dos eventos (pruning).
--   :dt_fim        date       fim da janela de compra para ACHAR os grupos (as linhas e eventos
--                             posteriores do grupo — renovações -B00n, disputas tardias — entram).
--   :ids_cliente   list[str]  sha256(lower(trim(email))) em hex minúsculo (= dim_cliente.id_cliente).
--   :hs_telefones  list[str]  sha256(últimos 10 dígitos do telefone) em hex minúsculo.
--                             Regra do hash: só dígitos; NULL se vazio ou ^0+$; se tiver < 10 dígitos,
--                             usa todos. O Python DEVE calcular igual.
--   :codigos       list[str]  códigos citados pelo cliente, SEM sufixo -B00n/-L00n (ex.: 'A2KZ8KVJ').
--   :todos         bool       true = ignora as chaves e devolve todos os grupos da janela (uso em
--                             medição/prova, ex. motor/prova/impacto_silver.py). Motor online: false.
--
-- NUNCA passar e-mail/telefone em claro: só os hashes acima e códigos de pedido.
--
-- Particionamento respeitado: fct_transacoes (cd_gateway, dt_dia); fct_eventos_pos_venda (dt_dia).
--
-- Notas do schema real (29/09):
--   * fl_teste é INTEGER (não boolean) em fct_transacoes.
--   * Não existe mais cd_tipo_evento = 'cancelamento' na silver (nenhuma linha, em nenhuma data).
--   * perfectpay usa cd_tipo_evento = 'chargeback' (sem _total/_parcial) — coberto pelo LIKE '%chargeback%'.
--   * pc_* sai como DECIMAL(10,4) (não 6,4) para não estourar o cast quando vl_em_jogo é pequeno. A divisão é
--     feita em DOUBLE: DECIMAL(12,2)/DECIMAL(12,2) no Athena arredonda o resultado para 2 casas (0,7898 → 0,79).
--   * ids_pedido_citavel e eventos saem SERIALIZADOS EM JSON (varchar): o awswrangler sem CTAS devolve
--     array/row como texto não-parseável. O Python faz json.loads. eventos = lista de objetos com
--     cd_tipo_evento, dt_evento_utc ('YYYY-MM-DD HH:MM:SS.ffffff', UTC), vl_usd, pc_estornado_evento,
--     pc_estornado_acumulado, id_evento, id_pedido; NULL quando o grupo não tem evento.
--   * Cada item de `eventos` traz também id_evento e id_pedido (id_transacao_gateway da linha do
--     evento) para o casamento com o autor do estorno (T059).
--   * IMPOSTO (30/09): vl_coletado_usd (logo vl_em_jogo_usd) vem COM imposto; vl_evento_usd vem SEM
--     imposto, e o imposto do estorno está em vl_evento_iva_usd. Por isso a saída traz três valores —
--     vl_estornado_usd (sem imposto, como na silver), vl_estornado_iva_usd e vl_estornado_total_usd — e
--     pc_estornado, vl_retido_usd, o desfecho e os pc_* de cada evento usam o TOTAL (mesma base do
--     vl_em_jogo). Antes disso, reembolso total aparecia como ~92–94% e caía em estorno parcial.
--     Cada evento do JSON traz vl_usd (sem imposto), vl_iva_usd e vl_total_usd.
-- =====================================================================================
WITH
cli_tel AS (
    -- hash do telefone da dim_cliente, com a trava contra telefone lixo (C1, 01/10): quantos cadastros dividem o
    -- telefone e se ele tem 10 dígitos ou mais. O motor só junta cadastros pelo telefone com 10+ dígitos e até 3 e-mails.
    SELECT id_cliente, hs_telefone10, fl_telefone_10dig,
           count(*) OVER (PARTITION BY hs_telefone10) AS qt_clientes_telefone
    FROM (
        SELECT
            c.id_cliente,
            CASE
                WHEN d.dig = '' OR regexp_like(d.dig, '^0+$') THEN NULL
                ELSE lower(to_hex(sha256(to_utf8(substr(d.dig, greatest(length(d.dig) - 9, 1))))))
            END AS hs_telefone10,
            length(d.dig) >= 10 AS fl_telefone_10dig
        FROM dim_cliente c
        CROSS JOIN UNNEST(ARRAY[regexp_replace(coalesce(c.ds_telefone, ''), '[^0-9]', '')]) AS d (dig)
    ) x
    WHERE hs_telefone10 IS NOT NULL
),
alvo AS (
    -- grupos achados por qualquer chave, dentro da janela de compra
    SELECT DISTINCT t.cd_gateway, t.id_grupo_pedido
    FROM fct_transacoes t
    WHERE contains(CAST(:gateways AS ARRAY(VARCHAR)), t.cd_gateway)
      AND t.dt_dia BETWEEN :dt_ini AND :dt_fim
      AND coalesce(t.fl_teste, 0) = 0
      AND (
            :todos
         OR contains(CAST(:ids_cliente AS ARRAY(VARCHAR)), t.id_cliente)
         OR contains(CAST(:codigos AS ARRAY(VARCHAR)), regexp_replace(t.id_transacao_gateway, '-[A-Z][0-9]+$', ''))
         OR t.id_cliente IN (
                SELECT ct.id_cliente FROM cli_tel ct
                WHERE contains(CAST(:hs_telefones AS ARRAY(VARCHAR)), ct.hs_telefone10)
            )
      )
),
linhas AS (
    -- todas as linhas dos grupos-alvo (inclusive as posteriores a :dt_fim)
    SELECT t.*
    FROM fct_transacoes t
    JOIN alvo a ON a.cd_gateway = t.cd_gateway AND a.id_grupo_pedido = t.id_grupo_pedido
    WHERE contains(CAST(:gateways AS ARRAY(VARCHAR)), t.cd_gateway)
      AND t.dt_dia >= :dt_ini
      AND coalesce(t.fl_teste, 0) = 0
),
grupo AS (
    SELECT
        l.cd_gateway,
        l.id_grupo_pedido,
        -- "front" do grupo: a linha front; sem front, a linha mais antiga
        min_by(l.id_cliente,      ROW(CASE WHEN l.cd_tipo_item = 'front' THEN 0 ELSE 1 END, l.dt_transacao_utc)) AS id_cliente,
        min_by(l.id_produto_casa, ROW(CASE WHEN l.cd_tipo_item = 'front' THEN 0 ELSE 1 END, l.dt_transacao_utc)) AS id_produto_casa,
        min_by(l.dt_transacao_utc, ROW(CASE WHEN l.cd_tipo_item = 'front' THEN 0 ELSE 1 END, l.dt_transacao_utc)) AS dt_compra_utc,
        array_sort(array_distinct(array_agg(regexp_replace(l.id_transacao_gateway, '-[A-Z][0-9]+$', '')))) AS ids_pedido_citavel,
        CAST(count(*) AS INTEGER) AS qt_itens,
        -- itens do pedido (principal, upsell, downsell) para a pergunta de vínculo (C14, 01/10)
        array_agg(concat(coalesce(l.cd_tipo_item, 'item'), ': ', coalesce(l.nm_produto, l.id_produto_casa, '?'), ' (US$ ',
                         CAST(CAST(l.vl_coletado_usd AS DECIMAL(12, 2)) AS VARCHAR), ')') ORDER BY l.dt_transacao_utc) AS itens,
        CAST(sum(l.vl_coletado_usd) AS DECIMAL(12, 2)) AS vl_em_jogo_usd,
        max(l._extracted_at) AS dt_carga_linhas
    FROM linhas l
    GROUP BY 1, 2
),
ev AS (
    -- eventos das linhas do grupo, como estão na silver
    SELECT
        l.cd_gateway,
        l.id_grupo_pedido,
        e.id_evento,
        l.id_transacao_gateway AS id_pedido,
        e.cd_tipo_evento,
        e.dt_evento_utc,
        e.vl_evento_usd,
        coalesce(e.vl_evento_iva_usd, 0) AS vl_evento_iva_usd,
        e.vl_evento_usd + coalesce(e.vl_evento_iva_usd, 0) AS vl_evento_total_usd,
        e._extracted_at,
        sum(e.vl_evento_usd + coalesce(e.vl_evento_iva_usd, 0)) OVER (
            PARTITION BY l.cd_gateway, l.id_grupo_pedido
            ORDER BY e.dt_evento_utc, e.id_evento
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS vl_acumulado
    FROM fct_eventos_pos_venda e
    JOIN linhas l ON l.id_transacao = e.id_transacao
    WHERE e.dt_dia >= :dt_ini
      AND contains(CAST(:gateways AS ARRAY(VARCHAR)), e.cd_gateway)
),
ev_grupo AS (
    SELECT
        ev.cd_gateway,
        ev.id_grupo_pedido,
        CAST(sum(ev.vl_evento_usd) AS DECIMAL(12, 2)) AS vl_estornado_usd,
        CAST(sum(ev.vl_evento_iva_usd) AS DECIMAL(12, 2)) AS vl_estornado_iva_usd,
        CAST(sum(ev.vl_evento_total_usd) AS DECIMAL(12, 2)) AS vl_estornado_total_usd,
        max(CASE WHEN ev.cd_tipo_evento LIKE '%chargeback%' THEN 1 ELSE 0 END) = 1 AS fl_disputa,
        max(ev.dt_evento_utc) AS dt_ultimo_evento_utc,
        max(ev._extracted_at) AS dt_carga_eventos,
        array_agg(
            CAST(ROW(
                ev.cd_tipo_evento,
                ev.dt_evento_utc,
                CAST(ev.vl_evento_usd AS DECIMAL(12, 2)),
                CAST(ev.vl_evento_iva_usd AS DECIMAL(12, 2)),
                CAST(ev.vl_evento_total_usd AS DECIMAL(12, 2)),
                CAST(round(CAST(ev.vl_evento_total_usd AS DOUBLE) / nullif(CAST(g.vl_em_jogo_usd AS DOUBLE), 0), 4) AS DECIMAL(10, 4)),
                CAST(round(CAST(ev.vl_acumulado AS DOUBLE) / nullif(CAST(g.vl_em_jogo_usd AS DOUBLE), 0), 4) AS DECIMAL(10, 4)),
                ev.id_evento,
                ev.id_pedido
            ) AS ROW(
                cd_tipo_evento VARCHAR,
                dt_evento_utc TIMESTAMP(6),
                vl_usd DECIMAL(12, 2),
                vl_iva_usd DECIMAL(12, 2),
                vl_total_usd DECIMAL(12, 2),
                pc_estornado_evento DECIMAL(10, 4),
                pc_estornado_acumulado DECIMAL(10, 4),
                id_evento VARCHAR,
                id_pedido VARCHAR
            ))
            ORDER BY ev.dt_evento_utc, ev.id_evento
        ) AS eventos
    FROM ev
    JOIN grupo g ON g.cd_gateway = ev.cd_gateway AND g.id_grupo_pedido = ev.id_grupo_pedido
    GROUP BY 1, 2
),
tel_cli AS (
    SELECT id_cliente, hs_telefone10, fl_telefone_10dig, qt_clientes_telefone FROM cli_tel
),
final AS (
    SELECT
        g.cd_gateway,
        g.id_grupo_pedido,
        g.id_cliente,
        tc.hs_telefone10,
        tc.fl_telefone_10dig,
        tc.qt_clientes_telefone,
        g.ids_pedido_citavel,
        g.id_produto_casa,
        p.nm_produto_casa,
        g.dt_compra_utc,
        g.qt_itens,
        g.itens,
        g.vl_em_jogo_usd,
        coalesce(eg.vl_estornado_usd, CAST(0 AS DECIMAL(12, 2))) AS vl_estornado_usd,
        coalesce(eg.vl_estornado_iva_usd, CAST(0 AS DECIMAL(12, 2))) AS vl_estornado_iva_usd,
        coalesce(eg.vl_estornado_total_usd, CAST(0 AS DECIMAL(12, 2))) AS vl_estornado_total_usd,
        CAST(round(CAST(coalesce(eg.vl_estornado_total_usd, 0) AS DOUBLE) / nullif(CAST(g.vl_em_jogo_usd AS DOUBLE), 0), 4) AS DECIMAL(10, 4)) AS pc_estornado,
        CAST(g.vl_em_jogo_usd - coalesce(eg.vl_estornado_total_usd, 0) AS DECIMAL(12, 2)) AS vl_retido_usd,
        coalesce(eg.fl_disputa, false) AS fl_disputa,
        eg.eventos,
        eg.dt_ultimo_evento_utc,
        greatest(g.dt_carga_linhas, coalesce(eg.dt_carga_eventos, g.dt_carga_linhas)) AS dt_atualizacao_utc
    FROM grupo g
    LEFT JOIN ev_grupo eg ON eg.cd_gateway = g.cd_gateway AND eg.id_grupo_pedido = g.id_grupo_pedido
    LEFT JOIN tel_cli tc ON tc.id_cliente = g.id_cliente
    LEFT JOIN dim_produto p ON p.id_produto_casa = g.id_produto_casa
)
SELECT
    cd_gateway,
    id_grupo_pedido,
    id_cliente,
    hs_telefone10,
    fl_telefone_10dig,
    qt_clientes_telefone,
    json_format(CAST(ids_pedido_citavel AS JSON)) AS ids_pedido_citavel,
    id_produto_casa,
    nm_produto_casa,
    dt_compra_utc,
    qt_itens,
    json_format(CAST(itens AS JSON)) AS itens,
    vl_em_jogo_usd,
    vl_estornado_usd,
    vl_estornado_iva_usd,
    vl_estornado_total_usd,
    pc_estornado,
    vl_retido_usd,
    -- ordem do contrato: disputa → ≥0,995 total → 0,79–0,81 restocking → >0 parcial → sem estorno (nomes da 002, FR-010b)
    CASE
        WHEN fl_disputa THEN 'disputa'
        WHEN pc_estornado >= 0.995 THEN 'estorno_total'
        WHEN pc_estornado BETWEEN 0.79 AND 0.81 THEN 'estorno_com_restocking'
        WHEN pc_estornado > 0 THEN 'estorno_parcial'
        ELSE 'sem_estorno'
    END AS cd_desfecho_financeiro,
    fl_disputa,
    json_format(CAST(eventos AS JSON)) AS eventos,
    dt_ultimo_evento_utc,
    dt_atualizacao_utc
FROM final
