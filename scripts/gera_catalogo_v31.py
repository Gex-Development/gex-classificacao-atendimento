"""Gera catalogo/v3.1/ a partir do catálogo v3 PUBLICADO (feature 002, US4; decisões do Gabriel em 01/10/2026).

- Sai: A1 (intenção da mensagem), B6 (respondeu o perguntado), B7 (tom do agente), C4 (era salvável).
- A7 reescrita: só "não fez ou não autorizou a compra"; suspeita de golpe sem negar a compra fica com a A13.
- Ficam: A8, A9, B5, B8 e todo o resto, sem mudança (inclusive cortes, todos no padrão 0,85/0,65).
Rodar: uv run python scripts/gera_catalogo_v31.py → uv run python -m motor catalogo validar v3.1
"""

from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
V3 = RAIZ / "catalogo/v3"
V31 = RAIZ / "catalogo/v3.1"
REMOVIDAS = {"A1", "B6", "B7", "C4"}

A7_INSTRUCAO = (
    "Read the conversation for context, then judge ONLY the customer message marked TARGET. Does the customer say "
    "they did NOT make or did NOT authorize this purchase (they do not recognize the order or the charge, someone "
    "else used their card, they deny having bought it)? Calling the product, the ad or the company a scam while "
    "acknowledging they bought it is NOT this (that is a separate question)."
)
A7_CRITERIOS = {
    "true": "Says they did not make or did not authorize the purchase/charge: does not recognize the order, a third "
            "party used their card, or denies having bought it.",
    "false": "Acknowledges the purchase (even if they call it a scam, complain, or want a refund), or says nothing "
             "about recognizing it.",
}


def _dump(path: Path, cabecalho: str, itens: list) -> None:
    path.write_text(cabecalho + "\n" + yaml.safe_dump(itens, allow_unicode=True, sort_keys=False, width=110))


def _bloco(nome: str) -> list[dict]:
    return yaml.safe_load((V3 / nome).read_text())


def main() -> None:
    V31.mkdir(exist_ok=True)
    a = [q for q in _bloco("bloco_a_cliente.yaml") if q["codigo"] not in REMOVIDAS]
    for q in a:
        if q["codigo"] == "A7":
            q["instrucao"] = A7_INSTRUCAO
            q["criterios"] = A7_CRITERIOS
            q["alimenta"] = ["compra_nao_reconhecida"]
            q["status"] = "em_certificacao"
    b = [q for q in _bloco("bloco_b_agente.yaml") if q["codigo"] not in REMOVIDAS]
    c = [q for q in _bloco("bloco_c_fechamento.yaml") if q["codigo"] not in REMOVIDAS]
    _dump(V31 / "bloco_a_cliente.yaml", "# Bloco A — perguntas por mensagem do CLIENTE (v3.1: sem A1; A7 reescrita)", a)
    _dump(V31 / "bloco_b_agente.yaml", "# Bloco B — perguntas por mensagem do AGENTE (v3.1: sem B6 e B7)", b)
    _dump(V31 / "bloco_c_fechamento.yaml", "# Bloco C — fechamento do caso (v3.1: sem C4)", c)
    (V31 / "taxonomia_motivos.yaml").write_text((V3 / "taxonomia_motivos.yaml").read_text())
    m = yaml.safe_load((V3 / "manifesto.yaml").read_text())
    manifesto = {
        "versao": "v3.1", "data": "2026-10-01", "autor": "Gabriel (régua) + Claude", "taxonomia": m.get("taxonomia"),
        "base": "v3",
        "mudancas": [
            "Saíram A1 (intenção da mensagem), B6 (respondeu o perguntado), B7 (tom do agente) e C4 (era salvável): "
            "subjetivas demais ou sem uso em indicador (spec 002, FR-014).",
            "A7 reescrita: só 'não fez ou não autorizou a compra'; golpe/fraude sem negar a compra fica com a A13 "
            "(FR-015). Testada no Jev antes de publicar (FR-016).",
        ],
        "pendente": ["Certificação (emenda em docs/backlog/emenda-certificacao.md).",
                     "Revisão de submotivos com o Gabriel (FR-028)."],
    }
    (V31 / "manifesto.yaml").write_text(yaml.safe_dump(manifesto, allow_unicode=True, sort_keys=False, width=110))
    print(f"ok: {len(a)} A · {len(b)} B · {len(c)} C")


if __name__ == "__main__":
    main()
