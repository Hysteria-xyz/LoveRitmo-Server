"""Servidor HTTP local para los .snb de musica de fondo (MediaPath\\Sound\\BKG).

El cliente (0x819388) lee primero MediaPath\\Sound\\BKG\\<nombre>.snb y comprueba su MD5 contra
PARAM\\SoundHashTable.slk. Si el archivo falta o no coincide, pide
"<host de SC_BKG_SERVERLIST>/BKG/<nombre>.snb". Este servidor responde a esa ruta solo en
127.0.0.1 y solo con archivos .snb de una carpeta fija; no sirve ninguna otra ruta.
"""
if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[2]))
import asyncio
import re
from pathlib import Path

NAME = re.compile(r"[A-Za-z0-9_]{1,64}\.snb")
MAX_HEADER = 8192


class BkgHttpServer:
    def __init__(self, media_root, event=None):
        self.directory = (Path(media_root) / "Sound" / "BKG").resolve()
        self.event = event or (lambda *a, **k: None)

    def resolve(self, target):
        match = re.fullmatch(r"/BKG/(" + NAME.pattern + ")", target.split("?", 1)[0])
        if not match:
            return None
        wanted = match.group(1).casefold()
        if not self.directory.is_dir():
            return None
        for candidate in self.directory.iterdir():
            if candidate.name.casefold() == wanted and candidate.is_file() and candidate.resolve().parent == self.directory:
                return candidate
        return None

    async def handle(self, reader, writer):
        try:
            peer = writer.get_extra_info("peername")
            if not peer or peer[0] != "127.0.0.1":
                return
            header = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 15)
            if len(header) > MAX_HEADER:
                return
            lines = header.decode("latin-1").split("\r\n")
            parts = lines[0].split(" ")
            if len(parts) != 3 or parts[0] not in ("GET", "HEAD"):
                writer.write(b"HTTP/1.1 405 Method Not Allowed\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            method, target = parts[0], parts[1]
            path = self.resolve(target)
            if path is None:
                self.event("bkg_http", target=target[:120], status=404)
                writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            size = path.stat().st_size
            start, end, status = 0, size - 1, 200
            range_header = next((line.split(":", 1)[1].strip() for line in lines[1:] if line.lower().startswith("range:")), None)
            if range_header:
                found = re.fullmatch(r"bytes=(\d+)-(\d*)", range_header)
                if found and int(found.group(1)) < size:
                    start = int(found.group(1))
                    end = min(int(found.group(2)), size - 1) if found.group(2) else size - 1
                    status = 206
            length = end - start + 1
            head = f"HTTP/1.1 {status} {'OK' if status == 200 else 'Partial Content'}\r\nContent-Type: application/octet-stream\r\nContent-Length: {length}\r\nAccept-Ranges: bytes\r\nConnection: close\r\n"
            if status == 206:
                head += f"Content-Range: bytes {start}-{end}/{size}\r\n"
            writer.write((head + "\r\n").encode("latin-1"))
            self.event("bkg_http", target=target[:120], status=status, bytes=length, method=method)
            if method == "GET":
                with path.open("rb") as stream:
                    stream.seek(start)
                    remaining = length
                    while remaining:
                        chunk = stream.read(min(65536, remaining))
                        if not chunk:
                            break
                        writer.write(chunk)
                        remaining -= len(chunk)
                        await writer.drain()
            await writer.drain()
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ConnectionError, OSError):
            pass
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, OSError):
                pass


def main():
    """Servidor local de musica para el modo cliente: solo 127.0.0.1, nunca accesible desde fuera."""
    import argparse
    import json
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", type=Path, default=Path(__file__).resolve().parents[2] / "data" / "music-catalog.json")
    parser.add_argument("--port", type=int, default=16180)
    args = parser.parse_args()
    media_root = json.loads(args.catalog.read_text(encoding="utf-8-sig"))["media_root"]
    server = BkgHttpServer(media_root, lambda kind, **fields: print(json.dumps({"event": kind, **fields}), flush=True))

    async def serve():
        listener = await asyncio.start_server(server.handle, "127.0.0.1", args.port)
        print(json.dumps({"event": "listening", "address": "127.0.0.1", "port": args.port, "scope": "bkg-http-local"}), flush=True)
        async with listener:
            await listener.serve_forever()

    asyncio.run(serve())


if __name__ == "__main__":
    main()
