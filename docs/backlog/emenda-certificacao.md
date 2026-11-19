# Proposta de emenda: certificação viável (princípio IV da constituição)

**Status:** **aprovada pelo Gabriel em 07/10/2026** e incorporada à constituição 1.2.0 (princípio IV, "Escopo e amostra da certificação"); nas perguntas sim/não, 25 "sim" + 25 "não". Spec 001 SC-005 atualizada.

## Problema

- A regra atual pede ~200 rótulos humanos por pergunta antes de certificar.
- O catálogo tem ~40 perguntas (A1–A13, B1–B8, C1–C13), ou seja, ~8.000 rótulos. Humanamente inviável.

## Proposta

1. **Certificar só as perguntas que alimentam o dashboard principal** (~8): pediu reembolso, fez oferta, tipo de oferta, aceitou, motivo, submotivo, ameaçou disputa e acusou golpe. As demais ficam com o aviso "em certificação" até alguém precisar delas.
2. **Medir só a faixa de confiança alta**, que é a que acende indicador: **50 casos sorteados por pergunta**.
   - 50/50 certos: acerto ≥ ~93% (95% de confiança).
   - 48/50: ≥ ~87%.
3. **Revisão no esquema "bater o olho"**: o sistema sugere e o humano confirma ou corrige (como na leva 3 do Rotulador de Motivo).
4. **Aproveitar os rótulos que já existem** (ex.: 148 mensagens de "fez oferta?", 30 de "pediu reembolso", 39 de motivo).
5. **Total estimado:** ~400 revisões, 1 a 1,5 h espalhadas.

## Também anotado (decisão de 30/09)

- **IA de desempate** (Claude Opus via OpenRouter com ZDR) para os casos em dúvida: **não institucionalizar agora**. Foi teste. Medido nos 39 rótulos de casos difíceis:
  - motivo: IA 79% × Jev 59%;
  - motivo + submotivo: IA 78% × Jev 49%.
- Reavaliar depois do reprocessamento v3 + backfill, olhando o volume de casos em dúvida.
- Script: `motor/prova/rotulador_ia.py`.
