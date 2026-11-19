# Research: Correções e otimização do motor depois do backfill

**Feature**: 002-correcoes-pos-backfill · **Data**: 2026-10-01

As medições de 01/10 já estão em `docs/backlog/plano-correcao-pos-backfill.md` e no diagnóstico (`docs/diagnostico/2026-10-01-backfill-30-dias.html`). Aqui ficam as decisões de desenho.

## R1. Onde gravar a confiança por indicador

- **Decisão**: tabela nova **`fct_caso_indicador`**, em formato longo (uma linha por caso × indicador), com vigência (`dt_vigencia_ini`/`dt_vigencia_fim`), no mesmo padrão de histórico do Extrato.
- **Rationale**:
  - os indicadores mudam entre versões do catálogo (a v3.1 já remove quatro perguntas), e uma tabela longa não precisa de migration a cada mudança;
  - o filtro "só alta" do dashboard vira um join simples por `cd_indicador`;
  - a mensagem que decidiu o indicador fica registrada (`id_mensagem_origem`), o que atende a rastreabilidade (princípio V).
- **Alternativas**:
  - ~30 colunas novas no `fct_caso_extrato`: rejeitada, porque cada pergunta nova exigiria migration, e "Extrato largo" já é difícil de ler;
  - JSON com todos os indicadores: rejeitada, porque não tem índice para o filtro do dashboard.
- O `cd_faixa_min` continua sendo gravado, como informação de qualidade (FR-006), mas sai de qualquer filtro.

## R2. Regra de cada indicador

| Indicador (`cd_indicador`) | Pergunta | Lado | Regra de agregação no caso |
|---|---|---|---|
| `pediu_reembolso` | A2 | cliente | máx. P(sim) entre as mensagens (`max_sim`) |
| `ameacou_disputa` | A5 | cliente | `max_sim` |
| `falou_saude` | A6 | cliente | `max_sim` |
| `nao_reconhece_compra` | A7 (v3.1) | cliente | `max_sim` |
| `informou_devolucao` | A10 | cliente | `max_sim` |
| `ja_recebeu_estorno` | A11 | cliente | `max_sim` |
| `acusou_golpe` | A13 | cliente | `max_sim` |
| `abertura_manter` | A8 | cliente | `max_sim` |
| `promessa_anuncio` | A9 | cliente | `max_sim` |
| `tentou_reter` | B1 | agente | `max_sim` |
| `promessa_fora_politica` | B5 | agente | `max_sim` |
| `tipo_1a_oferta` | B2 | agente | resposta da 1ª mensagem com B1 ≥ corte da oferta |
| `estagio_final` | A3 | cliente | resposta da última mensagem do cliente |
| `motivo` | C1 | caso | resposta do fechamento |
| `submotivo` | C2_* | caso | resposta do fechamento |
| `motivo_real_diferente` | C3 | caso | resposta do fechamento |
| `por_que_perdeu` | C5 | caso | resposta do fechamento de encerramento |
| `satisfacao_fim` | C13 | caso | resposta do fechamento de encerramento |
| `irritacao_entrada` / `irritacao_saida` | A4 | cliente | média ponderada (ver R3) da 1ª / última mensagem |

- **`max_sim`**: P = maior P(sim) entre as mensagens do lado certo; resposta = sim se P ≥ 0,5; confiança = max(P, 1 − P); faixa pelos cortes da pergunta.
- **Indicador sem mensagem do lado certo** (ex.: `tentou_reter` sem mensagem do agente): grava `nao_se_aplica`, sem confiança, e não conta como indefinido.
- **B8 (argumento da oferta)** continua sendo gravado por mensagem e não vira indicador do caso: ele é lido por mensagem no dashboard de qualidade.
- **Rationale**: é exatamente a regra medida em 01/10 (pediu reembolso 91% alta, disputa 94%…), o que torna o antes e depois comparável.

## R3. Irritação de 0 a 10

