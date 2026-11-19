"""Calibração do corte "alta" por pergunta (feature 002, US6, FR-026; T047).

Mede o acerto por faixa de confiança nos rótulos HUMANOS do gabarito e sugere o menor corte em que o acerto da faixa
alta ainda bate a meta da pergunta. Só sugere com amostra: pelo menos 50 rótulos com confiança entre 0,65 e 0,85
(premissa da spec). Sem amostra, a pergunta fica no corte padrão de 0,85.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import text

MIN_ZONA = 50
ZONA = (0.65, 0.85)
PADRAO_ALTO = 0.85


@dataclass(frozen=True)
class Sugestao:
    corte: float | None  # None = amostra insuficiente ou nenhum corte bate a meta
    qt_rotulos: int
    qt_zona: int
    acuracia_no_corte: float | None
    motivo: str
    por_faixa: dict[str, dict]


def por_faixa(pares: Sequence[tuple[float, bool]]) -> dict[str, dict]:
    faixas = {"< 0,65": (0.0, 0.65), "0,65–0,75": (0.65, 0.75), "0,75–0,85": (0.75, 0.85), "≥ 0,85": (0.85, 1.01)}
    out = {}
    for nome, (a, b) in faixas.items():
        sel = [ok for c, ok in pares if a <= c < b]
        out[nome] = {"n": len(sel), "acerto": round(sum(sel) / len(sel), 4) if sel else None}
    return out


def sugerir(pares: Sequence[tuple[float, bool]], meta: float, min_zona: int = MIN_ZONA) -> Sugestao:
    """`pares`: (confiança do modelo, acertou contra o humano)."""
    zona = [c for c, _ in pares if ZONA[0] <= c < ZONA[1]]
    tabela = por_faixa(pares)
    if len(zona) < min_zona:
        return Sugestao(None, len(pares), len(zona), None,
                        f"amostra insuficiente: {len(zona)} rótulos entre 0,65 e 0,85 (mínimo {min_zona})", tabela)
    for c in sorted({round(c, 2) for c in zona} | {PADRAO_ALTO}):
        sel = [ok for conf, ok in pares if conf >= c]
        if sel and sum(sel) / len(sel) >= meta:
            return Sugestao(c, len(pares), len(zona), round(sum(sel) / len(sel), 4), "ok", tabela)
    return Sugestao(None, len(pares), len(zona), None, f"nenhum corte até 0,85 bate a meta de {meta:.0%}", tabela)


INDICADOR_DA_PERGUNTA = {"C1": "motivo", "C3": "motivo_real_diferente", "C5": "por_que_perdeu",
                         "C13": "satisfacao_fim"}


def pares_do_banco(conn, pergunta: str) -> list[tuple[float, bool]]:
    """Rótulos humanos × resposta e confiança atuais do modelo (caso: fct_caso_indicador; mensagem: marca)."""
    if pergunta.startswith("C"):
        ind = "submotivo" if pergunta.startswith("C2_") else INDICADOR_DA_PERGUNTA.get(pergunta)
        rows = conn.execute(text(
            "SELECT g.ds_resposta_humana, i.ds_resposta, i.vl_confianca FROM fct_gabarito g "
            "JOIN fct_caso_indicador i ON i.id_caso = g.id_alvo AND i.cd_indicador = :ind AND i.dt_vigencia_fim IS NULL "
            "WHERE g.cd_alvo = 'caso' AND g.cd_pergunta = :p AND g.nm_rotulador NOT LIKE 'ia:%' "
            "AND i.vl_confianca IS NOT NULL" + (" AND i.cd_pergunta = :p" if ind == "submotivo" else "")),
            {"ind": ind, "p": pergunta}).fetchall()
    else:
        rows = conn.execute(text(
            "SELECT g.ds_resposta_humana, k.ds_resposta, COALESCE(k.vl_confianca, GREATEST(k.vl_prob_sim, 1 - k.vl_prob_sim)) "
            "FROM fct_gabarito g JOIN fct_mensagem_marca k ON k.id_mensagem = g.id_alvo AND k.cd_pergunta = g.cd_pergunta "
            "WHERE g.cd_alvo = 'mensagem' AND g.cd_pergunta = :p AND g.nm_rotulador NOT LIKE 'ia:%'"), {"p": pergunta}).fetchall()
    return [(float(conf), str(h).strip().lower() == str(m).strip().lower()) for h, m, conf in rows if conf is not None]


def aplicar_corte(versao: str, pergunta: str, s: Sugestao) -> None:
    """Grava o corte no YAML do catálogo (recalibração é permitida numa republicação) e os metadados em cat_pergunta."""
    from datetime import UTC, datetime

    import yaml

    from motor.catalogo import publicar
    from motor.config import RAIZ
    from motor.persistencia.db import engine

    if s.corte is None:
        raise ValueError("sem corte sugerido: nada a aplicar")
    for arq in sorted((RAIZ / f"catalogo/{versao}").glob("bloco_*.yaml")):
        texto = arq.read_text()
        cab = texto.split("\n", 1)[0] if texto.startswith("#") else ""
        itens = yaml.safe_load(texto)
        alvo = next((q for q in itens if q["codigo"] == pergunta), None)
        if alvo is None:
            continue
        alvo["cortes"]["alto"] = float(s.corte)
        arq.write_text((cab + "\n" if cab else "") + yaml.safe_dump(itens, allow_unicode=True, sort_keys=False, width=110))
        break
    else:
        raise KeyError(pergunta)
    with engine().begin() as conn:
        publicar(conn, versao)
        conn.execute(text(
            "UPDATE cat_pergunta SET cd_origem_corte = 'calibrado', dt_calibracao_utc = :dt, qt_amostra_calibracao = :n, "
            "vl_acuracia_alta = :acc WHERE cd_pergunta = :p AND cd_versao = :v"),
            {"dt": datetime.now(UTC).replace(tzinfo=None), "n": s.qt_rotulos, "acc": s.acuracia_no_corte, "p": pergunta,
             "v": versao})
