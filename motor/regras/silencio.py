"""Silêncio do cliente (T069, FR-021, US4 cenários 2–4) — episódios para `fct_episodio_silencio`.

Um episódio = um turno nosso (mensagens do agente seguidas, sem mensagem do cliente no meio).
- Início (`dt_inicio_utc`, `id_mensagem_agente`): a última mensagem nossa antes do silêncio. Mensagens
  nossas a menos de `cobranca_min` da anterior são o mesmo turno e movem o início para frente.
- Cobrança: mensagem nossa `cobranca_min` (30) ou mais depois da mensagem nossa anterior, sem resposta
  do cliente no meio. Cobrança NÃO move o início (o silêncio continua contando do mesmo ponto).
- `cd_na_mesa`: marca B3 da mensagem de início (`indefinido` → None).
- Estado: `ativo` (sem resposta, < 24 h até `agora`) · `sumido` (sem resposta, ≥ 24 h) · `voltou` (o cliente
  escreveu depois de ≥ 24 h, com o tempo de retorno) · `respondido` (o cliente respondeu antes de 24 h;
  "episódio fechado, sem sumiço" no data-model §3).
- O sumido é calculado pelo tempo, INDEPENDENTE de a conversa estar resolvida/adiada (FR-021).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from motor.regras.negociacao import Mensagem, para_utc, pior_faixa

SUMIDO_HORAS = 24
COBRANCA_MIN = 30


@dataclass(frozen=True)
class Episodio:
    nr_episodio: int
    idx_mensagem_agente: int
    id_mensagem_agente: int | str | None
    cd_na_mesa: str | None
    dt_inicio_utc: datetime
    qt_cobrancas: int
    qt_min_ate_1a_cobranca: float | None
    cd_estado: str  # ativo · sumido · voltou · respondido
    dt_retorno_utc: datetime | None
    qt_horas_retorno: float | None
    cd_faixa: str  # faixa da marca B3 usada ('alta' quando não houve marca)

    @property
    def fl_passou_24h(self) -> bool:
        """Registro permanente de que ficou calado ≥ 24 h (vale mesmo depois de voltar)."""
        return self.cd_estado in ("sumido", "voltou")


@dataclass(frozen=True)
class Silencio:
    episodios: tuple[Episodio, ...]
    cd_estado_silencio: str | None  # ativo · sumido · voltou (None = nenhuma mensagem nossa)
    qt_cobrancas: int
    fl_sumido_na_oferta: bool
    cd_faixa_min: str


def silencios(
    msgs: Sequence[Mensagem],
    *,
    agora: datetime | str,
    sumido_horas: float = SUMIDO_HORAS,
    cobranca_min: float = COBRANCA_MIN,
    sinais_atividade: Iterable[object] = (),
) -> Silencio:
    """`sinais_atividade` (resolvida/adiada/reaberta) é aceito, mas de propósito NÃO altera o sumido."""
    del sinais_atividade  # FR-021: sumido independe de a conversa estar resolvida
    agora = para_utc(agora)
    lim_sumido = timedelta(hours=sumido_horas)
    lim_cobranca = timedelta(minutes=cobranca_min)

    turnos: list[tuple[list[int], int | None]] = []  # (índices do agente, índice da resposta do cliente)
    atual: list[int] = []
    for i, m in enumerate(msgs):
        if m.autor == "agente":
            atual.append(i)
        elif atual:
            turnos.append((atual, i))
            atual = []
    if atual:
        turnos.append((atual, None))

    episodios: list[Episodio] = []
    for nr, (idxs, i_resp) in enumerate(turnos, start=1):
        inicio, cobrancas, ant = idxs[0], [], idxs[0]
        for j in idxs[1:]:
            if msgs[j].dt_utc - msgs[ant].dt_utc >= lim_cobranca:
                cobrancas.append(j)
            elif not cobrancas:
                inicio = j  # ainda é o mesmo turno: o silêncio começa na última mensagem
            ant = j
        m0 = msgs[inicio]
        b3 = m0.marca("B3")
        na_mesa = b3.resp if b3 is not None and b3.resp != "indefinido" else None

        if i_resp is not None:
            dt_ret = msgs[i_resp].dt_utc
            horas = (dt_ret - m0.dt_utc).total_seconds() / 3600
            estado = "voltou" if dt_ret - m0.dt_utc >= lim_sumido else "respondido"
        else:
            dt_ret, horas = None, None
            estado = "sumido" if agora - m0.dt_utc >= lim_sumido else "ativo"

        episodios.append(Episodio(
            nr_episodio=nr,
            idx_mensagem_agente=inicio,
            id_mensagem_agente=m0.id_mensagem,
            cd_na_mesa=na_mesa,
            dt_inicio_utc=m0.dt_utc,
            qt_cobrancas=len(cobrancas),
            qt_min_ate_1a_cobranca=((msgs[cobrancas[0]].dt_utc - m0.dt_utc).total_seconds() / 60
                                    if cobrancas else None),
            cd_estado=estado,
            dt_retorno_utc=dt_ret,
            qt_horas_retorno=horas,
            cd_faixa=b3.faixa if na_mesa is not None else "alta",
        ))

    if not episodios:
        estado_caso = None
    elif episodios[-1].cd_estado == "sumido":
        estado_caso = "sumido"
    elif any(e.cd_estado == "voltou" for e in episodios):
        estado_caso = "voltou"
    else:
        estado_caso = "ativo"

    return Silencio(
        episodios=tuple(episodios),
        cd_estado_silencio=estado_caso,
        qt_cobrancas=sum(e.qt_cobrancas for e in episodios),
        fl_sumido_na_oferta=any(e.fl_passou_24h and e.cd_na_mesa == "oferta" for e in episodios),
        cd_faixa_min=pior_faixa(*(e.cd_faixa for e in episodios)),
    )
