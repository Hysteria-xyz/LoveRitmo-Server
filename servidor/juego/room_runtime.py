"""Estado de sala local recuperado de los receptores del cliente original.

Ver evidence/room-reconstruction-functions.json y room-reconstruction-findings.md.
Incluye puntuacion, chat y enlace con el historial local de resultados.
"""
import json
import secrets
import random
import time
import struct
import uuid
from pathlib import Path

GAMEINFO = struct.Struct("<BBI6BHHBBI")
# Modos con los botones de dos equipos (rojo 1 y azul 2, tabla 0x00d5d084): batalla en equipos (2),
# trampas en equipo (7), supervivencia (8), batalla de puntaje (12), baile 1:1 (16), escalera (21),
# Batalla Fam (22) y Equipo Pang Pang (25).
TEAM_MODES = (2, 7, 8, 12, 16, 21, 22, 25)
LADDER_TEAM_MAX = 4      # escalera del destino: como mucho 4 por equipo (0x0054023a)
# Modos cuyo 186 lleva el Beat ganado por el cliente (se suma al Beat del 81, con los topes de abajo).
BONUS_BEAT_MODES = (13, 15, 21, 25, 30)
# Reglas propias de la segunda tanda (el servidor original las decidia y el cliente no las trae):
NPC_JUDGES, NPC_WEIGHTS = (4, 3, 2, 1, 0), (40, 30, 18, 8, 4)   # Torneo (27): juicios del rival y su probabilidad
TOURNAMENT_MULT = {4: 1.0, 3: 0.75, 2: 0.5, 1: 0.25, 0: 0.0}      # factor por juicio para empatar en WOW vs WOW
BALANCE_STEP = 2         # la barra se mueve 2 por cada punto de juicio de diferencia (sin KO: entre 1 y 100)
STARS_START = 100        # Capturar WOW (23): cada jugador (humano o bot) empieza con 100 estrellas
TITLE_COUNT = 189        # Titulo arriba (14): ids de titletable
BOMB_PASS_S = 8.0        # Revientate bomba (4): sin nota del portador en este tiempo la bomba pasa
BOMB_RESPAWN_S = 2.0     # tras explotar, la bomba vuelve a salir pasado este tiempo
BOMB_PENALTY = 0.2       # la explosion quita el 20 % de la puntuacion
SURVIVAL_MISSES = 10     # Sobrevivencia (8): Miss seguidos para quedar eliminado
# Tercera tanda (reglas propias):
DUEL_NOTES = 4           # Batalla de puntaje (12): frases/compases de los duelistas por cruce (~5-6 s)
BPP_BEAT_WOWS = 5        # Mucho Beat (13): WOW acumulados para activar el tiempo de Beat
BPP_BEAT_NOTES = 12      # Mucho Beat (13): notas que dura el tiempo de Beat
FIGHT_NOTES = 30         # Baile 1:1 (16): notas del luchador que dura cada pelea
ROUND_WOW_RATIO = 0.5    # Rodolfo (20): la ronda se supera si al menos la mitad de las notas son WOW
MONSTER_HP = 250000      # Monstruo (30): vida por jugador y nivel (ninguna tabla del cliente la trae)
MONSTER_IDS = range(1, 5)        # MonsterInfo.slk: 4 jefes
MONSTER_LEVELS = range(1, 4)
MONSTER_CARD_BEAT = (50, 100, 200, 300)   # Beat de cada carta de premio
MONSTER_COST = {1: 100, 2: 500, 3: 1000}  # MonsterInfo.slk Cost_Easy/Normal/Hard (Beat por jugador)
MONSTER_HEARTS = 5                        # MonsterInfo.slk Cost_Heart: segunda carta sin ser el 1.º
# Ataques del jefe (regla propia): cada cuantas notas de la sala ataca segun su vida (>= 70 %,
# 30-70 %, < 30 %). El tipo es el del jefe (1 bomba, 2 notas, 3 caos, 4 oso polar).
MONSTER_ATTACK_EVERY = (40, 25, 15)
LADDER_BOXES = (10, 30, 50, 100)          # Escalera (21): Beat de las cajas de premio
LADDER_RUNG_BEATS = (5, 10, 15, 20)       # Escalera (21): Beat extra al colocar un peldano con el lapiz (regla propia)
LADDER_RUNGS = 72                          # 24 filas de 3 (constructor 0x0089baca)
FAM_ROUNDS = 3           # Batalla Fam: 3 rondas, gana quien llega a 2 victorias
# Modos con parejas (Fiesta de parejas = 3; el cliente muestra los cuatro botones de color en 3, 9, 15
# y 19, tabla 0x00d5d0a8). Cada pareja es un "equipo" 1..4 del byte +0xc del jugador (112 [slot][equipo])
# y el dueño solo puede empezar si cada pareja tiene exactamente dos jugadores (0x0053fe0f).
PAIR_MODES = (3, 9, 15, 19)
PAIR_TEAMS = (1, 2, 3, 4)
# Medidor de corazon de cada pareja (0..100): puntos por juicio del 147. El cliente no trae la tabla
# (la calculaba el servidor original): propuesta, ajustable. Al llegar a 100 la pareja gana un corazon.
GAUGE_POINTS = {4: 3, 3: 2, 2: 1}
# Parejas al ataque (15) y Salta salta (19) envian 186 y esperan un 187 con la pareja junta: el
# combo de WOW de pareja (15) y el salto sincronizado (19) solo salen si los dos van en el mismo 187.
# Si la jugada del compañero no llega en este tiempo se envia la que haya.
PAIR_FLUSH_S = 0.3
# Estado de la pareja en el 15 (0 normal, 1 tiempo de Beat, 2 tiempo de Beat especial). Lo decidia el
# servidor original y el cliente no trae la regla: propuesta, ajustable.
BEAT_TIME_WOWS = 7          # WOW de la pareja para entrar en tiempo de Beat (el medidor del cliente se llena con 7)
BEAT_TIME_NOTES = 16        # notas que dura
SPECIAL_PAIR_WOWS = 3       # WOW de los dos en la misma nota, seguidos, para el especial
BEAT_PER_PACKET_MAX = 20    # Beat que el cliente dice haber ganado en una nota (lo calcula el)
BONUS_BEAT_MAX = 500        # Beat extra por canción como mucho
# Salta salta: puntos por salto con exito (propuesta) y saltos seguidos para la fiebre (doble).
JUMP_POINTS = 100
JUMP_FEVER = 6


def encode_chat(body, character_name, slot=0, group=0):
    # 0x0040d222: tipo, grupo, slot, nombre fijo de 20 bytes, largo y texto. El slot elige sobre que
    # personaje sale el bocadillo: con 0 todo lo decia el dueño de la sala.
    if len(body) < 2 or body[0] not in (0, 1) or not 1 <= body[1] <= 120 or len(body) != body[1] + 2:
        raise ValueError("Chat invalido: tipo, longitud o texto fuera de rango")
    name = character_name.split(b"\0", 1)[0][:19].ljust(20, b"\0")
    return bytes((body[0], group, slot)) + name + body[1:]


