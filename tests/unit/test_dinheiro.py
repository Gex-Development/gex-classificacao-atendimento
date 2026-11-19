from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from motor.regras.dinheiro import (
    DESFECHOS,
    JA_TRATADO,
    MIGROU_NA_ESPERA,
    desfecho_financeiro,
    regras_caso,
    regras_grupo,
)

T0 = datetime(2026, 10, 1, 12, 0)  # 1ª mensagem do cliente
T1 = datetime(2026, 10, 1, 18, 0)  # nossa 1ª resposta
ANTES = "2026-09-30 10:00:00.000000"
NA_ESPERA = "2026-10-01 14:00:00.000000"
DEPOIS = datetime(2026, 10, 2, 9, 0)


def ev(tipo, dt, vl, autor):
    return {"cd_tipo_evento": tipo, "dt_evento_utc": dt, "vl_usd": vl, "cd_autor_estorno": autor}


def test_ja_feito_antes_pela_buygoods():
    r = regras_grupo(100, [ev("refund_total", ANTES, 100, "buygoods")], T0, T1)
    assert r.fl_ja_feito_antes and not r.fl_negociavel and r.cd_outro_canal_gex is None
    assert r.cd_desfecho_financeiro == "estorno_total" and r.vl_retido_usd == 0


def test_ja_feito_exige_total_de_todas_as_linhas():
    r = regras_grupo(100, [ev("refund_parcial", ANTES, 60, "self_service")], T0, T1)
    assert not r.fl_ja_feito_antes and r.fl_negociavel  # parcial → negociável


def test_logicall_antes_e_ja_tratado_nao_ja_feito():
    r = regras_grupo(100, [ev("refund_total", ANTES, 100, "logicall")], T0, T1)
    assert r.cd_outro_canal_gex == JA_TRATADO
    assert not r.fl_ja_feito_antes and not r.fl_perdido_na_espera


def test_perdido_na_espera():
    r = regras_grupo(100, [ev("refund_total", NA_ESPERA, 100, "self_service")], T0, T1)
    assert r.fl_perdido_na_espera and not r.fl_ja_feito_antes and r.cd_outro_canal_gex is None


def test_logicall_na_espera_migrou():
    r = regras_grupo(100, [ev("refund_total", NA_ESPERA, 100, "logicall")], T0, T1)
    assert r.cd_outro_canal_gex == MIGROU_NA_ESPERA and not r.fl_perdido_na_espera


def test_estorno_depois_da_nossa_resposta_nao_e_espera():
    r = regras_grupo(100, [ev("refund_total", DEPOIS, 100, "buygoods")], T0, T1)
    assert not r.fl_perdido_na_espera and r.cd_outro_canal_gex is None


def test_sem_resposta_nossa_a_espera_continua():
    r = regras_grupo(100, [ev("refund_total", DEPOIS, 100, "buygoods")], T0, None)
    assert r.fl_perdido_na_espera


def test_gex_na_espera_nao_e_perda_por_fora():
    r = regras_grupo(100, [ev("refund_parcial", NA_ESPERA, 30, "gex")], T0, T1)
    assert not r.fl_perdido_na_espera and r.cd_outro_canal_gex is None


@pytest.mark.parametrize("vl,esperado", [(79, "estorno_com_restocking"), (80, "estorno_com_restocking"), (81, "estorno_com_restocking"),
                                         (78.9, "estorno_parcial"), (81.1, "estorno_parcial"),
                                         (0, "sem_estorno"), (99.5, "estorno_total")])
def test_restocking_80_mais_ou_menos_1(vl, esperado):
    r = regras_grupo(100, [ev("refund_parcial", DEPOIS, vl, "gex")] if vl else [], T0, T1)
    assert r.cd_desfecho_financeiro == esperado


def test_alerta_de_chargeback_e_disputa():
    r = regras_grupo(100, [ev("alerta_chargeback", DEPOIS, 10, "disputa")], T0, T1)
    assert r.fl_disputa and r.cd_desfecho_financeiro == "disputa"
    assert desfecho_financeiro(0, True) == "disputa"


def test_disputa_antes_total_e_ja_feito():
    r = regras_grupo(50, [ev("chargeback_total", ANTES, 50, "disputa")], T0, T1)
    assert r.fl_ja_feito_antes and r.cd_desfecho_financeiro == "disputa"


def test_exemplo_data_model_refund_gex_e_chargeback():
    evs = [ev("refund_parcial", DEPOIS, 46.95, "gex"),
           ev("chargeback_total", datetime(2026, 11, 20), 109.55, "disputa")]
    r = regras_grupo("156.50", evs, T0, T1)
    assert r.pc_estornado == Decimal("1.0000") and r.vl_retido_usd == 0
    assert r.cd_desfecho_financeiro == "disputa"


