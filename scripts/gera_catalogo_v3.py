"""Gera catalogo/v3/ a partir do v2 + taxonomia v3 (catalogo/v3-rascunho/taxonomia_motivos.yaml) + A13.

Decisões do Gabriel em 29–30/09 (docs/taxonomia/2026-09-29-analise-e-proposta-v3.md):
- C1 (motivo) com os 15 motivos da v3, instrução com as regras gerais e o uso do order_summary (Ficha + histórico);
- um C2_<slug> por motivo com ≥ 2 submotivos (critério = criterio_en de cada submotivo);
- A12 (motivo declarado por mensagem) com os mesmos motivos da v3;
- A13 "acusou de golpe/fraude" (tom separado do motivo);
- blocos A/B e C3, C4, C5, C13 iguais ao v2.
A opção de fallback se chama `outro` (o motivo "Outro" e o submotivo "Outro ..." de cada motivo), exigência do loader.
Rodar: uv run python scripts/gera_catalogo_v3.py  →  uv run python -m motor catalogo validar v3
"""

from pathlib import Path

import yaml

from motor.fechamento import _slug
from motor.identificacao.resumo_pedido import FRASE_ORDER_SUMMARY

RAIZ = Path(__file__).resolve().parent.parent
V2 = RAIZ / "catalogo/v2"
V3 = RAIZ / "catalogo/v3"
RASCUNHO = RAIZ / "catalogo/v3-rascunho"
FECHO = "Read the WHOLE case (all conversations and the case timeline). "


def _txt(s: str) -> str:
    return " ".join(str(s).split())


def dump(path: Path, cabecalho: str, itens) -> None:
    path.write_text(cabecalho + "\n" + yaml.safe_dump(itens, allow_unicode=True, sort_keys=False, width=110))


def _chave_motivo(m: dict) -> str:
    return "outro" if m["codigo"] == "outro" else m["nome"]


def _chave_sub(s: dict) -> str:
    return "outro" if s["codigo"] == "outro" else s["nome"]


def main() -> None:
    V3.mkdir(exist_ok=True)
    t = yaml.safe_load((RASCUNHO / "taxonomia_motivos.yaml").read_text())
    regras = " ".join(_txt(v) for v in (t.get("regras_gerais") or {}).values())
    motivos = {_chave_motivo(m): _txt(m["criterio_en"]) for m in t["motivos"]}

    # ---------- bloco A: v2 + A12 com os motivos v3 + A13
    bloco_a = yaml.safe_load((V2 / "bloco_a_cliente.yaml").read_text())
    for q in bloco_a:
        if q["codigo"] == "A12":
            q["criterios"] = {**motivos, "nenhum": "This message declares no reason (greeting, data, 'ok', answer to an offer)."}
            q["status"] = "em_certificacao"
    a13 = yaml.safe_load((RASCUNHO / "pergunta_acusou_golpe.yaml").read_text())[0]
    a13["status"] = "em_certificacao"
    bloco_a = [q for q in bloco_a if q["codigo"] != "A13"] + [a13]
    dump(V3 / "bloco_a_cliente.yaml", "# Bloco A — perguntas por mensagem do CLIENTE (v3: A12 com motivos v3; A13 nova)", bloco_a)

    # ---------- bloco B: igual ao v2
    (V3 / "bloco_b_agente.yaml").write_text((V2 / "bloco_b_agente.yaml").read_text())

    # ---------- bloco C: C1 e C2_* novos; C3, C4, C5, C13 do v2
    v2c = {q["codigo"]: q for q in yaml.safe_load((V2 / "bloco_c_fechamento.yaml").read_text())}
    base = {"cortes": {"alto": 0.85, "baixo": 0.65}, "meta_acuracia": 0.90, "status": "em_certificacao"}
    bloco_c = [{"codigo": "C1", "bloco": "C_fechamento", "tipo": "choice",
                "instrucao": FECHO + _txt(t["instrucao_c1_en"]) + " " + regras + " " + FRASE_ORDER_SUMMARY,
                "criterios": motivos, **base, "meta_acuracia": 0.85, "alimenta": ["motivo_principal"]}]
    for m in t["motivos"]:
        subs = m.get("submotivos") or []
        if len(subs) < 2 or m["codigo"] == "outro":
            continue
        bloco_c.append({"codigo": f"C2_{_slug(m['nome'])}", "bloco": "C_fechamento", "tipo": "choice",
                        "instrucao": FECHO + f"The main contact reason of this case is '{m['nome']}'. Which sub-reason "
                                     "best describes why the customer contacted us? " + FRASE_ORDER_SUMMARY,
                        "criterios": {_chave_sub(s): _txt(s["criterio_en"]) for s in subs},
                        **base, "alimenta": ["submotivo"]})
    bloco_c += [v2c[c] for c in ("C3", "C4", "C5", "C13")]
    dump(V3 / "bloco_c_fechamento.yaml", "# Bloco C — fechamento do caso (v3: C1/C2 com a taxonomia v3 e o order_summary)", bloco_c)

    # ---------- taxonomia (referência) e manifesto
    (V3 / "taxonomia_motivos.yaml").write_text((RASCUNHO / "taxonomia_motivos.yaml").read_text().replace(
        "# Taxonomia de motivos v3 — RASCUNHO (não publicado; não usar em produção)",
        "# Taxonomia de motivos v3 — PUBLICADA em 30/09/2026 (catálogo v3)"))
    manifesto = {
        "versao": "v3", "data": "2026-09-30", "autor": "Gabriel (régua) + Claude",
        "taxonomia": t["versao"],
        "mudancas": [
            "C1/C2: taxonomia v3 (15 motivos, submotivos com critério), testada no Jev em 723 casos e em 39 rótulos do Gabriel.",
            "C1/C2 leem o order_summary: Ficha do Pedido (itens, estornos com imposto, desfecho) + histórico de compras do cliente com fonte de tráfego.",
            "A12: motivos declarados por mensagem com os nomes da v3.",
            "A13 nova: o cliente acusou de golpe/fraude (tom separado do motivo; regra 'a causa vence o rótulo').",
            "'Cancelamento sem motivo declarado' virou 'Motivo não declarado' (provisório; a trajetória registra a troca).",
            "'Compra não reconhecida' virou motivo próprio (fora de Confiança & Fraude).",
        ],
        "pendente": ["Certificação (proposta de emenda em docs/backlog/emenda-certificacao.md, em avaliação)."],
    }
    (V3 / "manifesto.yaml").write_text(yaml.safe_dump(manifesto, allow_unicode=True, sort_keys=False, width=110))
    print(f"ok: {len(bloco_a)} A · {len(yaml.safe_load((V3 / 'bloco_b_agente.yaml').read_text()))} B · {len(bloco_c)} C")


if __name__ == "__main__":
    main()
