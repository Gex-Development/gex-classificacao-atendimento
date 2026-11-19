# ruff: noqa: E731
"""Extração por LLM (motor/identificacao/extracao.py) com HTTP simulado (sem rede)."""

import json
import logging

import httpx
import pytest

from motor.identificacao import extracao
from motor.sensor.state import Msg

SEGREDO = "cliente-segredo-xyz@example.com"
MSGS = [
    Msg("cliente", "2026-09-01T10:00:00Z", f"My order #adkz2xxw-b001 is late, e-mail {SEGREDO}"),
    Msg("agente", "2026-09-01T10:05:00Z", "Thanks, I see order A2KZ8KVJ-L002."),
]


def _resp(conteudo: dict, custo: float = 0.0001) -> dict:
    return {
        "id": "gen-1",
        "model": "openai/gpt-4.1-mini",
        "choices": [{"message": {"role": "assistant", "content": json.dumps(conteudo)}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost": custo},
    }


def _cliente(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(
        extracao,
        "config",
        lambda: type(
            "C", (), {"openrouter_api_key": type("S", (), {"get_secret_value": lambda self: "sk-test"})()}
        )(),
    )
    monkeypatch.setattr(extracao, "_dormir", lambda s: None)


def test_identificadores_normaliza_e_exige_zdr():
    visto = {}

    def handler(req):
        visto["corpo"] = json.loads(req.content)
        visto["url"] = str(req.url)
        return httpx.Response(
            200,
            json=_resp(
                {
                    "order_ids": ["#adkz2xxw-b001", "A2KZ8KVJ-L002", "ADKZ2XXW", " #123456 "],
                    "emails": [" Jane.Doe@Gmail.com ", "not-an-email"],
                    "phones": ["+1 (555) 123-4567", "0000000000", "12"],
                }
            ),
        )

    c = extracao.extrair_identificadores(MSGS, modelo="m/x", cliente=_cliente(handler))
    assert c.pedidos == ["ADKZ2XXW", "A2KZ8KVJ", "123456"]
    assert c.emails == ["jane.doe@gmail.com"]
    assert c.telefones == ["15551234567"]
    assert c.uso.vl_custo_usd == 0.0001 and c.uso.tokens_entrada == 100

    corpo = visto["corpo"]
    assert visto["url"] == extracao.URL
    assert corpo["provider"]["zdr"] is True
    assert corpo["provider"]["data_collection"] == "deny"
    assert corpo["provider"]["allow_fallbacks"] is False
    assert corpo["temperature"] == 0
    assert corpo["response_format"]["type"] == "json_schema"
    assert corpo["response_format"]["json_schema"]["strict"] is True
    assert corpo["model"] == "m/x"
    # lê a conversa inteira, cliente e agente
    user = corpo["messages"][1]["content"]
    assert "[CUSTOMER]" in user and "[AGENT]" in user and "A2KZ8KVJ-L002" in user


@pytest.mark.parametrize(
    "bruto,esperado",
    [
        ("adkz2xxw-b001", "ADKZ2XXW"),
        ("A2KZ8KVJ-L002", "A2KZ8KVJ"),
        ("#123456", "123456"),
        ("ADKZ2XXW", "ADKZ2XXW"),
        (" # ab12cd34 ", "AB12CD34"),
        ("", None),
    ],
)
def test_normaliza_sufixo(bruto, esperado):
    assert extracao.normalizar_pedido(bruto) == esperado


@pytest.mark.parametrize(
    "saida,esperado",
    [
        ({"value": 15, "unit": "percent"}, {"vl": 15.0, "cd_unidade": "pc"}),
        ({"value": 47.04, "unit": "usd"}, {"vl": 47.04, "cd_unidade": "usd"}),
        ({"value": 0, "unit": "none"}, {"vl": None, "cd_unidade": None}),
        ({"value": 150, "unit": "percent"}, {"vl": None, "cd_unidade": None}),
    ],
)
def test_valor_oferta(saida, esperado):
    r = extracao.extrair_valor_oferta(
        "We can refund 15%.", "ctx", cliente=_cliente(lambda req: httpx.Response(200, json=_resp(saida)))
    )
    assert r.como_dict() == esperado


def test_rastreio_devolve_so_mascarado():
    codigo = "9400111899223344556677"
    h = lambda req: httpx.Response(
        200,
        json=_resp({"tracking_provided": True, "carrier": "USPS", "tracking_code": codigo}),
    )
    r = extracao.extrair_rastreio_devolucao("sent back", cliente=_cliente(h))
    assert r.fl_informado is True and r.ds_transportadora == "USPS"
    assert r.ds_rastreio_mascarado == "****6677"
    assert codigo not in repr(r)

    h2 = lambda req: httpx.Response(
        200,
        json=_resp({"tracking_provided": False, "carrier": "", "tracking_code": ""}),
    )
    r2 = extracao.extrair_rastreio_devolucao("where is my refund", cliente=_cliente(h2))
    assert (r2.fl_informado, r2.ds_transportadora, r2.ds_rastreio_mascarado) == (False, None, None)


def test_retry_em_429_e_5xx():
    n = {"c": 0}

    def handler(req):
        n["c"] += 1
        if n["c"] == 1:
            return httpx.Response(429)
        if n["c"] == 2:
            return httpx.Response(502)
        return httpx.Response(200, json=_resp({"order_ids": [], "emails": [], "phones": []}))

    c = extracao.extrair_identificadores(MSGS, cliente=_cliente(handler))
    assert n["c"] == 3 and c.vazio()


def test_erro_zdr_e_erro_de_schema():
    h = lambda req: httpx.Response(
        404, json={"error": {"message": "No endpoints found matching your data policy"}}
    )
    with pytest.raises(extracao.ErroZDRExtracao):
        extracao.extrair_identificadores(MSGS, cliente=_cliente(h))

    ruim = {"choices": [{"message": {"content": "isto não é json"}}]}
    with pytest.raises(extracao.ErroExtracao):
        extracao.extrair_identificadores(MSGS, cliente=_cliente(lambda req: httpx.Response(200, json=ruim)))

    with pytest.raises(extracao.ErroExtracao):
        extracao.extrair_identificadores(MSGS, cliente=_cliente(lambda req: httpx.Response(500)))


def test_nao_loga_texto(caplog):
    caplog.set_level(logging.DEBUG)
    h = lambda req: httpx.Response(
        200,
        json=_resp({"order_ids": ["ADKZ2XXW"], "emails": [SEGREDO], "phones": []}),
    )
    extracao.extrair_identificadores(MSGS, cliente=_cliente(h))
    h400 = lambda req: httpx.Response(400, json={"error": {"message": "bad request"}})
    with pytest.raises(extracao.ErroExtracao) as e:
        extracao.extrair_identificadores(MSGS, cliente=_cliente(h400))
    assert SEGREDO not in caplog.text and "late" not in caplog.text
    assert SEGREDO not in str(e.value)


@pytest.mark.parametrize(
    "txt,esperado",
    [
        ("30%", (30.0, "pc")),
        ("$15", (15.0, "usd")),
        ("47,04", (47.04, "usd")),
        ("300", (300.0, "usd")),
        ("", (None, None)),
    ],
)
def test_bakeoff_valor_esperado(txt, esperado):
    from motor.prova.extracao_bakeoff import valor_esperado

    assert valor_esperado(txt) == esperado


# --- 002/US7: valor da oferta sem buracos ---------------------------------------------------------------------------

def test_json_invalido_tenta_de_novo_e_vai_para_o_modelo_reserva():
    modelos = []

    def h(req):
        corpo = json.loads(req.content)
        modelos.append(corpo["model"])
        if corpo["model"] == extracao.MODELO_RESERVA:
            return httpx.Response(200, json=_resp({"value": 30, "unit": "percent"}))
        return httpx.Response(200, json={"choices": [{"message": {"content": "não é json"}}]})

    r = extracao.extrair_valor_oferta("30% back", "ctx", cliente=_cliente(h))
    assert r.como_dict() == {"vl": 30.0, "cd_unidade": "pc"}
    assert modelos == [extracao.MODELO_PADRAO, extracao.MODELO_PADRAO, extracao.MODELO_RESERVA]


def test_reserva_tambem_falha_registra_erro():
    ruim = {"choices": [{"message": {"content": "não é json"}}]}
    with pytest.raises(extracao.ErroExtracao):
        extracao.extrair_valor_oferta("30% back", "ctx", cliente=_cliente(lambda req: httpx.Response(200, json=ruim)))


def test_erro_http_nao_cai_no_modelo_reserva():
    with pytest.raises(extracao.ErroZDRExtracao):
        extracao.extrair_valor_oferta("30%", None, cliente=_cliente(lambda req: httpx.Response(
            404, json={"error": {"message": "No endpoints found matching your data policy"}})))


def test_restocking_grava_o_que_volta_para_o_cliente():
    from motor.sensor.valor_oferta import pos_validar

    assert pos_validar({"vl": 20.0, "cd_unidade": "pc"}, "restocking") == {"vl": 80.0, "cd_unidade": "pc",
                                                                            "fl_convertido_taxa": True}
    assert pos_validar({"vl": 80.0, "cd_unidade": "pc"}, "restocking") == {"vl": 80.0, "cd_unidade": "pc"}
    assert pos_validar({"vl": 50.0, "cd_unidade": "pc"}, "restocking") == {"vl": 50.0, "cd_unidade": "pc"}
    assert pos_validar({"vl": 20.0, "cd_unidade": "pc"}, "parcial") == {"vl": 20.0, "cd_unidade": "pc"}


def test_codigos_no_texto_completam_o_modelo():
    from types import SimpleNamespace as M

    msgs = [M(autor="cliente", texto="my order AIJZAQR1 never came"), M(autor="agente", texto="order #123456 refunded")]
    assert extracao.codigos_no_texto(msgs) == ["AIJZAQR1", "123456"]
