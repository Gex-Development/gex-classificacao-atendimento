"""Medição provisória do lado do cliente e do motivo contra os 30 rótulos antigos do Gabriel.

⚠️ Referência provisória: os rótulos antigos usam a taxonomia anterior; motivo e submotivo passarão por
rechecagem humana com a taxonomia atual (pendência registrada no manifesto do catálogo v2).
"""

import json
from collections import Counter

from motor.config import RAIZ
from motor.fechamento import fechar
from motor.prova.dataset import carregar
from motor.prova.por_mensagem import CACHE

SAIDA = RAIZ / "legado/prova/resultado_cliente_motivo.json"


def main() -> None:
    cache = json.loads(CACHE.read_text())
    casos = [c for c in carregar() if c.rotulo_conversa]
    pediu = [0, 0]
    motivo = [0, 0]
    confusao = Counter()
    custo = 0.0
    detalhes = []
    for c in casos:
        g = c.rotulo_conversa
        ps = [(cache.get(f"{c.conv}-{i}", {}).get("A2") or {}).get("p") or 0
              for i, m in enumerate(c.msgs) if m.autor == "cliente"]
        p_msg = any(p >= 0.5 for p in ps)
        if g.get("pediu") in ("sim", "nao"):
            pediu[0] += int(p_msg == (g["pediu"] == "sim"))
            pediu[1] += 1
        res, cst = fechar(c.msgs, c.canal or "email", None, int(c.conv))
        custo += cst
        ok = res["cd_motivo_principal"] == g.get("motivo")
        motivo[0] += int(ok)
        motivo[1] += 1
        if not ok:
            confusao[(g.get("motivo"), res["cd_motivo_principal"])] += 1
        detalhes.append({"conv": c.conv, "gab": g.get("motivo"), "jev": res["cd_motivo_principal"],
                         "sub_gab": g.get("submotivo"), "sub_jev": res["cd_submotivo"]})
    print(f"pediu reembolso (qualquer mensagem do cliente): {pediu[0]}/{pediu[1]} = {pediu[0]/pediu[1]:.0%}")
    print(f"motivo principal (fechamento):                  {motivo[0]}/{motivo[1]} = {motivo[0]/motivo[1]:.0%}")
    print("divergências de motivo (rótulo antigo → Jev):")
    for (a, b), n in confusao.most_common():
        print(f"  {n}× {a} → {b}")
    print(f"custo: US$ {custo:.4f}")
    SAIDA.write_text(json.dumps({"pediu": pediu, "motivo": motivo, "detalhes": detalhes}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