- **Decisão**: valor = Σ P(nível) × nível ÷ 4 × 10, nos níveis 0–4 da A4. Confiança = 1 − DP ÷ 2, em que DP é o desvio-padrão da distribuição em níveis (o máximo possível é 2). Faixa pelos cortes padrão (85% / 65%).
- **Rationale**: a escala dividida entre níveis vizinhos ("irritado" × "bravo") é ruído de escala, não incerteza real. A média aproveita a distribuição inteira. Uma distribuição concentrada (DP pequeno) é leitura segura; uma espalhada entre calmo e furioso não é.
- **Alternativas**: faixa do nível mais provável, como hoje (rejeitada: dava 48% alta só por dividir entre níveis vizinhos); arredondar a média para inteiro (rejeitada: perde resolução para a curva).
- As colunas `vl_irritacao_entrada`/`vl_irritacao_saida` já existem (DECIMAL(6,4)) e passam a guardar 0–10. A confiança vai para `fct_caso_indicador`.

## R4. Resultado do pedido de reembolso

- **Decisão**: coluna nova `cd_resultado_reembolso` no Extrato (com histórico pelo mecanismo do Extrato), calculada no `montar` do Extrato, com a precedência da spec (o banco manda).
- **Frescor do lake** (FR-009): no início de cada ciclo, o motor lê a **última carga de eventos** do lake (`max(_extracted_at)` de `fct_eventos_pos_venda`, uma consulta) e passa para o Extrato. "Manteve a compra" exige `aceite + 72 h ≤ agora` **e** `última carga > aceite + 72 h`.
- **Rationale**: dá para calcular só com dado que já existe. A precedência e a janela ficam em `cat_parametro` (prazo de 72 h).

## R5. Renomear o desfecho do dinheiro

- **Decisão**: migration **0011** com `UPDATE` dos valores em `fct_ficha_pedido.cd_desfecho_financeiro`, `fct_caso_extrato.cd_desfecho_caso` e nas tabelas `hist_*`; trocar o `CASE` em `motor/fontes/sql/pedido_destino.sql`, as constantes em `motor/regras/dinheiro.py` e os usos em `extrato.py`, `regras/devolucao.py`, `regras/coerencia.py` e `motor/consultas/fila_devolucao.sql`; atualizar o contrato da gold.
- **Cuidado (risco real)**: `reembolso_total` **também** é um **tipo de oferta** (B2, `cd_oferta_aceita`, `js_trajetoria_ofertas`, `regras/negociacao.py`). Esse **não** muda. A troca é feita por campo, nunca com substituição de texto no código inteiro. Teste específico: uma oferta "reembolso_total" aceita continua com esse nome depois da migration.
- Mapeamento: `retido_integral`→`sem_estorno`, `retido_parcial`→`estorno_parcial`, `restocking`→`estorno_com_restocking`, `reembolso_total`→`estorno_total`, `disputa`→`disputa`.

## R6. Catálogo v3.1

- **Remover**: C4 (era salvável), B6 (respondeu o perguntado), B7 (tom do agente), A1 (intenção).
  - **A1 não alimenta nada no código** (verificado em 01/10). **C4** alimenta `fl_era_salvavel`: a coluna fica no banco, nula a partir da v3.1, e sai das views.
- **Reescrever A7**: "O cliente diz que **não fez ou não autorizou** esta compra (não reconhece o pedido, terceiro usou o cartão, compra que ele nega)? Suspeita de golpe ou fraude **sem negar a compra** é outra pergunta."
- **Teste antes de publicar** (FR-016): script no padrão de `motor/prova/taxonomia_jev.py`, com A7 antiga × nova e A13 na mesma chamada, sobre ~2.000 mensagens de cliente do backfill (estratificadas: 50% com A7 ou A13 = sim na versão atual). Publica se a fatia alta da A7 ≥ 88% e a da A13 não cair abaixo de 89% (SC-008). Custo estimado: < US$ 0,50.
- O gerador `scripts/gera_catalogo_v3.py` ganha a versão `v3.1`; `VERSAO_CATALOGO = "v3.1"`.

