if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[2]))
import argparse
import hashlib
import json
import os
import sqlite3
import struct
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PureWindowsPath


def qpack_entries(path):
    size = path.stat().st_size
    with path.open("rb") as stream:
        header = stream.read(21)
        if len(header) != 21 or header[:6] != b"QPACK\0":
            raise ValueError("Invalid QPACK header")
        count = struct.unpack_from("<I", header, 10)[0]
        table_end = 21 + count * 520
        if table_end > size:
            raise ValueError("Truncated QPACK directory")
        for index in range(count):
            entry = stream.read(520)
            name = entry[:512].split(b"\0", 1)[0].decode("cp1252")
            length, offset = struct.unpack_from("<II", entry, 512)
            member = PureWindowsPath(name)
            if not name or member.is_absolute() or member.drive or any(part in ("..", ".") or ":" in part for part in member.parts):
                raise ValueError(f"Unsafe member name at index {index}")
            if offset < table_end or offset + length > size:
                raise ValueError(f"Invalid payload range at index {index}")
            yield {"index": index, "name": name, "offset": offset, "length": length}


def read_member(path, entry, limit=64 * 1024 * 1024):
    if entry["length"] > limit:
        raise ValueError("Member exceeds configured byte limit")
    with path.open("rb") as stream:
        stream.seek(entry["offset"])
        data = stream.read(entry["length"])
    if len(data) != entry["length"]:
        raise ValueError("Payload changed or truncated")
    return data


def inspect_file(root, path):
    relative = path.relative_to(root).as_posix()
    kind, error = path.suffix.lower(), None
    entries = []
    if kind == ".spak":
        try:
            entries = list(qpack_entries(path))
            kind = "qpack"
        except (ValueError, OSError, UnicodeError) as failure:
            error = str(failure)
    return relative, path.stat().st_size, kind, error, entries


def build_index(root, destination, resume=False, workers=8):
    if destination.exists() and not resume:
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(destination)
    connection.executescript("CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, size INTEGER, kind TEXT, error TEXT); CREATE TABLE IF NOT EXISTS members(container TEXT, ordinal INTEGER, name TEXT, offset INTEGER, size INTEGER, PRIMARY KEY(container, ordinal));")
    known = {row[0] for row in connection.execute("SELECT path FROM files")}
    counts = {"files": 0, "qpack": 0, "members": 0, "invalid": 0}
    try:
        paths = (Path(directory) / name for directory, _, names in os.walk(root, followlinks=False) for name in names)
        pending = (path for path in paths if path.relative_to(root).as_posix() not in known)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for relative, size, kind, error, entries in pool.map(lambda path: inspect_file(root, path), pending, buffersize=workers * 4):
                connection.execute("INSERT INTO files VALUES (?, ?, ?, ?)", (relative, size, kind, error))
                connection.executemany("INSERT INTO members VALUES (?, ?, ?, ?, ?)", [(relative, item["index"], item["name"], item["offset"], item["length"]) for item in entries])
                counts["files"] += 1
                if counts["files"] % 5000 == 0:
                    connection.commit()
        connection.commit()
        counts["files"] = connection.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        counts["qpack"] = connection.execute("SELECT COUNT(*) FROM files WHERE kind = 'qpack'").fetchone()[0]
        counts["members"] = connection.execute("SELECT COUNT(*) FROM members").fetchone()[0]
        counts["invalid"] = connection.execute("SELECT COUNT(*) FROM files WHERE error IS NOT NULL").fetchone()[0]
    finally:
        connection.close()
    return counts


def main():
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    index_parser = subparsers.add_parser("index")
    index_parser.add_argument("root", type=Path)
    index_parser.add_argument("database", type=Path)
    index_parser.add_argument("--resume", action="store_true")
    index_parser.add_argument("--workers", type=int, default=8)
    extract_parser = subparsers.add_parser("extract")
    extract_parser.add_argument("container", type=Path)
    extract_parser.add_argument("ordinal", type=int)
    extract_parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "index":
        print(json.dumps(build_index(args.root.resolve(), args.database.resolve(), args.resume, args.workers)))
    else:
        entries = list(qpack_entries(args.container))
        if not 0 <= args.ordinal < len(entries):
            raise ValueError("Member ordinal out of range")
        payload = read_member(args.container, entries[args.ordinal])
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("xb") as stream:
            stream.write(payload)
        print(json.dumps({"member": entries[args.ordinal], "sha256": hashlib.sha256(payload).hexdigest()}))


if __name__ == "__main__":
    main()
