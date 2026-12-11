"""Fam (clanes). Analisis en analisis/paquetes/fam_guild.md (404-497) y fam_nueva.md (470/471, 2036).

El cliente usa a la vez dos juegos de paquetes sobre los mismos datos:
  - Guild antigua (ventana Comunidad y lobby): 404/405 mi Fam, 406/407 miembros, 408/409 crear,
    410-415 invitar y unirse, 418/419 salir o expulsar, 421/422 disolver, 423/424 rango, 429/431
    presentacion, 432/434 nombres de rango, 437/438 chat, 486 aviso de conexion, 487/488 URL,
    489-491 nuevo lider, 492-494 marca, 495-497 nombre.
  - Fam nueva (Diario): 470/471 con subcomando, y 2036/2037 el tablon.

Reglas que vienen del cliente: clases 1 (lider) a 5 (miembro); invitar y expulsar piden clase 1 o 2 y
el objetivo de clase mayor; disolver solo el lider y con un miembro. Lo que el cliente exige para no
quedarse esperando: 405 con 1 o 2; tras 405 = 1, siempre 407; a cada 470/1 un 471/1; el inventario de
Fam (470/0xf) termina con una pagina vacia y lleva el skin de la Fam.

Reglas propias (el juego no las trae): crear gasta el objeto general SN 1 «Crear Fam»; nuevo lider
gasta el SN 23 y cambiar el nombre el SN 709; la marca gasta el SN 707 si se tiene (desde el Diario
es gratis para el lider). Asistencia: una al dia, +10 puntos de Fam. Cada cancion jugada por un
miembro: +1 punto. Subir de nivel (lider) con los puntos de famleveltable.
"""
import json
import struct
import time
from datetime import datetime, timedelta
from pathlib import Path

NAME = 20
INTRO = 800
INTRO_USED = 100
URL = 100
RANK_NAMES = 6
GENERAL = 8

CS_INFO, SC_INFO = 404, 405
CS_MEMBERS, SC_MEMBERS = 406, 407
CS_CREATE, SC_CREATE = 408, 409
CS_INVITE, SC_INVITE_RESULT, SC_INVITE = 410, 411, 412
CS_JOIN, SC_JOIN_RESULT, SC_JOINED = 413, 414, 415
CS_KICK, SC_KICK = 418, 419
CS_DISSOLVE, SC_DISSOLVE = 421, 422
CS_CLASS, SC_CLASS = 423, 424
CS_INTRO, SC_INTRO = 429, 431
CS_RANK_NAMES, SC_RANK_NAMES = 432, 434
CS_CHAT, SC_CHAT = 437, 438
SC_PRESENCE = 486
CS_URL, SC_URL = 487, 488
CS_MASTER, SC_MASTER, SC_MASTER_ALL = 489, 490, 491
CS_MARK, SC_MARK, SC_MARK_ALL = 492, 493, 494
CS_RENAME, SC_RENAME, SC_RENAME_ALL = 495, 496, 497
CS_GENERIC, SC_GENERIC = 470, 471
CS_BOARD, SC_BOARD = 2036, 2037
HANDLED = {CS_INFO, CS_MEMBERS, CS_CREATE, CS_INVITE, CS_JOIN, CS_KICK, CS_DISSOLVE, CS_CLASS, CS_INTRO,
           CS_RANK_NAMES, CS_CHAT, CS_URL, CS_MASTER, CS_MARK, CS_RENAME, CS_GENERIC, CS_BOARD, 2083}

MASTER, SUBMASTER, MEMBER = 1, 2, 5
ONLINE, OFFLINE = 1, 2
ITEM_CREATE, ITEM_MASTER, ITEM_MARK, ITEM_RENAME = 1, 23, 707, 709
SKIN_BASIC = 1
INVITE_TTL = 60
REQUESTS_MAX = 50
BOARD_MAX = 100
BOARD_PAGE = 50
ATTEND_POINTS = 10
SONG_POINTS = 1
# famleveltable: puntos acumulados para cada nivel (1..20) y maximo de miembros.
LEVEL_POINTS = [0, 1000, 5000, 12000, 20000, 35000, 60000, 100000, 150000, 250000, 300000, 360000, 430000,
                510000, 610000, 712800, 1622025, 2731725, 4185000, 6566400]
LEVEL_MEMBERS = [100, 100, 100, 100, 110, 120, 130, 140] + [150] * 12
DEFAULT_RANKS = [b"", b"Lider", b"Sublider", b"Veterano", b"Activo", b"Miembro"]
# Historia de Fam (famstory_info): objetivo y recompensa en puntos de Fam (tipo 101) de cada historia.
STORIES = json.loads(Path(__file__).with_name("fam_story.json").read_text(encoding="utf-8"))["stories"]
CS_STORY, SC_STORY = 2083, 2084
SUB_STORY_STATE = 0x12
# Guerra de Fam (Batalla Fam, modo 22): resultado 1 gana, 2 empata, 3 pierde. Puntos: regla propia.
WAR_WIN, WAR_DRAW, WAR_LOSS = 1, 2, 3
WAR_POINTS = {WAR_WIN: 30, WAR_DRAW: 10, WAR_LOSS: 5}
WAR_HISTORY = 30
# Historial de ganadores de la Batalla Fam (470/0x18, imagen fambattle_winner_info_list y
# "%d.%d.%d ~ %d.%d.%d" en 0x0068bda4): una temporada por semana, de lunes a domingo; gana la Fam con
# mas puntos de guerra esa semana (3 por victoria y 1 por empate, como el ranking 234). Solo semanas
# terminadas y como mucho las ultimas WINNER_ROWS (48 bytes cada fila).
WINNER_ROWS = 20

