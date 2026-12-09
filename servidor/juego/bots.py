"""Bots locales de prueba. La configuración se toma al crear cada sala."""
import json
import os
import tempfile
from pathlib import Path


DEFAULT_NAMES = ("Luna", "Kai", "Mika", "Ren", "Sora")


def default_profiles():
    from servidor.juego.avatar_inventory import basic_body_clothing
    forms = ("Form_00_Female", "Form_01_Male", "Form_01_Female", "Form_00_Male", "Form_02_Female")
    return [{"name": name, "form": form, "level": 10 + i * 10, "accuracy": 100,
             "appearance": list(basic_body_clothing()[form])} for i, (name, form) in enumerate(zip(DEFAULT_NAMES, forms))]


def validate_settings(value):
    from cliente.launcher_profiles import ProfileRepository
    from servidor.juego.avatar_inventory import BODY_ITEMS, basic_body_clothing
    if not isinstance(value, dict):
        raise ValueError("Configuración de bots inválida")
    count = int(value.get("count", 0))
    if not 0 <= count <= 5:
        raise ValueError("La cantidad de bots debe estar entre 0 y 5")
    profiles = value.get("profiles", default_profiles())
    if not isinstance(profiles, list) or len(profiles) != 5:
        raise ValueError("Se necesitan cinco fichas de bots")
    checked = []
    for raw in profiles:
        if not isinstance(raw, dict) or not {"name", "form", "level", "accuracy"} <= raw.keys():
            raise ValueError("Ficha de bot incompleta")
        name = str(raw["name"]).strip()
        try:
            encoded = name.encode("cp1252")
        except UnicodeEncodeError as error:
            raise ValueError("Nombre de bot: usa caracteres occidentales") from error
        if not 1 <= len(encoded) <= 19 or any(c < 32 or c == 127 for c in encoded):
            raise ValueError("Nombre de bot: entre 1 y 19 caracteres")
        form = raw["form"]
        if form not in BODY_ITEMS:
            raise ValueError("Cuerpo de bot inválido")
        level, accuracy = int(raw["level"]), int(raw["accuracy"])
        if not 1 <= level <= 99 or not 0 <= accuracy <= 100:
            raise ValueError("Nivel: 1–99. Precisión: 0–100")
        appearance = list(raw.get("appearance", basic_body_clothing()[form]))
        if ProfileRepository._validate_cosmetics({"appearance": appearance}) != form:
            raise ValueError("La ropa no coincide con el género y cuerpo del bot")
        checked.append(dict(name=name, form=form, level=level, accuracy=accuracy, appearance=appearance))
    if len({p["name"].casefold() for p in checked}) != 5:
        raise ValueError("Los bots deben tener nombres diferentes")
    return {"count": count, "profiles": checked}


def load_settings(base):
    try:
        return validate_settings(json.loads((Path(base) / "data" / "bots.json").read_text(encoding="utf-8")))
    except FileNotFoundError:
        return validate_settings({"count": 0})


def save_settings(base, value):
    settings = validate_settings(value)
    folder = Path(base) / "data"
    folder.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="bots-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(settings, stream)
        os.replace(name, folder / "bots.json")
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return settings
