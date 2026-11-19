"""Resultado do pedido de reembolso (feature 002, US2; Clarifications de 01/10). O banco manda."""

from datetime import timedelta

from motor.regras.negociacao import Mensagem, negociar, para_utc
from motor.regras.resultado_reembolso import (
    ABRIU_DISPUTA,
    AGUARDANDO_BANCO,
    EM_NEGOCIACAO,
    MANTEVE_A_COMPRA,
    MANTEVE_COM_DESCONTO,
    REEMBOLSADO,
    SUMIU,
    resultado,
)

T0 = para_utc("2026-09-01T12:00:00Z")
CARGA_OK = T0 + timedelta(days=10)  # lake carregado bem depois do prazo


def h(horas):
    return T0 + timedelta(hours=horas)


def cli(horas, **marcas):
    return Mensagem("cliente", h(horas), {k: {"resp": v, "faixa": "alta"} for k, v in marcas.items()})


def oferta(horas, tipo):
    return Mensagem("agente", h(horas), {"B1": {"resp": "sim", "faixa": "alta"}, "B2": {"resp": tipo}}, id_agente=7)


def neg_aceitou(tipo):
    return negociar([cli(0, A2="sim"), oferta(1, tipo), cli(2, A3="aceitou")])


def r(neg, desfecho="sem_estorno", agora=None, carga=CARGA_OK, sil=None, ficha=True, antes=False):
    return resultado(neg, cd_desfecho=desfecho, fl_ja_feito_antes=antes, cd_estado_silencio=sil, tem_ficha=ficha,
                     agora=agora or h(24 * 5), dt_ultima_carga_lake=carga, prazo_h=72)


def test_cenario_1_bonus_aceito_72h_sem_estorno_manteve_a_compra():
    assert r(neg_aceitou("bonus")) == MANTEVE_A_COMPRA


def test_cenario_2_antes_das_72h_ou_lake_sem_carga_posterior_aguardando():
    n = neg_aceitou("bonus")
    assert r(n, agora=h(24)) == AGUARDANDO_BANCO
    assert r(n, carga=h(30)) == AGUARDANDO_BANCO  # lake parou antes do prazo: não confirma nada


def test_toda_oferta_sem_dinheiro_de_volta_e_retencao():
    """Clarifications Q4: troca, prazo, reenvio, desconto na próxima e outro também são retenção."""
    for tipo in ("bonus", "reenvio", "desconto_proxima", "troca", "prazo", "outro"):
        assert r(neg_aceitou(tipo)) == MANTEVE_A_COMPRA, tipo


def test_cenario_3_parcial_no_lake_manteve_com_desconto():
    assert r(neg_aceitou("parcial"), desfecho="estorno_parcial") == MANTEVE_COM_DESCONTO


def test_restocking_e_retencao():
    assert r(neg_aceitou("restocking"), desfecho="estorno_com_restocking") == MANTEVE_COM_DESCONTO


def test_cenarios_4_e_5_banco_muda_o_resultado():
    n = neg_aceitou("parcial")
    assert r(n, desfecho="estorno_total") == REEMBOLSADO
    assert r(n, desfecho="disputa") == ABRIU_DISPUTA


def test_cenario_6_pediu_e_sumiu():
    n = negociar([cli(0, A2="sim"), oferta(1, "bonus")])
    assert r(n, sil="sumido") == SUMIU


def test_cenario_7_sem_pedido_de_reembolso_fica_sem_resultado():
    n = negociar([cli(0, A2="nao")])
    assert r(n) is None
    assert r(n, desfecho="estorno_total") is None  # dinheiro saiu sem pedido na conversa: fora do funil (FR-010e)


def test_cenario_8_reembolso_antes_do_contato_e_reembolsado():
    n = negociar([cli(0, A2="sim")])
    assert r(n, desfecho="estorno_total", antes=True) == REEMBOLSADO


def test_cenario_9_parcial_aceito_sem_estorno_fica_aguardando_sem_prazo():
    n = neg_aceitou("parcial")
    assert r(n, agora=h(24 * 5)) == AGUARDANDO_BANCO
    assert r(n, agora=h(24 * 60)) == AGUARDANDO_BANCO
    assert r(neg_aceitou("restocking")) == AGUARDANDO_BANCO


def test_sem_pedido_no_lake_so_resultados_do_texto():
    assert r(neg_aceitou("bonus"), desfecho=None, ficha=False) == AGUARDANDO_BANCO
    assert r(negociar([cli(0, A2="sim")]), desfecho=None, ficha=False, sil="sumido") == SUMIU


def test_cliente_esperando_o_agente_e_em_negociacao():
    n = negociar([cli(0, A2="sim")])
    assert r(n, sil="ativo") == EM_NEGOCIACAO
    assert r(n, sil=None) == EM_NEGOCIACAO


def test_aceite_vence_sumiu():
    assert r(neg_aceitou("bonus"), agora=h(24), sil="sumido") == AGUARDANDO_BANCO