## R7. Fechamento sob demanda

- **Decisão**: o fechamento vira **duas leituras**:
  1. **Leitura do motivo**: C1 + C3, e depois C2 do motivo escolhido. Roda se:
     - o caso tem mensagem de cliente e ainda não tem motivo (FR-018); ou
     - chegou mensagem nova do cliente **com conteúdo** e o motivo atual não está em faixa alta (FR-019a); ou
     - chegou mensagem nova do cliente cuja A12 declara, com faixa alta ou a confirmar, um motivo diferente do atual, ignorando "nenhum" e "Motivo não declarado" (FR-019b); ou
     - o caso reabriu (FR-019c).
  2. **Leitura do encerramento**: C5 + C13. Roda uma vez quando o caso passa a "encerrado" (48 h), e de novo só se reabrir e encerrar outra vez.
- **"Com conteúdo"**: A12 declara algum motivo, **ou** A2 ≥ 0,5, **ou** `qt_caracteres` ≥ 40. Usa só marcas e dados que já existem.
- **Encerramento sem mensagem nova**: um caso que passa de 48 h não é "tocado" pelo ciclo normal. Nova etapa **`encerramento`** no pipeline: seleciona os casos com última mensagem há 48 h ou mais, sem leitura de encerramento na versão atual do catálogo, até um limite por ciclo (ex.: 2.000), e roda a leitura.
- **Estado guardado**: no Extrato, `id_mensagem_ult_leitura_motivo` e `dt_leitura_encerramento_utc`; a faixa do motivo vem de `fct_caso_indicador`.
- **Rationale**: no backfill, o motivo só mudou em 3% das 70.687 releituras, o mesmo nível do ruído do Jev (97,4% de estabilidade). Essas regras mantêm a releitura onde ela muda algo.
- **Verificação** (SC-007): rodar o mesmo dia útil com o fechamento atual e com o novo, e comparar motivo final por caso (≥ 97% iguais) e número de leituras (−60%).

## R8. Valor da oferta só quando a oferta muda

- **Decisão**: antes de chamar o LLM, o motor monta a **assinatura** da oferta na mensagem: tipo (B2) + números citados no texto (percentuais e valores em dinheiro, por regex, já com a máscara de PII). Se a assinatura é igual à da oferta anterior **na mesma conversa**, grava `fct_extracao` copiando o valor, com `cd_modelo = 'reaproveitado'`, custo 0 e `id_alvo_origem` no `js_resultado`.
- **Restocking** (FR-030): o prompt do LLM ganha a instrução "em restocking, informe o percentual que **volta** para o cliente (100 − taxa)". Pós-validação: se o tipo é restocking e o valor ≤ 35%, grava 100 − valor e marca `fl_convertido_taxa`.
- **Resposta fora do formato** (FR-029): uma nova tentativa no mesmo modelo e, se falhar, o modelo reserva `anthropic/claude-haiku-4.5`, já validado com ZDR no bake-off da spec 001.
- **Rationale**: no backfill foram 24.815 extrações em 7.821 conversas (3,2 por conversa).

## R9. Contexto curto nas perguntas do agente

- **Decisão**: no sensor, as mensagens do agente recebem como contexto as últimas 10 mensagens (alvo incluído). As do cliente continuam com a conversa inteira.
- **Rationale**: teste de 01/10 com 300 mensagens: no agente, 95–99% de respostas iguais e confiança igual ou maior; no cliente, 91–96%, então fica como está.
- Registrado na versão das regras (`cd_versao_regras`), porque muda a leitura.

## R10. Custo por etapa

- **Decisão**: tabela nova **`ctl_ciclo_etapa`** (`id_ciclo`, `cd_etapa`, `qt_itens`, `qt_chamadas_ia`, `vl_custo_usd`, `qt_segundos`). O ciclo já mede o tempo por etapa (ver `motor/ciclo.py`); cada etapa passa a somar o seu custo no contexto.
- **Custo por mil casos** = Σ custo do dia ÷ casos reais tocados no dia × 1000. Consulta pronta em `docs/consultas/`.

