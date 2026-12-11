"""Consola en vivo de LoveRitmoLab.

Sigue evidence/runtime-server.ndjson mientras juegas: muestra cada solicitud del cliente y cada
respuesta del servidor, marca lo que no tiene respuesta y guarda la sesion en
evidence/consola-sesion.txt, que es el archivo que se sube al chat.

Teclas (Windows): R muestra el resumen de lo pendiente, Q termina.
"""
if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))
import argparse
import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

from herramientas.make_report import last_run, stamp

HERE = Path(__file__).resolve().parents[1]
NOISE = {901, 902}
ARROWS = {"received": "<-", "sent": "->", "unimplemented": "!!"}
DIRECTIONS = {"received": "[CS]", "sent": "[SC]", "unimplemented": "[CS]"}
HIDDEN_FIELDS = {"time", "event", "connection_id", "peer_port", "traceback"}
WARNING_WORDS = ("error", "unavailable", "rejected", "unimplemented")
CONSOLE_BODY_BYTES = 48
FILE_BODY_BYTES = 1024
REPLAY_LIMIT = 16 * 1024 * 1024
COLORS = {"recv": "\033[36m", "sent": "\033[32m", "warn": "\033[1;31m", "info": "\033[90m", "head": "\033[1;33m"}
RESET = "\033[0m"


def body_text(event, limit):
    if event.get("body_redacted"):
        return "[cuerpo oculto]"
    digits = event.get("body_hex")
    if digits is None:
        return ""
    if digits == "":
        return "(vacio)"
    marker = "+" if event.get("body_truncated") else ""
    if len(digits) > limit * 2:
        return f"{digits[:limit * 2]}... ({len(digits) // 2} B{marker})"
    return digits + (f" ({len(digits) // 2} B{marker})" if marker else "")


def format_event(event, limit=CONSOLE_BODY_BYTES):
    """Devuelve (texto, estilo) para un evento del registro."""
    kind = event.get("event", "?")
    when = stamp(event.get("time"))
    if kind in ARROWS:
        identifier = event.get("identifier", "?")
        code = f"{identifier:>5} (0x{identifier:04X})" if isinstance(identifier, int) else f"{str(identifier):>5}"
        head = f"{when} {ARROWS[kind]} {DIRECTIONS[kind]} {code} {event.get('name') or '?'}"
        if event.get("payload_bytes") is not None:
            head += f" ({event['payload_bytes']} B)"
        if kind == "unimplemented":
            head += "  SIN RESPUESTA"
        body = body_text(event, limit)
        style = "warn" if kind == "unimplemented" else ("recv" if kind == "received" else "sent")
        return head + (f"  {body}" if body else ""), style
    if kind == "connection":
        return f"{when} -- conexion nueva (puerto {event.get('server_port')})", "info"
    if kind == "disconnected":
        return f"{when} -- cliente desconectado ({event.get('reason')}; ultimo recibido {event.get('last_received')}, ultimo enviado {event.get('last_sent')})", "warn"
    details = " ".join(f"{key}={str(value)[:120]}" for key, value in event.items() if key not in HIDDEN_FIELDS)
    style = "warn" if any(word in kind for word in WARNING_WORDS) else "info"
    return f"{when} ** {kind}" + (f" {details}" if details else ""), style


