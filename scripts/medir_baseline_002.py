"""Linha de base da feature 002 (T002): números do "antes" para o relatório de antes e depois.

Lê o banco local do backfill (marcas por mensagem, Extrato, extrações e ciclos) e grava
`legado/backfill/baseline_002.json`. Não chama IA. A confiança por indicador usa a regra `max_sim`
(a mesma da medição de 01/10): P do caso = maior P(sim) entre as mensagens do lado certo; confiança = max(P, 1-P).

Uso: uv run python scripts/medir_baseline_002.py
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import text

from motor.persistencia.db import engine

SAIDA = Path("legado/backfill/baseline_002.json")
CASOS_REAIS = """FROM dim_caso d JOIN vw_caso_real va ON va.id_caso = d.id_caso"""
MAX_SIM = [("A2", "cliente", "pediu_reembolso"), ("A5", "cliente", "ameacou_disputa"), ("A6", "cliente", "falou_saude"),
           ("A7", "cliente", "nao_reconhece_compra"), ("A10", "cliente", "informou_devolucao"),
           ("A11", "cliente", "ja_recebeu_estorno"), ("A13", "cliente", "acusou_golpe"), ("A8", "cliente", "abertura_manter"),
           ("A9", "cliente", "promessa_anuncio"), ("B1", "agente", "tentou_reter"), ("B5", "agente", "promessa_fora_politica")]


def _faixa(cf: float) -> str:
    return "alta" if cf >= 0.85 else ("indefinido" if cf < 0.65 else "a_confirmar")


def _dist(s: pd.Series) -> dict:
    return {k: round(float(v), 4) for k, v in s.value_counts(normalize=True).items()}


def main() -> None:
    eng = engine()
    q = f"""SELECT p.id_caso, m.id_mensagem, m.cd_autor, m.dt_envio_utc, k.cd_pergunta, k.ds_resposta, k.vl_prob_sim, k.cd_faixa
    FROM ponte_caso_conversa p JOIN dim_caso d ON d.id_caso = p.id_caso
    JOIN vw_caso_real va ON va.id_caso = d.id_caso
    JOIN dim_mensagem m ON m.id_conversa = p.id_conversa
    JOIN fct_mensagem_marca k ON k.id_mensagem = m.id_mensagem
    WHERE k.cd_pergunta IN ({",".join(f"'{c}'" for c, _, _ in MAX_SIM)},'A3','A4','B2')"""
    with eng.connect() as c:
        df = pd.read_sql(text(q), c)
        ext = pd.read_sql(text(f"SELECT e.cd_desfecho_caso, e.vl_irritacao_entrada, e.vl_irritacao_saida, e.cd_faixa_min "
                               f"{CASOS_REAIS} JOIN fct_caso_extrato e ON e.id_caso = d.id_caso"), c)
        ciclos = c.execute(text("SELECT COUNT(*), SUM(vl_custo_usd) FROM ctl_ciclo")).one()
        sensor = c.execute(text("SELECT SUM(vl_custo_usd) FROM fct_mensagem_marca")).scalar()
        extr = c.execute(text("SELECT cd_tipo, COUNT(*), SUM(vl_custo_usd) FROM fct_extracao GROUP BY cd_tipo")).all()
        sem_valor = c.execute(text("SELECT COUNT(*) FROM ctl_falha WHERE cd_etapa = 'valor_oferta'")).scalar()

    ind: dict[str, dict] = {}
    for cod, lado, nome in MAX_SIM:
        x = df[(df.cd_pergunta == cod) & (df.cd_autor == lado)].groupby("id_caso").vl_prob_sim.max().astype(float)
        cf = x.where(x >= 0.5, 1 - x)
        ind[nome] = {"n": int(len(x)), "pc_sim": round(float((x >= 0.5).mean()), 4), "faixas": _dist(cf.map(_faixa))}
    b1 = (df[(df.cd_pergunta == "B1") & (df.cd_autor == "agente") & (df.vl_prob_sim >= 0.7)]
          .sort_values("dt_envio_utc").groupby("id_caso").id_mensagem.first())
    b2 = df[df.cd_pergunta == "B2"].set_index("id_mensagem")
    ind["tipo_1a_oferta"] = {"n": int(len(b1)), "faixas": _dist(b2.loc[b2.index.intersection(b1.values)].cd_faixa)}
    a3 = df[(df.cd_pergunta == "A3") & (df.cd_autor == "cliente")].sort_values("dt_envio_utc").groupby("id_caso").cd_faixa.last()
    ind["estagio_final"] = {"n": int(len(a3)), "faixas": _dist(a3)}
    a4 = df[(df.cd_pergunta == "A4") & (df.cd_autor == "cliente")].sort_values("dt_envio_utc").groupby("id_caso").cd_faixa.first()
    ind["irritacao_entrada_nivel_unico"] = {"n": int(len(a4)), "faixas": _dist(a4)}
    # medidos em 01/10 na amostra do fechamento (não havia faixa gravada no caso)
    ind["motivo"] = {"faixas": {"alta": 0.64}, "fonte": "medição 01/10 (amostra do fechamento)"}
    ind["submotivo"] = {"faixas": {"alta": 0.74}, "fonte": "medição 01/10 (amostra do fechamento)"}

    custo_total = float(ciclos[1] or 0)
    custo_ext = {r[0]: {"n": int(r[1]), "vl_custo_usd": round(float(r[2] or 0), 4)} for r in extr}
    custo_sensor = float(sensor or 0)
    out = {
        "dt_medicao_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "qt_casos_reais": int(len(ext)),
        "indicadores": ind,
        "cd_faixa_min": _dist(ext.cd_faixa_min.fillna("nulo")),
        "desfecho_caso": {k: int(v) for k, v in ext.cd_desfecho_caso.fillna("sem_pedido").value_counts().items()},
        "irritacao_preenchida": {"entrada": int(ext.vl_irritacao_entrada.notna().sum()),
                                 "saida": int(ext.vl_irritacao_saida.notna().sum())},
        "custo": {"qt_ciclos": int(ciclos[0]), "total_usd": round(custo_total, 4), "sensor_usd": round(custo_sensor, 4),
                  "extracoes": custo_ext,
                  "fechamento_usd_estimado": round(custo_total - custo_sensor - sum(v["vl_custo_usd"] for v in custo_ext.values()), 4)},
        "ofertas_sem_valor_falhas": int(sem_valor or 0),
    }
    SAIDA.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