def test_caso_com_dois_grupos_59_retidos_de_157():
    grupos = [
        {"id_grupo_pedido": "G1", "vl_em_jogo_usd": 98, "eventos": [ev("refund_total", DEPOIS, 98, "gex")]},
        {"id_grupo_pedido": "G2", "vl_em_jogo_usd": 59, "eventos": None},
    ]
    c = regras_caso(grupos, T0, T1)
    assert c.vl_em_jogo_usd == 157 and c.vl_estornado_usd == 98 and c.vl_retido_usd == 59
    assert [g.cd_desfecho_financeiro for g in c.grupos] == ["estorno_total", "sem_estorno"]
    assert c.cd_desfecho_financeiro == "estorno_total"  # o do maior grupo
    assert not c.fl_ja_feito_antes and c.fl_negociavel


def test_caso_agrega_flags():
    grupos = [
        {"vl_em_jogo_usd": 50, "eventos": [ev("refund_total", ANTES, 50, "buygoods")]},
        {"vl_em_jogo_usd": 30, "eventos": [ev("refund_total", NA_ESPERA, 30, "logicall")]},
    ]
    c = regras_caso(grupos, T0, T1)
    assert not c.fl_ja_feito_antes  # só um dos grupos já estava feito
    assert c.cd_outro_canal_gex == MIGROU_NA_ESPERA


def test_caso_sem_grupos():
    c = regras_caso([], T0, T1)
    assert c.cd_desfecho_financeiro is None and c.vl_retido_usd == 0 and not c.fl_ja_feito_antes


# ---------------------------------------------------------------- imposto (30/09)
# vl_em_jogo vem COM imposto; o evento traz vl_usd SEM imposto + vl_iva_usd. Base de %/retido/desfecho = total.


def ev_iva(tipo, dt, liq, iva, autor="gex"):
    return {"cd_tipo_evento": tipo, "dt_evento_utc": dt, "vl_usd": liq, "vl_iva_usd": iva,
            "vl_total_usd": liq + iva, "cd_autor_estorno": autor}


def test_reembolso_total_com_imposto_nao_vira_parcial():
    # caso real: cobrado 707,27 (661 + 46,27 de imposto), estorno 661 + 46,27
    r = regras_grupo("707.27", [ev_iva("refund_total", DEPOIS, Decimal("661.00"), Decimal("46.27"))], T0, T1)
    assert r.pc_estornado == Decimal("1.0000") and r.cd_desfecho_financeiro == "estorno_total"
    assert r.vl_retido_usd == 0
    assert r.vl_estornado_usd == Decimal("661.00") and r.vl_estornado_iva_usd == Decimal("46.27")
    assert r.vl_estornado_total_usd == Decimal("707.27")


def test_restocking_medido_no_total():
    # 80% do cobrado com imposto (108): 80 + 6,40 de imposto = 86,40 de 108 → restocking
    r = regras_grupo(108, [ev_iva("refund_parcial", DEPOIS, Decimal("80.00"), Decimal("6.40"))], T0, T1)
    assert r.cd_desfecho_financeiro == "estorno_com_restocking" and r.vl_retido_usd == Decimal("21.60")


def test_evento_antigo_sem_campos_de_imposto_usa_vl_usd():
    r = regras_grupo(100, [ev("refund_total", DEPOIS, 100, "gex")], T0, T1)
    assert r.vl_estornado_total_usd == 100 and r.vl_estornado_iva_usd == 0


def test_caso_soma_total_com_imposto():
    grupos = [{"id_grupo_pedido": "G1", "vl_em_jogo_usd": "322.67",
               "eventos": [ev_iva("refund_total", DEPOIS, Decimal("294.00"), Decimal("28.67"))]}]
    c = regras_caso(grupos, T0, T1)
    assert c.vl_estornado_usd == Decimal("294.00") and c.vl_estornado_total_usd == Decimal("322.67")
    assert c.vl_retido_usd == 0 and c.cd_desfecho_financeiro == "estorno_total"


def test_renomeacao_do_desfecho_nao_mexe_no_tipo_de_oferta():
    """002/FR-010b: o desfecho do dinheiro mudou de nome; o TIPO DE OFERTA `reembolso_total` não."""
    from motor.regras.negociacao import Mensagem, negociar, para_utc

    t0 = para_utc("2026-09-01T12:00:00Z")
    msgs = [Mensagem("cliente", t0, {"A2": {"resp": "sim", "faixa": "alta"}}),
            Mensagem("agente", t0 + timedelta(minutes=5), {"B1": {"resp": "sim", "faixa": "alta"},
                                                           "B2": {"resp": "reembolso_total"}}, id_agente=7),
            Mensagem("cliente", t0 + timedelta(minutes=10), {"A3": {"resp": "aceitou", "faixa": "alta"}})]
    assert negociar(msgs).cd_oferta_aceita == "reembolso_total"
    assert desfecho_financeiro(1, False) == "estorno_total"
    assert set(DESFECHOS) == {"sem_estorno", "estorno_parcial", "estorno_com_restocking", "estorno_total", "disputa"}