class Session:
    """Acumula lo pendiente de la ejecucion actual del servidor y escribe la sesion."""

    def __init__(self, out=None, show_noise=False, color=False, limit=CONSOLE_BODY_BYTES, echo=print):
        self.out = out
        self.show_noise = show_noise
        self.color = color
        self.limit = limit
        self.echo = echo
        self.starting = False
        self.reset()

    def reset(self):
        self.build = None
        self.log_bodies = None
        self.pending = {}
        self.notices = {}
        self.received = self.sent = 0
        self.last_packet = None

    def write(self, text):
        if self.out:
            self.out.write(text + "\n")
            self.out.flush()

    def show(self, text, style="info"):
        self.write(text)
        self.echo(f"{COLORS[style]}{text}{RESET}" if self.color else text)

    def handle(self, event):
        kind = event.get("event")
        identifier = event.get("identifier")
        if kind == "listening":
            if not self.starting:
                self.reset()
                self.starting = True
            if event.get("build") and self.build is None:
                self.build = event["build"]
                self.log_bodies = event.get("log_bodies")
                self.show(f"{stamp(event.get('time'))} == servidor {self.build} iniciado (cuerpos completos: {'si' if self.log_bodies else 'NO'})", "head")
                if not self.log_bodies:
                    self.show("   Solo se ven los cuerpos de sala y musica. Para ver todos, inicia el servidor con LOVERITMO_LOG_BODIES=1.", "info")
            return
        self.starting = False
        if identifier in NOISE and kind in ARROWS and not self.show_noise:
            return
        if kind == "received":
            self.received += 1
        elif kind == "sent":
            self.sent += 1
        if kind in ("received", "sent") and identifier is not None:
            self.last_packet = f"{kind} {identifier} {event.get('name') or '?'}"
        text, style = format_event(event, self.limit)
        if kind == "unimplemented":
            entry = self.pending.setdefault(identifier, {"name": event.get("name") or "?", "count": 0, "size": event.get("payload_bytes"), "bodies": []})
            entry["count"] += 1
            body = body_text(event, FILE_BODY_BYTES)
            if body and body not in entry["bodies"] and len(entry["bodies"]) < 3:
                entry["bodies"].append(body)
        elif style == "warn" and kind not in ("disconnected",):
            label = f"{kind} " + " ".join(f"{key}={str(value)[:80]}" for key, value in event.items() if key not in HIDDEN_FIELDS)
            self.notices[label.strip()] = self.notices.get(label.strip(), 0) + 1
        if kind == "protocol_error" and event.get("traceback"):
            self.write(event["traceback"].rstrip())
        # En el archivo van los cuerpos largos; en pantalla, recortados.
        if kind in ARROWS:
            file_text = format_event(event, FILE_BODY_BYTES)[0]
            self.write(file_text)
            self.echo(f"{COLORS[style]}{text}{RESET}" if self.color else text)
        else:
            self.show(text, style)

    def summary(self):
        lines = ["", "RESUMEN" + (f" (servidor {self.build})" if self.build else ""), f"  paquetes recibidos: {self.received}, enviados: {self.sent}"]
        if self.last_packet:
            lines.append(f"  ultimo paquete: {self.last_packet}")
        if self.pending:
            lines.append("SOLICITUDES SIN RESPUESTA (lo que hay que implementar):")
            for identifier, entry in self.pending.items():
                size = f", {entry['size']} B" if entry["size"] is not None else ""
                lines.append(f"  {identifier} {entry['name']}: {entry['count']} vez(es){size}")
                for body in entry["bodies"]:
                    lines.append(f"      cuerpo (hex): {body}")
        else:
            lines.append("SOLICITUDES SIN RESPUESTA: ninguna")
        if self.notices:
            lines.append("AVISOS DEL SERVIDOR:")
            for label, count in self.notices.items():
                lines.append(f"  {label}" + (f"  (x{count})" if count > 1 else ""))
        return "\n".join(lines)

    def show_summary(self):
        for line in self.summary().split("\n"):
            self.write(line)
            self.echo(f"{COLORS['head']}{line}{RESET}" if self.color and line and not line.startswith(" ") else line)


class LogTail:
    """Lee las lineas nuevas de un archivo ndjson sin perder lineas a medias."""

    def __init__(self, path):
        self.path = Path(path)
        self.offset = 0
        self.partial = b""

    def read_new(self):
        try:
            size = self.path.stat().st_size
        except OSError:
            return []
        if size < self.offset:
            self.offset, self.partial = 0, b""
        if size == self.offset:
            return []
        with self.path.open("rb") as stream:
            skip_first = False
            if self.offset == 0 and size > REPLAY_LIMIT:
                self.offset, skip_first = size - REPLAY_LIMIT, True
            stream.seek(self.offset)
            data = stream.read()
        self.offset += len(data)
        lines = (self.partial + data).split(b"\n")
        self.partial = lines.pop()
        if skip_first and lines:
            lines.pop(0)
        events = []
        for raw in lines:
            try:
                events.append(json.loads(raw.decode("utf-8", errors="replace")))
            except ValueError:
                continue
        return events

    def skip_existing(self):
        try:
            self.offset = self.path.stat().st_size
        except OSError:
            self.offset = 0
        self.partial = b""


def enable_ansi():
    if os.name != "nt":
        return sys.stdout is not None and sys.stdout.isatty()
    try:
        import ctypes

        kernel = ctypes.windll.kernel32
        handle = kernel.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


