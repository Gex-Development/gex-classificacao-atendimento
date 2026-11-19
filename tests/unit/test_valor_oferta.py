"""Valor da oferta só quando a oferta muda (feature 002, US5, FR-022)."""

from types import SimpleNamespace as M

from motor.sensor.valor_oferta import assinatura, planejar


def ag(i, texto):
    return M(id=i, autor="agente", texto=texto)


def cli(i, texto="no"):
    return M(id=i, autor="cliente", texto=texto)


def test_assinatura_tipo_e_numeros():
    assert assinatura("parcial", "We can refund 30% of your order") == ("parcial", ("30%",))
    assert assinatura("parcial", "we can do 30 % back, ok?") == ("parcial", ("30%",))
    assert assinatura("parcial", "a $15 refund or US$ 15.00") == ("parcial", ("$15",))
    assert assinatura("bonus", "a free bottle for you") == ("bonus", ())


def test_numeros_mascarados_nao_entram():
    """Telefone e e-mail viram [PHONE]/[EMAIL] antes de olhar os números."""
    assert assinatura("parcial", "call +1 (305) 555-0101 for 30% back") == ("parcial", ("30%",))


def test_mesma_oferta_repetida_reaproveita():
    conv = {1: [cli(10, "refund please"), ag(11, "We can give you 30% back"), cli(12, "no"),
                ag(13, "Again, we can give you 30% back"), ag(14, "30% back is the best we can do")]}
    b1 = {11: 0.9, 13: 0.9, 14: 0.9}
    b2 = {11: "parcial", 13: "parcial", 14: "parcial"}
    extrair, reap = planejar(conv, b1, b2, {11, 13, 14})
    assert [x[2] for x in extrair] == [11]
    assert reap == {13: 11, 14: 11}  # cadeia resolvida até a 1ª


def test_oferta_com_valor_diferente_extrai_de_novo():
    conv = {1: [ag(11, "We can give you 30% back"), cli(12), ag(13, "Ok, 35% back")]}
    extrair, reap = planejar(conv, {11: 0.9, 13: 0.9}, {11: "parcial", 13: "parcial"}, {11, 13})
    assert [x[2] for x in extrair] == [11, 13] and reap == {}


def test_tipo_diferente_extrai_de_novo_e_ja_extraida_serve_de_origem():
    conv = {1: [ag(11, "30% back"), cli(12), ag(13, "30% back"), cli(14), ag(15, "30% back")]}
    b1 = {11: 0.9, 13: 0.9, 15: 0.9}
    # 11 já tinha valor (fora do alvo); 13 é restocking (outro tipo); 15 repete a 13
    extrair, reap = planejar(conv, b1, {11: "parcial", 13: "restocking", 15: "restocking"}, {13, 15})
    assert [x[2] for x in extrair] == [13] and reap == {15: 13}


def test_mensagem_abaixo_do_corte_nao_e_oferta():
    conv = {1: [ag(11, "30% back"), ag(13, "30% back")]}
    extrair, reap = planejar(conv, {11: 0.5, 13: 0.9}, {11: "parcial", 13: "parcial"}, {13})
    assert [x[2] for x in extrair] == [13] and reap == {}
