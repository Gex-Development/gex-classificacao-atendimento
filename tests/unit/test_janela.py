from datetime import datetime, timedelta

import pytest

from motor.identificacao.janela import (
    CITADO,
    CONFIRMADO_ANTIGO,
    MAIS_RECENTE,
    NA_DUVIDA_TODOS,
    NA_JANELA_CONFIRMADO,
    UNICO_DO_CLIENTE,
    GrupoCandidato,
    aplicar_janela,
)

T0 = datetime(2026, 10, 1, 12, 0)  # 1ª mensagem do cliente, caixa Memocept


def g(id_grupo, dt, citavel=(), produto="memocept"):
    return GrupoCandidato("buygoods", id_grupo, dt, tuple(citavel), produto, produto.title())


MEMOCEPT_1234 = g("A1", datetime(2026, 9, 25), ["A1", "A2", "A3"])
MEMORY_LIFT_MARCO = g("ML3", datetime(2026, 3, 10), ["ML3"], "memory_lift")
MEMORY_LIFT_1509 = g("ML9", datetime(2026, 9, 15), ["ML9"], "memory_lift")


class Jev:
    def __init__(self, probs=None):
        self.probs = probs or {}
        self.perguntados = []

    def __call__(self, grupo):
        self.perguntados.append(grupo.id_grupo_pedido)
        return self.probs.get(grupo.id_grupo_pedido, 0.0)


def ids(res):
    return [(r.grupo.id_grupo_pedido, r.cd_regra_janela) for r in res]


def test_memocept_citado_e_memory_lift_de_marco_fora():
    jev = Jev()
    res = aplicar_janela([MEMOCEPT_1234, MEMORY_LIFT_MARCO], T0, jev, ["a2"], "memocept")
    assert ids(res) == [("A1", CITADO)]
    assert res[0].fl_fora_garantia is False
    assert jev.perguntados == []  # (c) fora antes de perguntar


def test_citado_com_sufixo_de_renovacao():
    res = aplicar_janela([MEMOCEPT_1234, MEMORY_LIFT_MARCO], T0, Jev(), ["A3-B001"], "memocept")
    assert ids(res) == [("A1", CITADO)]


@pytest.mark.parametrize("prob,esperado", [(0.9, [("A1", CITADO), ("ML9", NA_JANELA_CONFIRMADO)]),
                                           (0.05, [("A1", CITADO)])])
def test_memory_lift_de_1509_pergunta_ao_jev(prob, esperado):
    jev = Jev({"ML9": prob})
    res = aplicar_janela([MEMOCEPT_1234, MEMORY_LIFT_1509], T0, jev, ["A1"], "memocept")
    assert jev.perguntados == ["ML9"]
    assert ids(res) == esperado
    if prob >= 0.5:
        assert res[1].vl_prob_vinculo == 0.9


def test_grupo_unico_de_90_dias_entra_fora_da_garantia():
    unico = g("U1", datetime(2026, 7, 3))  # 90 dias antes de T0
    res = aplicar_janela([unico], T0, Jev(), [], "memocept")
    assert ids(res) == [("U1", UNICO_DO_CLIENTE)] and res[0].fl_fora_garantia is True


def test_grupo_unico_recente_nao_tem_fora_garantia():
    res = aplicar_janela([g("U1", datetime(2026, 9, 20))], T0, Jev(), [], None)
    assert ids(res) == [("U1", UNICO_DO_CLIENTE)] and res[0].fl_fora_garantia is False


def test_citado_antigo_entra_com_fora_garantia():
    res = aplicar_janela([MEMOCEPT_1234, MEMORY_LIFT_MARCO], T0, Jev(), ["ML3"], "memocept")
    assert ids(res) == [("ML3", CITADO)] and res[0].fl_fora_garantia is True


def test_grupo_posterior_a_primeira_mensagem_fica_fora():
    depois = g("D1", datetime(2026, 10, 2))
    jev = Jev({"D1": 1.0, "A1": 1.0})
    res = aplicar_janela([MEMOCEPT_1234, depois], T0, jev, [], "memocept")
    # a compra posterior fica fora e não conta: A1 é a única compra até a 1ª mensagem (02/10)
    assert ids(res) == [("A1", UNICO_DO_CLIENTE)] and jev.perguntados == []


def test_na_duvida_entram_todos_os_da_janela():
    """C14 (01/10): nenhum passa do corte → entram todos os da janela (no lugar do pedido do produto da caixa)."""
    jev = Jev({"A1": 0.3, "ML9": 0.2})
    res = aplicar_janela([MEMOCEPT_1234, MEMORY_LIFT_1509], T0, jev, [], "Memocept")
    assert [r.cd_regra_janela for r in res] == [NA_DUVIDA_TODOS] * 2 and res[0].vl_prob_vinculo == 0.3


def test_so_compras_antigas_sem_confirmacao_entra_a_mais_recente():
    """02/10 (Gabriel): sem compra na janela, o Jev escolhe entre as antigas; sem confiança, a compra mais recente."""
    res = aplicar_janela([MEMORY_LIFT_MARCO, g("X", datetime(2026, 1, 1))], T0, Jev(), [], "memocept")
    assert [(r.grupo.id_grupo_pedido, r.cd_regra_janela, r.fl_fora_garantia) for r in res] == [
        (MEMORY_LIFT_MARCO.id_grupo_pedido, MAIS_RECENTE, True)]


def test_caso_718096_jev_escolhe_a_compra_antiga_citada_pelo_produto():
    memocept = g("MC69", T0 - timedelta(days=69))
    memopezil = g("MP111", T0 - timedelta(days=111))
    res = aplicar_janela([memopezil, memocept], T0, Jev({"MC69": 0.97, "MP111": 0.05}), [], None)
    assert [(r.grupo.id_grupo_pedido, r.cd_regra_janela, r.fl_fora_garantia) for r in res] == [
        ("MC69", CONFIRMADO_ANTIGO, True)]


def test_compra_unica_de_mais_de_seis_meses_entra():
    """02/10 (Gabriel): a única compra entra mesmo com mais de 6 meses; o atendimento trata como fora da garantia."""
    res = aplicar_janela([g("V1", T0 - timedelta(days=225))], T0, Jev(), [], None)
    assert [(r.cd_regra_janela, r.fl_fora_garantia) for r in res] == [(UNICO_DO_CLIENTE, True)]


def test_mais_de_um_confirmado_entram_os_dois():
    jev = Jev({"A1": 0.8, "ML9": 0.5})
    res = aplicar_janela([MEMOCEPT_1234, MEMORY_LIFT_1509], T0, jev, [], "memocept")
    assert ids(res) == [("A1", NA_JANELA_CONFIRMADO), ("ML9", NA_JANELA_CONFIRMADO)]
    assert all(r.cd_regra_janela for r in res)


def test_compra_a_ate_7_dias_da_citada_entra_junto():
    """02/10 (Gabriel): o cliente cita um código mas fala da compra como um todo; a outra leva (mais longe) não entra."""
    from motor.identificacao.janela import PERTO_DO_CITADO

    citada = g("CIT1", T0 - timedelta(days=20))
    dia_seguinte = g("DIA2", T0 - timedelta(days=19))
    outra_leva = g("OUT3", T0 - timedelta(days=40))
    res = aplicar_janela([outra_leva, citada, dia_seguinte], T0, Jev({"OUT3": 0.1}), ["CIT1"], None)
    assert [(r.grupo.id_grupo_pedido, r.cd_regra_janela) for r in res] == [("CIT1", CITADO), ("DIA2", PERTO_DO_CITADO)]
