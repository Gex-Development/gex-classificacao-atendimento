"""Contrato do adaptador do Jev com respostas gravadas (sem rede)."""

import json

import httpx
import pytest

from motor.sensor import jev

PERGUNTAS = {
    "B1": {"tipo": "noul", "instrucao": "Offer?", "criterios": {"true": "yes", "false": "no"}},
    "A3": {"tipo": "choice", "instrucao": "Stage", "criterios": {"asked_refund": "x", "other": "y"}},
    "A4": {"tipo": "score", "instrucao": "Irritation", "criterios": ["0", "5", "10"]},
}
RESPOSTA = {
    "id": "gen-dec-1", "model": "typesafe/jev-1.13-20260917", "provider": "TypeSafe",
    "answers": {
        "B1": {"type": "noul", "noul": 0.06},
        "A3": {"type": "choice", "choice": "asked_refund", "probabilities": {"asked_refund": 0.9, "other": 0.1},
               "confidence": 0.9},
        "A4": {"type": "score", "score": 1.2, "probabilities": {"0": 0.2, "5": 0.7, "10": 0.1}, "confidence": 0.7},
    },
    "usage": {"input_tokens": 1000, "output_tokens": 0, "cost": 0.000042},
}


def _cliente(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(jev, "config", lambda: type("C", (), {
        "openrouter_api_key": type("S", (), {"get_secret_value": lambda self: "sk-test"})()})())


def test_mapeia_formato_interno_e_exige_zdr():
    visto = {}

    def handler(req):
        visto["corpo"] = json.loads(req.content)
        return httpx.Response(200, json=RESPOSTA)

    r = jev.decidir({"conversation": []}, PERGUNTAS, session_id="caso-1", cliente=_cliente(handler))
    assert visto["corpo"]["provider"] == {"zdr": True, "data_collection": "deny", "allow_fallbacks": False}
    b1 = r.marcas["B1"]
    assert b1.ds_resposta == "nao" and b1.vl_prob_sim == 0.06 and b1.vl_confianca == pytest.approx(0.94)
    assert r.marcas["A3"].ds_resposta == "asked_refund" and r.marcas["A3"].vl_margem == pytest.approx(0.8)
    assert r.marcas["A4"].ds_resposta == "5"
    assert r.cd_versao_modelo.endswith("20260917") and r.vl_custo_usd == pytest.approx(0.000042)


def test_pergunta_ausente_vira_sem_resposta():
    resp = dict(RESPOSTA, answers={"B1": RESPOSTA["answers"]["B1"]})
    r = jev.decidir({}, PERGUNTAS, cliente=_cliente(lambda req: httpx.Response(200, json=resp)))
    assert set(r.ausentes) == {"A3", "A4"} and r.marcas["A3"].ds_resposta is None


def test_erro_zdr_para_o_ciclo():
    h = lambda req: httpx.Response(404, json={"error": {"message": "No endpoints found matching your data policy (ZDR)"}})  # noqa: E731
    with pytest.raises(jev.ErroZDR):
        jev.decidir({}, PERGUNTAS, cliente=_cliente(h))


def test_retry_em_429(monkeypatch):
    monkeypatch.setattr(jev.time, "sleep", lambda s: None)
    n = {"c": 0}

    def handler(req):
        n["c"] += 1
        return httpx.Response(429) if n["c"] < 3 else httpx.Response(200, json=RESPOSTA)

    jev.decidir({}, PERGUNTAS, cliente=_cliente(handler))
    assert n["c"] == 3
