"""Lobby compartido del game server: quien esta conectado y chat entre jugadores.

Cada conexion registra su propia funcion de envio (con su propio estado RC4), asi que un mensaje
para otro jugador se cifra con la clave de ESA conexion. El cifrado y la escritura ocurren sin
pausas intermedias, por lo que dos tareas no pueden mezclar paquetes en el mismo socket.

Paquetes usados (ya verificados por el laboratorio con un jugador):
  CS 47 -> SC 48 chat: tipo, grupo, slot, nombre de 20 bytes, largo y texto (receptor 0x0040d222).
  SC 130 (0x82) ocupacion de canales: identificador y cantidad de usuarios (receptor 0x005e044a).
  CS 171 -> SC 172 lista de Comunidad > Canal (receptor 0x0044b77e): el cliente la pide cada 3 s
    mientras la pestaña esta abierta; cada respuesta es la lista entera.
  CS 131 -> SC 132 lista de Invitar de la sala de espera (receptor 0x004026e1).
"""
import asyncio
import struct
import time
from collections import deque
from dataclasses import dataclass, field

CHAT_MESSAGES = 5
CHAT_WINDOW_S = 5.0
CHAT_MUTE_S = 30.0
SEND_TIMEOUT_S = 2.0


CS_USERLIST_LISTEN, SC_USERLIST_ANSWER = 171, 172
CS_REQ_USERLIST, SC_SEND_USERLIST = 131, 132
# Ubicacion de 172: una sala (1..300) muestra su numero; 303 o mas, el lobby. 301 y 302 son las
# salas especiales del cliente y 0xFFFFFFFF hace que descarte la fila.
LOCATION_LOBBY = 0xFFFF
USERLIST_MAX = 255


@dataclass
class Player:
    """Lo que muestran las listas: cuenta, nombre (hasta 19 bytes), 0 chico / 1 chica, nivel y sala."""
    account: int
    name: bytes
    gender: int
    level: int
    room: int = 0
    playing: bool = False


def _row_name(name):
    return bytes(name).split(b"\0", 1)[0][:19]


def encode_channel_users(players):
    """SC_USERLIST_ANSWER (172): [1 reinicia la lista][cantidad] y 31 bytes por jugador.

    El cliente descarta las filas sin nombre o con nivel 0 y no quita repetidos: cada respuesta
    empieza con 1 y, si hay mas de 255 jugadores, los paquetes siguientes llevan 0 (se añaden).
    """
    rows = [p for p in players if _row_name(p.name) and p.level > 0]
    packets = []
    for start in range(0, max(len(rows), 1), USERLIST_MAX):
        chunk = rows[start:start + USERLIST_MAX]
        body = bytes((1 if start == 0 else 0, len(chunk)))
        body += b"".join(struct.pack("<I20sBBBI", p.account, _row_name(p.name), p.gender & 1, min(p.level, 255),
                                     int(p.playing), p.room if p.room else LOCATION_LOBBY) for p in chunk)
        packets.append(body)
    return packets


def encode_invite_users(players):
    """SC_SEND_USERLIST (132): [cantidad] y 26 bytes por jugador (cuenta, genero, nivel, nombre)."""
    rows = [p for p in players if _row_name(p.name) and p.level > 0][:USERLIST_MAX]
    return bytes((len(rows),)) + b"".join(struct.pack("<IBB20s", p.account, p.gender & 1, min(p.level, 255), _row_name(p.name)) for p in rows)


@dataclass
class Member:
    account: int
    send: object
    in_room: bool = False
    chat_times: deque = field(default_factory=deque)
    muted_until: float = 0.0


class Lobby:
    def __init__(self, event=None, clock=time.monotonic):
        self.members = {}
        self.event = event or (lambda *args, **kwargs: None)
        self.clock = clock

    def join(self, account, send):
        self.members[account] = Member(account, send)

    def leave(self, account, send=None):
        member = self.members.get(account)
        if member is not None and (send is None or member.send is send):
            del self.members[account]

    def set_in_room(self, account, value):
        member = self.members.get(account)
        if member is not None:
            member.in_room = value

    def online_count(self):
        return len(self.members)

    def in_lobby(self):
        return [m for m in self.members.values() if not m.in_room]

    def allow_chat(self, account):
        """Antispam: mas de CHAT_MESSAGES en CHAT_WINDOW_S silencia CHAT_MUTE_S segundos."""
        member = self.members.get(account)
        if member is None:
            return True
        now = self.clock()
        if member.muted_until > now:
            return False
        member.chat_times.append(now)
        while member.chat_times and member.chat_times[0] < now - CHAT_WINDOW_S:
            member.chat_times.popleft()
        if len(member.chat_times) > CHAT_MESSAGES:
            member.muted_until = now + CHAT_MUTE_S
            member.chat_times.clear()
            self.event("chat_muted", account_id=account, seconds=CHAT_MUTE_S)
            return False
        return True

    async def broadcast(self, sender, identifier, payload):
        """Envia a los demas jugadores del lobby (no en sala). Devuelve cuantos lo recibieron."""
        delivered = 0
        for member in list(self.in_lobby()):
            if member.account == sender:
                continue
            try:
                # Un cliente lento no puede bloquear el chat de los demas.
                await asyncio.wait_for(member.send(identifier, payload), SEND_TIMEOUT_S)
                delivered += 1
            except (ConnectionError, RuntimeError, OSError, asyncio.TimeoutError) as error:
                self.event("broadcast_failed", account_id=member.account, detail=type(error).__name__)
        return delivered
