"""Calibração do corte "alta" por pergunta (feature 002, US6, FR-026)."""

from motor.calibracao import sugerir


def pares(n, conf, acerto):
    k = round(n * acerto)
    return [(conf, True)] * k + [(conf, False)] * (n - k)


def test_sugere_o_menor_corte_que_bate_a_meta():
    p = pares(100, 0.95, 0.97) + pares(40, 0.80, 0.92) + pares(30, 0.70, 0.60)
    s = sugerir(p, meta=0.90)
    assert s.corte == 0.80 and s.acuracia_no_corte >= 0.90 and s.qt_zona == 70


def test_amostra_pequena_nao_sugere_e_fica_no_padrao():
    s = sugerir(pares(100, 0.95, 0.99) + pares(49, 0.80, 1.0), meta=0.90)
    assert s.corte is None and "insuficiente" in s.motivo


def test_nenhum_corte_bate_a_meta():
    s = sugerir(pares(60, 0.70, 0.5) + pares(20, 0.90, 0.6), meta=0.90)
    assert s.corte is None and "nenhum corte" in s.motivo


def test_tabela_por_faixa():
    s = sugerir(pares(10, 0.90, 1.0) + pares(10, 0.70, 0.5), meta=0.9, min_zona=5)
    assert s.por_faixa["≥ 0,85"] == {"n": 10, "acerto": 1.0}
    assert s.por_faixa["0,65–0,75"] == {"n": 10, "acerto": 0.5}