class RoomSession:
    def __init__(self, catalog, mode=1, songs_path=None, character_name=b"Jugador", level=1, results=None, experience=1, room_name=b"Sala local", password=bytes(8), theme_id=0, bot_count=0, bot_profiles=None, account=1):
        self.account = account
        path = songs_path or Path(__file__).resolve().parents[2] / "evidence" / "songs.json"
        songs = json.loads(path.read_text(encoding="utf-8"))
        from servidor.juego.bots import validate_settings
        settings = validate_settings({"count": bot_count, **({"profiles": bot_profiles} if bot_profiles is not None else {})})
        self.bot_count = settings["count"]
        self.bots = {slot: profile for slot, profile in enumerate(settings["profiles"][:self.bot_count], 1)}
        self.teams = dict.fromkeys(range(self.bot_count + 1), 0)
        self.rng = random.Random(secrets.randbits(64))
        self.bot_clock = None
        self.bot_step = 0
        self.bot_combos = dict.fromkeys(self.bots, 0)
        self.bot_wows = dict.fromkeys(self.bots, 0)
        self.bot_scores = {slot: 0 for slot in range(1, self.bot_count + 1)}
        self.songs = {int(song["ID"]): song for song in songs
                      if catalog and f"0:{song['ID']}" in catalog.entries}
        self.song_id = 2124 if 2124 in self.songs else next(iter(self.songs), None)
        self.seed = secrets.randbelow(0x7ffffffe) + 1
        self.started = False
        self.room_mode = mode
        self.room_name = room_name.split(b"\0", 1)[0][:19]
        self.password = password
        self.theme_id = theme_id
        self.mode = mode
        self.request = None
        self.character_name = character_name
        self.level = level
        self.experience = experience
        self.results = results
        # Jugadores humanos por slot. El creador ocupa el 0; los bots, 1..bot_count; quien se une
        # en multijugador recibe el primer slot libre.
        self.humans = {0: {"account": account, "name": character_name, "level": level, "experience": experience}}
        self.scores = {0: 0}
        self.human_combos = {0: 0}
        self.judgement_counts = {0: 0}
        if mode in PAIR_MODES:
            self.teams[0] = 1
        # Estado de cada pareja durante la partida: {equipo: {"gauge": 0..100, "hearts": n, ...}}.
        self.pair_state = {}
        # Jugadas de los modos 15/19 a la espera del compañero: {equipo: {"key", "records", "since"}}.
        self.pending = {}
        self.pair_beat = {}
        self.round_state = {}
        # Estado propio de cada modo durante la partida (estrellas, bomba, rival, votos...).
        self.mode_state = {}
        # Jefe elegido por el dueño para Derrota al monstruo (2024/2025): (id, nivel).
        self.monster = (1, 1)
        # Paquetes de la ultima peticion que solo debe recibir quien la hizo (los reparte rooms.py).
        self.only_sender = []
        # Corazones que cobrar (puesto, cantidad): los cobra rooms.py con el monedero del servidor.
        self.heart_charges = []
        # Paquetes que van antes del 81 (por ejemplo el ganador del titulo).
        self.result_extras = []
        self.match_id = None
        self.final_result = None
        self.started_at = None
        self.played_s = 0.0
        self.rewards = {}
        if self.song_id is not None:
            # 18 bytes del emisor 0x00531e78; selector 0 = cancion concreta.
            self.request = struct.pack("<BBI6BHHBB", mode, 1, self.song_id,
                                       1, 1, 1, 0, 0, 0, 70, 310, 0, 0)

    # 8 plazas, como las listas del cliente (arrays de 8 por puesto; 4 parejas en los modos de pareja).
    CAPACITY = 8

    @property
    def score(self):
        return self.scores.get(0, 0)

    @property
    def judgements(self):
        return self.judgement_counts.get(0, 0)

    def occupied(self):
        return set(self.humans) | set(self.bots)

    def free_slot(self):
        return next((slot for slot in range(self.CAPACITY) if slot not in self.occupied()), None)

    def add_human(self, slot, account, name, level, experience):
        if slot in self.occupied() or not 0 <= slot < self.CAPACITY:
            raise ValueError("Slot ocupado o fuera de la sala")
        if self.started:
            raise ValueError("La partida ya empezó")
        self.humans[slot] = {"account": account, "name": name, "level": level, "experience": experience}
        self.scores[slot] = 0
        self.human_combos[slot] = 0
        self.judgement_counts[slot] = 0
        # En los modos por equipos quien entra va al equipo con menos gente.
        members = [team for team in self.teams.values() if team]
        if self.mode in PAIR_MODES:
            self.teams[slot] = self.free_pair(slot)
        else:
            self.teams[slot] = (1 if members.count(1) <= members.count(2) else 2) if self.mode in TEAM_MODES else 0

    def pair_members(self, team, exclude=None):
        return [s for s in self.humans if s != exclude and self.teams.get(s) == team]

    def free_pair(self, slot):
        """Primero completa una pareja a medias; si no hay, la primera vacia (0 si estan todas)."""
        sizes = {team: len(self.pair_members(team, slot)) for team in PAIR_TEAMS}
        return next((t for t in PAIR_TEAMS if sizes[t] == 1), next((t for t in PAIR_TEAMS if sizes[t] == 0), 0))

    def assign_pairs(self):
        """Al pasar a un modo con parejas: de dos en dos por orden de puesto. Los bots quedan fuera (0)."""
        for index, slot in enumerate(sorted(self.humans)):
            self.teams[slot] = PAIR_TEAMS[index // 2] if index // 2 < len(PAIR_TEAMS) else 0
        for slot in self.bots:
            self.teams[slot] = 0
        return [(112, bytes((slot, self.teams[slot]))) for slot in sorted(self.humans)]

    def pairs_ready(self):
        teams = [self.teams.get(slot, 0) for slot in self.humans]
        if self.mode == 19:
            # Salta salta se puede jugar solo y con equipos de uno; el juego comprueba que una pareja
            # sea chico y chica antes de enviar el 42 (JUMPJUMP_START_ERRMSG, 0x005402c2).
            return bool(teams) and 0 not in teams and all(teams.count(team) <= 2 for team in teams)
        return len(teams) >= 2 and 0 not in teams and all(teams.count(team) == 2 for team in set(teams))

    def remove_human(self, slot):
        self.humans.pop(slot, None)
        self.scores.pop(slot, None)
        self.human_combos.pop(slot, None)
        self.judgement_counts.pop(slot, None)
        self.teams.pop(slot, None)

    def slot_score(self, slot):
        return self.scores[slot] if slot in self.humans else self.bot_scores.get(slot, 0)

    def info(self):
        if self.request is None:
            return None
        # El receptor 0x0054438b lee 18 bytes de configuracion y un uint32 adicional.
        # La cola corresponde a una opcion de sala no implementada; 0 toma su rama normal.
        return self.request + struct.pack("<I", 0)

    def change(self, body):
        if len(body) != 18:
            raise ValueError("CS_SEND_GAMEINFO debe contener 18 bytes")
        if self.request is None:
            raise ValueError("No hay canciones jugables con cabecera recuperada")
        if self.started:
            raise ValueError("No se puede cambiar la canción durante la partida")
        requested_song = struct.unpack_from("<I", body, 2)[0]
        data = bytearray(body)
        # 0/1 son selectores de la interfaz, no claves validas de MusicTable.
        if requested_song in (0, 1, 0xffffffff):
            requested_song = secrets.choice(tuple(self.songs))
        if requested_song not in self.songs:
            raise ValueError(f"Cancion no disponible en el catalogo local: {requested_song}")
        struct.pack_into("<I", data, 2, requested_song)
        self.request = bytes(data)
        self.song_id = requested_song
        self.mode = body[0]
        return self.info()

    def start(self):
        if self.song_id is None:
            return [(43, b"\x02")]
        if self.started:
            raise ValueError("La partida ya empezó")
        if self.mode in PAIR_MODES and not self.pairs_ready():
            # El cliente ya lo comprueba antes de enviar el 42 (WAITROOM_COUPLE_NOT_READY).
            return [(43, b"\x02")]
        if self.mode in TEAM_MODES:
            for s in sorted(self.occupied()):
                if self.teams.get(s, 0) not in (1, 2):
                    occupied = self.occupied()
                    t1 = sum(1 for k in occupied if self.teams.get(k) == 1)
                    t2 = sum(1 for k in occupied if self.teams.get(k) == 2)
                    self.teams[s] = 1 if t1 <= t2 else 2
        if self.mode in (12, 16) and not all(self.team_lists()):
            # Duelos rojo contra azul: hace falta al menos uno en cada equipo (un equipo vacio deja al
            # luchador en 0xFF en el cliente).
            return [(43, b"\x02")]
        self.pair_state = ({team: {"gauge": 0, "hearts": 0, "state": 0, "wows": 0, "left": 0, "together": 0, "streak": 0}
                            for team in set(self.teams[s] for s in self.humans)} if self.mode in PAIR_MODES else {})
        self.pending = {}
        self.pair_beat = {}
        # Estado de los modos con rondas o con un final propio (20 y 22).
        self.round_state = {"ready": set(), "done": set(), "points": {1: 0, 2: 0}, "wins": {1: 0, 2: 0},
                            "round": 0, "finale": False}
        self.mode_state = self.new_mode_state()
        self.result_extras = []
        extra = []
        if self.mode == 30:
            # Vida del jefe: solo la escribe el 2025 sub 3 (0x0053c3c4); sin el queda sin iniciar.
            extra = [(2025, struct.pack("<BII", 3, self.mode_state["hp"], 0))]
        self.seed = secrets.randbelow(0x7ffffffe) + 1
        self.bot_scores = dict.fromkeys(self.bot_scores, 0)
        self.bot_clock = None
        self.bot_step = 0
        self.bot_combos = dict.fromkeys(self.bots, 0)
        self.bot_wows = dict.fromkeys(self.bots, 0)
        self.started = True
        self.scores = dict.fromkeys(self.humans, 0)
        self.human_combos = dict.fromkeys(self.humans, 0)
        self.judgement_counts = dict.fromkeys(self.humans, 0)
        self.match_id = uuid.uuid4().hex
        self.final_result = None
        self.started_at = time.monotonic()
        # 0x00538116 confirma; 0x0053e3ed comienza la carga con la cancion sincronizada.
        return [(43, b"\x01"), *extra, (44, b"")]

    def abandon(self):
        """Partida que nadie termino: vuelve a la sala de espera sin guardar resultados."""
        self.started = False
        self.pending = {}
        self.started_at = None

    def add_score(self, slot, delta, judged=True):
        self.scores[slot] = min(0xffffffff, self.scores[slot] + delta)
        self.judgement_counts[slot] += int(judged)
        return self.scores[slot]

    def judgement(self, body, bonus=False, slot=0):
        expected = 5 if bonus else 18
        if len(body) != expected or not self.started:
            raise ValueError("Puntuacion fuera de una partida o con longitud invalida")
        # 0x00802606 asigna el total recibido; el cliente envia incrementos. El primer byte es el
        # slot del jugador, como en los juicios de los bots.
        total = self.add_score(slot, struct.unpack_from("<I", body)[0], not bonus)
        return bytes((slot,)) + struct.pack("<I", total) + body[4:]

    def finish(self):
        if self.final_result is not None:
            return self.final_result
        if not self.started:
            raise ValueError("No hay partida iniciada para terminar")
        # Receptor 0x00860284: cabecera 27 bytes y un registro de jugador de 78 bytes: slot en 0,
        # puntuacion en 1, Exp ganada (int16) en 5 y Beat ganado (int16) en 7. El byte 69 es una pieza
        # de puzzle y el uint32 en 70 puntos de gremio: a cero, o el cliente muestra premios falsos.
        from servidor.juego.rewards import MIN_REWARD_S, song_rewards
        self.played_s = time.monotonic() - self.started_at if self.started_at is not None else 0.0
        header = bytearray(27)
        header[26] = len(self.humans) + self.bot_count
        everyone = [self.scores[slot] for slot in self.humans] + list(self.bot_scores.values())
        self.rewards = {}
        players = bytearray()
        for slot, human in sorted(self.humans.items()):
            player = bytearray(78)
            player[0] = slot
            struct.pack_into("<I", player, 1, self.scores[slot])
            if self.played_s >= MIN_REWARD_S:
                rank = 1 + sum(score > self.scores[slot] for score in everyone)
                self.rewards[slot] = song_rewards(self.scores[slot], rank, len(self.humans))
                if self.mode in BONUS_BEAT_MODES and self.pair_beat.get(slot):
                    # Beat de los tiempos de Beat: el cliente lo suma a su saldo con el resto del 81.
                    experience, beat = self.rewards[slot]
                    self.rewards[slot] = (experience, min(32767, beat + self.pair_beat[slot]))
                struct.pack_into("<hh", player, 5, *self.rewards[slot])
            players.extend(player)
        for slot, score in self.bot_scores.items():
            record = bytearray(78)
            record[0] = slot
            struct.pack_into("<I", record, 1, score)
            players.extend(record)
        self.final_result = bytes(header + players)
        if self.mode == 14 and not self.mode_state.get("winner_sent"):
            # Ganador del titulo antes del 81 (0x008c4952; 255 = nadie).
            self.mode_state["winner_sent"] = True
            self.result_extras = [(187, struct.pack("<HBB", 14, 4, self.title_winner()))]
        if self.results is not None:
            for slot, human in self.humans.items():
                match = self.match_id if slot == 0 else f"{self.match_id}-{slot}"
                self.results.save(match, self.song_id, self.mode, self.scores[slot], self.judgement_counts[slot], human["account"])
        self.started = False
        return self.final_result

    def bot_join_packets(self, appearance):
        from servidor.comun.protocol import encode_room_player
        packets = []
        from servidor.juego.progression import LEVEL_XP
        for slot, profile in self.bots.items():
            packets.append((34, encode_room_player(1000 + slot, profile["name"].encode("cp1252"), profile["appearance"], slot=slot, level=profile["level"], experience=LEVEL_XP[profile["level"]])))
            packets.append((41, struct.pack("<BBI", 1, slot, 1000 + slot)))
        return packets

    def couple_judgement(self, slot, body):
        """147 [u16 nota][u32 puntos][u16 carril][u8 juicio][f32] -> cuerpo del 148 (receptor 0x00884bfe):
        u16 nota | u8 n1 | n1 x (u8 pareja, u32 puntos de la pareja, u16 medidor 0..100, i16 corazones)
        | u8 n2 | n2 x (u8 slot, u32 TOTAL, u16 carril, u8 juicio, f32). El cliente asigna el total
        (0x00802606): en estos modos su propia puntuacion solo cambia con el 148."""
        if len(body) != 13 or not self.started:
            raise ValueError("Juicio de pareja fuera de una partida o con longitud invalida")
        note, value = struct.unpack_from("<HI", body)
        total = self.add_score(slot, value)
        pairs = b""
        team = self.teams.get(slot, 0)
        state = self.pair_state.get(team)
        if state is not None:
            points = min(0xffffffff, sum(self.scores.get(s, 0) for s in self.pair_members(team)))
            state["gauge"] = min(100, state["gauge"] + GAUGE_POINTS.get(body[8], 0))
            # Con 100 el cliente lanza el baile del corazon; despues el medidor vuelve a empezar.
            pairs = struct.pack("<BIHh", team, points, state["gauge"], min(state["hearts"], 0x7fff))
            if state["gauge"] >= 100:
                state["hearts"] += 1
                state["gauge"] = 0
        return (struct.pack("<HB", note, 1 if pairs else 0) + pairs + bytes((1, slot))
                + struct.pack("<I", total) + body[6:])

    def score_packets(self, body, bonus=False, slot=0):
        packet = 75 if bonus else 73
        replies = [(packet, self.judgement(body, bonus=bonus, slot=slot))]
        return replies

    def assign_teams(self):
        slots = list(self.teams)
        self.rng.shuffle(slots)
        first = self.rng.choice((1, 2))
        self.teams = {slot: 1 + ((index + first - 1) % 2) for index, slot in enumerate(slots)}
        return [(112, bytes((slot, self.teams[slot]))) for slot in sorted(self.teams)]

    def team_score(self, slot, score, tail, mark=0):
        # 0x8b4b63 (29 bytes): slot | u32 total | u16 x | i16 carril | u16 | u8 juicio | f32 | u32 puntos rojo
        # | u32 puntos azul | u16 combo rojo | u16 combo azul | u8 marca (la trampa en el modo 7, 0x8cdc3d).
        totals = [sum(self.slot_score(s) for s, team in self.teams.items() if team == t) for t in (1, 2)]
        combos = [min(65535, sum(self.human_combos.get(s, 0) + self.bot_combos.get(s, 0)
                                 for s, team in self.teams.items() if team == t)) for t in (1, 2)]
        return bytes((slot,)) + struct.pack("<I", score) + tail[:11] + struct.pack("<IIHHB", *[min(0xffffffff,t) for t in totals], *combos, mark)

    def monster_score(self, slot, score, dance, judge, moment, flag=0):
        # SC_SEND_GAMEMODE: uint16 modo, subcomando 1, cantidad, registros de 32 bytes (+ m puestos
        # atacados, aqui 0); receptor 0x8f11fe. El cliente toma la vida de cada registro: daño en 22 y
        # vida maxima en 26 (vida = maxima - daño, 0x008f12ea). Con vida 0 al acabar la cancion gana.
        hp = self.mode_state.get("hp", 0) if self.mode == 30 else 0
        damage = min(hp, sum(self.scores.get(s, 0) for s in self.humans))
        attack, targets, combo = 0, (), 0
        if self.mode == 30:
            attack, targets, combo = self.monster_turn(judge, dance, hp - damage)
        record = bytearray(32)
        record[0] = slot
        struct.pack_into("<I", record, 1, score)
        struct.pack_into("<h", record, 8, dance)
        record[12] = judge
        struct.pack_into("<f", record, 13, moment)
        record[20] = flag
        struct.pack_into("<II", record, 22, damage, hp)
        # 21 racha de WOW de la sala (multiplo de 5 = ataque combinado contra el jefe), 30 ataque del
        # jefe y 31 cuantos puestos ataca, seguidos de esos puestos (0x008f130a).
        record[21] = combo % 256
        record[30] = attack
        record[31] = len(targets)
        return struct.pack("<HBB", 30, 1, 1) + record + bytes(targets)

    def monster_turn(self, judge, dance, left):
        """Racha de WOW de la sala y ataque del jefe. El cliente solo aplica el ataque en un registro con
        baile distinto de -1: si la nota no lo trae, el ataque espera a la siguiente."""
        state = self.mode_state
        state["combo"] = state.get("combo", 0) + 1 if judge == 4 else 0
        hp = state.get("hp", 0)
        if hp <= 0 or left <= 0:
            state["pending"] = None
            return 0, (), state["combo"]
        phase = 0 if left >= 0.7 * hp else 1 if left >= 0.3 * hp else 2
        state["notes"] = state.get("notes", 0) + 1
        if state.get("pending") is None and state["notes"] >= MONSTER_ATTACK_EVERY[phase]:
            state["notes"] = 0
            humans = sorted(self.humans)
            # Enfadado o normal: un jugador al azar; loco: todos.
            targets = tuple(humans) if phase == 2 else (self.rng.choice(humans),)
            state["pending"] = (self.monster[0], targets)
        if state.get("pending") is None or dance == -1:
            return 0, (), state["combo"]
        attack, targets = state["pending"]
        state["pending"] = None
        return attack, targets, state["combo"]

    def monster_request(self, body, slot, master):
        """2024 -> 2025: datos del jefe (sub 1, solo a quien pregunta) o eleccion del dueño (sub 2, a todos)."""
        if body == b"\x01":
            return [(2025, struct.pack("<BHB", 1, *self.monster))]
        if len(body) == 4 and body[0] == 2 and slot == master and not self.started:
            monster, level = struct.unpack_from("<HB", body, 1)
            if monster in MONSTER_IDS and level in MONSTER_LEVELS:
                self.monster = (monster, level)
                return [(2025, struct.pack("<BBHB", 2, 1, monster, level))]
        raise ValueError("Petición de monstruo inválida")

    def monster_card(self, sub, body, slot):
        """186 {30, 4|5, carta} -> 187: carta de premio. El cliente lee lista[carta - 1] sin comprobar
        (0x007a3097): la carta siempre 1..8. Sub 4 = primera carta, sub 5 = segunda."""
        state = self.mode_state
        if state.get("hp") is None or sum(self.scores.get(s, 0) for s in self.humans) < state["hp"]:
            raise ValueError("Cartas de premio sin haber vencido al jefe")
        taken = state["cards"].setdefault(sub, {})
        if slot not in taken:
            free = [card for card in range(1, 9) if card not in taken.values()]
            card = body[3] if body[3] in free else free[0]
            beat = self.rng.choice(MONSTER_CARD_BEAT)
            if sub == 5 and any(self.scores.get(s, 0) > self.scores.get(slot, 0) for s in self.humans):
                # Segunda carta: gratis para el 1.º; los demas pagan corazones (0x008f25fa).
                self.heart_charges.append((slot, MONSTER_HEARTS))
            taken[slot] = card
            state["prizes"][(sub, slot)] = beat
            self.pair_beat[slot] = min(BONUS_BEAT_MAX, self.pair_beat.get(slot, 0) + beat)
        card = taken[slot]
        # u8 ok | u8 puesto | u32 premio | u8 carta | u8 tipo (1 = Beat, propuesta).
        return [(187, struct.pack("<HBBBIBB", 30, sub, 1, slot, state["prizes"][(sub, slot)], card, 1))]

    def mode_score(self, body, slot=0):
        if len(body) < 3 or not self.started:
            raise ValueError("Puntuación de modo fuera de partida")
        mode, = struct.unpack_from("<H", body)
        sub = body[2]
        if mode != self.mode:
            raise ValueError(f"Modo distinto del de la sala: {mode}")
        if mode in (13, 17, 18, 20, 21, 22):
            return self.round_mode_score(mode, sub, body, slot)
        handler = {12: self.ace_score, 14: self.title_score, 16: self.dance_fighter_score, 23: self.wow_fighter_score,
                   25: self.team_pang_score, 27: self.tournament_score}.get(mode)
        if handler is not None:
            return handler(sub, body, slot)
        if mode == 30 and sub in (4, 5) and len(body) == 4:
            # 0x008eeee5/0x008eefb2 -> 187 sub 4/5: u8 ok | u8 puesto | u32 | u8 carta | u8 tipo (0x008f252c).
            return self.monster_card(sub, body, slot)
        if sub != 1:
            raise ValueError(f"Subcomando de modo no implementado: {mode}/{sub}")
        if mode == 29:
            # 0x8ea3e8 copia el registro de 21 bytes: insertar slot en +3.
            if len(body) != 20:
                raise ValueError("Juicio WOW debe tener 20 bytes")
            delta, = struct.unpack_from("<I",body,7)
            total = self.add_score(slot, delta)
            response = bytearray(body[:3] + bytes((slot,)) + body[3:])
            struct.pack_into("<I",response,8,total)
            return [(187,bytes(response))]
        if mode == 30:
            if len(body) != 20:
                raise ValueError("Juicio Monster debe tener 20 bytes")
            delta, = struct.unpack_from("<I",body,3)
            dance, = struct.unpack_from("<h",body,10)
            judge, moment = body[14], struct.unpack_from("<f",body,15)[0]
            if judge not in (0,1,2,3,4,255):
                raise ValueError("Juicio Monster inválido")
            total = self.add_score(slot, delta)
            return [(187,self.monster_score(slot,total,dance,judge,moment,body[19]))]
        if mode == 15:
            # 0x0088f369: u16 15 | u8 1 | u32 puntos | u16 A | u16 carril | u16 nota | u8 juicio | f32 | u16 Beat nuevo
            if len(body) != 20 or body[13] not in (0, 1, 2, 3, 4, 255):
                raise ValueError("Juicio de Parejas al ataque inválido")
            value, = struct.unpack_from("<I", body, 3)
            note, beat = struct.unpack_from("<H", body, 11)[0], struct.unpack_from("<H", body, 18)[0]
            self.add_score(slot, value)
            self.pair_beat[slot] = min(BONUS_BEAT_MAX, self.pair_beat.get(slot, 0) + min(beat, BEAT_PER_PACKET_MAX))
            return self.queue_pair(slot, note, (body[7:11], body[13], body[14:18]))
        if mode == 19:
            # 0x00888cf3: u16 19 | u8 1 | u16 movimiento | u16 0 | u8 exito | f32 0 | u8 ronda 1..3
            if len(body) != 13 or body[7] not in (0, 1) or body[12] not in (1, 2, 3):
                raise ValueError("Salto inválido")
            return self.queue_pair(slot, None, (struct.unpack_from("<H", body, 3)[0], body[7]))
        raise ValueError(f"Puntuación aún no reconstruida para modo {mode}")

    def round_mode_score(self, mode, sub, body, slot):
        """Modos cuyo 187 es el 186 con el puesto delante y el total en lugar de los puntos de la nota
        (el cliente asigna ese total, 0x00802606), mas sus mensajes de carga, rondas y final."""
        def relay(size, extra=b""):
            # u16 modo | u8 sub | u8 puesto | u32 total | lo que sigue a los puntos en el 186.
            if len(body) < size:
                raise ValueError(f"Juicio del modo {mode} demasiado corto")
            total = self.add_score(slot, struct.unpack_from("<I", body, 3)[0])
            return body[:3] + bytes((slot,)) + struct.pack("<I", total) + body[7:size] + extra
        if mode in (17, 18):
            # Sin parar (0x008a2f7b): sub 1 de 16 bytes; 187 sub 1 de 20 con 12 ceros (0x008a3c21).
            if sub == 1 and len(body) == 16:
                total = self.add_score(slot, struct.unpack_from("<I", body, 3)[0])
                return [(187, struct.pack("<HBBI", mode, 1, slot, total) + bytes(12))]
            if sub == 2 and len(body) == 5:
                # Maximo propio para los resultados (0x008a3d49).
                return [(187, struct.pack("<HBB", mode, 2, slot) + body[3:5])]
        elif mode == 13:
            if sub == 1 and len(body) == 3:
                # Al cargar: cuantos jugadores hay (0x00873c39; si es 1, el cliente da 0 Beat en 0x00873145).
                return [(187, struct.pack("<HBB", 13, 1, len(self.occupied())))]
            if sub == 2 and len(body) == 20 and body[13] in (0, 1, 2, 3, 4, 255):
                # 0x00876af3 (22 bytes): ... | u8 tiempo de Beat (1 activo, 0 inactivo) | u16 Beat acumulado.
                beat, = struct.unpack_from("<H", body, 18)
                self.pair_beat[slot] = min(BONUS_BEAT_MAX, self.pair_beat.get(slot, 0) + min(beat, BEAT_PER_PACKET_MAX))
                beat_time = self.bpp_step(body[13])
                return [(187, relay(18, bytes((beat_time,)) + struct.pack("<H", self.pair_beat[slot])))]
        elif mode == 20:
            if sub == 1 and len(body) == 18:
                self.round_state["notes"] = self.round_state.get("notes", 0) + 1
                self.round_state["wows"] = self.round_state.get("wows", 0) + (body[13] == 4)
                return [(187, relay(18))]
            if sub == 2 and len(body) == 4:
                # Veredicto de la ronda que pide el dueño: superada si al menos ROUND_WOW_RATIO de las notas
                # de todos desde el veredicto anterior fueron WOW (regla propia).
                notes, wows = self.round_state.pop("notes", 0), self.round_state.pop("wows", 0)
                passed = int(notes > 0 and wows >= ROUND_WOW_RATIO * notes)
                return [(187, struct.pack("<HBBB", 20, 2, body[3], passed))]
            if sub == 3 and len(body) == 3:
                return [(187, struct.pack("<HBB", 20, 3, 0))]
            if sub == 5 and len(body) == 3:
                # Secuencia final: una sola vez por partida, para todos.
                if self.round_state.get("finale"):
                    return []
                self.round_state["finale"] = True
                return [(187, struct.pack("<HB", 20, 5))]
        elif mode == 21:
            if sub == 1 and len(body) == 3:
                return self.ladder_intro(slot)
            if sub == 5 and len(body) >= 18:
                if body[13] == 4:
                    self.mode_state["wows"][slot] = self.mode_state["wows"].get(slot, 0) + 1
                return [(187, relay(18))]
            if sub == 2 and len(body) == 8:
                return self.ladder_rung(body, slot)
            if sub == 4 and len(body) == 3:
                return self.ladder_result(slot)
            if sub == 6 and len(body) == 3:
                # Empieza la ronda 2: el cliente no espera respuesta.
                return []
        elif mode == 22:
            return self.fam_score(sub, body, slot)
        raise ValueError(f"Subcomando de modo no implementado: {mode}/{sub}")

    def ladder_places(self):
        """Casillas de la escalera: rojo a la izquierda (0..3) y azul a la derecha (4..7), al azar."""
        places = {}
        for team, start in ((1, 0), (2, 4)):
            members = sorted(s for s in self.occupied() if self.teams.get(s) == team)[:4]
            for slot, place in zip(members, self.rng.sample(range(start, start + 4), len(members))):
                places[slot] = place
        return places

    def ladder_intro(self, slot):
        """187 sub 1 (0x0089a3c9): casillas de todos. Crea los avatares cada vez: una vez por cliente."""
        state = self.mode_state
        if slot in state["intro"]:
            return []
        state["intro"].add(slot)
        places = sorted(state["places"].items())
        return [(187, struct.pack("<HBB", 21, 1, len(places)) + b"".join(bytes(p) for p in places))]

    def ladder_rung(self, body, slot):
        """186 {21, 2, op, a, b, c, d}: poner (op 0) o quitar (op 1) un peldaño gastando un WOW. El cliente
        queda bloqueado hasta el 187 sub 2 (solo a quien lo pidio); el 187 sub 3 lo ven todos."""
        state = self.mode_state
        op, a, b, c, d = body[3:8]
        refuse = [(187, struct.pack("<HBB", 21, 2, 0))]
        row, odd = divmod(a - 1 - b, 2)
        team = self.teams.get(slot)
        # Peldaño i: fila r = i // 3, columna b = i % 3, a = c = 2r + 1 + b, d = b + 1 (0x0089bba3).
        valid = (op in (0, 1) and c == a and d == b + 1 and 0 <= b <= 2 and not odd and 0 <= row < 24
                 and (team == 1 and row < 12 or team == 2 and row >= 12) and state["wows"].get(slot, 0) > 0)
        index = row * 3 + b
        if not valid or state["rungs"][index] == (op == 0):
            self.only_sender = refuse
            return []
        state["rungs"][index] = op == 0
        state["wows"][slot] -= 1
        bonus_type = 1 if op == 0 else 0
        bonus_value = self.rng.choice(LADDER_RUNG_BEATS) if bonus_type else 0
        if bonus_value:
            self.pair_beat[slot] = min(BONUS_BEAT_MAX, self.pair_beat.get(slot, 0) + bonus_value)
        self.only_sender = [(187, struct.pack("<HBB", 21, 2, 1))]
        # puesto | desconectado | a b c d | tipo de bonus (1 = Beat, 0x89a1fc) | u16 valor
        return [(187, struct.pack("<HBBB", 21, 3, slot, op) + bytes((a, b, c, d, bonus_type)) + struct.pack("<H", bonus_value))]

    def ladder_paths(self):
        """Recorrido de la escalera: de cada casilla izquierda (carril p) a la derecha (4 + carril)."""
        state = self.mode_state
        by_a = {}
        for index, on in enumerate(state["rungs"]):
            if on:
                row, col = divmod(index, 3)
                by_a.setdefault(2 * row + 1 + col, []).append(col)
        paths = []
        for start in range(4):
            lane = start
            for a in range(1, 50):
                for col in by_a.get(a, ()):
                    if lane in (col, col + 1):
                        lane = col + 1 if lane == col else col
                        break
            paths.append((start, 4 + lane))
        return paths

    def ladder_result(self, slot):
        """186 {21, 4} -> 187 sub 4 (0x00899bc3), una vez por cliente: el cliente suma el bonus cada vez."""
        state = self.mode_state
        if slot in state["shown"]:
            return []
        state["shown"].add(slot)
        if state["result"] is None:
            owner = {place: s for s, place in state["places"].items()}
            records = []
            for start, end in self.ladder_paths():
                kinds = [1 if place in owner else 2 for place in (start, end)]
                bonus = 0
                if sorted(kinds) == [1, 2]:
                    player, box = (start, end) if kinds[0] == 1 else (end, start)
                    bonus = state["boxes"][box]
                    winner = owner[player]
                    self.pair_beat[winner] = min(BONUS_BEAT_MAX, self.pair_beat.get(winner, 0) + bonus)
                records.append(bytes((start, kinds[0], end, kinds[1], bonus)))
            state["result"] = struct.pack("<HBB", 21, 4, len(records)) + b"".join(records)
        self.only_sender = [(187, state["result"])]
        return []

    def bpp_step(self, judge):
        """Ciclo de tiempo de Beat en Mucho Beat (13): tras BPP_BEAT_WOWS WOW se activa BPP_BEAT_NOTES notas."""
        state = self.mode_state
        if not state:
            return 0
        if state["beat_time"]:
            state["left"] -= 1
            if state["left"] <= 0:
                state["beat_time"] = 0
        elif judge == 4:
            state["wows"] += 1
            if state["wows"] >= BPP_BEAT_WOWS:
                state.update(beat_time=1, wows=0, left=BPP_BEAT_NOTES)
        return state["beat_time"]

    def team_lists(self):
        """Puestos de rojo (1) y azul (2) por orden, como los ordena el cliente; como mucho 4 por equipo."""
        return [sorted(s for s in self.occupied() if self.teams.get(s) == team)[:4] for team in (1, 2)]

    def new_mode_state(self):
        if self.mode == 30:
            monster, level = self.monster
            return {"hp": MONSTER_HP * level * max(1, len(self.humans)), "cards": {}, "prizes": {},
                    "combo": 0, "notes": 0, "pending": None}
        if self.mode == 21:
            places = self.ladder_places()
            boxes = {place: self.rng.choice(LADDER_BOXES) for place in range(8) if place not in places.values()}
            return {"places": places, "boxes": boxes, "rungs": [False] * LADDER_RUNGS, "wows": {},
                    "intro": set(), "shown": set(), "result": None}
        if self.mode == 13:
            return {"beat_time": 0, "wows": 0, "left": 0}
        if self.mode == 12:
            red, blue = self.team_lists()
            return {"red": red, "blue": blue, "duel": 0, "notes": 0, "points": {1: 0, 2: 0}, "wins": {1: 0, 2: 0},
                    "combo": {}, "cycles": 1, "rostered": False, "clock_synced": False, "client_round": 0,
                    "wait_for_round": None, "wait_deadline": 0.0}
        if self.mode == 16:
            return {"notes": 0, "points": {1: 0, 2: 0}, "wins": {1: 0, 2: 0}}
        if self.mode == 27:
            return {"npc": 0, "balance": 50, "last_npc": 2, "mision": 0, "last_base": 5000}
        if self.mode == 25:
            return {team: {"state": 0, "wows": 0, "left": 0, "streak": 0} for team in (1, 2)}
        if self.mode == 23:
            return {
                "stars": {slot: STARS_START for slot in self.occupied()},
                "last_judge": {},
                "charged": {},
                "credit": {},
                "bot_gauge": {},
                "bot_fever": {},
                "last": {},
                "intro": set(),
            }
        if self.mode == 14:
            return {"title": self.rng.randint(1, TITLE_COUNT), "votes": {}, "wows": {}}
        if self.mode == 4:
            return {"carrier": None, "since": time.monotonic(), "exploded": None}
        if self.mode == 8:
            return {"misses": {}, "out": set()}
        if self.mode == 5:
            return {"choices": {}, "sent": False}
        return {}

    def ace_roster_packet(self, cumulative=False):
        state = self.mode_state
        pairs = [(s, i + 1) for team in (state["red"], state["blue"]) for i, s in enumerate(team)]
        totals = (
            [min(0xffffffff, sum(self.slot_score(s) for s in team)) for team in (state["red"], state["blue"])]
            if cumulative
            else [min(0xffffffff, state["points"][1]), min(0xffffffff, state["points"][2])]
        )
        return (187, struct.pack("<HBIIB", 12, 1, *totals, len(pairs)) + b"".join(bytes(p) for p in pairs))

    def _ace_cycle_slots(self):
        state = self.mode_state
        cycle_len = max(len(state["red"]), len(state["blue"]))
        if not cycle_len:
            return 0, None, None
        idx = state["duel"] % cycle_len
        # Con equipos desiguales el equipo corto repite duelista (rota) para que nadie duele sin rival.
        return (
            cycle_len,
            state["red"][idx % len(state["red"])] if state["red"] else None,
            state["blue"][idx % len(state["blue"])] if state["blue"] else None,
        )

    def _close_ace_duel(self, wait_client=False, next_duel=None):
        state = self.mode_state
        red, blue = state["points"][1], state["points"][2]
        result = 1 if red > blue else 2 if blue > red else 0
        if result:
            state["wins"][result] += 1
        duel = state["duel"] + 1 if next_duel is None else next_duel
        state.update(duel=duel, notes=0, points={1: 0, 2: 0})
        if wait_client and state.get("client_round", 0) >= 1:
            song = self.songs.get(self.song_id) or {}
            interval = 240.0 / max(1.0, float(song.get("BPM", 120)))
            start = max(0.0, float(song.get("StartDelayTime", 0)))
            now_mono = time.monotonic()
            base = now_mono if (self.bot_clock is None or abs(now_mono - self.bot_clock) < 300.0) else (
                self.bot_clock + start + self.bot_step * interval
            )
            state["wait_for_round"] = duel + 1
            state["wait_deadline"] = base + max(8.0, 6.0 * interval)
        packets = [(187, struct.pack("<HBBII", 12, 3, result, state["wins"][1], state["wins"][2]))]
        cycle_len = max(len(state["red"]), len(state["blue"]))
        if cycle_len and duel >= state["cycles"] * cycle_len:
            state["cycles"] += 1
            packets.append(self.ace_roster_packet())
        return packets

    def ace_note(self, slot, before, total, judge, moment_bytes):
        state = self.mode_state
        cycle_len, red_slot, blue_slot = self._ace_cycle_slots()
        combo = state["combo"][slot] = state["combo"].get(slot, 0) + 1 if judge in (2, 3, 4) else 0
        packets = [(187, struct.pack("<HBBIIB", 12, 2, slot, total, min(combo, 0x7fff), judge) + moment_bytes)]
        if cycle_len and slot in (red_slot, blue_slot) and not state.get("wait_for_round"):
            # Con wait_for_round el cliente aun no ha pasado de ronda: no se cuenta para el duelo siguiente.
            team = 1 if slot == red_slot else 2
            state["points"][team] += total - before
            state["notes"] += 1
            if state["notes"] >= DUEL_NOTES:
                # Gana el duelo quien mas puntos hizo en el (regla propia); 0 = empate.
                packets.extend(self._close_ace_duel(wait_client=True))
        return packets

    def ace_score(self, sub, body, slot):
        """Batalla de puntaje (12): duelos rojo contra azul por orden (el 1.º rojo contra el 1.º azul...).
        187 sub 1 cruces (0x0087205c), sub 2 por nota (0x0086f66a, 17 bytes) y sub 3 fin de duelo
        (0x0086f9d5). Un sub de 4 o mas salta a basura en el cliente: solo se envian 1, 2 y 3."""
        state = self.mode_state
        if sub == 1 and len(body) == 3:
            # orden 1..4 dentro de cada equipo (sin comprobar en 0x00871f94: nunca 0 ni mas de 4).
            if state.get("rostered"):
                return []
            state["rostered"] = True
            return [self.ace_roster_packet(cumulative=True)]
        if sub == 2 and len(body) == 16:
            value, client_round, judge = (
                struct.unpack_from("<I", body, 3)[0],
                struct.unpack_from("<H", body, 9)[0],
                body[11],
            )
            moment = struct.unpack_from("<f", body, 12)[0]
            packets = []
            if moment > 0 and not state.get("clock_synced"):
                state["clock_synced"] = True
                now_mono = time.monotonic()
                if self.bot_clock is not None and abs(now_mono - self.bot_clock) < 300.0:
                    song = self.songs.get(self.song_id) or {}
                    interval = 240.0 / max(1.0, float(song.get("BPM", 120)))
                    start = max(0.0, float(song.get("StartDelayTime", 0)))
                    self.bot_clock = now_mono - moment
                    self.bot_step = max(self.bot_step, max(0, int((moment - start) // interval)))
            if client_round >= 1:
                state["client_round"] = max(state.get("client_round", 0), client_round)
                target_duel = client_round - 1
                if target_duel > state["duel"]:
                    packets.extend(self._close_ace_duel(wait_client=False, next_duel=target_duel))
                if state.get("wait_for_round") and client_round >= state["wait_for_round"]:
                    state["wait_for_round"] = None
                cycle_len = max(len(state["red"]), len(state["blue"]))
                if cycle_len >= 2 and client_round >= state["cycles"] * cycle_len:
                    state["cycles"] += 1
                    packets.append(self.ace_roster_packet())
            before = self.scores.get(slot, 0)
            total = self.add_score(slot, value)
            return [*packets, *self.ace_note(slot, before, total, judge, body[12:16])]
        raise ValueError(f"Subcomando de Batalla de puntaje no implementado: {sub}")

    def dance_fighter_score(self, sub, body, slot):
        """Baile en equipos 1:1 (16). El cliente rota a los luchadores y solo envia el que pelea; el
        servidor decide el final de cada pelea (187 sub 2, 0x008c02d0). Sin el la primera no acaba."""
        state = self.mode_state
        if sub == 3 and len(body) == 3:
            return []
        if sub == 4 and len(body) == 3:
            # Saltar la intro: lo cierra para todos (0x008b8ef0).
            return [(187, struct.pack("<HBB", 16, 4, 0))]
        if sub == 1 and len(body) == 16:
            value = struct.unpack_from("<I", body, 3)[0]
            before = self.scores.get(slot, 0)
            total = self.add_score(slot, value)
            # El juicio indexa una tabla de 5 (0x008c1bf0): fuera de 0..4 se manda como Miss.
            judge = body[11] if body[11] <= 4 else 0
            packets = [(187, struct.pack("<HBBI", 16, 1, slot, total) + body[7:11] + bytes((judge,)) + body[12:16])]
            team = self.teams.get(slot, 0)
            if team in (1, 2):
                state["points"][team] += total - before
                state["notes"] += 1
                if state["notes"] >= FIGHT_NOTES:
                    red, blue = state["points"][1], state["points"][2]
                    winner = 1 if red > blue else 2 if blue > red else 0
                    if winner:
                        state["wins"][winner] += 1
                    # ganador 0..2 (sin comprobar en 0x008c0340) | puntos de la pelea | peleas ganadas.
                    packets.append((187, struct.pack("<HBBIIII", 16, 2, winner, red, blue, state["wins"][1], state["wins"][2])))
                    state.update(notes=0, points={1: 0, 2: 0})
            return packets
        raise ValueError(f"Subcomando de Baile 1:1 no implementado: {sub}")

    @staticmethod
    def _clamp_tournament_balance(balance, players, npc):
        """Mantiene 1..100 y el lado de la barra acorde al marcador total (0x008e48c7 cierra si es 0)."""
        balance = max(1, min(100, balance))
        if players > npc:
            return max(51, balance)
        if npc > players:
            return min(49, balance)
        return balance

    def tournament_packet(self, slot, total, tail, npc_judge):
        """Paquete 187 sub 1 de Torneo de batalla (28 B, 0x008e43fa)."""
        state = self.mode_state
        players = min(0xffffffff, sum(self.slot_score(s) for s in self.occupied()))
        # Solo el valor enviado: la barra guardada sigue moviendose por juicios.
        shown = self._clamp_tournament_balance(state["balance"], players, state["npc"])
        return (
            struct.pack("<HBIBIBB", 27, 1, players, shown, state["npc"], npc_judge, 1)
            + bytes((slot,)) + struct.pack("<I", total) + tail[:9]
        )

    def tournament_score(self, sub, body, slot):
        """Torneo de batalla (27). 186 de 16/18 bytes (0x008e3caf pone 0x12=18) -> 187 de 28 (0x008e43fa):
        puntos de los jugadores | barra 0..100 | puntos del rival | juicio del rival | 1 | puesto, total y el resto."""
        if sub != 1 or len(body) not in (16, 18):
            raise ValueError("Juicio de Torneo inválido")
        value, = struct.unpack_from("<I", body, 3)
        mision, judge = struct.unpack_from("<HB", body, 9)
        total = self.add_score(slot, value)
        self.mode_state["mision"] = mision
        npc = self.tournament_step(value, judge, total / max(1, self.judgement_counts.get(slot, 1)))
        return [(187, self.tournament_packet(slot, total, body[7:16], npc))]

    def tournament_step(self, value, judge, fallback_base):
        """Una nota contra el rival (humano o bot): sortea su juicio, le suma puntos y mueve la barra."""
        state = self.mode_state
        npc = self.rng.choices(NPC_JUDGES, NPC_WEIGHTS)[0]
        state["last_npc"] = npc
        mult = TOURNAMENT_MULT.get(judge, 0.0)
        if mult > 0 and value > 0:
            base = value / mult
            state["last_base"] = base
        else:
            base = state.get("last_base") or fallback_base
        state["npc"] = min(0xffffffff, state["npc"] + int(round(base * TOURNAMENT_MULT[npc])))
        if judge in TOURNAMENT_MULT:
            # Solo cambia la barra si hay diferencia de juicio: WOW vs WOW deja el mismo balance (choque modo 3),
            # WOW vs BIEN sube rojo y BIEN vs WOW baja hacia azul.
            state["balance"] = max(1, min(100, state["balance"] + BALANCE_STEP * (judge - npc)))
        return npc

    def team_pang_score(self, sub, body, slot):
        """Equipo Pang Pang (25). 186 como el del 15 -> 187 sin subcomando (0x008e0bfc): puntos rojo y azul,
        estado de cada equipo (0 normal, 1 tiempo de Beat, 2 especial), medidor, 0, 0 y el registro."""
        if sub != 1 or len(body) != 20 or body[13] not in (0, 1, 2, 3, 4, 255):
            raise ValueError("Juicio de Equipo Pang Pang inválido")
        value, beat = struct.unpack_from("<I", body, 3)[0], struct.unpack_from("<H", body, 18)[0]
        total = self.add_score(slot, value)
        self.pair_beat[slot] = min(BONUS_BEAT_MAX, self.pair_beat.get(slot, 0) + min(beat, BEAT_PER_PACKET_MAX))
        team = self.teams.get(slot, 0)
        state = self.mode_state.get(team)
        if state is not None:
            wow = body[13] == 4
            if state["state"] == 0:
                state["wows"] = min(BEAT_TIME_WOWS, state["wows"] + wow)
                if state["wows"] >= BEAT_TIME_WOWS:
                    state.update(state=1, left=BEAT_TIME_NOTES, streak=0)
            else:
                state["streak"] = state["streak"] + 1 if wow else 0
                if state["state"] == 1 and state["streak"] >= SPECIAL_PAIR_WOWS:
                    state["state"] = 2
                state["left"] -= 1
                if state["left"] <= 0:
                    state.update(state=0, wows=0, streak=0)
        points = [min(0xffffffff, sum(self.scores.get(s, 0) for s in self.humans if self.teams.get(s) == t)) for t in (1, 2)]
        states = [self.mode_state[t] for t in (1, 2)]
        return [(187, struct.pack("<HBIIBBBBBBB", 25, 1, *points, states[0]["state"], states[1]["state"],
                                  states[0]["wows"], states[1]["wows"], 0, 0, 1)
                 + bytes((slot,)) + struct.pack("<I", total) + body[7:11] + body[13:18]
                 + struct.pack("<H", min(0xffff, self.pair_beat[slot])))]

    def _wow_fighter_record(self, slot, star_delta=0, tail=None):
        """Registro de 24 bytes de Capturar WOW (0x008d7c2c): puesto | u32 total | 13 bytes | u16 estrellas HUD | i32 delta."""
        state = self.mode_state
        stars = state["stars"].setdefault(slot, STARS_START)
        if tail is None:
            tail = state["last"].get(slot) or struct.pack("<HBHHBfB", 0, 0, 0xFFFF, 0, 0xFF, 0.0, 0)
        # Cuando f (tail[12]) != 0, el cliente busca BONE_RSTAR_{N}_{S|L}, que solo existe para pares 2..14
        # (ej. impar 1 o 3 devuelve NULL y crashea en 0x008d6552). Para f == 0 existe BONE_YSTAR_1..7.
        if star_delta > 0:
            star_delta = min(14, star_delta + (star_delta % 2)) if tail[12] else min(7, star_delta)
        return bytes((slot,)) + struct.pack("<I", self.slot_score(slot)) + tail[:13] + struct.pack("<Hi", min(0xFFFF, max(0, stars)), star_delta)

    def wow_fighter_intro(self, slot):
        """Estrellas iniciales de todos los jugadores al entrar al escenario (89 -> 0x008069c8)."""
        state = self.mode_state
        if slot in state["intro"]:
            return []
        state["intro"].add(slot)
        slots = sorted(self.occupied())
        idle = struct.pack("<HBHHBfB", 0, 0, 0xFFFF, 0, 0xFF, 0.0, 0)
        records = [self._wow_fighter_record(s, 0, idle) for s in slots]
        return [(187, struct.pack("<HBB", 23, 1, len(records)) + b"".join(records))]

    def wow_fighter_step(self, slot, judge, tail):
        """Capturar WOW (23): si sacas WOW robas 1 estrella a cada rival sin WOW; si no sacas WOW pierdes 1 estrella."""
        state = self.mode_state
        state["last"][slot] = tail[:13]
        state["stars"].setdefault(slot, STARS_START)
        if judge not in (0, 1, 2, 3, 4):
            # 0xFF (255) es paquete de progreso/frase del cliente, no un UY/fallo real.
            return [(187, struct.pack("<HBB", 23, 1, 1) + self._wow_fighter_record(slot, 0, tail))]

        def victim_tail(v):
            prev = state["last"].get(v) or b"\0" * 13
            return struct.pack("<HBHHBfB", 0, prev[2], 0xFFFF, 0, 0xFF, 0.0, 0)

        rivals = [s for s in sorted(self.occupied()) if s != slot]
        # credit[ladron] = rivales que ya le pagaron por su WOW actual: un WOW cobra como mucho 1 a cada uno.
        credit = state.setdefault("credit", {})
        if judge == 4:
            state["last_judge"][slot] = 4
            state["charged"][slot] = False
            credit[slot] = set()
            victims = [
                v for v in rivals
                if state["stars"].get(v, STARS_START) > 0
                and state["last_judge"].get(v) in (0, 1, 2, 3)
                and not state["charged"].get(v, False)
            ]
            if victims:
                gained = len(victims)
                state["stars"][slot] += gained
                records = [self._wow_fighter_record(slot, gained, tail)]
                for v in victims:
                    state["stars"][v] -= 1
                    state["charged"][v] = True
                    credit[slot].add(v)
                    records.append(self._wow_fighter_record(v, -1, victim_tail(v)))
                return [(187, struct.pack("<HBB", 23, 1, len(records)) + b"".join(records))]
            return [(187, struct.pack("<HBB", 23, 1, 1) + self._wow_fighter_record(slot, 0, tail))]

        state["last_judge"][slot] = judge
        state["charged"][slot] = False
        wow_rivals = [r for r in rivals if state["last_judge"].get(r) == 4 and slot not in credit.get(r, set())]
        if wow_rivals and state["stars"].get(slot, STARS_START) > 0:
            thief = wow_rivals[0]
            credit.setdefault(thief, set()).add(slot)
            state["stars"].setdefault(thief, STARS_START)
            state["stars"][slot] -= 1
            state["stars"][thief] += 1
            state["charged"][slot] = True
            return [(187, struct.pack("<HBB", 23, 1, 2)
                     + self._wow_fighter_record(thief, 1)
                     + self._wow_fighter_record(slot, -1, tail))]
        return [(187, struct.pack("<HBB", 23, 1, 1) + self._wow_fighter_record(slot, 0, tail))]

    def wow_fighter_score(self, sub, body, slot):
        """Capturar WOW (23). 186 de 20 bytes (0x008d74f7) -> 187 con registros de 24 (0x008d7c2c)."""
        if sub != 1 or len(body) != 20:
            raise ValueError("Juicio de Capturar WOW inválido")
        self.add_score(slot, struct.unpack_from("<I", body, 3)[0])
        return self.wow_fighter_step(slot, body[14], body[7:20])

    def title_score(self, sub, body, slot):
        """Titulo arriba (14). 187 con subcomando 1..4 (un 0 o mas de 4 cierra el cliente, 0x008c4404)."""
        state = self.mode_state
        if sub == 1 and len(body) == 3:
            return [(187, struct.pack("<HBI", 14, 1, state["title"]))]
        if sub == 2 and len(body) in (18, 20):
            # 0x008c4a6f/0x008c4b79 envian 20 bytes (18 utiles + 2 de relleno).
            # 187 sub 2 (0x008c5040, 22 bytes): ... | u8 marca (barra llena) | u16 valor (puntos por barras de 3 WOW).
            is_wow = body[13] == 4
            wows = state["wows"][slot] = state["wows"].get(slot, 0) + is_wow
            points = min(0xffff, wows // 3)
            marca = int(is_wow and wows > 0 and wows % 3 == 0)
            total = self.add_score(slot, struct.unpack_from("<I", body, 3)[0])
            return [(187, struct.pack("<HBBI", 14, 2, slot, total) + body[7:18] + bytes((marca,))
                     + struct.pack("<H", points))]
        if sub == 3 and len(body) == 4:
            # Voto (0x008c4911 suma sin comprobar el puesto): uno por jugador y solo a puestos ocupados.
            if body[3] not in self.occupied() or slot in state["votes"]:
                return []
            state["votes"][slot] = body[3]
            return [(187, struct.pack("<HBB", 14, 3, body[3]))]
        if sub == 4 and len(body) == 3:
            # Fin de votacion emitido por el cliente (0x008c4ce0): entrega el ganador antes del 80.
            if state.get("winner_sent"):
                return []
            state["winner_sent"] = True
            return [(187, struct.pack("<HBB", 14, 4, self.title_winner()))]
        raise ValueError(f"Subcomando de Titulo no implementado: {sub}")

    def title_winner(self):
        occupied = self.occupied()
        # El voto a uno mismo no cuenta: si no, bastaria votarse para ganar un titulo guardado.
        votes = [s for voter, s in self.mode_state.get("votes", {}).items() if s in occupied and s != voter]
        if not votes:
            return 0xFF
        counts = {s: votes.count(s) for s in set(votes)}
        best = max(counts.values())
        winners = [s for s, n in counts.items() if n == best]
        return winners[0] if len(winners) == 1 else 0xFF

    def fam_score(self, sub, body, slot):
        """Batalla Fam (22): 3 rondas de supervivencia por equipos. Receptor 187 en 0x008d3bd1."""
        state = self.round_state
        everyone = set(self.humans)
        if sub == 2 and len(body) == 3:
            # Listo para la ronda: la cancion solo arranca con el 187 sub 2 (0x008cfca9).
            state["ready"].add(slot)
            if not everyone <= state["ready"]:
                return []
            state["ready"].clear()
            return [(187, struct.pack("<HB", 22, 2))]
        if sub == 3 and len(body) == 18:
            value, = struct.unpack_from("<I", body, 3)
            total = self.add_score(slot, value)
            team = self.teams.get(slot, 0)
            if team in (1, 2):
                state["points"][team] = min(0xffffffff, state["points"][team] + value)
            # 0x008d2cdc: ronda completa (0) | puntos rojo | puntos azul | victorias | n | registro de 17
            # bytes (puesto, total, combo, baile, mision, juicio, tiempo, 0 = sigue igual).
            return [(187, struct.pack("<HBBIIBBB", 22, 3, 0, state["points"][1], state["points"][2], state["wins"][1], state["wins"][2], 1)
                     + bytes((slot,)) + struct.pack("<I", total) + body[7:18] + b"\0")]
        if sub == 4 and len(body) == 3:
            # Notas de la ronda terminadas. Cuando terminan todos gana la ronda el equipo con mas puntos
            # (regla propia). En la ultima ronda un empate se lo lleva quien tenga mas puntos en total.
            state["done"].add(slot)
            if not everyone <= state["done"]:
                return []
            state["done"].clear()
            state["round"] += 1
            red, blue = state["points"][1], state["points"][2]
            winner = 1 if red > blue else 2 if blue > red else 0
            if not winner and state["round"] >= FAM_ROUNDS:
                totals = {t: sum(self.scores.get(s, 0) for s in self.humans if self.teams.get(s) == t) for t in (1, 2)}
                winner = 2 if totals[2] > totals[1] else 1
            if winner:
                state["wins"][winner] += 1
            if state["round"] >= FAM_ROUNDS and max(state["wins"].values()) < 2:
                state["wins"][winner or 1] = 2
            state["points"] = {1: 0, 2: 0}
            return [(187, struct.pack("<HBBBB", 22, 4, winner, state["wins"][1], state["wins"][2]))]
        raise ValueError(f"Subcomando de Batalla Fam no implementado: {sub}")

    def queue_pair(self, slot, key, record):
        """Guarda la jugada hasta que llegue la del compañero (misma nota en el 15, siguiente salto en el 19)."""
        team = self.teams.get(slot, 0)
        if team not in self.pair_state:
            raise ValueError("Jugador sin pareja en esta partida")
        packets = []
        pending = self.pending.get(team)
        if pending is not None and (pending["key"] != key or slot in pending["records"]):
            packets.extend(self.flush_pair(team))
            pending = None
        if pending is None:
            pending = self.pending[team] = {"key": key, "records": {}, "since": time.monotonic()}
        pending["records"][slot] = record
        if set(pending["records"]) >= set(self.pair_members(team)):
            packets.extend(self.flush_pair(team))
        return packets

    def flush_stale(self, max_age=PAIR_FLUSH_S, now=None):
        now = time.monotonic() if now is None else now
        packets = []
        for team, pending in list(self.pending.items()):
            if now - pending["since"] >= max_age:
                packets.extend(self.flush_pair(team))
        return packets

    def flush_pair(self, team):
        """187 de una pareja. Solo puestos con jugador: un puesto vacio cierra el cliente."""
        pending = self.pending.pop(team, None)
        records = sorted((s, r) for s, r in (pending or {"records": {}})["records"].items() if s in self.humans)
        if not records:
            return []
        state = self.pair_state[team]
        if self.mode == 15:
            wows = sum(1 for _, (_, judge, _) in records if judge == 4)
            if state["state"] == 0:
                state["wows"] = min(BEAT_TIME_WOWS, state["wows"] + wows)
                if state["wows"] >= BEAT_TIME_WOWS:
                    state.update(state=1, left=BEAT_TIME_NOTES, together=0)
            else:
                state["together"] = state["together"] + 1 if wows >= 2 else 0
                if state["state"] == 1 and state["together"] >= SPECIAL_PAIR_WOWS:
                    state["state"] = 2
                state["left"] -= 1
                if state["left"] <= 0:
                    state.update(state=0, wows=0, together=0)
            points = min(0xffffffff, sum(self.scores.get(s, 0) for s in self.pair_members(team)))
            # Receptor 0x00893376: lista 1 de 6 bytes y lista 2 de 16 (Beat acumulado al final).
            body = struct.pack("<HBH", 15, 1, pending["key"]) + struct.pack("<BBIB", 1, team, points, state["state"])
            body += bytes((len(records),)) + b"".join(
                bytes((s,)) + struct.pack("<I", self.scores[s]) + lane + bytes((judge,)) + moment
                + struct.pack("<H", min(0xffff, self.pair_beat.get(s, 0))) for s, (lane, judge, moment) in records)
            return [(187, body)]
        # Salta salta. Receptor 0x0088ac2b: c = cuantos saltaron bien (2 = salto sincronizado).
        together = sum(ok for _, (_, ok) in records)
        state["streak"] = state["streak"] + 1 if together else 0
        factor = 2 if state["streak"] >= JUMP_FEVER else 1
        for s, (_, ok) in records:
            if ok:
                self.add_score(s, JUMP_POINTS * factor)
        points = min(0xffffffff, sum(self.scores.get(s, 0) for s in self.pair_members(team)))
        body = struct.pack("<HBH", 19, 1, 0) + struct.pack("<BBBIH", 1, team, together, points, min(0xffff, state["streak"]))
        body += bytes((len(records),)) + b"".join(bytes((s,)) + struct.pack("<H", move) + bytes(4) for s, (move, _) in records)
        return [(187, body)]

    def survival_state(self, slot, judge):
        """1 la primera vez que un jugador queda eliminado (Miss seguidos, regla propia); si no, 0."""
        state = self.mode_state if self.mode == 8 else None
        if state is None or slot in state["out"]:
            return 0
        state["misses"][slot] = state["misses"].get(slot, 0) + 1 if judge == 0 else 0
        if state["misses"][slot] < SURVIVAL_MISSES:
            return 0
        state["out"].add(slot)
        return 1

    def next_human(self, slot):
        humans = sorted(self.humans)
        return next((s for s in humans if s > slot), humans[0])

    def bomb_give(self, slot, previous):
        # 151 (0x0087e1dc): portador | anterior (0xFF = ninguno) | 0 | 5 bytes sin uso.
        self.mode_state.update(carrier=slot, since=time.monotonic(), exploded=None)
        return [(151, bytes((slot, previous if previous in self.humans else 0xFF, 0)) + bytes(5))]

    def bomb_step(self, slot, judge):
        """Quien lleva la bomba. Con un WOW la pasa al siguiente; con otro juicio el cliente ya la ve
        explotar con el 154 y aqui se le quita el BOMB_PENALTY de la puntuacion (reglas propias)."""
        state = self.mode_state
        if self.mode != 4 or not self.humans:
            return []
        carrier = state.get("carrier")
        now = time.monotonic()
        if carrier not in self.humans:
            return self.bomb_give(sorted(self.humans)[0] if carrier is None else self.next_human(carrier), carrier)
        if state["exploded"] is not None:
            return self.bomb_give(self.next_human(carrier), carrier) if now - state["exploded"] >= BOMB_RESPAWN_S else []
        if slot == carrier and judge != 255:
            if judge == 4:
                return self.bomb_give(self.next_human(carrier), carrier)
            self.scores[slot] = int(self.scores[slot] * (1 - BOMB_PENALTY))
            state["exploded"] = now
            return []
        if now - state["since"] >= BOMB_PASS_S:
            return self.bomb_give(self.next_human(carrier), carrier)
        return []

    def survival_score(self, slot, score, tail, alive_state=0):
        # 0x8b8133: cabecera 12 y registros de 17 bytes (máximo 8).
        totals = [min(0xffffffff, sum(self.slot_score(s) for s,t in self.teams.items() if t == team)) for team in (1,2)]
        header = struct.pack("<BIIBBB", 0, *totals, 0, 0, 1)
        # Ultimo byte: 1 = eliminado (0x009025c6), 0 = sin cambios.
        return header + bytes((slot,)) + struct.pack("<I",score) + tail[:11] + bytes((alive_state,))

    def tick_bots(self, now=None):
        if not self.started or self.bot_clock is None or not self.bots:
            return []
        if self.mode not in (1, 2, 6, 7, 8, 12, 13, 14, 20, 21, 23, 27, 28, 29, 30):
            return []
        song = self.songs[self.song_id]
        elapsed = (time.monotonic() if now is None else now) - self.bot_clock
        interval = 240.0 / max(1, float(song["BPM"]))
        start = max(0, float(song.get("StartDelayTime", 0)))
        limit = min(elapsed, float(song.get("Second", 600)))
        packets = []
        # Programación propia por compases, independiente de las pulsaciones humanas.
        while start + (self.bot_step + 1) * interval <= limit:
            self.bot_step += 1
            moment = start + self.bot_step * interval
            for slot, profile in self.bots.items():
                if self.mode == 12:
                    state = self.mode_state
                    if state.get("wait_for_round"):
                        cur = time.monotonic() if now is None else now
                        if cur < state.get("wait_deadline", 0.0):
                            continue
                        state["wait_for_round"] = None
                    cycle_len, red_slot, blue_slot = self._ace_cycle_slots()
                    if not cycle_len or slot not in (red_slot, blue_slot):
                        continue
                accuracy = profile["accuracy"]
                judge = 4 if self.rng.randrange(100) < accuracy else self.rng.randrange(4)
                self.bot_combos[slot] = self.bot_combos[slot] + 1 if judge >= 2 else 0
                self.bot_wows[slot] = self.bot_wows.get(slot, 0) + 1 if judge == 4 else 0
                points = (0, 300, 600, 850, 1000)[judge]
                before = self.bot_scores[slot]
                self.bot_scores[slot] = min(0xffffffff, before + points)
                # Dance 1 aparece en juicios capturados del cliente; en Batalla Grupal note_id es base 1 (0x008b4f75).
                tail = struct.pack("<HhhBf", 0, 1, 1 if self.mode in (2, 7) else 0, judge, moment)
                if self.mode == 30:
                    packets.append((187,self.monster_score(slot,self.bot_scores[slot],1,judge,moment)))
                elif self.mode == 29:
                    packets.append((187, struct.pack("<HBBfIIHHB", 29, 1, slot, moment,
                        self.bot_scores[slot], self.bot_wows[slot], 1, 0, judge)))
                elif self.mode == 20:
                    self.round_state["notes"] = self.round_state.get("notes", 0) + 1
                    self.round_state["wows"] = self.round_state.get("wows", 0) + (judge == 4)
                    packets.append((187, struct.pack("<HBBIHhHBf", 20, 1, slot, self.bot_scores[slot], 0, 1, self.bot_step, judge, moment)))
                elif self.mode == 14:
                    state = self.mode_state
                    add_wow = int(judge == 4 and self.bot_step % 4 == 0)
                    wows = state["wows"].get(slot, 0) + add_wow
                    state["wows"][slot] = wows
                    title_pts = min(0xffff, wows // 3)
                    marca = int(bool(add_wow) and wows > 0 and wows % 3 == 0)
                    packets.append((187, struct.pack("<HBBIHHHBfBH", 14, 2, slot, self.bot_scores[slot],
                        0, 1, 0, judge, moment, marca, title_pts)))
                elif self.mode == 13:
                    beat_time = self.bpp_step(judge)
                    if beat_time and judge in (3, 4):
                        self.pair_beat[slot] = min(BONUS_BEAT_MAX, self.pair_beat.get(slot, 0) + 1)
                    packets.append((187, struct.pack("<HBBIHHHBfBH", 13, 2, slot, self.bot_scores[slot],
                        0, 1, 0, judge, moment, beat_time, self.pair_beat.get(slot, 0))))
                elif self.mode == 12:
                    packets.extend(self.ace_note(slot, before, self.bot_scores[slot], judge, struct.pack("<f", moment)))
                elif self.mode == 21:
                    if self.mode_state.get("result") is None:
                        packets.append((187, struct.pack("<HBBIHHHBf", 21, 5, slot, self.bot_scores[slot],
                            0, 0xFFFF, 0, judge, moment)))
                elif self.mode == 23:
                    state = self.mode_state
                    fever_left = state["bot_fever"].get(slot, 0)
                    if fever_left > 0:
                        state["bot_fever"][slot] = fever_left - 1
                        bot_gauge = 100 if fever_left > 1 else 0
                        if fever_left == 1:
                            state["bot_gauge"][slot] = 0
                    else:
                        g = state["bot_gauge"].get(slot, 0)
                        g = min(100, g + (5 if judge == 4 else 3 if judge == 3 else 0))
                        state["bot_gauge"][slot] = g
                        bot_gauge = g
                        if g >= 100:
                            state["bot_fever"][slot] = 5
                    bot_tail = struct.pack("<HBHHBfB", 0, bot_gauge, 0xFFFF, 1, judge, moment, 0)
                    packets.extend(self.wow_fighter_step(slot, judge, bot_tail))
                elif self.mode == 27:
                    # Cada nota de bot tambien juega contra el rival: si no, los bots suben solos el marcador.
                    npc = self.tournament_step(points, judge, points)
                    tail = struct.pack("<HHBf", 1, self.mode_state.get("mision", 0), judge, moment)
                    packets.append((187, self.tournament_packet(slot, self.bot_scores[slot], tail, npc)))
                elif self.mode == 8:
                    packets.append((180, self.survival_score(slot, self.bot_scores[slot], tail)))
                elif self.mode in (2, 7):
                    packets.append((135, self.team_score(slot, self.bot_scores[slot], tail)))
                else:
                    packets.append((73, struct.pack("<BIHBhhBfH", slot, self.bot_scores[slot], 0,
                        min(255, self.bot_combos[slot]), 1, 0, judge, moment, 0)))
        return packets

    def room_info(self):
        from servidor.comun.protocol import encode_room_info
        return encode_room_info(1, self.room_name, self.room_mode, self.password, self.theme_id)

    def update_room(self, body):
        # Emisores 0x0053289a, 0x00535ac1 y 0x005371fd: selector 2,
        # nombre fijo20, modo1, clave8 y tema4. No es CREATE_ROOM variable.
        if len(body) != 34 or body[0] != 2:
            raise ValueError("Edicion de sala: se esperan selector 2 y 34 bytes")
        name = body[1:21].split(b"\0", 1)[0]
        if not name or len(name) > 19 or body[21] != self.room_mode:
            raise ValueError("Nombre vacio/largo o cambio de modo fuera de GAMEINFO")
        if self.started:
            raise ValueError("No se puede editar la sala durante la partida")
        self.room_name = name
        self.password = body[22:30]
        self.theme_id = struct.unpack_from("<I", body, 30)[0]
        return self.room_info()

    def handle(self, identifier, body, slot=0):
        self.only_sender = []
        if identifier == 186:
            return self.mode_score(body, slot)
        if identifier == 111:
            allowed = PAIR_TEAMS if self.mode in PAIR_MODES else (1, 2)
            if len(body) != 1 or body[0] not in allowed or self.started:
                raise ValueError("Cambio de equipo inválido o durante partida")
            if self.mode == 21 and sum(1 for s in self.humans if s != slot and self.teams.get(s) == body[0]) >= LADDER_TEAM_MAX:
                raise ValueError("Ese equipo ya tiene 4 jugadores")
            if self.mode in PAIR_MODES and len(self.pair_members(body[0], slot)) >= 2:
                raise ValueError("Esa pareja ya está completa")
            self.teams[slot] = body[0]
            return [(112, bytes((slot, body[0])))]
        if identifier == 179:
            if len(body) != 15 or not self.started:
                raise ValueError("Juicio de supervivencia inválido")
            total = self.add_score(slot, struct.unpack_from("<I",body)[0])
            return [(180, self.survival_score(slot, total, body[4:], self.survival_state(slot, body[10])))]
        if identifier == 134:
            if len(body) != 17 or not self.started:
                raise ValueError("Juicio de equipo inválido")
            self.human_combos[slot] = body[6]
            total = self.add_score(slot, struct.unpack_from("<I", body)[0])
            # El 135 no lleva el u8 combo (byte 6) del 134: sin quitarlo todo queda corrido un byte y
            # el carril sale con basura (0x008b4d21 indexa con el sin comprobar).
            return [(135, self.team_score(slot, total, body[4:6] + body[7:16], body[16] if self.mode == 7 else 0))]
        if identifier == 149:
            # Tras explotar la bomba (0x0087d7f0), cada cliente programa CBombEvent_ReqBombMission y,
            # pasada la espera, manda el 149 vacio (0x009131a7) para pedir la siguiente. El primero que
            # llega la reparte; los demas 149 de la misma explosion no cambian nada.
            if body or not self.started or self.mode != 4:
                raise ValueError("Peticion de bomba invalida")
            state, carrier = self.mode_state, self.mode_state.get("carrier")
            if not self.humans:
                return []
            if carrier is None:
                return self.bomb_give(sorted(self.humans)[0], None)
            if carrier not in self.humans or state["exploded"] is not None:
                return self.bomb_give(self.next_human(carrier), carrier)
            return []
        if identifier == 153:
            # Revientate bomba (0x0087e0f0): el 72 sin los tres ultimos bytes. 154 (16 bytes, 0x0087dd43):
            # puesto | u32 total | el resto. Quien lleva la bomba (151) lo decide bomb_step.
            if len(body) != 15 or not self.started or self.mode != 4:
                raise ValueError("Juicio de bomba inválido")
            total = self.add_score(slot, struct.unpack_from("<I", body)[0])
            return [(154, bytes((slot,)) + struct.pack("<I", total) + body[4:15])] + self.bomb_step(slot, body[10])
        if identifier == 163:
            # Fiesta de encuentros (0x0089e090): 17 bytes. 164 (22, 0x0089fae5): puesto | total | el resto
            # | tipo 2 (asigna el total) | pareja 0xFF | u32 bonus 0. Las elecciones (165) van por la sala.
            if len(body) != 17 or not self.started or self.mode != 5:
                raise ValueError("Juicio de Fiesta de encuentros inválido")
            total = self.add_score(slot, struct.unpack_from("<I", body)[0])
            return [(164, bytes((slot,)) + struct.pack("<I", total) + body[4:15] + bytes((2, 0xFF)) + bytes(4))]
        if identifier == 38:
            if body == b"\x01":
                return [(39, self.room_info())]
            return [(39, self.update_room(body))]
        if identifier == 47:
            return [(48, encode_chat(body, self.character_name, slot))]
        if identifier == 72:
            return self.score_packets(body, slot=slot)
        if identifier == 74:
            return self.score_packets(body, bonus=True, slot=slot)
        if identifier == 80 and not body:
            return [(81, self.finish())]
        if identifier == 84 and not body and self.final_result is not None:
            # 0x00860089 registra 85 -> 0x00861a85. No lee el cuerpo;
            # cierra resultados y continua las tareas de regreso a la sala.
            return [(85, b"")]
        if identifier == 68:
            old_mode = self.mode
            packets = [(69, self.change(body))]
            if self.mode != old_mode and self.mode in PAIR_MODES:
                packets.extend(self.assign_pairs())
            elif self.mode != old_mode and self.mode in TEAM_MODES:
                packets.extend(self.assign_teams())
            return packets
        if identifier == 42 and not body:
            return self.start()
        if identifier == 70 and not body:
            return [(71, struct.pack("<I", self.seed))]
        if identifier == 89 and not body:
            # 0x00858af4 omite cuatro bytes y avanza el arranque del escenario.
            if self.started and self.bot_clock is None:
                self.bot_clock = time.monotonic()
            if self.started and self.mode == 21:
                return [(90, bytes(4)), *self.ladder_intro(slot)]
            if self.started and self.mode == 23:
                return [(90, bytes(4)), *self.wow_fighter_intro(slot)]
            return [(90, bytes(4))]
        if identifier == 45 and len(body) == 4:
            if (self.started and self.mode == 12 and self.bot_step == 0 and not self.mode_state.get("clock_synced")
                    and not self.mode_state.get("latency_shifted")):
                # Una sola vez: si cada 45 lo empujara, los bots no arrancarian hasta la primera nota humana.
                self.mode_state["latency_shifted"] = True
                self.bot_clock = time.monotonic() + 5.0
            return [(46, body)]
        if identifier == 201 and not body and self.started:
            # 0x00535be6: confirmacion sin cuerpo al terminar la carga de musica.
            return [(202, b"")]
        if identifier == 159 and len(body) == 1:
            # 0x00531807: grupo, slot y estado de carga/accion.
            # El propio estado y el de los bots; el de los demas humanos llega por su conexion.
            return [(160, bytes((0, s)) + body) for s in [slot, *sorted(self.bots)]]
        if identifier == 749 and len(body) == 3 and body[0] == 2:
            # 0x00531943: selector, tick, cantidad y pares (slot, ping).
            slots = sorted(self.occupied())
            return [(750, b"\x02" + body[1:3] + bytes((len(slots),)) + b"".join(struct.pack("<BH", s, 0) for s in slots))]
        if identifier == 40 and len(body) == 1:
            # 0x00537ee2: resultado, slot, identificador de personaje.
            return [(41, struct.pack("<BBI", 1, slot, self.humans[slot]["account"]))]
        if identifier == 56 and len(body) == 12:
            # Receptor 0x0054170d: dos bytes (grupo y slot) y los tres uint32 del original.
            return [(57, bytes((0, slot)) + body)]
        if identifier == 36 and not body:
            # Receptor 0x00542ee4: resultado distinto de 1 toma la rama de rechazo y no mueve
            # a nadie de slot, asi que no se corrompe la sala.
            return [(37, bytes(5))]
        # 0x005354c5: slot y grupo preceden los 20 bytes originales de movimiento.
        if identifier == 49 and len(body) == 20:
            # El receptor lee (grupo, puesto): el primer byte es el grupo (0x0053559c).
            return [(50, bytes((0, slot)) + body)]
        return None
