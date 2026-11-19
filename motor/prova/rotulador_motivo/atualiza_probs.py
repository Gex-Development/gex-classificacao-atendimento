"""Atualiza as probabilidades do Jev nos casos já traduzidos do rotulador, após nova rodada de `taxonomia_jev.py`.

Mantém os mesmos casos (os rótulos do Gabriel continuam valendo) e recalcula a disputa e o tamanho de cada dúvida;
caso que deixou de ser ambíguo na nova lista fica marcado como `resolvido` (o Gabriel só confirma).
"""

import json
from collections import Counter

import yaml

from motor.config import RAIZ
from motor.prova.rotulador_motivo.gera_ambiguos import JEV as JEV_SEM_FICHA, _probs, _top

# configuração-alvo: o Jev lendo a Ficha do Pedido (30/09); sem o arquivo, cai na rodada sem Ficha
JEV = RAIZ / "legado/prova/taxonomia_jev_ficha.json"
JEV = JEV if JEV.exists() else JEV_SEM_FICHA

DADOS = RAIZ / "legado/prova/rotulador_motivo_dados.json"
TAXO = RAIZ / "catalogo/v3-rascunho/taxonomia_motivos.yaml"


def main() -> None:
    rs = {str(r["caso"]): r for r in json.loads(JEV.read_text())["casos"]}
    amb = lambda r: r["C1v3"]["conf"] < 0.65 or r["C1v3"]["margem"] < 0.3  # noqa: E731
    par = lambda r: tuple(sorted(k for k, _ in _top(r["C1v3"]["p"])[:2]))  # noqa: E731
    cont = Counter(par(r) for r in rs.values() if amb(r))
    rank = {p: i + 1 for i, (p, _) in enumerate(cont.most_common())}
    d = json.loads(DADOS.read_text())
    d["lista"] = yaml.safe_load(TAXO.read_text())["versao"]
    for c in d["casos"]:
        r = rs[c.get("caso_atual") or c["caso"]]  # caso fundido: probabilidades do caso atual
        t = _top(r["C1v3"]["p"])
        c["probs"] = _probs(r)
        c["disputa"] = [[t[0][0], round(t[0][1], 2)], [t[1][0], round(t[1][1], 2)]]
        c["resolvido"] = not amb(r)
        c["conf"] = round(r["C1v3"]["conf"], 2)
        c["par"], c["qt_par"], c["rank_par"] = list(par(r)), cont.get(par(r), 0), rank.get(par(r))
    DADOS.write_text(json.dumps(d, ensure_ascii=False))
    print(f"{len(d['casos'])} casos; {sum(c['resolvido'] for c in d['casos'])} deixaram de ser ambíguos na {d['lista']}")


if __name__ == "__main__":
    main()
