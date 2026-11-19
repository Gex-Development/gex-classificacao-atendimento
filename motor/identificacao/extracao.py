"""Extração por LLM (research R5).

Identificadores (T054), valor da oferta (T066) e rastreio de devolução (T074).

Chamadas via OpenRouter chat completions, sempre com ZDR (constituição VII):
`provider = {zdr: true, data_collection: "deny", allow_fallbacks: false, require_parameters: true}`,
saída estruturada (`response_format` json_schema estrito) e temperatura 0.

- É a ÚNICA etapa que manda e-mail/telefone em claro a um modelo externo (exceção prevista no princípio VII).
- Os candidatos ficam só em memória: quem chama calcula os hashes (motor.identificacao.normaliza) antes de
  qualquer busca ou persistência.
- Nenhum texto de conversa, candidato ou código de rastreio vai para log ou para mensagem de exceção.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from motor.config import config

URL = "https://openrouter.ai/api/v1/chat/completions"
MODELO_PADRAO = "openai/gpt-4.1-mini"  # escolhido no bake-off de 29/09 (research R5)
MODELO_RESERVA = "anthropic/claude-haiku-4.5"  # 002/FR-029: resposta fora do formato; ZDR validado no bake-off
PROVIDER = {"zdr": True, "data_collection": "deny", "allow_fallbacks": False, "require_parameters": True}
RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_CHARS_MSG = 3000
MAX_CHARS_CONVERSA = 60000

_dormir = time.sleep  # trocado nos testes


from motor.sensor.jev import ErroZDR as _ErroZDRJev  # noqa: E402


class ErroExtracao(Exception):
    """Falha da extração (HTTP, schema, JSON). A mensagem nunca contém texto da conversa."""


class ErroZDRExtracao(ErroExtracao, _ErroZDRJev):
    """Nenhum provider cumpre ZDR (ou sem saldo): para o ciclo. Também é um ErroZDR do Jev, para que toda etapa
    que já para no ZDR (ex.: `except ErroZDR: raise` da Ficha) pare aqui também."""


class ErroSemSaldoExtracao(ErroZDRExtracao):
    """HTTP 402 (sem créditos no OpenRouter)."""


@dataclass(frozen=True)
class Uso:
    cd_modelo: str
    vl_custo_usd: float
    vl_latencia_s: float
    tokens_entrada: int = 0
    tokens_saida: int = 0


@dataclass
class Candidatos:
    pedidos: list[str] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)
    telefones: list[str] = field(default_factory=list)
    uso: Uso | None = None

    def vazio(self) -> bool:
        return not (self.pedidos or self.emails or self.telefones)


@dataclass(frozen=True)
class ValorOferta:
    vl: float | None
    cd_unidade: str | None  # "pc" | "usd" | None
    uso: Uso | None = None

    def como_dict(self) -> dict[str, Any]:
        return {"vl": self.vl, "cd_unidade": self.cd_unidade}


@dataclass(frozen=True)
class RastreioDevolucao:
    fl_informado: bool
    ds_transportadora: str | None
    ds_rastreio_mascarado: str | None  # só os 4 últimos caracteres; o código completo nunca sai daqui
    uso: Uso | None = None


# --------------------------------------------------------------------------------------------- prompts

_PROMPT_IDS = """You extract identifiers from a customer-support conversation so the customer's order can be \
looked up in our sales database. Read the WHOLE conversation (customer and agent messages, including quoted \
e-mail history and signatures).
Return:
- order_ids: every order / transaction / receipt / invoice identifier cited by anyone \
(e.g. 8-char codes like A2KZ8KVJ or ADKZ2XXW-B001, ClickBank receipts, numeric order numbers like #123456). \
Copy them exactly as written.
- emails: every e-mail address that may be the CUSTOMER's purchase e-mail \
(the customer may write it with noise, \
e.g. "john at gmail dot com" -> john@gmail.com). Exclude our own company / support / no-reply addresses.
- phones: phone numbers of the customer written in the text, digits only (keep the country code if present).
Do not invent anything; use empty lists when nothing is found. Never return names."""

_PROMPT_OFERTA = """You read ONE message written by a customer-support agent that makes a retention offer \
(e.g. a partial refund to keep the product). Extract the amount offered to the customer:
- value: the number offered (e.g. 15 for "15%", 47.04 for "$47.04", 15 for "fifteen dollars"). If several \
amounts are offered, return the main (largest) refund / discount offered in this message.
- unit: "percent" when it is a percentage, "usd" when it is a money amount.
If the same offer is stated both as a percentage and as its dollar equivalent (e.g. "15% ($161.40)"), return \
the percentage.
Return value=0 and unit="none" when the message has no explicit amount (e.g. a free bonus, a replacement, \
a generic "partial refund"). Use the context only to disambiguate; extract only what THIS message offers.
Restocking: when the offer is a return with a restocking fee (e.g. "full refund minus a 20% restocking fee"), \
the value is the percentage that goes BACK to the customer (80), not the fee (20)."""

_PROMPT_RASTREIO = """You read a message from a customer-support conversation about returning a product. \
Decide whether the message provides a RETURN shipment tracking number (the customer sending the product back \
to us). An outbound delivery tracking of the original order does not count.
- tracking_provided: true only if a return tracking number is written in the message.
- carrier: the carrier name if mentioned (e.g. USPS, UPS, FedEx, DHL), else "".
- tracking_code: the tracking number as written, else ""."""


def _schema(nome: str, props: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": nome,
            "strict": True,
            "schema": {
                "type": "object",
                "properties": props,
                "required": list(props),
                "additionalProperties": False,
            },
        },
    }


# Sem campos anuláveis: o Claude (Bedrock/Vertex) recusa `null` em schema estrito; "vazio" = 0 / "none" / "".
_LISTA = {"type": "array", "items": {"type": "string"}}
SCHEMA_IDS = _schema("identifiers", {"order_ids": _LISTA, "emails": _LISTA, "phones": _LISTA})
SCHEMA_OFERTA = _schema(
    "offer_value",
    {
        "value": {"type": "number"},
        "unit": {"type": "string", "enum": ["percent", "usd", "none"]},
    },
)
SCHEMA_RASTREIO = _schema(
    "return_tracking",
    {
        "tracking_provided": {"type": "boolean"},
        "carrier": {"type": "string"},
        "tracking_code": {"type": "string"},
    },
)


# --------------------------------------------------------------------------------------------- normalização

_SUFIXO = re.compile(r"-[A-Z]\d+$")  # igual ao regexp_replace de motor/fontes/sql/pedido_destino.sql
_EMAIL_OK = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalizar_pedido(codigo: str) -> str | None:
    """Maiúsculas, sem '#', sem espaços e sem o sufixo -B00n/-L00n. None se vazio."""
    c = re.sub(r"\s+", "", (codigo or "")).replace("#", "").upper().strip(".,;:")
    c = _SUFIXO.sub("", c)
    return c or None


def _unicos(xs: list[str | None]) -> list[str]:
    out: list[str] = []
    for x in xs:
        if x and x not in out:
            out.append(x)
    return out


def _normalizar_emails(xs: list[str]) -> list[str]:
    return _unicos(
        [e.strip().strip("<>.,;").lower() if _EMAIL_OK.match(e.strip().strip("<>.,;")) else None for e in xs]
    )


def _normalizar_telefones(xs: list[str]) -> list[str]:
    out = []
    for t in xs:
        dig = re.sub(r"[^0-9]", "", t or "")
        out.append(dig if len(dig) >= 7 and not re.fullmatch(r"0+", dig) else None)
    return _unicos(out)


def mascarar_rastreio(codigo: str | None) -> str | None:
    c = re.sub(r"\s+", "", codigo or "")
    if not c:
        return None
    return "****" + c[-4:] if len(c) > 4 else "****"


# --------------------------------------------------------------------------------------------- HTTP


def _chamar(
    sistema: str,
    usuario: str,
    schema: dict[str, Any],
    modelo: str,
    cliente: httpx.Client | None,
    tentativas: int = 4,
    max_tokens: int = 800,
) -> tuple[dict[str, Any], Uso]:
    corpo = {
        "model": modelo,
        "provider": PROVIDER,
        "temperature": 0,
        "max_tokens": max_tokens,
        "response_format": schema,
        "usage": {"include": True},
        "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}],
    }
    headers = {"Authorization": f"Bearer {config().openrouter_api_key.get_secret_value()}"}
    http = cliente or httpx.Client(timeout=120)
    t0 = time.monotonic()
    try:
        for n in range(1, tentativas + 1):
            try:
                r = http.post(URL, json=corpo, headers=headers)
            except httpx.TransportError as e:
                if n < tentativas:
                    _dormir(2 * n)
                    continue
                raise ErroExtracao(f"falha de rede: {type(e).__name__}") from None
            if r.status_code in RETRY_STATUS and n < tentativas:
                _dormir(2 * n)
                continue
            if r.status_code == 402 or (r.status_code == 403 and "limit" in r.text.lower()):  # sem crédito / limite da chave
                raise ErroSemSaldoExtracao("HTTP 402: sem créditos no OpenRouter — adicionar saldo e rodar de novo")
            if r.status_code >= 400:
                msg = _msg_erro(r)
                if any(
                    k in msg.lower() for k in ("zdr", "no endpoints found", "data policy", "data_collection")
                ):
                    raise ErroZDRExtracao(f"HTTP {r.status_code}: nenhum provider cumpre ZDR/data_collection")
                raise ErroExtracao(f"HTTP {r.status_code}: {msg[:200]}")
            d = r.json()
            break
    finally:
        if cliente is None:
            http.close()
    latencia = time.monotonic() - t0
    if d.get("error"):
        raise ErroExtracao(f"erro do provider: {str((d['error'] or {}).get('code', ''))[:50]}")
    try:
        conteudo = d["choices"][0]["message"]["content"] or ""
        conteudo = re.sub(r"^```(?:json)?\s*|\s*```$", "", conteudo.strip())
        saida = json.loads(conteudo)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError):
        raise ErroExtracao("resposta fora do schema (JSON inválido)") from None
    if not isinstance(saida, dict):
        raise ErroExtracao("resposta fora do schema (não é objeto)")
    u = d.get("usage") or {}
    uso = Uso(
        d.get("model", modelo),
        float(u.get("cost") or 0.0),
        round(latencia, 3),
        int(u.get("prompt_tokens") or 0),
        int(u.get("completion_tokens") or 0),
    )
    return saida, uso


def _msg_erro(r: httpx.Response) -> str:
    try:
        e = r.json().get("error") or {}
        return str(e.get("message") or e)
    except Exception:
        return ""


def _transcricao(msgs: list[Any]) -> str:
    linhas = []
    for m in msgs:
        quem = "CUSTOMER" if getattr(m, "autor", "") == "cliente" else "AGENT"
        linhas.append(f"[{quem}] {(getattr(m, 'texto', '') or '')[:MAX_CHARS_MSG]}")
    t = "\n\n".join(linhas)
    if len(t) > MAX_CHARS_CONVERSA:  # mantém início e fim (identificadores costumam estar nas pontas)
        meio = MAX_CHARS_CONVERSA // 2
        t = t[:meio] + "\n\n[...]\n\n" + t[-meio:]
    return t


# --------------------------------------------------------------------------------------------- API pública


def extrair_identificadores(
    msgs: list[Any], modelo: str = MODELO_PADRAO, cliente: httpx.Client | None = None
) -> Candidatos:
    """Lê a conversa inteira (`.autor`, `.texto`) e devolve os candidatos normalizados, só em memória.
    Resposta fora do formato: nova tentativa e modelo reserva (002/FR-029)."""
    return _com_reserva(lambda m: _identificadores(msgs, m, cliente), modelo)


def _com_reserva(fn, modelo: str):
    """Mesmo modelo de novo e depois o reserva, só para resposta fora do formato; erro de HTTP/ZDR sobe direto."""
    erro: ErroExtracao | None = None
    for m in (modelo, modelo, MODELO_RESERVA):
        try:
            return fn(m)
        except ErroZDRExtracao:
            raise
        except ErroExtracao as e:
            if "fora do schema" not in str(e):
                raise
            erro = e
    raise erro  # type: ignore[misc]


def _identificadores(msgs: list[Any], modelo: str, cliente: httpx.Client | None) -> Candidatos:
    saida, uso = _chamar(_PROMPT_IDS, _transcricao(msgs), SCHEMA_IDS, modelo, cliente)
    try:
        pedidos = _unicos([normalizar_pedido(str(x)) for x in saida.get("order_ids") or []])
        emails = _normalizar_emails([str(x) for x in saida.get("emails") or []])
        telefones = _normalizar_telefones([str(x) for x in saida.get("phones") or []])
    except (TypeError, AttributeError):
        raise ErroExtracao("resposta fora do schema (identificadores)") from None
    return Candidatos(pedidos, emails, telefones, uso)


def extrair_valor_oferta(
    texto_msg: str,
    contexto: str | None = None,
    modelo: str = MODELO_PADRAO,
    cliente: httpx.Client | None = None,
) -> ValorOferta:
    """Valor citado numa mensagem do agente já marcada como oferta (B1 = sim). Resposta fora do formato: tenta de
    novo no mesmo modelo e depois no modelo reserva, antes de registrar falha (002/FR-029)."""
    usuario = (
        f"CONTEXT (previous messages):\n{contexto[-4000:]}\n\n" if contexto else ""
    ) + f"AGENT MESSAGE WITH THE OFFER:\n{(texto_msg or '')[:MAX_CHARS_MSG]}"
    return _com_reserva(lambda m: _valor(usuario, m, cliente), modelo)


def _valor(usuario: str, modelo: str, cliente: httpx.Client | None) -> ValorOferta:
    saida, uso = _chamar(_PROMPT_OFERTA, usuario, SCHEMA_OFERTA, modelo, cliente, max_tokens=200)
    vl, un = saida.get("value"), saida.get("unit")
    try:
        vl = float(vl) if vl is not None else None
    except (TypeError, ValueError):
        raise ErroExtracao("resposta fora do schema (valor)") from None
    cd = {"percent": "pc", "usd": "usd"}.get(un) if un else None
    if vl is None or cd is None or vl <= 0 or (cd == "pc" and vl > 100):
        return ValorOferta(None, None, uso)
    return ValorOferta(round(vl, 2), cd, uso)


def extrair_rastreio_devolucao(
    texto: str, modelo: str = MODELO_PADRAO, cliente: httpx.Client | None = None
) -> RastreioDevolucao:
    """Diz se a mensagem traz rastreio de DEVOLUÇÃO e a transportadora; o código sai só mascarado."""
    saida, uso = _chamar(
        _PROMPT_RASTREIO, (texto or "")[:MAX_CHARS_MSG], SCHEMA_RASTREIO, modelo, cliente, max_tokens=200
    )
    informado = bool(saida.get("tracking_provided"))
    codigo = saida.get("tracking_code") if informado else None
    transp = saida.get("carrier") if informado else None
    transp = str(transp).strip()[:40] or None if transp else None
    return RastreioDevolucao(informado, transp, mascarar_rastreio(codigo), uso)


def codigos_no_texto(msgs: list[Any]) -> list[str]:
    """Códigos de pedido pelo padrão (o mesmo que a máscara usa), de cliente e de agente, já normalizados."""
    from motor.sensor.state import _PEDIDO

    return _unicos([normalizar_pedido(x) for m in msgs for x in _PEDIDO.findall(getattr(m, "texto", "") or "")])


def extrair_candidatos(ctx, caso) -> list[dict]:
    """Adaptador para o gancho da etapa da Ficha: roda só quando o contato não deu match.

    Exceção documentada à máscara de PII (FR-031): aqui o texto vai sem máscara porque o objetivo é justamente
    ler e-mail/telefone/nº de pedido. ZDR obrigatório; nada é gravado em claro (a Ficha só usa hashes).
    """
    if getattr(ctx, "so_regex", False):  # passada barata: só os códigos do padrão de pedido, sem o modelo
        return [{"cd_tipo": "pedido", "valor": p} for p in codigos_no_texto(caso.msgs)]
    c = extrair_identificadores(caso.msgs)
    if c.uso is not None and ctx is not None:
        ctx.vl_custo_usd = getattr(ctx, "vl_custo_usd", 0.0) + c.uso.vl_custo_usd
    # o modelo às vezes não devolve um código que está no texto (caso 738145, 02/10): junta os do padrão de pedido
    pedidos = _unicos(list(c.pedidos) + codigos_no_texto(caso.msgs))
    return ([{"cd_tipo": "pedido", "valor": p} for p in pedidos]
            + [{"cd_tipo": "email", "valor": e} for e in c.emails]
            + [{"cd_tipo": "telefone", "valor": t} for t in c.telefones])
