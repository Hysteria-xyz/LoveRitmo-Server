"""Salas multijugador del game server.

Cada sala envuelve un RoomSession (reglas de juego recuperadas del cliente) y reparte sus
respuestas entre los jugadores sentados: al que envio la peticion, a todos o a los demas.
Cada asiento guarda la funcion de envio de SU conexion (con su propio cifrado RC4).

Lista de salas del lobby (recuperada del cliente, sin captura del servidor original): el cliente
envia 91 al entrar en el lobby; 95 vacia su lista y despues cada 96 inserta o actualiza una sala por
numero y 97 la quita. El filtro por modo y las paginas son del cliente. 92 deja de escuchar (93).
27 pide entrar (numero de sala y clave) y 29 responde con un codigo de un byte.
"""
import asyncio
import random
import struct
import time
from dataclasses import dataclass

from servidor.comun.protocol import CREATE_ROOM_PASSWORD_SIZE, encode_room_info, encode_room_master, encode_room_player
from servidor.juego import lucky_box
from servidor.juego.avatar_inventory import character_gender
from servidor.juego.room_runtime import MONSTER_COST, PAIR_FLUSH_S, encode_chat

CS_JOIN_ROOM = 27
SC_JOIN_ROOM_RESULT = 29
SC_BROADCAST_LEAVE_ROOM = 35
# 36 CS_TOGGLE_PLAYER_WATCHER (cuerpo vacio, 0x0053ca3e) -> 37 de 5 bytes.
CS_TOGGLE_PLAYER_WATCHER, SC_TOGGLE_PLAYER_WATCHER = 36, 37
# 108 <puesto, grupo> del dueño (OnWaitingRoomPlayerPopup_KickOut, 0x00532c50). Al expulsado, 31 con 02:
# "Usted fue expulsado de la sala de espera." (0x0053cd59); nunca su propio 35 (lo lee sin comprobar nulo).
CS_REQ_BAN, SC_LEAVE_ROOM, LEAVE_KICKED = 108, 31, 2
# Emocion de dos: 58 <B, emocion> de A -> 59 <A, emocion> a B -> 60 <A, respuesta, emocion> de B ->
# 61 <resultado, B, emocion> a A; con 1, A manda el 66 y llega a toda la sala como 67 (0x00541xxx).
CS_DUAL_EMOTION, SC_DUAL_EMOTION_ASK, CS_DUAL_EMOTION_ANSWER, SC_DUAL_EMOTION_RESULT = 58, 59, 60, 61
CS_MULTI_EMOTION, SC_MULTI_EMOTION = 66, 67
EMOTION_NOT_FOUND, EMOTION_WATCHER = 3, 4
CS_ROOMLIST_LISTEN = 91
CS_ROOMLIST_STOP = 92
SC_ROOMLIST_STOP = 93
SC_ROOMLIST_RENEW = 95
SC_ROOMLIST_INFO = 96
SC_ROOMLIST_DELETE = 97
# Codigos de SC_JOIN_ROOM (ventana 0x005c9ab3): 1 entra; el resto muestra el mensaje de error.
JOIN_OK, JOIN_MISSING, JOIN_PLAYING, JOIN_PASSWORD, JOIN_FULL, JOIN_ERROR = 1, 2, 3, 4, 5, 6
# Las salas 301 y 302 son salas especiales del cliente (16 plazas, 0x00511d5a): nunca se asignan.
CLUB_ROOMS = frozenset((301, 302))
# Iconos de plaza de la lista (0x00512c02): 0 chico, 1 chica, 2 cerrada, otro valor vacia.
ICON_BOY, ICON_GIRL, ICON_CLOSED, ICON_EMPTY = 0, 1, 2, 3
# Estado de cada puesto en la sala (87 CS_REQ_SLOT / 88 SC_BROADCAST_SLOT, receptor 0x00531738):
# [puesto][bloque de 8, 0 en salas normales][estado]. El cliente solo cuenta como libres (por ejemplo
# "Cantidad posible de invitacion", 0x00401441) los puestos con estado 2; sin el 88 eran 0.
CS_REQ_SLOT, SC_BROADCAST_SLOT = 87, 88
CS_REQ_MASTERPOWER = 175
# Detalles de una sala de la lista (196 <I sala> -> 197, receptor 0x0052a03b): cabecera de 49 bytes,
# registros de 24 bytes (puesto, genero, dueño, nivel, nombre) y la lista de espectadores.
CS_REQ_VIEWROOM_DETAIL, SC_SEND_VIEWROOM_DETAIL = 196, 197
SLOT_OPEN, SLOT_CLOSED = 2, 3
LIST_SLOTS = 8

MAX_ROOMS = 999
SEND_TIMEOUT_S = 2.0
FINISH_GRACE_S = 15.0
# Las partidas mas cortas no dan experiencia de pareja ni puntos de amigo secreto: empezar y
# terminar al instante no puede servir para acumularlos.
from servidor.juego.rewards import MIN_REWARD_S  # noqa: E402  (un solo umbral para todos los premios)
# Quien toco una nota en este tiempo sigue jugando: no se le reinicia la partida.
PLAYING_IDLE_S = 30.0
BOT_TICK_S = 0.05

