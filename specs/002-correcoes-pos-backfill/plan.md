# Implementation Plan: Correções e otimização do motor depois do backfill

**Branch**: `002-correcoes-pos-backfill` | **Date**: 2026-10-01 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/002-correcoes-pos-backfill/spec.md`

## Summary

A feature corrige o que o backfill de 30 dias mostrou e baixa o custo, sem reler nenhuma mensagem dos 17 mil casos já processados:

1. **confiança gravada por indicador** numa tabela nova, no lugar do selo único;
2. **resultado do pedido de reembolso** confirmado pelo banco, ao lado do desfecho do dinheiro, que tem os valores renomeados;
3. **irritação de 0 a 10**;
4. **catálogo v3.1**, sem quatro perguntas e com a A7 reescrita e testada;
5. **fechamento sob demanda**, em duas leituras (motivo na hora, encerramento no fim);
6. **valor da oferta só quando muda**, e **contexto curto nas mensagens do agente**;
7. **custo medido por etapa**;
8. **ferramenta de calibração** do corte por pergunta.

A validação é no backfill local, com relatório de antes e depois e medição de custo num dia útil rodado do zero.

## A stack em linguagem simples

Nada muda na stack da 001. O motor continua em Python, lendo o Chatwoot (só leitura) e o lake, e gravando no banco `gex_atendimento`. A diferença é **o que** ele grava e **quando** ele chama as IAs:
- **Grava mais e melhor**: uma linha por indicador do caso, com a confiança daquele indicador, e o resultado do pedido de reembolso decidido pelo banco.
- **Chama menos**: o caso só é relido quando a releitura pode mudar o motivo; "por que perdeu" e satisfação são lidos uma vez, no fim; a oferta repetida não é lida de novo; mensagem de agente vai com o contexto curto.
- **Mede o que gasta**: cada etapa de cada ciclo registra custo, volume e tempo.

## Technical Context

**Language/Version**: Python 3.12 (uv), igual à 001

**Primary Dependencies**: as da 001 (SQLAlchemy/PyMySQL, psycopg, httpx, awswrangler, DuckDB + sqlglot no modo local, typer, pydantic-settings, PyYAML). Nenhuma dependência nova.

**Storage**: MySQL 8 `gex_atendimento` (local na validação, depois RDS); migrations goose 0011–0013. Lake via Athena ou DuckDB local (`LAKE_MODO`).

**Testing**: pytest (`tests/unit`, 198 testes hoje) + validação no backfill local (quickstart)

**Target Platform**: Mac local (Docker com os dois bancos) para validação; produção continua o plano da 001 (Docker/VPS, fora do escopo)

**Project Type**: motor batch (CLI) + banco analítico

**Performance Goals**: custo < US$ 2 por mil casos num dia útil (SC-005); motivo no mesmo ciclo da 1ª mensagem do cliente (SC-006); reprocessamento de 17 mil casos ≤ US$ 15 (SC-010) e sem Jev por mensagem

**Constraints**: ZDR em toda chamada externa; Chatwoot só leitura; nada de texto de conversa no banco ou no lake; reaproveitar as 1,49 mi marcas já gravadas; `reembolso_total` como tipo de oferta não pode ser renomeado

**Scale/Scope**: 17.214 casos reais, 145,7 mil mensagens, 24,8 mil ofertas no backfill; produção ~600 casos reais por dia

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Como a feature atende | Status |
|---|---|---|
| **I. Dinheiro vem do banco** | O resultado do pedido de reembolso só vira "manteve a compra" ou "manteve com desconto" com evento ou ausência confirmada no lake; o texto só define resultados provisórios. O valor ofertado (texto) não decide nada sozinho. | ✅ |
| **II. Nada é descartado** | As perguntas removidas da v3.1 mantêm as respostas antigas no banco (versão v3). Falhas do valor da oferta são reprocessadas. Casos sem leitura nova mantêm a anterior. | ✅ |
| **III. Sensor + Regras** | A confiança por indicador, a irritação e o resultado do reembolso são **regras** sobre as marcas e o banco. Nenhuma pergunta nova para o Jev. | ✅ |
| **IV. Confiança explícita e certificação** | A feature conserta o ponto mais fraco da 001: a faixa passa a ser por indicador, com o corte da própria pergunta, e o corte pode ser calibrado com rótulos (ferramenta + metadados). A certificação em si continua dependendo da emenda (fora do escopo). | ✅ |
| **V. Rastreabilidade** | `fct_caso_indicador` guarda a mensagem de origem e a versão; `ctl_ciclo_etapa` guarda o custo por etapa; a oferta reaproveitada aponta a extração original; o resultado do reembolso tem histórico. | ✅ |
| **VI. Classifica e mede, nunca age** | Nada age sobre cliente ou dinheiro. | ✅ |
| **VII. PII e segurança** | Nenhum dado novo com PII. A assinatura da oferta usa só números já mascarados. O modelo reserva tem ZDR validado. | ✅ |
| **VIII. UTC** | Datas novas em `*_utc`. A janela de 72 h é contada em UTC contra a carga do lake. | ✅ |
| **IX. Simplicidade com erro medido** | Cada corte tem medição antes e depois: releitura do motivo (≥ 97% igual), contexto curto (medido em 01/10), A7 (teste antes de publicar). Riscos aceitos registrados em `research.md`. A comparação de valor do aceite fica na regra mais simples (qualquer estorno parcial), com o diagnóstico dos 727 guardado. | ✅ |
| **X. Agnóstico de plataforma** | O resultado usa os eventos canônicos (`chargeback_*`, `alerta_chargeback`, `refund_*`) das três plataformas. | ✅ |

**Gate pré-desenho**: passou. **Gate pós-desenho** (depois de data-model e contratos): passou, sem violações a justificar.

## Project Structure

### Documentation (this feature)

```text
specs/002-correcoes-pos-backfill/
├── plan.md              # este arquivo
├── research.md          # decisões R1–R14 e riscos aceitos
├── data-model.md        # migrations 0011–0013, tabelas e colunas novas, precedência do resultado
├── quickstart.md        # validação no backfill local
├── contracts/
│   ├── indicadores-caso.md   # indicadores com confiança, resultado do reembolso, desfecho renomeado
│   └── cli.md                # comandos novos
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
db/migrations/
├── 0011_desfecho_resultado.sql   # renomeia desfecho; resultado do reembolso; colunas de leitura
├── 0012_caso_indicador.sql       # fct_caso_indicador
└── 0013_custo_etapa_corte.sql    # ctl_ciclo_etapa; metadados de corte em cat_pergunta; parâmetros

