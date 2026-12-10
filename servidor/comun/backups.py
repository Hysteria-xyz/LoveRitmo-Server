"""Copias de seguridad de las bases SQLite del servidor (personajes y cuentas).

El servidor hace una copia al arrancar, otra cada backup_interval_s (server.json, por defecto cada
hora) y otra al cerrarse, en la carpeta backups/ junto a la base de personajes. De cada base se
guardan las backup_keep mas recientes (por defecto 48: dos dias de copias horarias); las del lanzador
(launcher-*.sqlite) no se tocan.

Para restaurar: cerrar el servidor, copiar servidor-personajes-<fecha>.sqlite encima de
characters.sqlite (y servidor-cuentas-<fecha>.sqlite encima de accounts.sqlite) y borrar los
archivos -wal y -shm que queden de la base vieja.
"""
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path


def backup(connection, folder, name, keep, now=None):
    """Copia la base abierta en connection (API de copia de SQLite: es coherente aunque el servidor
    siga escribiendo) y deja solo las keep copias mas recientes de name. Devuelve la ruta."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.fromtimestamp(time.time() if now is None else now).strftime("%Y%m%d-%H%M%S")
    target = folder / f"servidor-{name}-{stamp}.sqlite"
    temporary = folder / f"servidor-{name}-{stamp}.tmp"
    try:
        with closing(sqlite3.connect(temporary)) as copy:
            connection.backup(copy)
            if copy.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("la copia no supera la comprobacion de SQLite")
            copy.execute("PRAGMA journal_mode=DELETE")
            copy.commit()
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    copies = sorted(folder.glob(f"servidor-{name}-*.sqlite"))
    for old in copies[:max(0, len(copies) - keep)]:
        old.unlink(missing_ok=True)
    return target
