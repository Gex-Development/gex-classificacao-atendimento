"""Reprocesso único da regra "pessoa" (decisão do Gabriel, 30/09/2026) nos casos reais SEM pedido.

1. Ficha de todos os casos reais sem pedido com o pool da pessoa (hashes dos outros contatos + cliente do lake achado
   em outra conversa dela, na janela). Extração por LLM só nos que nunca passaram pela Ficha (ciclos que falharam).
2. Reagrupa (mesmo cliente + grupo; sem pedido: mesma pessoa na janela).
3. Fechamento (catálogo em produção, v2) + Extrato só dos casos que mudaram (ganharam pedido ou foram fundidos).

Uso: uv run python scripts/reprocessa_pessoa.py
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from sqlalchemy import text

from motor import pipeline
from motor.casos import reagrupar
from motor.config import config
from motor.identificacao import etapa as E
from motor.persistencia.db import engine


def main() -> None:
    t0 = time.monotonic()
    eng = engine()
    with eng.connect() as conn:
        alvo = {int(r.id_caso): r.nunca for r in conn.execute(text("""
            SELECT d.id_caso, (e.id_caso IS NULL OR e.cd_motivo_sem_pedido IS NULL) nunca
            FROM dim_caso d JOIN vw_caso_real a ON a.id_caso = d.id_caso
            LEFT JOIN fct_caso_extrato e ON e.id_caso = d.id_caso
            WHERE d.cd_origem = 'conversa_sem_pedido'""")).fetchall()}
        ns = E.carregar_casos(conn, alvo)
        casos = E.casos_do_ciclo(ns, config().agentes_nao_humanos)
        for c in casos:
            c.sem_extracao = not alvo[c.id_caso]
        ctx = SimpleNamespace(**vars(ns), qt_falhas=0, vl_custo_usd=0.0, casos_tocados=set())
        ctx.pool_pessoa = E.pool_para(conn, casos)
    print(f"{len(alvo)} casos sem pedido; {len(casos)} com mensagem do cliente; "
          f"{sum(not c.sem_extracao for c in casos)} com extração; {len(ctx.pool_pessoa)} com pool da pessoa")

    resultados = E.processar(ctx, casos, eng)
    with ThreadPoolExecutor(E.PARALELO_BANCO) as ex:
        list(ex.map(lambda r: E._gravar_com_retry(eng, r), resultados))
    achou = {r.id_caso for r in resultados if r.linhas}
    por_chave: dict[str, int] = {}
    for r in resultados:
        if r.linhas:
            por_chave[r.cd_chave_match] = por_chave.get(r.cd_chave_match, 0) + 1
    print(f"ficha: {len(achou)} ganharam pedido {por_chave} · falhas {ctx.qt_falhas} · US$ {ctx.vl_custo_usd:.4f}")

    with eng.begin() as conn:
        fusoes = reagrupar(conn)
    print(f"reagrupar: {len(fusoes)} casos absorvidos em {len(set(fusoes.values()))}")

    mudaram = {fusoes.get(c, c) for c in achou} | set(fusoes.values())
    with eng.connect() as conn:
        mudaram = {int(r[0]) for r in conn.execute(text("SELECT id_caso FROM dim_caso")) if int(r[0]) in mudaram}
        ns2 = E.carregar_casos(conn, mudaram)
    ctx2 = SimpleNamespace(**vars(ns2), qt_falhas=0, vl_custo_usd=0.0, casos_tocados=set(mudaram))
    pipeline._fechamento(ctx2)
    pipeline._extrato(ctx2)
    print(f"fechamento + extrato: {len(mudaram)} casos · falhas {ctx2.qt_falhas} · US$ {ctx2.vl_custo_usd:.4f}")
    print(f"custo total US$ {ctx.vl_custo_usd + ctx2.vl_custo_usd:.4f} · {time.monotonic() - t0:.0f}s")


if __name__ == "__main__":
    main()
