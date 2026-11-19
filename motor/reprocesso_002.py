"""Reprocessamento da feature 002 no backfill local (US8; FR-032 a FR-034; research R14). Retomável.

Etapas (cada caso só passa uma vez por etapa; o controle fica em `ctl_reprocesso_002`, criada aqui):
  1. conferência: migrations até 0013, catálogo v3.1 publicado e em uso, ambiente LOCAL;
  2. Ficha: os nomes novos do desfecho já vieram da migration 0011 (só confere);
  3. valor da oferta: converte restocking gravado como taxa (sem IA) e refaz as ofertas que falharam (LLM);
  4. fechamento completo (motivo + encerramento) uma vez por caso real com mensagem do cliente, no catálogo novo, com o
     histórico completo; em seguida, o Extrato e os indicadores do caso. Nenhuma mensagem é relida pelo Jev;
  5. Extrato e indicadores de todos os outros casos (sem IA).
`limite` roda só K casos na etapa 4 e projeta o custo para o total (SC-010: teto de US$ 15).
Sem saldo (HTTP 402/403) ou ZDR: para na hora; rodar de novo continua de onde parou.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from sqlalchemy import bindparam, text

from motor.config import RAIZ, config, paralelo
from motor.extrato import montar
from motor.fechamento import ENCERRAMENTO, fechar
from motor.fontes import chatwoot
from motor.fontes.lake import ultima_carga_eventos
from motor.persistencia import ciclo as ctl
from motor.persistencia.db import engine
from motor.regras.negociacao import para_utc
from motor.sensor.jev import ErroZDR

C2_SAIDA = RAIZ / "legado/prova/c2_reprocesso_002.jsonl"
LOTE = 200

DDL = """CREATE TABLE IF NOT EXISTS ctl_reprocesso_002 (
    id_caso BIGINT NOT NULL, cd_etapa VARCHAR(20) NOT NULL, dt_fim_utc DATETIME(3) NOT NULL,
    vl_custo_usd DECIMAL(12,6) NOT NULL DEFAULT 0, PRIMARY KEY (id_caso, cd_etapa))"""


def _trava_local() -> None:
    c = config()
    if ":55432" not in c.chatwoot_dsn.get_secret_value() or ":53306" not in c.gex_atendimento_dsn.get_secret_value():
        raise SystemExit("reprocesso_002 só roda no ambiente LOCAL (Postgres 55432 e MySQL 53306): confira o .env")


def conferir(eng) -> None:
    from motor.sensor.etapa import VERSAO_CATALOGO

    with eng.connect() as c:
        versao = c.execute(text("SELECT MAX(version_id) FROM goose_db_version WHERE is_applied = 1")).scalar()
        v31 = c.execute(text("SELECT COUNT(*) FROM cat_pergunta WHERE cd_versao = :v"), {"v": VERSAO_CATALOGO}).scalar()
        velhos = c.execute(text("SELECT COUNT(*) FROM fct_caso_extrato WHERE cd_desfecho_caso IN "
                                "('retido_integral', 'retido_parcial', 'restocking', 'reembolso_total')")).scalar()
    problemas = [m for ok, m in [(versao >= 13, f"migrations em {versao}, falta até 0013"),
                                 (v31 > 0, f"catálogo {VERSAO_CATALOGO} não publicado"),
                                 (VERSAO_CATALOGO >= "v3.1", f"sensor em {VERSAO_CATALOGO}, antes da v3.1"),
                                 (velhos == 0, f"{velhos} casos com nome antigo de desfecho")] if not ok]
    if problemas:
        raise SystemExit("conferência falhou: " + "; ".join(problemas))
    print(f"1-2. conferência ok: migrations 0013, catálogo {VERSAO_CATALOGO}, desfecho com nomes novos")


# --- etapa 3: valor da oferta ------------------------------------------------------------------------------------------

def ofertas(eng) -> float:
    from motor.identificacao.extracao import ErroZDRExtracao, extrair_valor_oferta
    from motor.sensor.valor_oferta import _mask, pos_validar

    with eng.begin() as c:  # (a) restocking gravado como taxa: converte sem IA
        rows = c.execute(text(
            "SELECT x.id_alvo, x.js_resultado FROM fct_extracao x JOIN fct_mensagem_marca k "
            "ON k.id_mensagem = x.id_alvo AND k.cd_pergunta = 'B2' AND k.ds_resposta = 'restocking' "
            "WHERE x.cd_alvo = 'mensagem' AND x.cd_tipo = 'valor_oferta'")).fetchall()
        conv = 0
        for ida, js in rows:
            v = json.loads(js or "{}")
            novo = pos_validar(v, "restocking")
            if novo != v:
                c.execute(text("UPDATE fct_extracao SET js_resultado = :js WHERE cd_alvo = 'mensagem' AND id_alvo = :i "
                               "AND cd_tipo = 'valor_oferta'"), {"js": json.dumps(novo), "i": ida})
                conv += 1
    print(f"3a. restocking: {len(rows)} ofertas, {conv} convertidas de taxa para o que volta ao cliente")

    with eng.connect() as c:  # (b) ofertas que falharam: extrai de novo
        falhas = c.execute(text(
            "SELECT f.id_falha, f.id_alvo, m.id_conversa FROM ctl_falha f JOIN dim_mensagem m ON m.id_mensagem = f.id_alvo "
            "WHERE f.cd_etapa = 'valor_oferta' AND f.fl_resolvida = 0")).fetchall()
        b2 = {r[0]: r[1] for r in c.execute(text(
            "SELECT id_mensagem, ds_resposta FROM fct_mensagem_marca WHERE cd_pergunta = 'B2' AND id_mensagem IN :ids")
            .bindparams(bindparam("ids", expanding=True)), {"ids": [f[1] for f in falhas] or [0]})}
    if not falhas:
        print("3b. nenhuma oferta pendente")
        return 0.0
    with chatwoot.conexao() as cn:
        hist = chatwoot.mensagens_das_conversas(cn, sorted({f[2] for f in falhas}))

    def um(f):
        idf, idm, idc = f
        msgs = hist.get(idc, [])
        i = next((k for k, m in enumerate(msgs) if m.id == idm), None)
        if i is None:
            return f, None
        ctxt = "\n".join(f"{'CUSTOMER' if x.autor == 'cliente' else 'AGENT'}: {_mask(x.texto)[:800]}"
                         for x in msgs[max(0, i - 4):i])
        return f, extrair_valor_oferta(_mask(msgs[i].texto), ctxt)

    custo, ok, erro = 0.0, 0, 0
    agora = datetime.now(UTC).replace(tzinfo=None)
    with ThreadPoolExecutor(paralelo(16)) as ex:
        for fut in [ex.submit(um, f) for f in falhas]:
            try:
                (idf, idm, idc), v = fut.result()
            except ErroZDRExtracao:
                raise
            except Exception:  # noqa: BLE001
                erro += 1
                continue
            if v is None:
                erro += 1
                continue
            c_v = float(v.uso.vl_custo_usd) if v.uso else 0.0
            custo += c_v
            with eng.begin() as c:
                c.execute(text(
                    "INSERT INTO fct_extracao (cd_alvo, id_alvo, cd_tipo, id_conversa, js_resultado, fl_confirmado_lake, "
                    "cd_modelo, vl_custo_usd, dt_leitura_utc) VALUES ('mensagem', :i, 'valor_oferta', :c, :js, 0, :m, :v, :d) "
                    "ON DUPLICATE KEY UPDATE js_resultado = VALUES(js_resultado), cd_modelo = VALUES(cd_modelo), "
                    "vl_custo_usd = VALUES(vl_custo_usd), dt_leitura_utc = VALUES(dt_leitura_utc)"),
                    {"i": idm, "c": idc, "js": json.dumps(pos_validar(v.como_dict(), b2.get(idm))),
                     "m": v.uso.cd_modelo if v.uso else None, "v": c_v, "d": agora})
                ctl.resolver_falha(c, idf)
            ok += 1
    print(f"3b. ofertas que tinham falhado: {ok} extraídas, {erro} ainda com erro · US$ {custo:.4f}")
    return custo


# --- etapa 4: fechamento completo + Extrato --------------------------------------------------------------------------

def _casos_pendentes(eng, etapa: str, com_cliente: bool | None) -> list[int]:
    real = "d.id_caso IN (SELECT id_caso FROM vw_caso_real)"  # caso real = alguma conversa real (A3, 01/10)
    filtro = {True: f"AND d.dt_primeira_msg_cliente_utc IS NOT NULL AND {real}",
              False: f"AND NOT (d.dt_primeira_msg_cliente_utc IS NOT NULL AND {real})", None: ""}[com_cliente]
    with eng.connect() as c:
        return [r[0] for r in c.execute(text(
            f"SELECT d.id_caso FROM dim_caso d JOIN dim_conversa va ON va.id_conversa = d.id_conversa_ancora "
            f"LEFT JOIN ctl_reprocesso_002 r ON r.id_caso = d.id_caso AND r.cd_etapa = :e "
            f"WHERE r.id_caso IS NULL {filtro} ORDER BY d.id_caso"), {"e": etapa})]


def _mensagens_dos_casos(eng, casos: list[int]) -> tuple[dict[int, list], dict[int, tuple[str, str | None]]]:
    with eng.connect() as c:
        pares = c.execute(text("SELECT p.id_caso, p.id_conversa FROM ponte_caso_conversa p WHERE p.id_caso IN :c")
                          .bindparams(bindparam("c", expanding=True)), {"c": casos}).fetchall()
        meta = {r[0]: (r[1] or "email", r[2]) for r in c.execute(text(
            "SELECT d.id_caso, v.cd_canal, v.nm_caixa FROM dim_caso d JOIN dim_conversa v ON v.id_conversa = d.id_conversa_ancora "
            "WHERE d.id_caso IN :c").bindparams(bindparam("c", expanding=True)), {"c": casos})}
    with chatwoot.conexao() as cn:
        hist = chatwoot.mensagens_das_conversas(cn, sorted({conv for _, conv in pares}))
    por_caso: dict[int, list] = {}
    for caso, conv in pares:
        por_caso.setdefault(caso, []).extend(hist.get(conv, []))
    return {k: sorted(v, key=lambda m: (m.dt_utc, m.id)) for k, v in por_caso.items()}, meta


def fechamentos(eng, limite: int | None, carga) -> tuple[float, int]:
    from motor.identificacao.resumo_pedido import resumos_com_historico

    casos = _casos_pendentes(eng, "fechamento", True)
    total = len(casos)
    if limite:
        casos = casos[:limite]
    print(f"4. fechamento: {total} casos reais com mensagem do cliente pendentes; nesta rodada {len(casos)}")
    custo_total, feitos, t0 = 0.0, 0, time.monotonic()
    agora = datetime.now(UTC)
    corte_encerrado = agora - timedelta(hours=48)
    C2_SAIDA.parent.mkdir(parents=True, exist_ok=True)
    for ini in range(0, len(casos), LOTE):
        lote = casos[ini:ini + LOTE]
        msgs, meta = _mensagens_dos_casos(eng, lote)
        conn = eng.connect()
        try:
            resumos = resumos_com_historico(conn, lote)
        except Exception as e:  # noqa: BLE001 — sem resumo, o Jev decide só pelo texto (como no ciclo)
            print(f"   aviso: order_summary indisponível no lote ({repr(e)[:120]})")
            resumos = {}
        finally:
            conn.close()
        tarefas = [(c, msgs[c]) for c in lote if any(m.autor == "cliente" for m in msgs.get(c, []))]

        def um(t, meta=meta, resumos=resumos):
            caso, ms = t
            canal, caixa = meta.get(caso, ("email", None))
            return caso, ms, *fechar(ms, canal, caixa, caso, resumos.get(caso))

        resultados = []
        with ThreadPoolExecutor(paralelo(16)) as ex:
            futuros = {ex.submit(um, t): t[0] for t in tarefas}
            for fut, caso in futuros.items():
                try:
                    resultados.append(fut.result())
                except ErroZDR:
                    raise
                except Exception as e:  # noqa: BLE001
                    with eng.begin() as c:
                        ctl.registrar_falha(c, "caso", caso, "reprocesso_002", repr(e))
        with open(C2_SAIDA, "a") as arq:
            for caso, ms, res, custo in resultados:
                encerrado = max(para_utc(m.dt_utc) for m in ms) <= corte_encerrado
                if encerrado:
                    res["dt_leitura_encerramento_utc"] = agora
                else:  # FR-021: por que perdeu e satisfação só no encerramento; a etapa do ciclo lê depois
                    for k in ("cd_por_que_perdeu", "vl_satisfacao_fim"):
                        res.pop(k, None)
                    for k in ENCERRAMENTO:
                        res["_respostas"].pop(k, None)
                        res["_faixas"].pop(k, None)
                res["id_mensagem_ult_leitura_motivo"] = max(m.id for m in ms)
                sub = next((k for k in res["_respostas"] if k.startswith("C2_")), None)
                arq.write(json.dumps({"caso": caso, "C1": res["_respostas"].get("C1"),
                                      "C2": {"cod": sub, **res["_respostas"][sub]} if sub else None},
                                     ensure_ascii=False) + "\n")
                with eng.begin() as c:
                    montar(c, caso, res, agora, dt_ultima_carga_lake=carga)
                    c.execute(text("INSERT INTO ctl_reprocesso_002 (id_caso, cd_etapa, dt_fim_utc, vl_custo_usd) "
                                   "VALUES (:c, 'fechamento', :d, :v)"), {"c": caso, "d": agora.replace(tzinfo=None),
                                                                          "v": custo})
                custo_total += custo
                feitos += 1
        seg = time.monotonic() - t0
        print(f"   {feitos}/{len(casos)} casos · US$ {custo_total:.3f} (US$ {custo_total / max(feitos, 1) * 1000:.2f} por mil)"
              f" · {seg / 60:.1f} min · projeção para {total}: US$ {custo_total / max(feitos, 1) * total:.2f}")
    return custo_total, total


def extratos(eng, carga) -> int:
    ja = set(_ja_feitos(eng))
    casos = [c for c in _casos_pendentes(eng, "extrato", None) if c not in ja]
    sem_fechamento = len(_casos_pendentes(eng, "fechamento", True))
    agora = datetime.now(UTC)
    print(f"5. Extrato sem IA: {len(casos)} casos (os do fechamento já foram montados) · "
          f"{sem_fechamento} casos reais com mensagem do cliente ainda sem fechamento")
    n = 0
    for caso in casos:
        with eng.begin() as c:
            montar(c, caso, None, agora, dt_ultima_carga_lake=carga)
            c.execute(text("INSERT INTO ctl_reprocesso_002 (id_caso, cd_etapa, dt_fim_utc) VALUES (:c, 'extrato', :d)"),
                      {"c": caso, "d": agora.replace(tzinfo=None)})
        n += 1
        if n % 2000 == 0:
            print(f"   {n}/{len(casos)}")
    return n


def _ja_feitos(eng) -> list[int]:
    with eng.connect() as c:
        return [r[0] for r in c.execute(text("SELECT id_caso FROM ctl_reprocesso_002 WHERE cd_etapa = 'fechamento'"))]


def fichas_pendentes(eng, carga, lote: int = 100) -> dict:
    """Etapa 6 (correções da validação): refaz a Ficha dos casos com falha pendente — quase todas da falta de saldo
    de setembro (HTTP 402), que nunca foram tentadas de novo — e remonta o Extrato deles."""
    from motor.identificacao.etapa import refazer_casos

    with eng.connect() as c:
        casos = sorted({r[0] for r in c.execute(text(
            "SELECT DISTINCT id_alvo FROM ctl_falha WHERE cd_alvo = 'caso' AND cd_etapa IN ('ficha', 'ficha_extracao') "
            "AND fl_resolvida = 0"))})
    print(f"6. Ficha com falha pendente: {len(casos)} casos")
    tot = {"casos": 0, "gravados": 0, "com_pedido": 0, "falhas": 0, "vl_custo_usd": 0.0}
    for i in range(0, len(casos), lote):
        parte = casos[i:i + lote]
        inicio = datetime.now(UTC).replace(tzinfo=None)
        r = refazer_casos(parte, eng)
        for k in tot:
            tot[k] += r[k]
        agora = datetime.now(UTC)
        with eng.begin() as c:
            for caso in parte:
                montar(c, caso, None, agora, dt_ultima_carga_lake=carga)
            # resolve as falhas que não voltaram a falhar nesta rodada
            c.execute(text(
                "UPDATE ctl_falha SET fl_resolvida = 1 WHERE cd_alvo = 'caso' AND cd_etapa IN ('ficha', 'ficha_extracao') "
                "AND fl_resolvida = 0 AND dt_ultima_utc < :ini AND id_alvo IN (" + ",".join(map(str, parte)) + ")"),
                {"ini": inicio})
        print(f"   {min(i + lote, len(casos))}/{len(casos)} · com pedido agora: {tot['com_pedido']} · US$ {tot['vl_custo_usd']:.3f}")
    return tot


def remontar(eng, carga) -> int:
    """Etapa 7: remonta o Extrato e os indicadores de todos os casos (sem IA) depois de mudar uma regra."""
    with eng.connect() as c:
        casos = [r[0] for r in c.execute(text("SELECT id_caso FROM dim_caso ORDER BY id_caso"))]
    agora = datetime.now(UTC)
    print(f"7. remontar Extrato e indicadores (sem IA): {len(casos)} casos")
    for n, caso in enumerate(casos, 1):
        with eng.begin() as c:
            montar(c, caso, None, agora, dt_ultima_carga_lake=carga)
        if n % 5000 == 0:
            print(f"   {n}/{len(casos)}")
    return len(casos)


def por_que_perdeu_jev(eng, carga) -> float:
    """Etapa 8: lê a C5 nova (v3.3) só nos casos em que o dinheiro voltou e a regra não decidiu."""
    from motor import fechamento as fch
    from motor.identificacao.resumo_pedido import resumos_com_historico

    with eng.connect() as c:
        casos = [r[0] for r in c.execute(text(
            "SELECT e.id_caso FROM fct_caso_extrato e JOIN dim_caso d ON d.id_caso = e.id_caso "
            "JOIN vw_caso_real vr ON vr.id_caso = d.id_caso "
            "WHERE e.cd_resultado_reembolso IN ('reembolsado', 'abriu_disputa') AND e.cd_por_que_perdeu IS NULL"))]
    print(f"8. por que perdeu pelo Jev (C5 v3.3): {len(casos)} casos")
    custo, agora = 0.0, datetime.now(UTC)
    for ini in range(0, len(casos), LOTE):
        lote = casos[ini:ini + LOTE]
        msgs, meta = _mensagens_dos_casos(eng, lote)
        conn = eng.connect()
        try:
            resumos = resumos_com_historico(conn, lote)
        finally:
            conn.close()

        def um(caso, msgs=msgs, meta=meta, resumos=resumos):
            canal, caixa = meta.get(caso, ("email", None))
            st = fch._state(msgs[caso], canal, caixa, resumos.get(caso))
            return caso, *fch._ler(st, ["C5"], caso)

        with ThreadPoolExecutor(paralelo(16)) as ex:
            res = [f.result() for f in [ex.submit(um, c) for c in lote if msgs.get(c)]]
        for caso, out, cst in res:
            custo += cst
            with eng.begin() as c:
                montar(c, caso, out, agora, dt_ultima_carga_lake=carga)
        print(f"   {min(ini + LOTE, len(casos))}/{len(casos)} · US$ {custo:.3f}")
    return custo


def reidentificar(eng, carga, lote: int = 100, so_regex: bool = False) -> dict:
    """Etapa 9: Ficha de novo, com a leitura de identificadores ligada, para todo caso real sem pedido (depois de
    atualizar o recorte do lake). Remonta o Extrato e grava o histórico de compras de quem passou a ter pedido."""
    from motor.historico import atualizar, clientes_dos_casos
    from motor.identificacao.etapa import refazer_casos

    with eng.connect() as c:
        casos = [r[0] for r in c.execute(text(
            "SELECT d.id_caso FROM dim_caso d JOIN vw_caso_real vr ON vr.id_caso = d.id_caso "
            "WHERE d.cd_origem = 'conversa_sem_pedido' ORDER BY d.id_caso"))]
    print(f"9. reidentificar casos sem pedido: {len(casos)}")
    tot = {"casos": 0, "gravados": 0, "com_pedido": 0, "falhas": 0, "vl_custo_usd": 0.0}
    for i in range(0, len(casos), lote):
        parte = casos[i:i + lote]
        r = refazer_casos(parte, eng, so_regex=so_regex)
        for k in tot:
            tot[k] += r[k]
        agora = datetime.now(UTC)
        with eng.begin() as c:
            for caso in parte:
                montar(c, caso, None, agora, dt_ultima_carga_lake=carga)
            atualizar(c, clientes_dos_casos(c, parte))
        print(f"   {min(i + lote, len(casos))}/{len(casos)} · com pedido agora: {tot['com_pedido']} · US$ {tot['vl_custo_usd']:.3f}")
    return tot


def identificacao_pessoa(eng, carga, lote: int = 500, lote_refazer: int = 100, so: list[int] | None = None) -> dict:
    """Etapa 11 (revisão caso a caso, C1 e C3, 01/10): simula a Ficha nova em todos os casos reais, sem IA, para achar
    os que ganham outro cadastro da pessoa (mesmo telefone no lake ou outro contato do caso), um pedido de outro
    cadastro com o código escrito na conversa, ou deixam de ser ambíguos. Refaz a Ficha só desses (com o Jev na pergunta
    de vínculo), remonta o Extrato e grava o histórico de compras de todos os cadastros da pessoa."""
    from motor.historico import atualizar, atualizar_nomes, atualizar_transacoes, clientes_dos_casos
    from motor.identificacao.etapa import (
        AMBIGUO,
        CHAVE_CODIGO_TEXTO,
        carregar_casos,
        casos_do_ciclo,
        pool_para,
        processar,
        refazer_casos,
    )

    with eng.connect() as c:
        casos = [r[0] for r in c.execute(text(
            "SELECT d.id_caso FROM dim_caso d JOIN vw_caso_real vr ON vr.id_caso = d.id_caso "
            "ORDER BY d.id_caso"))]
        if so is not None:
            casos = [x for x in casos if x in set(so)]
        ambiguos = {r[0] for r in c.execute(text(
            "SELECT id_caso FROM fct_caso_extrato WHERE cd_motivo_sem_pedido = 'ambiguo'"))}
    print(f"11. identificação pela pessoa (C1/C3), simulação sem IA: {len(casos)} casos reais")
    afetados: dict[int, str] = {}
    for i in range(0, len(casos), lote):
        parte = casos[i:i + lote]
        with eng.connect() as conn:
            ns = carregar_casos(conn, parte)
            cs = casos_do_ciclo(ns, config().agentes_nao_humanos)
            for x in cs:
                x.sem_extracao = True
            ns.pool_pessoa = pool_para(conn, cs)
        ns.qt_falhas, ns.vl_custo_usd, ns.so_regex, ns.simular = 0, 0.0, True, True
        for r in processar(ns, cs, eng):
            if r.cd_chave_match == CHAVE_CODIGO_TEXTO:
                afetados[r.id_caso] = "codigo_no_texto"
            elif any(lig == CHAVE_CODIGO_TEXTO for lig in r.outros.values()):
                afetados[r.id_caso] = "citado_outro_cadastro"
            elif r.outros:
                afetados[r.id_caso] = "outro_cadastro"
            elif r.id_caso in ambiguos and r.cd_status != AMBIGUO:
                afetados[r.id_caso] = "deixou_de_ser_ambiguo"
        print(f"   {min(i + lote, len(casos))}/{len(casos)} · afetados: {len(afetados)}")
    por_tipo: dict[str, int] = {}
    for v in afetados.values():
        por_tipo[v] = por_tipo.get(v, 0) + 1
    print(f"   afetados por tipo: {por_tipo}")
    tot = {"casos": 0, "gravados": 0, "com_pedido": 0, "falhas": 0, "vl_custo_usd": 0.0}
    ids = sorted(afetados)
    for i in range(0, len(ids), lote_refazer):
        parte = ids[i:i + lote_refazer]
        r = refazer_casos(parte, eng)
        for k in tot:
            tot[k] += r[k]
        agora = datetime.now(UTC)
        with eng.begin() as c:
            for caso in parte:
                montar(c, caso, None, agora, dt_ultima_carga_lake=carga)
            clis = clientes_dos_casos(c, parte)
            atualizar(c, clis)
            atualizar_transacoes(c, clis)
            atualizar_nomes(c, clis)
        print(f"   refeitos {min(i + lote_refazer, len(ids))}/{len(ids)} · com pedido: {tot['com_pedido']} · "
              f"US$ {tot['vl_custo_usd']:.3f}")
    return {**tot, "afetados": por_tipo}


def criterios_v34(eng, carga, lote: int = 1000) -> dict:
    """Etapa 12 (revisão caso a caso, C6 e C7, catálogo v3.4): relê só A7, A10 e A12 das mensagens do cliente marcadas
    "sim" (A7, A10) ou "Confiança & Fraude" (A12) — os critérios novos só estreitam essas respostas — e o motivo do caso
    (C1 + C2) dos casos com motivo Confiança & Fraude. Remonta o Extrato dos casos tocados. A A7 das marcas antigas ainda
    era a da v3 (antes da reescrita da v3.1): esta etapa também aplica a definição nova a elas."""
    from motor import fechamento as fch
    from motor.identificacao.resumo_pedido import resumos_com_historico
    from motor.sensor.etapa import VERSAO_CATALOGO, remarcar

    with eng.connect() as c:
        msgs_alvo = [r[0] for r in c.execute(text(
            "SELECT DISTINCT id_mensagem FROM fct_mensagem_marca WHERE cd_versao_catalogo <> :v AND "
            "((cd_pergunta IN ('A7', 'A10') AND ds_resposta = 'sim') OR "
            "(cd_pergunta = 'A12' AND ds_resposta = 'Confiança & Fraude')) ORDER BY id_mensagem"), {"v": VERSAO_CATALOGO})]
    print(f"12. critérios da v3.4: relendo A7/A10/A12 de {len(msgs_alvo)} mensagens")
    custo = 0.0
    for i in range(0, len(msgs_alvo), lote):
        _, cst = remarcar(eng, msgs_alvo[i:i + lote], ("A7", "A10", "A12"), VERSAO_CATALOGO)
        custo += cst
        print(f"   {min(i + lote, len(msgs_alvo))}/{len(msgs_alvo)} · US$ {custo:.3f}")
    with eng.connect() as c:
        casos_msgs = sorted({r[0] for r in c.execute(text(
            "SELECT DISTINCT p.id_caso FROM dim_mensagem m JOIN ponte_caso_conversa p ON p.id_conversa = m.id_conversa "
            "WHERE m.id_mensagem IN :i").bindparams(bindparam("i", expanding=True)), {"i": msgs_alvo or [0]})})
        casos_c1 = [r[0] for r in c.execute(text(
            "SELECT e.id_caso FROM fct_caso_extrato e JOIN dim_caso d ON d.id_caso = e.id_caso "
            "JOIN vw_caso_real vr ON vr.id_caso = d.id_caso "
            "WHERE e.cd_motivo_principal = 'Confiança & Fraude' ORDER BY e.id_caso"))]
    print(f"   motivo do caso (C1 + C2) de {len(casos_c1)} casos com Confiança & Fraude")
    agora = datetime.now(UTC)
    relidos = set()
    for ini in range(0, len(casos_c1), LOTE):
        parte = casos_c1[ini:ini + LOTE]
        msgs, meta = _mensagens_dos_casos(eng, parte)
        conn = eng.connect()
        try:
            resumos = resumos_com_historico(conn, parte)
        finally:
            conn.close()

        def um(caso, msgs=msgs, meta=meta, resumos=resumos):
            canal, caixa = meta.get(caso, ("email", None))
            out, cst, _ = fch.ler_motivo(msgs[caso], canal, caixa, caso, resumos.get(caso))
            out["id_mensagem_ult_leitura_motivo"] = max(m.id for m in msgs[caso])
            return caso, out, cst

        with ThreadPoolExecutor(paralelo(16)) as ex:
            futuros = [ex.submit(um, c) for c in parte if msgs.get(c)]
        for f in futuros:
            try:
                caso, out, cst = f.result()
            except ErroZDR:
                raise
            except Exception:  # noqa: BLE001 — fica o motivo antigo
                continue
            custo += cst
            relidos.add(caso)
            with eng.begin() as c:
                montar(c, caso, out, agora, dt_ultima_carga_lake=carga)
        print(f"   {min(ini + LOTE, len(casos_c1))}/{len(casos_c1)} · US$ {custo:.3f}")
    resto = [c for c in casos_msgs if c not in relidos]
    for caso in resto:
        with eng.begin() as c:
            montar(c, caso, None, agora, dt_ultima_carga_lake=carga)
    print(f"   remontados {len(resto)} casos das mensagens relidas · total US$ {custo:.3f}")
    return {"mensagens": len(msgs_alvo), "casos_motivo": len(relidos), "casos_remontados": len(resto), "custo": custo}


def casos_que_viraram_reais(eng, carga) -> dict:
    """Etapa 13 (A3, decisão do Gabriel em 01/10: caso real = alguma conversa real). Os casos com a conversa-âncora
    marcada como lixo (quase sempre `duplicado`) e outra conversa real ficaram fora dos passos que filtravam caso real:
    leitura do encerramento ("por que perdeu" e satisfação), Ficha de quem nunca foi fichado, C1/C3 (etapa 11) e a
    releitura do motivo Confiança (etapa 12). Esta etapa faz só isso, só para eles."""
    from motor import fechamento as fch
    from motor.identificacao.etapa import refazer_casos
    from motor.identificacao.resumo_pedido import resumos_com_historico

    with eng.connect() as c:
        ids = [r[0] for r in c.execute(text(
            "SELECT d.id_caso FROM dim_caso d JOIN vw_caso_real vr ON vr.id_caso = d.id_caso "
            "JOIN dim_conversa va ON va.id_conversa = d.id_conversa_ancora AND va.fl_caso_real = 0 ORDER BY d.id_caso"))]
        nunca = [r[0] for r in c.execute(text(
            "SELECT d.id_caso FROM dim_caso d LEFT JOIN fct_caso_extrato e ON e.id_caso = d.id_caso "
            "WHERE d.cd_origem = 'conversa_sem_pedido' AND (e.id_caso IS NULL OR e.cd_motivo_sem_pedido IS NULL) "
            "AND d.id_caso IN :i").bindparams(bindparam("i", expanding=True)), {"i": ids or [0]})]
    print(f"13. casos que passaram a ser reais (A3): {len(ids)} · nunca fichados: {len(nunca)}")
    tot = {"custo": 0.0}
    if nunca:
        r = refazer_casos(nunca, eng)
        tot["custo"] += r["vl_custo_usd"]
        print(f"   Ficha: {r}")
    r11 = identificacao_pessoa(eng, carga, so=ids)
    tot["custo"] += r11["vl_custo_usd"]
    agora = datetime.now(UTC)
    corte = agora - timedelta(hours=48)
    msgs, meta = _mensagens_dos_casos(eng, ids)
    with eng.connect() as c:
        confianca = {r[0] for r in c.execute(text(
            "SELECT id_caso FROM fct_caso_extrato WHERE cd_motivo_principal = 'Confiança & Fraude' AND id_caso IN :i")
            .bindparams(bindparam("i", expanding=True)), {"i": ids or [0]})}
        lidos = {r[0] for r in c.execute(text(
            "SELECT id_caso FROM fct_caso_extrato WHERE dt_leitura_encerramento_utc IS NOT NULL AND id_caso IN :i")
            .bindparams(bindparam("i", expanding=True)), {"i": ids or [0]})}
    alvo = [x for x in ids if msgs.get(x) and any(m.autor == "cliente" for m in msgs[x])
            and (x in confianca or (x not in lidos and max(para_utc(m.dt_utc) for m in msgs[x]) <= corte))]
    print(f"   releitura: {len(alvo)} casos ({len(confianca)} com motivo Confiança; encerramento dos encerrados sem leitura)")
    for ini in range(0, len(alvo), LOTE):
        parte = alvo[ini:ini + LOTE]
        conn = eng.connect()
        try:
            resumos = resumos_com_historico(conn, parte)
        finally:
            conn.close()

        def um(caso, resumos=resumos):
            canal, caixa = meta.get(caso, ("email", None))
            out, custo = {}, 0.0
            if caso in confianca:
                o, cst, _ = fch.ler_motivo(msgs[caso], canal, caixa, caso, resumos.get(caso))
                out.update(o)
                out["id_mensagem_ult_leitura_motivo"] = max(m.id for m in msgs[caso])
                custo += cst
            if caso not in lidos and max(para_utc(m.dt_utc) for m in msgs[caso]) <= corte:
                o, cst, _ = fch.ler_encerramento(msgs[caso], canal, caixa, caso, resumos.get(caso))
                faixas, respostas = out.pop("_faixas", {}), out.pop("_respostas", {})
                out.update(o)
                out["_faixas"] = {**faixas, **o.get("_faixas", {})}
                out["_respostas"] = {**respostas, **o.get("_respostas", {})}
                out["dt_leitura_encerramento_utc"] = agora
                custo += cst
            return caso, out, custo

        with ThreadPoolExecutor(paralelo(16)) as ex:
            futuros = [ex.submit(um, x) for x in parte]
        for f in futuros:
            try:
                caso, out, cst = f.result()
            except ErroZDR:
                raise
            except Exception:  # noqa: BLE001 — fica para o ciclo (encerramento pega quem ainda não foi lido)
                continue
            tot["custo"] += cst
            with eng.begin() as c:
                montar(c, caso, out, agora, dt_ultima_carga_lake=carga)
        print(f"   {min(ini + LOTE, len(alvo))}/{len(alvo)} · US$ {tot['custo']:.3f}")
    for caso in ids:
        with eng.begin() as c:
            montar(c, caso, None, agora, dt_ultima_carga_lake=carga)
    print(f"   remontados {len(ids)} · total US$ {tot['custo']:.3f}")
    return tot


def ficha_c14_c16(eng, carga, lote: int = 300) -> dict:
    """Etapa 14 (revisão caso a caso, C14/C15/C16; caso 005): refaz a Ficha de todos os casos reais com mensagem do
    cliente — na dúvida entram todos os pedidos da janela (pergunta de vínculo com todos os itens), o cliente achado fica
    no caso mesmo sem pedido, e o nº do pedido e o e-mail do campo da conversa do Chatwoot viram chaves. Quase todo caso
    é afetado (o campo existe em quase todas as conversas). Remonta o Extrato e grava o histórico de compras."""
    from motor.historico import atualizar, atualizar_nomes, atualizar_transacoes, clientes_dos_casos
    from motor.identificacao.etapa import refazer_casos

    with eng.connect() as c:
        casos = [r[0] for r in c.execute(text(
            "SELECT d.id_caso FROM dim_caso d JOIN vw_caso_real vr ON vr.id_caso = d.id_caso WHERE EXISTS ("
            "SELECT 1 FROM ponte_caso_conversa p JOIN dim_mensagem m ON m.id_conversa = p.id_conversa "
            "WHERE p.id_caso = d.id_caso AND m.cd_autor = 'cliente') ORDER BY d.id_caso"))]
    print(f"14. Ficha com C14/C15/C16: {len(casos)} casos reais com mensagem do cliente")
    tot = {"casos": 0, "gravados": 0, "com_pedido": 0, "falhas": 0, "vl_custo_usd": 0.0}
    for i in range(0, len(casos), lote):
        parte = casos[i:i + lote]
        r = refazer_casos(parte, eng)
        for k in tot:
            tot[k] += r[k]
        agora = datetime.now(UTC)
        with eng.begin() as c:
            for caso in parte:
                montar(c, caso, None, agora, dt_ultima_carga_lake=carga)
            clis = clientes_dos_casos(c, parte)
            atualizar(c, clis)
            atualizar_transacoes(c, clis)
            atualizar_nomes(c, clis)
        print(f"   {min(i + lote, len(casos))}/{len(casos)} · com pedido: {tot['com_pedido']} · falhas: {tot['falhas']} · "
              f"US$ {tot['vl_custo_usd']:.3f}")
    return tot


def satisfacao(eng, carga) -> float:
    """Etapa 10: relê só a satisfação (C13) dos casos já encerrados, para gravar a distribuição e aplicar a confiança
    "±1 nível" (decisão de 02/10). A distribuição não tinha sido guardada no reprocesso."""
    from motor import fechamento as fch
    from motor.identificacao.resumo_pedido import resumos_com_historico

    with eng.connect() as c:
        casos = [r[0] for r in c.execute(text(
            "SELECT e.id_caso FROM fct_caso_extrato e JOIN dim_caso d ON d.id_caso = e.id_caso "
            "JOIN vw_caso_real vr ON vr.id_caso = d.id_caso "
            "JOIN fct_caso_indicador i ON i.id_caso = e.id_caso AND i.cd_indicador = 'satisfacao_fim' "
            "AND i.dt_vigencia_fim IS NULL AND i.js_probabilidades IS NULL WHERE e.dt_leitura_encerramento_utc IS NOT NULL"))]
    print(f"10. satisfação (C13) com distribuição: {len(casos)} casos")
    custo, agora = 0.0, datetime.now(UTC)
    for ini in range(0, len(casos), LOTE):
        lote = casos[ini:ini + LOTE]
        msgs, meta = _mensagens_dos_casos(eng, lote)
        conn = eng.connect()
        try:
            resumos = resumos_com_historico(conn, lote)
        finally:
            conn.close()

        def um(caso, msgs=msgs, meta=meta, resumos=resumos):
            canal, caixa = meta.get(caso, ("email", None))
            return caso, *fch._ler(fch._state(msgs[caso], canal, caixa, resumos.get(caso)), ["C13"], caso)

        with ThreadPoolExecutor(paralelo(16)) as ex:
            res = [f.result() for f in [ex.submit(um, c) for c in lote if msgs.get(c)]]
        for caso, out, cst in res:
            custo += cst
            with eng.begin() as c:
                montar(c, caso, out, agora, dt_ultima_carga_lake=carga)
        if (ini // LOTE) % 10 == 0 or ini + LOTE >= len(casos):
            print(f"   {min(ini + LOTE, len(casos))}/{len(casos)} · US$ {custo:.3f}")
    return custo


def rodar(etapa: int | None = None, limite: int | None = None) -> None:
    _trava_local()
    import motor.pipeline  # noqa: F401 — mesmas dependências do ciclo

    eng = engine()
    with eng.begin() as c:
        c.execute(text(DDL))
    conferir(eng)
    carga = ultima_carga_eventos(30)
    print(f"   última carga do lake: {carga}")
    if etapa in (None, 3):
        ofertas(eng)
    if etapa in (None, 4):
        fechamentos(eng, limite, carga)
    if etapa in (None, 5) and not limite:
        extratos(eng, carga)
    if etapa == 6:
        fichas_pendentes(eng, carga)
    if etapa == 7:
        remontar(eng, carga)
    if etapa == 8:
        por_que_perdeu_jev(eng, carga)
    if etapa == 9:
        reidentificar(eng, carga)
    if etapa == 91:  # 2ª passada, sem modelo: só os códigos de pedido do padrão de texto
        reidentificar(eng, carga, so_regex=True)
    if etapa == 10:
        satisfacao(eng, carga)
    if etapa == 11:
        identificacao_pessoa(eng, carga)
    if etapa == 12:
        criterios_v34(eng, carga)
    if etapa == 13:
        casos_que_viraram_reais(eng, carga)
    if etapa == 14:
        ficha_c14_c16(eng, carga)
