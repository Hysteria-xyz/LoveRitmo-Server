"""Jardin de flores: 2034 CS_REQ_FLOWERGARDEN -> 2035 SC_ANS_FLOWERGARDEN, 2033 (inventario del jardin),
compras 104 y ventas 198 de tipo 0x11.

Formatos (analisis/paquetes/jardin_de_flores.md, receptor 0x005d4d26). El cliente bloquea el jardin y su
tienda hasta recibir cualquier 2035 (0x005d566a), asi que toda peticion tiene respuesta: `00` libera el
candado sin mensaje. Varias respuestas buscan el uid en el inventario del jardin del cliente sin comprobar
nulo: solo se devuelven uids que el propio cliente envio o que estan en su inventario.

Reglas propias (el cliente no las trae): el crecimiento empieza al regar, la recompensa es la de la tabla
de la semilla mas el bonus de la maceta en %, y una flor podrida se limpia sin recompensa.
"""
import json
import random
import struct
import time
from datetime import datetime
from pathlib import Path

CS_REQ_FLOWERGARDEN, SC_ANS_FLOWERGARDEN, SC_SEND_INVENTORY_FLOWERGARDEN = 2034, 2035, 2033
CS_ITEM_SELL, SC_ITEM_SELL = 198, 199
GARDEN_ITEM = 0x11
SKIN, POT, SEED = 0, 1, 2
POTS = 56                     # 7 paginas de 8 huecos
BASIC_SKIN = 1                # byCondition Basic: el cliente la busca si la piel no esta (0x00854529)
BASIC_SKIN_UID = 0x7F000000   # + cuenta: fuera del rango de uids de la tienda (3 000 000 en adelante)
RELEASE = b"\x00"             # cualquier resultado distinto de 1, fc, fd, fb, ff: solo libera el candado
IN_USE, FREE = 1, 2           # byte de estado del registro del 2033
SELL_REFUND = 0.5             # venta: la mitad del precio en Beat (regla propia; lo de Cash no devuelve)
# Ayudantes (reglas propias): ayudas gratis por dia; despues el juego ofrece pagar 3 corazones (0x0085308e).
HELPS_PER_DAY = 3
HELP_HEARTS = 3
COMPLETE_HEARTS_PER_HOUR = 1  # "completar ya" en el jardin propio: 1 corazon por hora que falta (minimo 1)
GROWING, ASKED, HELPED = 1, 2, 0   # byte 1 de la maceta: creciendo, ayuda pedida, ayudante aceptado
HEART_SHORTAGE, ASK_HEARTS = b"\xfb", 0xFF

_table = json.loads((Path(__file__).with_name("garden_table.json")).read_text(encoding="utf-8"))
ITEMS = {int(sn): item for sn, item in _table["items"].items()}
LEVEL_EXP = _table["levels"]
SET_ITEM = struct.Struct("<IIQBBH5B")
clock = time.time
chance = random.random


def level_for(exp):
    return max(level for level, needed in enumerate(LEVEL_EXP, 1) if exp >= needed)