catalogo/v3.1/                    # gerado por scripts/gera_catalogo_v3.py (versão v3.1)
catalogo/v3-rascunho/taxonomia_motivos.yaml   # fonte; fusão de submotivos revisada junto com o Gabriel

motor/
├── extrato.py                    # monta indicadores, irritação, resultado do reembolso; nomes novos do desfecho
├── indicadores.py                # NOVO: regras de agregação (max_sim, 1ª oferta, última mensagem, irritação)
├── regras/
│   ├── dinheiro.py               # nomes novos do desfecho (não tocar tipos de oferta)
│   ├── resultado_reembolso.py    # NOVO: precedência banco > texto, janela de 72 h, frescor do lake
│   ├── coerencia.py, devolucao.py  # nomes novos do desfecho
│   └── negociacao.py             # sem mudança de nomes (reembolso_total = tipo de oferta)
├── fechamento.py                 # duas leituras: motivo (C1, C3, C2) e encerramento (C5, C13); grava faixas
├── pipeline.py                   # regra de releitura (FR-019/020); etapa nova "encerramento"; custo por etapa
├── ciclo.py                      # registra ctl_ciclo_etapa; lê o frescor do lake uma vez por ciclo
├── sensor/
│   ├── etapa.py                  # contexto das últimas 10 mensagens nas mensagens do agente
│   └── valor_oferta.py           # assinatura da oferta, reaproveitamento, restocking, nova tentativa + reserva
├── identificacao/extracao.py     # modelo reserva para JSON inválido
├── fontes/sql/pedido_destino.sql # CASE com nomes novos
├── calibracao.py                 # NOVO: acerto por faixa e sugestão de corte
├── gabarito.py                   # NOVO: importar rótulos do Rotulador para fct_gabarito
└── __main__.py                   # comandos do contracts/cli.md

