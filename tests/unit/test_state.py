from motor.sensor.state import Msg, mascarar, montar


def test_conversa_ate_o_alvo_inclusive_e_marca_alvo():
    msgs = [Msg("cliente", "t1", "quero cancelar"), Msg("agente", "t2", "posso ajudar?"), Msg("cliente", "t3", "depois")]
    s = montar(msgs, 1, "email")
    assert len(s["conversation"]) == 2
    assert s["conversation"][1]["target"] is True and s["conversation"][1]["from"] == "agent"
    assert s["order_summary"] == {"identified": False}


def test_fechamento_sem_alvo_leva_tudo():
    msgs = [Msg("cliente", "t1", "a"), Msg("agente", "t2", "b")]
    s = montar(msgs, None, "sms")
    assert len(s["conversation"]) == 2 and not any("target" in m for m in s["conversation"])


def test_mascara_pii_e_pedido():
    t = mascarar("mail joe.doe@gmail.com phone +1 (555) 123-4567 order A2KZ8KVI and #301372")
    assert "gmail" not in t and "555" not in t and "A2KZ8KVI" not in t and "301372" not in t
    assert "[EMAIL]" in t and "[PHONE]" in t and t.count("[ORDER]") == 2


def test_remove_email_citado():
    msgs = [Msg("cliente", "t", "I want a refund\n\nOn Mon, Sep 1 support wrote:\n> old text")]
    assert "old text" not in montar(msgs, 0, "email")["conversation"][0]["text"]
