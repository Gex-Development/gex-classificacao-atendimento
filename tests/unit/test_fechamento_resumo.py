"""Fechamento v3: o order_summary do caso vai no state do Jev (C1/C2)."""

from motor import fechamento
from motor.sensor import jev
from motor.sensor.state import Msg


def _marca(cod, tipo, resp):
    return jev.Marca(cod, tipo, resp, None, 0.95, 0.9, {resp: 0.95} if resp else None)


def test_order_summary_chega_no_state(monkeypatch):
    vistos = []

    def falso_decidir(state, perguntas, session_id=None, cliente=None, tentativas=4):
        vistos.append(state)
        marcas = {}
        for cod, q in perguntas.items():
            if cod == "C1":
                marcas[cod] = _marca(cod, "choice", "Cobrança & Preço")
            elif cod.startswith("C2_"):
                marcas[cod] = _marca(cod, "choice", "Upsell/add-on não intencional")
            elif q["tipo"] == "noul":
                marcas[cod] = jev.Marca(cod, "noul", "nao", 0.1, 0.9, 0.8, {"sim": 0.1, "nao": 0.9})
            elif q["tipo"] == "score":
                marcas[cod] = _marca(cod, "score", "3")
            else:
                marcas[cod] = _marca(cod, "choice", "nao_se_aplica")
        return jev.Resultado(marcas, "typesafe/jev", "x", 0.0)

    monkeypatch.setattr(fechamento.jev, "decidir", falso_decidir)
    resumo = {"identified": True, "orders": [{"platform": "buygoods", "items": [{"type": "upsell 1"}]}]}
    msgs = [Msg("cliente", "2026-09-29T10:00:00Z", "I did not want the extra bottles")]
    out, _ = fechamento.fechar(msgs, "email", None, 1, resumo)
    assert vistos and all(s.get("order_summary") == resumo for s in vistos)
    assert out["cd_motivo_principal"] == "Cobrança & Preço"
    assert out["cd_submotivo"] == "Upsell/add-on não intencional"


def test_sem_resumo_segue_como_antes(monkeypatch):
    vistos = []
    monkeypatch.setattr(fechamento.jev, "decidir",
                        lambda state, perguntas, **k: (vistos.append(state), jev.Resultado(
                            {c: jev.Marca(c, "choice", "outro", None, 0.5, 0.1, None) for c in perguntas}, "m", "x", 0.0))[1])
    fechamento.fechar([Msg("cliente", "2026-09-29T10:00:00Z", "hello")], "email", None, 2)
    assert vistos[0]["order_summary"] == {"identified": False}


def test_leitura_do_motivo_ve_todas_as_conversas_do_caso_e_o_historico(monkeypatch):
    """002/FR-027: o caso com 3 conversas da mesma pessoa chega inteiro ao Jev, com o histórico de compras."""
    vistos = []
    monkeypatch.setattr(fechamento.jev, "decidir",
                        lambda state, perguntas, **k: (vistos.append(state), jev.Resultado(
                            {c: jev.Marca(c, "choice", "outro", None, 0.5, 0.1, None) for c in perguntas}, "m", "x", 0.0))[1])
    msgs = [Msg("cliente", "2026-09-01T10:00:00Z", "conversa 1: where is my order"),
            Msg("agente", "2026-09-01T11:00:00Z", "it ships today"),
            Msg("cliente", "2026-09-05T10:00:00Z", "conversa 2: still nothing"),
            Msg("cliente", "2026-09-09T10:00:00Z", "conversa 3: I want my money back")]
    resumo = {"identified": True, "customer_purchase_history": {"orders": [{"linked": True}, {"linked": False}]}}
    fechamento.ler_motivo(msgs, "email", None, 9, resumo)
    assert len(vistos[0]["conversation"]) == 4
    assert vistos[0]["order_summary"]["customer_purchase_history"]["orders"][1] == {"linked": False}
