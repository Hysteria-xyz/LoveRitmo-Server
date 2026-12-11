"""Gestor y empaquetador stand-alone de musicas para LoveRitmo-Server.

No depende de librerias externas ni de modulos internos del servidor: puede copiarse a otra PC
junto con un paquete .zip generado aqui para importar canciones sin necesitar LoveSpace ni FFmpeg
en la PC destino.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

NUMERIC_MUSIC_COLS = {1, 4, 5, 7, 9, 10, 11, 12, 23}
INT_SONG_FIELDS = ("ID", "SoundSourceSN", "Difficulty", "Popularity", "Newsong")
FLOAT_SONG_FIELDS = ("BPM", "Second", "StartDelayTime")
LAB_AUDIO_KEY = b"LoveRitmoLab2026"
PACKAGE_SCHEMA = 1

TABLE_XOR_WORDS = (
    0xED41, 0xF319, 0xF87B, 0xE3D1, 0xDAC3, 0xDB67, 0xD489, 0xC829,
    0xA49B, 0x74A7, 0x5A7F, 0x1AD7, 0x0305, 0xE545, 0xFEE9, 0x5597,
)

CRC_TABLE: list[int] = []
for _n in range(256):
    _crc = _n << 24
    for _ in range(8):
        _crc = ((_crc << 1) ^ (0x04C11DB7 if _crc & 0x80000000 else 0)) & 0xFFFFFFFF
    CRC_TABLE.append(_crc)


# ---------------------------------------------------------------------------
# Utilidades binarias autocontenidas (Blowfish, QPACK, SYLK, Ogg Vorbis)
# ---------------------------------------------------------------------------

class Blowfish:
    """Blowfish ECB estandar usando constantes pi leidas del ejecutable del cliente."""

    def __init__(self, executable: Path, key: bytes) -> None:
        data = Path(executable).read_bytes()
        offset = data.find(struct.pack("<II", 0x243F6A88, 0x85A308D3))
        if offset < 0:
            raise ValueError(f"Constantes Blowfish ausentes en {executable}")
        self.p = list(struct.unpack_from("<18I", data, offset))
        self.s = list(struct.unpack_from("<1024I", data, offset + 72))
        if len(key) > 56:
            raise ValueError("La clave Blowfish supera 56 bytes")
        padded = key + bytes(56 - len(key))
        for i in range(18):
            word = 0
            for j in range(4):
                word = (word << 8) | padded[(i * 4 + j) % 56]
            self.p[i] ^= word
        left = right = 0
        for table in (self.p, self.s):
            for index in range(0, len(table), 2):
                left, right = self._encrypt_block(left, right)
                table[index : index + 2] = [left, right]

    def _f(self, value: int) -> int:
        s = self.s
        return (
            (((s[value >> 24] + s[256 + ((value >> 16) & 255)]) & 0xFFFFFFFF)
             ^ s[512 + ((value >> 8) & 255)])
            + s[768 + (value & 255)]
        ) & 0xFFFFFFFF

    def _encrypt_block(self, left: int, right: int) -> tuple[int, int]:
        for index in range(16):
            left ^= self.p[index]
            right ^= self._f(left)
            left, right = right, left
        return right ^ self.p[17], left ^ self.p[16]

    def encrypt(self, data: bytes) -> bytes:
        if len(data) % 8:
            raise ValueError("La longitud de datos ECB debe ser multiplo de 8")
        out = bytearray()
        for offset in range(0, len(data), 8):
            left, right = struct.unpack_from(">II", data, offset)
            out += struct.pack(">II", *self._encrypt_block(left, right))
        return bytes(out)

    def decrypt(self, data: bytes) -> bytes:
        if len(data) % 8:
            raise ValueError("La longitud de datos ECB debe ser multiplo de 8")
        out = bytearray()
        for offset in range(0, len(data), 8):
            left, right = struct.unpack_from(">II", data, offset)
            for index in range(17, 1, -1):
                left ^= self.p[index]
                right ^= self._f(left)
                left, right = right, left
            out += struct.pack(">II", right ^ self.p[0], left ^ self.p[1])
        return bytes(out)


def table_xor(data: bytes) -> bytes:
    """XOR reversible utilizado en las tablas PARAM."""
    counter = int(f"{len(data):032b}"[::-1], 2)
    out = bytearray(data)
    for offset in range(0, len(data) - 1, 2):
        mask = 0
        for bit, word in enumerate(TABLE_XOR_WORDS):
            if counter & (1 << bit):
                mask ^= word
        out[offset] ^= mask & 255
        out[offset + 1] ^= mask >> 8
        counter = (counter + 1) & 0xFFFFFFFF
    return bytes(out)


def qpack_entries(path: Path):
    """Itera las entradas de un contenedor QPACK (.spak)."""
    size = path.stat().st_size
    with path.open("rb") as stream:
        header = stream.read(21)
        if len(header) != 21 or header[:6] != b"QPACK\0":
            raise ValueError(f"Cabecera QPACK invalida en {path}")
        count = struct.unpack_from("<I", header, 10)[0]
        table_end = 21 + count * 520
        if table_end > size:
            raise ValueError(f"Directorio QPACK truncado en {path}")
        for index in range(count):
            entry = stream.read(520)
            name = entry[:512].split(b"\0", 1)[0].decode("cp1252")
            length, offset = struct.unpack_from("<II", entry, 512)
            if not name or ":" in name or ".." in Path(name).parts:
                raise ValueError(f"Nombre de entrada inseguro en indice {index}")
            if offset < table_end or offset + length > size:
                raise ValueError(f"Rango invalido en indice {index}")
            yield {"index": index, "name": name, "offset": offset, "length": length}


def read_member(path: Path, entry: dict) -> bytes:
    with path.open("rb") as stream:
        stream.seek(entry["offset"])
        data = stream.read(entry["length"])
    if len(data) != entry["length"]:
        raise ValueError("Entrada truncada en QPACK")
    return data


def ogg_pages(data: bytes, start: int = 0) -> list[bytearray]:
    pages: list[bytearray] = []
    while data[start : start + 4] == b"OggS" and start + 27 <= len(data):
        segments = data[start + 26]
        end = start + 27 + segments
        length = 27 + segments + sum(data[start + 27 : end])
        if start + length > len(data):
            raise ValueError("Pagina Ogg truncada")
        pages.append(bytearray(data[start : start + length]))
        start += length
    return pages


def page_body(page: bytearray | bytes) -> bytes:
    return bytes(page[27 + page[26] :])


def header_packets(pages: list[bytearray]) -> list[bytes]:
    packets: list[bytes] = []
    packet = bytearray()
    for page in pages:
        offset = 27 + page[26]
        for length in page[27:offset]:
            packet += page[offset : offset + length]
            offset += length
            if length < 255:
                packets.append(bytes(packet))
                packet.clear()
            if len(packets) == 3:
                return packets
    return packets


def update_page(page: bytearray | bytes, serial: int | None = None, sequence: int | None = None) -> bytes:
    buf = bytearray(page)
    if serial is not None:
        struct.pack_into("<I", buf, 14, serial)
    if sequence is not None:
        struct.pack_into("<I", buf, 18, sequence)
    buf[22:26] = bytes(4)
    crc = 0
    for value in buf:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ CRC_TABLE[((crc >> 24) ^ value) & 255]
    struct.pack_into("<I", buf, 22, crc)
    return bytes(buf)


def make_page(packets: list[bytes], serial: int, sequence: int, flags: int = 0) -> bytes:
    lacing: list[int] = []
    for packet in packets:
        lacing.extend([255] * (len(packet) // 255) + [len(packet) % 255])
    if len(lacing) > 255:
        raise ValueError("Pagina de cabecera demasiado grande")
    page = (
        b"OggS"
        + bytes([0, flags])
        + bytes(8)
        + struct.pack("<II", serial, sequence)
        + bytes(4)
        + bytes([len(lacing)])
        + bytes(lacing)
        + b"".join(packets)
    )
    return update_page(page)


def rebuild_ogg(snb: bytes, identification: bytes, comment: bytes, setup: bytes) -> bytes:
    start = snb.find(b"OggS")
    pages = ogg_pages(snb, start)
    if not pages:
        raise ValueError("Sin paginas Ogg intactas en el archivo SNB")
    if pages[0][5] & 1 and int.from_bytes(pages[0][6:14], "little") == 0:
        pages = pages[1:]
    serial = struct.unpack_from("<I", pages[0], 14)[0]
    result = make_page([identification], serial, 0, 2) + make_page([comment, setup], serial, 1)
    for sequence, page in enumerate(pages, 2):
        result += update_page(page, serial, sequence)
    return result


def sylk_rows(text: str) -> list[dict[int, str]]:
    """Extrae filas de celdas SYLK ordenadas por Y."""
    table: dict[int, dict[int, str]] = {}
    y = x = 0
    for line in text.splitlines():
        if not line.startswith("C;"):
            continue
        value = None
        # En SYLK un ';' dentro de un valor se escribe ';;'.
        for part in line.replace(";;", "\0").split(";")[1:]:
            part = part.replace("\0", ";")
            if part.startswith("Y"):
                y = int(part[1:])
            elif part.startswith("X"):
                x = int(part[1:])
            elif part.startswith("K"):
                value = part[1:].strip('"')
        if value is not None:
            table.setdefault(y, {})[x] = value
    return [row for _, row in sorted(table.items())]


def client_md5(data: bytes) -> str:
    """Formato MD5 compacto que usa SoundHashTable (sin cero inicial por byte)."""
    return "".join(format(value, "x") for value in hashlib.md5(data).digest())


def write_atomic(path: Path, payload: bytes | str, encoding: str = "utf-8") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    if isinstance(payload, bytes):
        temp.write_bytes(payload)
    else:
        temp.write_text(payload, encoding=encoding, newline="")
    os.replace(temp, path)


# ---------------------------------------------------------------------------
# Lectura/escritura de tablas PARAM y audio del juego
# ---------------------------------------------------------------------------

def table_key(executable: Path) -> bytes:
    """Extrae la clave PARAM oficial usada por el cliente (Lovebeat + 6 caracteres)."""
    data = executable.read_bytes()
    match = re.search(b"Lovebeat[\x20-\x7E]{6}\x00", data)
    if match:
        return match.group(0)[:-1]
    raise ValueError(f"No se encontro la clave PARAM en {executable}")


def candidate_keys(executable: Path) -> list[bytes]:
    data = executable.read_bytes()
    keys: list[bytes] = []
    exact = re.search(b"Lovebeat[\x20-\x7E]{6}\x00", data)
    if exact:
        keys.append(exact.group(0)[:-1])
    for match in re.findall(b"Lovebeat[\x20-\x7E]{4,16}\x00", data, re.I):
        key = match[:-1]
        if key not in keys:
            keys.append(key)
    if not keys:
        raise ValueError(f"No se encontraron claves PARAM en {executable}")
    return keys


def decode_table_text(plain: bytes) -> tuple[str, str]:
    """Texto de la tabla y la codificacion con la que se leyo, para volver a escribirla igual.

    Las tablas del cliente estan en cp1252 y pueden llevar bytes basura tras la marca final 'E'
    (relleno del cifrado); se descartan, igual que al reescribir la tabla."""
    for marker in (b"\r\nE\r\n", b"\nE\n"):
        end = plain.rfind(marker)
        if end >= 0:
            plain = plain[: end + len(marker)]
            break
    for encoding in ("utf-8", "cp1252"):
        try:
            return plain.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    # latin-1 nunca falla y conserva cada byte tal cual al volver a codificar.
    return plain.decode("latin-1"), "latin-1"


def decode_spak_table(spak_path: Path, executable: Path) -> tuple[bytearray, str, str]:
    """Devuelve (cabecera QPACK, texto SYLK, codificacion del texto)."""
    entry = next(qpack_entries(spak_path))
    raw_bytes = spak_path.read_bytes()
    prefix = bytearray(raw_bytes[: entry["offset"]])
    payload = read_member(spak_path, entry)
    if len(payload) % 8:
        raise ValueError(f"Longitud cifrada invalida en {spak_path}")
    for key in candidate_keys(executable):
        plain = table_xor(Blowfish(executable, key).decrypt(payload)).rstrip(b"\0")
        text, encoding = decode_table_text(plain)
        if text.startswith("ID;") or "\nC;" in text[:2000]:
            return prefix, text, encoding
    raise ValueError(f"No se pudo descifrar {spak_path}")


def encode_table_text(sylk_text: str, encoding: str, label: str) -> bytes:
    try:
        return sylk_text.encode(encoding)
    except UnicodeEncodeError as error:
        bad = sylk_text[error.start:error.end]
        raise ValueError(f"{label}: el texto {bad!r} no se puede guardar en la codificacion de la tabla ({encoding})") from error


def encode_spak_table(prefix: bytearray, sylk_text: str, executable: Path, encoding: str = "utf-8") -> bytes:
    plain = encode_table_text(sylk_text, encoding, "Tabla PARAM")
    plain += bytes((-len(plain)) % 8)
    cipher = Blowfish(executable, table_key(executable))
    encrypted = cipher.encrypt(table_xor(plain))
    if table_xor(cipher.decrypt(encrypted)) != plain:
        raise ValueError("Fallo de verificacion al cifrar tabla PARAM")
    header = bytearray(prefix)
    struct.pack_into("<I", header, 21 + 512, len(encrypted))
    return bytes(header) + encrypted


def clean_sylk_body(text: str) -> tuple[str, int]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    end_index = None
    max_y = 0
    for idx, line in enumerate(lines):
        if line.startswith("C;"):
            for part in line.split(";")[1:]:
                if part.startswith("Y") and part[1:].isdigit():
                    max_y = max(max_y, int(part[1:]))
        elif line.strip() == "E":
            end_index = idx
    if end_index is None:
        raise ValueError("Tabla SYLK sin marca de fin 'E'")
    body = "\r\n".join(lines[:end_index])
    if body and not body.endswith("\r\n"):
        body += "\r\n"
    return body, max_y


def format_musictable_row(y_index: int, row: dict[int, str], col_count: int) -> list[str]:
    lines = []
    for col in range(1, col_count + 1):
        val = str(row.get(col, ""))
        if "\r" in val or "\n" in val or '"' in val or "\0" in val:
            raise ValueError(f"Valor no compatible en columna {col}: {val!r}")
        if col in NUMERIC_MUSIC_COLS and val != "" and not re.fullmatch(r"-?\d+(\.\d+)?", val):
            raise ValueError(f"La columna {col} debe ser numerica: {val!r}")
        val = val.replace(";", ";;")
        cell = f"K{val}" if (col in NUMERIC_MUSIC_COLS and val != "") else f'K"{val}"'
        prefix = f"C;Y{y_index};X{col};" if col == 1 else f"C;X{col};"
        lines.append(prefix + cell)
    return lines


def parse_song_record(header_row: dict[int, str], row: dict[int, str]) -> dict:
    record: dict[str, object] = {label: row.get(col, "") for col, label in header_row.items()}
    for field in INT_SONG_FIELDS:
        if field in record:
            record[field] = int(record[field] or 0)
    for field in FLOAT_SONG_FIELDS:
        if field in record:
            record[field] = float(record[field] or 0)
    return record


def collect_donors(media_root: Path) -> list[tuple[Path, list[bytes]]]:
    donors: list[tuple[Path, list[bytes]]] = []
    for path in sorted(media_root.rglob("*.ogg*")):
        if not path.is_file():
            continue
        data = path.read_bytes()
        if b"OggS" not in data:
            continue
        try:
            packets = header_packets(ogg_pages(data, data.find(b"OggS")))
        except (ValueError, IndexError):
            continue
        if len(packets) == 3 and packets[2].startswith(b"\x05vorbis"):
            donors.append((path, packets))
    return donors


def validate_ogg_with_ffmpeg(ogg_bytes: bytes, ffmpeg_path: Path, name: str) -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        candidate = Path(tmpdir) / f"{Path(name).stem}.ogg"
        candidate.write_bytes(ogg_bytes)
        decoded = subprocess.run(
            [str(ffmpeg_path), "-v", "error", "-xerror", "-i", str(candidate), "-f", "null", "-"],
            capture_output=True,
            timeout=60,
        )
        if decoded.returncode or decoded.stderr:
            detail = decoded.stderr.decode(errors="replace")[:300]
            raise ValueError(f"FFmpeg rechazo {name}: {detail}")


def find_compatible_packets(
    donors: list[tuple[Path, list[bytes]]],
    suffix: bytes,
) -> list[tuple[Path, list[bytes], str]]:
    """Busca un donador con sufijo exacto o empalme de codebook por ancla de 64 bytes."""
    exact = [(donor, pk, "matching_setup_suffix") for donor, pk in donors if pk[2].endswith(suffix)]
    if exact:
        return exact
    if len(suffix) >= 64:
        anchor = suffix[:64]
        spliced: list[tuple[Path, list[bytes], str]] = []
        for donor, pk in donors:
            # El ancla tiene que estar justo donde empezaria el sufijo (puede repetirse antes).
            idx = len(pk[2]) - len(suffix)
            if idx > 0 and pk[2][idx:idx + 64] == anchor:
                spliced.append((donor, [pk[0], pk[1], pk[2][:idx] + suffix], "spliced_setup_codebook"))
        return spliced
    return []


def reconstruct_ogg_from_snb(
    snb_path: Path,
    donors: list[tuple[Path, list[bytes]]],
    ffmpeg_path: Path | None = None,
) -> tuple[bytes, str, str]:
    """Devuelve (ogg, nombre del donador, metodo). Un empalme de codebook solo se acepta validado por FFmpeg."""
    data = snb_path.read_bytes()
    start = data.find(b"OggS")
    if start < 0:
        raise ValueError(f"{snb_path.name} no contiene paginas OggS")
    pages = ogg_pages(data, start)
    if not pages:
        raise ValueError(f"{snb_path.name} no tiene paginas Ogg intactas")
    suffix = data[768:start]
    if pages[0][5] & 1 and int.from_bytes(pages[0][6:14], "little") == 0:
        suffix += page_body(pages[0])
    choices = find_compatible_packets(donors, suffix)
    if not choices:
        raise ValueError(f"No hay cabecera donadora compatible para {snb_path.name}")
    errors: list[str] = []
    for donor_path, packets, method in choices:
        if method == "spliced_setup_codebook" and ffmpeg_path is None:
            errors.append(f"{donor_path.name}: el empalme de codebook necesita FFmpeg para validarse")
            continue
        try:
            ogg = rebuild_ogg(data, *packets)
            if ffmpeg_path is not None:
                validate_ogg_with_ffmpeg(ogg, ffmpeg_path, snb_path.name)
        except ValueError as err:
            errors.append(f"{donor_path.name}: {err}")
            continue
        return ogg, donor_path.name, method
    raise ValueError(f"Ningun donador sirve para {snb_path.name}: " + "; ".join(errors))


def encrypt_ogg_to_snb(
    ogg_bytes: bytes,
    target_exe: Path,
    lab_key: bytes = LAB_AUDIO_KEY,
) -> tuple[bytes, str, str]:
    if not ogg_bytes.startswith(b"OggS") or len(ogg_bytes) < 1024:
        raise ValueError("El archivo Ogg de entrada es invalido o demasiado pequeno")
    cipher = Blowfish(target_exe, lab_key)
    encrypted_header = cipher.encrypt(ogg_bytes[:256])
    snb = cipher.encrypt(ogg_bytes[256:1024]) + ogg_bytes[1024:]
    if cipher.decrypt(encrypted_header) + cipher.decrypt(snb[:768]) + snb[768:] != ogg_bytes:
        raise ValueError("Error al verificar el recifrado del .snb")
    return snb, encrypted_header.hex(), lab_key.hex()


# ---------------------------------------------------------------------------
# Descubrimiento de rutas y operaciones principales
# ---------------------------------------------------------------------------

def default_server_root() -> Path | None:
    here = Path(__file__).resolve()
    for candidate in (Path.cwd(), here.parent, here.parents[1]):
        if (candidate / "local_settings.json").is_file() and (candidate / "data" / "music-catalog.json").is_file():
            return candidate
    return None


def default_ffmpeg() -> Path | None:
    which = shutil.which("ffmpeg")
    if which:
        return Path(which).resolve()
    here = Path(__file__).resolve()
    for root in (Path.cwd(), here.parents[1], here.parents[2] if len(here.parents) > 2 else here.parent):
        for rel in ("ffmpeg/bin/ffmpeg.exe", "ffmpeg/ffmpeg.exe"):
            candidate = root / rel
            if candidate.is_file():
                return candidate.resolve()
    return None


def find_source_executable(source_root: Path, explicit: Path | None = None) -> Path:
    if explicit is not None:
        return explicit.resolve(strict=True)
    for name in ("LoveSpace.exe", "LoveRitmo.exe"):
        candidate = source_root / name
        if candidate.is_file():
            return candidate.resolve(strict=True)
    raise FileNotFoundError(f"No se encontro LoveSpace.exe ni LoveRitmo.exe en {source_root}")


def load_server_context(server_root: Path) -> dict:
    server_root = server_root.resolve(strict=True)
    settings_path = server_root / "local_settings.json"
    catalog_path = server_root / "data" / "music-catalog.json"
    songs_path = server_root / "evidence" / "songs.json"
    if not settings_path.is_file() or not catalog_path.is_file():
        raise FileNotFoundError(
            "Falta local_settings.json o data/music-catalog.json. Abre Launcher.bat una vez en esa carpeta."
        )
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    catalog = json.loads(catalog_path.read_text(encoding="utf-8-sig"))
    target_exe = Path(settings["game_root"]) / "LoveRitmo.exe"
    if not target_exe.is_file():
        raise FileNotFoundError(f"No se encontro LoveRitmo.exe en {target_exe.parent}")
    overlay = Path(catalog["media_root"]).resolve(strict=True)
    return {
        "server_root": server_root,
        "settings_path": settings_path,
        "catalog_path": catalog_path,
        "songs_path": songs_path,
        "settings": settings,
        "catalog": catalog,
        "target_exe": target_exe,
        "overlay": overlay,
    }


def list_source_songs(
    source_root: Path,
    server_root: Path | None = None,
    source_exe: Path | None = None,
    only_new: bool = True,
) -> tuple[dict[int, str], list[dict[int, str]]]:
    """Lista canciones del cliente origen (opcionalmente filtrando las que ya estan en LoveRitmo)."""
    source_root = source_root.resolve(strict=True)
    src_exe = find_source_executable(source_root, source_exe)
    _, src_txt, _ = decode_spak_table(source_root / "MediaPath" / "PARAM" / "musictable.slk.spak", src_exe)
    src_rows = sylk_rows(src_txt)
    hdr = src_rows[0]
    src_bkg = source_root / "MediaPath" / "Sound" / "BKG"

    existing_titles: set[tuple[str, str, str]] = set()
    if only_new and server_root is not None:
        ctx = load_server_context(server_root)
        entries = ctx["catalog"].get("entries", {})
        _, dst_txt, _ = decode_spak_table(ctx["overlay"] / "PARAM" / "musictable.slk.spak", ctx["target_exe"])
        for r in sylk_rows(dst_txt)[1:]:
            if r.get(1, "").isdigit() and f"0:{int(r[1])}" in entries:
                existing_titles.add((r.get(2, "").strip().casefold(), r.get(3, "").strip().casefold(), r.get(4, "").strip()))

    available: list[dict[int, str]] = []
    for row in src_rows[1:]:
        sid, sn, fn = row.get(1, "").strip(), row.get(7, "").strip(), row.get(6, "").strip()
        if not (sid.isdigit() and sn.isdigit() and fn):
            continue
        if not (src_bkg / f"{fn}.snb").is_file():
            continue
        title_key = (row.get(2, "").strip().casefold(), row.get(3, "").strip().casefold(), row.get(4, "").strip())
        if only_new and title_key in existing_titles:
            continue
        available.append(row)
    return hdr, available


def list_overlay_songs(server_root: Path) -> tuple[dict[int, str], list[dict[int, str]]]:
    """Lista todas las canciones presentes en el overlay de LoveRitmo-Server con .snb jugable."""
    ctx = load_server_context(server_root)
    _, dst_txt, _ = decode_spak_table(ctx["overlay"] / "PARAM" / "musictable.slk.spak", ctx["target_exe"])
    dst_rows = sylk_rows(dst_txt)
    hdr = dst_rows[0]
    entries = ctx["catalog"].get("entries", {})
    playable = [r for r in dst_rows[1:] if r.get(1, "").isdigit() and f"0:{int(r[1])}" in entries]
    return hdr, playable


AUDIO_NAME = re.compile(r"[A-Za-z0-9_\-]{1,64}")


def _safe_audio_name(name: str) -> str:
    """Nombre de audio sin rutas: viene de tablas o de paquetes .zip ajenos."""
    name = name.strip()
    if not AUDIO_NAME.fullmatch(name):
        raise ValueError(f"Nombre de audio no permitido: {name!r} (solo letras, numeros, '_' y '-')")
    return name


def update_soundhashtable_hashes(sh_body: str, updates: dict[str, str]) -> str:
    """Actualiza en sitio el MD5 de filas existentes en el cuerpo SYLK de soundhashtable."""
    if not updates:
        return sh_body
    row_files: dict[int, str] = {}
    current_y = 0
    current_x = 0
    out_lines: list[str] = []
    for line in sh_body.split("\r\n"):
        if line.startswith("C;"):
            val = None
            for part in line.split(";")[1:]:
                if part.startswith("Y") and part[1:].isdigit():
                    current_y = int(part[1:])
                elif part.startswith("X") and part[1:].isdigit():
                    current_x = int(part[1:])
                elif part.startswith("K"):
                    val = part[1:].strip('"')
            if val is not None:
                if current_x == 1:
                    row_files[current_y] = val.strip().casefold()
                elif current_x == 2:
                    fn_key = row_files.get(current_y, "")
                    if fn_key in updates:
                        line = re.sub(r';K"[^"]*"', f';K"{updates[fn_key]}"', line, count=1)
        out_lines.append(line)
    return "\r\n".join(out_lines)


def _apply_ogg_songs_to_overlay(
    ctx: dict,
    song_items: list[tuple],
    log=lambda msg: None,
) -> list[dict]:
    """Inserta o repara filas y audios .ogg validados en el overlay de LoveRitmo-Server.

    Primero prepara y valida todo en memoria; solo si todo es correcto escribe los audios
    (sin pisar existentes salvo reparacion), luego hashes, catalogo y canciones, y la musictable al final.
    """
    overlay = ctx["overlay"]
    target_exe = ctx["target_exe"]
    catalog = ctx["catalog"]
    settings = ctx["settings"]
    server_root = ctx["server_root"]
    bkg = (overlay / "Sound" / "BKG").resolve()

    mt_prefix, dst_music_txt, mt_encoding = decode_spak_table(overlay / "PARAM" / "musictable.slk.spak", target_exe)
    dst_rows = sylk_rows(dst_music_txt)
    dst_hdr = dst_rows[0]
    expected_cols = [dst_hdr[c] for c in sorted(dst_hdr)]

    def owner_of(r: dict[int, str]) -> tuple[str, str]:
        return (r.get(2, "").strip().casefold(), r.get(3, "").strip().casefold())

    existing_ids = {int(r[1]) for r in dst_rows[1:] if r.get(1, "").isdigit()}
    existing_sn = {int(r[7]) for r in dst_rows[1:] if r.get(7, "").isdigit()}
    file_owners: dict[str, set[tuple[str, str]]] = {}
    # SN de cada audio ya instalado, por cancion y archivo: otra dificultad del mismo tema lo comparte.
    installed_sn: dict[tuple[tuple[str, str], str], int] = {}
    for r in dst_rows[1:]:
        fn = r.get(6, "").strip().casefold()
        if fn:
            file_owners.setdefault(fn, set()).add(owner_of(r))
            if r.get(7, "").isdigit():
                installed_sn.setdefault((owner_of(r), fn), int(r[7]))
    existing_title_rows: dict[tuple[str, str, str], dict[int, str]] = {
        (*owner_of(r), r.get(4, "").strip()): r
        for r in dst_rows[1:]
        if r.get(1, "").isdigit()
    }

    sh_prefix, dst_hash_txt, sh_encoding = decode_spak_table(overlay / "PARAM" / "soundhashtable.slk.spak", target_exe)
    hash_rows = sylk_rows(dst_hash_txt)
    existing_hashes = {
        r.get(1, "").strip().casefold(): r.get(2, "").strip().lower()
        for r in hash_rows[1:]
        if r.get(1, "").strip()
    }
    existing_catalog_by_file = {
        entry.get("filename", "").casefold(): entry
        for key, entry in catalog["entries"].items()
        if key.startswith("0:")
    }

    mt_body, mt_max_y = clean_sylk_body(dst_music_txt)
    sh_body, sh_max_y = clean_sylk_body(dst_hash_txt)
    songs_list = json.loads(ctx["songs_path"].read_text(encoding="utf-8")) if ctx["songs_path"].is_file() else []

    def next_free() -> int:
        return max(existing_ids | existing_sn | {2138}) + 1

    def reusable(snb_key: str) -> bool:
        """Audio ya instalado y jugable: se puede compartir sin volver a escribirlo."""
        return snb_key in existing_catalog_by_file and snb_key in existing_hashes and (bkg / snb_key).is_file()

    def name_taken(name: str) -> bool:
        key = f"{name}.snb".casefold()
        return name.casefold() in file_owners or key in existing_hashes or key in planned_files or (bkg / f"{name}.snb").exists()

    added_mt_lines: list[str] = []
    added_sh_lines: list[str] = []
    updated_sh_hashes: dict[str, str] = {}
    planned_files: dict[str, tuple[str, bytes]] = {}  # clave -> (nombre real, bytes .snb)
    repair_files: set[str] = set()
    catalog_dirty = False
    songs_dirty = False
    audio_info: dict[str, tuple[str, str, str]] = {}  # clave -> (header_hex, key_hex, md5)
    renamed: dict[tuple[tuple[str, str], str], str] = {}  # (cancion, archivo original) -> archivo final
    sn_map: dict[tuple[tuple[str, str], str], int] = {}  # (cancion, archivo final) -> SoundSourceSN
    results: list[dict] = []

    for src_hdr, raw_row, ogg_bytes, *extra in song_items:
        reconstruction = extra[0] if extra else "matching_setup_suffix"
        src_cols = [src_hdr[c] for c in sorted(src_hdr)]
        if src_cols != expected_cols:
            raise ValueError("Las columnas de musictable no coinciden con las de LoveRitmo")
        row = dict(raw_row)
        song_owner = owner_of(row)
        title_key = (*song_owner, row.get(4, "").strip())
        # Misma cancion = mismo titulo, artista y dificultad. El ID no basta: cada servidor asigna los suyos.
        existing_row = existing_title_rows.get(title_key)

        is_repair = False
        if existing_row is not None:
            existing_sid = int(existing_row[1])
            base_fn = _safe_audio_name(existing_row.get(6, ""))
            existing_snb = f"{base_fn}.snb"
            if (
                f"0:{existing_sid}" in catalog["entries"]
                and (bkg / existing_snb).is_file()
                and existing_snb.casefold() in existing_hashes
            ):
                log(f"Omitida (ya existe): {row.get(2)} [Dif {row.get(4)}]")
                results.append({"id": existing_sid, "title": row.get(2, ""), "difficulty": row.get(4, ""), "status": "already_installed"})
                continue
            if file_owners.get(base_fn.casefold(), set()) - {song_owner} and not reusable(existing_snb.casefold()):
                # Reescribirlo cambiaria el audio de otra cancion que usa el mismo archivo.
                log(f"Omitida (audio {existing_snb} compartido con otra cancion): {row.get(2)} [Dif {row.get(4)}]")
                results.append({"id": existing_sid, "title": row.get(2, ""), "difficulty": row.get(4, ""), "status": "shared_audio"})
                continue
            row = dict(existing_row)
            if not any(int(entry.get("ID", -1)) == existing_sid for entry in songs_list):
                songs_list.append(parse_song_record(dst_hdr, row))
                songs_dirty = True
            sid = existing_sid
            is_repair = True
        else:
            sid = int(row[1])
            sn = int(row[7])
            if sid in existing_ids:
                sid = next_free()
            row[1] = str(sid)
            existing_ids.add(sid)

            # Archivo de audio: el original si es de esta cancion y no pisa nada; si no, uno nuevo.
            original_fn = _safe_audio_name(row.get(6, ""))
            rename_key = (song_owner, original_fn.casefold())
            if rename_key in renamed:
                base_fn = renamed[rename_key]
            else:
                base_fn = original_fn
                key = f"{base_fn}.snb".casefold()
                owners = file_owners.get(base_fn.casefold(), set())
                conflict = (owners and song_owner not in owners) or (
                    key not in planned_files and not reusable(key) and (key in existing_hashes or (bkg / f"{base_fn}.snb").exists())
                )
                if conflict:
                    base_fn, suffix = f"imp_{sid}", 1
                    while name_taken(base_fn):
                        base_fn, suffix = f"imp_{sid}_{suffix}", suffix + 1
                renamed[rename_key] = base_fn
            row[6] = base_fn

            # Todas las dificultades que comparten audio comparten SoundSourceSN.
            audio_key = (song_owner, base_fn.casefold())
            if audio_key in sn_map:
                sn = sn_map[audio_key]
            elif audio_key in installed_sn:
                sn = installed_sn[audio_key]
            elif sn in existing_sn:
                sn = next_free()
            sn_map[audio_key] = sn
            row[7] = str(sn)
            existing_sn.add(sn)

        snb_filename = f"{base_fn}.snb"
        snb_key = snb_filename.casefold()
        dst_snb = (bkg / snb_filename).resolve()
        if dst_snb.parent != bkg:
            raise ValueError(f"Ruta de audio fuera de Sound/BKG: {snb_filename}")
        if is_repair:
            repair_files.add(snb_key)

        if snb_key in audio_info:
            header_hex, key_hex, digest = audio_info[snb_key]
        elif reusable(snb_key):
            cached = existing_catalog_by_file[snb_key]
            header_hex, key_hex, digest = cached["header_hex"], cached["key_hex"], existing_hashes[snb_key]
        else:
            snb_bytes, header_hex, key_hex = encrypt_ogg_to_snb(ogg_bytes, target_exe)
            digest = client_md5(snb_bytes)
            planned_files[snb_key] = (snb_filename, snb_bytes)
        audio_info[snb_key] = (header_hex, key_hex, digest)

        if snb_key not in existing_hashes:
            sh_max_y += 1
            added_sh_lines.append(f'C;X1;Y{sh_max_y};K"{snb_filename}"')
            added_sh_lines.append(f'C;X2;Y{sh_max_y};K"{digest}"')
            existing_hashes[snb_key] = digest
        elif existing_hashes[snb_key] != digest:
            updated_sh_hashes[snb_key] = digest
            existing_hashes[snb_key] = digest

        if not is_repair:
            mt_max_y += 1
            added_mt_lines.extend(format_musictable_row(mt_max_y, row, len(dst_hdr)))
            songs_list = [entry for entry in songs_list if int(entry.get("ID", -1)) != sid]
            songs_list.append(parse_song_record(dst_hdr, row))
            songs_dirty = True
            file_owners.setdefault(base_fn.casefold(), set()).add(song_owner)
            existing_title_rows[title_key] = row

        entry_data = {
            "key_hex": key_hex,
            "header_hex": header_hex,
            "filename": snb_filename,
            "reconstruction": reconstruction,
        }
        catalog["entries"][f"0:{sid}"] = entry_data
        existing_catalog_by_file[snb_key] = entry_data
        catalog_dirty = True

        action_label = "Reparada" if is_repair else "Preparada"
        log(f"{action_label} ID {sid}: {row.get(2)} (Dif {row.get(4)}, {snb_filename})")
        results.append({
            "id": sid,
            "title": row.get(2, ""),
            "singer": row.get(3, ""),
            "difficulty": row.get(4, ""),
            "bpm": row.get(5, ""),
            "filename": snb_filename,
            "md5": digest,
            "status": "repaired" if is_repair else "imported",
        })

    if not added_mt_lines and not catalog_dirty:
        return results

    # Todo cifrado y validado antes de tocar el disco.
    has_sh_changes = bool(added_sh_lines or updated_sh_hashes)
    updated_mt_txt = mt_body + "\r\n".join(added_mt_lines) + "\r\nE\r\n" if added_mt_lines else None
    sh_body_updated = update_soundhashtable_hashes(sh_body, updated_sh_hashes)
    updated_sh_txt = sh_body_updated + ("\r\n".join(added_sh_lines) + "\r\n" if added_sh_lines else "") + "E\r\n"
    mt_spak = encode_spak_table(mt_prefix, updated_mt_txt, target_exe, mt_encoding) if updated_mt_txt else None
    sh_spak = encode_spak_table(sh_prefix, updated_sh_txt, target_exe, sh_encoding) if has_sh_changes else None
    mt_plain = encode_table_text(updated_mt_txt, mt_encoding, "musictable") if updated_mt_txt else None
    sh_plain = encode_table_text(updated_sh_txt, sh_encoding, "soundhashtable") if has_sh_changes else None

    for snb_key, (snb_filename, _) in planned_files.items():
        if snb_key not in repair_files and (bkg / snb_filename).exists():
            raise ValueError(f"{snb_filename} ya existe en Sound/BKG: no se sobrescribe")
    for snb_filename, snb_bytes in planned_files.values():
        write_atomic(bkg / snb_filename, snb_bytes)

    tables_dir = server_root / "evidence" / "tables"
    if sh_spak is not None and sh_plain is not None:
        write_atomic(overlay / "PARAM" / "soundhashtable.slk.spak", sh_spak)
        tables_dir.mkdir(parents=True, exist_ok=True)
        write_atomic(tables_dir / "soundhashtable.slk", sh_plain)
        reconstructed_copy = overlay / "soundhashtable.reconstructed.slk"
        if reconstructed_copy.is_file():
            write_atomic(reconstructed_copy, sh_plain)

    if catalog_dirty:
        write_atomic(ctx["catalog_path"], json.dumps(catalog, indent=2))
        settings["playable_songs"] = sum(1 for k in catalog["entries"] if k.startswith("0:"))
        write_atomic(ctx["settings_path"], json.dumps(settings, indent=2))
    if songs_dirty:
        write_atomic(ctx["songs_path"], json.dumps(songs_list))

    # La musictable al final: hasta aqui el juego no ve ninguna cancion nueva.
    if mt_spak is not None and mt_plain is not None:
        tables_dir.mkdir(parents=True, exist_ok=True)
        write_atomic(tables_dir / "musictable.slk", mt_plain)
        write_atomic(overlay / "PARAM" / "musictable.slk.spak", mt_spak)
    imported_count = sum(1 for r in results if r["status"] == "imported")
    repaired_count = sum(1 for r in results if r["status"] == "repaired")
    log(f"Listo: {imported_count} importadas, {repaired_count} reparadas.")
    return results


def import_from_client(
    server_root: Path,
    source_root: Path,
    song_ids: list[int],
    ffmpeg_path: Path | None = None,
    source_exe: Path | None = None,
    log=lambda msg: None,
) -> list[dict]:
    """Reconstruye e importa canciones seleccionadas desde un cliente origen hacia LoveRitmo-Server."""
    ctx = load_server_context(server_root)
    source_root = source_root.resolve(strict=True)
    src_exe = find_source_executable(source_root, source_exe)
    ffmpeg = ffmpeg_path.resolve(strict=True) if ffmpeg_path else default_ffmpeg()
    if ffmpeg is None:
        raise FileNotFoundError("Se necesita ffmpeg.exe para validar los audios desde el cliente origen.")

    _, src_txt, _ = decode_spak_table(source_root / "MediaPath" / "PARAM" / "musictable.slk.spak", src_exe)
    src_rows = sylk_rows(src_txt)
    src_hdr = src_rows[0]
    wanted = set(song_ids)
    chosen = [r for r in src_rows[1:] if r.get(1, "").isdigit() and int(r[1]) in wanted]
    if not chosen:
        raise ValueError("No se encontraron los IDs solicitados en el cliente origen.")

    log(f"Buscando cabeceras donadoras en {source_root / 'MediaPath'}...")
    donors = collect_donors(source_root / "MediaPath")
    validated_dir = server_root / "evidence" / "audio-audit" / "validated-ogg"
    if validated_dir.is_dir():
        donors.extend(collect_donors(validated_dir))
    if not donors:
        raise ValueError("No se encontraron archivos .ogg donadores en el cliente origen.")

    src_bkg = source_root / "MediaPath" / "Sound" / "BKG"
    ogg_cache: dict[str, tuple[bytes, str]] = {}
    items: list[tuple] = []
    for row in chosen:
        fn = _safe_audio_name(row[6])
        snb_name = f"{fn}.snb"
        key = snb_name.casefold()
        if key not in ogg_cache:
            log(f"Reconstruyendo y validando audio {snb_name}...")
            ogg_bytes, donor_name, method = reconstruct_ogg_from_snb(src_bkg / snb_name, donors, ffmpeg)
            log(f"  Audio valido ({snb_name}, donador {donor_name}, {method})")
            ogg_cache[key] = (ogg_bytes, method)
        items.append((src_hdr, row, *ogg_cache[key]))

    return _apply_ogg_songs_to_overlay(ctx, items, log=log)


def export_song_package(
    destination_zip: Path,
    song_ids: list[int],
    source_mode: str,
    server_root: Path | None = None,
    source_root: Path | None = None,
    ffmpeg_path: Path | None = None,
    source_exe: Path | None = None,
    log=lambda msg: None,
) -> dict:
    """Empaqueta canciones con sus filas de tabla y audios .ogg validados en un .zip portable."""
    destination_zip = Path(destination_zip).resolve()
    wanted = set(song_ids)
    if not wanted:
        raise ValueError("Selecciona al menos una cancion para empaquetar.")

    ogg_files: dict[str, bytes] = {}
    packaged_rows: list[dict] = []

    if source_mode == "client":
        if source_root is None:
            raise ValueError("Indica la carpeta del cliente origen.")
        source_root = source_root.resolve(strict=True)
        src_exe = find_source_executable(source_root, source_exe)
        ffmpeg = ffmpeg_path.resolve(strict=True) if ffmpeg_path else default_ffmpeg()
        if ffmpeg is None:
            raise FileNotFoundError("Se necesita ffmpeg.exe para validar los audios al empaquetar desde cliente.")
        _, txt, _ = decode_spak_table(source_root / "MediaPath" / "PARAM" / "musictable.slk.spak", src_exe)
        all_rows = sylk_rows(txt)
        hdr = all_rows[0]
        chosen = [r for r in all_rows[1:] if r.get(1, "").isdigit() and int(r[1]) in wanted]
        if not chosen:
            raise ValueError("No se encontraron las canciones seleccionadas.")
        log(f"Leyendo donadores en {source_root / 'MediaPath'}...")
        donors = collect_donors(source_root / "MediaPath")
        if server_root is not None:
            validated_dir = server_root / "evidence" / "audio-audit" / "validated-ogg"
            if validated_dir.is_dir():
                donors.extend(collect_donors(validated_dir))
        src_bkg = source_root / "MediaPath" / "Sound" / "BKG"
        for row in chosen:
            fn = _safe_audio_name(row[6])
            ogg_rel = f"audio/{fn}.ogg"
            if ogg_rel not in ogg_files:
                log(f"Reconstruyendo {fn}.snb...")
                ogg_bytes, donor_name, method = reconstruct_ogg_from_snb(src_bkg / f"{fn}.snb", donors, ffmpeg)
                log(f"  Validado {fn}.ogg (donador {donor_name}, {method})")
                ogg_files[ogg_rel] = ogg_bytes
            packaged_rows.append({"row": {str(c): row.get(c, "") for c in sorted(hdr)}, "audio": ogg_rel})
    elif source_mode == "overlay":
        if server_root is None:
            raise ValueError("Indica la carpeta de LoveRitmo-Server.")
        ctx = load_server_context(server_root)
        _, txt, _ = decode_spak_table(ctx["overlay"] / "PARAM" / "musictable.slk.spak", ctx["target_exe"])
        all_rows = sylk_rows(txt)
        hdr = all_rows[0]
        chosen = [r for r in all_rows[1:] if r.get(1, "").isdigit() and int(r[1]) in wanted]
        if not chosen:
            raise ValueError("No se encontraron las canciones seleccionadas en el overlay.")
        entries = ctx["catalog"]["entries"]
        for row in chosen:
            sid = int(row[1])
            entry = entries.get(f"0:{sid}")
            if not entry:
                raise ValueError(f"La cancion {sid} no tiene entrada de catalogo en music-catalog.json")
            fn = _safe_audio_name(row[6])
            ogg_rel = f"audio/{fn}.ogg"
            if ogg_rel not in ogg_files:
                snb_path = ctx["overlay"] / "Sound" / "BKG" / entry["filename"]
                snb_bytes = snb_path.read_bytes()
                cipher = Blowfish(ctx["target_exe"], bytes.fromhex(entry["key_hex"]))
                ogg_bytes = cipher.decrypt(bytes.fromhex(entry["header_hex"])) + cipher.decrypt(snb_bytes[:768]) + snb_bytes[768:]
                if not ogg_bytes.startswith(b"OggS"):
                    raise ValueError(f"No se pudo reconstruir Ogg desde {snb_path.name}")
                if ffmpeg_path is not None:
                    validate_ogg_with_ffmpeg(ogg_bytes, ffmpeg_path, snb_path.name)
                ogg_files[ogg_rel] = ogg_bytes
            packaged_rows.append({"row": {str(c): row.get(c, "") for c in sorted(hdr)}, "audio": ogg_rel})
            log(f"Empaquetada ID {sid}: {row.get(2)} ({ogg_rel})")
    else:
        raise ValueError(f"Modo de origen desconocido: {source_mode}")

    manifest = {
        "schema": PACKAGE_SCHEMA,
        "columns": [hdr[c] for c in sorted(hdr)],
        "songs": packaged_rows,
    }
    destination_zip.parent.mkdir(parents=True, exist_ok=True)
    temp_zip = destination_zip.with_name(destination_zip.name + ".tmp")
    with zipfile.ZipFile(temp_zip, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        for rel_path, blob in sorted(ogg_files.items()):
            archive.writestr(rel_path, blob)
    os.replace(temp_zip, destination_zip)
    return {
        "package": str(destination_zip),
        "songs": len(packaged_rows),
        "audio_files": len(ogg_files),
        "bytes": destination_zip.stat().st_size,
    }


def inspect_song_package(package_zip: Path, server_root: Path | None = None) -> dict:
    """Lee el manifiesto de un paquete .zip para previsualizar sus canciones."""
    package_zip = Path(package_zip).resolve(strict=True)
    with zipfile.ZipFile(package_zip, "r") as archive:
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        names = set(archive.namelist())
    if manifest.get("schema") != PACKAGE_SCHEMA:
        raise ValueError("Version de paquete no compatible.")
    for item in manifest["songs"]:
        if item["audio"] not in names:
            raise ValueError(f"Falta el audio {item['audio']} dentro del paquete.")

    existing_titles: set[tuple[str, str, str]] = set()
    if server_root is not None:
        try:
            ctx = load_server_context(server_root)
            entries = ctx["catalog"].get("entries", {})
            _, dst_txt, _ = decode_spak_table(ctx["overlay"] / "PARAM" / "musictable.slk.spak", ctx["target_exe"])
            for r in sylk_rows(dst_txt)[1:]:
                if r.get(1, "").isdigit() and f"0:{int(r[1])}" in entries:
                    existing_titles.add((r.get(2, "").strip().casefold(), r.get(3, "").strip().casefold(), r.get(4, "").strip()))
        except OSError:
            pass
    for item in manifest["songs"]:
        row = item["row"]
        key = (row.get("2", "").strip().casefold(), row.get("3", "").strip().casefold(), row.get("4", "").strip())
        item["already_installed"] = key in existing_titles
    return manifest


def import_song_package(package_zip: Path, server_root: Path, log=lambda msg: None) -> list[dict]:
    """Instala todas las canciones de un paquete .zip dentro del overlay de otra PC."""
    ctx = load_server_context(server_root)
    package_zip = Path(package_zip).resolve(strict=True)
    with zipfile.ZipFile(package_zip, "r") as archive:
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        if manifest.get("schema") != PACKAGE_SCHEMA:
            raise ValueError("Version de paquete no compatible.")
        columns = manifest["columns"]
        src_hdr = {idx: col for idx, col in enumerate(columns, 1)}
        items: list[tuple[dict[int, str], dict[int, str], bytes]] = []
        audio_cache: dict[str, bytes] = {}
        for item in manifest["songs"]:
            audio_path = item["audio"]
            if audio_path not in audio_cache:
                audio_cache[audio_path] = archive.read(audio_path)
            row = {int(k): str(v) for k, v in item["row"].items()}
            items.append((src_hdr, row, audio_cache[audio_path]))
    return _apply_ogg_songs_to_overlay(ctx, items, log=log)


# ---------------------------------------------------------------------------
# Interfaz grafica stand-alone (Tkinter)
# ---------------------------------------------------------------------------

def launch_gui(initial_server: Path | None = None, initial_source: Path | None = None) -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title("LoveRitmo · Gestor y Empaquetador de Músicas")
    root.geometry("980x680")
    root.minsize(820, 560)

    detected_server = initial_server or default_server_root()
    detected_ffmpeg = default_ffmpeg()
    detected_source = initial_source or (Path(r"C:\Game\LoveSpace") if Path(r"C:\Game\LoveSpace").is_dir() else None)

    server_var = tk.StringVar(value=str(detected_server) if detected_server else "")
    ffmpeg_var = tk.StringVar(value=str(detected_ffmpeg) if detected_ffmpeg else "")
    status_var = tk.StringVar(value="Listo.")
    busy = {"value": False}

    top = ttk.LabelFrame(root, text="Entorno de LoveRitmo-Server (PC actual)", padding=8)
    top.pack(fill="x", padx=10, pady=(10, 6))

    ttk.Label(top, text="Carpeta LoveRitmo-Server:").grid(row=0, column=0, sticky="w")
    ttk.Entry(top, textvariable=server_var).grid(row=0, column=1, sticky="ew", padx=6)

    def browse_server():
        chosen = filedialog.askdirectory(title="Selecciona la carpeta de LoveRitmo-Server")
        if chosen:
            server_var.set(chosen)
            refresh_status()

    ttk.Button(top, text="Examinar…", command=browse_server).grid(row=0, column=2, padx=(0, 6))

    ttk.Label(top, text="ffmpeg.exe:").grid(row=1, column=0, sticky="w", pady=(6, 0))
    ttk.Entry(top, textvariable=ffmpeg_var).grid(row=1, column=1, sticky="ew", padx=6, pady=(6, 0))

    def browse_ffmpeg():
        chosen = filedialog.askopenfilename(title="Selecciona ffmpeg.exe", filetypes=[("FFmpeg", "ffmpeg.exe"), ("Ejecutables", "*.exe")])
        if chosen:
            ffmpeg_var.set(chosen)

    ttk.Button(top, text="Examinar…", command=browse_ffmpeg).grid(row=1, column=2, padx=(0, 6), pady=(6, 0))
    top.columnconfigure(1, weight=1)

    notebook = ttk.Notebook(root)
    notebook.pack(fill="both", expand=True, padx=10, pady=4)

    # --- Panel de registro inferior ---
    bottom = ttk.Frame(root, padding=(10, 4, 10, 10))
    bottom.pack(fill="x")
    progress = ttk.Progressbar(bottom, mode="indeterminate")
    progress.pack(fill="x", pady=(0, 4))
    ttk.Label(bottom, textvariable=status_var).pack(anchor="w")
    log_box = tk.Text(bottom, height=7, state="disabled", wrap="word")
    log_box.pack(fill="x", pady=(4, 0))

    def append_log(message: str) -> None:
        def _write():
            log_box.configure(state="normal")
            log_box.insert("end", message + "\n")
            log_box.see("end")
            log_box.configure(state="disabled")
        root.after(0, _write)

    def refresh_status() -> None:
        path = server_var.get().strip()
        if not path:
            status_var.set("Selecciona la carpeta LoveRitmo-Server donde ya ejecutaste Launcher.bat.")
            return
        try:
            ctx = load_server_context(Path(path))
            count = sum(1 for k in ctx["catalog"]["entries"] if k.startswith("0:"))
            status_var.set(f"Overlay activo: {count} canciones jugables ({ctx['overlay'].name}).")
        except Exception as err:
            status_var.set(f"Aviso de entorno: {err}")

    def run_async(title: str, worker, on_done=None) -> None:
        if busy["value"]:
            messagebox.showinfo("Ocupado", "Espera a que termine la operación actual.")
            return
        busy["value"] = True
        status_var.set(title)
        progress.start(12)

        def target():
            try:
                res = worker()
            except Exception as err:
                append_log(f"ERROR: {err}")
                # Python borra `err` al salir del except: se pasa el texto ya calculado.
                message = str(err)
                root.after(0, lambda message=message: (progress.stop(), busy.__setitem__("value", False), status_var.set(f"Error: {message}"), messagebox.showerror("Error", message)))
                return

            def finish():
                progress.stop()
                busy["value"] = False
                refresh_status()
                if on_done:
                    on_done(res)

            root.after(0, finish)

        threading.Thread(target=target, daemon=True).start()

    # ---------------- Pestana 1: Importar desde cliente ----------------
    tab_client = ttk.Frame(notebook, padding=8)
    notebook.add(tab_client, text="1. Importar desde cliente (LoveSpace)")

    src_var = tk.StringVar(value=str(detected_source) if detected_source else "")
    filter_var = tk.StringVar()
    only_new_var = tk.BooleanVar(value=True)
    client_rows_cache: list[dict[int, str]] = []

    row_src = ttk.Frame(tab_client)
    row_src.pack(fill="x")
    ttk.Label(row_src, text="Cliente donador:").pack(side="left")
    ttk.Entry(row_src, textvariable=src_var).pack(side="left", fill="x", expand=True, padx=6)

    def browse_src():
        chosen = filedialog.askdirectory(title="Selecciona la carpeta del cliente donador (ej. C:\\Game\\LoveSpace)")
        if chosen:
            src_var.set(chosen)

    ttk.Button(row_src, text="Examinar…", command=browse_src).pack(side="left", padx=(0, 6))
    ttk.Checkbutton(row_src, text="Solo canciones nuevas", variable=only_new_var).pack(side="left", padx=(0, 6))

    row_filter = ttk.Frame(tab_client)
    row_filter.pack(fill="x", pady=6)
    ttk.Label(row_filter, text="Buscar:").pack(side="left")
    ttk.Entry(row_filter, textvariable=filter_var).pack(side="left", fill="x", expand=True, padx=6)

    cols = ("id", "title", "singer", "diff", "bpm", "file")
    tree_client = ttk.Treeview(tab_client, columns=cols, show="headings", selectmode="extended")
    for cid, label, width in (
        ("id", "ID", 65),
        ("title", "Título", 310),
        ("singer", "Artista", 170),
        ("diff", "Dif.", 50),
        ("bpm", "BPM", 65),
        ("file", "Archivo", 100),
    ):
        tree_client.heading(cid, text=label)
        tree_client.column(cid, width=width, anchor="w" if cid in ("title", "singer") else "center")
    scroll_c = ttk.Scrollbar(tab_client, orient="vertical", command=tree_client.yview)
    tree_client.configure(yscrollcommand=scroll_c.set)
    tree_client.pack(side="left", fill="both", expand=True)
    scroll_c.pack(side="left", fill="y")

    def populate_client_tree(*_):
        tree_client.delete(*tree_client.get_children())
        q = filter_var.get().strip().casefold()
        for r in client_rows_cache:
            vals = (r.get(1, ""), r.get(2, ""), r.get(3, ""), r.get(4, ""), r.get(5, ""), r.get(6, ""))
            if not q or any(q in str(v).casefold() for v in vals):
                tree_client.insert("", "end", iid=str(r[1]), values=vals)

    filter_var.trace_add("write", populate_client_tree)

    def load_client_list():
        src_text = src_var.get().strip()
        if not src_text:
            messagebox.showwarning("Falta ruta", "Indica la carpeta del cliente donador.")
            return
        src = Path(src_text)
        srv = Path(server_var.get().strip()) if server_var.get().strip() else None

        def work():
            _, rows_found = list_source_songs(src, srv, only_new=only_new_var.get())
            return rows_found

        def done(rows_found):
            client_rows_cache[:] = rows_found
            populate_client_tree()
            append_log(f"Cargadas {len(rows_found)} canciones desde {src}.")

        run_async("Leyendo tabla del cliente donador…", work, done)

    ttk.Button(row_src, text="Cargar lista", command=load_client_list).pack(side="left")

    btns_c = ttk.Frame(tab_client, padding=(8, 0, 0, 0))
    btns_c.pack(side="left", fill="y")

    def select_all_client():
        tree_client.selection_set(tree_client.get_children())

    def clear_client():
        tree_client.selection_remove(tree_client.selection())

    def select_same_title():
        sel = tree_client.selection()
        if not sel:
            return
        titles = {tree_client.item(iid, "values")[1] for iid in sel}
        matches = [iid for iid in tree_client.get_children() if tree_client.item(iid, "values")[1] in titles]
        tree_client.selection_set(matches)

    def import_selected_from_client():
        sel = [int(iid) for iid in tree_client.selection()]
        if not sel:
            messagebox.showwarning("Sin selección", "Selecciona una o más canciones de la lista.")
            return
        srv_text, src_text = server_var.get().strip(), src_var.get().strip()
        if not srv_text or not src_text:
            messagebox.showwarning("Faltan rutas", "Indica tanto LoveRitmo-Server como el cliente donador.")
            return
        srv = Path(srv_text)
        src = Path(src_text)
        ff = Path(ffmpeg_var.get().strip()) if ffmpeg_var.get().strip() else None

        def work():
            return import_from_client(srv, src, sel, ffmpeg_path=ff, log=append_log)

        def done(res):
            imported = sum(1 for r in res if r.get("status") == "imported")
            messagebox.showinfo("Importación completada", f"Se importaron {imported} entradas al juego.")
            load_client_list()

        run_async(f"Importando {len(sel)} entradas…", work, done)

    def pack_selected_from_client():
        sel = [int(iid) for iid in tree_client.selection()]
        if not sel:
            messagebox.showwarning("Sin selección", "Selecciona una o más canciones para empaquetar.")
            return
        dest = filedialog.asksaveasfilename(
            title="Guardar paquete de canciones para enviar",
            defaultextension=".zip",
            initialfile="LoveRitmo-Musicas.zip",
            filetypes=[("Paquete ZIP", "*.zip")],
        )
        if not dest:
            return
        src = Path(src_var.get().strip())
        ff = Path(ffmpeg_var.get().strip()) if ffmpeg_var.get().strip() else None

        def work():
            return export_song_package(Path(dest), sel, "client", source_root=src, ffmpeg_path=ff, log=append_log)

        def done(res):
            mb = res["bytes"] / (1024 * 1024)
            messagebox.showinfo("Paquete creado", f"Listo: {res['songs']} entradas ({res['audio_files']} audios, {mb:.2f} MB) en:\n{res['package']}")

        run_async(f"Empaquetando {len(sel)} entradas a ZIP…", work, done)

    ttk.Button(btns_c, text="Seleccionar todo", command=select_all_client).pack(fill="x", pady=2)
    ttk.Button(btns_c, text="Todas las dif. del tema", command=select_same_title).pack(fill="x", pady=2)
    ttk.Button(btns_c, text="Limpiar selección", command=clear_client).pack(fill="x", pady=2)
    ttk.Separator(btns_c, orient="horizontal").pack(fill="x", pady=8)
    ttk.Button(btns_c, text="Importar al juego", command=import_selected_from_client).pack(fill="x", pady=3)
    ttk.Button(btns_c, text="Empaquetar .zip…", command=pack_selected_from_client).pack(fill="x", pady=3)

    # ---------------- Pestana 2: Empaquetar desde overlay ----------------
    tab_pack = ttk.Frame(notebook, padding=8)
    notebook.add(tab_pack, text="2. Empaquetar desde LoveRitmo-Server")

    pack_filter_var = tk.StringVar()
    only_extra_var = tk.BooleanVar(value=True)
    overlay_rows_cache: list[dict[int, str]] = []

    top_p = ttk.Frame(tab_pack)
    top_p.pack(fill="x", pady=(0, 6))
    ttk.Label(top_p, text="Buscar:").pack(side="left")
    ttk.Entry(top_p, textvariable=pack_filter_var).pack(side="left", fill="x", expand=True, padx=6)
    ttk.Checkbutton(top_p, text="Solo ID > 2138 (importadas)", variable=only_extra_var).pack(side="left", padx=(0, 6))

    tree_pack = ttk.Treeview(tab_pack, columns=cols, show="headings", selectmode="extended")
    for cid, label, width in (
        ("id", "ID", 65),
        ("title", "Título", 310),
        ("singer", "Artista", 170),
        ("diff", "Dif.", 50),
        ("bpm", "BPM", 65),
        ("file", "Archivo", 100),
    ):
        tree_pack.heading(cid, text=label)
        tree_pack.column(cid, width=width, anchor="w" if cid in ("title", "singer") else "center")
    scroll_p = ttk.Scrollbar(tab_pack, orient="vertical", command=tree_pack.yview)
    tree_pack.configure(yscrollcommand=scroll_p.set)
    tree_pack.pack(side="left", fill="both", expand=True)
    scroll_p.pack(side="left", fill="y")

    def populate_pack_tree(*_):
        tree_pack.delete(*tree_pack.get_children())
        q = pack_filter_var.get().strip().casefold()
        for r in overlay_rows_cache:
            if only_extra_var.get() and int(r[1]) <= 2138:
                continue
            vals = (r.get(1, ""), r.get(2, ""), r.get(3, ""), r.get(4, ""), r.get(5, ""), r.get(6, ""))
            if not q or any(q in str(v).casefold() for v in vals):
                tree_pack.insert("", "end", iid=str(r[1]), values=vals)

    pack_filter_var.trace_add("write", populate_pack_tree)
    only_extra_var.trace_add("write", populate_pack_tree)

    def load_overlay_list():
        srv_text = server_var.get().strip()
        if not srv_text:
            messagebox.showwarning("Falta ruta", "Indica la carpeta de LoveRitmo-Server.")
            return
        srv = Path(srv_text)

        def work():
            _, rows_found = list_overlay_songs(srv)
            return rows_found

        def done(rows_found):
            overlay_rows_cache[:] = rows_found
            populate_pack_tree()
            append_log(f"Cargadas {len(rows_found)} canciones del overlay actual.")

        run_async("Leyendo canciones del overlay…", work, done)

    ttk.Button(top_p, text="Cargar canciones", command=load_overlay_list).pack(side="left")

    btns_p = ttk.Frame(tab_pack, padding=(8, 0, 0, 0))
    btns_p.pack(side="left", fill="y")

    def pack_selected_from_overlay():
        sel = [int(iid) for iid in tree_pack.selection()]
        if not sel:
            messagebox.showwarning("Sin selección", "Selecciona una o más canciones para empaquetar.")
            return
        srv_text = server_var.get().strip()
        if not srv_text:
            messagebox.showwarning("Falta ruta", "Indica la carpeta de LoveRitmo-Server.")
            return
        dest = filedialog.asksaveasfilename(
            title="Guardar paquete de canciones para enviar",
            defaultextension=".zip",
            initialfile="LoveRitmo-Musicas.zip",
            filetypes=[("Paquete ZIP", "*.zip")],
        )
        if not dest:
            return
        srv = Path(srv_text)
        ff = Path(ffmpeg_var.get().strip()) if ffmpeg_var.get().strip() else None

        def work():
            return export_song_package(Path(dest), sel, "overlay", server_root=srv, ffmpeg_path=ff, log=append_log)

        def done(res):
            mb = res["bytes"] / (1024 * 1024)
            messagebox.showinfo("Paquete creado", f"Listo: {res['songs']} entradas ({res['audio_files']} audios, {mb:.2f} MB) en:\n{res['package']}")

        run_async(f"Empaquetando {len(sel)} entradas a ZIP…", work, done)

    ttk.Button(btns_p, text="Seleccionar todo", command=lambda: tree_pack.selection_set(tree_pack.get_children())).pack(fill="x", pady=2)
    ttk.Button(btns_p, text="Limpiar selección", command=lambda: tree_pack.selection_remove(tree_pack.selection())).pack(fill="x", pady=2)
    ttk.Separator(btns_p, orient="horizontal").pack(fill="x", pady=8)
    ttk.Button(btns_p, text="Empaquetar .zip…", command=pack_selected_from_overlay).pack(fill="x", pady=3)

    # ---------------- Pestana 3: Importar paquete (.zip) en otra PC ----------------
    tab_import = ttk.Frame(notebook, padding=8)
    notebook.add(tab_import, text="3. Importar paquete (.zip)")

    zip_var = tk.StringVar()
    row_zip = ttk.Frame(tab_import)
    row_zip.pack(fill="x", pady=(0, 6))
    ttk.Label(row_zip, text="Paquete .zip recibido:").pack(side="left")
    ttk.Entry(row_zip, textvariable=zip_var).pack(side="left", fill="x", expand=True, padx=6)

    pcols = ("id", "title", "singer", "diff", "bpm", "file", "state")
    tree_zip = ttk.Treeview(tab_import, columns=pcols, show="headings")
    for cid, label, width in (
        ("id", "ID", 65),
        ("title", "Título", 280),
        ("singer", "Artista", 160),
        ("diff", "Dif.", 50),
        ("bpm", "BPM", 65),
        ("file", "Archivo", 100),
        ("state", "Estado", 110),
    ):
        tree_zip.heading(cid, text=label)
        tree_zip.column(cid, width=width, anchor="w" if cid in ("title", "singer") else "center")
    scroll_z = ttk.Scrollbar(tab_import, orient="vertical", command=tree_zip.yview)
    tree_zip.configure(yscrollcommand=scroll_z.set)
    tree_zip.pack(side="left", fill="both", expand=True)
    scroll_z.pack(side="left", fill="y")

    def inspect_zip(path_str: str):
        srv = Path(server_var.get().strip()) if server_var.get().strip() else None

        def work():
            return inspect_song_package(Path(path_str), srv)

        def done(manifest):
            tree_zip.delete(*tree_zip.get_children())
            for idx, item in enumerate(manifest["songs"]):
                r = item["row"]
                state = "Ya instalada" if item.get("already_installed") else "Nueva"
                tree_zip.insert("", "end", iid=str(idx), values=(r.get("1", ""), r.get("2", ""), r.get("3", ""), r.get("4", ""), r.get("5", ""), r.get("6", ""), state))
            append_log(f"Paquete cargado: {len(manifest['songs'])} entradas.")

        run_async("Leyendo paquete .zip…", work, done)

    def browse_zip():
        chosen = filedialog.askopenfilename(title="Selecciona el paquete .zip de canciones", filetypes=[("Paquete ZIP", "*.zip")])
        if chosen:
            zip_var.set(chosen)
            inspect_zip(chosen)

    ttk.Button(row_zip, text="Elegir .zip…", command=browse_zip).pack(side="left")

    btns_z = ttk.Frame(tab_import, padding=(8, 0, 0, 0))
    btns_z.pack(side="left", fill="y")

    def install_zip_package():
        zip_path = zip_var.get().strip()
        if not zip_path:
            messagebox.showwarning("Falta paquete", "Primero elige un archivo .zip.")
            return
        srv_text = server_var.get().strip()
        if not srv_text:
            messagebox.showwarning("Falta ruta", "Indica la carpeta de LoveRitmo-Server.")
            return
        srv = Path(srv_text)

        def work():
            return import_song_package(Path(zip_path), srv, log=append_log)

        def done(res):
            imported = sum(1 for r in res if r.get("status") == "imported")
            skipped = sum(1 for r in res if r.get("status") == "already_installed")
            messagebox.showinfo("Instalación completada", f"Importadas: {imported}\nOmitidas (ya existían): {skipped}")
            inspect_zip(zip_path)

        run_async("Instalando canciones del paquete…", work, done)

    ttk.Button(btns_z, text="Instalar paquete en el juego", command=install_zip_package).pack(fill="x", pady=4)

    refresh_status()
    root.mainloop()
    return 0


# ---------------------------------------------------------------------------
# Interfaz de linea de comandos (opcional, usa --gui por defecto)
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Gestor y empaquetador stand-alone de musicas LoveRitmo.")
    subparsers = parser.add_subparsers(dest="command")

    gui_p = subparsers.add_parser("gui", help="Abre la interfaz grafica")
    gui_p.add_argument("--server", type=Path)
    gui_p.add_argument("--source", type=Path)

    imp_p = subparsers.add_parser("import-client", help="Importa canciones desde un cliente donador")
    imp_p.add_argument("--server", type=Path, default=default_server_root())
    imp_p.add_argument("--source", type=Path, required=True)
    imp_p.add_argument("--ffmpeg", type=Path)
    imp_p.add_argument("--id", type=int, action="append", dest="ids", required=True)

    pack_p = subparsers.add_parser("pack", help="Empaqueta canciones a un .zip portable")
    pack_p.add_argument("--mode", choices=("client", "overlay"), required=True)
    pack_p.add_argument("--output", type=Path, required=True)
    pack_p.add_argument("--server", type=Path, default=default_server_root())
    pack_p.add_argument("--source", type=Path)
    pack_p.add_argument("--ffmpeg", type=Path)
    pack_p.add_argument("--id", type=int, action="append", dest="ids", required=True)

    inst_p = subparsers.add_parser("import-pack", help="Importa un paquete .zip portable en LoveRitmo-Server")
    inst_p.add_argument("--package", type=Path, required=True)
    inst_p.add_argument("--server", type=Path, default=default_server_root())

    args = parser.parse_args()
    log_stderr = lambda msg: print(msg, file=sys.stderr)
    if args.command in (None, "gui"):
        return launch_gui(getattr(args, "server", None), getattr(args, "source", None))
    if args.command == "import-client":
        if args.server is None:
            raise ValueError("Indica --server con la ruta a LoveRitmo-Server")
        res = import_from_client(args.server, args.source, args.ids, ffmpeg_path=args.ffmpeg, log=log_stderr)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    if args.command == "pack":
        res = export_song_package(
            args.output,
            args.ids,
            args.mode,
            server_root=args.server,
            source_root=args.source,
            ffmpeg_path=args.ffmpeg,
            log=log_stderr,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    if args.command == "import-pack":
        if args.server is None:
            raise ValueError("Indica --server con la ruta a LoveRitmo-Server")
        res = import_song_package(args.package, args.server, log=log_stderr)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
