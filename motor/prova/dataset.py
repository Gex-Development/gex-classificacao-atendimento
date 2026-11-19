"""Dataset da prova SC-012 (T009).

Fontes (todas locais, em `legado/`, fora do git por conter PII):
- `legado/prova_rotulador_dados.json`: as 40 conversas do rotulador de ofertas (30 do gabarito + 10 com oferta).
- `legado/motor-v1-scratchpad/rotulos2/rotulos/*_Gabriel.json`: rótulos por conversa do Gabriel.
- `legado/prova/rotulos_msg/*.json`: rótulos por mensagem exportados do Artifact (ver exporta_rotulos.py).
- `~/.claude/cockpit-atendimento/arquitetura-v2/jev/jev_res.json`: leitura por conversa inteira do Jev (legado).

Nada daqui vai para log além de ids.
"""

from __future__ import annotations

import glob
import json
from dataclasses import dataclass, field
from pathlib import Path

from motor.config import RAIZ
from motor.sensor.state import Msg

LEGADO = RAIZ / "legado"
JEV_CONVERSA = Path.home() / ".claude/cockpit-atendimento/arquitetura-v2/jev/jev_res.json"


@dataclass
class Caso:
    conv: str
    canal: str
    msgs: list[Msg]
    no_gabarito: bool
    rotulo_conversa: dict | None = None
    rotulos_msg: dict[int, dict] = field(default_factory=dict)  # idx da mensagem -> rótulo humano

    def idx_agente(self) -> list[int]:
        return [i for i, m in enumerate(self.msgs) if m.autor == "agente"]


def _ts(t: str) -> str:
    # o legado guarda "MM-DD HH:MM" (UTC, setembro/2026)
    return f"2026-{t.replace(' ', 'T')}:00Z" if t and len(t) == 11 else (t or "")


def carregar() -> list[Caso]:
    dados = json.loads((LEGADO / "prova_rotulador_dados.json").read_text())
    gab = {}
    for f in glob.glob(str(LEGADO / "motor-v1-scratchpad/rotulos2/rotulos/*_Gabriel.json")):
        r = json.loads(Path(f).read_text())
        gab[str(r["conv"])] = r
    msg_rot: dict[str, dict[int, dict]] = {}
    for f in glob.glob(str(LEGADO / "prova/rotulos_msg/**/*.json"), recursive=True):
        r = json.loads(Path(f).read_text())
        r = r.get("data", r)
        msg_rot.setdefault(str(r["conv"]), {})[int(r["idx"])] = r
    casos = []
    for c in dados["casos"]:
        msgs = [Msg("cliente" if m["q"] == "c" else "agente", _ts(m["t"]), m.get("x") or "") for m in c["msgs"]]
        casos.append(Caso(str(c["conv"]), c.get("canal") or "", msgs, bool(c.get("gabarito")),
                          gab.get(str(c["conv"])), msg_rot.get(str(c["conv"]), {})))
    return casos


def leitura_por_conversa() -> dict[str, dict]:
    """Respostas do Jev lendo a conversa inteira (motor v1), por id de conversa."""
    if not JEV_CONVERSA.exists():
        return {}
    return {str(k): v for k, v in json.loads(JEV_CONVERSA.read_text()).items()}
