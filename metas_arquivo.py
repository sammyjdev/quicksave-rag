"""Reads one section of `metas.json` (the 24 goals from the 3 `metas*.py` modules, same names and values the three modules held before they moved to `metas.json`)."""
import json
from pathlib import Path

CAMINHO = Path(__file__).resolve().parent / "metas.json"


def carregar(secao):
    return json.loads(CAMINHO.read_text(encoding="utf-8"))[secao]
