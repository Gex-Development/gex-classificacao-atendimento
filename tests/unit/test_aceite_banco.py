"""Aceite confirmado pelo banco (catálogo v3, 30/09): texto aponta o aceite, a Ficha confirma."""

from datetime import timedelta

from motor.regras.coerencia import confirmar_aceite
from tests.unit.test_coerencia import T0, caso_aceite, est

LOGO = T0 + timedelta(hours=10)      # ainda dentro das 72 h
DEPOIS = T0 + timedelta(days=4)      # passou das 72 h


def test_parcial_confirmado_com_estorno_equivalente():
    n = caso_aceite(pc=0.25)
    assert confirmar_aceite(n, eventos_banco=[est(1, 0.26)], agora=DEPOIS, tem_ficha=True, vl_em_jogo=300) is True


def test_tolerancia_de_5_dolares_quando_maior_que_10_pct():
    # ofertou 10% de US$ 100 = US$ 10; estornou US$ 14 (14%): ±10% seria ±US$ 1, mas ±US$ 5 cobre
    n = caso_aceite(pc=0.10)
    assert confirmar_aceite(n, eventos_banco=[est(1, 0.14)], agora=DEPOIS, tem_ficha=True, vl_em_jogo=100) is True


def test_aceite_nao_cumprido_depois_de_72h():
    n = caso_aceite(pc=0.25)
    assert confirmar_aceite(n, eventos_banco=[], agora=DEPOIS, tem_ficha=True, vl_em_jogo=300) is False
    assert confirmar_aceite(n, eventos_banco=[est(1, 0.05)], agora=DEPOIS, tem_ficha=True, vl_em_jogo=300) is False


def test_dentro_de_72h_ainda_pendente():
    n = caso_aceite(pc=0.25)
    assert confirmar_aceite(n, eventos_banco=[], agora=LOGO, tem_ficha=True, vl_em_jogo=300) is None


def test_sem_ficha_ou_oferta_sem_dinheiro_nao_se_aplica():
    assert confirmar_aceite(caso_aceite(pc=0.25), eventos_banco=[], agora=DEPOIS, tem_ficha=False, vl_em_jogo=None) is None
    assert confirmar_aceite(caso_aceite(tipo="reenvio"), eventos_banco=[], agora=DEPOIS, tem_ficha=True, vl_em_jogo=300) is None


def test_estorno_antes_da_oferta_nao_confirma():
    n = caso_aceite(pc=0.25)
    antes = est(-1, 0.25)
    assert confirmar_aceite(n, eventos_banco=[antes], agora=DEPOIS, tem_ficha=True, vl_em_jogo=300) is False
