"""Catálogo v3 publicado (30/09): taxonomia v3 em C1/C2, A12 com os mesmos motivos, A13 nova, order_summary no C1."""

import yaml

from motor.catalogo import validar
from motor.config import RAIZ
from motor.fechamento import _slug


def test_v3_valida_e_tem_as_perguntas_esperadas():
    cat = validar("v3")
    cods = {p.codigo for p in cat.perguntas}
    assert {"A12", "A13", "C1", "C3", "C4", "C5", "C13"} <= cods
    t = yaml.safe_load((RAIZ / "catalogo/v3/taxonomia_motivos.yaml").read_text())
    for m in t["motivos"]:
        esperado = f"C2_{_slug(m['nome'])}"
        tem_sub = len(m.get("submotivos") or []) >= 2 and m["codigo"] != "outro"
        assert (esperado in cods) == tem_sub, esperado


def test_c1_e_a12_com_os_mesmos_motivos_e_fallback_outro():
    qs = {p.codigo: p for p in validar("v3").perguntas}
    c1 = set(qs["C1"].criterios)
    a12 = set(qs["A12"].criterios) - {"nenhum"}
    assert c1 == a12
    assert "outro" in c1 and "Motivo não declarado" in c1 and "Compra não reconhecida" in c1


def test_c1_instrui_uso_do_order_summary():
    c1 = next(p for p in validar("v3").perguntas if p.codigo == "C1")
    assert "order_summary" in c1.instrucao and "customer_purchase_history" in c1.instrucao


def test_v31_sem_as_perguntas_removidas_e_com_a7_nova():
    """002/US4: v3.1 = v3 sem A1, B6, B7 e C4; A7 só "não fez ou não autorizou a compra"."""
    qs = {p.codigo: p for p in validar("v3.1").perguntas}
    assert not {"A1", "B6", "B7", "C4"} & set(qs)
    assert {"A8", "A9", "B5", "B8", "A13", "C1", "C3", "C5", "C13"} <= set(qs)
    a7 = qs["A7"].instrucao.lower()
    assert "not authorize" in a7 and "scam" in a7  # golpe sem negar a compra é outra pergunta (A13)


def test_versao_em_uso_e_a_v32_sem_a8_b5_c3():
    from motor.sensor.etapa import VERSAO_CATALOGO

    assert VERSAO_CATALOGO == "v3.4"
    qs = {p.codigo for p in validar("v3.2").perguntas}
    assert not {"A1", "B6", "B7", "C4", "A8", "B5", "C3"} & qs and {"A9", "B8", "C5", "C13"} <= qs


def test_v34_criterios_da_revisao_caso_a_caso():
    """C6 e C7 (01/10, caso 002): upsell comprado é Cobrança; A10 só devolução feita; A7 confuso com upsell = não."""
    from motor.catalogo import carregar

    cat, erros = carregar("v3.4")
    assert not erros
    q = {p.codigo: p for p in cat.perguntas}
    assert "WITHOUT having bought the extra" in q["A12"].criterios["Confiança & Fraude"]
    assert "WITHOUT having bought the extra" in q["C1"].criterios["Confiança & Fraude"]
    assert "ALREADY sent the product back" in q["A10"].instrucao and "I am returning" in q["A10"].criterios["false"]
    assert "Confused by an upsell" in q["A7"].criterios["false"]
