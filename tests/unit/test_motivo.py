from datetime import timedelta

from motor.regras.motivo import trajetoria_motivo
from motor.regras.negociacao import Mensagem, negociar, para_utc

T0 = para_utc("2026-09-01T12:00:00Z")
CANCELAR = "Cancelamento sem motivo declarado"
FINANCEIRO = "Arrependimento da Compra"  # "estou com problema financeiro"
SAUDE = "Saúde"
ENTREGA = "Entrega & Pedido recebido"


def cli(minuto, a12, faixa="alta"):
    return Mensagem("cliente", T0 + timedelta(minutes=minuto), {"A12": {"resp": a12, "faixa": faixa}})


def oferta(minuto):
    return Mensagem("agente", T0 + timedelta(minutes=minuto),
                    {"B1": {"resp": "sim"}, "B2": {"resp": "parcial"}}, pc_oferta=0.1)


def test_quero_cancelar_financeiro_saude():
    """C5 (01/10): "não declarado" não entra na trajetória quando há motivo de verdade, nem conta como troca."""
    msgs = [cli(0, CANCELAR), oferta(5), cli(10, FINANCEIRO), cli(15, "nenhum"), cli(20, SAUDE)]
    idx = negociar(msgs).idx_primeira_oferta
    t = trajetoria_motivo(msgs, idx)
    assert t.cd_motivo_entrada == FINANCEIRO
    assert t.js_trajetoria_motivos == (FINANCEIRO, SAUDE)
    assert t.fl_trocou_motivo_pos_oferta


def test_caso_002_nao_declarado_depois_do_motivo_nao_e_troca():
    msgs = [cli(0, "Cobrança & Preço"), oferta(5), cli(10, "Motivo não declarado"), cli(12, "Cobrança & Preço")]
    t = trajetoria_motivo(msgs, negociar(msgs).idx_primeira_oferta)
    assert t.js_trajetoria_motivos == ("Cobrança & Preço",) and not t.fl_trocou_motivo_pos_oferta


def test_so_nao_declarado_vira_o_motivo():
    t = trajetoria_motivo([cli(0, "Motivo não declarado"), cli(5, "nenhum")])
    assert t.js_trajetoria_motivos == ("Motivo não declarado",) and t.cd_motivo_entrada == "Motivo não declarado"


def test_troca_antes_da_oferta_nao_marca():
    msgs = [cli(0, ENTREGA), cli(3, FINANCEIRO), oferta(5), cli(10, FINANCEIRO)]
    t = trajetoria_motivo(msgs, 2)
    assert t.js_trajetoria_motivos == (ENTREGA, FINANCEIRO) and not t.fl_trocou_motivo_pos_oferta


def test_primeiro_motivo_depois_da_oferta_nao_e_troca():
    msgs = [cli(0, "nenhum"), oferta(5), cli(10, SAUDE)]
    t = trajetoria_motivo(msgs, 1)
    assert t.cd_motivo_entrada == SAUDE and not t.fl_trocou_motivo_pos_oferta


def test_sem_oferta_nao_marca_troca():
    t = trajetoria_motivo([cli(0, ENTREGA), cli(5, SAUDE)], None)
    assert t.js_trajetoria_motivos == (ENTREGA, SAUDE) and not t.fl_trocou_motivo_pos_oferta


def test_indefinido_ignorado_a_confirmar_rebaixa():
    t = trajetoria_motivo([cli(0, SAUDE, "indefinido"), cli(5, FINANCEIRO, "a_confirmar")])
    assert t.cd_motivo_entrada == FINANCEIRO and t.cd_faixa_min == "a_confirmar"
    vazio = trajetoria_motivo([cli(0, "nenhum")])
    assert vazio.cd_motivo_entrada is None and vazio.js_trajetoria_motivos == ()