# Respuestas que ven todos los jugadores de la sala (incluido quien hizo la peticion).
TO_ALL = {40, 42, 47, 49, 56, 68, 111, 149}
# Juicios: la respuesta lleva el slot del jugador; los demas la reciben igual para ver su puntuacion.
SCORES = {72, 74, 134, 153, 163, 179, 186}
# Fiesta de encuentros (5): orden de cada genero (161 -> 162) y elecciones de pareja (165 -> 166).
CS_MEETING_ORDER, SC_MEETING_ORDER, CS_MEETING_CHOICE, SC_MEETING_PAIRS = 161, 162, 165, 166
# Derrota al monstruo: jefe y nivel (receptor del 2025 en 0x0053c365).
CS_REQ_MONSTERHUNT, SC_ANS_MONSTERHUNT = 2024, 2025
# Solo el dueño de la sala puede empezar la partida o cambiar cancion y modo.
MASTER_ONLY = {42, 68}


def decode_join_request(body):
    """CS_JOIN_ROOM (27), emisor 0x005d6f6a: uint32 de sala y contraseña de 8 bytes con ceros."""
    if len(body) != 4 + CREATE_ROOM_PASSWORD_SIZE:
        raise ValueError("Peticion de entrada a sala con longitud inesperada")
    return struct.unpack_from("<I", body)[0], body[4:]


def encode_join_result(code):
    """SC_JOIN_ROOM (29), receptor 0x005d6e31: un byte (JOIN_OK o un codigo de error)."""
    return bytes((code,))


class JoinRefused(Exception):
    """Motivo legible para el registro y codigo de SC_JOIN_ROOM para el cliente."""

    def __init__(self, reason, code=JOIN_ERROR):
        super().__init__(reason)
        self.code = code


@dataclass
class Seat:
    account: int
    slot: int
    send: object
    name: bytes
    appearance: list
    level: int
    experience: int
    # 0 = jugador, 1 = espectador. El cliente guarda la sala como 3 grupos x 8 puestos (clave grupo*8+puesto).
    group: int = 0
    # (marca, nombre) de su Fam o None: el 34 la muestra como «[Fam]».
    fam: tuple = None
    titles: tuple = (0, 0, 0)
    keep_title: int = 0


# Salas donde el cliente fuerza el grupo 0 (0x0040cd9d): ahi no hay espectadores.
NO_WATCHER_ROOMS = (301, 302)


