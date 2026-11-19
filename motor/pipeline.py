"""Registra as etapas do ciclo na ordem (motor/ciclo.py executa).

Ordem: espelho (+ caso provisório) → ficha (pedido/dinheiro, com a pessoa inteira) → casos (reagrupar e completar o
caso com TODAS as conversas dele) → sensor (marcas por mensagem) → valor da oferta → fechamento (leitura do motivo,
sob demanda, lendo o caso inteiro) → encerramento (por que perdeu e satisfação dos casos que acabaram de encerrar)
→ Extrato (regras do funil + tudo junto).
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from motor.caso_real import caso_real
from motor.casos import cria_caso_por_conversa, reagrupar
from motor.ciclo import etapa
from motor.config import paralelo
from motor.extrato import montar
from motor.fechamento import ler_encerramento, ler_motivo, precisa_reler_motivo
from motor.fontes.espelho import gravar_contatos, gravar_espelho
from motor.identificacao.etapa import ficha
from motor.parametros import parametro
from motor.persistencia import ciclo as ctl
from motor.persistencia.db import engine
from motor.sensor import etapa as sensor
from motor.sensor import valor_oferta
from motor.sensor.jev import ErroZDR

log = logging.getLogger(__name__)

ORDEM_FAIXA = {"alta": 0, "a_confirmar": 1, "indefinido": 2}
CAMPOS_EXTRATO_US1 = ["cd_motivo_principal", "cd_submotivo", "fl_motivo_real_diferente", "fl_era_salvavel",
                      "cd_por_que_perdeu", "vl_satisfacao_fim", "cd_faixa_min"]


@etapa("espelho")
def _espelho(ctx) -> None:
    with engine().begin() as conn:
        gravar_espelho(conn, ctx.conversas, ctx.historico)
        gravar_contatos(conn, ctx.contatos)
        ctx.caso_por_conversa = cria_caso_por_conversa(conn, ctx.historico)
    ctx.casos_tocados |= set(ctx.caso_por_conversa.values())


@etapa("etiquetas")
def _etiquetas(ctx) -> None:
    """Relógio do Chatwoot sem mensagem nova (spec 001, US6 cenário 2): conversas que mudaram só de etiqueta ou status
    desde o último ciclo, com 1 h de folga, têm o marcador "caso real", as etiquetas e o status atualizados. Nenhuma
    leitura é refeita. No backfill (relógio simulado) não roda: o espelho já lê as etiquetas atuais."""
    from sqlalchemy import text

    from motor.fontes import chatwoot
    from motor.fontes.espelho import linhas_conversas

    if ctx.relogio is not None:
        return
    with engine().connect() as conn:
        ult = conn.execute(text("SELECT MAX(dt_ini_utc) FROM ctl_ciclo WHERE cd_status IN ('ok', 'parcial') "
                                "AND id_ciclo < :c"), {"c": ctx.id_ciclo}).scalar()
    if ult is None:
        return
    desde = (ult - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with chatwoot.conexao() as cn:
        ids = [i for i in chatwoot.conversas_com_etiqueta_alterada(cn, desde) if i not in ctx.conversas]
        metas = chatwoot.conversas(cn, ids) if ids else {}
    if not metas:
        return
    with engine().begin() as conn:
        for r in linhas_conversas(metas):
            conn.execute(text("UPDATE dim_conversa SET fl_caso_real = :fl_caso_real, ds_etiquetas = :ds_etiquetas, "
                              "cd_status = :cd_status, dt_atualizacao_utc = :dt_atualizacao_utc "
                              "WHERE id_conversa = :id_conversa"), r)
    ctx.contar(itens=len(metas))


@etapa("ficha")
def _ficha(ctx) -> None:
    ficha(ctx)


@etapa("casos")
def _casos(ctx) -> None:
    """Reagrupa (mesmo cliente + mesmo grupo de pedido; sem pedido: mesma pessoa na janela — US3) e completa o
    contexto com todas as conversas dos casos tocados, para o fechamento ler o caso inteiro (não só o que chegou)."""
    with engine().begin() as conn:
        fusoes = reagrupar(conn)
    for conv, caso in list(ctx.caso_por_conversa.items()):
        if caso in fusoes:
            ctx.caso_por_conversa[conv] = fusoes[caso]
    for velho, fica in fusoes.items():
        ctx.casos_tocados.discard(velho)
        ctx.casos_tocados.add(fica)
    completar_casos(ctx)


def completar_casos(ctx) -> None:
    from sqlalchemy import bindparam, text

    from motor.fontes import chatwoot

    casos = sorted(set(ctx.caso_por_conversa.values()))
    if not casos:
        return
    with engine().connect() as conn:
        pares = conn.execute(text("SELECT id_conversa, id_caso FROM ponte_caso_conversa WHERE id_caso IN :c")
                             .bindparams(bindparam("c", expanding=True)), {"c": casos}).fetchall()
    faltam = sorted({conv for conv, _ in pares if conv not in ctx.historico})
    if faltam:
        with chatwoot.conexao() as cn:
            ctx.historico.update(chatwoot.mensagens_das_conversas(cn, faltam))
            metas = chatwoot.conversas(cn, faltam)
            ctx.conversas.update({k: v for k, v in metas.items() if k not in ctx.conversas})
            novos = sorted({m["contact_id"] for m in metas.values() if m.get("contact_id")} - set(ctx.contatos))
            ctx.contatos.update(chatwoot.contatos(cn, novos))
    for conv, caso in pares:
        ctx.caso_por_conversa[conv] = caso
    ctx.casos_tocados |= set(casos)


@etapa("dinheiro")
def _dinheiro(ctx) -> None:
    """Relógio do dinheiro (spec 001 T077, FR "evento financeiro novo em qualquer tempo"): todo pedido ligado a um caso
    que recebeu evento novo no lake depois da marca d'água tem a Ficha e o Extrato refeitos, mesmo com a conversa
    parada há meses. Não chama o Jev nas mensagens. A marca avança para a carga mais nova vista."""
    from sqlalchemy import text

    from motor.contagem_lake import dias_mudados, gravar_contagens
    from motor.fontes.lake import consulta, contagem_por_dia, grupos_com_evento_nos_dias, sql_do_arquivo
    from motor.identificacao.etapa import refazer_casos

    marca = ctx.marca_lake or (ctx.agora - timedelta(days=2)).replace(tzinfo=None)
    try:
        df = consulta(sql_do_arquivo("eventos_novos.sql"), {"marca": marca.strftime("%Y-%m-%d %H:%M:%S")})
        # carga atrasada da silver chega com _extracted_at antigo: a contagem por dia pega (A5, 01/10)
        cont = contagem_por_dia()
        with engine().connect() as conn:
            mudou = dias_mudados(conn, cont)
        atrasados = grupos_com_evento_nos_dias(sorted(f"{g}|{d}" for g, d in mudou["eventos"]))
    except Exception as e:  # noqa: BLE001 — lake fora do ar: tenta no próximo ciclo, a marca não anda
        log.warning("relógio do dinheiro sem lake neste ciclo (%s)", repr(e)[:200])
        return
    grupos = list({(g, p) for g, p in zip(df["cd_gateway"], df["id_grupo_pedido"], strict=True)}
                  | {(g, p) for g, p in zip(atrasados["cd_gateway"], atrasados["id_grupo_pedido"], strict=True)})
    casos: set[int] = set()
    with engine().connect() as conn:
        for i in range(0, len(grupos), 500):
            cond = " OR ".join(f"(cd_gateway = '{g}' AND id_grupo_pedido = '{p}')" for g, p in grupos[i:i + 500]
                               if "'" not in str(g) + str(p))
            if cond:
                casos |= {r[0] for r in conn.execute(text(f"SELECT DISTINCT id_caso FROM fct_ficha_pedido WHERE {cond}"))}
    casos -= ctx.casos_tocados  # os do ciclo já passam pela Ficha
    if casos:
        r = refazer_casos(sorted(casos))
        ctx.vl_custo_usd += r["vl_custo_usd"]
        ctx.casos_tocados |= casos  # Extrato e histórico de compras refeitos neste ciclo
    ctx.contar(itens=len(casos))
    cargas = [x for x in df["dt_carga"] if x]
    if cargas:
        ctx.nova_marca_lake = datetime.fromisoformat(str(max(cargas))[:26])
    dias_novos = mudou["eventos"] | mudou["transacoes"]
    if cargas or dias_novos:  # carga nova no lake: procura o pedido de TODO caso sem pedido (para sempre)
        _buscar_pendentes(ctx, dias_novos)
    with engine().begin() as conn:
        gravar_contagens(conn, cont, ctx.agora)


def _buscar_pendentes(ctx, dias_novos: set[tuple[str, str]] | None = None) -> None:
    from motor.identificacao.etapa import buscar_pendentes, refazer_casos

    try:
        marca = ctx.marca_lake or (ctx.agora - timedelta(days=2)).replace(tzinfo=None)
        achados = buscar_pendentes(engine(), marca, dias_novos=dias_novos) - ctx.casos_tocados
    except Exception as e:  # noqa: BLE001 — tenta de novo na próxima carga
        log.warning("busca contínua de pedido falhou neste ciclo (%s)", repr(e)[:200])
        return
    if achados:
        r = refazer_casos(sorted(achados))
        ctx.vl_custo_usd += r["vl_custo_usd"]
        ctx.casos_tocados |= achados


MAX_TENTATIVAS = 5
LIMITE_FALHAS_CICLO = 300


@etapa("falhas")
def _falhas(ctx) -> None:
    """Nova tentativa das falhas pendentes (princípio II; spec 002, correções da validação). O que falhou antes volta ao
    ciclo pelo caminho normal: a Ficha é refeita aqui; mensagens e casos entram no contexto, e o sensor, o valor da
    oferta, o fechamento e o Extrato fazem o resto. Resolvidas no fim do ciclo (`_falhas_fim`) se não falharem de novo."""
    from sqlalchemy import bindparam, text

    from motor.identificacao.etapa import refazer_casos

    ctx.inicio_falhas = datetime.now(UTC).replace(tzinfo=None)
    with engine().begin() as conn:  # falha de caso que sumiu numa fusão nunca vai dar certo: resolve
        conn.execute(text("UPDATE ctl_falha f LEFT JOIN dim_caso d ON d.id_caso = f.id_alvo SET f.fl_resolvida = 1 "
                          "WHERE f.fl_resolvida = 0 AND f.cd_alvo = 'caso' AND d.id_caso IS NULL"))
    with engine().connect() as conn:
        pend = [f for f in ctl.falhas_pendentes(conn, limite=LIMITE_FALHAS_CICLO) if f.qt_tentativas < MAX_TENTATIVAS]
        if not pend:
            ctx.falhas_do_ciclo = []
            return
        msgs = [f.id_alvo for f in pend if f.cd_alvo == "mensagem"]
        caso_da_msg = dict(conn.execute(text(
            "SELECT m.id_mensagem, p.id_caso FROM dim_mensagem m JOIN ponte_caso_conversa p ON p.id_conversa = m.id_conversa "
            "WHERE m.id_mensagem IN :ids").bindparams(bindparam("ids", expanding=True)), {"ids": msgs or [0]}).fetchall())
        casos = {f.id_alvo for f in pend if f.cd_alvo == "caso"} | set(caso_da_msg.values())
        conv_do_caso = dict(conn.execute(text(
            "SELECT id_caso, MIN(id_conversa) FROM ponte_caso_conversa WHERE id_caso IN :c GROUP BY id_caso").bindparams(
            bindparam("c", expanding=True)), {"c": sorted(casos) or [0]}).fetchall())
    ficha = sorted({f.id_alvo for f in pend if f.cd_alvo == "caso" and f.cd_etapa in ("ficha", "ficha_extracao")})
    if ficha:
        r = refazer_casos(ficha)
        ctx.vl_custo_usd += r["vl_custo_usd"]
    for caso, conv in conv_do_caso.items():
        ctx.caso_por_conversa.setdefault(conv, caso)
    completar_casos(ctx)  # carrega todas as conversas desses casos e marca como tocados
    ctx.forcar_motivo = {f.id_alvo for f in pend if f.cd_alvo == "caso" and f.cd_etapa in ("fechamento", "reprocesso_002")}
    ctx.falhas_do_ciclo = pend
    ctx.contar(itens=len(pend))


@etapa("historico")
def _historico(ctx) -> None:
    """Histórico completo de compras das pessoas tocadas no ciclo, no banco (fct_cliente_pedido; spec 002)."""
    from motor.historico import atualizar, atualizar_nomes, atualizar_transacoes, clientes_dos_casos

    with engine().begin() as conn:
        clientes = clientes_dos_casos(conn, ctx.casos_tocados)
        try:
            ctx.contar(itens=atualizar(conn, clientes))
            atualizar_transacoes(conn, clientes)
            atualizar_nomes(conn, clientes)
        except Exception as e:  # noqa: BLE001 — lake fora do ar não derruba o ciclo; a próxima rodada regrava
            log.warning("histórico de compras não atualizado neste ciclo (%s)", repr(e)[:200])


@etapa("sensor")
def _sensor(ctx) -> None:
    sensor.marcar(ctx, engine())


@etapa("valor_oferta")
def _valor_oferta(ctx) -> None:
    valor_oferta.extrair(ctx, engine())


def _resumos_do_ciclo(casos: list[int]) -> dict[int, dict]:
    """order_summary de todos os casos do ciclo numa chamada (Ficha + histórico; lê o lake em lote).

    Falha do lake não derruba o fechamento: sem resumo o Jev decide só pelo texto (como no catálogo v2).
    Conexão própria e descartável: o lake leva minutos e o RDS derruba conexão parada.
    """
    if not casos:
        return {}
    from motor.identificacao.resumo_pedido import resumos_com_historico

    conn = engine().connect()
    try:
        return resumos_com_historico(conn, casos)
    except Exception as e:  # noqa: BLE001
        log.warning("order_summary indisponível no ciclo (%s); fechamento segue só com o texto", repr(e)[:200])
        return {}
    finally:
        try:
            conn.invalidate()
        except Exception:  # noqa: BLE001
            pass


SEM_MENSAGEM_CLIENTE = {
    "cd_motivo_principal": "Sem demanda do cliente", "cd_submotivo": "Sem mensagem do cliente",
    "fl_motivo_real_diferente": None, "fl_era_salvavel": None, "cd_por_que_perdeu": None, "vl_satisfacao_fim": None,
    "_faixas": {"C1": "alta", "C2": "alta"},  # regra determinística: certeza total
    "_respostas": {"C1": {"resp": "Sem demanda do cliente", "conf": 1.0},
                   "C2_sem_demanda_do_cliente": {"resp": "Sem mensagem do cliente", "conf": 1.0}},
}


@etapa("fechamento")
def _fechamento(ctx) -> None:
    """Leitura do motivo sob demanda (002/US5): na 1ª mensagem do cliente e de novo só quando a regra manda
    (motivo sem confiança alta + mensagem com conteúdo, outro motivo declarado, caso reaberto). Em paralelo."""
    por_caso: dict[int, list[int]] = {}
    for conv, caso in ctx.caso_por_conversa.items():
        por_caso.setdefault(caso, []).append(conv)
    ctx.fechamentos = {}
    candidatos = {}
    for caso, convs in por_caso.items():
        msgs = sorted((m for c in convs for m in ctx.historico.get(c, [])), key=lambda m: (m.dt_utc, m.id))
        if any(m.autor == "cliente" for m in msgs):
            meta = ctx.conversas.get(convs[0], {})
            candidatos[caso] = (msgs, meta.get("cd_canal", "email"), meta.get("nm_caixa"))
        else:
            # taxonomia v3 (regra `sem_mensagem`): caso sem texto do cliente é decidido por REGRA, sem chamar o Jev
            ctx.fechamentos[caso] = {**SEM_MENSAGEM_CLIENTE, "_faixas": dict(SEM_MENSAGEM_CLIENTE["_faixas"]),
                                     "_respostas": dict(SEM_MENSAGEM_CLIENTE["_respostas"])}
    ler = _quem_rele(ctx, candidatos)
    ctx.contar(reaproveitados=len(candidatos) - len(ler))
    tarefas = [(caso, *candidatos[caso]) for caso in ler]
    resumos = _resumos_do_ciclo([t[0] for t in tarefas])
    with ThreadPoolExecutor(paralelo(16)) as ex:
        futuros = {ex.submit(ler_motivo, msgs, canal, caixa, caso, resumos.get(caso)): (caso, msgs)
                   for caso, msgs, canal, caixa in tarefas}
        for fut, (caso, msgs) in futuros.items():
            try:
                res, custo, chamadas = fut.result()
            except ErroZDR:
                raise
            except Exception as e:  # noqa: BLE001
                with engine().begin() as conn:
                    ctl.registrar_falha(conn, "caso", caso, "fechamento", repr(e))
                ctx.qt_falhas += 1
                continue
            ctx.vl_custo_usd += custo
            ctx.contar(itens=1, chamadas=chamadas)
            res["id_mensagem_ult_leitura_motivo"] = max(m.id for m in msgs)
            ctx.fechamentos[caso] = res


def _quem_rele(ctx, candidatos: dict) -> list[int]:
    """Aplica `precisa_reler_motivo` com o que já está gravado: motivo e faixa vigentes, status do caso (antes do
    Extrato deste ciclo) e as marcas A12/A2 das mensagens novas do cliente (o sensor já rodou)."""
    from sqlalchemy import bindparam, text

    if not candidatos:
        return []
    casos = sorted(candidatos)
    novas_ids = {m.id for m in ctx.mensagens}
    with engine().connect() as conn:
        atual = {r[0]: r[1:] for r in conn.execute(text(
            "SELECT e.id_caso, e.cd_motivo_principal, e.cd_submotivo, d.cd_status_caso, i.cd_faixa "
            "FROM dim_caso d LEFT JOIN fct_caso_extrato e ON e.id_caso = d.id_caso "
            "LEFT JOIN fct_caso_indicador i ON i.id_caso = d.id_caso AND i.cd_indicador = 'motivo' "
            "AND i.dt_vigencia_fim IS NULL WHERE d.id_caso IN :c").bindparams(bindparam("c", expanding=True)),
            {"c": casos})}
        ids_cli = [m.id for caso in casos for m in candidatos[caso][0] if m.id in novas_ids and m.autor == "cliente"]
        marcas: dict[int, dict] = {}
        if ids_cli:
            for idm, cod, resp, p, fx in conn.execute(text(
                    "SELECT id_mensagem, cd_pergunta, ds_resposta, vl_prob_sim, cd_faixa FROM fct_mensagem_marca "
                    "WHERE cd_pergunta IN ('A12', 'A2') AND id_mensagem IN :ids").bindparams(
                    bindparam("ids", expanding=True)), {"ids": ids_cli}):
                marcas.setdefault(idm, {})[cod] = (resp, float(p) if p is not None else None, fx)
    min_chars = int(parametro("fechamento_min_caracteres_conteudo", 40))
    forcar = getattr(ctx, "forcar_motivo", set())
    ler = []
    for caso in casos:
        if caso in forcar:  # a leitura falhou num ciclo anterior: lê de novo
            ler.append(caso)
            continue
        msgs = candidatos[caso][0]
        motivo, sub, status, faixa = atual.get(caso, (None, None, None, None))
        if sub == SEM_MENSAGEM_CLIENTE["cd_submotivo"]:
            motivo = None  # o "sem demanda" foi por regra: a 1ª mensagem do cliente pede leitura (FR-018)
        novas = [m for m in msgs if m.id in novas_ids]
        novas_cli = []
        for m in novas:
            if m.autor != "cliente":
                continue
            mk = marcas.get(m.id, {})
            a12, a2 = mk.get("A12"), mk.get("A2")
            novas_cli.append({"a12": (a12[0], a12[2]) if a12 else None, "a2_p": a2[1] if a2 else None,
                              "qt_caracteres": len((m.texto or "").strip())})
        if precisa_reler_motivo(motivo, faixa, novas_cli, reabriu=(status == "encerrado" and bool(novas)),
                                min_caracteres=min_chars):
            ler.append(caso)
    return ler


@etapa("encerramento")
def _encerramento(ctx) -> None:
    """Leitura do encerramento (002/US5, FR-021): "por que perdeu" e satisfação, uma vez, quando o caso encerra
    (48 h sem mensagem) — de novo só se reabrir e encerrar outra vez. Pega casos que nenhum ciclo tocou."""
    from sqlalchemy import text

    from motor.fontes import chatwoot

    agora = ctx.agora
    horas = parametro("caso_encerrado_horas", 48)
    limite = int(parametro("encerramento_max_casos_ciclo", 2000))
    with engine().connect() as conn:
        casos = [r[0] for r in conn.execute(text(SQL_ENCERRAMENTO), {
            "desde": (agora - timedelta(days=90)).replace(tzinfo=None),
            "corte": (agora - timedelta(hours=horas)).replace(tzinfo=None), "n": limite})]
        if not casos:
            return
        pares = conn.execute(text("SELECT id_caso, id_conversa FROM ponte_caso_conversa WHERE id_caso IN ("
                                  + ",".join(map(str, casos)) + ")")).fetchall()
    convs = sorted({c for _, c in pares})
    with chatwoot.conexao() as cn:
        hist = chatwoot.mensagens_das_conversas(cn, convs)
        metas = chatwoot.conversas(cn, convs)
    por_caso: dict[int, list[int]] = {}
    for caso, conv in pares:
        por_caso.setdefault(caso, []).append(conv)
    resumos = _resumos_do_ciclo(casos)
    tarefas = []
    for caso in casos:
        msgs = sorted((m for c in por_caso.get(caso, []) for m in hist.get(c, [])), key=lambda m: (m.dt_utc, m.id))
        if any(m.autor == "cliente" for m in msgs):
            meta = metas.get(por_caso[caso][0], {})
            tarefas.append((caso, msgs, meta.get("cd_canal", "email"), meta.get("nm_caixa")))
    with ThreadPoolExecutor(paralelo(16)) as ex:
        futuros = {ex.submit(ler_encerramento, msgs, canal, caixa, caso, resumos.get(caso)): caso
                   for caso, msgs, canal, caixa in tarefas}
        for fut, caso in futuros.items():
            try:
                res, custo, chamadas = fut.result()
            except ErroZDR:
                raise
            except Exception as e:  # noqa: BLE001
                with engine().begin() as conn:
                    ctl.registrar_falha(conn, "caso", caso, "encerramento", repr(e))
                ctx.qt_falhas += 1
                continue
            ctx.vl_custo_usd += custo
            ctx.contar(itens=1, chamadas=chamadas)
            res["dt_leitura_encerramento_utc"] = agora
            atual = ctx.fechamentos.get(caso)
            if atual:  # o caso também teve leitura de motivo neste ciclo: junta as duas
                res = {**atual, **{k: v for k, v in res.items() if not k.startswith("_")},
                       "_faixas": {**atual.get("_faixas", {}), **res["_faixas"]},
                       "_respostas": {**atual.get("_respostas", {}), **res["_respostas"]}}
            ctx.fechamentos[caso] = res
            ctx.casos_tocados.add(caso)


SQL_ENCERRAMENTO = f"""
SELECT x.id_caso
FROM (SELECT p.id_caso, MAX(m.dt_envio_utc) AS dt_ult, MAX(m.cd_autor = 'cliente') AS tem_cliente
      FROM ponte_caso_conversa p
      JOIN dim_caso d     ON d.id_caso = p.id_caso AND d.dt_abertura_utc >= :desde
      JOIN dim_mensagem m ON m.id_conversa = p.id_conversa
      GROUP BY p.id_caso) x
