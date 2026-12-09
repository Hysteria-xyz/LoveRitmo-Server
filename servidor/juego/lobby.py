"""Lobby compartido del game server: quien esta conectado y chat entre jugadores.

Cada conexion registra su propia funcion de envio (con su propio estado RC4), asi que un mensaje
para otro jugador se cifra con la clave de ESA conexion. El cifrado y la escritura ocurren sin
pausas intermedias, por lo que dos tareas no pueden mezclar paquetes en el mismo socket.

Paquetes usados (ya verificados por el laboratorio con un jugador):
  CS 47 -> SC 48 chat: tipo, grupo, slot, nombre de 20 bytes, largo y texto (receptor 0x0040d222).
  SC 130 (0x82) ocupacion de canales: identificador y cantidad de usuarios (receptor 0x005e044a).
Todavia sin identificar: la lista de jugadores del lobby y la lista de salas; se capturaran con el
juego instalado (aparecen como "unimplemented" en el registro del servidor).
"""
import asyncio
import time
from collections import deque
from dataclasses import dataclass, field

CHAT_MESSAGES = 5
CHAT_WINDOW_S = 5.0
CHAT_MUTE_S = 30.0
SEND_TIMEOUT_S = 2.0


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
