# Contrato: Catálogo de Perguntas

**Fonte da verdade**: arquivos YAML versionados no repositório, em `catalogo/<versao>/`. O comando `motor catalogo publicar` carrega esses arquivos nas tabelas `cat_pergunta` e `cat_opcao`. Ninguém edita o catálogo direto no banco.

O conteúdo de negócio (perguntas A1–A12, B1–B8 e C1–C13) está em [../jev-triagem-e-catalogo.md](../jev-triagem-e-catalogo.md) §3. Este contrato define só o **formato**.

## Estrutura de arquivos

```
catalogo/
  v1/
    manifesto.yaml          # versão, data, autor, notas de mudança
    bloco_a_cliente.yaml    # perguntas por mensagem do cliente
    bloco_b_agente.yaml     # perguntas por mensagem do agente
    bloco_c_fechamento.yaml # perguntas por caso
    taxonomia_motivos.yaml  # 14 motivos + submotivos (referenciada por A12, C1, C2)
    faixas_oferta.yaml
    parametros.yaml
```

## Formato de uma pergunta

```yaml
- codigo: B1                       # estável entre versões; muda só se o sentido mudar
  bloco: B_agente                  # A_cliente | B_agente | C_fechamento
  tipo: noul                       # choice | noul | score
  instrucao: >
    Does THIS agent message (marked as TARGET) make a concrete retention offer
    to the customer? ...
  criterios:                       # noul: true/false · choice: opção→descrição · score: lista ordenada 2–10
    "true": "Concrete proposal: partial refund, keep + money back, restocking path, exchange, bonus, extended deadline."
    "false": "Probing, asking for data, explaining guarantee, processing a refund already agreed."
  exemplos_fronteira:              # vão para o rotulador e para a documentação; NÃO vão ao Jev na v1
    - texto: "would you consider giving the product a bit more time?"
      esperado: "false"
      motivo: "sondagem sem proposta concreta"
  cortes:                          # calibrados no gabarito; definem as faixas
    alto: 0.85                     # noul: P(sim) ≥ 0,85 ou ≤ 0,15 → alta
    baixo: 0.65                    # entre 0,35 e 0,65 → indefinido; o resto → a_confirmar
  meta_acuracia: 0.95              # na faixa alta, contra o gabarito
  status: em_certificacao          # em_certificacao | certificada
  alimenta: [tentou_reter, rodadas, 1a_oferta, trajetoria_ofertas]
```

## Regras

1. Toda pergunta `choice` MUST ter uma opção `outro` ou `indefinido`, e as opções MUST ser mutuamente exclusivas (constituição, princípio III).
2. Uma `choice` tem no máximo 255 opções, e um `score` tem de 2 a 10 níveis (limite do Jev).
3. A instrução e os critérios vão em **inglês**, porque as conversas são em inglês e o Jev tem o inglês como língua primária. A documentação e os exemplos podem ser em português.
4. **Cálculo da faixa**:
   - **noul**: seja `c = max(P, 1−P)`. Se `c ≥ alto`, a faixa é `alta`. Se `c < baixo`, é `indefinido`. Caso contrário, é `a_confirmar`.
   - **choice e score**: é a mesma regra, usando o `confidence` devolvido pelo Jev.
5. **Qualquer mudança** em instrução, critério ou opção cria uma **versão nova do catálogo**. A pergunta alterada volta a `em_certificacao`, e as outras mantêm o status.
6. **Reprocessamento**: `motor reprocessar --pergunta B1 --desde AAAA-MM-DD` reclassifica só essa pergunta. As perguntas são independentes.
7. **Hierarquia**: o submotivo (C2) é condicional ao motivo. É uma pergunta `choice` por motivo, e o motor só usa a do motivo escolhido em C1.
