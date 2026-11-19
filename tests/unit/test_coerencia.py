from datetime import timedelta

from motor.regras.coerencia import flags_coerencia
from motor.regras.negociacao import EventoBanco, Mensagem, Negociacao, negociar, para_utc

T0 = para_utc("2026-09-01T12:00:00Z")
DEPOIS = T0 + timedelta(days=5)


def _dt(minutos):
    return T0 + timedelta(minutes=minutos)


def caso_aceite(tipo="parcial", pc=None):
    msgs = [
        Mensagem("cliente", _dt(0), {"A2": {"resp": "sim"}}),
        Mensagem("agente", _dt(5), {"B1": {"resp": "sim"}, "B2": {"resp": tipo}}, pc_oferta=pc),
        Mensagem("cliente", _dt(10), {"A3": {"resp": "aceitou"}}),
    ]
    return negociar(msgs)


def est(dias, pc, autor="gex"):
    return EventoBanco(T0 + timedelta(days=dias), "refund", pc, autor)


def test_aceitou_50_sem_estorno_em_3_dias_flag():
    n = caso_aceite(pc=0.5)
    assert "aceitou_sem_estorno_equivalente" in flags_coerencia(n, eventos_banco=[], agora=DEPOIS)
    # estorno de 20%: também diverge
    assert "aceitou_sem_estorno_equivalente" in flags_coerencia(n, eventos_banco=[est(1, 0.2)], agora=DEPOIS)
    # estorno de 50% no 4º dia: fora do prazo
    assert "aceitou_sem_estorno_equivalente" in flags_coerencia(n, eventos_banco=[est(4, 0.5)], agora=DEPOIS)


def test_aceitou_50_com_estorno_50_sem_flag():
    n = caso_aceite(pc=0.5)
    assert flags_coerencia(n, eventos_banco=[est(1, 0.5)], agora=DEPOIS) == []


def test_antes_do_prazo_nao_acusa():
    n = caso_aceite(pc=0.5)
    assert flags_coerencia(n, eventos_banco=[], agora=T0 + timedelta(days=1)) == []


def test_restocking_executado_a_70_flag():
    n = caso_aceite("restocking")
    assert flags_coerencia(n, eventos_banco=[est(1, 0.7)], agora=DEPOIS) == ["restocking_diferente_80"]
    assert flags_coerencia(n, eventos_banco=[est(1, 0.805)], agora=DEPOIS) == []


def test_concedeu_total_com_100_por_gex_sem_flag():
    n = caso_aceite("reembolso_total")
    assert flags_coerencia(n, eventos_banco=[est(1, 1.0, "gex")], agora=DEPOIS) == []
    assert flags_coerencia(n, eventos_banco=[est(1, 1.0, "buygoods")], agora=DEPOIS) == [
        "concedeu_total_sem_100_gex"]


def test_desfecho_na_com_pediu_flag():
    n = Negociacao(fl_pediu_reembolso=True)
    assert flags_coerencia(n, eventos_banco=[], agora=DEPOIS, cd_desfecho="n_a") == ["desfecho_na_com_pediu"]
    assert flags_coerencia(n, eventos_banco=[], agora=DEPOIS, cd_desfecho="recusou") == []


def test_nenhuma_oferta_com_parcial_gex_flag():
    n = Negociacao(fl_pediu_reembolso=True)
    assert flags_coerencia(n, eventos_banco=[est(1, 0.3)], agora=DEPOIS) == ["parcial_gex_sem_oferta"]
    assert flags_coerencia(n, eventos_banco=[est(1, 0.3, "buygoods")], agora=DEPOIS) == []
