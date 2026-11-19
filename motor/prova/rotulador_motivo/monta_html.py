"""Monta o HTML do Rotulador de Motivo: dados (legado/) + taxonomia v3 rascunho → legado/rotulador_motivo.html."""

import json

import yaml

from motor.config import RAIZ

DADOS = RAIZ / "legado/prova/rotulador_motivo_dados.json"
TAXO = RAIZ / "catalogo/v3-rascunho/taxonomia_motivos.yaml"
SAIDA = RAIZ / "legado/rotulador_motivo.html"


def main() -> None:
    d = json.loads(DADOS.read_text())
    t = yaml.safe_load(TAXO.read_text())
    taxo = [{"codigo": m["codigo"], "nome": m["nome"], "definicao_pt": m.get("definicao_pt", ""),
             "submotivos": [{"codigo": s["codigo"], "nome": s["nome"], "definicao_pt": s.get("definicao_pt", "")}
                            for s in m.get("submotivos") or []]} for m in t["motivos"]]
    casos = []
    for c in d["casos"]:
        casos.append({"caso": c["caso"], "display": c["display"], "canal": c["canal"], "qt_conversas": c["qt_conversas"],
                      "qt_msgs_total": c["qt_msgs_total"], "mostra": c["jev"] is not None,
                      # a classificação v2 vai para todos, mas na metade "cega" só aparece depois do rótulo
                      "jev_v2": c["jev_oculto"], "msgs": c["msgs"],
                      **{k: c[k] for k in ("disputa", "probs", "par", "qt_par", "rank_par", "resolvido", "conf", "ficha", "ia", "diverge", "sugestao") if k in c}})
    # 80/20: casos em dúvida primeiro (pela dúvida mais frequente), depois os que o Jev já decide (Gabriel, 30/09)
    # ordem FIXA depois da 1ª montagem (o Gabriel se guia pelo nº do caso): grava `ordem` no arquivo de dados uma vez
    if not all("ordem" in c for c in d["casos"]):
        casos.sort(key=lambda c: (bool(c.get("resolvido")), c.get("rank_par") or 999))
        ordem = {c["caso"]: i for i, c in enumerate(casos)}
        for c in d["casos"]:
            c["ordem"] = ordem[c["caso"]]
        DADOS.write_text(json.dumps(d, ensure_ascii=False))
    pos = {c["caso"]: c["ordem"] for c in d["casos"]}
    casos.sort(key=lambda c: pos[c["caso"]])
    dados = {"versao": d["versao"], "modo": d.get("modo"), "lista": d.get("lista"), "taxo_versao": str(t.get("versao", "v3-rascunho")), "casos": casos}
    html = (RAIZ / "motor/prova/rotulador_motivo/template.html").read_text()
    html = html.replace("__DADOS__", json.dumps(dados, ensure_ascii=False).replace("</", "<\\/"))
    html = html.replace("__TAXO__", json.dumps(taxo, ensure_ascii=False).replace("</", "<\\/"))
    SAIDA.write_text(html.replace("\ufffd", ""))  # caracteres quebrados que já vêm do Chatwoot
    print(f"{len(casos)} casos, {len(taxo)} motivos → {SAIDA} ({len(html)//1024} KB)")


if __name__ == "__main__":
    main()