def unlocked(level):
    """Huecos que el cliente pinta abiertos (0x0067684f): 4 por cada 5 niveles."""
    return min(POTS, 4 * (1 + level // 5))


def split_time(seconds):
    seconds = max(0, int(seconds))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    return (min(days, 0xFFFF), hours, *divmod(rest, 60))


class GardenStore:
    def __init__(self, characters, couples=None):
        self.characters = characters
        # CoupleStore opcional: la experiencia de pareja de algunas semillas (Reward_Couple_exp).
        self.couples = couples
        # MailStore opcional: el premio aleatorio de algunas semillas llega por correo (Bonus_Random_*).
        self.mail = None
        self.connection = characters.connection
        with self.connection:
            self.connection.execute("CREATE TABLE IF NOT EXISTS gardens (account INTEGER PRIMARY KEY, exp INTEGER NOT NULL DEFAULT 0, "
                                    "skin_uid INTEGER NOT NULL DEFAULT 0)")
            self.connection.execute("CREATE TABLE IF NOT EXISTS garden_pots (account INTEGER NOT NULL, idx INTEGER NOT NULL, "
                                    "pot_uid INTEGER NOT NULL, pot_sn INTEGER NOT NULL, seed_uid INTEGER NOT NULL DEFAULT 0, "
                                    "seed_sn INTEGER NOT NULL DEFAULT 0, grow_end REAL NOT NULL DEFAULT 0, spoil_end REAL NOT NULL DEFAULT 0, "
                                    "PRIMARY KEY (account, idx))")
            for table, column, kind in (("gardens", "help_day", "TEXT NOT NULL DEFAULT ''"), ("gardens", "helps", "INTEGER NOT NULL DEFAULT 0"),
                                        ("garden_pots", "helper", "INTEGER NOT NULL DEFAULT 0"),
                                        ("garden_pots", "helper_state", "INTEGER NOT NULL DEFAULT 0")):
                if column not in {row[1] for row in self.connection.execute(f"PRAGMA table_info({table})")}:
                    self.connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        # Ultimo jardin abierto en la sesion de cada cuenta: el 8 lleva el ultimo jardin VISITADO aunque
        # se este en el propio (0x0085411f), asi que se distingue ayudar de "completar ya" con esto.
        self.opened = {}
        # Paquetes para otros jugadores conectados: (cuenta, id, cuerpo). Los envia main.py.
        self.pushes = []

    # --- estado -----------------------------------------------------------------------------------
    def garden(self, account):
        row = self.connection.execute("SELECT exp, skin_uid, help_day, helps FROM gardens WHERE account = ?", (account,)).fetchone()
        exp, skin_uid, day, helps = row if row else (0, 0, "", 0)
        left = HELPS_PER_DAY - (helps if day == self.today() else 0)
        return {"exp": exp, "level": level_for(exp), "skin_uid": skin_uid or BASIC_SKIN_UID + account, "helps_left": max(0, left)}

    @staticmethod
    def today():
        return datetime.fromtimestamp(clock()).strftime("%Y-%m-%d")

    def use_help(self, account):
        used = HELPS_PER_DAY - self.garden(account)["helps_left"] + 1
        with self.connection:
            self.connection.execute("INSERT INTO gardens (account, help_day, helps) VALUES (?, ?, ?) ON CONFLICT(account) DO UPDATE SET "
                                    "help_day = excluded.help_day, helps = excluded.helps", (account, self.today(), used))

    def spend_hearts(self, account, hearts):
        profile = self.characters.profile(account)
        if profile["hearts"] < hearts:
            return False
        profile["hearts"] -= hearts
        self.characters.update_profile(profile, account)
        return True

    def helper_info(self, account):
        """(nivel, nombre de 20 bytes) del personaje."""
        creation = self.characters.get(account) or b""
        return min(self.characters.level(account), 255), bytes(creation[:20]).ljust(20, b"\0")

    def items(self, account):
        """{uid: SN} del inventario del jardin, con la piel basica que todos tienen."""
        now = int(clock())
        owned = dict(self.connection.execute("SELECT uid, item_sn FROM character_shop_items WHERE account = ? AND item_type = ? "
                                             "AND (expires = 0 OR expires > ?)", (account, GARDEN_ITEM, now)))
        owned[BASIC_SKIN_UID + account] = BASIC_SKIN
        return owned

    def pots(self, account):
        rows = self.connection.execute("SELECT idx, pot_uid, pot_sn, seed_uid, seed_sn, grow_end, spoil_end, helper, helper_state "
                                       "FROM garden_pots WHERE account = ?", (account,))
        keys = ("pot_uid", "pot_sn", "seed_uid", "seed_sn", "grow_end", "spoil_end", "helper", "helper_state")
        return {row[0]: dict(zip(keys, row[1:])) for row in rows}

    def in_use(self, account):
        used = {self.garden(account)["skin_uid"]}
        for pot in self.pots(account).values():
            used.update(uid for uid in (pot["pot_uid"], pot["seed_uid"]) if uid)
        return used

    # --- paquetes ---------------------------------------------------------------------------------
    def inventory(self, account):
        """2033: u8 n | n x 25 B (uid, SN, caducidad, estado, duracion, fecha). Cierra la cadena del 15."""
        rows = {uid: (sn, expires, duration) for uid, sn, expires, duration in self.connection.execute(
            "SELECT uid, item_sn, expires, duration FROM character_shop_items WHERE account = ? AND item_type = ? "
            "AND (expires = 0 OR expires > ?) ORDER BY uid", (account, GARDEN_ITEM, int(clock())))}
        rows[BASIC_SKIN_UID + account] = (BASIC_SKIN, 0, 4)
        used = self.in_use(account)
        records = []
        for uid, (sn, expires, duration) in list(rows.items())[:255]:
            expiry = datetime.fromtimestamp(expires) if expires else None
            date = (expiry.year, expiry.month, expiry.day, expiry.hour, expiry.minute, expiry.second) if expiry else (0,) * 6
            records.append(SET_ITEM.pack(uid, sn, expires, IN_USE if uid in used else FREE, duration, *date))
        return bytes((len(records),)) + b"".join(records)

    def pot_record(self, index, pot, now):
        record = bytearray(60)
        record[0] = index
        if pot:
            watered = bool(pot["seed_uid"] and pot["grow_end"])
            record[1] = (pot["helper_state"] if pot["helper"] else GROWING) if watered else 0
            record[2] = int(watered)
            struct.pack_into("<IIII", record, 3, pot["pot_sn"], pot["pot_uid"], pot["seed_sn"], pot["seed_uid"])
            if watered and pot["helper"]:
                level, name = self.helper_info(pot["helper"])
                struct.pack_into("<IB20s", record, 19, pot["helper"], level, name)
            if watered:
                struct.pack_into("<4H4H", record, 44, *split_time(pot["grow_end"] - now), *split_time(pot["spoil_end"] - now))
        return bytes(record)

    def open(self, owner):
        """2035 sub 1: u32 dueño | u8 nivel | u32 exp | u32 SN piel | u8 ayudas | u8 n | n x maceta de 60 B.
        Siempre las 56: el cliente lee los huecos abiertos sin comprobar cuantos llegaron (0x006768c5)."""
        garden, pots, now = self.garden(owner), self.pots(owner), clock()
        skin = self.items(owner).get(garden["skin_uid"], BASIC_SKIN)
        # d = GARDEN_HELPER_COUNT: aqui las ayudas que le quedan hoy al dueño (I).
        header = struct.pack("<BBIBIIBB", 1, 1, owner, min(garden["level"], 255), garden["exp"], skin, garden["helps_left"], POTS)
        return header + b"".join(self.pot_record(i, pots.get(i), now) for i in range(POTS))

    def request(self, account, body):
        """2034 -> lista de (id, cuerpo) para quien lo pidio. Lo no valido o sin hacer libera el candado."""
        try:
            return self._request(account, body)
        except (ValueError, struct.error, KeyError):
            self.pushes = []
            return [(SC_ANS_FLOWERGARDEN, RELEASE)]

    def _request(self, account, body):
        sub = body[0]
        if sub == 1 and len(body) == 5:
            owner, = struct.unpack_from("<I", body, 1)
            if owner != account and self.characters.get(owner) is None:
                return [(SC_ANS_FLOWERGARDEN, RELEASE)]
            self.opened[account] = owner
            return [(SC_ANS_FLOWERGARDEN, self.open(owner))]
        if sub == 8 and len(body) == 7:
            flag, owner, index = struct.unpack_from("<BIB", body, 1)
            if self.opened.get(account, account) == account:
                return self.complete_now(account, index)
            return self.help(account, owner, index, flag)
        if sub == 9 and len(body) == 3:
            return self.answer_helper(account, body[1], body[2])
        garden, pots, items = self.garden(account), self.pots(account), self.items(account)
        reply = lambda payload: [(SC_ANS_FLOWERGARDEN, bytes((1, sub)) + payload)]
        if sub in (2, 4) and len(body) == 6:
            index, uid = struct.unpack_from("<BI", body, 1)
            if index >= unlocked(garden["level"]) or uid not in items or uid in self.in_use(account):
                raise ValueError("maceta u objeto no valido")
            item = ITEMS[items[uid]]
            if sub == 2 and item["type"] == POT and index not in pots:
                with self.connection:
                    self.connection.execute("INSERT INTO garden_pots (account, idx, pot_uid, pot_sn) VALUES (?, ?, ?, ?)",
                                            (account, index, uid, items[uid]))
                return reply(body[1:6])
            pot = pots.get(index)
            if sub == 4 and item["type"] == SEED and pot and not pot["seed_uid"] and item["level"] <= garden["level"]:
                with self.connection:
                    self.connection.execute("UPDATE garden_pots SET seed_uid = ?, seed_sn = ?, grow_end = 0, spoil_end = 0 "
                                            "WHERE account = ? AND idx = ?", (uid, items[uid], account, index))
                return reply(body[1:6])
            raise ValueError("accion no valida")
        if sub in (3, 5, 6) and len(body) == 2:
            index = body[1]
            pot = pots.get(index)
            if pot is None:
                raise ValueError("maceta vacia")
            if sub == 3 and not pot["seed_uid"]:
                # Guardar la maceta en el almacen.
                with self.connection:
                    self.connection.execute("DELETE FROM garden_pots WHERE account = ? AND idx = ?", (account, index))
                return reply(bytes((index,)))
            if sub == 5 and pot["seed_uid"]:
                # "Conservar semillas" (GARDEN_POTMENU_SEEDRESELL): la semilla vuelve al almacen; el cliente la
                # devuelve el mismo a su inventario (0x00851e8d). Solo se vacia la maceta.
                self.drop_seed(account, index, pot["seed_uid"], keep=True)
                return reply(struct.pack("<BI", index, self.characters.profile(account)["beat"])) + [self.balances(account)]
            if sub == 6 and pot["seed_uid"] and not pot["grow_end"]:
                seed, now = ITEMS[pot["seed_sn"]], clock()
                grow_end, spoil_end = now + seed["growth"] * 60, now + max(seed["spoil"], seed["growth"]) * 60
                with self.connection:
                    self.connection.execute("UPDATE garden_pots SET grow_end = ?, spoil_end = ? WHERE account = ? AND idx = ?",
                                            (grow_end, spoil_end, account, index))
                return reply(struct.pack("<B4H4H", index, *split_time(grow_end - now), *split_time(spoil_end - now)))
            raise ValueError("accion no valida")
        if sub == 7 and len(body) == 3:
            return self.harvest(account, body[1], pots.get(body[1]))
        if sub == 10 and len(body) == 5:
            uid, = struct.unpack_from("<I", body, 1)
            if uid not in items or ITEMS[items[uid]]["type"] != SKIN:
                raise ValueError("piel no valida")
            with self.connection:
                self.connection.execute("INSERT INTO gardens (account, skin_uid) VALUES (?, ?) ON CONFLICT(account) DO UPDATE SET "
                                        "skin_uid = excluded.skin_uid", (account, uid))
            return reply(body[1:5])
        return [(SC_ANS_FLOWERGARDEN, RELEASE)]

    # --- ayudantes --------------------------------------------------------------------------------
    def complete_now(self, account, index):
        """8 en el jardin propio: terminar de crecer ya pagando corazones -> sub 14
        u8 maceta | u16x4 crecer | u16x4 pudrir | u32 corazones (0x00851fdd)."""
        pot, now = self.pots(account).get(index), clock()
        if pot is None or not pot["grow_end"] or pot["grow_end"] <= now:
            raise ValueError("no esta creciendo")
        hearts = max(1, -(-int(pot["grow_end"] - now) // 3600)) * COMPLETE_HEARTS_PER_HOUR
        if not self.spend_hearts(account, hearts):
            return [(SC_ANS_FLOWERGARDEN, HEART_SHORTAGE)]
        spoil_end = max(pot["spoil_end"], now + 60)
        with self.connection:
            self.connection.execute("UPDATE garden_pots SET grow_end = ?, spoil_end = ? WHERE account = ? AND idx = ?",
                                    (now, spoil_end, account, index))
        payload = struct.pack("<BB4H4HI", 14, index, *split_time(0), *split_time(spoil_end - now), self.characters.profile(account)["hearts"])
        return [(SC_ANS_FLOWERGARDEN, b"\x01" + payload), self.balances(account)]

    def help(self, account, owner, index, flag):
        """8 en un jardin ajeno: pedir ser ayudante de una maceta que crece. Al ayudante sub 8 (u8 maceta,
        u32 corazones); al dueño, si esta conectado, sub 13 (u8 maceta, u32 cuenta, u8 nivel, char[20])."""
        pots, now = self.pots(owner), clock()
        pot = pots.get(index)
        if (owner == account or pot is None or not pot["grow_end"] or pot["grow_end"] <= now or pot["helper"]
                or any(other["helper"] == account for other in pots.values())):
            raise ValueError("no se puede ayudar en esa maceta")
        if self.garden(account)["helps_left"] > 0:
            self.use_help(account)
        elif not flag:
            # Sin ayudas: el cliente pregunta si usar 3 corazones y repite el 8 con flag 1.
            return [(SC_ANS_FLOWERGARDEN, bytes((ASK_HEARTS, index)))]
        elif not self.spend_hearts(account, HELP_HEARTS):
            return [(SC_ANS_FLOWERGARDEN, HEART_SHORTAGE)]
        with self.connection:
            self.connection.execute("UPDATE garden_pots SET helper = ?, helper_state = ? WHERE account = ? AND idx = ?",
                                    (account, ASKED, owner, index))
        level, name = self.helper_info(account)
        self.pushes.append((owner, SC_ANS_FLOWERGARDEN, struct.pack("<BBBIB20s", 1, 13, index, account, level, name)))
        return [(SC_ANS_FLOWERGARDEN, struct.pack("<BBBI", 1, 8, index, self.characters.profile(account)["hearts"])), self.balances(account)]

    def answer_helper(self, account, decision, index):
        """9 del dueño: aceptar (0) o rechazar (1) al ayudante -> sub 9 al dueño y sub 15 al ayudante
        (u8 decision, u8 maceta, u32 dueño, 1 byte, char[20] nombre del dueño)."""
        pot = self.pots(account).get(index)
        if decision not in (0, 1) or pot is None or not pot["helper"] or pot["helper_state"] != ASKED:
            raise ValueError("no hay ayuda pendiente")
        helper = pot["helper"]
        with self.connection:
            self.connection.execute("UPDATE garden_pots SET helper = ?, helper_state = ? WHERE account = ? AND idx = ?",
                                    (helper if decision == 0 else 0, HELPED if decision == 0 else 0, account, index))
        _, name = self.helper_info(account)
        self.pushes.append((helper, SC_ANS_FLOWERGARDEN, struct.pack("<BBBBIB20s", 1, 15, decision, index, account, 0, name)))
        return [(SC_ANS_FLOWERGARDEN, bytes((1, 9, decision, index)))]

    def reward_helper(self, helper, seed, pot):
        """Recompensa del ayudante aceptado al cosechar: columnas Reward_Helper_* de la semilla."""
        if self.characters.get(helper) is None:
            return
        character_exp, garden_gain, beat = seed["helper_reward"]
        profile = self.characters.profile(helper)
        profile["experience"] = min(2147483647, profile["experience"] + character_exp)
        profile["beat"] = min(2147483647, profile["beat"] + beat)
        self.characters.update_profile(profile, helper)
        exp = min(LEVEL_EXP[-1], self.garden(helper)["exp"] + garden_gain)
        with self.connection:
            self.connection.execute("INSERT INTO gardens (account, exp) VALUES (?, ?) ON CONFLICT(account) DO UPDATE SET exp = excluded.exp",
                                    (helper, exp))
        self.pushes.append((helper, *self.balances(helper)))

    def drop_seed(self, account, index, seed_uid, keep=False):
        with self.connection:
            self.connection.execute("UPDATE garden_pots SET seed_uid = 0, seed_sn = 0, grow_end = 0, spoil_end = 0, helper = 0, "
                                    "helper_state = 0 WHERE account = ? AND idx = ?", (account, index))
            if keep:
                return
            self.connection.execute("DELETE FROM character_shop_items WHERE uid = ? AND account = ? AND item_type = ?",
                                    (seed_uid, account, GARDEN_ITEM))

    def harvest(self, account, index, pot):
        """Sub 7: cosechar (crecida y sin pudrir) o limpiar (podrida). Respuesta con totales nuevos:
        u8 cosecha | u32 exp | u32 Beat | u32 exp jardin | u32 cantidad | u32 amor | u8 maceta | u32 corazones | u8 buzon.
        El sub 7 no toca el inventario del cliente: el 199 de tipo 0x11 borra la semilla por uid (0x0046c60a) y
        refresca el almacen y su contador; va antes del sub 11, porque libera el candado del jardin (0x005d58b3).
        Despues el sub 11 hace que el cliente vuelva a pedir su jardin (0x0085225c)."""
        now = clock()
        if pot is None or not pot["grow_end"] or now < pot["grow_end"]:
            raise ValueError("la flor aun no ha crecido")
        seed = ITEMS[pot["seed_sn"]]
        harvested = now < pot["spoil_end"]
        self.drop_seed(account, index, pot["seed_uid"])
        profile = self.characters.profile(account)
        garden = self.garden(account)
        garden_exp = garden["exp"]
        helped = pot["helper"] and pot["helper_state"] == HELPED
        if harvested and helped:
            self.reward_helper(pot["helper"], seed, pot)
        if harvested:
            bonus = 1 + (ITEMS[pot["pot_sn"]]["bonus"] + (ITEMS[pot["pot_sn"]]["helper_bonus"] if helped else 0)) / 100
            character_exp, garden_gain, beat = (int(value * bonus) for value in seed["reward"][:3])
            from servidor.juego.rewards import level_for_experience
            profile["experience"] = min(2147483647, profile["experience"] + character_exp)
            try:
                profile["level"] = min(99, max(profile["level"], level_for_experience(profile["experience"])))
            except ValueError:
                pass  # sin LevelTable (instalacion del juego) el nivel no cambia
            profile["beat"] = min(2147483647, profile["beat"] + beat)
            self.characters.update_profile(profile, account)
            garden_exp = min(LEVEL_EXP[-1], garden_exp + garden_gain)
            couple_gain = int(seed["reward"][3] * bonus)
            if couple_gain and self.couples is not None:
                self.couples.add_exp(account, couple_gain)
            with self.connection:
                self.connection.execute("INSERT INTO gardens (account, exp) VALUES (?, ?) ON CONFLICT(account) DO UPDATE SET exp = excluded.exp",
                                        (account, garden_exp))
        love = self.love(account)
        prize = self.prize(account, seed, ITEMS[pot["pot_sn"]]) if harvested else None
        # Ultimo byte = 1: el cliente avisa de que hay un premio en el buzon (GARDEN_RANDOMREWARD, 0x0085361e).
        payload = struct.pack("<BIIIIIBIB", int(harvested), profile["experience"], profile["beat"], garden_exp, int(harvested),
                              love, index, profile["hearts"], int(prize is not None))
        removed = (SC_ITEM_SELL, struct.pack("<BBII", 1, GARDEN_ITEM, pot["seed_uid"], profile["beat"]))
        packets = [(SC_ANS_FLOWERGARDEN, bytes((1, 7)) + payload), removed, (SC_ANS_FLOWERGARDEN, bytes((1, 11))), self.balances(account)]
        return packets + ([prize] if prize is not None else [])

    def prize(self, account, seed, pot):
        """Premio aleatorio de la semilla (Bonus_Random_ItemType/ItemSeq) con probabilidad Bonus_Random de la
        semilla mas la de la maceta, en %: propuesta, el cliente no trae la regla. Solo objetos generales (8);
        los cupones (15) no existen todavia en el servidor. Devuelve el 526 del correo o None."""
        if self.mail is None or seed.get("random_kind") != 8 or not seed.get("random_sn"):
            return None
        if chance() * 100 >= seed.get("random", 0) + pot.get("random", 0):
            return None
        return self.mail.prize(account, 8, seed["random_sn"], b"Premio del jardin", "Premio de tu {}.".format(seed["name"]).encode("cp1252", "replace"))

    def love(self, account):
        row = self.connection.execute("SELECT exp FROM couples WHERE a = ? OR b = ?", (account, account)).fetchone() \
            if self.connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'couples'").fetchone() else None
        return row[0] if row else 0

    def balances(self, account):
        return 136, self.characters.economic(account)

    # --- tienda -----------------------------------------------------------------------------------
    def buy(self, account, body):
        """104 de tipo 0x11. El 105 libera el candado sea cual sea el resultado (0x0046816d) y mete el
        objeto en el inventario del jardin del cliente: no hace falta otro 2033."""
        from servidor.juego import shop
        request = shop.parse_request(body)
        sn, duration, now = request["item_sn"], request["duration"], int(clock())
        def fail(reason, code=shop.NOBUY):
            return shop.encode_reply(code), dict(request, result=reason)
        item = ITEMS.get(sn)
        if self.characters.get(account) is None:
            return fail("sin_personaje")
        if item is None or not item["sell"] or item["condition"] == "Basic":
            return fail("no_en_venta")
        if request["coupon"] or request["coupon_uid"]:
            return fail("cupon_pendiente")
        if duration not in (1, 2, 3, 4):
            return fail("duracion_invalida")
        if item["level"] > self.garden(account)["level"]:
            return fail("nivel_de_jardin_insuficiente")
        field = {2: "beat", 3: "cash"}.get(request["payment"])
        if field is None or {"GMoney": "beat", "Cash": "cash"}.get(item["currency"]) != field:
            return fail("moneda_incompatible")
        price = item["prices"][duration - 1]
        # Solo las pieles caducan (dia, semana, mes o permanente); macetas y semillas tienen un precio unico.
        days = {1: 1, 2: 7, 3: 30, 4: 0}[duration] if item["type"] == SKIN else 0
        expires = now + days * 86400 if days else 0
        connection = self.connection
        with connection:
            if len(self.items(account)) >= 250:
                return fail("inventario_lleno", 3)
            connection.execute("INSERT OR IGNORE INTO character_settings(account) VALUES (?)", (account,))
            if not connection.execute(f"UPDATE character_settings SET {field} = {field} - ? WHERE account = ? AND {field} >= ?",
                                      (price, account, price)).rowcount:
                return fail("saldo_insuficiente", shop.NOCASH if field == "cash" else shop.NOMONEY)
            uid = connection.execute("SELECT MAX(COALESCE(MAX(uid),2999999)+1,3000000) FROM character_shop_items").fetchone()[0]
            connection.execute("INSERT INTO character_shop_items VALUES (?,?,?,?,?,?,?,?,?,?)",
                               (uid, account, GARDEN_ITEM, sn, duration, expires, now, price, field, 1))
        profile = self.characters.profile(account)
        balances = tuple(profile[k] for k in ("beat", "cash", "bonus_cash", "hearts", "points"))
        return (shop.encode_reply(shop.OK, uid, sn, balances, kind=GARDEN_ITEM, duration=duration, expires=expires, purchased=now, state=FREE),
                dict(request, result="comprado", uid=uid, name=item["name"], price=price, currency=field, expires=expires))

    def sell(self, account, body):
        """198 de tipo 0x11 -> 199: u8 resultado | u8 tipo | u32 uid | u32 Beat (0x005d5731). Tambien
        libera el candado. Se venden objetos guardados (no la piel basica ni lo que esta en uso)."""
        uid, = struct.unpack_from("<I", body, 1)
        items = self.items(account)
        sn = items.get(uid)
        refused = (SC_ITEM_SELL, struct.pack("<BBII", 0, GARDEN_ITEM, uid, self.characters.profile(account)["beat"]))
        if sn is None or sn == BASIC_SKIN or uid in self.in_use(account) or not ITEMS[sn]["sell"]:
            return [refused]
        row = self.connection.execute("SELECT price, currency FROM character_shop_items WHERE uid = ? AND account = ?",
                                      (uid, account)).fetchone()
        refund = int(row[0] * SELL_REFUND) if row and row[1] == "beat" else 0
        with self.connection:
            self.connection.execute("DELETE FROM character_shop_items WHERE uid = ? AND account = ?", (uid, account))
        profile = self.characters.profile(account)
        profile["beat"] = min(2147483647, profile["beat"] + refund)
        self.characters.update_profile(profile, account)
        return [(SC_ITEM_SELL, struct.pack("<BBII", 1, GARDEN_ITEM, uid, profile["beat"])), self.balances(account)]