def disable_quick_edit():
    """Evita que un clic en la ventana CMD de Windows congele stdout por Edicion rapida."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        kernel = ctypes.windll.kernel32
        handle = kernel.GetStdHandle(-10)
        mode = ctypes.c_uint32()
        if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel.SetConsoleMode(handle, (mode.value | 0x0080) & ~0x0040))
    except Exception:
        return False


def configure_console_streams():
    """Activa UTF-8, colores ANSI y evita bloqueos de consola cuando stdout/stderr estan disponibles."""
    for stream in (sys.stdout, sys.stderr):
        if stream is None:
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    disable_quick_edit()
    return enable_ansi()


class OpcodeConsoleLogger:
    """Registra en tiempo real en la consola cada opcode de la sesion sin bloquear la interfaz."""

    def __init__(self, log_path=None, color=None, limit=CONSOLE_BODY_BYTES, echo=None):
        self.log_path = Path(log_path) if log_path else None
        ansi_ok = configure_console_streams()
        self.color = ansi_ok if color is None else bool(color)
        self.limit = limit
        self.echo = echo
        self._stream = None
        self._queue = queue.Queue() if echo is None else None
        self._worker = None
        if self._queue is not None:
            self._worker = threading.Thread(target=self._writer_loop, name="opcode-console-writer", daemon=True)
            self._worker.start()
        self.session = Session(out=None, show_noise=False, color=self.color, limit=limit, echo=self._emit_console)

    def _ensure_stream(self):
        if self.log_path is None or self._stream is not None:
            return
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._stream = self.log_path.open("a", encoding="utf-8")
            self.session.out = self._stream
        except OSError:
            self._stream = None
            self.session.out = None

    def _writer_loop(self):
        while True:
            text = self._queue.get()
            if text is None:
                return
            if sys.stdout is None:
                continue
            try:
                print(text, flush=True)
            except (OSError, ValueError):
                pass

    def _emit_console(self, text):
        if self.echo is not None:
            self.echo(text)
            return
        if self._queue is not None:
            self._queue.put(text)

    def banner(self, source_path):
        self._ensure_stream()
        self.session.show(f"=== LoveRitmoLab · Consola de opcodes en tiempo real ({time.strftime('%Y-%m-%d %H:%M:%S')}) ===", "head")
        self.session.show(f"Escuchando: {source_path}", "info")
        if self.log_path:
            self.session.show(f"Registro en disco: {self.log_path}", "info")

    def notice(self, message, style="info"):
        self._ensure_stream()
        self.session.show(message, style)

    def log_event(self, event, show_noise=False):
        self._ensure_stream()
        self.session.show_noise = bool(show_noise)
        self.session.handle(event)

    def summary_lines(self):
        return [line for line in self.session.summary().splitlines() if line]

    def show_summary(self):
        self._ensure_stream()
        self.session.show_summary()

    def close(self):
        if self._queue is not None:
            self._queue.put(None)
            if self._worker is not None and self._worker.is_alive():
                self._worker.join(timeout=0.3)
            self._worker = None
        if self._stream is not None:
            try:
                self._stream.flush()
                self._stream.close()
            except OSError:
                pass
            self._stream = None
            self.session.out = None


def key_reader():
    if os.name != "nt":
        return lambda: None
    import msvcrt

    return lambda: msvcrt.getwch().lower() if msvcrt.kbhit() else None


def follow(tail, session, read_key=lambda: None, poll=0.2, sleep=time.sleep, stop=lambda: False):
    """Muestra los eventos nuevos hasta que se pulse Q o stop() devuelva True."""
    while not stop():
        for event in tail.read_new():
            session.handle(event)
        key = read_key()
        if key == "r":
            session.show_summary()
        elif key == "q":
            return
        sleep(poll)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--log", type=Path, default=HERE / "evidence" / "runtime-server.ndjson")
    parser.add_argument("--out", type=Path, default=HERE / "evidence" / "consola-sesion.txt")
    parser.add_argument("--todo", action="store_true", help="incluye los keepalive (901/902), que normalmente se ocultan")
    parser.add_argument("--bytes", type=int, default=CONSOLE_BODY_BYTES, help="bytes de cada cuerpo que se muestran en pantalla (el archivo guarda mas)")
    parser.add_argument("--solo-nuevo", action="store_true", help="no repite lo ya registrado de la ejecucion actual del servidor")
    parser.add_argument("--sin-color", action="store_true")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as out:
        session = Session(out, show_noise=args.todo, color=not args.sin_color and enable_ansi(), limit=args.bytes)
        session.show(f"LoveRitmoLab consola en vivo - {time.strftime('%Y-%m-%d %H:%M:%S')}", "head")
        session.show(f"Siguiendo {args.log}", "info")
        session.show("R = resumen de lo pendiente   Q = salir   (la sesion se guarda en " + str(args.out.name) + ")", "info")
        if not args.log.exists():
            session.show("Esperando a que el servidor cree el registro...", "info")
        tail = LogTail(args.log)
        if args.solo_nuevo:
            tail.skip_existing()
        else:
            for event in last_run(tail.read_new()):
                session.handle(event)
        try:
            follow(tail, session, key_reader())
        except KeyboardInterrupt:
            pass
        session.show_summary()
        session.show(f"Sesion guardada en {args.out}. Sube ese archivo al chat.", "head")
    return 0


if __name__ == "__main__":
    sys.exit(main())
