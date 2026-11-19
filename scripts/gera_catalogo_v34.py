"""Gera catalogo/v3.4/ a partir do v3.3 (revisão caso a caso, decisões do Gabriel em 01/10/2026; docs/revisao-casos/casos.md).

- C6 (caso 002): quem COMPROU os frascos ou o produto a mais que o vídeo sugeriu e reclama dessa compra ou da cobrança é
  Cobrança & Preço / Upsell. Confiança & Fraude fica para quem desistiu por causa do vídeo SEM ter comprado a mais.
  Vale para a marca por mensagem (A12) e para o motivo do caso (C1).
- C7 item 1 (caso 002): "informou devolução" (A10) é só quem diz que JÁ mandou de volta ou dá rastreio/RMA. Intenção,
  plano ou ameaça de devolver ("I am returning", "I will return") é "não".
- C7 item 3 (caso 002): "não reconhece a compra" (A7) — confuso com upsell, frascos ou produtos a mais, mas reconhece que
  comprou = "não".
"""

from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
V33, V34 = RAIZ / "catalogo/v3.3", RAIZ / "catalogo/v3.4"

CONFIANCA = "Confiança & Fraude"
COBRANCA = "Cobrança & Preço"
ARREPENDIMENTO = "Arrependimento (motivo pessoal)"


def troca(texto: str, velho: str, novo: str) -> str:
    assert texto.count(velho) == 1, (velho[:60], texto.count(velho))
    return texto.replace(velho, novo)


def motivos(crit: dict) -> dict:
    """Critérios de motivo (A12 e C1 usam o mesmo texto)."""
    crit[CONFIANCA] = troca(
        crit[CONFIANCA],
        "Also this: gave up right after buying because the video then said to take 2-3 doses a day or to buy more "
        "bottles (the offer changed after the purchase), even without calling it a lie.",
        "Also this: gave up right after buying because the video then said to take 2-3 doses a day or to buy more "
        "bottles (the offer changed after the purchase), WITHOUT having bought the extra bottles, even without calling "
        "it a lie.")
    crit[CONFIANCA] = troca(
        crit[CONFIANCA],
        "NOT this: says they never ordered",
        "NOT this: the customer DID buy the extra bottles or product the video or order page suggested and complains "
        "about that purchase, the quantity or the charge, even if they say the video or the offer was confusing "
        "(Cobrança / Upsell) · says they never ordered")
    crit[COBRANCA] = troca(
        crit[COBRANCA],
        "Also this: even if the customer calls it a scam, fraud or theft BECAUSE of this charge.",
        "Also this: even if the customer calls it a scam, fraud or theft BECAUSE of this charge · bought the extra "
        "bottles because the video or the order page suggested it (for example, that older people should take more) "
        "and now contests that purchase or the amount, even if they say the video was confusing.")
    crit[ARREPENDIMENTO] = troca(
        crit[ARREPENDIMENTO],
        "gave up because, right after buying, the video said to take more doses a day or buy more bottles (Confiança)",
        "gave up because, right after buying, the video said to take more doses a day or buy more bottles (Confiança "
        "if they did not buy the extra; Cobrança if they bought it and contest it)")
    return crit


A7_INSTRUCAO_EXTRA = (" Being confused by an upsell, the number of bottles or extra products while acknowledging the "
                      "purchase is NOT this.")
A7_FALSO_EXTRA = (" Confused by an upsell, the number of bottles or extra products, but acknowledges having bought = "
                  "false.")
A10_INSTRUCAO = ("Read the conversation for context, then judge ONLY the customer message marked TARGET. Does the customer "
                 "say they ALREADY sent the product back, or give a return tracking number or an RMA? Saying they WILL "
                 "return it, want to return it, are going to return it or threaten to return it is NOT this.")
A10_CRITERIOS = {
    "true": "Says the product was already sent back, or gives a return tracking number or an RMA.",
    "false": ("Only intends, plans, wants or threatens to return (\"I am returning all 3 orders\", \"I will send it "
              "back\", \"I want to return it\"), asks how to return, or gives no return information."),
}
C1_INSTRUCAO_VELHA = ("Two things ARE Confiança's own causes, not reactions: the ad, video or pitch lied or changed after "
                      "the purchase (bait and switch, 3 doses a day, buy more bottles),")
C1_INSTRUCAO_NOVA = ("Two things ARE Confiança's own causes, not reactions: the ad, video or pitch lied or changed after "
                     "the purchase (bait and switch, 3 doses a day, buy more bottles) when the customer did NOT buy the "
                     "extra (if they bought the extra bottles the video pushed and contest that purchase or charge, it is "
                     "Cobrança / Upsell),")


def main() -> None:
    V34.mkdir(exist_ok=True)
    for nome in ("bloco_a_cliente.yaml", "bloco_b_agente.yaml", "bloco_c_fechamento.yaml"):
        texto = (V33 / nome).read_text()
        cab = texto.split("\n", 1)[0].replace("v3.3", "v3.4") if texto.startswith("#") else ""
        itens = yaml.safe_load(texto)
        for q in itens:
            if q["codigo"] in ("A12", "C1"):
                q["criterios"] = motivos(q["criterios"])
            if q["codigo"] == "C1":
                q["instrucao"] = troca(q["instrucao"], C1_INSTRUCAO_VELHA, C1_INSTRUCAO_NOVA)
            if q["codigo"] == "A7":
                q["instrucao"] += A7_INSTRUCAO_EXTRA
                q["criterios"]["false"] += A7_FALSO_EXTRA
            if q["codigo"] == "A10":
                q["instrucao"], q["criterios"] = A10_INSTRUCAO, dict(A10_CRITERIOS)
        (V34 / nome).write_text(cab + "\n" + yaml.safe_dump(itens, allow_unicode=True, sort_keys=False, width=110))
    (V34 / "taxonomia_motivos.yaml").write_text((V33 / "taxonomia_motivos.yaml").read_text())
    m = yaml.safe_load((V33 / "manifesto.yaml").read_text())
    m.update({"versao": "v3.4", "data": "2026-10-01", "base": "v3.3", "mudancas": [
        "C6: comprou o que o vídeo sugeriu e contesta = Cobrança & Preço / Upsell; Confiança & Fraude só sem a compra a "
        "mais (A12 e C1). Caso 002 da revisão caso a caso.",
        "C7: A10 só com devolução feita (rastreio, RMA); intenção de devolver = não. A7: confuso com upsell mas "
        "reconhece a compra = não. Caso 002. Decisões do Gabriel em 01/10."]})
    (V34 / "manifesto.yaml").write_text(yaml.safe_dump(m, allow_unicode=True, sort_keys=False, width=110))
    print("ok")


if __name__ == "__main__":
    main()
