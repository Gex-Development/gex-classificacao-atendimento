from motor.fontes.espelho import linhas_agentes, separar_time


def test_separa_time_do_nome():
    assert separar_time("Agente Exemplo - BKO") == ("Agente Exemplo", "BKO")
    assert separar_time("Veronica  Oliveira - RET") == ("Veronica Oliveira", "RET")
    assert separar_time("Maurílio Silva ") == ("Maurílio Silva", None)
    assert separar_time("Thayza Guerra - PRD") == ("Thayza Guerra", None)  # time fora da lista → sem time


def test_bots_nao_sao_humanos(monkeypatch):
    import motor.fontes.espelho as e

    monkeypatch.setattr(e, "config", lambda: type("C", (), {"agentes_nao_humanos": (2, 161)})())
    ls = linhas_agentes([{"id": 2, "name": "Sarah Williams", "email": "x@y"}, {"id": 5, "name": "Ana - SMS", "email": "A@B"}])
    assert ls[0]["fl_humano"] is False and ls[1]["fl_humano"] is True and ls[1]["ds_email"] == "a@b"
