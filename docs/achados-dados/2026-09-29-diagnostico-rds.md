# Diagnóstico do RDS MySQL (instituto) — 29/09/2026 ~20h15 BRT

**Como**: consulta só de leitura em `information_schema.processlist`, `innodb_trx`, `SHOW GLOBAL STATUS` e `SHOW VARIABLES`, feita pelo usuário `gabriel-claude`. O texto das consultas foi mascarado.

**Contexto**: o motor de classificação de atendimentos (`gex_atendimento`) via gravações simples (um DELETE de 1 caso) levando **41 segundos** no estado "Opening tables / closing tables". Às 20h00 havia **180 threads rodando** no servidor; às 20h15 eram 35.

> ⚠️ **Correção (20h25)**: a coluna `db` do processlist é o **banco padrão da conexão**, não as tabelas que a consulta lê.
> As consultas A/B abaixo rodavam em conexões com banco padrão `instituto_experience`, mas os campos
> (`status_sms`, `status_active_campaign`, `order_date` + `order_time`) são de **leads/SMS**. Provavelmente liam
> tabelas `leads_pipeline.*` pelo nome completo. Não deu para confirmar o FROM: às 20h25 as 24 cópias já não
> estavam mais rodando. Nesse horário, as consultas longas liam `lead_events`, `raw_payloads`,
> `sms_restock_drip_queue` (felipe_santos, 24 min) e `leads_pipeline.unified_lead_events_new` (root).



## 1. O principal: consultas de dashboard empilhando (usuário `davi`; conexão em `instituto_experience`, dados de leads/SMS)

- **24 consultas em execução ao mesmo tempo**, com a mais antiga há **17 min (1.033 s)** e média de 9 min.
- **São sempre as mesmas 2 consultas, disparadas em pares a cada ~30 s.** Os tempos em execução mostram o padrão: 1034/1022 → 1010/1009 → 977/977 → 749/748 → 719/716 → 681/681…

  | Consulta | Formato                                                                                                            |
  | -------- | ------------------------------------------------------------------------------------------------------------------ |
  | A        | `SELECT platform AS metric, GREATEST(COALESCE(AVG(TIMESTAMPDIFF(SECOND, CONCAT(order_date,' ',order_time), …`      |
  | B        | `SELECT platform AS metric, ROUND((SUM(CASE WHEN (status_sms IN ('SENT','TAGGED') OR status_active_campaign IN (…` |

- **Leitura:** um painel com **atualização automática** (a cada ~30 s) dispara as duas consultas de novo antes de as anteriores terminarem, porque cada uma leva mais de 10 min. Elas **se acumulam** e disputam CPU, disco e cache de tabelas com todo o resto.
- **Agravante:** `CONCAT(order_date,' ',order_time)` e `TIMESTAMPDIFF` sobre coluna calculada **impedem o uso de índice**, então cada execução varre a tabela inteira.



## 2. Outras consultas longas


| Usuário         | Banco                             | Tempo      | O quê                                                                                                     |
| --------------- | --------------------------------- | ---------- | --------------------------------------------------------------------------------------------------------- |
| `felipe_santos` | leads_pipeline                    | **21 min** | `SELECT … FROM lead_events le INNER JOIN … raw_payload` (join com payload bruto)                          |
| `root`          | (conexão em instituto_experience) | 15 min     | `-- AUDITORIA SMS (DIÁRIO)` — dados de SMS                                                                |
| `root`          | instituto_experience              | 15 min     | `SELECT DISTINCT gestor_trafego FROM gerenciador_meta_vendas_v2 UNION DISTINCT … gerenciador_meta_ads_v2` |




## 3. Conexões ociosas (vazamento de pool)

- `root` **@ leads_pipeline: 50 conexões ociosas**, a mais antiga há **89 min**. Parece pool sem limite ou conexões que nunca são fechadas.
- `alysson_fernandes` **e** `gabriel_campolina`**: conexões paradas há ~4 h.**
- **Configuração:** `wait_timeout` = 28.800 s (8 h), o que deixa conexões mortas vivas por muito tempo. O pico histórico de conexões é **1.939** (`Max_used_connections`).



## 4. Sinais do servidor (acumulados em 6 dias de uptime)


| Métrica                            | Valor                             | Leitura                                                         |
| ---------------------------------- | --------------------------------- | --------------------------------------------------------------- |
| `Open_tables` / `table_open_cache` | 3.989 / 4.000                     | Cache de tabelas **no limite**                                  |
| `Table_open_cache_overflows`       | 49.594                            | Tabelas sendo expulsas do cache, o que causa o "Opening tables" |
| `Created_tmp_disk_tables`          | 1,24 mi (**37%** das temporárias) | Consultas com GROUP BY/ORDER BY grandes indo para disco         |
| `Select_full_join`                 | 1,52 mi                           | **Joins sem índice**                                            |
| `Sort_merge_passes`                | 555 mil                           | Ordenações grandes demais para a memória                        |
| `Innodb_row_lock_waits`            | 2,69 mi (média de 135 ms)         | Disputa de lock                                                 |
| Buffer pool (22 GB)                | ~99,9% de acerto                  | OK                                                              |
| `innodb_io_capacity`               | 200                               | Padrão, baixo para SSD                                          |
| `slow_query_log`                   | **OFF**                           | Sem rastro das consultas lentas                                 |




## 5. Recomendações (ordem de impacto)

1. **Agora**:
  - achar o painel que roda as consultas A/B com o usuário `davi` e **desligar a atualização automática**, ou colocar um intervalo maior que o tempo da consulta;
  - matar as cópias empilhadas.
2. **Tempo máximo por consulta** para usuários de dashboard: `max_execution_time` de 60 a 120 s. Uma consulta de painel não pode passar de 17 minutos.
3. **Reescrever A/B de forma que use índice**, ou **pré-calcular** numa tabela de resumo atualizada por job, em vez de agregar ao vivo a cada refresh.
4. **Pools de conexão:** limitar o pool do `leads_pipeline` e baixar o `wait_timeout` para uns 10 min.
5. **Não usar** `root` **em aplicação.** Um usuário por serviço, para saber quem é quem.
6. **Observabilidade:** ligar o `slow_query_log` ou o Performance Insights do RDS.
7. **Parâmetros** (no parameter group do RDS): subir o `table_open_cache` (ex.: 8.000) e ajustar o `innodb_io_capacity` ao tipo de disco.
8. **Médio prazo:** uma **réplica de leitura** para dashboards e análises, separando a carga analítica das gravações operacionais. O motor de atendimento e o `leads_pipeline` escrevem no primário.



## Nota sobre o motor de atendimento

- O motor usava até 16 gravações simultâneas. **Foi limitado a 4** para não pesar no RDS compartilhado.
- As gravações de histórico foram reescritas **em lote**: 1 comando por lote em vez de 1 por linha.
- Mesmo assim, ele **depende do RDS estar saudável**. O ideal é rodar na AWS, na mesma região, na subida em Docker.

