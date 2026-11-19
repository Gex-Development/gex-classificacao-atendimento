"""Etapa do sensor (T043): marca cada mensagem nova com o bloco A (cliente) ou B (agente) do catálogo.

- `state` = conversa até a mensagem-alvo, PII mascarada (motor/sensor/state.py).
- Uma chamada ao Jev por mensagem, com todas as perguntas do bloco (paralelas no Jev).
- Faixa de confiança por pergunta (motor/sensor/faixas.py) — toda marca é gravada, qualquer faixa.
- Cache por (hs_conteudo, versão do catálogo) só para mensagens de AGENTE (respostas prontas repetidas).
- Falha numa mensagem vai para ctl_falha; ErroZDR sobe e para o ciclo.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from functools import lru_cache

from motor.catalogo import carregar
from motor.config import paralelo
from motor.fontes.espelho import hs_conteudo
from motor.parametros import parametro
from motor.persistencia import ciclo as ctl
from motor.persistencia.db import tx
from motor.persistencia.repositorio import gravar_lote_com_historico
from motor.sensor import jev
from motor.sensor.faixas import faixa
from motor.sensor.state import Msg, montar

VERSAO_CATALOGO = "v3.4"  # 01/10 revisão caso a caso: C6 (upsell × Confiança) e C7 (A7, A10); v3.3: C5 só o que a regra não decide; v3.2: sem A8, B5, C3; v3.1: sem A1, B6, B7, C4
WORKERS = 24  # padrão; PARALELO_IA no .env sobrepõe (ver motor.config.paralelo)
CAMPOS_HASH = ["cd_tipo", "ds_resposta", "vl_prob_sim", "vl_confianca", "js_probabilidades", "cd_faixa",
               "cd_versao_catalogo"]


CONTEXTO_AGENTE_PADRAO = 10  # cat_parametro.contexto_msgs_agente (teste de 01/10: 95–99% das respostas iguais)


@lru_cache
def perguntas(bloco: str, versao: str = VERSAO_CATALOGO) -> dict[str, dict]:
    cat, erros = carregar(versao)
    if erros:
        raise RuntimeError(f"catálogo {versao} inválido: {erros[:3]}")
    return {p.codigo: {"tipo": p.tipo, "instrucao": p.instrucao, "criterios": p.criterios,
                       "alto": p.cortes.alto, "baixo": p.cortes.baixo}
            for p in cat.perguntas if p.bloco == bloco}


def _linha(id_msg: int, cod: str, m: jev.Marca, q: dict, r: jev.Resultado, custo: float) -> dict:
    base = m.vl_prob_sim if m.cd_tipo == "noul" else m.vl_confianca
    fx = faixa(m.cd_tipo, base, q["alto"], q["baixo"]) if base is not None else "indefinido"
    return {"id_mensagem": id_msg, "cd_pergunta": cod, "cd_tipo": m.cd_tipo, "ds_resposta": m.ds_resposta,
            "vl_prob_sim": m.vl_prob_sim, "vl_confianca": m.vl_confianca, "vl_margem": m.vl_margem,
            "js_probabilidades": json.dumps(m.js_probabilidades) if m.js_probabilidades else None,
            "cd_faixa": fx, "cd_versao_catalogo": VERSAO_CATALOGO, "cd_versao_modelo": r.cd_versao_modelo,
            "id_leitura": r.id_leitura, "vl_custo_usd": custo, "dt_leitura_utc": datetime.now(UTC).replace(tzinfo=None)}


def marcar(ctx, eng) -> None:
    """Classifica ctx.mensagens (novas) usando ctx.historico como contexto; grava marcas e soma custo."""
    novos = {m.id for m in ctx.mensagens}
    # mensagens antigas das conversas tocadas que ainda não têm marca (1ª vez que a conversa aparece no motor)
    todos = [m.id for msgs in ctx.historico.values() for m in msgs]
    if todos:
        from sqlalchemy import bindparam, text

        q = text("SELECT DISTINCT id_mensagem FROM fct_mensagem_marca WHERE id_mensagem IN :ids"
                 ).bindparams(bindparam("ids", expanding=True))
        with tx(eng) as conn:
            marcados = {r[0] for r in conn.execute(q, {"ids": todos})}
        novos |= {i for i in todos if i not in marcados}
    tarefas = []
    for id_conv, msgs in ctx.historico.items():
        conv = ctx.conversas.get(id_conv, {})
        smsgs = [Msg(m.autor, m.dt_utc, m.texto) for m in msgs]
        for i, m in enumerate(msgs):
            if m.id in novos:
                tarefas.append((m, i, smsgs, conv))

    cache: dict[str, tuple[jev.Resultado, dict]] = {}
    n_ctx = int(parametro("contexto_msgs_agente", CONTEXTO_AGENTE_PADRAO))

    def um(t):
        m, i, smsgs, conv = t
        bloco = "B_agente" if m.autor == "agente" else "A_cliente"
        qs = perguntas(bloco)
        chave = f"{hs_conteudo(m.texto)}:{VERSAO_CATALOGO}" if m.autor == "agente" else None
        if chave and chave in cache:
            return m, qs, cache[chave][0], 0.0
        if m.autor == "agente":  # 002/FR-023: perguntas do agente só com as últimas N mensagens (alvo incluído)
            ini = max(0, i + 1 - n_ctx)
            st = montar(smsgs[ini:], i - ini, conv.get("cd_canal", "email"), conv.get("nm_caixa"))
        else:  # perguntas do cliente: a conversa inteira até a mensagem (o contexto curto mudou 4% a 9% delas)
            st = montar(smsgs, i, conv.get("cd_canal", "email"), conv.get("nm_caixa"))
        from motor.fechamento import decidir_com_corte  # conversa grande demais: relê encolhida (07/10)

        r = decidir_com_corte(st, {k: {kk: v[kk] for kk in ("tipo", "instrucao", "criterios")} for k, v in qs.items()},
                              session_id=f"conv-{m.id_conversa}")
        if chave:
            cache[chave] = (r, qs)
        return m, qs, r, r.vl_custo_usd

    linhas, total = [], 0
    with ThreadPoolExecutor(paralelo(WORKERS)) as ex:
        futuros = [ex.submit(um, t) for t in tarefas]
        for f, t in zip(futuros, tarefas, strict=True):
            try:
                m, qs, r, custo = f.result()
            except jev.ErroZDR:
                raise
            except Exception as e:  # noqa: BLE001 — falha individual vai para ctl_falha
                with tx(eng) as _c:
                    ctl.registrar_falha(_c, "mensagem", t[0].id, "sensor", repr(e))
                ctx.qt_falhas += 1
                continue
            ctx.vl_custo_usd += custo
            ctx.contar(itens=1, chamadas=1 if custo else 0, reaproveitados=0 if custo else 1)
            por_q = custo / max(len(qs), 1)
            linhas += [_linha(m.id, cod, marca, qs[cod], r, por_q) for cod, marca in r.marcas.items()]
            if len(linhas) >= LOTE_GRAVACAO:  # grava em lotes: dá para acompanhar e falha não perde tudo
                total += _gravar(eng, linhas)
                linhas = []
    total += _gravar(eng, linhas)
    ctx.qt_marcas = total


LOTE_GRAVACAO = 400


def remarcar(eng, ids_mensagem, codigos, versao: str, gravar: bool = True, paralelo_ia: int = WORKERS):
    """Relê só as perguntas `codigos` (bloco do cliente) das mensagens dadas com o catálogo `versao`, com o mesmo contexto
    da marca normal (a conversa inteira até a mensagem). Usado quando um critério muda (revisão caso a caso, v3.4): não
    relê as outras perguntas nem as outras mensagens. Devolve ({(id_mensagem, código): Marca}, custo)."""
    from sqlalchemy import bindparam, text

    from motor.fontes import chatwoot

    ids = sorted(set(ids_mensagem))
    if not ids:
        return {}, 0.0
    with tx(eng) as conn:
        conv_de = dict(conn.execute(text("SELECT id_mensagem, id_conversa FROM dim_mensagem WHERE id_mensagem IN :i")
                                    .bindparams(bindparam("i", expanding=True)), {"i": ids}).fetchall())
    convs = sorted(set(conv_de.values()))
    with chatwoot.conexao() as cn:
        hist = chatwoot.mensagens_das_conversas(cn, convs)
        meta = chatwoot.conversas(cn, convs)
    qs_todas = perguntas("A_cliente", versao)
    qs = {k: qs_todas[k] for k in codigos}
    api = {k: {kk: v[kk] for kk in ("tipo", "instrucao", "criterios")} for k, v in qs.items()}
    tarefas = []
    for id_conv in convs:
        msgs = hist.get(id_conv, [])
        smsgs = [Msg(m.autor, m.dt_utc, m.texto) for m in msgs]
        tarefas += [(m, i, smsgs, meta.get(id_conv, {})) for i, m in enumerate(msgs) if m.id in conv_de]

    def um(t):
        m, i, smsgs, conv = t
        from motor.fechamento import decidir_com_corte

        st = montar(smsgs, i, conv.get("cd_canal", "email"), conv.get("nm_caixa"))
        return m, decidir_com_corte(st, api, session_id=f"conv-{m.id_conversa}")

    out, linhas, custo = {}, [], 0.0
    with ThreadPoolExecutor(paralelo(paralelo_ia)) as ex:
        for f in [ex.submit(um, t) for t in tarefas]:
            try:
                m, r = f.result()
            except jev.ErroZDR:
                raise
            except Exception:  # noqa: BLE001 — fica a marca antiga; o resumo conta quantas não foram relidas
                continue
            custo += r.vl_custo_usd
            for cod, marca in r.marcas.items():
                out[(m.id, cod)] = marca
                linha = _linha(m.id, cod, marca, qs[cod], r, r.vl_custo_usd / max(len(qs), 1))
                linhas.append({**linha, "cd_versao_catalogo": versao})
            if gravar and len(linhas) >= LOTE_GRAVACAO:
                _gravar(eng, linhas)
                linhas = []
    if gravar:
        _gravar(eng, linhas)
    return out, custo


def _gravar(eng, linhas: list[dict]) -> int:
    if not linhas:
        return 0
    with tx(eng) as conn:
        gravar_lote_com_historico(conn, "fct_mensagem_marca", "hist_mensagem_marca",
                                  ["id_mensagem", "cd_pergunta"], linhas, CAMPOS_HASH)
    return len(linhas)
