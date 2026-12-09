"""Comprueba en tu PC por que el cliente no carga una musica.

El cliente (0x819388 -> 0x818f77) abre MediaPath\\Sound\\BKG\\<nombre>.snb, calcula su MD5 y lo
compara con PARAM\\SoundHashTable.slk. Si el archivo falta o el MD5 no coincide, intenta
descargarlo del servidor de SC_BKG_SERVERLIST. Este script hace la misma comprobacion.

Pasos:
  python recover_tables.py "<instalacion>" <extract_slk.py> --tables soundhashtable lobbymusic
  python check_sound_hashes.py "<instalacion>\\MediaPath"
"""
if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))
import argparse
import hashlib
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
HASH_HEX = re.compile(r"[0-9a-fA-F]{16,32}")


def read_slk(path):
    rows, y, x = {}, 0, 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.startswith("C;"):
            continue
        value = None
        for part in line.split(";")[1:]:
            if part.startswith("Y"):
                y = int(part[1:])
            elif part.startswith("X"):
                x = int(part[1:])
            elif part.startswith("K"):
                value = part[1:].strip('"')
        if value is not None:
            rows.setdefault(y, {})[x] = value
    return [row for _, row in sorted(rows.items())]


def expected_hashes(table):
    """Lee hashes MD5; esta tabla serializa cada byte con %x, sin cero inicial."""
    found = {}
    for row in table:
        cells = [str(value).strip() for _, value in sorted(row.items())]
        digest = next((cell for cell in cells if HASH_HEX.fullmatch(cell)), None)
        name = next((cell for cell in cells if cell != digest and re.fullmatch(r"[\w .\\/-]+", cell) and not cell.isdigit()), None)
        if digest and name:
            base = re.split(r"[\\/]", name)[-1].casefold()
            found[base if base.endswith(".snb") else base + ".snb"] = digest.lower()
    return found


def client_md5(data):
    """Formato observado en SoundHashTable: 0a 01 ff se escribe a1ff."""
    return "".join(format(value, "x") for value in hashlib.md5(data).digest())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("media_root", type=Path)
    parser.add_argument("--hash-table", type=Path, default=HERE / "evidence" / "tables" / "soundhashtable.slk")
    parser.add_argument("--lobbymusic", type=Path, default=HERE / "evidence" / "tables" / "lobbymusic.slk")
    args = parser.parse_args()
    if not args.hash_table.is_file():
        sys.exit(f"Falta {args.hash_table}. Genera la tabla con recover_tables.py --tables soundhashtable (ver cabecera).")
    expected = expected_hashes(read_slk(args.hash_table))
    print(f"SoundHashTable: {len(expected)} archivos con MD5")
    directory = args.media_root / "Sound" / "BKG"
    on_disk = {p.name.casefold(): p for p in directory.glob("*") if p.is_file()} if directory.is_dir() else {}
    print(f"Carpeta {directory}: {len(on_disk)} archivos")
    wanted = sorted(expected)
    if args.lobbymusic.is_file():
        names = [row.get(2, "") for row in read_slk(args.lobbymusic)[1:]]
        wanted = sorted({name.casefold() + ".snb" for name in names if name})
        print(f"lobbymusic: {len(wanted)} canciones (las que pide el lobby)")
    problems = 0
    for name in wanted:
        path = on_disk.get(name)
        if name not in expected:
            print(f"  SIN HASH   {name} (no esta en SoundHashTable: el cliente lo tratara como no valido)")
            problems += 1
        elif path is None:
            print(f"  FALTA      {name}")
            problems += 1
        else:
            digest = client_md5(path.read_bytes())
            if digest != expected[name]:
                print(f"  DISTINTO   {name} hash cliente local {digest} esperado {expected[name]}")
                problems += 1
    print("Todo coincide: la musica no falla por archivos/hash." if not problems else f"{problems} problemas: esos son los archivos que el cliente intentara descargar por HTTP.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
