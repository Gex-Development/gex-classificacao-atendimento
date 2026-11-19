"""Custo por mil casos num dia útil, do zero, com o código da 002 (T058; SC-005, SC-006, SC-007).

Roda num banco SEPARADO (`gex_atendimento_medicao`, mesmas migrations, catálogo v3.1): o dia 15/09 (carrega o
histórico) e depois o 16/09, que é o dia medido. Compara com o banco do backfill (`gex_atendimento`).

Custo do dia = etapas dos ciclos do 16/09 (sensor, valor da oferta, Ficha, leitura do motivo) + 1 leitura de
encerramento por caso do dia (custo médio medido). A etapa de encerramento roda sobre casos antigos sempre que o relógio
passa de 48 h (aqui, todos), então ela é contada pelo custo médio por caso, não pelo total dos ciclos.

Uso: uv run python scripts/medir_dia_util_002.py [--so-analise]
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

DSN_MED = "mysql+pymysql://gex:gex_local_2026@127.0.0.1:53306/gex_atendimento_medicao"
DSN_BASE = "mysql+pymysql://gex:gex_local_2026@127.0.0.1:53306/gex_atendimento"
SAIDA = Path("legado/backfill/medicao_dia_util_002.json")
CUSTO_ANTES_MIL = 4.7  # diagnóstico de 01/10 (backfill de 30 dias), base da SC-005


def _rodar_dia(dia: str) -> None:
    env = {**os.environ, "GEX_ATENDIMENTO_DSN": DSN_MED.replace("mysql+pymysql", "mysql"), "PYTHONUNBUFFERED": "1"}
    # lote de 250 mensagens ≈ um ciclo por hora num dia útil (~5,5 mil mensagens/dia): o fechamento sob demanda só
    # aparece quando o mesmo caso é tocado em vários ciclos, como em produção
    subprocess.run([sys.executable, "scripts/backfill_local.py", "--inicio", dia, "--fim", dia, "--lote", "250"],
                   env=env, check=True)


def analisar(ciclo_ini: int) -> dict:
    med, base = create_engine(DSN_MED), create_engine(DSN_BASE)
    with med.connect() as c:
        etapas = {r[0]: {"itens": int(r[1]), "chamadas": int(r[2]), "reaproveitados": int(r[3]), "custo": float(r[4])}
                  for r in c.execute(text(
                      "SELECT cd_etapa, SUM(qt_itens), SUM(qt_chamadas_ia), SUM(qt_reaproveitados), SUM(vl_custo_usd) "
                      "FROM ctl_ciclo_etapa WHERE id_ciclo > :c GROUP BY 1"), {"c": ciclo_ini})}
        enc_todo = c.execute(text("SELECT SUM(qt_itens), SUM(vl_custo_usd) FROM ctl_ciclo_etapa WHERE cd_etapa = 'encerramento'")).one()
        casos_dia = c.execute(text(
            "SELECT COUNT(*), SUM(d.id_caso IN (SELECT id_caso FROM vw_caso_real)) FROM dim_caso d "
            "WHERE d.dt_abertura_utc >= '2026-09-16' AND d.dt_abertura_utc < '2026-09-17'")).one()
        sem_motivo = c.execute(text(
            "SELECT COUNT(*) FROM dim_caso d JOIN vw_caso_real va ON va.id_caso = d.id_caso "
            "JOIN fct_caso_extrato e ON e.id_caso = d.id_caso WHERE e.cd_motivo_principal IS NULL "
            "AND EXISTS (SELECT 1 FROM ponte_caso_conversa p JOIN dim_mensagem m ON m.id_conversa = p.id_conversa "
            "            WHERE p.id_caso = d.id_caso AND m.cd_autor = 'cliente')")).scalar()
        motivos_med = dict(c.execute(text(
            "SELECT d.id_conversa_ancora, e.cd_motivo_principal FROM dim_caso d JOIN fct_caso_extrato e ON e.id_caso = d.id_caso "
            "JOIN vw_caso_real va ON va.id_caso = d.id_caso "
            "WHERE d.dt_abertura_utc >= '2026-09-16' AND d.dt_abertura_utc < '2026-09-17'")).fetchall())
        dia = "m.dt_envio_utc >= '2026-09-16' AND m.dt_envio_utc < '2026-09-17'"
        sensor_dia = c.execute(text(f"SELECT COUNT(DISTINCT m.id_mensagem), SUM(k.vl_custo_usd) FROM dim_mensagem m "
                                    f"JOIN fct_mensagem_marca k ON k.id_mensagem = m.id_mensagem WHERE {dia}")).one()
        oferta_dia = c.execute(text(f"SELECT COUNT(*), SUM(x.cd_modelo = 'reaproveitado'), SUM(x.vl_custo_usd) FROM fct_extracao x "
                                    f"JOIN dim_mensagem m ON m.id_mensagem = x.id_alvo WHERE x.cd_tipo = 'valor_oferta' AND {dia}")).one()
    with base.connect() as c:
        motivos_base = dict(c.execute(text(
            "SELECT d.id_conversa_ancora, e.cd_motivo_principal FROM dim_caso d JOIN fct_caso_extrato e ON e.id_caso = d.id_caso "
            "WHERE d.id_conversa_ancora IN (" + ",".join(map(str, motivos_med) or ["0"]) + ")")).fetchall())
    enc_medio = float(enc_todo[1] or 0) / max(int(enc_todo[0] or 0), 1)
    sem_enc = sum(v["custo"] for k, v in etapas.items() if k != "encerramento")
    n_casos, n_reais = int(casos_dia[0] or 0), int(casos_dia[1] or 0)
    custo_dia = sem_enc + enc_medio * n_reais
    comuns = [k for k in motivos_med if k in motivos_base and motivos_med[k] and motivos_base[k]]
    iguais = sum(motivos_med[k] == motivos_base[k] for k in comuns)
    f = etapas.get("fechamento", {"itens": 0, "reaproveitados": 0})
    # regime: só as mensagens e ofertas do próprio dia (sem o histórico que um banco vazio precisa marcar)
    regime = {"sensor": float(sensor_dia[1] or 0), "valor_oferta": float(oferta_dia[2] or 0),
              "fechamento": etapas.get("fechamento", {}).get("custo", 0.0), "encerramento": enc_medio * n_reais,
              "ficha": etapas.get("ficha", {}).get("custo", 0.0)}
    regime_total = sum(regime.values())
    return {
        "regime": {"componentes": {k: round(v, 4) for k, v in regime.items()}, "mensagens_dia": int(sensor_dia[0] or 0),
                   "ofertas_dia": int(oferta_dia[0] or 0), "ofertas_reaproveitadas": int(oferta_dia[1] or 0),
                   "custo_dia_usd": round(regime_total, 4), "custo_mil": round(regime_total / max(n_casos, 1) * 1000, 2),
                   "custo_mil_sem_ficha": round((regime_total - regime["ficha"]) / max(n_casos, 1) * 1000, 2)},
        "etapas_dia_16": etapas, "encerramento_custo_medio_por_caso": round(enc_medio, 6),
        "casos_dia": n_casos, "casos_reais_dia": n_reais,
        "antes": {"custo_mil": CUSTO_ANTES_MIL, "leituras_motivo": f["itens"] + f["reaproveitados"]},
        "depois": {"custo_dia_usd": round(custo_dia, 4), "custo_mil": round(custo_dia / max(n_casos, 1) * 1000, 2),
                   "custo_mil_reais": round(custo_dia / max(n_reais, 1) * 1000, 2),
                   "leituras_motivo": f["itens"], "pc_motivo_igual": round(iguais / len(comuns), 4) if comuns else None,
                   "qt_comparados": len(comuns), "sem_motivo": int(sem_motivo or 0)},
        "nota": "Antes: a leitura do motivo rodava em todo caso tocado com mensagem do cliente (itens + reaproveitados "
                "de hoje). Custo do dia = etapas do 16/09 + 1 leitura de encerramento por caso real do dia (custo médio). "
                "Custo antes por mil casos: diagnóstico de 01/10.",
    }


def main() -> None:
    med = create_engine(DSN_MED)
    if "--so-analise" not in sys.argv:
        _rodar_dia("2026-09-15")
    with med.connect() as c:
        ciclo_ini = int(c.execute(text("SELECT COALESCE(MAX(id_ciclo), 0) FROM ctl_ciclo")).scalar())
    marca = Path("legado/backfill/medicao_ciclo_ini.txt")
    if "--so-analise" in sys.argv and marca.exists():
        ciclo_ini = int(marca.read_text())
    else:
        marca.write_text(str(ciclo_ini))
        _rodar_dia("2026-09-16")
    out = analisar(ciclo_ini)
    SAIDA.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
