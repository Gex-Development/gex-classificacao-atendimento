"""`motor reprocessar` (T080, FR-029).

- `--pergunta B1 --desde 2026-09-01`: reclassifica SÓ essa pergunta nas mensagens desde a data, com o catálogo
  vigente; o histórico só ganha linha onde a resposta mudou (as perguntas são independentes).
- `--casos --desde 2026-09-01`: refaz regras e Extrato dos casos com mensagem desde a data, sem chamar a IA.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from sqlalchemy import text

from motor.extrato import montar
from motor.fontes import chatwoot
from motor.persistencia.db import engine
from motor.persistencia.repositorio import gravar_lote_com_historico
from motor.sensor import etapa as sensor
from motor.sensor import jev
from motor.sensor.state import Msg, montar as montar_state


def reprocessar_pergunta(codigo: str, desde: str) -> int:
    bloco = {"A": "A_cliente", "B": "B_agente"}.get(codigo[0])
    if not bloco:
        raise ValueError("reprocessar por pergunta vale para os blocos A e B; o C é refeito pelo fechamento")
    qs = sensor.perguntas(bloco)
    if codigo not in qs:
        raise ValueError(f"pergunta {codigo} não existe no catálogo {sensor.VERSAO_CATALOGO}")
    autor = "cliente" if bloco == "A_cliente" else "agente"
    with engine().connect() as conn:
        convs = [r[0] for r in conn.execute(text(
            "SELECT DISTINCT id_conversa FROM dim_mensagem WHERE cd_autor = :a AND dt_envio_utc >= :d"),
            {"a": autor, "d": desde})]
    with chatwoot.conexao() as cn:
        hist = chatwoot.mensagens_das_conversas(cn, convs)
        metas = chatwoot.conversas(cn, convs)
    tarefas = [(m, i, [Msg(x.autor, x.dt_utc, x.texto) for x in msgs], metas.get(idc, {}))
               for idc, msgs in hist.items() for i, m in enumerate(msgs)
               if m.autor == autor and m.dt_utc >= desde]
    q = {codigo: {k: qs[codigo][k] for k in ("tipo", "instrucao", "criterios")}}

    def um(t):
        m, i, smsgs, meta = t
        r = jev.decidir(montar_state(smsgs, i, meta.get("cd_canal", "email"), meta.get("nm_caixa")), q,
                        session_id=f"reproc-{m.id_conversa}")
        return sensor._linha(m.id, codigo, r.marcas[codigo], qs[codigo], r, r.vl_custo_usd)

    with ThreadPoolExecutor(sensor.WORKERS) as ex:
        linhas = list(ex.map(um, tarefas))
    with engine().begin() as conn:
        mudou = gravar_lote_com_historico(conn, "fct_mensagem_marca", "hist_mensagem_marca",
                                          ["id_mensagem", "cd_pergunta"], linhas, sensor.CAMPOS_HASH)
    print(f"{codigo}: {len(linhas)} mensagens relidas · {mudou} marcas mudaram · "
          f"US$ {sum(x['vl_custo_usd'] for x in linhas):.4f}")
    return mudou


def reprocessar_casos(desde: str) -> int:
    agora = datetime.now(UTC)
    with engine().begin() as conn:
        casos = [r[0] for r in conn.execute(text(
            "SELECT DISTINCT p.id_caso FROM ponte_caso_conversa p JOIN dim_mensagem m ON m.id_conversa = p.id_conversa "
            "WHERE m.dt_envio_utc >= :d"), {"d": desde})]
        for c in casos:
            montar(conn, c, None, agora)
    print(f"{len(casos)} casos refeitos (regras + Extrato, sem IA)")
    return len(casos)