# 470/471, subcomandos
SUB_INFO, SUB_OPTION, SUB_ATTEND, SUB_UPGRADE = 1, 2, 3, 4
SUB_RECORDS, SUB_RECORD, SUB_REQUEST_STATE = 6, 7, 9
SUB_REQUEST, SUB_REQUEST_CANCEL, SUB_REQUEST_LIST, SUB_REQUEST_ANSWER = 0xA, 0xB, 0xC, 0xD
SUB_INVENTORY, SUB_SKIN, SUB_STORY_REWARD, SUB_RANK_HISTORY = 0xF, 0x10, 0x13, 0x18
INFO_PUSH = 3
REQ_OK, REQ_IN_FAM, REQ_NO_FAM, REQ_CLOSED, REQ_TOO_MANY, REQ_FULL = 1, 2, 3, 4, 5, 6


def field(value, size=NAME):
    return bytes(value or b"")[:size - 1].ljust(size, b"\0")


def read_text(body, offset=0, size=NAME):
    return bytes(body[offset:offset + size]).split(b"\0", 1)[0]


def apply_charinfo(info, tag):
    """554: con Fam, u32 en 28 (marca) y nombre de la Fam en 32 (inferido: sin lector encontrado; el
    cliente necesita el nombre de su Fam en el personaje para pedir 470/1)."""
    if tag is None or len(info) < 52:
        return info
    body = bytearray(info)
    struct.pack_into("<I", body, 28, tag[0])
    body[32:52] = field(tag[1])
    return bytes(body)


def valid_name(name):
    return 0 < len(name) < NAME and b" " not in name and all(32 < c < 255 for c in name)


