import pytest

from motor.sensor.faixas import faixa, margem


@pytest.mark.parametrize(
    ("p", "esperado"),
    [(0.94, "alta"), (0.06, "alta"), (0.68, "a_confirmar"), (0.32, "a_confirmar"), (0.51, "indefinido")],
)
def test_faixa_noul(p, esperado):
    assert faixa("noul", p, 0.85, 0.65) == esperado


def test_bordas_noul():
    assert faixa("noul", 0.85, 0.85, 0.65) == "alta"
    assert faixa("noul", 0.15, 0.85, 0.65) == "alta"
    assert faixa("noul", 0.65, 0.85, 0.65) == "a_confirmar"
    assert faixa("noul", 0.64, 0.85, 0.65) == "indefinido"


@pytest.mark.parametrize("tipo", ["choice", "score"])
def test_faixa_choice_score_usa_confidence(tipo):
    assert faixa(tipo, 0.90, 0.85, 0.65) == "alta"
    assert faixa(tipo, 0.70, 0.85, 0.65) == "a_confirmar"
    # choice NÃO espelha: confidence baixa é baixa
    assert faixa(tipo, 0.10, 0.85, 0.65) == "indefinido"


def test_entradas_invalidas():
    with pytest.raises(ValueError):
        faixa("noul", 1.2, 0.85, 0.65)
    with pytest.raises(ValueError):
        faixa("noul", 0.5, 0.65, 0.85)
    with pytest.raises(ValueError):
        faixa("xpto", 0.5, 0.85, 0.65)  # type: ignore[arg-type]


def test_margem():
    assert margem("noul", 0.94) == pytest.approx(0.88)
    assert margem("noul", 0.06) == pytest.approx(0.88)
    assert margem("choice", {"a": 0.6, "b": 0.3, "outro": 0.1}) == pytest.approx(0.3)
    assert margem("score", [0.2, 0.7, 0.1]) == pytest.approx(0.5)
    assert margem("choice", [1.0]) == pytest.approx(1.0)
