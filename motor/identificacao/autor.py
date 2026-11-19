"""Régua do autor do estorno (T028): aplica catalogo/v1/autor_estorno.yaml às notas da BuyGoods.

5 valores: gex · logicall · buygoods · self_service · disputa (ou `ignorar` para pedido de teste).
Gex = nome do executor igual a um agente do Chatwoot (dim_agente, sem o sufixo de time) ou de-para manual.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from motor.config import RAIZ

REGUA = RAIZ / "catalogo/v1/autor_estorno.yaml"


def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


@dataclass(frozen=True)
class Autor:
    cd_autor: str
    subcategoria: str
    ds_autor: str | None
    regra: str
    a_confirmar: bool = False
    fl_devolucao: bool = False


@lru_cache
def _regras(caminho: Path = REGUA) -> list[dict]:
    return yaml.safe_load(caminho.read_text())["regras"]


def classificar(texto: str | None, author: str | None, executor: str | None,
                agentes_gex: dict[str, str | None], regras: list[dict] | None = None) -> Autor:
    """`agentes_gex`: nome normalizado (sem sufixo de time) -> e-mail do agente."""
    campos = {"texto": texto or "", "autor": author or "", "executor": executor or ""}

    def ds(regra: dict, email: str | None = None) -> str | None:
        alvo = regra.get("ds_autor")
        if alvo == "email_agente":
            return email
        return (campos.get(alvo) or None) if alvo else None

    for r in regras or _regras():
        if r.get("tipo") == "padrao_final":
            return Autor(r["cd_autor"], r["subcategoria"], ds(r), r["id"])
        valor = campos.get(r.get("campo", ""), "")
        if r.get("tipo") == "nome_agente_chatwoot":
            n = norm(valor)
            if n and n in agentes_gex:
                return Autor(r["cd_autor"], r["subcategoria"], ds(r, agentes_gex[n]), r["id"])
            continue
        if "de_para" in r:
            for dp in r["de_para"]:
                if norm(valor) == norm(dp["nome"]):
                    return Autor(dp["cd_autor"], r["subcategoria"], ds(r), r["id"], bool(dp.get("a_confirmar")))
            continue
        if "igual" in r and norm(valor) in {norm(x) for x in r["igual"]}:
            return Autor(r["cd_autor"], r["subcategoria"], ds(r), r["id"], fl_devolucao=bool(r.get("fl_devolucao")))
        if "padrao" in r and re.search(r["padrao"], valor, re.IGNORECASE):
            return Autor(r["cd_autor"], r["subcategoria"], ds(r), r["id"], fl_devolucao=bool(r.get("fl_devolucao")))
    return Autor("buygoods", "sem_regra", None, "sem_regra")


def agentes_gex_do_banco(conn) -> dict[str, str | None]:
    from sqlalchemy import text

    rows = conn.execute(text("SELECT nm_agente, ds_email FROM dim_agente WHERE fl_humano")).fetchall()
    return {norm(n): e for n, e in rows}