class Room:
    def __init__(self, room_id, session, owner, event=None):
        self.id = room_id
        self.session = session
        owner.slot = 0
        self.seats = {0: owner}
        # Espectadores (grupo 1), puestos 0..7 propios: reciben todo lo de la sala pero no juegan.
        self.watchers = {}
        # Cuentas expulsadas por el dueño: no pueden volver a esta sala.
        self.banned = set()
        # Emociones de dos pendientes: cuenta de B -> (cuenta de A, emocion).
        self.emotions = {}
        # Puestos cerrados: los que pasan de la capacidad, y los que cierre el dueño.
        self.closed = set(range(session.CAPACITY, LIST_SLOTS))
        self.master = 0
        self.finished = set()
        self.finish_task = None
        # Envia las jugadas de los modos 15/19 cuyo compañero no respondio a tiempo.
        self.pair_task = None
        # Ultimo juicio de cada jugador: los resultados esperan a quien sigue jugando.
        self.activity = {}
        self.event = event or (lambda *args, **kwargs: None)
        # Corrutina opcional on_results(room) tras enviar los resultados (amigo secreto).
        self.on_results = None
        # Corrutina opcional on_change(room) cuando cambia lo que muestra la lista del lobby.
        self.on_change = None
        # Callback opcional on_title_award(seat, title_id) -> bool al ganar titulo en modo 14.
        self.on_title_award = None
        # Validador opcional resolve_theme(cuenta, theme_id) -> int para salas VIP en el 38.
        self.resolve_theme = None
        # Monedero opcional del servidor: beat_of(cuenta) y charge(cuenta, beat, corazones) -> paquete
        # 136 con los saldos nuevos, o None si no le alcanza. Sin el no se cobra nada.
        self.wallet = None
        self.bot_task = asyncio.create_task(self._run_bots()) if session.bots else None
        # Caja de la suerte de la sala de espera (2004/2005); la saca start_lucky de vez en cuando.
        self.lucky = lucky_box.LuckyBox()
        # Partida rapida de Fam: equipo fijo de cada cuenta (1 la Fam del creador, 2 la otra).
        self.fixed_teams = {}
        self.lucky_task = None

    # --- consulta -------------------------------------------------------------------------------
    def seat_of(self, account):
        return next((seat for seat in self.members() if seat.account == account), None)

    def members(self):
        """Jugadores y espectadores: todo lo que se envia "a la sala"."""
        return [*self.seats.values(), *self.watchers.values()]

    def free_watcher_slot(self):
        if self.id in NO_WATCHER_ROOMS:
            return None
        return next((slot for slot in range(LIST_SLOTS) if slot not in self.watchers), None)

    def master_seat(self):
        return self.seats[self.master]

    def has_password(self):
        return any(self.session.password)

    def summary(self):
        return {"id": self.id, "name": self.session.room_name, "mode": self.session.room_mode,
                "players": len(self.seats), "watchers": len(self.watchers), "bots": self.session.bot_count, "capacity": self.session.CAPACITY,
                "password": self.has_password(), "started": self.session.started,
                "master": self.master_seat().account, "song": self.session.song_id}

    # --- paquetes -------------------------------------------------------------------------------
    def info_packet(self):
        # El uint32 de SC_SEND_ROOMINFO es el numero de sala (el cliente lo compara con 301/302).
        return 39, encode_room_info(self.id, self.session.room_name, self.session.room_mode,
                                    self.session.password, self.session.theme_id)

    def occupied(self):
        return set(self.session.occupied()) | set(self.seats)

    def open_slot(self):
        """Primer puesto libre y abierto, o None si la sala esta llena."""
        return next((slot for slot in range(self.session.CAPACITY) if slot not in self.occupied() and slot not in self.closed), None)

    def open_count(self):
        return sum(1 for slot in range(self.session.CAPACITY) if slot not in self.closed)

    def slot_packets(self):
        """88 por cada puesto vacio: abierto o cerrado."""
        occupied = self.occupied()
        packets = [(SC_BROADCAST_SLOT, bytes((slot, 0, SLOT_CLOSED if slot in self.closed else SLOT_OPEN)))
                   for slot in range(LIST_SLOTS) if slot not in occupied]
        if self.id not in NO_WATCHER_ROOMS:
            packets += [(SC_BROADCAST_SLOT, bytes((slot, 1, SLOT_OPEN))) for slot in range(LIST_SLOTS) if slot not in self.watchers]
        return packets

    def set_slot(self, seat, body):
        """87 del dueño: abre o cierra un puesto vacio. Devuelve True si cambio."""
        if seat.slot != self.master or len(body) != 3 or body[1] != 0 or body[2] not in (SLOT_OPEN, SLOT_CLOSED):
            return False
        slot = body[0]
        if not 0 <= slot < self.session.CAPACITY or slot in self.occupied():
            return False
        if body[2] == SLOT_CLOSED:
            self.closed.add(slot)
        else:
            self.closed.discard(slot)
        return True

    def detail_packet(self):
        """197: quien esta, la cancion y los puestos cerrados (panel de la lista del lobby)."""
        session = self.session
        records = []
        for slot, seat in sorted(self.seats.items()):
            try:
                gender = int(character_gender(seat.appearance) == "Female")
            except (OSError, ValueError, KeyError):
                gender = 0
            name = bytes(seat.name).split(b"\0", 1)[0][:19]
            records.append(struct.pack("<BBBB20s", slot, gender, int(slot == self.master), min(max(seat.level, 0), 255), name))
        # Seleccion 0 = cancion concreta (el cliente la busca en su tabla sin comprobar: solo ids del
        # catalogo local); 1 = aleatoria.
        song = session.song_id or 0
        bpm_min, bpm_max = 70, 310
        if session.request is not None and len(session.request) >= 16:
            bpm_min, bpm_max = struct.unpack_from("<HH", session.request, 12)
        playing = bool(session.started)
        # Hora de inicio para la cuenta atras; nunca en el futuro (el cliente ajustaria su reloj).
        elapsed = time.monotonic() - session.started_at if playing and session.started_at is not None else 0
        start = time.localtime(time.time() - max(0.0, elapsed))
        slots = bytes(SLOT_CLOSED if slot in self.closed else SLOT_OPEN for slot in range(LIST_SLOTS))
        body = struct.pack("<IBBBIBBHH6I8s", self.id, int(playing), len(records), 0 if song else 1, song, 0, 0, bpm_min, bpm_max,
                           start.tm_year, start.tm_mon, start.tm_mday, start.tm_hour, start.tm_min, start.tm_sec, slots)
        # La segunda lista son los espectadores ("Espectador N / 8"), con registros del mismo tamaño
        # (el cliente salta 4 bytes y lee el nombre, 0x0052a4a7).
        watchers = [struct.pack("<BBBB20s", slot, 0, 0, min(max(seat.level, 0), 255), bytes(seat.name).split(b"\0", 1)[0][:19])
                    for slot, seat in sorted(self.watchers.items())]
        return SC_SEND_VIEWROOM_DETAIL, body + b"".join(records) + bytes((len(watchers),)) + b"".join(watchers)

    def master_packet(self):
        return 86, encode_room_master(self.master, 0, self.master_seat().account)

    @staticmethod
    def player_packets(seat):
        packets = [(34, encode_room_player(seat.account, seat.name, seat.appearance, slot=seat.slot, level=seat.level,
                                           experience=seat.experience, group=seat.group, fam=seat.fam,
                                           titles=seat.titles, keep_title=seat.keep_title))]
        if seat.group == 0:
            # El 41 siempre es del grupo 0 y el cliente no comprueba nulo (0x00537fee): nunca de un espectador.
            packets.append((41, bytes((1, seat.slot)) + seat.account.to_bytes(4, "little")))
        return packets

    def _apply_title_award(self, packets):
        """En Titulo arriba (14), guarda el titulo en BD y envia 34 antes del 187 sub 4."""
        if self.session.mode != 14 or not packets:
            return packets
        out = []
        title_id = self.session.mode_state.get("title", 0)
        for identifier, payload in packets:
            if identifier == 187 and len(payload) == 4 and payload[:3] == struct.pack("<HB", 14, 4):
                winner = payload[3]
                if winner != 0xFF and winner in self.seats and self.on_title_award is not None:
                    target = self.seats[winner]
                    # Sin hueco libre no se guarda, pero la sala sigue viendo al ganador real.
                    if self.on_title_award(target, title_id):
                        out.append((34, encode_room_player(
                            target.account, target.name, target.appearance,
                            slot=target.slot, level=target.level, experience=target.experience,
                            group=target.group, fam=target.fam,
                            titles=target.titles, keep_title=target.keep_title,
                        )))
            out.append((identifier, payload))
        return out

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
        return [s for s in self.members() if s is not seat]

    def list_entry(self):
        """SC_ROOMLIST_INFO (96), receptor 0x00516b8a: 73 bytes por sala."""
        icons = bytearray([ICON_EMPTY] * 24)
        for slot in self.closed:
            icons[slot] = ICON_CLOSED
        occupied = self.occupied()
        for slot in occupied:
            icons[slot] = ICON_BOY
        for slot, seat in self.seats.items():
            try:
                female = character_gender(seat.appearance) == "Female"
            except (OSError, ValueError, KeyError):
                # Sin el catalogo de ropa del juego (por ejemplo en GitHub) la plaza sale como chico.
                female = False
            if female:
                icons[slot] = ICON_GIRL
        name = bytes(self.session.room_name).split(b"\0", 1)[0][:19]
        return struct.pack("<IBB20sBIBB24sIIII", self.id, int(bool(self.session.started)), int(self.has_password()),
                           name, self.session.room_mode, self.session.theme_id, len(occupied), self.open_count(), bytes(icons), 0, 0, 0, 0)

    # --- entrar y salir ---------------------------------------------------------------------------
    def join(self, seat, password=bytes(CREATE_ROOM_PASSWORD_SIZE)):
        """Sienta a un jugador. Devuelve (paquetes para el, paquetes para los demas)."""
        if self.seat_of(seat.account) is not None:
            raise JoinRefused("ya_esta_en_la_sala")
        if self.session.started:
            raise JoinRefused("partida_en_curso", JOIN_PLAYING)
        if seat.account in self.banned:
            raise JoinRefused("expulsado", JOIN_ERROR)
        if self.has_password() and bytes(password) != bytes(self.session.password):
            raise JoinRefused("contrasena_incorrecta", JOIN_PASSWORD)
        slot = self.open_slot()
        if slot is not None:
            self.session.add_human(slot, seat.account, seat.name, seat.level, seat.experience)
            if seat.account in self.fixed_teams:
                self.session.teams[slot] = self.fixed_teams[seat.account]
            seat.slot, seat.group = slot, 0
            self.seats[slot] = seat
        else:
            # Sin puesto de jugador: entra a mirar si queda puesto de espectador.
            slot = self.free_watcher_slot()
            if slot is None:
                raise JoinRefused("sala_llena", JOIN_FULL)
            seat.slot, seat.group = slot, 1
            self.watchers[slot] = seat
        newcomer = [self.info_packet()]
        for other in sorted(self.members(), key=lambda s: (s.group, s.slot)):
            newcomer.extend(self.player_packets(other))
        newcomer.extend(self.session.bot_join_packets(None))
        newcomer.extend(self.slot_packets())
        newcomer.append(self.master_packet())
        if self.session.info() is not None:
            # Dos sincronizaciones, como al crear la sala (cancion actual y anterior).
            newcomer.extend([(69, self.session.info())] * 2)
        newcomer.extend((112, bytes((s, team))) for s, team in sorted(self.session.teams.items()) if team)
        box = self.lucky.shown()
        if box is not None:
            newcomer.append(box)
        announcement = self.player_packets(seat)
        if seat.group == 0 and self.session.teams.get(slot):
            announcement.append((112, bytes((slot, self.session.teams[slot]))))
        return newcomer, announcement

    def leave(self, account):
        """Quita al jugador. Devuelve los paquetes para los que quedan (vacio si la sala queda vacia)."""
        seat = self.seat_of(account)
        if seat is None:
            return []
        if seat.group == 1:
            del self.watchers[seat.slot]
            if not self.members():
                self.close()
                return []
            return [(SC_BROADCAST_LEAVE_ROOM, bytes((seat.slot, 1))), (SC_BROADCAST_SLOT, bytes((seat.slot, 1, SLOT_OPEN)))]
        del self.seats[seat.slot]
        self.session.remove_human(seat.slot)
        self.finished.discard(seat.slot)
        self.activity.pop(seat.slot, None)
        if not self.members():
            self.close()
            return []
        promoted = []
        if not self.seats:
            # Solo quedan espectadores: el primero pasa a jugador para que la sala siga teniendo dueño.
            if self.session.started:
                self.session.abandon()
                self.finished.clear()
                self.activity.clear()
                self.cancel_finish_timer()
            promoted = self.move(self.watchers[min(self.watchers)], seat.slot)
        # SC_BROADCAST_LEAVE_ROOM (0x00542cf9): plaza y bloque de 8 plazas (siempre 0 en salas normales).
        packets = [(SC_BROADCAST_LEAVE_ROOM, bytes((seat.slot, 0))),
                   (SC_BROADCAST_SLOT, bytes((seat.slot, 0, SLOT_CLOSED if seat.slot in self.closed else SLOT_OPEN)))]
        packets += promoted
        if seat.slot == self.master:
            self.master = min(self.seats)
            packets.append(self.master_packet())
            self.event("room_master_changed", room_id=self.id, account_id=self.master_seat().account)
        if self.session.started and self.finished and set(self.seats) <= self.finished:
            # Quien salio era el ultimo que faltaba por terminar la cancion.
            self.finish_task = asyncio.create_task(self.publish_results())
        return packets

    def close(self):
        for task in (self.bot_task, self.finish_task, self.pair_task, self.lucky_task):
            if task is not None and task is not asyncio.current_task():
                task.cancel()

    # --- peticiones durante la sala -----------------------------------------------------------
    async def handle(self, seat, identifier, body):
        """Procesa una peticion de un jugador sentado. Devuelve False si se rechazo."""
        if identifier == lucky_box.CS_LUCKY_BOX:
            return await self.lucky_request(seat, body)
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
        if identifier == 42 and not self.session.started:
            # Se empieza la partida: la caja que quede se va (si no, volveria al acabar).
            gone = self.lucky.vanish()
            if gone is not None:
                await self.deliver(self.members(), [gone])
        if seat.group == 1:
            return await self.handle_watcher(seat, identifier, body)
        if identifier == CS_TOGGLE_PLAYER_WATCHER and not body:
            return await self.toggle_watcher(seat, seat)
        if identifier == CS_REQ_BAN and len(body) == 2:
            return await self.kick(seat, body[0], body[1])
        if identifier in (CS_DUAL_EMOTION, CS_DUAL_EMOTION_ANSWER, CS_MULTI_EMOTION):
            return await self.dual_emotion(seat, identifier, body)
        if identifier == 80 and not body:
            await self.finish_request(seat)
            return True
        if (identifier == 42 and self.session.mode == 30 and self.wallet is not None and not self.session.started
                and self.session.song_id is not None):
            # Derrota al monstruo cuesta Beat a cada jugador (MonsterInfo.slk). Si a alguien no le alcanza,
            # el 2025 sub 4 lo dice con sus nombres (BATTLETOURNAMENT_BEAT_ERROR) y no se empieza.
            cost = MONSTER_COST[self.session.monster[1]]
            poor = [slot for slot, human in sorted(self.session.humans.items()) if self.wallet.beat_of(human["account"]) < cost]
            if poor:
                await self.deliver(self.members(), [(SC_ANS_MONSTERHUNT, bytes((4, len(poor), *poor)))])
                await self.deliver([seat], [(43, b"\x02")])
                return True
        if identifier == 47:
            await self.deliver(self.members(), [(48, encode_chat(body, seat.name, seat.slot, seat.group))])
            return True
        if identifier == CS_REQ_MASTERPOWER and len(body) == 3 and body[0] == 2:
            # 175 <2, puesto, grupo> del dueño: pasar a alguien a espectador o devolverlo (SetWatch/SetJoin,
            # 0x00532d3b y 0x00532e36). El 176 no hace nada en el cliente: se responde con el 37.
            if seat.slot != self.master:
                return False
            target = {0: self.seats, 1: self.watchers}.get(body[2], {}).get(body[1])
            return await self.toggle_watcher(seat, target)
        if identifier == CS_REQ_MASTERPOWER:
            # 175 <BBB selector, puesto, grupo>: 1 = nombrar master (0x00532b55).
            # El cliente solo cambia de master con el 86 (0x005356f1); el 176 no hace nada.
            if len(body) != 3 or seat.slot != self.master or body[0] != 1 or body[2] != 0:
                return False
            slot = body[1]
            if slot not in self.seats or slot == self.master:
                return False
            self.master = slot
            self.event("room_master_changed", room_id=self.id, account_id=self.master_seat().account)
            await self.deliver(self.members(), [self.master_packet()])
            if self.on_change is not None:
                await self.on_change(self)
            return True
        if identifier == CS_REQ_SLOT:
            if not self.set_slot(seat, body):
                return False
            await self.deliver(self.members(), [(SC_BROADCAST_SLOT, bytes(body))])
            if self.on_change is not None:
                await self.on_change(self)
            return True
        if identifier == 38 and body != b"\x01":
            if seat.slot != self.master:
                await self.deliver([seat], [self.info_packet()])
                return False
            previous_theme = self.session.theme_id
            self.session.update_room(body)
            if self.resolve_theme is not None and self.session.theme_id != previous_theme:
                self.session.theme_id = self.resolve_theme(seat.account, self.session.theme_id)
            await self.deliver(self.members(), [self.info_packet()])
            return True
        if identifier == 38:
            await self.deliver([seat], [self.info_packet()])
            return True
        if identifier in (CS_MEETING_ORDER, CS_MEETING_CHOICE):
            return await self.meeting(seat, identifier, body)
        if identifier == CS_REQ_MONSTERHUNT:
            # Datos del jefe solo a quien pregunta; la eleccion del dueño, a toda la sala.
            replies = self.session.monster_request(body, seat.slot, self.master)
            await self.deliver(self.seats.values() if body[:1] == b"\x02" else [seat], replies)
            return True
        replies = self.session.handle(identifier, body, seat.slot)
        if replies is None:
            return False
        replies = self._apply_title_award(replies)
        if identifier in SCORES:
            self.note_activity(seat.slot)
        if identifier == 42 and replies == [(43, b"\x02")]:
            # No se pudo empezar (sin cancion o parejas incompletas): solo lo ve quien pulso empezar.
            await self.deliver([seat], replies)
            return True
        if self.session.only_sender:
            # Respuestas que solo debe ver quien pidio (escalera: desbloqueo y resultado).
            await self.deliver([seat], self.session.only_sender)
        if identifier in TO_ALL:
            await self.deliver(self.members(), replies)
        elif identifier in SCORES:
            await self.deliver([seat], replies)
            await self.deliver(self.others(seat), replies)
            if self.session.pending and (self.pair_task is None or self.pair_task.done()):
                self.pair_task = asyncio.create_task(self._flush_pairs())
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
            if self.session.started and self.session.mode == 30 and self.wallet is not None:
                await self.charge_all(MONSTER_COST[self.session.monster[1]])
        if self.session.heart_charges and self.wallet is not None:
            charges, self.session.heart_charges = self.session.heart_charges, []
            for slot, hearts in charges:
                await self.charge(slot, 0, hearts)
        return True

    # --- expulsar y emociones de dos -----------------------------------------------------------
    async def kick(self, seat, slot, group):
        """108 del dueño en la sala de espera: el expulsado recibe 31 <02> y vuelve a la lista de salas;
        los demas, 35 y 88 como en una salida normal. No puede volver a entrar."""
        target = {0: self.seats, 1: self.watchers}.get(group, {}).get(slot)
        if seat.slot != self.master or seat.group != 0 or self.session.started or target is None or target is seat:
            self.event("room_request_rejected", room_id=self.id, identifier=CS_REQ_BAN, detail="expulsion_no_valida")
            return False
        self.banned.add(target.account)
        packets = self.leave(target.account)
        await self.deliver([target], [(SC_LEAVE_ROOM, bytes((LEAVE_KICKED,)))])
        await self.deliver(self.members(), packets)
        self.event("room_kicked", room_id=self.id, account_id=target.account)
        if self.on_change is not None:
            await self.on_change(self)
        return True

    async def dual_emotion(self, seat, identifier, body):
        if identifier == CS_DUAL_EMOTION and len(body) == 8:
            other, emotion = struct.unpack("<II", body)
            target = self.seat_of(other)
            if target is None or target is seat:
                await self.deliver([seat], [(SC_DUAL_EMOTION_RESULT, struct.pack("<BII", EMOTION_NOT_FOUND, other, emotion))])
            elif seat.group or target.group:
                await self.deliver([seat], [(SC_DUAL_EMOTION_RESULT, struct.pack("<BII", EMOTION_WATCHER, other, emotion))])
            else:
                self.emotions[other] = (seat.account, emotion)
                await self.deliver([target], [(SC_DUAL_EMOTION_ASK, struct.pack("<II", seat.account, emotion))])
            return True
        if identifier == CS_DUAL_EMOTION_ANSWER and len(body) == 9:
            asker, answer, emotion = struct.unpack("<IBI", body)
            source = self.seat_of(asker)
            # El 61 con 1 o 2 busca a B sin comprobar nulo: solo si los dos siguen y la peticion existe.
            if self.emotions.pop(seat.account, None) != (asker, emotion) or source is None:
                return False
            await self.deliver([source], [(SC_DUAL_EMOTION_RESULT, struct.pack("<BII", answer, seat.account, emotion))])
            return True
        if identifier == CS_MULTI_EMOTION and len(body) == 45 and body[4] == 2:
            accounts = struct.unpack_from("<I16xI", body, 5)
            if accounts[0] != seat.account or any(self.seat_of(a) is None for a in accounts):
                return False
            await self.deliver(self.members(), [(SC_MULTI_EMOTION, bytes(body))])
            return True
        return False

    # --- espectadores -------------------------------------------------------------------------
    async def handle_watcher(self, seat, identifier, body):
        """Lo poco que hace un espectador: charlar, moverse por la sala, volver a jugar y cargar la partida."""
        if identifier == CS_TOGGLE_PLAYER_WATCHER and not body:
            return await self.toggle_watcher(seat, seat)
        if identifier == 47:
            await self.deliver(self.members(), [(48, encode_chat(body, seat.name, seat.slot, 1))])
            return True
        if identifier == 38 and body == b"\x01":
            await self.deliver([seat], [self.info_packet()])
            return True
        # Movimiento (49 -> 50), emocion (56 -> 57) y estado de carga (159 -> 160): (grupo, puesto) delante.
        replies = {49: (50, 20), 56: (57, 12), 159: (160, 1)}
        if identifier in replies and len(body) == replies[identifier][1]:
            await self.deliver(self.members(), [(replies[identifier][0], bytes((1, seat.slot)) + bytes(body))])
            return True
        if identifier == CS_DUAL_EMOTION and len(body) == 8:
            # Un espectador no hace emociones de dos (texto 541).
            await self.deliver([seat], [(SC_DUAL_EMOTION_RESULT, struct.pack("<BII", EMOTION_WATCHER, *struct.unpack("<II", body)))])
            return True
        if identifier == 80 and not body:
            # Fin de cancion de quien solo miraba: los resultados dependen de los jugadores.
            return True
        self.event("room_request_rejected", room_id=self.id, identifier=identifier, detail="espectador")
        return False

    def move(self, seat, slot=None):
        """Pasa a seat al otro grupo (en el puesto dado o el primero libre). Devuelve los paquetes para la sala."""
        old_slot, old_group = seat.slot, seat.group
        if old_group == 0:
            slot = self.free_watcher_slot() if slot is None else slot
            del self.seats[old_slot]
            self.session.remove_human(old_slot)
            self.finished.discard(old_slot)
            self.activity.pop(old_slot, None)
            seat.slot, seat.group = slot, 1
            self.watchers[slot] = seat
        else:
            slot = self.open_slot() if slot is None else slot
            self.session.add_human(slot, seat.account, seat.name, seat.level, seat.experience)
            del self.watchers[old_slot]
            seat.slot, seat.group = slot, 0
            self.seats[slot] = seat
        # 37: resultado, puesto y grupo viejos, puesto y grupo nuevos (0x00542ee4). Actualiza a cualquier miembro.
        packets = [(SC_TOGGLE_PLAYER_WATCHER, bytes((1, old_slot, old_group, slot, seat.group)))]
        if seat.group == 0 and self.session.teams.get(slot):
            packets.append((112, bytes((slot, self.session.teams[slot]))))
        return packets

    async def toggle_watcher(self, requester, target):
        """36 (uno mismo) o 175 sub 2 (el dueño a otro): jugador <-> espectador, solo en la sala de espera."""
        allowed = (target is not None and not self.session.started and self.id not in NO_WATCHER_ROOMS
                   and (target.slot != self.master if target.group == 0 else True)
                   and (self.free_watcher_slot() if target.group == 0 else self.open_slot()) is not None)
        if not allowed:
            # Resultado != 1: el cliente dice que no hay puesto (WAITROOM_NOSLOT) y no mueve a nadie.
            await self.deliver([requester], [(SC_TOGGLE_PLAYER_WATCHER, bytes(5))])
            return False
        packets = self.move(target)
        self.event("room_watcher_toggled", room_id=self.id, account_id=target.account, group=target.group)
        await self.deliver(self.members(), packets)
        if self.on_change is not None:
            await self.on_change(self)
        return True

    async def charge(self, slot, beat, hearts):
        human, target = self.session.humans.get(slot), self.seats.get(slot)
        if human is None:
            return
        packet = self.wallet.charge(human["account"], beat, hearts)
        if packet is None:
            self.event("room_charge_failed", room_id=self.id, account_id=human["account"], beat=beat, hearts=hearts)
        elif target is not None:
            # Saldos absolutos: da igual si el cliente ya lo habia descontado por su cuenta.
            await self.deliver([target], [packet])

    def fix_teams(self, teams):
        """Partida rapida de Fam: cada Fam en su equipo. Devuelve los 112 de quien ya estaba sentado."""
        self.fixed_teams = dict(teams)
        packets = []
        for slot, seat in sorted(self.seats.items()):
            team = self.fixed_teams.get(seat.account)
            if team and self.session.teams.get(slot) != team:
                self.session.teams[slot] = team
                packets.append((112, bytes((slot, team))))
        return packets

    # --- caja de la suerte ------------------------------------------------------------------------
    def start_lucky(self):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        self.lucky_task = asyncio.create_task(self._lucky_loop())

    async def _lucky_loop(self):
        while True:
            await asyncio.sleep(random.uniform(lucky_box.LUCKY_MIN_S, lucky_box.LUCKY_MAX_S))
            if self.session.started or not self.seats:
                continue
            await self.deliver(self.members(), [self.lucky.appear()])
            self.event("lucky_box_appeared", room_id=self.id, box=dict(self.lucky.box))
            await asyncio.sleep(lucky_box.LUCKY_LIFE_S)
            gone = self.lucky.vanish()
            if gone is not None:
                await self.deliver(self.members(), [gone])

    async def lucky_request(self, seat, body):
        """2004 <3> pulsar la caja (el primero gana) y 2004 <4, caja> del ganador para cobrar el premio."""
        if body == bytes((lucky_box.CLICK,)):
            packet = self.lucky.click(seat.account)
            if packet is None:
                return False
            await self.deliver(self.members(), [packet])
            return True
        if len(body) == 2 and body[0] == lucky_box.OPEN:
            opened = self.lucky.open(seat.account, body[1])
            if opened is None:
                return False
            (beat, hearts, experience), mine, gone = opened
            packets = [mine]
            if self.wallet is not None:
                if experience:
                    packets.insert(0, self.wallet.give_experience(seat.account, experience))
                    human = self.session.humans.get(seat.slot) if seat.group == 0 else None
                    if human is not None:
                        # La siguiente partida parte de la experiencia nueva, como tras una cancion.
                        human["level"], human["experience"] = self.wallet.level_of(seat.account)
                if beat or hearts:
                    packets.insert(0, self.wallet.give(seat.account, beat, hearts))
            self.event("lucky_box_opened", room_id=self.id, account_id=seat.account, beat=beat, hearts=hearts, experience=experience)
            await self.deliver([seat], packets)
            await self.deliver(self.members(), [gone])
            return True
        return False

    async def charge_all(self, beat):
        for slot in sorted(self.session.humans):
            await self.charge(slot, beat, 0)

    async def _flush_pairs(self):
        while self.session.pending:
            await asyncio.sleep(PAIR_FLUSH_S)
            # Margen para la resolucion del reloj de Windows (unos 15 ms).
            packets = self.session.flush_stale(PAIR_FLUSH_S * 0.9)
            if packets:
                await self.deliver(self.members(), packets)

    def genders(self):
        """{puesto: 0 chico / 1 chica} segun la ropa con la que se creo el personaje."""
        result = {}
        for slot, seat in self.seats.items():
            try:
                result[slot] = int(character_gender(seat.appearance) == "Female")
            except (OSError, ValueError, KeyError):
                result[slot] = 0
        return result

    async def meeting(self, seat, identifier, body):
        session = self.session
        if session.mode != 5 or not session.started:
            return False
        genders = self.genders()
        if identifier == CS_MEETING_ORDER and not body:
            # 162 (0x0089cdb8): n | (puesto, orden dentro de su genero 0..3).
            records = []
            for gender in (0, 1):
                records += [(slot, index) for index, slot in enumerate(sorted(s for s, g in genders.items() if g == gender))]
            await self.deliver(self.members(), [(SC_MEETING_ORDER, bytes((len(records),)) + b"".join(bytes(r) for r in sorted(records)))])
            return True
        if identifier == CS_MEETING_CHOICE and len(body) == 1:
            choice = body[0]
            if choice != 0xFF and (choice not in genders or genders[choice] == genders[seat.slot]):
                return False
            state = session.mode_state
            state["choices"][seat.slot] = choice
            if state["sent"] or not set(self.seats) <= set(state["choices"]):
                return True
            # Todos eligieron: 166 (0x0089e3c7) con las parejas mutuas y los demas solos (regla propia).
            state["sent"] = True
            chosen, pairs = set(), []
            for a in sorted(self.seats):
                b = state["choices"].get(a)
                if a in chosen or b in chosen or b not in self.seats or state["choices"].get(b) != a:
                    continue
                chosen.update((a, b))
                pairs.append((a, b))
            pairs += [(s, 0xFF) for s in sorted(self.seats) if s not in chosen]
            await self.deliver(self.members(), [(SC_MEETING_PAIRS, bytes((len(pairs),)) + b"".join(bytes(p) for p in pairs))])
            return True
        return False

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
        extras = self._apply_title_award(self.session.result_extras)
        await self.deliver(self.members(), extras + [(81, result)])
        if self.on_change is not None:
            await self.on_change(self)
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
                        await self.deliver(self.members(), packets)
        except asyncio.CancelledError:
            pass
        except Exception as error:
            self.event("bots_error", room_id=self.id, detail=str(error))


