"""Regras de dinheiro (T057, FR-020/022/023, US2 cenários 8–11) — funções puras sobre a Ficha.

Entrada por grupo: `vl_em_jogo_usd` e a lista `eventos` do grupo (como vem da consulta T026, já com
`cd_autor_estorno` juntado em T059). Todo evento conta como estorno (refund, chargeback, alerta), e o
valor é usado como está na silver (regra de fidelidade, sem abs()).

Imposto (30/09): `vl_em_jogo_usd` vem COM imposto e o `vl_usd` do evento vem SEM; o imposto do estorno vem em
`vl_iva_usd` e a soma em `vl_total_usd`. % estornado, retido e desfecho usam o TOTAL (mesma base do em jogo);
`vl_estornado_usd` continua sem imposto, como na silver.

Tempos do caso: `dt_primeira_msg_cliente_utc` (ponto zero) e `dt_primeira_resposta_utc` (nossa 1ª
resposta; None = ainda não respondemos → a espera não terminou).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

AUTORES_FORA_GEX = frozenset({"buygoods", "self_service", "disputa"})
AUTOR_LOGICALL = "logicall"

JA_TRATADO = "ja_tratado"
MIGROU_NA_ESPERA = "migrou_na_espera"

# Desfecho do dinheiro (nomes da 002, FR-010b): dizem só o que aconteceu com o dinheiro.
# Não confundir com o TIPO DE OFERTA `reembolso_total` (negociacao.py), que não muda.
SEM_ESTORNO = "sem_estorno"
ESTORNO_PARCIAL = "estorno_parcial"
ESTORNO_COM_RESTOCKING = "estorno_com_restocking"
ESTORNO_TOTAL = "estorno_total"
DISPUTA = "disputa"
DESFECHOS = (SEM_ESTORNO, ESTORNO_PARCIAL, ESTORNO_COM_RESTOCKING, ESTORNO_TOTAL, DISPUTA)

PC_TOTAL = Decimal("0.995")
RESTOCKING_MIN = Decimal("0.79")
RESTOCKING_MAX = Decimal("0.81")


def _dec(v) -> Decimal:
    return Decimal(str(v)) if v is not None else Decimal(0)


def _dt(v) -> datetime:
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v))


def _pc(vl: Decimal, em_jogo: Decimal) -> Decimal:
    return (vl / em_jogo).quantize(Decimal("0.0001")) if em_jogo else Decimal(0)


def _vl_total(e: Mapping) -> Decimal:
    """Valor do evento com imposto; eventos antigos (sem os campos novos) valem `vl_usd`."""
    if e.get("vl_total_usd") is not None:
        return _dec(e.get("vl_total_usd"))
    return _dec(e.get("vl_usd")) + _dec(e.get("vl_iva_usd"))


def eh_disputa(cd_tipo_evento: str | None) -> bool:
    """chargeback* e alerta_chargeback (mesmo critério da SQL: LIKE '%chargeback%')."""
    return "chargeback" in (cd_tipo_evento or "").lower()


def desfecho_financeiro(pc_estornado: Decimal | float, fl_disputa: bool) -> str:
    """Ordem do contrato: disputa → ≥0,995 total → 0,79–0,81 restocking → >0 parcial → sem estorno."""
    pc = _dec(pc_estornado)
    if fl_disputa:
        return DISPUTA
    if pc >= PC_TOTAL:
        return ESTORNO_TOTAL
    if RESTOCKING_MIN <= pc <= RESTOCKING_MAX:
        return ESTORNO_COM_RESTOCKING
    if pc > 0:
        return ESTORNO_PARCIAL
    return SEM_ESTORNO


@dataclass(frozen=True)
class DinheiroGrupo:
    id_grupo_pedido: str | None
    vl_em_jogo_usd: Decimal
    vl_estornado_usd: Decimal  # sem imposto (como na silver)
    vl_estornado_iva_usd: Decimal
    vl_estornado_total_usd: Decimal  # com imposto: base de pc, retido e desfecho
    pc_estornado: Decimal
    vl_retido_usd: Decimal
    fl_disputa: bool
    cd_desfecho_financeiro: str
    fl_ja_feito_antes: bool
    fl_perdido_na_espera: bool
    cd_outro_canal_gex: str | None
    fl_negociavel: bool  # ainda havia o que negociar quando o cliente escreveu (estorno antes < total)


@dataclass(frozen=True)
class DinheiroCaso:
    grupos: tuple[DinheiroGrupo, ...]
    vl_em_jogo_usd: Decimal
    vl_estornado_usd: Decimal  # sem imposto
    vl_estornado_total_usd: Decimal  # com imposto
    vl_retido_usd: Decimal
    cd_desfecho_financeiro: str | None  # o do maior grupo (vl_em_jogo)
    fl_disputa: bool
    fl_ja_feito_antes: bool  # todos os grupos já feitos antes
    fl_perdido_na_espera: bool  # algum grupo
    cd_outro_canal_gex: str | None  # ja_tratado tem precedência sobre migrou_na_espera
    fl_negociavel: bool  # algum grupo


def regras_grupo(
    vl_em_jogo_usd,
    eventos: Iterable[Mapping] | None,
    dt_primeira_msg_cliente_utc: datetime,
    dt_primeira_resposta_utc: datetime | None,
    id_grupo_pedido: str | None = None,
) -> DinheiroGrupo:
    em_jogo = _dec(vl_em_jogo_usd)
    evs = [(e, _dt(e["dt_evento_utc"]), _vl_total(e)) for e in (eventos or [])]
    t0, t1 = dt_primeira_msg_cliente_utc, dt_primeira_resposta_utc

    estornado = sum((v for _, _, v in evs), Decimal(0))  # com imposto
    sem_imposto = sum((_dec(e.get("vl_usd")) for e, _, _ in evs), Decimal(0))
    pc = _pc(estornado, em_jogo)
    fl_disputa = any(eh_disputa(e.get("cd_tipo_evento")) for e, _, _ in evs)

    antes = [(e, v) for e, dt, v in evs if dt < t0]
    na_espera = [e for e, dt, _ in evs if dt >= t0 and (t1 is None or dt < t1)]

    def autor(e: Mapping) -> str | None:
        return e.get("cd_autor_estorno")

    pc_antes = _pc(sum((v for _, v in antes), Decimal(0)), em_jogo)
    total_antes = bool(antes) and pc_antes >= PC_TOTAL
    fl_ja_feito_antes = total_antes and all(autor(e) in AUTORES_FORA_GEX for e, _ in antes)
    fl_perdido_na_espera = any(autor(e) in AUTORES_FORA_GEX for e in na_espera)

    if any(autor(e) == AUTOR_LOGICALL for e, _ in antes):
        outro_canal = JA_TRATADO
    elif any(autor(e) == AUTOR_LOGICALL for e in na_espera):
        outro_canal = MIGROU_NA_ESPERA
    else:
        outro_canal = None

    return DinheiroGrupo(
        id_grupo_pedido=id_grupo_pedido,
        vl_em_jogo_usd=em_jogo,
        vl_estornado_usd=sem_imposto,
        vl_estornado_iva_usd=estornado - sem_imposto,
        vl_estornado_total_usd=estornado,
        pc_estornado=pc,
        vl_retido_usd=em_jogo - estornado,
        fl_disputa=fl_disputa,
        cd_desfecho_financeiro=desfecho_financeiro(pc, fl_disputa),
        fl_ja_feito_antes=fl_ja_feito_antes,
        fl_perdido_na_espera=fl_perdido_na_espera,
        cd_outro_canal_gex=outro_canal,
        fl_negociavel=not total_antes,
    )


def regras_caso(
    grupos: Sequence[Mapping],
    dt_primeira_msg_cliente_utc: datetime,
    dt_primeira_resposta_utc: datetime | None,
) -> DinheiroCaso:
    """`grupos`: linhas da Ficha com `vl_em_jogo_usd`, `eventos` e (opcional) `id_grupo_pedido`."""
    res = tuple(
        regras_grupo(g["vl_em_jogo_usd"], g.get("eventos"), dt_primeira_msg_cliente_utc,
                     dt_primeira_resposta_utc, g.get("id_grupo_pedido"))
        for g in grupos
    )
    maior = max(res, key=lambda r: r.vl_em_jogo_usd, default=None)
    canais = {r.cd_outro_canal_gex for r in res}
    return DinheiroCaso(
        grupos=res,
        vl_em_jogo_usd=sum((r.vl_em_jogo_usd for r in res), Decimal(0)),
        vl_estornado_usd=sum((r.vl_estornado_usd for r in res), Decimal(0)),
        vl_estornado_total_usd=sum((r.vl_estornado_total_usd for r in res), Decimal(0)),
        vl_retido_usd=sum((r.vl_retido_usd for r in res), Decimal(0)),
        cd_desfecho_financeiro=maior.cd_desfecho_financeiro if maior else None,
        fl_disputa=any(r.fl_disputa for r in res),
        fl_ja_feito_antes=bool(res) and all(r.fl_ja_feito_antes for r in res),
        fl_perdido_na_espera=any(r.fl_perdido_na_espera for r in res),
        cd_outro_canal_gex=JA_TRATADO if JA_TRATADO in canais
        else MIGROU_NA_ESPERA if MIGROU_NA_ESPERA in canais else None,
        fl_negociavel=any(r.fl_negociavel for r in res),
    )
