"""Nova tentativa das falhas pendentes no ciclo (princípio II; spec 002, correções da validação)."""

from motor.persistencia.ciclo import Falha
from motor.pipeline import resolvida


def f(alvo, ida, etapa):
    return Falha(1, alvo, ida, etapa, "x", 1)


def test_mensagem_resolve_quando_a_marca_ou_a_extracao_existe():
    assert resolvida(f("mensagem", 10, "sensor"), set(), {10}, set(), set())
    assert not resolvida(f("mensagem", 11, "sensor"), set(), {10}, set(), set())
    assert resolvida(f("mensagem", 12, "valor_oferta"), set(), set(), {12}, set())
    assert not resolvida(f("mensagem", 12, "valor_oferta"), set(), {12}, set(), set())


def test_caso_resolve_quando_passou_pelo_ciclo():
    assert resolvida(f("caso", 7, "extrato"), set(), set(), set(), {7})
    assert not resolvida(f("caso", 8, "extrato"), set(), set(), set(), {7})


def test_falhou_de_novo_nao_resolve():
    assert not resolvida(f("caso", 7, "ficha"), {("caso", 7, "ficha")}, set(), set(), {7})
