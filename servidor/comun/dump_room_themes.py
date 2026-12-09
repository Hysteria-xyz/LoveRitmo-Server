"""Muestra los temas de sala (escenarios) que reconoce el cliente.

SC_SEND_ROOMINFO (39) lleva en el offset 34 un uint32 que el cliente busca en WaitingRoomThemeTable
(tabla global 0xd5c730). Un valor que no exista en esa tabla deja la sala sin tema valido. Este
script descifra PARAM\\waitingroomthemetable.slk.spak de tu MediaPath y lista las filas para que
pruebes un identificador real con LOVERITMO_ROOM_THEME=<id> (o lab_server.py --room-theme <id>).

Solo lee: no escribe en el cliente. Guarda una copia legible en evidence\\tables\\.
Uso:
  python dump_room_themes.py "<instalacion>\\MediaPath"
"""
if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[2]))
import argparse
import re
from pathlib import Path

from servidor.juego.musicdata import Blowfish, table_xor
from servidor.comun.resources import qpack_entries, read_member

HERE = Path(__file__).resolve().parents[2]


def table_key(executable_bytes):
    match = re.search(bytes.fromhex("4c6f766562656174") + rb"[\x20-\x7E]{6}\x00", executable_bytes)
    if not match:
        raise ValueError("No encuentro la clave de tablas PARAM en LoveRitmo.exe")
    return match.group(0)[:-1]


def decode_table(spak, executable):
    """Devuelve el texto SYLK de un contenedor .slk.spak (mismo cifrado que usa prepare_audio_overlay)."""
    entry = next(qpack_entries(spak))
    payload = read_member(spak, entry)
    if len(payload) % 8:
        raise ValueError("Longitud cifrada invalida")
    cipher = Blowfish(executable, table_key(Path(executable).read_bytes()))
    plain = table_xor(cipher.decrypt(payload)).rstrip(b"\0")
    try:
        text = plain.decode("utf-8")
    except UnicodeDecodeError:
        text = plain.decode("cp1252", errors="replace")
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), text)
    if not (text.startswith("ID;") or "\nC;" in text[:2000]):
        raise ValueError("El descifrado no produjo SYLK; la tabla puede usar otro formato")
    return text


def rows(text):
    table, y, x = {}, 0, 0
    for line in text.splitlines():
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
            table.setdefault(y, {})[x] = value
    return [row for _, row in sorted(table.items())]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("media_root", type=Path, help="MediaPath del cliente original")
    parser.add_argument("--exe", type=Path, help="LoveRitmo.exe (por defecto, junto a MediaPath)")
    args = parser.parse_args()
    media = args.media_root.resolve()
    executable = args.exe or media.parent / "LoveRitmo.exe"
    spak = media / "PARAM" / "waitingroomthemetable.slk.spak"
    text = decode_table(spak, executable)
    output = HERE / "evidence" / "tables"
    output.mkdir(parents=True, exist_ok=True)
    (output / "waitingroomthemetable.slk").write_text(text, encoding="utf-8", newline="")
    table = rows(text)
    print(f"Filas: {len(table) - 1} (copia legible en {output / 'waitingroomthemetable.slk'})")
    for number, row in enumerate(table):
        print(("cabecera " if number == 0 else f"fila {number:3d} ") + " | ".join(str(row[key])[:28] for key in sorted(row)[:8]))
    print("\nPrueba un identificador de la primera columna con: $env:LOVERITMO_ROOM_THEME = '<id>'  y luego .\\Reiniciar_LoveRitmoLab.ps1")


if __name__ == "__main__":
    main()
