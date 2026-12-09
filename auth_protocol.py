"""Lectura de credenciales de los paquetes de login y protecciones por conexion.

PENDIENTE DE CONFIRMAR CON CAPTURA: el formato exacto del cuerpo de login (paquetes 1, 601 y 603)
y de la entrada al game server (5) aun no se ha observado; el laboratorio original lo oculta del
registro y nunca lo leia. Mientras tanto se usa una lectura prudente: cadenas ASCII imprimibles
terminadas en NUL, en orden (usuario, contraseña). Con capture_login_layout=true y bind 127.0.0.1
se guarda la estructura (no el contenido) de esos paquetes en evidence/login-layout.ndjson para
fijar el formato definitivo con una cuenta de prueba.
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
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"time": time.time(), **layout_summary(identifier, body)}) + "\n")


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
