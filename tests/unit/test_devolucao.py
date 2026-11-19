from motor.regras.devolucao import entra_na_fila_de_cobranca, status_devolucao
from motor.regras.negociacao import Mensagem


def m(autor, marcas):
    return Mensagem(autor, "2026-09-01T10:00:00Z", marcas)


def test_reembolso_total_sem_pedido_de_devolucao():
    s = status_devolucao([m("cliente", {}), m("agente", {"B4": {"resp": "nao", "p": 0.1}})], "estorno_total")
    assert s == "nao_pedida" and entra_na_fila_de_cobranca(s)


def test_pedido_e_rastreio():
    msgs = [m("agente", {"B4": {"resp": "sim", "p": 0.9}}), m("cliente", {"A10": {"resp": "sim", "p": 0.95}})]
    assert status_devolucao(msgs, "estorno_com_restocking") == "rastreio_informado"


def test_pedida_sem_retorno_e_confirmada_plataforma():
    msgs = [m("agente", {"B4": {"resp": "sim", "p": 0.9}})]
    assert status_devolucao(msgs, "disputa") == "pedida_sem_retorno"
    assert status_devolucao(msgs, "disputa", fl_confirmada_plataforma=True) == "confirmada_plataforma"


def test_sem_dinheiro_devolvido_nao_se_aplica():
    assert status_devolucao([m("agente", {"B4": {"resp": "sim", "p": 0.9}})], "estorno_parcial") is None
