"""Adaptador único do Jev (OpenRouter Decisions API).

Contrato: specs/001-classificacao-atendimentos/contracts/jev-decisions.md
- Toda chamada exige ZDR (`provider.zdr`), nega coleta de dados e proíbe fallback para outro provider.
- Retry em 429/502/503 (2 s × n, até 4 tentativas).
- Erro de ZDR / nenhum provider elegível para o ciclo: `ErroZDR` (nunca cai para provider sem ZDR).
- Devolve o formato interno por pergunta (ver `Marca`).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from motor.config import config

URL = "https://openrouter.ai/api/alpha/decisions"
MODELO = "typesafe/jev-1.13"
PROVIDER = {"zdr": True, "data_collection": "deny", "allow_fallbacks": False}
RETRY_STATUS = {429, 500, 502, 503, 504, 520, 522, 524, 529}  # 5xx de borda (Cloudflare) são transitórios


class ErroJev(Exception):
    """Falha recuperável ou de schema; o chamador registra em ctl_falha."""


class ErroZDR(ErroJev):
    """Nenhum provider cumpre ZDR: o ciclo deve parar (constituição VII)."""


class ErroSemSaldo(ErroZDR):
    """HTTP 402 (sem créditos no OpenRouter): o ciclo PARA como no ZDR — a marca d'água não avança e nada é dado
    como feito (30/09: tratar como falha por item fez dias do backfill parecerem "ok" sem as marcas)."""


@dataclass(frozen=True)
class Marca:
    cd_pergunta: str
    cd_tipo: str  # choice | noul | score
    ds_resposta: str | None
    vl_prob_sim: float | None
    vl_confianca: float | None
    vl_margem: float | None
    js_probabilidades: dict[str, float] | None


@dataclass
class Resultado:
    marcas: dict[str, Marca]
    cd_versao_modelo: str
    id_leitura: str
    vl_custo_usd: float
    tokens_entrada: int = 0
    ausentes: list[str] = field(default_factory=list)


def _margem(probs: dict[str, float] | None) -> float | None:
    if not probs:
        return None
    v = sorted(probs.values(), reverse=True)
    return round(v[0] - (v[1] if len(v) > 1 else 0.0), 5)


def _para_marca(cod: str, tipo: str, ans: dict[str, Any] | None) -> Marca:
    if not ans:
        return Marca(cod, tipo, None, None, None, None, None)
    t = ans.get("type", tipo)
    if t == "noul":
        p = float(ans["noul"])
        return Marca(cod, "noul", "sim" if p >= 0.5 else "nao", p, max(p, 1 - p), abs(2 * p - 1),
                     {"sim": p, "nao": round(1 - p, 5)})
    probs = {str(k): float(v) for k, v in (ans.get("probabilities") or {}).items()}
    if t == "choice":
        resp = ans.get("choice")
    else:  # score: nível mais provável
        resp = max(probs, key=probs.get) if probs else (str(ans.get("score")) if ans.get("score") is not None else None)
    return Marca(cod, t, resp, None, ans.get("confidence"), _margem(probs), probs or None)


def perguntas_para_api(perguntas: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Converte perguntas do catálogo ({tipo, instrucao, criterios}) para o corpo da API."""
    out = {}
    for cod, q in perguntas.items():
        out[cod] = {"type": q["tipo"], "instructions": q["instrucao"], "criteria": q["criterios"]}
    return out


def decidir(
    state: dict[str, Any] | str,
    perguntas: dict[str, dict[str, Any]],
    session_id: str | None = None,
    cliente: httpx.Client | None = None,
    tentativas: int = 4,
) -> Resultado:
    corpo: dict[str, Any] = {
        "model": MODELO,
        "provider": PROVIDER,
        "state": state,
        "questions": perguntas_para_api(perguntas),
    }
    if session_id:
        corpo["session_id"] = session_id[:256]
    headers = {"Authorization": f"Bearer {config().openrouter_api_key.get_secret_value()}"}
    http = cliente or httpx.Client(timeout=120)  # fechamento manda o caso inteiro + Ficha; 60 s estourava com o Jev lento
    try:
        for n in range(1, tentativas + 1):
            try:
                r = http.post(URL, json=corpo, headers=headers)
            except httpx.TransportError:  # timeout/queda de rede: transitório, tenta de novo (30/09: Jev lento no backfill)
                if n < tentativas:
                    time.sleep(3 * n)
                    continue
                raise
            if r.status_code in RETRY_STATUS and n < tentativas:
                time.sleep(2 * n)
                continue
            if r.status_code == 402 or (r.status_code == 403 and "limit" in r.text.lower()):  # sem crédito / limite da chave
                raise ErroSemSaldo("HTTP 402: sem créditos no OpenRouter — adicionar saldo e rodar de novo")
            if r.status_code >= 400:
                txt = r.text[:300].lower()
                if "zdr" in txt or "no endpoints found" in txt or "data policy" in txt or "data_collection" in txt:
                    raise ErroZDR(f"HTTP {r.status_code}: nenhum provider cumpre ZDR/data_collection")
                raise ErroJev(f"HTTP {r.status_code}: {r.text[:200]}")
            d = r.json()
            break
    finally:
        if cliente is None:
            http.close()

    answers = d.get("answers") or {}
    marcas, ausentes = {}, []
    for cod, q in perguntas.items():
        if cod not in answers:
            ausentes.append(cod)
        marcas[cod] = _para_marca(cod, q["tipo"], answers.get(cod))
    usage = d.get("usage") or {}
    return Resultado(
        marcas=marcas,
        cd_versao_modelo=d.get("model", MODELO),
        id_leitura=d.get("id", ""),
        vl_custo_usd=float(usage.get("cost") or 0.0),
        tokens_entrada=int(usage.get("input_tokens") or 0),
        ausentes=ausentes,
    )