## R11. Corte de confiança por pergunta

- **Situação**: o catálogo **já** guarda os cortes por pergunta (`cortes.alto`/`baixo` no YAML, `vl_corte_alto`/`vl_corte_baixo` em `cat_pergunta`), só que todos com 0,85/0,65.
- **Decisão**:
  - acrescentar a origem do corte (`cd_origem_corte`: padrao | calibrado), a data e o tamanho da amostra;
  - **ferramenta de calibração** (`motor calibrar --pergunta`): lê os rótulos de `fct_gabarito`, mede o acerto por faixa de confiança e sugere o menor corte em que o acerto ≥ meta da pergunta, com no mínimo 50 rótulos entre 0,65 e 0,85;
  - **importador** dos rótulos do Rotulador de Motivo (base do artifact) para `fct_gabarito`.
- **A calibração em si depende de rótulos** (premissa da spec). Esta feature entrega a ferramenta e aplica onde já houver amostra; o resto fica em 85%.

## R12. Histórico completo da pessoa no fechamento

- **Situação**: depois da spec 001 (agrupamento pela pessoa) e do backfill, o fechamento **já** lê todas as conversas do caso e o histórico de compras (`completar_casos` + `resumo_pedido`). FR-027 está atendido pela base atual.
- **Decisão**: só acrescentar um teste de regressão (caso com 3 conversas → a leitura inclui as 3) e registrar no relatório quantos casos têm mais de uma conversa.

## R13. Fusão de submotivos

- **Decisão**: revisar junto com o Gabriel na hora da implementação. Para essa conversa, levar o teste do Jev nos submotivos (C2), com os pares que dividem a probabilidade. Nada é fundido nem publicado antes dessa revisão.

## R14. Reprocessamento dos 17 mil casos (sem reler mensagens)

- **Decisão**: script `scripts/reprocessa_002.py`, no ambiente local, em etapas retomáveis:
  1. migrations 0011–0013 e publicação do catálogo v3.1;
  2. Ficha: aplicar os nomes novos do desfecho, sem LLM;
  3. valor da oferta: reprocessar as 782 falhas e as ofertas de restocking;
  4. leitura do motivo para **todos** os casos com mensagem de cliente, uma vez; leitura do encerramento para os encerrados;
  5. Extrato + `fct_caso_indicador` para todos os casos, das marcas já gravadas;
  6. relatório de antes e depois.
- **Custo estimado**: no backfill, cada fechamento (6 perguntas) custou ~US$ 0,00083. A v3.1 tem 5 perguntas por caso (C1, C3, C2, C5, C13), mas lê a conversa inteira, que é mais longa que as leituras parciais do backfill. Estimativa: **US$ 12 a 16**, mais centavos no valor da oferta. Como fica no limite do teto da SC-010 (US$ 15), o comando mede os primeiros 1.000 casos e projeta antes de seguir.
- **Medição do custo por mil casos** (SC-005): banco local separado (`gex_atendimento_medicao`) rodando **dois dias úteis seguidos** (15 e 16/09) do zero, com o código novo, medindo só o segundo dia, porque o primeiro carrega o histórico. Comparar com os ciclos desses dias no backfill atual (`ctl_ciclo`).

## Riscos aceitos

| Risco | Critério de revisão |
|---|---|
| Regra de "conteúdo" (R7) deixar de reler um caso que mudou de motivo | SC-007: ≥ 97% de motivo igual ao processo atual num dia reprocessado |
| Contexto curto no agente mudar 1–5% das respostas | Medido em 01/10; revisar se a certificação de B1/B2 cair abaixo da meta |
| Custo do reprocessamento passar de US$ 15 (SC-010) | Medir os primeiros 1.000 casos; se a projeção passar, avisar o Gabriel antes de seguir |
| Assinatura de oferta (R8) reaproveitar valor de oferta que mudou só no texto | Conferir 20 reaproveitamentos no relatório |
