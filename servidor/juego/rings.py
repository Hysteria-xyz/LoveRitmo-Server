"""Anillos de pareja de la tienda (sistema antiguo 237-246, pestaña Corazon).

Se compran para otro jugador: 237 comprueba el nombre (238), 239 paga y 240 contesta. Cada miembro
recibe su accesorio (la version de chico o de chica que elige el propio cliente) y los dos reciben la
"pareja de anillo" (242). Al entrar en el juego, 245 pide la lista (246, paginada y siempre con un 00
final). Es independiente de la pareja nueva (272/273, diario y bodas).

239 (emisor 0x0046f87d), capturado en el juego: [u8 tipo][u32 SN general][u8][u32 cupon][char20 pareja]
[char50 nombre de pareja][u8 duracion][u8 tipo][u32 SN] x2 (los dos accesorios)[char40][u16 n][n bytes
de mensaje]. 240 (receptor 0x0046eae4): [u32 que se ignora][u8 resultado].
"""
import struct
import time

CS_REQ_USERINFO, SC_SEND_USERINFO = 237, 238
CS_REQ_MAKECOUPLE, SC_ANS_MAKECOUPLE = 239, 240
SC_SEND_ADDCOUPLE = 242
CS_REQ_RENEWCOUPLE, SC_ANS_RENEWCOUPLE = 243, 244
CS_REQ_COUPLEINFO, SC_ANS_COUPLEINFO = 245, 246

# Resultados de 240.
OK, NO_USER, NAME_TAKEN, WRONG_CONDITION = 1, 2, 3, 20

NAME, COUPLE_NAME = 20, 50
DAYS = {1: 1, 2: 7, 3: 30, 4: 0}       # duracion de la tienda: dia, semana, mes y permanente
PURCHASE_HEAD = 133                    # hasta la longitud del mensaje incluida


def decode_purchase(body):
    """239 -> dict, o None si no tiene la forma capturada."""
    if len(body) < PURCHASE_HEAD:
        return None
    length, = struct.unpack_from("<H", body, 131)
    if len(body) != PURCHASE_HEAD + length:
        return None
    kind, sn, _, coupon = struct.unpack_from("<BIBI", body, 0)
    duration, type_a, sn_a, type_b, sn_b = struct.unpack_from("<BBIBI", body, 80)
    return dict(kind=kind, item_sn=sn, coupon=coupon, partner=body[10:30].split(b"\0", 1)[0],
                couple_name=body[30:80].split(b"\0", 1)[0], duration=duration,
                accessories=((type_a, sn_a), (type_b, sn_b)))


def date_fields(timestamp):
    if not timestamp:
        return (0,) * 6
    moment = time.localtime(timestamp)
    return moment.tm_year, moment.tm_mon, moment.tm_mday, moment.tm_hour, moment.tm_min, moment.tm_sec


class RingStore:
    def __init__(self, connection, clock=time.time):
        self.connection = connection
        self.clock = clock
        with self.connection:
            self.connection.execute("""CREATE TABLE IF NOT EXISTS ring_couples (
                id INTEGER PRIMARY KEY AUTOINCREMENT, item_sn INTEGER NOT NULL, duration INTEGER NOT NULL,
                name BLOB NOT NULL, a INTEGER NOT NULL, b INTEGER NOT NULL, a_uid INTEGER NOT NULL,
                b_uid INTEGER NOT NULL, created INTEGER NOT NULL, expires INTEGER NOT NULL)""")

    def _now(self):
        return int(self.clock())

    def get(self, ring_id):
        row = self.connection.execute(
            "SELECT id, item_sn, duration, name, a, b, a_uid, b_uid, created, expires FROM ring_couples WHERE id = ?",
            (ring_id,)).fetchone()
        return self._record(row)

    @staticmethod
    def _record(row):
        if row is None:
            return None
        keys = ("id", "item_sn", "duration", "name", "a", "b", "a_uid", "b_uid", "created", "expires")
        return dict(zip(keys, row))

    def records_of(self, account):
        now = self._now()
        rows = self.connection.execute(
            "SELECT id, item_sn, duration, name, a, b, a_uid, b_uid, created, expires FROM ring_couples "
            "WHERE (a = ? OR b = ?) AND (expires = 0 OR expires > ?) ORDER BY id", (account, account, now)).fetchall()
        return [self._record(row) for row in rows]

    def ring_of_item(self, uid):
        """Id de la pareja de anillo a la que pertenece un accesorio, o 0."""
        row = self.connection.execute("SELECT id FROM ring_couples WHERE a_uid = ? OR b_uid = ?", (uid, uid)).fetchone()
        return row[0] if row else 0

    def buy(self, catalog, buyer, partner, request):
        """Cobra el anillo y da un accesorio a cada uno. Devuelve (resultado, registro o None, motivo).

        El cliente manda primero el accesorio para el genero de quien compra y despues el de la
        pareja (CoupleItemTable por "Avatar Gender", 0x004e6fe2)."""
        now = self._now()
        if partner is None or partner == buyer:
            return NO_USER, None, "sin_destino"
        entry = catalog.get(f"8:{request['item_sn']}")
        duration = request["duration"]
        if not entry or not entry.get("sell") or entry.get("currency") != "Cash" or duration not in DAYS:
            return WRONG_CONDITION, None, "objeto_no_vendible"
        if request["coupon"]:
            return WRONG_CONDITION, None, "cupon_pendiente"
        price = entry["prices"][duration - 1]
        if price <= 0:
            return WRONG_CONDITION, None, "precio_no_disponible"
        accessories = []
        for kind, sn in request["accessories"]:
            item = catalog.get(f"{kind}:{sn}")
            if kind != 7 or not item:
                return WRONG_CONDITION, None, "accesorio_desconocido"
            accessories.append(sn)
        owners = (buyer, partner)
        name = request["couple_name"][:COUPLE_NAME - 1]
        expires = now + DAYS[duration] * 86400 if DAYS[duration] else 0
        connection = self.connection
        with connection:
            if name and connection.execute("SELECT 1 FROM ring_couples WHERE name = ? AND (expires = 0 OR expires > ?)",
                                           (name, now)).fetchone():
                return NAME_TAKEN, None, "nombre_repetido"
            if connection.execute("SELECT 1 FROM ring_couples WHERE item_sn = ? AND ((a = ? AND b = ?) OR (a = ? AND b = ?)) "
                                  "AND (expires = 0 OR expires > ?)", (request["item_sn"], buyer, partner, partner, buyer, now)).fetchone():
                return WRONG_CONDITION, None, "ya_lo_tienen"
            connection.execute("INSERT OR IGNORE INTO character_settings(account) VALUES (?)", (buyer,))
            if not connection.execute("UPDATE character_settings SET cash = cash - ? WHERE account = ? AND cash >= ?",
                                      (price, buyer, price)).rowcount:
                return WRONG_CONDITION, None, "saldo_insuficiente"
            uids = {}
            for sn, owner in zip(accessories, owners):
                uid = connection.execute("SELECT MAX(COALESCE(MAX(uid), 2999999) + 1, 3000000) FROM character_shop_items").fetchone()[0]
                connection.execute("INSERT INTO character_shop_items VALUES (?,?,?,?,?,?,?,?,?,?)",
                                   (uid, owner, 7, sn, duration, expires, now, price if owner == buyer else 0, "cash", 1))
                uids[owner] = uid
            ring_id = connection.execute(
                "INSERT INTO ring_couples (item_sn, duration, name, a, b, a_uid, b_uid, created, expires) VALUES (?,?,?,?,?,?,?,?,?)",
                (request["item_sn"], duration, name, buyer, partner, uids[buyer], uids[partner], now, expires)).lastrowid
        return OK, self.get(ring_id), "comprado"


