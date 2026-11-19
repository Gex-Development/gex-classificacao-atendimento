# Pendências da validação manual (output do motor)

Anotar aqui o que aparecer na conferência caso a caso. Corrigir depois, em lote.
Status: `aberto` · `aguardando` (depende de alguém/do lake) · `corrigido` · `nao_e_bug`.

| # | Data | Conversa (display) | Caso | Campo | O que vimos | Hipótese | Status |
|---|---|---|---|---|---|---|---|
| 1 | 29/09 | 739227 | 746174 | ficha / vl_em_jogo | Agente (Giovana, BKO) cita 3º pedido `BBAF5B7EF8` de US$ 2.430 e diz ter processado US$ 2.328,80 de reembolso. Lake só tem US$ 852,81 dessa cliente (ADLZ6YGE + ADLZ6YIW + AEEZ3DB3), e US$ 303,99 já estornados em 24/08. O código não existe em nenhum gateway do lake. | Pedido inventado/copiado errado na resposta (texto com cara de IA). Problema operacional, não do motor. | aguardando (enviado ao atendimento) |
| 2 | 29/09 | 737709 | 744613 | cd_desfecho_caso | `retido_integral` com `cd_oferta_aceita = restocking`. Cliente autorizou os 80% em 29/09 21:42 UTC; ainda não há estorno no lake. | Esperado: o desfecho vem só do banco. Rechecar quando o estorno cair — deve virar `restocking` (US$ 529,60 de 662). | aguardando (lake) |
| 3 | 29/09 | 737709 | 744613 | qt_cobrancas | Conta 1 cobrança, mas a msg "cobrança" (28/09) é a BKO assumindo o caso, não um follow-up cobrando o cliente. | Regra conta qualquer msg nossa ≥ 30 min depois da anterior sem resposta do cliente. Pode inflar cobrança em transferência de time. | aberto |
| 4 | 29/09 | — | todos | cd_status_caso | Os 784 casos estão `em_andamento`. | `extrato.montar` só roda para casos com mensagem nova no ciclo, então caso parado nunca é reavaliado e nunca vira `encerrado`. Falta varredura dos casos parados há ≥ 48 h. Também: 48 h está fixo no código (`horas_encerra=48`), não lido de `cat_parametro`. | aberto |
