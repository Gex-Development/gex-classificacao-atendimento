"""Importa rótulos para o gabarito (`fct_gabarito`) — feature 002, US6 (T046).

O banco do Rotulador de Motivo (artifact) só é lido pela ferramenta ArtifactData do Claude, que salva um JSON por
documento em `legado/prova/rotulos_motivo/<coleção>/<id_caso>.json` (mesmo esquema de motor/prova/exporta_rotulos.py).
Este módulo lê esses arquivos e grava no gabarito, por caso:
- C1 (motivo) e C2_<motivo> (submotivo), com os NOMES da taxonomia vigente (o rotulador grava os códigos);
- `nm_rotulador = 'gabriel'` (humano). Rótulos da IA (`legado/prova/rotulos_ia.json`) entram como `ia:<modelo>` e
  NÃO servem para calibrar (a calibração só usa humano, FR-026).
Rótulos marcados "em dúvida" ou "sem opção" ficam de fora. Reimportar é idempotente (apaga e regrava por rotulador).
"""

from __future__ import annotations

import glob
import json
from datetime import UTC, datetime
from pathlib import Path

import yaml
from sqlalchemy import text

from motor.config import RAIZ

ORIGEM = RAIZ / "legado/prova/rotulos_motivo"
IA = RAIZ / "legado/prova/rotulos_ia.json"
HUMANO = "gabriel"
MODELO_IA = "ia:claude-opus-4.5"


def _slug(s: str) -> str:
    from motor.fechamento import _slug as slug

    return slug(s)


def _taxonomia(versao: str) -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    t = yaml.safe_load((RAIZ / f"catalogo/{versao}/taxonomia_motivos.yaml").read_text())
    motivos = {m["codigo"]: m["nome"] for m in t["motivos"]}
    subs = {(m["codigo"], s["codigo"]): s["nome"] for m in t["motivos"] for s in (m.get("submotivos") or [])}
    return motivos, subs


def rotulos_humanos(origem: Path = ORIGEM, versao: str | None = None) -> tuple[list[dict], list[str]]:
    """Lê os JSON exportados e devolve (linhas para o gabarito, avisos)."""
    from motor.sensor.etapa import VERSAO_CATALOGO

    versao = versao or VERSAO_CATALOGO
    motivos, subs = _taxonomia(versao)
    linhas, avisos = [], []
    for f in sorted(glob.glob(str(origem / "**/*.json"), recursive=True)):
        r = json.loads(Path(f).read_text())
        r = r.get("data", r)
        if r.get("duvida") or r.get("semOpcao") or not r.get("motivo"):
            continue
        caso = int(r["caso"])
        nome = motivos.get(r["motivo"])
        if nome is None:
            avisos.append(f"caso {caso}: motivo '{r['motivo']}' fora da taxonomia {versao}")
            continue
        dt = datetime.fromisoformat(r["ts"].replace("Z", "+00:00")) if r.get("ts") else datetime.now(UTC)
        base = {"cd_alvo": "caso", "id_alvo": caso, "nm_rotulador": HUMANO, "dt_rotulo_utc": dt.replace(tzinfo=None),
                "cd_versao_catalogo": versao}
        linhas.append({**base, "cd_pergunta": "C1", "ds_resposta_humana": nome})
        sub = r.get("sub")
        if sub and sub != "outro":
            nome_sub = subs.get((r["motivo"], sub))
            if nome_sub is None:
                avisos.append(f"caso {caso}: submotivo '{sub}' fora da taxonomia {versao}")
            else:
                linhas.append({**base, "cd_pergunta": f"C2_{_slug(nome)}", "ds_resposta_humana": nome_sub})
    return linhas, avisos


def rotulos_ia(arquivo: Path = IA) -> list[dict]:
    if not arquivo.exists():
        return []
    linhas = []
    agora = datetime.now(UTC).replace(tzinfo=None)
    for caso, r in json.loads(arquivo.read_text()).items():
        if r.get("motivo"):
            linhas.append({"cd_alvo": "caso", "id_alvo": int(caso), "cd_pergunta": "C1", "nm_rotulador": MODELO_IA,
                           "ds_resposta_humana": r["motivo"], "dt_rotulo_utc": agora, "cd_versao_catalogo": None})
    return linhas


def importar(conn, origem: Path = ORIGEM, com_ia: bool = True) -> dict:
    """Grava no gabarito com a resposta atual do modelo ao lado (para medir acerto). Idempotente por rotulador."""
    humanos, avisos = rotulos_humanos(origem)
    linhas = humanos + (rotulos_ia() if com_ia else [])
    if not linhas:
        return {"humanos": 0, "ia": 0, "avisos": avisos}
    rotuladores = sorted({x["nm_rotulador"] for x in linhas})
    conn.execute(text("DELETE FROM fct_gabarito WHERE cd_alvo = 'caso' AND nm_rotulador IN ("
                      + ",".join(f"'{r}'" for r in rotuladores) + ")"))
    for x in linhas:
        indicador = "motivo" if x["cd_pergunta"] == "C1" else "submotivo"
        modelo = conn.execute(text("SELECT ds_resposta FROM fct_caso_indicador WHERE id_caso = :c AND cd_indicador = :i "
                                   "AND dt_vigencia_fim IS NULL"), {"c": x["id_alvo"], "i": indicador}).scalar()
        conn.execute(text(
            "INSERT INTO fct_gabarito (cd_alvo, id_alvo, cd_pergunta, ds_resposta_humana, ds_resposta_modelo, "
            "nm_rotulador, dt_rotulo_utc, cd_versao_catalogo) VALUES (:cd_alvo, :id_alvo, :cd_pergunta, "
            ":ds_resposta_humana, :modelo, :nm_rotulador, :dt_rotulo_utc, :cd_versao_catalogo)"), {**x, "modelo": modelo})
    return {"humanos": len(humanos), "ia": len(linhas) - len(humanos), "avisos": avisos}