motor/consultas/fila_devolucao.sql  # nomes novos do desfecho
scripts/reprocessa_002.py         # reprocessamento em etapas (R14)
scripts/relatorio_antes_depois.py # relatório da US8

specs/001-classificacao-atendimentos/  # atualizar: data-model (desfecho, irritação 0–10), contrato da gold, spec FR da irritação
docs/consultas/visao_geral.sql    # consultas A/B/C com indicadores e resultado do reembolso

tests/unit/
├── test_indicadores.py           # max_sim, nao_se_aplica, 1ª oferta, irritação
├── test_resultado_reembolso.py   # precedência, janela 72 h, lake atrasado, disputa depois do parcial
├── test_dinheiro.py              # nomes novos + tipo de oferta intacto
├── test_fechamento_demanda.py    # regras de releitura e de encerramento
├── test_valor_oferta.py          # assinatura, reaproveitamento, restocking
└── test_calibracao.py
```

**Structure Decision**: mesmo projeto e mesmos módulos da 001. Três módulos novos pequenos (`indicadores.py`, `regras/resultado_reembolso.py`, `calibracao.py`) para manter as regras novas testáveis isoladas; o resto é mudança pontual nos arquivos existentes.

## Fases de entrega

| Fase | Entrega | Depende de | Validação |
|---|---|---|---|
| **0. Base** | migrations 0011–0013; nomes novos do desfecho (código, SQL, consultas, contrato da gold); testes do desfecho | — | migration no banco local; tipo de oferta intacto |
| **1. Indicadores e irritação (US1, US3)** | `indicadores.py`, gravação em `fct_caso_indicador`, irritação 0–10 | 0 | testes + 20 casos à mão |
| **2. Resultado do reembolso (US2)** | `resultado_reembolso.py`, frescor do lake | 0 | testes + 35 casos |
| **3. Catálogo v3.1 (US4)** | prova da A7, gerador, publicação; fusão de submotivos revisada junto com o Gabriel | — | prova da A7 (SC-008) |
| **4. Custo (US5, US7)** | fechamento em duas leituras + regra de releitura + etapa encerramento; valor da oferta (assinatura, restocking, reserva); contexto curto do agente; `ctl_ciclo_etapa` | 1, 3 | dia útil do zero (SC-005/006/007) |
| **5. Calibração (US6)** | `calibracao.py`, importador do rotulador, metadados no catálogo | 3 | aplica onde houver ≥ 50 rótulos |
| **6. Reprocessamento e relatório (US8)** | `reprocessa_002.py` com `--limite`, relatório antes/depois | 0–5 | quickstart completo |

As fases 1, 2 e 3 são independentes entre si e podem andar em paralelo depois da fase 0.

## Complexity Tracking

Sem violações da constituição a justificar. Duas escolhas que acrescentam estrutura, registradas por clareza:

| Escolha | Por que é necessária | Alternativa mais simples rejeitada porque |
|---|---|---|
| Tabela nova `fct_caso_indicador` (formato longo) | o filtro do dashboard é por indicador, e os indicadores mudam a cada versão do catálogo | colunas no Extrato exigiriam migration a cada pergunta nova; JSON não tem índice |
| Etapa nova `encerramento` no pipeline | "por que perdeu" e satisfação só fazem sentido no fim do caso, e um caso que encerra por tempo não recebe mensagem nova para ser "tocado" | rodar no fechamento de cada mensagem foi justamente o que gerou 62% do custo |
