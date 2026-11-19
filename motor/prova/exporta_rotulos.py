"""Consolida os rótulos por mensagem exportados do Artifact (T012).

O banco do Artifact só é lido pela ferramenta ArtifactData do Claude, que grava um JSON por documento em
`legado/prova/rotulos_msg/rotulos_msg/<conv>-<idx>.json`. Este script consolida em
`legado/prova/gabarito_mensagens.json` e imprime o resumo.
"""

import glob
import json
from collections import Counter
from pathlib import Path

from motor.config import RAIZ

ORIGEM = RAIZ / "legado/prova/rotulos_msg"
DESTINO = RAIZ / "legado/prova/gabarito_mensagens.json"


def main() -> None:
    rot = []
    for f in sorted(glob.glob(str(ORIGEM / "**/*.json"), recursive=True)):
        r = json.loads(Path(f).read_text())
        rot.append(r.get("data", r))
    DESTINO.write_text(json.dumps(rot, ensure_ascii=False, indent=1))
    print(f"{len(rot)} rótulos → {DESTINO.relative_to(RAIZ)}")
    print("oferta:", Counter(r["b1"] for r in rot), "| tipos:", Counter(r.get("b2") for r in rot if r["b1"] == "sim"))
    print("em dúvida:", sum(1 for r in rot if r.get("duvida")))


if __name__ == "__main__":
    main()
