"""Pares de submotivo que o Jev confunde (T049; FR-028; research R13) — material para a revisão COM o Gabriel.

Lê a distribuição completa do submotivo (C2) gravada no reprocessamento (`legado/prova/c2_reprocesso_002.jsonl`,
sem texto). Para cada caso: 1ª e 2ª opção e a margem entre elas. Um par "disputado" é margem < 0,3; entra na lista
com frequência ≥ 5. Nada é fundido aqui: a decisão é na revisão.
Saída: `legado/prova/pares_submotivo.json` e `docs/taxonomia/2026-10-01-pares-submotivo.md`.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

ENTRADA = Path("legado/prova/c2_reprocesso_002.jsonl")
SAIDA = Path("legado/prova/pares_submotivo.json")
DOC = Path("docs/taxonomia/2026-10-01-pares-submotivo.md")
MARGEM, FREQ = 0.3, 5


def main() -> None:
    vistos: dict[int, dict] = {}
    for linha in ENTRADA.read_text().splitlines():
        r = json.loads(linha)
        if r.get("C2") and r["C2"].get("probs"):
            vistos[r["caso"]] = r  # a última leitura do caso vale
    por_motivo: dict[str, Counter] = defaultdict(Counter)
    tot = Counter()
    baixa = Counter()
    for r in vistos.values():
        c2 = r["C2"]
        motivo = (r.get("C1") or {}).get("resp") or c2["cod"]
        p = sorted(c2["probs"].items(), key=lambda kv: -kv[1])
        tot[motivo] += 1
        if (c2.get("conf") or 0) < 0.85:
            baixa[motivo] += 1
        if len(p) > 1 and p[0][1] - p[1][1] < MARGEM:
            par = tuple(sorted((p[0][0], p[1][0])))
            por_motivo[motivo][par] += 1
    pares = [{"motivo": m, "par": list(par), "casos": n, "pc_do_motivo": round(n / tot[m], 4)}
             for m, cont in por_motivo.items() for par, n in cont.items() if n >= FREQ]
    pares.sort(key=lambda x: -x["casos"])
    resumo = {"casos_com_submotivo": len(vistos), "por_motivo": {m: {"casos": tot[m], "fora_da_alta": baixa[m]}
                                                                 for m in tot}, "pares": pares}
    SAIDA.write_text(json.dumps(resumo, ensure_ascii=False, indent=1))
    linhas = ["# Pares de submotivo que o Jev confunde (para revisar juntos)", "",
              "Reprocessamento da spec 002, catálogo v3.1: " + f"{len(vistos):,}".replace(",", ".") + " casos com submotivo. "
              + f"Um par entra aqui quando a 1ª e a 2ª opção ficam a menos de {MARGEM:.1f} de distância ".replace(".", ",")
              + f"em pelo menos {FREQ} casos. **Nada foi fundido**: a decisão (fundir, regra de fronteira ou manter) é na "
              "revisão com o Gabriel (FR-028).",
              "", "| Motivo | Par disputado | Casos | % do motivo |", "|---|---|---|---|"]
    linhas += [f"| {p['motivo']} | {p['par'][0]} × {p['par'][1]} | {p['casos']} | {100 * p['pc_do_motivo']:.1f}% |".replace(".", ",")
               for p in pares]
    linhas += ["", "## Submotivo fora da faixa alta, por motivo", "", "| Motivo | Casos | Fora da alta |", "|---|---|---|"]
    linhas += [f"| {m} | {tot[m]} | {baixa[m]} ({100 * baixa[m] / tot[m]:.0f}%) |" for m, _ in tot.most_common()]
    DOC.parent.mkdir(parents=True, exist_ok=True)
    DOC.write_text("\n".join(linhas) + "\n")
    print(f"{len(vistos)} casos · {len(pares)} pares com ≥ {FREQ} casos → {DOC}")


if __name__ == "__main__":
    main()
