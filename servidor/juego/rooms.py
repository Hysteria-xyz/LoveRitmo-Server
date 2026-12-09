"""Salas multijugador del game server.

Cada sala envuelve un RoomSession (reglas de juego recuperadas del cliente) y reparte sus
respuestas entre los jugadores sentados: al que envio la peticion, a todos o a los demas.
Cada asiento guarda la funcion de envio de SU conexion (con su propio cifrado RC4).

Paquetes pendientes de identificar con el juego instalado (ver SERVIDOR.md). Mientras sean None,
la logica existe y esta probada, pero el cliente no puede pedirla:
  CS_REQ_ROOMLIST / SC_SEND_ROOMLIST   lista de salas del lobby
  CS_JOIN_ROOM / SC_JOIN_ROOM_RESULT    entrar en una sala existente
  SC_BROADCAST_LEAVE_ROOM               avisar a los demas de que alguien salio
"""
import asyncio
from dataclasses import dataclass

from servidor.comun.protocol import CREATE_ROOM_PASSWORD_SIZE, encode_room_info, encode_room_master, encode_room_player
from servidor.juego.room_runtime import encode_chat

CS_REQ_ROOMLIST = None
SC_SEND_ROOMLIST = None
CS_JOIN_ROOM = None
SC_JOIN_ROOM_RESULT = None
SC_BROADCAST_LEAVE_ROOM = None

MAX_ROOMS = 999
SEND_TIMEOUT_S = 2.0
FINISH_GRACE_S = 15.0
# Las partidas mas cortas no dan experiencia de pareja ni puntos de amigo secreto: empezar y
# terminar al instante no puede servir para acumularlos.
MIN_REWARD_S = 30.0
# Quien toco una nota en este tiempo sigue jugando: no se le reinicia la partida.
PLAYING_IDLE_S = 30.0
BOT_TICK_S = 0.05

# Respuestas que ven todos los jugadores de la sala (incluido quien hizo la peticion).
TO_ALL = {40, 42, 47, 49, 56, 68, 111}
# Juicios: la respuesta lleva el slot del jugador; los demas la reciben igual para ver su puntuacion.
SCORES = {72, 74, 134, 179, 186}
# Solo el dueño de la sala puede empezar la partida o cambiar cancion y modo.
MASTER_ONLY = {42, 68}


def decode_join_request(body):
    """PROVISIONAL hasta capturar CS_JOIN_ROOM: uint16 de sala y contraseña de 8 bytes.

    Es el mismo tamaño de contraseña que CS_CREATE_ROOM y el mismo uint16 que SC_CREATE_ROOM.
    Si la captura muestra otro orden, solo hay que cambiar esta funcion.
    """
    if len(body) != 2 + CREATE_ROOM_PASSWORD_SIZE:
        raise ValueError("Peticion de entrada a sala con longitud inesperada")
    return int.from_bytes(body[:2], "little"), body[2:]


def encode_join_result(ok, room_id=0):
    """PROVISIONAL: resultado y uint16 de sala, como SC_CREATE_ROOM."""
    return bytes((1 if ok else 0,)) + room_id.to_bytes(2, "little")


class JoinRefused(Exception):
    """Motivo legible para el registro; el codigo que espera el cliente esta pendiente."""


@dataclass
class Seat:
    account: int
    slot: int
    send: object
    name: bytes
    appearance: list
    level: int
    experience: int