class FamStore:
    def __init__(self, characters, clock=time.time):
        self.characters = characters
        self.connection = characters.connection
        self.clock = clock
        self.invites = {}      # invitado -> (fam, quien invita, hora)
        with self.connection:
            self.connection.execute("""CREATE TABLE IF NOT EXISTS fams (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name BLOB NOT NULL, upper_name BLOB NOT NULL UNIQUE,
                master INTEGER NOT NULL, intro BLOB NOT NULL DEFAULT X'', url BLOB NOT NULL DEFAULT X'',
                mark INTEGER NOT NULL DEFAULT 1, emblem_a INTEGER NOT NULL DEFAULT 0, emblem_b INTEGER NOT NULL DEFAULT 0,
                emblem_c INTEGER NOT NULL DEFAULT 0, level INTEGER NOT NULL DEFAULT 1, points INTEGER NOT NULL DEFAULT 0,
                option INTEGER NOT NULL DEFAULT 1, ranks BLOB NOT NULL DEFAULT X'', skin INTEGER NOT NULL DEFAULT 1,
                created REAL NOT NULL)""")
            self.connection.execute("""CREATE TABLE IF NOT EXISTS fam_members (
                account INTEGER PRIMARY KEY, fam INTEGER NOT NULL, class INTEGER NOT NULL,
                points INTEGER NOT NULL DEFAULT 0, attended REAL NOT NULL DEFAULT 0, joined REAL NOT NULL)""")
            self.connection.execute("""CREATE TABLE IF NOT EXISTS fam_requests (
                account INTEGER PRIMARY KEY, fam INTEGER NOT NULL, sent REAL NOT NULL)""")
            self.connection.execute("""CREATE TABLE IF NOT EXISTS fam_wars (
                id INTEGER PRIMARY KEY AUTOINCREMENT, fam INTEGER NOT NULL, rival BLOB NOT NULL,
                played REAL NOT NULL, result INTEGER NOT NULL)""")
            columns = {row[1] for row in self.connection.execute("PRAGMA table_info(fams)")}
            for column, default in (("story_idx", 1), ("story_progress", 0), ("story_done", 0)):
                if column not in columns:
                    self.connection.execute(f"ALTER TABLE fams ADD COLUMN {column} INTEGER NOT NULL DEFAULT {default}")
            self.connection.execute("""CREATE TABLE IF NOT EXISTS fam_board (
                id INTEGER PRIMARY KEY AUTOINCREMENT, fam INTEGER NOT NULL, author INTEGER NOT NULL,
                text BLOB NOT NULL, written REAL NOT NULL)""")

    # --- datos ----------------------------------------------------------------------------------
    def name_of(self, account):
        creation = self.characters.get(account)
        return creation[:20].split(b"\0", 1)[0][:19] if creation else b""

    def account_by_name(self, name):
        wanted = bytes(name).upper()
        for (account,) in self.connection.execute("SELECT account FROM characters"):
            if self.name_of(account).upper() == wanted:
                return account
        return None

    def fam(self, fam_id):
        row = self.connection.execute(
            "SELECT id, name, master, intro, url, mark, emblem_a, emblem_b, emblem_c, level, points, option, ranks, skin, created, "
            "story_idx, story_progress, story_done FROM fams WHERE id = ?", (fam_id,)).fetchone()
        if row is None:
            return None
        keys = ("id", "name", "master", "intro", "url", "mark", "emblem_a", "emblem_b", "emblem_c", "level", "points",
                "option", "ranks", "skin", "created", "story_idx", "story_progress", "story_done")
        fam = dict(zip(keys, row))
        names = [fam["ranks"][i * NAME:(i + 1) * NAME].split(b"\0", 1)[0] for i in range(RANK_NAMES)]
        fam["rank_names"] = [name or default for name, default in zip(names, DEFAULT_RANKS)] if fam["ranks"] else list(DEFAULT_RANKS)
        return fam

    def fam_by_name(self, name):
        row = self.connection.execute("SELECT id FROM fams WHERE upper_name = ?", (bytes(name).upper(),)).fetchone()
        return self.fam(row[0]) if row else None

    def membership(self, account):
        row = self.connection.execute("SELECT fam, class, points, attended FROM fam_members WHERE account = ?", (account,)).fetchone()
        return dict(zip(("fam", "class", "points", "attended"), row)) if row else None

    def fam_of(self, account):
        member = self.membership(account)
        return self.fam(member["fam"]) if member else None

    def members(self, fam_id):
        return [dict(zip(("account", "class", "points", "attended"), row)) for row in self.connection.execute(
            "SELECT account, class, points, attended FROM fam_members WHERE fam = ? ORDER BY class, joined, account", (fam_id,))]

    def accounts(self, fam_id):
        return [m["account"] for m in self.members(fam_id)]

    def resolve_fam(self, query):
        """En 470/1 y 2036/1 el cliente envía el apodo del personaje; se acepta también nombre de Fam si no hay personaje."""
        target = self.account_by_name(query)
        found = self.fam_of(target) if target is not None else None
        return found if found is not None else self.fam_by_name(query)

    def gender_of(self, account):
        from servidor.juego.avatar_inventory import avatar_body
        appearance = self.characters.current_appearance(account)
        return avatar_body(appearance)[0] if appearance and len(appearance) == 5 else 0

    def tag(self, account):
        """(marca, nombre) para el 34 de la sala, o None sin Fam."""
        fam = self.fam_of(account)
        return (fam["mark"] or 1, fam["name"]) if fam else None

    def max_members(self, fam):
        return LEVEL_MEMBERS[min(len(LEVEL_MEMBERS), max(1, fam["level"])) - 1]

    def take_item(self, account, sn):
        """Gasta un objeto general de ese SN; devuelve el paquete 128 o None si no lo tiene."""
        now = int(self.clock())
        with self.connection:
            row = self.connection.execute(
                "SELECT uid FROM character_shop_items WHERE account = ? AND item_type = ? AND item_sn = ? AND (expires = 0 OR expires > ?) "
                "ORDER BY uid LIMIT 1", (account, GENERAL, sn, now)).fetchone()
            if row is None:
                return None
            self.connection.execute("DELETE FROM character_shop_items WHERE uid = ? AND account = ?", (row[0], account))
        return (128, struct.pack("<BBBI", 1, 1, GENERAL, row[0]))

    def add_points(self, account, points):
        member = self.membership(account)
        if member is None:
            return
        with self.connection:
            self.connection.execute("UPDATE fam_members SET points = points + ? WHERE account = ?", (points, account))
            self.connection.execute("UPDATE fams SET points = points + ? WHERE id = ?", (points, member["fam"]))

    # --- formatos -------------------------------------------------------------------------------
    def encode_info(self, fam, account):
        """405 con Fam (1162 bytes; el cliente registra max 1166 y lee 5 rangos 1..5)."""
        member = self.membership(account) or {"points": 0}
        body = struct.pack("<BI", 1, fam["mark"] or 1) + field(fam["name"]) + field(self.name_of(fam["master"]))
        body += field(fam["intro"], INTRO) + field(fam["url"], URL)
        body += struct.pack("<7I", 0, fam["level"], fam["points"], 0, 0, 0, 0)
        body += struct.pack("<BHBB", fam["option"], 0, 0, 0)
        body += b"".join(field(name) for name in fam["rank_names"][1:])
        body += struct.pack("<III", fam["story_idx"], fam["story_progress"], member["points"]) + bytes(64) + struct.pack("<Q", 0)
        assert len(body) == 1162
        return body

    def member_record(self, member, online):
        account = member["account"]
        return (struct.pack("<IBB", account, ONLINE if online(account) else OFFLINE, self.gender_of(account)) + field(self.name_of(account))
                + struct.pack("<BBI", member["class"], min(255, self.characters.level(account)), member["points"]))

    def encode_members(self, fam_id, online):
        """407: n registros de 39 bytes."""
        members = self.members(fam_id)[:255]
        return bytes((len(members),)) + b"".join(self.member_record(m, online) + struct.pack("<H4BB", 0, 0, 0, 0, 0, int(online(m["account"])))
                                                 for m in members)

    def encode_joined(self, account, online):
        """415 (32 bytes): el miembro nuevo, a todos."""
        member = dict(self.membership(account), account=account)
        return self.member_record(member, online)

    def encode_newfam(self, fam, result, online, pending=0):
        """471/1 con la Fam (1127 + 38 por miembro)."""
        master = fam["master"]
        body = struct.pack("<BBI", SUB_INFO, result, fam["id"]) + field(fam["name"]) + struct.pack("<II", fam["mark"] or 1, master)
        body += field(self.name_of(master)) + b"\0" + field(fam["intro"], INTRO) + field(fam["url"], URL)
        body += struct.pack("<III4I", fam["skin"], fam["level"], fam["points"], 0, 0, 0, 0)
        body += struct.pack("<BHBB", pending, 0, 0, 0) + b"".join(field(name) for name in fam["rank_names"][1:])
        body += bytes(32) + struct.pack("<3H", fam["emblem_a"], fam["emblem_b"], fam["emblem_c"])
        members = self.members(fam["id"])[:150]
        body += bytes((len(members),))
        for member in members:
            account = member["account"]
            attended = datetime.fromtimestamp(member["attended"]) if member["attended"] else None
            date = (attended.year, attended.month, attended.day, attended.hour, attended.minute) if attended else (0, 0, 0, 0, 0)
            body += (struct.pack("<I", account) + field(self.name_of(account))
                     + struct.pack("<BBBIH4BB", self.gender_of(account), member["class"], min(255, self.characters.level(account)), member["points"],
                                   *date, int(online(account))))
        return body

    # --- guild antigua --------------------------------------------------------------------------
    def request(self, account, identifier, body, online):
        """Devuelve [(destino, id, cuerpo)]; destino None = quien pide."""
        out = []
        reply = lambda identifier, payload: out.append((None, identifier, payload))
        to_fam = lambda fam_id, identifier, payload, only_online=True: out.extend(
            (a, identifier, payload) for a in self.accounts(fam_id) if not only_online or online(a) or a == account)
        member = self.membership(account)
        fam = self.fam(member["fam"]) if member else None
        mine = member["class"] if member else 99
        if identifier == CS_INFO:
            reply(SC_INFO, self.encode_info(fam, account) if fam else b"\x02")
        elif identifier == CS_MEMBERS:
            reply(SC_MEMBERS, self.encode_members(fam["id"], online) if fam else b"\x00")
        elif identifier == CS_CREATE and len(body) == 124:
            name, intro, mark = read_text(body), read_text(body, NAME, URL), struct.unpack_from("<I", body, 120)[0]
            if fam is not None:
                reply(SC_CREATE, b"\x04")
            elif not valid_name(name):
                reply(SC_CREATE, b"\x03")
            elif self.fam_by_name(name) is not None:
                reply(SC_CREATE, b"\x02")
            else:
                taken = self.take_item(account, ITEM_CREATE)
                if taken is None:
                    reply(SC_CREATE, b"\x04")
                else:
                    now = self.clock()
                    with self.connection:
                        fam_id = self.connection.execute(
                            "INSERT INTO fams (name, upper_name, master, intro, mark, created) VALUES (?, ?, ?, ?, ?, ?)",
                            (name, name.upper(), account, intro, mark or 1, now)).lastrowid
                        self.connection.execute("INSERT INTO fam_members (account, fam, class, joined) VALUES (?, ?, ?, ?)", (account, fam_id, MASTER, now))
                        self.connection.execute("DELETE FROM fam_requests WHERE account = ?", (account,))
                    out.append((None, *taken))
                    reply(SC_CREATE, b"\x01")
        elif identifier == CS_INVITE and len(body) == NAME:
            name = read_text(body)
            target = self.account_by_name(name)
            if fam is None or mine > SUBMASTER:
                reply(SC_INVITE_RESULT, b"\x04" + field(name))
            elif target is None or not online(target):
                reply(SC_INVITE_RESULT, b"\x06" + field(name))
            elif self.membership(target) is not None:
                reply(SC_INVITE_RESULT, b"\x03" + field(name))
            elif len(self.members(fam["id"])) >= self.max_members(fam):
                reply(SC_INVITE_RESULT, b"\x05" + field(name))
            else:
                self.invites[target] = (fam["id"], account, self.clock())
                out.append((target, SC_INVITE, struct.pack("<I", fam["mark"] or 1) + field(fam["name"]) + field(self.name_of(account))))
                reply(SC_INVITE_RESULT, b"\x01" + field(name))
        elif identifier == CS_JOIN and len(body) == 25:
            answer = body[0]
            invite = self.invites.pop(account, None)
            if invite is None or self.clock() - invite[2] > INVITE_TTL or self.fam(invite[0]) is None:
                reply(SC_JOIN_RESULT, b"\x02" + field(read_text(body, 5)))
                return out
            fam_id, inviter, _ = invite
            me = self.name_of(account)
            if answer == 1 and member is None and len(self.members(fam_id)) < self.max_members(self.fam(fam_id)):
                with self.connection:
                    self.connection.execute("INSERT INTO fam_members (account, fam, class, joined) VALUES (?, ?, ?, ?)", (account, fam_id, MEMBER, self.clock()))
                    self.connection.execute("DELETE FROM fam_requests WHERE account = ?", (account,))
                to_fam(fam_id, SC_JOINED, self.encode_joined(account, online))
                out.append((inviter, SC_INVITE_RESULT, b"\x03" + field(me)))
            else:
                out.append((inviter, SC_INVITE_RESULT, (b"\x07" if answer == 7 else b"\x02") + field(me)))
                if answer != 7:
                    reply(SC_JOIN_RESULT, b"\x02" + field(self.name_of(inviter)))
        elif identifier == CS_KICK and len(body) == 4:
            target = struct.unpack("<I", body)[0]
            other = self.membership(target)
            leaving = target == account
            if fam is None or other is None or other["fam"] != fam["id"]:
                reply(SC_KICK, struct.pack("<BII", 2, account, target))
            elif leaving and mine == MASTER:
                reply(SC_KICK, struct.pack("<BII", 3, account, target))
            elif not leaving and (mine > SUBMASTER or other["class"] <= mine):
                reply(SC_KICK, struct.pack("<BII", 3, account, target))
            else:
                to_fam(fam["id"], SC_KICK, struct.pack("<BII", 1, account, target))
                if not leaving:
                    out.append((target, SC_KICK, struct.pack("<BII", 1, account, target)))
                with self.connection:
                    self.connection.execute("DELETE FROM fam_members WHERE account = ?", (target,))
                # Sin duplicados: si el expulsado esta conectado ya va en to_fam.
                seen, unique = set(), []
                for entry in out:
                    if entry not in seen:
                        seen.add(entry)
                        unique.append(entry)
                out[:] = unique
        elif identifier == CS_DISSOLVE and not body:
            if fam is None or mine != MASTER or len(self.members(fam["id"])) > 1:
                reply(SC_DISSOLVE, b"\x02")
            else:
                with self.connection:
                    for table, column in (("fam_members", "fam"), ("fam_requests", "fam"), ("fam_board", "fam"), ("fams", "id")):
                        self.connection.execute(f"DELETE FROM {table} WHERE {column} = ?", (fam["id"],))
                reply(SC_DISSOLVE, b"\x01")
        elif identifier == CS_CLASS and len(body) == 5:
            target, new_class = struct.unpack("<IB", body)
            other = self.membership(target)
            if (fam is None or other is None or other["fam"] != fam["id"] or mine > SUBMASTER or other["class"] <= mine
                    or not mine < new_class <= MEMBER):
                return out    # 424 no tiene codigo de error: no se contesta
            with self.connection:
                self.connection.execute("UPDATE fam_members SET class = ? WHERE account = ?", (new_class, target))
            to_fam(fam["id"], SC_CLASS, struct.pack("<IB", target, new_class))
        elif identifier in (CS_INTRO, CS_URL) and len(body) == (INTRO if identifier == CS_INTRO else URL):
            if fam is not None and mine <= SUBMASTER:
                # El cliente solo rellena ~100 bytes del 429; el resto es basura de pila.
                text = read_text(body, 0, INTRO_USED if identifier == CS_INTRO else URL)
                column, size, answer = ("intro", INTRO, SC_INTRO) if identifier == CS_INTRO else ("url", URL, SC_URL)
                with self.connection:
                    self.connection.execute(f"UPDATE fams SET {column} = ? WHERE id = ?", (text, fam["id"]))
                to_fam(fam["id"], answer, field(text, size))
        elif identifier == CS_RANK_NAMES and len(body) == 5 * NAME:
            if fam is not None and mine == MASTER:
                names = [b""] + [read_text(body, i * NAME) for i in range(5)]
                names = [name or default for name, default in zip(names, DEFAULT_RANKS)]
                stored = b"".join(field(name) for name in names)
                with self.connection:
                    self.connection.execute("UPDATE fams SET ranks = ? WHERE id = ?", (stored, fam["id"]))
                to_fam(fam["id"], SC_RANK_NAMES, stored[NAME:])
        elif identifier == CS_CHAT and body and len(body) == 1 + body[0] and body[0]:
            if fam is not None:
                to_fam(fam["id"], SC_CHAT, field(self.name_of(account)) + bytes(body))
        elif identifier == CS_MASTER and len(body) == 4:
            target = struct.unpack("<I", body)[0]
            other = self.membership(target)
            if fam is None or mine != MASTER or other is None or other["fam"] != fam["id"] or target == account:
                reply(SC_MASTER, b"\x00" + bytes(NAME))
            else:
                taken = self.take_item(account, ITEM_MASTER)
                if taken is None:
                    reply(SC_MASTER, b"\x00" + bytes(NAME))
                else:
                    with self.connection:
                        self.connection.execute("UPDATE fam_members SET class = ? WHERE account = ?", (MASTER, target))
                        self.connection.execute("UPDATE fam_members SET class = ? WHERE account = ?", (MEMBER, account))
                        self.connection.execute("UPDATE fams SET master = ? WHERE id = ?", (target, fam["id"]))
                    name = field(self.name_of(target))
                    out.append((None, *taken))
                    reply(SC_MASTER, b"\x01" + name)
                    to_fam(fam["id"], SC_MASTER_ALL, name)
        elif identifier == CS_MARK and len(body) == 10:
            mark, a, b, c = struct.unpack("<I3H", body)
            if fam is None or mine != MASTER:
                reply(SC_MARK, b"\x01" + bytes(10))
            else:
                taken = self.take_item(account, ITEM_MARK)
                with self.connection:
                    self.connection.execute("UPDATE fams SET mark = ?, emblem_a = ?, emblem_b = ?, emblem_c = ? WHERE id = ?",
                                            (mark or fam["mark"] or 1, a, b, c, fam["id"]))
                if taken is not None:
                    out.append((None, *taken))
                packed = struct.pack("<I3H", mark or fam["mark"] or 1, a, b, c)
                reply(SC_MARK, b"\x00" + packed)
                to_fam(fam["id"], SC_MARK_ALL, packed)
        elif identifier == CS_RENAME and len(body) == NAME:
            name = read_text(body)
            if fam is None or mine != MASTER:
                reply(SC_RENAME, b"\x04" + bytes(NAME))
            elif not valid_name(name):
                reply(SC_RENAME, b"\x03" + bytes(NAME))
            elif self.fam_by_name(name) is not None:
                reply(SC_RENAME, b"\x02" + bytes(NAME))
            else:
                taken = self.take_item(account, ITEM_RENAME)
                if taken is None:
                    reply(SC_RENAME, b"\x04" + bytes(NAME))
                else:
                    with self.connection:
                        self.connection.execute("UPDATE fams SET name = ?, upper_name = ? WHERE id = ?", (name, name.upper(), fam["id"]))
                    out.append((None, *taken))
                    reply(SC_RENAME, b"\x01" + field(name))
                    to_fam(fam["id"], SC_RENAME_ALL, field(name))
        elif identifier == CS_GENERIC and body:
            out.extend(self.generic(account, body, online, member, fam))
        elif identifier == CS_STORY:
            out.extend(self.story(account, body))
        elif identifier == CS_BOARD and body:
            out.extend(self.board(account, body, member, fam))
        return out

    def presence(self, account, state):
        """486 <cuenta, estado 1/2, nivel> a los demas miembros (se envia a todos; el cliente filtra)."""
        member = self.membership(account)
        if member is None:
            return []
        payload = struct.pack("<IBB", account, state, min(255, self.characters.level(account)))
        return [(a, SC_PRESENCE, payload) for a in self.accounts(member["fam"]) if a != account]

    # --- Fam nueva (470/471) --------------------------------------------------------------------
    def generic(self, account, body, online, member, fam):
        sub = body[0]
        out = []
        reply = lambda payload: out.append((None, SC_GENERIC, payload))
        mine = member["class"] if member else 99
        pending = self.connection.execute("SELECT fam FROM fam_requests WHERE account = ?", (account,)).fetchone()
        if sub == SUB_INFO and len(body) == 1 + NAME:
            wanted = self.resolve_fam(read_text(body, 1))
            if wanted is None:
                reply(bytes((SUB_INFO, 0)))
            else:
                reply(self.encode_newfam(wanted, 1, online, int(bool(pending and pending[0] == wanted["id"]))))
        elif sub == SUB_OPTION and len(body) == 2:
            if fam is not None and mine == MASTER:
                with self.connection:
                    self.connection.execute("UPDATE fams SET option = ? WHERE id = ?", (body[1], fam["id"]))
                reply(bytes((SUB_OPTION, 1, body[1])))
            else:
                reply(bytes((SUB_OPTION, 0)))
        elif sub == SUB_ATTEND and len(body) == 1:
            now = self.clock()
            today = datetime.fromtimestamp(now).date()
            if member is None or (member["attended"] and datetime.fromtimestamp(member["attended"]).date() == today):
                reply(bytes((SUB_ATTEND, 0)))
            else:
                with self.connection:
                    self.connection.execute("UPDATE fam_members SET attended = ? WHERE account = ?", (now, account))
                self.add_points(account, ATTEND_POINTS)
                moment = datetime.fromtimestamp(now)
                reply(struct.pack("<BBIHBBBB", SUB_ATTEND, 1, 0, moment.year, moment.month, moment.day, moment.hour, moment.minute))
        elif sub == SUB_UPGRADE and len(body) == 1:
            if fam is not None and mine == MASTER and fam["level"] < len(LEVEL_POINTS) and fam["points"] >= LEVEL_POINTS[fam["level"]]:
                with self.connection:
                    self.connection.execute("UPDATE fams SET level = level + 1 WHERE id = ?", (fam["id"],))
                reply(bytes((SUB_UPGRADE, 1)))
                updated = self.fam(fam["id"])
                out.extend((a, SC_GENERIC, self.encode_newfam(updated, INFO_PUSH, online)) for a in self.accounts(fam["id"]) if online(a))
            else:
                reply(bytes((SUB_UPGRADE, 0)))
        elif sub == SUB_RECORDS:
            # 29 bytes por guerra: u32, rival[20], u16 año, u8 mes, u8 dia, u8 resultado (1/2/3).
            wars = self.wars(fam["id"]) if fam else []
            records = b""
            for war_id, rival, played, result in wars:
                moment = datetime.fromtimestamp(played)
                records += struct.pack("<I", war_id) + field(rival) + struct.pack("<HBBB", moment.year, moment.month, moment.day, result)
            reply(bytes((SUB_RECORDS, len(wars))) + records)
        elif sub == SUB_RECORD:
            # Recuento de guerras (inferido): ganadas, empatadas, perdidas, puntos de guerra y dos a 0.
            wins, draws, losses = self.war_counts(fam["id"]) if fam else (0, 0, 0)
            reply(bytes((SUB_RECORD, 1)) + struct.pack("<6I", wins, draws, losses, 3 * wins + draws, 0, 0))
        elif sub == SUB_REQUEST_STATE:
            requested = self.fam(pending[0]) if pending else None
            reply(bytes((SUB_REQUEST_STATE, int(requested is not None))) + field(requested["name"] if requested else b""))
        elif sub == SUB_REQUEST and len(body) == 1 + NAME:
            name = read_text(body, 1)
            wanted = self.fam_by_name(name)
            if member is not None:
                code = REQ_IN_FAM
            elif wanted is None:
                code = REQ_NO_FAM
            elif not wanted["option"]:
                code = REQ_CLOSED
            elif self.connection.execute("SELECT COUNT(*) FROM fam_requests WHERE fam = ?", (wanted["id"],)).fetchone()[0] >= REQUESTS_MAX:
                code = REQ_TOO_MANY
            elif len(self.members(wanted["id"])) >= self.max_members(wanted):
                code = REQ_FULL
            else:
                code = REQ_OK
                with self.connection:
                    self.connection.execute("INSERT OR REPLACE INTO fam_requests VALUES (?, ?, ?)", (account, wanted["id"], self.clock()))
            reply(bytes((SUB_REQUEST, code)) + (field(name) if code == REQ_OK else b""))
        elif sub == SUB_REQUEST_CANCEL:
            with self.connection:
                self.connection.execute("DELETE FROM fam_requests WHERE account = ?", (account,))
            reply(bytes((SUB_REQUEST_CANCEL,)))
        elif sub == SUB_REQUEST_LIST:
            if fam is None or mine > SUBMASTER:
                reply(bytes((SUB_REQUEST_LIST, 0)))
            else:
                rows = [r[0] for r in self.connection.execute("SELECT account FROM fam_requests WHERE fam = ? ORDER BY sent", (fam["id"],))][:REQUESTS_MAX]
                reply(bytes((SUB_REQUEST_LIST, 1, len(rows))) + b"".join(struct.pack("<IB", a, 0) + field(self.name_of(a)) for a in rows))
        elif sub == SUB_REQUEST_ANSWER and len(body) >= 7:
            applicant, decision, length = struct.unpack_from("<IBB", body, 1)
            text = bytes(body[7:7 + length])
            request = self.connection.execute("SELECT fam FROM fam_requests WHERE account = ?", (applicant,)).fetchone()
            if fam is None or mine > SUBMASTER or request is None or request[0] != fam["id"] or decision not in (1, 2):
                reply(bytes((SUB_REQUEST_ANSWER, 0)))
                return out
            with self.connection:
                self.connection.execute("DELETE FROM fam_requests WHERE account = ?", (applicant,))
            if decision == 1:
                if self.membership(applicant) is not None or len(self.members(fam["id"])) >= self.max_members(fam):
                    reply(bytes((SUB_REQUEST_ANSWER, 0)))
                    return out
                with self.connection:
                    self.connection.execute("INSERT INTO fam_members (account, fam, class, joined) VALUES (?, ?, ?, ?)",
                                            (applicant, fam["id"], MEMBER, self.clock()))
                out.extend((a, SC_JOINED, self.encode_joined(applicant, online)) for a in self.accounts(fam["id"]) if online(a) or a == applicant)
            out.append(("mail", applicant, text.replace(b"%FAMNAME%", fam["name"])))
            reply(struct.pack("<BBI", SUB_REQUEST_ANSWER, 1, 0))
        elif sub == SUB_INVENTORY:
            if fam is not None:
                # 29 bytes: serie, SN, caducidad (u64), u8, u8, u32, u16, 5 x u8.
                item = struct.pack("<IIQBBIH5B", 1, fam["skin"] or SKIN_BASIC, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
                if fam["skin"] not in (0, SKIN_BASIC):
                    item += struct.pack("<IIQBBIH5B", 2, SKIN_BASIC, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
                reply(bytes((SUB_INVENTORY, 1, len(item) // 29)) + item)
            reply(bytes((SUB_INVENTORY, 1, 0)))
        elif sub == SUB_SKIN and len(body) == 9:
            sn = struct.unpack_from("<I", body, 1)[0]
            if fam is not None and mine == MASTER and sn in (SKIN_BASIC, fam["skin"]):
                with self.connection:
                    self.connection.execute("UPDATE fams SET skin = ? WHERE id = ?", (sn, fam["id"]))
                reply(struct.pack("<BBI", SUB_SKIN, 1, 0))
            else:
                reply(bytes((SUB_SKIN, 0)))
        elif sub == SUB_STORY_REWARD and len(body) == 3:
            idx = struct.unpack_from("<H", body, 1)[0]
            if fam is None or fam["story_done"] or idx != fam["story_idx"] or fam["story_progress"] < STORIES[idx - 1]["target"]:
                reply(bytes((SUB_STORY_REWARD, 0)))
                return out
            last = idx == len(STORIES)
            with self.connection:
                self.connection.execute("UPDATE fams SET points = points + ?, story_idx = ?, story_progress = ?, story_done = ? WHERE id = ?",
                                        (STORIES[idx - 1]["points"], idx if last else idx + 1, fam["story_progress"] if last else 0, int(last), fam["id"]))
            state = self.story_state(self.fam(fam["id"]))
            reply(bytes((SUB_STORY_REWARD,)) + state)
            out.extend((a, SC_GENERIC, bytes((SUB_STORY_STATE,)) + state) for a in self.accounts(fam["id"]) if a != account and online(a))
        elif sub == SUB_RANK_HISTORY:
            rows = self.winner_history()
            reply(bytes((SUB_RANK_HISTORY, len(rows))) + b"".join(rows))
        return out

    # --- historia de Fam y guerra ---------------------------------------------------------------
    @staticmethod
    def story_state(fam):
        """[res][u16 historia][u16][u32 progreso] (471/0x12 y 0x13)."""
        return struct.pack("<BHHI", 1, fam["story_idx"], 0, fam["story_progress"])

    def story(self, account, body):
        """2083 <u16 historia, u32 valor, u64 Fam>: el cliente ya comprobo la condicion tras la partida.
        Responde 2084 <u8, u16 historia, u16, u32 progreso, u64>."""
        fam = self.fam_of(account)
        if fam is None or len(body) != 14:
            return []
        idx, value = struct.unpack_from("<HI", body)
        if idx == fam["story_idx"] and not fam["story_done"]:
            target = STORIES[idx - 1]["target"]
            fam["story_progress"] = min(target, fam["story_progress"] + min(value, target))
            with self.connection:
                self.connection.execute("UPDATE fams SET story_progress = ? WHERE id = ?", (fam["story_progress"], fam["id"]))
        return [(None, SC_STORY, struct.pack("<BHHIQ", 0, fam["story_idx"], 0, fam["story_progress"], 0))]

    def wars(self, fam_id):
        return self.connection.execute("SELECT id, rival, played, result FROM fam_wars WHERE fam = ? ORDER BY id DESC LIMIT ?",
                                       (fam_id, WAR_HISTORY)).fetchall()

    def war_counts(self, fam_id):
        counts = dict(self.connection.execute("SELECT result, COUNT(*) FROM fam_wars WHERE fam = ? GROUP BY result", (fam_id,)).fetchall())
        return counts.get(WAR_WIN, 0), counts.get(WAR_DRAW, 0), counts.get(WAR_LOSS, 0)

    def winner_history(self):
        """Filas de 470/0x18: <u32 temporada, char20 Fam ganadora, 6 x u32 inicio y fin (a, m, d)>,
        de la mas reciente a la mas antigua (0x005e76e5)."""
        def monday(played):
            day = datetime.fromtimestamp(played).date()
            return day - timedelta(days=day.weekday())
        current = monday(self.clock())
        wars = self.connection.execute("SELECT id, fam, rival, played, result FROM fam_wars ORDER BY id").fetchall()
        if not wars:
            return []
        first = monday(wars[0][3])
        weeks = {}
        for _, fam_id, _, played, result in wars:
            week = monday(played)
            if week >= current:
                continue
            score = weeks.setdefault(week, {}).setdefault(fam_id, [0, 0, played])
            score[0] += 3 if result == WAR_WIN else 1 if result == WAR_DRAW else 0
            score[1] += result == WAR_WIN
        rows = []
        for week in sorted(weeks, reverse=True)[:WINNER_ROWS]:
            fam_id, (_, _, played) = min(weeks[week].items(), key=lambda item: (-item[1][0], -item[1][1], item[0]))
            # El nombre que tenia la Fam: el rival apuntado en la fila del otro equipo de esa batalla
            # (sigue ahi aunque la Fam se haya disuelto).
            fam = self.fam(fam_id)
            named = self.connection.execute("SELECT rival FROM fam_wars WHERE played = ? AND fam != ?", (played, fam_id)).fetchone()
            name = fam["name"] if fam else named[0] if named else b""
            end = week + timedelta(days=6)
            rows.append(struct.pack("<I20s6I", (week - first).days // 7 + 1, bytes(name)[:NAME],
                                    week.year, week.month, week.day, end.year, end.month, end.day))
        return rows

    def record_war(self, team_accounts, wins):
        """Batalla Fam entre dos equipos: team_accounts {equipo: [cuentas]}, wins {equipo: rondas ganadas}.
        Solo cuenta si cada equipo es de una Fam distinta (la de la mayoria). Devuelve el detalle o None."""
        fams = {}
        for team, accounts in team_accounts.items():
            ids = [m["fam"] for m in map(self.membership, accounts) if m]
            if ids:
                fams[team] = max(set(ids), key=ids.count)
        if sorted(fams) != [1, 2] or fams[1] == fams[2]:
            return None
        now = self.clock()
        names = {team: self.fam(fam_id)["name"] for team, fam_id in fams.items()}
        results = {}
        with self.connection:
            for team, other in ((1, 2), (2, 1)):
                result = WAR_WIN if wins.get(team, 0) > wins.get(other, 0) else WAR_DRAW if wins.get(team, 0) == wins.get(other, 0) else WAR_LOSS
                results[team] = result
                self.connection.execute("INSERT INTO fam_wars (fam, rival, played, result) VALUES (?, ?, ?, ?)", (fams[team], names[other], now, result))
                self.connection.execute("UPDATE fams SET points = points + ? WHERE id = ?", (WAR_POINTS[result], fams[team]))
        return dict(fams=fams, results=results)

    # --- tablon (2036/2037) ---------------------------------------------------------------------
    def board_pages(self, mode, fam_id):
        rows = self.connection.execute("SELECT id, author, text, written FROM fam_board WHERE fam = ? ORDER BY id DESC", (fam_id,)).fetchall()
        pages = [rows[i:i + BOARD_PAGE] for i in range(0, len(rows), BOARD_PAGE)] or [[]]
        out = []
        for number, page in enumerate(pages, 1):
            posts = b""
            for post_id, author, text, written in page:
                moment = datetime.fromtimestamp(written)
                posts += (struct.pack("<I", post_id) + field(self.name_of(author)) + b"\0" + field(text, URL)
                          + struct.pack("<HBBBB", moment.year, moment.month, moment.day, moment.hour, moment.minute))
            out.append((None, SC_BOARD, bytes((mode, len(pages), number, len(page))) + posts))
        return out

    def board(self, account, body, member, fam):
        mode = body[0]
        if mode == 1 and len(body) == 1 + NAME:
            wanted = self.resolve_fam(read_text(body, 1))
            return self.board_pages(1, wanted["id"]) if wanted else [(None, SC_BOARD, b"\x04")]
        if mode == 2 and len(body) == 1 + URL and fam is not None and read_text(body, 1, URL):
            with self.connection:
                self.connection.execute("INSERT INTO fam_board (fam, author, text, written) VALUES (?, ?, ?, ?)",
                                        (fam["id"], account, read_text(body, 1, URL), self.clock()))
                self.connection.execute("DELETE FROM fam_board WHERE fam = ? AND id NOT IN (SELECT id FROM fam_board WHERE fam = ? ORDER BY id DESC LIMIT ?)",
                                        (fam["id"], fam["id"], BOARD_MAX))
            return self.board_pages(2, fam["id"])
        if mode == 3 and len(body) == 5 and fam is not None:
            post_id = struct.unpack_from("<I", body, 1)[0]
            row = self.connection.execute("SELECT author FROM fam_board WHERE id = ? AND fam = ?", (post_id, fam["id"])).fetchone()
            if row is not None and (row[0] == account or member["class"] <= SUBMASTER):
                with self.connection:
                    self.connection.execute("DELETE FROM fam_board WHERE id = ?", (post_id,))
                return [(None, SC_BOARD, struct.pack("<BI", 3, post_id))]
        return [(None, SC_BOARD, b"\x04")]
