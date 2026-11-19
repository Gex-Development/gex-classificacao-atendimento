"""Gera catalogo/v3.2/ a partir do v3.1 publicado (spec 002, correções da validação; decisões do Gabriel em 02/10/2026).

- Sai: A8 (abertura para manter: vaga, 67% em alta, nenhuma regra depende dela), B5 (promessa fora da política: sem o
  playbook não há critério) e C3 (motivo real diferente: a trajetória do motivo já cobre).
- O resto fica igual ao v3.1.
Rodar: uv run python scripts/gera_catalogo_v32.py → uv run python -m motor catalogo validar v3.2
"""

from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
V31 = RAIZ / "catalogo/v3.1"
V32 = RAIZ / "catalogo/v3.2"
REMOVIDAS = {"A8", "B5", "C3"}


def main() -> None:
    V32.mkdir(exist_ok=True)
    for nome in ("bloco_a_cliente.yaml", "bloco_b_agente.yaml", "bloco_c_fechamento.yaml"):
        texto = (V31 / nome).read_text()
        cab = texto.split("\n", 1)[0].replace("v3.1", "v3.2") if texto.startswith("#") else ""
        itens = [q for q in yaml.safe_load(texto) if q["codigo"] not in REMOVIDAS]
        (V32 / nome).write_text(cab + "\n" + yaml.safe_dump(itens, allow_unicode=True, sort_keys=False, width=110))
    (V32 / "taxonomia_motivos.yaml").write_text((V31 / "taxonomia_motivos.yaml").read_text())
    m = yaml.safe_load((V31 / "manifesto.yaml").read_text())
    m.update({"versao": "v3.2", "data": "2026-10-02", "base": "v3.1", "mudancas": [
        "Saíram A8 (abertura para manter), B5 (promessa fora da política, volta quando houver playbook) e C3 (motivo real "
        "diferente: a trajetória do motivo cobre). Decisão do Gabriel em 02/10, depois da validação da spec 002."]})
    (V32 / "manifesto.yaml").write_text(yaml.safe_dump(m, allow_unicode=True, sort_keys=False, width=110))
    print("ok:", {n: len(yaml.safe_load((V32 / n).read_text())) for n in ("bloco_a_cliente.yaml", "bloco_b_agente.yaml",
                                                                          "bloco_c_fechamento.yaml")})


if __name__ == "__main__":
    main()