# --- paquetes ----------------------------------------------------------------------------------
def name_field(name, size=NAME):
    return name[:size - 1].ljust(size, b"\0")


def encode_member(account, name, uid):
    """Bloque de miembro de 33 bytes de 242 y 246 (0x0046868c y 0x005e2507): [u32 cuenta][char20]
    [u8 sin uso conocido][u64 clave del anillo en el inventario]. La clave es el primer u64 del
    accesorio en 18 y 2006; con ella el cliente activa el anillo (244)."""
    return struct.pack("<I", account) + name_field(name) + struct.pack("<BQ", 0, uid)


def encode_reward_item(uid, sn, ring_id, duration, expires):
    """2006 (receptor global 0x005d72a6), accesorio: [1][7][u32 uid][u32 sn][u8 puesto][u8 modo]
    [u64 clave][u64 id de la pareja de anillo][fecha 7 B][u32 cantidad] = 39 bytes. Con id != 0 el
    cliente contesta 243. modo: 1 permanente y 2 con caducidad (igual que hace 244)."""
    return (struct.pack("<BBIIBBQQ", 1, 7, uid, sn, 0, 1 if duration == 4 else 2, uid, ring_id)
            + struct.pack("<H5BI", *date_fields(expires), 1))


def encode_renew(ring_id):
    """244 [1][u64 id][u8 estado 1]: solo a miembros (con otro el cliente lee NULL)."""
    return struct.pack("<BQB", 1, ring_id, 1)


def encode_add(record, names):
    """242 [1][u64 id][miembro A][miembro B][u8 estado][char50 nombre][u8 tipo][fecha 7 B] = 134 bytes."""
    members = encode_member(record["a"], names(record["a"]), record["a_uid"]) + encode_member(record["b"], names(record["b"]), record["b_uid"])
    return (struct.pack("<BQ", 1, record["id"]) + members + bytes((1,)) + name_field(record["name"], COUPLE_NAME)
            + bytes((record["duration"],)) + struct.pack("<H5B", *date_fields(record["created"])))


def encode_entry(record, names):
    """Entrada de 246: [u64 id][u8 estado][u8 tipo][char50 nombre][miembro A][miembro B][fecha 7 B]."""
    members = encode_member(record["a"], names(record["a"]), record["a_uid"]) + encode_member(record["b"], names(record["b"]), record["b_uid"])
    return (struct.pack("<QBB", record["id"], 1, record["duration"]) + name_field(record["name"], COUPLE_NAME)
            + members + struct.pack("<H5B", *date_fields(record["created"])))


def encode_info(records, names, per_page=50):
    """246 paginado: [n] + n entradas; siempre termina con [0]."""
    pages = [bytes((len(records[i:i + per_page]),)) + b"".join(encode_entry(r, names) for r in records[i:i + per_page])
             for i in range(0, len(records), per_page)]
    return pages + [b"\0"]