class Room:
    def __init__(self, room_id, session, owner, event=None):
        self.id = room_id
        self.session = session
        owner.slot = 0
        self.seats = {0: owner}
        self.master = 0
        self.finished = set()
        self.finish_task = None
        # Ultimo juicio de cada jugador: los resultados esperan a quien sigue jugando.
        self.activity = {}
        self.event = event or (lambda *args, **kwargs: None)
        # Corrutina opcional on_results(room) tras enviar los resultados (amigo secreto).
        self.on_results = None
        self.bot_task = asyncio.create_task(self._run_bots()) if session.bots else None

    # --- consulta -------------------------------------------------------------------------------
    def seat_of(self, account):
        return next((seat for seat in self.seats.values() if seat.account == account), None)

    def master_seat(self):
        return self.seats[self.master]

    def has_password(self):
        return any(self.session.password)

    def summary(self):
        return {"id": self.id, "name": self.session.room_name, "mode": self.session.room_mode,
                "players": len(self.seats), "bots": self.session.bot_count, "capacity": self.session.CAPACITY,
                "password": self.has_password(), "started": self.session.started,
                "master": self.master_seat().account, "song": self.session.song_id}

    # --- paquetes -------------------------------------------------------------------------------
    def info_packet(self):
        return 39, encode_room_info(self.master_seat().account, self.session.room_name, self.session.room_mode,
                                    self.session.password, self.session.theme_id)

    def master_packet(self):
        return 86, encode_room_master(self.master, 0, self.master_seat().account)

    @staticmethod
    def player_packets(seat):
        return [(34, encode_room_player(seat.account, seat.name, seat.appearance, slot=seat.slot, level=seat.level, experience=seat.experience)),
                (41, bytes((1, seat.slot)) + seat.account.to_bytes(4, "little"))]

    async def deliver(self, seats, packets):
        for seat in list(seats):
            for identifier, payload in packets:
                try:
                    # Un jugador lento o desconectado no detiene la sala de los demas.
                    await asyncio.wait_for(seat.send(identifier, payload), SEND_TIMEOUT_S)
                except (ConnectionError, RuntimeError, OSError, asyncio.TimeoutError) as error:
                    self.event("room_delivery_failed", room_id=self.id, account_id=seat.account, detail=type(error).__name__)
                    break

    def others(self, seat):
        return [s for s in self.seats.values() if s is not seat]

    # --- entrar y salir ---------------------------------------------------------------------------
    def join(self, seat, password=bytes(CREATE_ROOM_PASSWORD_SIZE)):
        """Sienta a un jugador. Devuelve (paquetes para el, paquetes para los demas)."""
        if self.seat_of(seat.account) is not None:
            raise JoinRefused("ya_esta_en_la_sala")
        if self.has_password() and bytes(password) != bytes(self.session.password):
            raise JoinRefused("contrasena_incorrecta")
        if self.session.started:
            raise JoinRefused("partida_en_curso")
        slot = self.session.free_slot()
        if slot is None:
            raise JoinRefused("sala_llena")
        self.session.add_human(slot, seat.account, seat.name, seat.level, seat.experience)
        seat.slot = slot
        self.seats[slot] = seat
        newcomer = [self.info_packet()]
        for other in sorted(self.seats.values(), key=lambda s: s.slot):
            newcomer.extend(self.player_packets(other))
        newcomer.extend(self.session.bot_join_packets(None))
        newcomer.append(self.master_packet())
        if self.session.info() is not None:
            # Dos sincronizaciones, como al crear la sala (cancion actual y anterior).
            newcomer.extend([(69, self.session.info())] * 2)
        newcomer.extend((112, bytes((s, team))) for s, team in sorted(self.session.teams.items()) if team)
        announcement = self.player_packets(seat)
        if self.session.teams.get(slot):
            announcement.append((112, bytes((slot, self.session.teams[slot]))))
        return newcomer, announcement

    def leave(self, account):
        """Quita al jugador. Devuelve los paquetes para los que quedan (vacio si la sala queda vacia)."""
        seat = self.seat_of(account)
        if seat is None:
            return []
        del self.seats[seat.slot]
        self.session.remove_human(seat.slot)
        self.finished.discard(seat.slot)
        self.activity.pop(seat.slot, None)
        if not self.seats:
            self.close()
            return []
        packets = []
        if SC_BROADCAST_LEAVE_ROOM is not None:
            packets.append((SC_BROADCAST_LEAVE_ROOM, bytes((seat.slot,)) + account.to_bytes(4, "little")))
        else:
            self.event("room_leave_broadcast_pending", room_id=self.id, slot=seat.slot)
        if seat.slot == self.master:
            self.master = min(self.seats)
            packets.append(self.master_packet())
            self.event("room_master_changed", room_id=self.id, account_id=self.master_seat().account)
        if self.session.started and self.finished and set(self.seats) <= self.finished:
            # Quien salio era el ultimo que faltaba por terminar la cancion.
            self.finish_task = asyncio.create_task(self.publish_results())
        return packets

    def close(self):
        for task in (self.bot_task, self.finish_task):
            if task is not None and task is not asyncio.current_task():
                task.cancel()

    # --- peticiones durante la sala -----------------------------------------------------------
    async def handle(self, seat, identifier, body):
        """Procesa una peticion de un jugador sentado. Devuelve False si se rechazo."""
        if identifier in MASTER_ONLY and seat.slot != self.master:
            self.event("room_request_rejected", room_id=self.id, identifier=identifier, detail="solo_el_dueño")
            if identifier == 68 and self.session.info() is not None:
                await self.deliver([seat], [(69, self.session.info())])
            return False
        if identifier in (42, 68) and self.session.started:
            # Empezar o cambiar de cancion a mitad de partida le borraria la puntuacion a quien sigue
            # jugando. Si nadie mas toca notas, la partida quedo abandonada y se puede seguir.
            now = asyncio.get_running_loop().time()
            if any(now - moment < PLAYING_IDLE_S for slot, moment in self.activity.items() if slot != seat.slot):
                raise ValueError("Partida en curso: otros jugadores siguen jugando")
            self.event("room_game_abandoned", room_id=self.id)
            self.session.abandon()
            self.finished.clear()
            self.activity.clear()
            self.cancel_finish_timer()
        if identifier == 80 and not body:
            await self.finish_request(seat)
            return True
        if identifier == 47:
            await self.deliver(self.seats.values(), [(48, encode_chat(body, seat.name))])
            return True
        if identifier == 38 and body != b"\x01":
            if seat.slot != self.master:
                await self.deliver([seat], [self.info_packet()])
                return False
            self.session.update_room(body)
            await self.deliver(self.seats.values(), [self.info_packet()])
            return True
        if identifier == 38:
            await self.deliver([seat], [self.info_packet()])
            return True
        replies = self.session.handle(identifier, body, seat.slot)
        if replies is None:
            return False
        if identifier in SCORES:
            self.note_activity(seat.slot)
        if identifier in TO_ALL:
            await self.deliver(self.seats.values(), replies)
        elif identifier in SCORES:
            await self.deliver([seat], replies)
            await self.deliver(self.others(seat), replies)
        elif identifier == 159:
            # El propio estado de carga va a todos; los estados de los bots solo a quien pregunta.
            await self.deliver([seat], replies)
            await self.deliver(self.others(seat), replies[:1])
        else:
            await self.deliver([seat], replies)
        if identifier == 42:
            self.finished.clear()
            self.activity.clear()
            self.cancel_finish_timer()
        return True

    def note_activity(self, slot):
        self.activity[slot] = asyncio.get_running_loop().time()

    async def finish_request(self, seat):
        """Resultados cuando todos terminaron, o tras FINISH_GRACE_S para no esperar a nadie colgado."""
        if self.session.final_result is not None:
            await self.deliver([seat], [(81, self.session.final_result)])
            return
        if not self.session.started:
            return
        self.finished.add(seat.slot)
        if set(self.seats) <= self.finished:
            await self.publish_results()
        elif self.finish_task is None or self.finish_task.done():
            self.finish_task = asyncio.create_task(self._finish_later())

    async def publish_results(self):
        if self.session.final_result is None and not self.session.started:
            return
        result = self.session.finish()
        self.finished.clear()
        self.cancel_finish_timer()
        self.event("room_results", room_id=self.id, players=len(self.seats), song=self.session.song_id)
        await self.deliver(self.seats.values(), [(81, result)])
        if self.on_results is not None:
            try:
                await self.on_results(self)
            except Exception as error:
                self.event("room_results_hook_failed", room_id=self.id, detail=str(error))

    def cancel_finish_timer(self):
        if self.finish_task is not None and self.finish_task is not asyncio.current_task():
            self.finish_task.cancel()
        self.finish_task = None

    async def _finish_later(self):
        # Se espera FINISH_GRACE_S desde el primer fin de cancion y desde el ultimo juicio de cada
        # jugador que aun no termino: quien sigue tocando notas no se queda sin terminar.
        loop = asyncio.get_running_loop()
        since = loop.time()
        while True:
            pending = set(self.seats) - self.finished
            last = max([since, *(self.activity.get(slot, since) for slot in pending)])
            remaining = last + FINISH_GRACE_S - loop.time()
            if remaining <= 0:
                break
            await asyncio.sleep(remaining)
        if self.session.final_result is None and self.session.started:
            await self.publish_results()

    async def _run_bots(self):
        try:
            while True:
                await asyncio.sleep(BOT_TICK_S)
                if self.session.started:
                    packets = self.session.tick_bots()
                    if packets:
                        await self.deliver(self.seats.values(), packets)
        except asyncio.CancelledError:
            pass
        except Exception as error:
            self.event("bots_error", room_id=self.id, detail=str(error))


class RoomRegistry:
    on_results = None

    def __init__(self, event=None):
        self.rooms = {}
        self.event = event or (lambda *args, **kwargs: None)

    def create(self, session, owner):
        # El identificador mas bajo libre: en modo local la sala siempre es la 1, como antes.
        room_id = next((n for n in range(1, MAX_ROOMS + 1) if n not in self.rooms), None)
        if room_id is None:
            raise ValueError("No hay salas libres en el servidor")
        room = Room(room_id, session, owner, self.event)
        room.on_results = self.on_results
        self.rooms[room_id] = room
        return room

    def get(self, room_id):
        return self.rooms.get(room_id)

    def leave(self, room, account):
        packets = room.leave(account)
        if not room.seats:
            self.rooms.pop(room.id, None)
        return packets

    def listing(self):
        return [room.summary() for room in sorted(self.rooms.values(), key=lambda r: r.id)]
