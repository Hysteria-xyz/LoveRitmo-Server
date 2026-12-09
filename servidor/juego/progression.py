"""Rangos de XP de leveltable.slk del cliente original."""
import json
from pathlib import Path
LEVEL_XP = {int(k): v for k, v in json.loads((Path(__file__).resolve().parents[2] / "data/levels.json").read_text(encoding="utf-8")).items()}

def experience_for_level(level, experience):
    # El nivel elegido en el panel manda; mantener XP solo dentro de su rango.
    return max(LEVEL_XP[level], min(experience, LEVEL_XP[level + 1] - 1))