class RoomRegistry:
    on_results = None
    on_title_award = None
    resolve_theme = None
    wallet = None

    def __init__(self, event=None):
        self.rooms = {}
        self.event = event or (lambda *args, **kwargs: None)
        # Jugadores del lobby que reciben la lista de salas (cuenta -> funcion de envio).
        self.listeners = {}
        self.entries = {}

    def create(self, session, owner):
        # El identificador mas bajo libre: en modo local la sala siempre es la 1, como antes.
        room_id = next((n for n in range(1, MAX_ROOMS + 1) if n not in self.rooms and n not in CLUB_ROOMS), None)
        if room_id is None:
            raise ValueError("No hay salas libres en el servidor")
        room = Room(room_id, session, owner, self.event)
        room.on_results = self.on_results
        room.on_change = self.refresh
        room.on_title_award = self.on_title_award
        room.resolve_theme = self.resolve_theme
        room.wallet = self.wallet
        room.start_lucky()
        self.rooms[room_id] = room
        return room

    # --- lista del lobby --------------------------------------------------------------------------
    async def listen(self, account, send):
        """CS_ROOMLIST_LISTEN: 95 vacia la lista del cliente y cada 96 añade una sala."""
        self.listeners[account] = send
        packets = [(SC_ROOMLIST_RENEW, b"")]
        packets += [(SC_ROOMLIST_INFO, room.list_entry()) for room in sorted(self.rooms.values(), key=lambda r: r.id)]
        await self._push({account: send}, packets)

    def stop(self, account, send=None):
        if account in self.listeners and (send is None or self.listeners[account] is send):
            del self.listeners[account]

    async def refresh(self, room):
        """Envia a quien mira la lista el cambio de una sala (96) o su cierre (97)."""
        if self.rooms.get(room.id) is room:
            entry = room.list_entry()
            if self.entries.get(room.id) == entry:
                return
            self.entries[room.id] = entry
            packet = (SC_ROOMLIST_INFO, entry)
        elif self.entries.pop(room.id, None) is not None:
            packet = (SC_ROOMLIST_DELETE, struct.pack("<I", room.id))
        else:
            return
        await self._push(dict(self.listeners), [packet])

    async def _push(self, targets, packets):
        for account, send in targets.items():
            try:
                for identifier, payload in packets:
                    await asyncio.wait_for(send(identifier, payload), SEND_TIMEOUT_S)
            except (ConnectionError, RuntimeError, OSError, asyncio.TimeoutError) as error:
                self.stop(account, send)
                self.event("roomlist_delivery_failed", account_id=account, detail=type(error).__name__)

    def get(self, room_id):
        return self.rooms.get(room_id)

    def room_of(self, account):
        return next((room for room in self.rooms.values() if room.seat_of(account) is not None), None)

    def leave(self, room, account):
        packets = room.leave(account)
        if not room.members():
            self.rooms.pop(room.id, None)
        return packets

    def listing(self):
        return [room.summary() for room in sorted(self.rooms.values(), key=lambda r: r.id)]
