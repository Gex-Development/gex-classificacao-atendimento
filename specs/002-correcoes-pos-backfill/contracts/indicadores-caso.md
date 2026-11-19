# Contrato: indicadores do caso e resultado do pedido de reembolso

**Quem consome**: views do dashboard (T085–T088 da spec 001) e consultas do DataGrip. **Quem produz**: o Extrato (`motor/extrato.py`), a cada `montar`.

## 1. Indicadores com confiança (`fct_caso_indicador`, linhas vigentes)

| `cd_indicador` | Pergunta | Lado | Agregação | `ds_resposta` |
|---|---|---|---|---|
| `pediu_reembolso` | A2 | cliente | `max_sim` | sim / nao |
| `ameacou_disputa` | A5 | cliente | `max_sim` | sim / nao |
| `falou_saude` | A6 | cliente | `max_sim` | sim / nao |
| `nao_reconhece_compra` | A7 | cliente | `max_sim` | sim / nao |
| `informou_devolucao` | A10 | cliente | `max_sim` | sim / nao |
| `ja_recebeu_estorno` | A11 | cliente | `max_sim` | sim / nao |
| `acusou_golpe` | A13 | cliente | `max_sim` | sim / nao |
| `abertura_manter` | A8 | cliente | `max_sim` | sim / nao |
| `promessa_anuncio` | A9 | cliente | `max_sim` | sim / nao |
| `tentou_reter` | B1 | agente | `max_sim` | sim / nao |
| `promessa_fora_politica` | B5 | agente | `max_sim` | sim / nao |
| `tipo_1a_oferta` | B2 | agente | 1ª mensagem com B1 ≥ 0,70 | tipo da oferta |
| `estagio_final` | A3 | cliente | última mensagem do cliente | estágio |
| `irritacao_entrada` | A4 | cliente | 1ª mensagem, média 0–10 | valor 0–10 |
| `irritacao_saida` | A4 | cliente | última mensagem, média 0–10 | valor 0–10 |
| `motivo` | C1 | caso | leitura do motivo | nome do motivo |
| `submotivo` | C2_* | caso | leitura do motivo | nome do submotivo |
| `motivo_real_diferente` | C3 | caso | leitura do motivo | sim / nao |
| `por_que_perdeu` | C5 | caso | leitura do encerramento | opção |
| `satisfacao_fim` | C13 | caso | leitura do encerramento | nível |

**`max_sim`**: P = maior P(sim) entre as mensagens do lado indicado; resposta `sim` se P ≥ 0,5; `vl_confianca` = max(P, 1 − P); `cd_faixa` pelos cortes da pergunta. `id_mensagem_origem` = a mensagem com a maior P.

**Irritação**: `vl_valor` = Σ P(nível) × nível ÷ 4 × 10 (níveis 0–4 da A4); `vl_confianca` = 1 − DP ÷ 2 (DP em níveis).

**Sem mensagem do lado certo**: `ds_resposta = 'nao_se_aplica'`, `vl_confianca` e `cd_faixa` NULL. Não conta como indefinido. A pergunta de estágio (A3) tem uma opção com o mesmo nome; essa vem **com** faixa, então o sentinela é `ds_resposta = 'nao_se_aplica' AND cd_faixa IS NULL`.

**Filtro "só alta" do dashboard** (por indicador):
```sql
-- casos em que "pediu reembolso" foi decidido com confiança alta
SELECT i.id_caso, i.ds_resposta FROM fct_caso_indicador i
WHERE i.cd_indicador = 'pediu_reembolso' AND i.dt_vigencia_fim IS NULL AND i.cd_faixa = 'alta';
```

**Garantias**:
- todo caso real com mensagem do cliente tem uma linha vigente para cada indicador do lado cliente e de caso (SC-001);
- só se grava uma linha nova quando resposta, confiança ou faixa mudam (`hs_linha`);
- `cd_versao_catalogo` diz qual catálogo gerou a linha.

## 2. Indicadores sem confiança (fato do banco ou regra)

Ficam no Extrato, sem faixa: `cd_desfecho_caso`, `vl_em_jogo_usd`, `vl_retido_usd`, `cd_resultado_reembolso`, `qt_rodadas`, `qt_min_ate_1a_oferta`, `cd_estado_silencio`, `qt_cobrancas`, `fl_ja_feito_antes`, `cd_status_devolucao` e o autor do estorno.

## 3. Resultado do pedido de reembolso (`fct_caso_extrato.cd_resultado_reembolso`)

| Valor | Rótulo no dashboard | Entra na retenção? |
|---|---|---|
| `manteve_a_compra` | Manteve a compra | **sim** |
| `manteve_com_desconto` | Manteve com desconto | **sim** |
| `reembolsado` | Reembolsado (com `fl_ja_feito_antes` = sem oportunidade) | não |
| `abriu_disputa` | Abriu disputa | não |
| `aceitou_aguardando_banco` | Aceitou, aguardando o banco | não (**alerta**: tipo da oferta + horas desde o aceite; meta tender a zero) |
| `sumiu` | Sumiu | não (indicador próprio) |
| `em_negociacao` | Em negociação | não |
| NULL | (não pediu reembolso) | fora do funil |

**Dinheiro saiu sem pedido na conversa** (FR-010e) = casos com `fl_pediu_reembolso = 0` e `cd_desfecho_caso` ≠ `sem_estorno` (e não nulo), por motivo e por autor do estorno. Não entra na taxa de retenção.

**Taxa de retenção** = casos `manteve_a_compra` + `manteve_com_desconto` ÷ casos com `cd_resultado_reembolso` NOT NULL.

Precedência e condições: ver `data-model.md` §2.

## 4. Desfecho do dinheiro (valores novos)

`sem_estorno`, `estorno_parcial`, `estorno_com_restocking`, `estorno_total`, `disputa` (ver `data-model.md` §1). O contrato da gold (`specs/001-classificacao-atendimentos/contracts/gold-met-pedido-destino.md`) é atualizado com os mesmos valores.
