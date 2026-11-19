"""Orquestrador do ciclo horário (T038).

Dois relógios (spec US6): mensagens novas do Chatwoot (marca d'água por message.id) e eventos novos de
dinheiro no lake (marca d'água por dt_ultimo_evento_utc). Etapas plugáveis, preenchidas pelas user stories:

  fontes → identificação (Ficha) → casos → sensor → regras → fechamento → Extrato → persistência

Idempotente: rodar de novo sem novidade não grava nada (hist_* só muda quando o hash muda).
Falha num item vai para ctl_falha e é reprocessada no ciclo seguinte; erro de ZDR para o ciclo.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from motor.fontes import chatwoot, lake
from motor.persistencia import ciclo as ctl
from motor.persistencia.db import engine


@dataclass
class Contexto:
    id_ciclo: int
    desde_id: int
    ate_id: int
    mensagens: list = field(default_factory=list)        # MensagemCW novas
    conversas: dict = field(default_factory=dict)        # id -> meta da conversa
    historico: dict = field(default_factory=dict)        # id_conversa -> todas as mensagens (contexto)
    contatos: dict = field(default_factory=dict)         # id_contato -> e-mail/telefone SÓ em memória
    caso_por_conversa: dict = field(default_factory=dict)
    casos_tocados: set = field(default_factory=set)
    qt_falhas: int = 0
    vl_custo_usd: float = 0.0
    etapa_atual: str = ""
    dt_ultima_carga_lake: datetime | None = None          # frescor do lake, lido 1x por ciclo (002, FR-009)
    relogio: datetime | None = None                       # backfill: hora da última mensagem do ciclo (None = agora)
    marca_lake: datetime | None = None                    # relógio do dinheiro: última carga do lake já vista
    nova_marca_lake: datetime | None = None
    custo_etapa: dict = field(default_factory=dict)       # nome -> contagens da etapa (FR-025, gravado em ctl_ciclo_etapa)

    @property
    def agora(self) -> datetime:
        """Relógio das regras de tempo (encerrado em 48 h, sumido em 24 h, prazo do aceite). No backfill é a hora da
        última mensagem do ciclo: o caso é visto como estava naquele momento, e não como "encerrado" porque hoje já
        passou de 48 h (002, medição do dia útil)."""
        return self.relogio or datetime.now(UTC)

    def contar(self, itens: int = 0, chamadas: int = 0, reaproveitados: int = 0) -> None:
        """Soma volume na etapa em curso. O custo e o tempo da etapa são medidos pelo `rodar` (delta)."""
        c = self.custo_etapa.setdefault(self.etapa_atual, _vazio())
        c["qt_itens"] += itens
        c["qt_chamadas_ia"] += chamadas
        c["qt_reaproveitados"] += reaproveitados


def _vazio() -> dict:
    return {"qt_itens": 0, "qt_chamadas_ia": 0, "qt_reaproveitados": 0, "vl_custo_usd": 0.0, "qt_segundos": 0.0}


Etapa = Callable[[Contexto], None]
ETAPAS: list[tuple[str, Etapa]] = []  # (nome, função) — registradas pelas user stories


def etapa(nome: str) -> Callable[[Etapa], Etapa]:
    def reg(fn: Etapa) -> Etapa:
        ETAPAS.append((nome, fn))
        return fn
    return reg


def rodar(ate_id: int | None = None, desde_utc: str | None = None, lote: int = 5000, desde_id: int | None = None) -> str:
    """`desde_utc` só vale no PRIMEIRO ciclo (sem marca d'água); padrão: última hora.

    `desde_id` (só backfill): começa depois deste messages.id, ignorando a marca d'água global — permite processar
    um dia antigo depois de um dia mais novo (cada dia com a sua faixa de ids)."""
    eng = engine()
    with eng.begin() as conn:
        id_ciclo = ctl.abrir_ciclo(conn)
        marca = ctl.ultima_marca_dagua(conn)
    status = "ok"
    with chatwoot.conexao() as cn:
        topo = ate_id or chatwoot.max_id_mensagem(cn)
        inicio = desde_id if desde_id is not None else marca.id_mensagem_max
        if not inicio:
            desde = desde_utc or (datetime.now(UTC) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
            inicio = chatwoot.primeiro_id_desde(cn, desde)
        ctx = Contexto(id_ciclo, inicio, topo)
        ctx.marca_lake = marca.dt_evento_max
        ctx.mensagens = chatwoot.novas_mensagens(cn, ctx.desde_id, topo, limite=lote)
        if ate_id is not None and ctx.mensagens:  # backfill: relógio simulado na última mensagem do ciclo
            ctx.relogio = max(datetime.fromisoformat(str(m.dt_utc).replace("Z", "+00:00")) for m in ctx.mensagens)
        ids = sorted({m.id_conversa for m in ctx.mensagens})
        ctx.conversas = chatwoot.conversas(cn, ids)
        ctx.historico = chatwoot.mensagens_das_conversas(cn, ids)
        ctx.contatos = chatwoot.contatos(cn, sorted({c['contact_id'] for c in ctx.conversas.values() if c.get('contact_id')}))
    try:
        ctx.dt_ultima_carga_lake = lake.ultima_carga_eventos()
    except Exception as e:  # noqa: BLE001 — sem o frescor, nenhum aceite vira "Manteve a compra" neste ciclo
        print(f"aviso: não consegui ler a última carga do lake ({e!r}); aceites ficam aguardando o banco")
    tempos: list[str] = []
    try:
        for nome, fn in ETAPAS:
            ctx.etapa_atual = nome
            t_etapa, custo_antes = time.monotonic(), ctx.vl_custo_usd
            try:
                fn(ctx)
            finally:
                c = ctx.custo_etapa.setdefault(nome, _vazio())
                c["qt_segundos"] += time.monotonic() - t_etapa
                c["vl_custo_usd"] += ctx.vl_custo_usd - custo_antes
            tempos.append(f"{nome} {time.monotonic() - t_etapa:.0f}s")
    except BaseException:
        # Qualquer erro de etapa (inclusive ZDR): o ciclo falha e a marca d'água NÃO avança —
        # as mensagens deste ciclo voltam no próximo (princípio II: nada é descartado).
        status = "falhou"
        raise
    finally:
        nova_marca = ctx.mensagens[-1].id if ctx.mensagens else ctx.desde_id
        if status == "ok" and ctx.qt_falhas:
            status = "parcial"
        with eng.begin() as conn:
            ctl.fechar_ciclo(conn, id_ciclo, status,
                             marca=ctl.MarcaDagua(nova_marca if status != "falhou" else ctx.desde_id,
                                                  (ctx.nova_marca_lake or marca.dt_evento_max) if status != "falhou"
                                                  else marca.dt_evento_max),
                             qt_mensagens=len(ctx.mensagens), qt_casos=len(ctx.casos_tocados),
                             qt_falhas=ctx.qt_falhas, vl_custo_usd=ctx.vl_custo_usd)
            ctl.gravar_etapas(conn, id_ciclo, ctx.custo_etapa)
    print(f"ciclo {id_ciclo}: {status} · {len(ctx.mensagens)} mensagens novas · {len(ctx.conversas)} conversas · "
          f"{ctx.qt_falhas} falhas · US$ {ctx.vl_custo_usd:.4f}" + (f" · tempos: {', '.join(tempos)}" if tempos else ""))
    return status
