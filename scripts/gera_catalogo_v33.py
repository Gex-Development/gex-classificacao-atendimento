"""Gera catalogo/v3.3/ a partir do v3.2 (spec 002, correções da validação; decisão do Gabriel em 02/10/2026).

C5 ("por que perdeu") passa a ser lida só quando o dinheiro voltou e sem as respostas que agora saem por regra
(já tinha disputa, demorou a responder, não ofertou; ver motor/regras/por_que_perdeu.py). O Jev decide só entre
problema real, irredutível, oferta fraca, ofertou tarde e outro. As definições curtas são as mesmas da v3.
"""

from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
V32, V33 = RAIZ / "catalogo/v3.2", RAIZ / "catalogo/v3.3"
C5_INSTRUCAO = ("Read the WHOLE case (all conversations and the case timeline). The customer got money back (refund or "
                "payment dispute). Why did we lose this customer? Choose the main cause.")
C5_CRITERIOS = {
    "problema_real": "Real problem not solved.",
    "irredutivel": "Customer would not accept anything.",
    "oferta_fraca": "Offer was too weak.",
    "ofertou_tarde": "Offer came late.",
    "outro": "Other.",
}


def main() -> None:
    V33.mkdir(exist_ok=True)
    for nome in ("bloco_a_cliente.yaml", "bloco_b_agente.yaml", "bloco_c_fechamento.yaml"):
        texto = (V32 / nome).read_text()
        cab = texto.split("\n", 1)[0].replace("v3.2", "v3.3") if texto.startswith("#") else ""
        itens = yaml.safe_load(texto)
        for q in itens:
            if q["codigo"] == "C5":
                q["instrucao"], q["criterios"] = C5_INSTRUCAO, C5_CRITERIOS
        (V33 / nome).write_text(cab + "\n" + yaml.safe_dump(itens, allow_unicode=True, sort_keys=False, width=110))
    (V33 / "taxonomia_motivos.yaml").write_text((V32 / "taxonomia_motivos.yaml").read_text())
    m = yaml.safe_load((V32 / "manifesto.yaml").read_text())
    m.update({"versao": "v3.3", "data": "2026-10-02", "base": "v3.2", "mudancas": [
        "C5 (por que perdeu): só quando o dinheiro voltou; já tinha disputa, demorou a responder e não ofertou saem por "
        "regra (motor/regras/por_que_perdeu.py). Decisão do Gabriel em 02/10."]})
    (V33 / "manifesto.yaml").write_text(yaml.safe_dump(m, allow_unicode=True, sort_keys=False, width=110))
    print("ok")


if __name__ == "__main__":
    main()
