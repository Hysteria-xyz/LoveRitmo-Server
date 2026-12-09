"""Lectura de credenciales de los paquetes de login y protecciones por conexion.

CAPTURADO con el juego real (9-dic-2026): la copia de laboratorio usa el login directo (modo 4 de
NetComponent_LoginDirect, fijado por apply_lab_patch.py). No hay pantalla de login: al arrancar envia
el paquete 1 con 24 bytes = uint32 + ID de NetSetup.ini en 20 bytes terminados en NUL, y ninguna
contraseña. Por eso el servidor publico espera en ese ID un ticket de un solo uso que el lanzador
obtiene antes (con usuario y contraseña del servidor o con Cuenta Eñeños).

Otros formatos (paquetes 601 y 603, o cadenas usuario/contraseña) se siguen leyendo con la regla
prudente anterior. Con capture_login_layout=true y bind 127.0.0.1 se guarda la estructura (no el
contenido) de los paquetes de login en evidence/login-layout.ndjson.
"""
import json
import time
from collections import defaultdict, deque
from pathlib import Path

LOGIN_PACKETS = (1, 0x259, 0x25B)
GAME_LOGIN_PACKET = 5


def printable_fields(body, minimum=1, maximum=64):
    """Cadenas ASCII visibles seguidas de NUL, con su desplazamiento."""
    fields, start = [], None
    for index, value in enumerate(body):
        if 33 <= value <= 126:
            if start is None:
                start = index
            continue
        if start is not None and value == 0 and minimum <= index - start <= maximum:
            fields.append((start, body[start:index].decode("ascii")))
        start = None
    return fields


DIRECT_LOGIN_SIZE = 24
DIRECT_LOGIN_ID = slice(4, 24)


def parse_direct_login(body):
    """ID del login directo (paquete 1 de 24 bytes) o None si el cuerpo no tiene esa forma."""
    if len(body) != DIRECT_LOGIN_SIZE:
        return None
    raw = body[DIRECT_LOGIN_ID].split(b"\0", 1)[0]
    if not 1 <= len(raw) <= 19 or any(not 33 <= value <= 126 for value in raw):
        return None
    return raw.decode("ascii")


GAME_LOGIN_SIZE = 48


def is_game_login(body):
    """Paquete 5 del cliente real (48 bytes, capturado 9-dic-2026).

    No trae cuenta, usuario ni ticket: siete enteros que no cambian entre conexiones (el primero es el
    SN=1 de NetSetup.ini) y, en el byte 28, la IP local del PC como texto. La sesion solo puede
    reconocerse por la IP de la conexion. El cliente se reconecta al game server al cambiar de canal,
    asi que la misma sesion debe poder usarse varias veces.
    """
    return len(body) == GAME_LOGIN_SIZE


def extract_credentials(body):
    fields = printable_fields(body)
    if len(fields) < 2:
        return None
    return fields[0][1], fields[1][1]


def extract_username(body):
    fields = printable_fields(body)
    return fields[0][1] if fields else None


def layout_summary(identifier, body):
    """Forma del paquete sin su contenido: longitud y posicion/largo de cada cadena."""
    return {"identifier": identifier, "length": len(body),
            "strings": [{"offset": offset, "length": len(text)} for offset, text in printable_fields(body)],
            "nonzero_offsets": [index for index, value in enumerate(body) if value][:64]}


def record_layout(base, identifier, body):
    path = Path(base) / "evidence" / "login-layout.ndjson"
    path.parent.mkdir(parents=True, exist_ok=True)
    summary = layout_summary(identifier, body)
    if identifier == GAME_LOGIN_PACKET and len(body) == GAME_LOGIN_SIZE:
        # Cabecera numerica del paquete 5 (identificadores y fechas, sin texto) y solo la clase de
        # caracteres de su cadena de 14 bytes, para saber que campo identifica la sesion.
        summary["header_u32"] = [int.from_bytes(body[i:i + 4], "little") for i in range(0, 28, 4)]
        text = body[28:48].split(bytes(1), 1)[0]
        summary["text_classes"] = "".join("9" if 48 <= c <= 57 else "a" if chr(c).isalpha() else chr(c) if chr(c) in ".-_:" else "?" for c in text)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"time": time.time(), **summary}) + "\n")


class ConnectionGuard:
    """Limites en memoria por IP: conexiones simultaneas y total del servidor."""

    def __init__(self, max_connections, max_per_ip):
        self.max_connections = max_connections
        self.max_per_ip = max_per_ip
        self.by_ip = defaultdict(int)
        self.total = 0

    def admit(self, ip):
        if self.total >= self.max_connections or self.by_ip[ip] >= self.max_per_ip:
            return False
        self.total += 1
        self.by_ip[ip] += 1
        return True

    def release(self, ip):
        self.total -= 1
        self.by_ip[ip] -= 1
        if self.by_ip[ip] <= 0:
            del self.by_ip[ip]


class PacketRate:
    """Ventana deslizante de un segundo; True si la conexion supera el limite."""

    def __init__(self, limit, clock=time.monotonic):
        self.limit = limit
        self.clock = clock
        self.times = deque()

    def exceeded(self):
        now = self.clock()
        self.times.append(now)
        while self.times and self.times[0] < now - 1:
            self.times.popleft()
        return len(self.times) > self.limit
