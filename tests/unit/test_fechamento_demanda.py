"""Fechamento sob demanda (feature 002, US5; FR-018 a FR-021)."""

from motor import fechamento
from motor.fechamento import precisa_reler_motivo, tem_conteudo
from motor.sensor import jev
from motor.sensor.state import Msg


def nova(a12=None, faixa="alta", a2=0.0, n=10):
    return {"a12": (a12, faixa) if a12 else None, "a2_p": a2, "qt_caracteres": n}


def test_primeira_mensagem_do_cliente_le_o_motivo():
    assert precisa_reler_motivo(None, None, [nova()], reabriu=False)


def test_motivo_alto_e_mensagem_so_do_agente_nao_rele():
    assert not precisa_reler_motivo("Saúde", "alta", [], reabriu=False)


def test_motivo_alto_e_ok_obrigado_nao_rele():
    assert not precisa_reler_motivo("Saúde", "alta", [nova("nenhum", n=12)], reabriu=False)


def test_motivo_a_confirmar_e_mensagem_com_conteudo_rele():
    assert precisa_reler_motivo("Saúde", "a_confirmar", [nova(n=120)], reabriu=False)
    assert precisa_reler_motivo("Saúde", None, [nova(a2=0.9)], reabriu=False)  # sem faixa gravada = não é alta


def test_motivo_a_confirmar_e_mensagem_sem_conteudo_nao_rele():
    assert not precisa_reler_motivo("Saúde", "indefinido", [nova("nenhum", n=8)], reabriu=False)


def test_motivo_alto_e_cliente_declara_outro_motivo_rele():
    assert precisa_reler_motivo("Saúde", "alta", [nova("Entrega & Pedido recebido", "a_confirmar")], reabriu=False)


def test_declarar_o_mesmo_motivo_ou_nenhum_nao_rele():
    assert not precisa_reler_motivo("Saúde", "alta", [nova("Saúde")], reabriu=False)
    assert not precisa_reler_motivo("Saúde", "alta", [nova("Motivo não declarado")], reabriu=False)
    assert not precisa_reler_motivo("Saúde", "alta", [nova("Entrega & Pedido recebido", "indefinido")], reabriu=False)


def test_caso_reaberto_rele():
    assert precisa_reler_motivo("Saúde", "alta", [], reabriu=True)


def test_conteudo():
    assert tem_conteudo(nova("Saúde"))
    assert tem_conteudo(nova(a2=0.6))
    assert tem_conteudo(nova(n=40))
    assert not tem_conteudo(nova("nenhum", n=39))


# --- as duas leituras ---------------------------------------------------------------------------------------------

def _falso(vistos):
    def decidir(state, perguntas, session_id=None, cliente=None, tentativas=4):
        vistos.append(sorted(perguntas))
        marcas = {}
        for cod, q in perguntas.items():
            if q["tipo"] == "noul":
                marcas[cod] = jev.Marca(cod, "noul", "nao", 0.1, 0.9, 0.8, {"sim": 0.1, "nao": 0.9})
            elif cod == "C1":
                marcas[cod] = jev.Marca(cod, "choice", "Saúde", None, 0.9, 0.8, None)
            elif q["tipo"] == "score":
                marcas[cod] = jev.Marca(cod, "score", "3", None, 0.9, 0.8, {"3": 0.9})
            else:
                marcas[cod] = jev.Marca(cod, "choice", "outro", None, 0.9, 0.8, None)
        return jev.Resultado(marcas, "m", "x", 0.001)
    return decidir


def test_ler_motivo_pede_c1_e_depois_o_submotivo(monkeypatch):
    vistos = []
    monkeypatch.setattr(fechamento.jev, "decidir", _falso(vistos))
    out, custo, chamadas = fechamento.ler_motivo([Msg("cliente", "2026-09-29T10:00:00Z", "my heart")], "email", None, 1)
    assert vistos == [["C1"], ["C2_saude"]] and chamadas == 2
    assert out["cd_motivo_principal"] == "Saúde" and "cd_por_que_perdeu" not in out
    assert set(out["_respostas"]) == {"C1", "C2_saude"}


def test_ler_encerramento_pede_so_c5_e_c13(monkeypatch):
    vistos = []
    monkeypatch.setattr(fechamento.jev, "decidir", _falso(vistos))
    out, _, chamadas = fechamento.ler_encerramento([Msg("cliente", "2026-09-29T10:00:00Z", "ok")], "email", None, 1)
    assert vistos == [["C13", "C5"]] and chamadas == 1
    assert out["vl_satisfacao_fim"] == 7.5 and "cd_motivo_principal" not in out  # nível 3 de 0–4 = 7,5 de 0–10 (C8)


def test_fechar_completo_sem_c4(monkeypatch):
    vistos = []
    monkeypatch.setattr(fechamento.jev, "decidir", _falso(vistos))
    out, _ = fechamento.fechar([Msg("cliente", "2026-09-29T10:00:00Z", "x")], "email", None, 1)
    assert vistos[0] == ["C1", "C13", "C5"] and "fl_era_salvavel" not in out


def test_caso_grande_demais_le_de_novo_encolhido(monkeypatch):
    """Casos grandes (02/10): HTTP 400 max_tokens_exceeded → lê de novo com menos mensagens e textos mais curtos."""
    tamanhos = []
    base = _falso([])

    def decidir(state, perguntas, session_id=None, cliente=None, tentativas=4):
        tamanhos.append(len(state["conversation"]))
        if len(state["conversation"]) > 41:
            raise jev.ErroJev('HTTP 400: {"detail":{"error_type":"max_tokens_exceeded"}}')
        return base(state, perguntas)

    monkeypatch.setattr(fechamento.jev, "decidir", decidir)
    msgs = [Msg("cliente" if i % 2 else "agente", f"2026-09-29T10:{i % 60:02d}:00Z", "x" * 5000) for i in range(80)]
    out, _, _ = fechamento.ler_motivo(msgs, "email", None, 1)
    assert tamanhos[0] == 61 and tamanhos[1] == 41 and out["cd_motivo_principal"] == "Saúde"


def test_encolher_corta_tambem_a_lista_de_pedidos():
    """07/10: caso com centenas de pedidos ligados estourava o Jev mesmo com a conversa cortada."""
    st = {"conversation": [{"i": i, "from": "agent", "t": "x", "text": "y" * 50} for i in range(5)],
          "order_summary": {"identified": True, "orders": list(range(418))}}
    out = fechamento._encolher(st, 10, 20)
    assert len(out["order_summary"]["orders"]) == 11 and out["order_summary"]["identified"] is True
    assert len(out["conversation"]) == 5 and len(out["conversation"][0]["text"]) == 20
