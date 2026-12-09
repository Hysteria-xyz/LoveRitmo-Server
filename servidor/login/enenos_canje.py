"""Puerta de tickets del servidor publico (HTTP minimo, solo biblioteca estandar).

La copia de laboratorio entra con el login directo: solo envia el ID de NetSetup.ini, sin contraseña.
El lanzador consigue antes un ticket de un solo uso (atado a su IP, valido ticket_ttl_s segundos)
y lo escribe como ID. Nunca se registran contraseñas, pases ni tickets.

    GET  /info    {"auth": "local"|"enenos", "juego": "loveritmo", "portero": "https://.../cuentas"}
    POST /entrar  {"usuario": "...", "clave": "..."}       (auth "local": cuentas de accounts.py)
    POST /canje   {"pase": "<JWT del portero de Eñeños>"}  (auth "enenos")
    200 {"usuario": "...", "ticket": "K7QX3MPA9D", "vence": <epoch>, "servidor": "<IP>", "puerto": 16101}
"""
import asyncio
import json
import time
from collections import defaultdict, deque

from servidor.login.enenos_pass import PassRejected, check_pass, load_jwks

MAX_HEADER = 8192
MAX_BODY = 4096
READ_TIMEOUT_S = 10
REQUESTS_PER_MINUTE = 10
REASONS = {200: "OK", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
           405: "Method Not Allowed", 413: "Payload Too Large", 429: "Too Many Requests", 503: "Service Unavailable"}


def load_keys(path):
    return load_jwks(json.loads(path.read_text(encoding="utf-8-sig")))


class CanjeServer:
    def __init__(self, config, accounts, keys, event, clock=time.time):
        self.config = config
        self.accounts = accounts
        self.keys = keys
        self.event = event
        self.clock = clock
        self.recent = defaultdict(deque)

    def limited(self, ip):
        now = self.clock()
        times = self.recent[ip]
        while times and times[0] < now - 60:
            times.popleft()
        if len(self.recent) > 10000:
            # Limpieza de IPs sin peticiones recientes para que el diccionario no crezca sin fin.
            for key in [k for k, v in self.recent.items() if not v]:
                del self.recent[key]
        times.append(now)
        return len(times) > REQUESTS_PER_MINUTE

    async def handle(self, reader, writer):
        peer = writer.get_extra_info("peername")
        ip = peer[0] if peer else ""
        status, payload = 400, {"error": "peticion_invalida"}
        try:
            status, payload = await asyncio.wait_for(self._request(reader, ip), READ_TIMEOUT_S)
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError, UnicodeDecodeError, ValueError):
            pass
        body = json.dumps(payload).encode("utf-8")
        head = (f"HTTP/1.1 {status} {REASONS.get(status, 'Error')}\r\nContent-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n")
        try:
            writer.write(head.encode("ascii") + body)
            await writer.drain()
        except ConnectionError:
            pass
        finally:
            writer.close()

    async def _request(self, reader, ip):
        head = await reader.readuntil(b"\r\n\r\n")
        if len(head) > MAX_HEADER:
            return 413, {"error": "cabecera_grande"}
        lines = head.decode("latin-1").split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) != 3:
            return 400, {"error": "peticion_invalida"}
        method, path, _version = parts
        route = path.split("?", 1)[0]
        enenos = self.config["auth"] == "enenos"
        if route == "/info" and method == "GET":
            return 200, {"auth": self.config["auth"], "juego": self.config["enenos_game"],
                         "portero": self.config["enenos_portero_url"] if enenos else ""}
        if route not in (("/canje", "/loveritmo/canje") if enenos else ("/entrar",)):
            return 404, {"error": "ruta"}
        if method != "POST":
            return 405, {"error": "metodo"}
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                name, value = line.split(":", 1)
                headers[name.strip().lower()] = value.strip()
        if self.accounts.ip_banned(ip):
            return 403, {"error": "ip_bloqueada"}
        if self.limited(ip):
            self.event("canje_rejected", ip=ip, reason="demasiadas_peticiones")
            return 429, {"error": "demasiadas_peticiones"}
        length = int(headers.get("content-length", "-1"))
        if not 0 < length <= MAX_BODY:
            return 413 if length > MAX_BODY else 400, {"error": "cuerpo"}
        data = json.loads(await reader.readexactly(length))
        if not isinstance(data, dict):
            return 400, {"error": "cuerpo"}
        if not enenos:
            return await self._password(data, ip)
        token = data.get("pase")
        try:
            claims = check_pass(token, self.keys, self.config["enenos_issuer"], self.config["enenos_game"], now=self.clock())
        except PassRejected as error:
            self.event("canje_rejected", ip=ip, reason=f"pase_{error}")
            return 401, {"error": "pase_invalido"}
        try:
            username, ticket, expires = await asyncio.to_thread(
                self.accounts.redeem_pass, claims, ip, self.config["ticket_ttl_s"], self.config["ticket_length"])
        except ValueError as error:
            self.event("canje_rejected", ip=ip, reason=str(error), enenos_id=claims["sub"])
            return 403, {"error": str(error)}
        self.event("canje_accepted", ip=ip, enenos_id=claims["sub"], username=username)
        return 200, self._answer(username, ticket, expires)

    def _answer(self, username, ticket, expires):
        return {"usuario": username, "ticket": ticket, "vence": int(expires),
                "servidor": self.config["public_address"], "puerto": self.config["login_port"]}

    async def _password(self, data, ip):
        username, password = data.get("usuario"), data.get("clave")
        if not isinstance(username, str) or not isinstance(password, str):
            return 400, {"error": "cuerpo"}
        # scrypt tarda: en otro hilo para no frenar al resto del servidor.
        ticket, detail = await asyncio.to_thread(self.accounts.password_ticket, username, password, ip, self.config,
                                                 self.config["ticket_ttl_s"], self.config["ticket_length"])
        if ticket is None:
            # El mismo mensaje para usuario inexistente y clave incorrecta.
            self.event("ticket_rejected", ip=ip, reason=detail, username=username[:16])
            status = 403 if detail in ("cuenta_suspendida", "ip_bloqueada") else 429 if detail == "demasiados_intentos" else 401
            return status, {"error": detail if status != 401 else "credenciales_incorrectas"}
        self.event("ticket_issued", ip=ip, username=username)
        return 200, self._answer(username, ticket, detail)