JOIN dim_caso d          ON d.id_caso = x.id_caso
JOIN fct_caso_extrato e  ON e.id_caso = x.id_caso
WHERE x.tem_cliente = 1 AND x.dt_ult <= :corte AND {caso_real()}
  AND (e.dt_leitura_encerramento_utc IS NULL OR e.dt_leitura_encerramento_utc < x.dt_ult)
ORDER BY x.dt_ult
LIMIT :n"""


@etapa("extrato")
def _extrato(ctx) -> None:
    agora = ctx.agora
    eng = engine()

    def um(caso: int) -> None:
        import time

        from sqlalchemy.exc import OperationalError

        for n in range(1, 4):  # deadlock (1213) / lock wait (1205): tenta de novo
            try:
                with eng.begin() as conn:
                    montar(conn, caso, getattr(ctx, "fechamentos", {}).get(caso), agora,
                           dt_ultima_carga_lake=getattr(ctx, "dt_ultima_carga_lake", None))
                return
            except OperationalError as e:
                if n == 3 or not any(c in str(e.orig) for c in ("1213", "1205")):
                    raise
                time.sleep(0.5 * n)

    with ThreadPoolExecutor(4) as ex:  # um caso por transação; 4 no máximo (RDS compartilhado com produção)
        futuros = {ex.submit(um, caso): caso for caso in sorted(ctx.casos_tocados)}
        ctx.contar(itens=len(futuros))
        for fut, caso in futuros.items():
            try:
                fut.result()
            except Exception as e:  # noqa: BLE001
                with eng.begin() as conn:
                    ctl.registrar_falha(conn, "caso", caso, "extrato", repr(e))
                ctx.qt_falhas += 1


@etapa("falhas_fim")
def _falhas_fim(ctx) -> None:
    """Resolve as falhas que voltaram ao ciclo e não falharam de novo (a marca, a extração ou o caso foram refeitos)."""
    from sqlalchemy import bindparam, text

    pend = getattr(ctx, "falhas_do_ciclo", [])
    if not pend:
        return
    ids_msg = [f.id_alvo for f in pend if f.cd_alvo == "mensagem"] or [0]
    with engine().begin() as conn:
        refalhou = {(r[0], r[1], r[2]) for r in conn.execute(text(
            "SELECT cd_alvo, id_alvo, cd_etapa FROM ctl_falha WHERE fl_resolvida = 0 AND dt_ultima_utc >= :ini"),
            {"ini": ctx.inicio_falhas})}
        marcadas = {r[0] for r in conn.execute(text("SELECT DISTINCT id_mensagem FROM fct_mensagem_marca WHERE id_mensagem IN :i")
                                                .bindparams(bindparam("i", expanding=True)), {"i": ids_msg})}
        extraidas = {r[0] for r in conn.execute(text(
            "SELECT id_alvo FROM fct_extracao WHERE cd_alvo = 'mensagem' AND cd_tipo = 'valor_oferta' AND id_alvo IN :i")
            .bindparams(bindparam("i", expanding=True)), {"i": ids_msg})}
        ok = [f for f in pend if resolvida(f, refalhou, marcadas, extraidas, ctx.casos_tocados)]
        for f in ok:
            ctl.resolver_falha(conn, f.id_falha)
    ctx.contar(itens=len(ok))


def resolvida(f, refalhou: set, marcadas: set, extraidas: set, tocados: set) -> bool:
    """Uma falha que voltou ao ciclo está resolvida se não falhou de novo e o alvo foi refeito."""
    if (f.cd_alvo, f.id_alvo, f.cd_etapa) in refalhou:
        return False
    if f.cd_alvo == "mensagem":
        return f.id_alvo in (extraidas if f.cd_etapa == "valor_oferta" else marcadas)
    return f.id_alvo in tocados
