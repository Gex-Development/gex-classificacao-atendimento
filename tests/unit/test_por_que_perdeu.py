"""Por que perdemos o cliente: regra primeiro, Jev só no resto (spec 002, correções da validação)."""

from datetime import timedelta

from motor.regras.negociacao import EventoBanco, Mensagem, negociar, para_utc
from motor.regras.por_que_perdeu import JEV, decidir

T0 = para_utc("2026-09-01T12:00:00Z")


def cli(h, **m):
    return Mensagem("cliente", T0 + timedelta(hours=h), {k: {"resp": v, "faixa": "alta"} for k, v in m.items()})


def oferta(h):
    return Mensagem("agente", T0 + timedelta(hours=h), {"B1": {"resp": "sim", "faixa": "alta"}, "B2": {"resp": "parcial"}})


PEDIU_SEM_OFERTA = negociar([cli(0, A2="sim")])
PEDIU_COM_OFERTA = negociar([cli(0, A2="sim"), oferta(1), cli(2, A3="recusou_firme")])


def test_nao_se_aplica_quando_o_dinheiro_nao_voltou():
    for r in ("manteve_a_compra", "manteve_com_desconto", "sumiu", "em_negociacao", "aceitou_aguardando_banco", None):
        assert decidir(r, [], T0, False, PEDIU_SEM_OFERTA) is None


def test_disputa_antes_do_contato():
    ev = [EventoBanco(T0 - timedelta(days=2), "chargeback_total", 1.0, "disputa")]
    assert decidir("abriu_disputa", ev, T0, False, PEDIU_COM_OFERTA) == "ja_tinha_disputa"


def test_disputa_depois_do_contato_nao_e_ja_tinha():
    ev = [EventoBanco(T0 + timedelta(days=2), "chargeback_total", 1.0, "disputa")]
    assert decidir("abriu_disputa", ev, T0, False, PEDIU_COM_OFERTA) == JEV


def test_perdido_na_espera_e_nao_ofertou():
    assert decidir("reembolsado", [], T0, True, PEDIU_COM_OFERTA) == "demorou_responder"
    assert decidir("reembolsado", [], T0, False, PEDIU_SEM_OFERTA) == "nao_ofertou"


def test_resto_fica_com_o_jev():
    assert decidir("reembolsado", [], T0, False, PEDIU_COM_OFERTA) == JEV
