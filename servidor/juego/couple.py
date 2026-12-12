"""Parejas (sistema nuevo, 272/273), nivel de pareja (2007/2008) y Colgante del destino (269/270/271).

Formatos leidos de LoveRitmo.exe (9-dic-2026, analisis estatico). Ver SERVIDOR.md, seccion Parejas.

Propuesta: 272/1 [1][u32 destino][char20] -> el servidor reenvia 273/1 al destino (49 bytes), que abre
la ventana aceptar/rechazar. Respuesta 272/2 [2][u8 respuesta][u32 solicitante][char20][u32 yo][char20]:
1 = acepta y 2 = rechaza; 273/2 con resultado 1 lleva ademas el indice de la pareja (54 bytes). El servidor avisa a los dos con 273/2 (resultado
1 si, 2 no, 6 error), y al aceptar envia tambien 273/0xc (pareja creada: el cliente pone el nombre de la
pareja en el personaje) y 2008 con el nivel.

Diario de pareja: 272/5 [5][char20 nombre] -> 273/5 [5][1] + 491 bytes, o [5][0] si no tiene pareja.
Ruptura: 272/9 y 272/0xb -> [sel][1] a quien la pide, [0xa][1] / [0xb][1] al otro y 273/0xd a los dos.

Bodas: 272/0x65 [65][tipo][u32 destino][char20] -> 273/0x65 al destino; 272/0x66 (1 si, 2 no) ->
273/0x66 a los dos (1, 2 o 6). Con "si" se gasta el objeto 355 o 356 de quien pidio, 273/0x67 sale en
la sala (ceremonia) y 273/5 a los dos con casado = 1. Divorcio: 0x6d lo pide (la otra parte lo ve en
el diario y acepta con 0x6e) y 0x6f es inmediato por 20 corazones; los dos acaban con la pareja.

Los anillos de la tienda (sistema antiguo 237-246) estan en rings.py. Falta la tienda de objetos de
pareja: el inventario de pareja (272/7) solo tiene los cuatro basicos.
"""
import datetime
import struct
import time

CS_REQ_WRITEDESTINY, CS_REQ_READDESTINY, SC_ANS_READDESTINY = 269, 270, 271
CS_SEND_NEWCOUPLE, SC_SEND_NEWCOUPLE = 272, 273
CS_REQ_COUPLELEVELINFO, SC_ANS_COUPLELEVELINFO = 2007, 2008
CS_SEND_COUPLEJUDGEMENT, SC_BROADCAST_COUPLEJUDGEMENT = 147, 148

HANDLED = {CS_REQ_WRITEDESTINY, CS_REQ_READDESTINY, CS_SEND_NEWCOUPLE, CS_REQ_COUPLELEVELINFO}

SEL_PROPOSE, SEL_ANSWER, SEL_ANNOUNCE, SEL_INFO, SEL_MODIFY, SEL_INVENTORY = 1, 2, 3, 5, 6, 7
SEL_EXP, SEL_BREAKUP, SEL_BREAKUP_ACK, SEL_BREAKUP_NOW = 8, 9, 0xA, 0xB
SEL_CREATED, SEL_DESTROYED = 0xC, 0xD
ANSWER_YES, ANSWER_NO, ANSWER_ERROR = 1, 2, 6
# Bodas (cliente: 0x005f73d2, 0x005f80ce, 0x005dac1e, 0x00537bcf, 0x00820d75) y divorcio.
SEL_WEDDING_PROPOSE, SEL_WEDDING_ANSWER, SEL_WEDDING_MARRY = 0x65, 0x66, 0x67
SEL_DIVORCE, SEL_DIVORCE_ACCEPT, SEL_DIVORCE_NOW = 0x6d, 0x6e, 0x6f
SEL_WEDDING_DESTROYED, SEL_CEREMONY_END = 0x71, 0x74
DIVORCE_NOW_HEARTS = 20

NAME = 20
MESSAGE = 250
# Experiencia ACUMULADA para cada nivel de amor (newcoupleleveltable.slk del cliente; la barra del
# diario muestra exp / siguiente). "Boda feliz" pide nivel 15.
LEVEL_EXP = (0, 1575, 3675, 12075, 23625, 40950, 75950, 140950, 270950, 510950, 744000, 1254950,
             1998950, 3253900, 5252850, 8506750, 13759600, 22266350, 36025950, 58292300)
MAX_LEVEL = len(LEVEL_EXP)
# Por cancion terminada juntos en la misma sala: base + 5 x la experiencia de canción de los dos.
EXP_PER_GAME = 100
EXP_SONG_FACTOR = 5
PROPOSAL_TTL_S = 120

# Bodas: tipo 1 "Boda feliz" (objeto general 355, pide nivel de amor 15) y tipo 2 "Gran boda" (356).
WEDDING_HAPPY, WEDDING_GRAND = 1, 2
WEDDING_ITEMS = {WEDDING_HAPPY: 355, WEDDING_GRAND: 356}
WEDDING_HAPPY_LEVEL = 15

DESTINY_QUESTIONS = 30         # [0xb6bf24]
DESTINY_SIZE = 4 + 4 * DESTINY_QUESTIONS   # 269: [sel][3 bytes][30 x u32] = 124
INFO_SIZE = 493
MODIFY_SIZE = 288


# Inventario de pareja (273/7, receptor 0x005ede21): [7][1][n] + n registros de 29 bytes y
# siempre un [7][1][0] final. Con la lista vacia el cliente cree que no hay pareja (diario vacio y la
# tienda no deja comprar bodas). Al formarse la pareja se dan los basicos: joya, pose, fondo y skin
# (SN 1..4 de newcoupleiteminfotable), permanentes.
BASIC_ITEMS = (1, 2, 3, 4)
INVENTORY_ITEM = struct.Struct("<IIQBBIH5B")   # uid, sn, caducidad, estado, duracion, cantidad, fecha


DEFAULT_DECO = (2, 3, 4, 1)                    # pose, fondo, skin y joya basicos (orden de 273/5)
POSE_SNS = {2, 22, 23, 31, 44, 47, 48, 53, 77}  # SN de NewCouplePosTable.slk


def encode_inventory(items):
    """273/7: items = [(uid, sn, duracion, caducidad)] o None sin pareja. Los basicos usan uid = sn."""
    packets = []
    if items:
        records = []
        for uid, sn, duration, expires in items:
            date = datetime.datetime.fromtimestamp(expires).timetuple()[:6] if expires else (0,) * 6
            records.append(INVENTORY_ITEM.pack(uid, sn, 0, 2, duration, 1, *date))
        for i in range(0, len(records), 200):
            packets.append(bytes((SEL_INVENTORY, 1, len(records[i:i + 200]))) + b"".join(records[i:i + 200]))
    packets.append(bytes((SEL_INVENTORY, 1, 0)))
    return packets


def encode_answer(requester, requester_name, target, target_name, result, couple_index=0):
    """273/2 (receptor 0x005d974c): con resultado 1 lleva un u32 mas (indice de la pareja) tras el
    resultado, 54 bytes; con 2 o 6 son 50 bytes."""
    head = struct.pack("<BB", SEL_ANSWER, result)
    if result == ANSWER_YES:
        head += struct.pack("<I", couple_index)
    return head + struct.pack("<I", requester) + name_field(requester_name) + struct.pack("<I", target) + name_field(target_name)


def exp_needed(level):
    """Experiencia acumulada para llegar a level + 1."""
    return LEVEL_EXP[min(level, MAX_LEVEL - 1)]


def level_for(exp):
    return max(level for level in range(1, MAX_LEVEL + 1) if LEVEL_EXP[level - 1] <= exp)


def name_field(name):
    return name[:NAME - 1].ljust(NAME, b"\0")


class CoupleStore:
    def __init__(self, connection, clock=time.time):
        self.connection = connection
        self.clock = clock
        self.proposals = {}    # destino -> (solicitante, hora)
        with self.connection:
            self.connection.execute("""CREATE TABLE IF NOT EXISTS couples (
                idx INTEGER PRIMARY KEY AUTOINCREMENT, a INTEGER NOT NULL UNIQUE, b INTEGER NOT NULL UNIQUE,
                level INTEGER NOT NULL DEFAULT 1, exp INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL,
                deco BLOB NOT NULL DEFAULT X'', title INTEGER NOT NULL DEFAULT 0,
                title_flag INTEGER NOT NULL DEFAULT 0, message BLOB NOT NULL DEFAULT X'')""")
            self.connection.execute("""CREATE TABLE IF NOT EXISTS destiny (
                account INTEGER PRIMARY KEY, answers BLOB, wanted BLOB)""")
            # Bodas: columnas nuevas en bases ya creadas.
            columns = {row[1] for row in self.connection.execute("PRAGMA table_info(couples)")}
            for column in ("married", "wedding_type", "wedding_date", "divorce_by"):
                if column not in columns:
                    self.connection.execute(f"ALTER TABLE couples ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0")
            # Objetos de pareja comprados en la tienda (tipo 11): son de la pareja, no de cada uno.
            self.connection.execute("""CREATE TABLE IF NOT EXISTS couple_items (
                uid INTEGER PRIMARY KEY AUTOINCREMENT, couple INTEGER NOT NULL, sn INTEGER NOT NULL,
                duration INTEGER NOT NULL, expires INTEGER NOT NULL, purchased INTEGER NOT NULL)""")
            self.connection.execute("INSERT OR IGNORE INTO sqlite_sequence (name, seq) SELECT 'couple_items', 1000 "
                                    "WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'couple_items')")
        self.weddings = {}     # destino -> (quien propone, tipo, hora)

    # --- parejas -------------------------------------------------------------------------------
    def couple_of(self, account):
        row = self.connection.execute(
            "SELECT idx, a, b, level, exp, created, deco, title, title_flag, message, married, wedding_type, wedding_date, "
            "divorce_by FROM couples WHERE a = ? OR b = ?", (account, account)).fetchone()
        if row is None:
            return None
        keys = ("idx", "a", "b", "level", "exp", "created", "deco", "title", "title_flag", "message",
                "married", "wedding_type", "wedding_date", "divorce_by")
        return dict(zip(keys, row))

    def partner(self, account):
        couple = self.couple_of(account)
        if couple is None:
            return None
        return couple["b"] if couple["a"] == account else couple["a"]

    def level(self, account):
        couple = self.couple_of(account)
        return couple["level"] if couple else 0

    def propose(self, requester, target):
        """Devuelve True si la propuesta queda pendiente para target."""
        if requester == target or self.couple_of(requester) or self.couple_of(target):
            return False
        now = self.clock()
        self.proposals = {t: p for t, p in self.proposals.items() if now - p[1] <= PROPOSAL_TTL_S}
        self.proposals[target] = (requester, now)
        return True

    def answer(self, target, requester, accepted):
        """Resuelve la propuesta de requester a target. Devuelve la pareja creada, None si se rechaza
        o False si no habia propuesta valida."""
        pending = self.proposals.get(target)
        if pending is None or pending[0] != requester or self.clock() - pending[1] > PROPOSAL_TTL_S:
            return False
        del self.proposals[target]
        if not accepted:
            return None
        if self.couple_of(requester) or self.couple_of(target):
            return False
        with self.connection:
            self.connection.execute("INSERT INTO couples (a, b, created) VALUES (?, ?, ?)", (requester, target, self.clock()))
        return self.couple_of(target)

    def break_up(self, account):
        couple = self.couple_of(account)
        if couple is None:
            return None
        with self.connection:
            self.connection.execute("DELETE FROM couples WHERE idx = ?", (couple["idx"],))
            self.connection.execute("DELETE FROM couple_items WHERE couple = ?", (couple["idx"],))
        return couple

    # --- objetos de pareja -------------------------------------------------------------------------
    def inventory(self, account):
        """[(uid, sn, duracion, caducidad)] con los cuatro basicos y lo comprado vigente; None sin pareja."""
        couple = self.couple_of(account)
        if couple is None:
            return None
        bought = self.connection.execute(
            "SELECT uid, sn, duration, expires FROM couple_items WHERE couple = ? AND (expires = 0 OR expires > ?) ORDER BY uid",
            (couple["idx"], int(self.clock()))).fetchall()
        return [(sn, sn, 4, 0) for sn in BASIC_ITEMS] + [tuple(row) for row in bought]

    def buy_item(self, account, sn, duration, expires, pay):
        """Compra el objeto de pareja sn. pay() cobra dentro de la misma transaccion y devuelve True
        si alcanza. Devuelve (resultado, uid): 'comprado', 'sin_pareja', 'ya_lo_tienen' o 'saldo_insuficiente'."""
        couple = self.couple_of(account)
        if couple is None:
            return "sin_pareja", None
        if sn in {item[1] for item in self.inventory(account)}:
            return "ya_lo_tienen", None
        with self.connection:
            if not pay():
                return "saldo_insuficiente", None
            uid = self.connection.execute(
                "INSERT INTO couple_items (couple, sn, duration, expires, purchased) VALUES (?, ?, ?, ?, ?)",
                (couple["idx"], sn, duration, expires, int(self.clock()))).lastrowid
        return "comprado", uid

    def modify(self, account, body):
        """272/6: decoraciones (4 x (sn, uid)), titulo, bandera de titulo y mensaje."""
        couple = self.couple_of(account)
        if couple is None or len(body) != MODIFY_SIZE:
            return False
        deco = b"".join(body[1 + 8 * i:5 + 8 * i] for i in range(4))   # solo los sn
        title, flag = struct.unpack_from("<IB", body, 33)
        message = body[38:38 + MESSAGE].split(b"\0", 1)[0]
        with self.connection:
            self.connection.execute("UPDATE couples SET deco = ?, title = ?, title_flag = ?, message = ? WHERE idx = ?",
                                    (deco, title, flag, message, couple["idx"]))
        return True

    def add_exp(self, account, amount=EXP_PER_GAME):
        """Devuelve (nivel anterior, nivel nuevo, exp) o None si no tiene pareja."""
        couple = self.couple_of(account)
        if couple is None:
            return None
        exp = min(LEVEL_EXP[-1], couple["exp"] + amount)
        level = max(couple["level"], level_for(exp))
        with self.connection:
            self.connection.execute("UPDATE couples SET level = ?, exp = ? WHERE idx = ?", (level, exp, couple["idx"]))
        return couple["level"], level, exp

    # --- bodas -----------------------------------------------------------------------------------
    def propose_wedding(self, requester, target, kind):
        """True si requester puede pedir boda a target (son pareja y no estan casados)."""
        couple = self.couple_of(requester)
        if couple is None or self.partner(requester) != target or couple["married"] or kind not in WEDDING_ITEMS:
            return False
        if kind == WEDDING_HAPPY and couple["level"] < WEDDING_HAPPY_LEVEL:
            return False
        now = self.clock()
        self.weddings = {t: p for t, p in self.weddings.items() if now - p[2] <= PROPOSAL_TTL_S}
        self.weddings[target] = (requester, kind, now)
        return True

    def answer_wedding(self, target, requester, kind):
        """Quita la peticion pendiente; True si existia con ese tipo."""
        pending = self.weddings.get(target)
        if pending is None or pending[:2] != (requester, kind) or self.clock() - pending[2] > PROPOSAL_TTL_S:
            return False
        del self.weddings[target]
        return True

    def marry(self, account, kind):
        couple = self.couple_of(account)
        if couple is None or couple["married"]:
            return None
        with self.connection:
            self.connection.execute("UPDATE couples SET married = 1, wedding_type = ?, wedding_date = ? WHERE idx = ?",
                                    (kind, int(self.clock()), couple["idx"]))
        return self.couple_of(account)

    def request_divorce(self, account):
        """272/0x6d: queda pedido; la pareja lo ve en el diario (273/5, u32 en 121) y acepta con 0x6e."""
        couple = self.couple_of(account)
        if couple is None or not couple["married"]:
            return False
        with self.connection:
            self.connection.execute("UPDATE couples SET divorce_by = ? WHERE idx = ?", (account, couple["idx"]))
        return True

    def accept_divorce(self, account):
        """272/0x6e de la otra parte: divorcio y fin de la pareja. Devuelve la pareja borrada o None."""
        couple = self.couple_of(account)
        if couple is None or not couple["married"] or couple["divorce_by"] in (0, account):
            return None
        return self.break_up(account)

    # --- colgante del destino --------------------------------------------------------------------
    def write_destiny(self, account, body):
        if len(body) != DESTINY_SIZE or body[0] not in (1, 2):
            return False
        answers = struct.unpack_from("<30I", body, 4)
        if any(a > DESTINY_QUESTIONS for a in answers) or body[1] > 2:
            return False
        column = "answers" if body[0] == 1 else "wanted"
        with self.connection:
            self.connection.execute("INSERT OR IGNORE INTO destiny (account) VALUES (?)", (account,))
            self.connection.execute(f"UPDATE destiny SET {column} = ? WHERE account = ?", (bytes(body), account))
        return True

    def read_destiny(self, selector, account):
        """271: [sel][u32 cuenta][1] + datos guardados, o [sel][u32][0] rellenado a 129 bytes."""
        column = "answers" if selector == 1 else "wanted"
        row = self.connection.execute(f"SELECT {column} FROM destiny WHERE account = ?", (account,)).fetchone()
        head = struct.pack("<BI", selector, account)
        if row is None or row[0] is None:
            return (head + b"\0").ljust(129, b"\0")
        saved = bytes(row[0])
        if selector == 1:
            return head + b"\x01" + saved[1:3] + saved[4:]      # genero, edad, 30 respuestas (128)
        return head + b"\x01" + saved[1:4] + saved[4:]          # genero buscado, edad min y max (129)


# --- paquetes ----------------------------------------------------------------------------------
def decode_propose(body):
    if len(body) != 25 or body[0] != SEL_PROPOSE:
        return None
    return struct.unpack_from("<I", body, 1)[0]


def decode_answer(body):
    """272/2 -> (acepta, solicitante, quien responde). 1 = acepta, 2 = rechaza (0x005f7b93:
    sete al; inc eax)."""
    if len(body) != 50 or body[0] != SEL_ANSWER or body[1] not in (1, 2):
        return None
    return body[1] == 1, struct.unpack_from("<I", body, 2)[0], struct.unpack_from("<I", body, 26)[0]


def encode_pair(selector, first, first_name, second, second_name, result=None):
    head = bytes((selector,)) if result is None else bytes((selector, result))
    return head + struct.pack("<I", first) + name_field(first_name) + struct.pack("<I", second) + name_field(second_name)


def decode_wedding_propose(body):
    """272/0x65 [65][u8 tipo][u32 destino][char20] -> (tipo, destino)."""
    if len(body) != 26 or body[0] != SEL_WEDDING_PROPOSE:
        return None
    return body[1], struct.unpack_from("<I", body, 2)[0]


def decode_wedding_answer(body):
    """272/0x66 [66][u8 respuesta 1 si / 2 no][u8 tipo][u32 A][char20][u32 B][char20] -> (si, tipo, A)."""
    if len(body) != 51 or body[0] != SEL_WEDDING_ANSWER or body[1] not in (1, 2):
        return None
    return body[1] == 1, body[2], struct.unpack_from("<I", body, 3)[0]


def encode_wedding(selector, kind, first, first_name, second, second_name, result=None):
    """273/0x65 y 0x67 (50 bytes) y 0x66 con resultado (51): [sel][(resultado)][tipo][u32][char20][u32][char20]."""
    head = bytes((selector,)) if result is None else bytes((selector, result))
    return head + bytes((kind,)) + struct.pack("<I", first) + name_field(first_name) + struct.pack("<I", second) + name_field(second_name)


def encode_wedding_destroyed(couple):
    """273/0x71 [71][u32 pareja][u32 A][u32 B]: quita el estado de casados en la sala."""
    return struct.pack("<BIII", SEL_WEDDING_DESTROYED, couple["idx"], couple["a"], couple["b"])


def encode_created(selector, couple):
    return struct.pack("<BIII", selector, couple["idx"], couple["a"], couple["b"])


def encode_exp(old_level, new_level, exp):
    return struct.pack("<BBIB", SEL_EXP, new_level, exp, old_level)


def encode_member(account, name, appearance, whole_set=0xFFFFFFFF, accessories=()):
    from servidor.juego.avatar_inventory import avatar_body
    head, face, top, bottom, shoes = appearance
    gender, form = avatar_body(appearance)
    acc_list = tuple(accessories)[:255]
    # Mismo orden que 554: genero (sin el la chica sale sin cara), indice de cuerpo, ranura 1 (cara),
    # ranura 0 (cabeza), 2, 3, 4, conjunto completo, 4 bytes de relleno, visible=1 y accesorios.
    return (struct.pack("<I", account) + name_field(name) + bytes((gender,))
            + struct.pack("<7I", form, face, head, top, bottom, shoes, whole_set)
            + struct.pack("<I", 0) + bytes((1, len(acc_list)))
            + b"".join(struct.pack("<I", sn) for sn in acc_list))


def encode_info(couple, members, owned=None):
    """273/5 con exito. members: [(cuenta, nombre, apariencia[, conjunto, accesorios])] de a y b; owned: SN del inventario de
    pareja (una decoracion que ya no se tiene, p. ej. caducada, vuelve a la basica)."""
    body = bytearray(375)
    body[0:2] = bytes((SEL_INFO, 1))
    struct.pack_into("<I", body, 2, couple["idx"])
    # Las cuatro decoraciones elegidas: pose, fondo, skin y joya. El cliente busca cada una en el
    # inventario de pareja; con 0 no la encuentra y se cierra (0x0063db85). Por defecto, las basicas.
    chosen = [sn if sn and (owned is None or sn in owned) else default for sn, default in zip(struct.unpack("<4I", couple["deco"].ljust(16, b"\0")[:16]), DEFAULT_DECO)]
    if chosen[0] not in POSE_SNS:
        # La pose se busca en NewCouplePosTable sin comprobar (0x008301a1): otra cierra a los dos.
        chosen[0] = DEFAULT_DECO[0]
    struct.pack_into("<4I", body, 6, *chosen)
    struct.pack_into("<I", body, 22, couple["title"])
    body[34] = couple["level"]
    struct.pack_into("<I", body, 35, couple["exp"])
    body[40] = couple["title_flag"]
    if couple.get("married"):
        # Casados (receptor 0x005ec179): 39 = casado (el cliente lo copia a su personaje), 40 = anillo
        # de boda 1..12 (weddingring.slk), 49 = historia de boda (weddingstory) y la fecha en 97/101/105.
        body[39] = 1
        body[40] = 1
        body[49] = 1
        wedding = datetime.date.fromtimestamp(couple["wedding_date"] or couple["created"])
        struct.pack_into("<3I", body, 97, wedding.year, wedding.month, wedding.day)
    # 121: quien pidio el divorcio (la otra parte ve la ventana para aceptarlo).
    struct.pack_into("<I", body, 121, couple.get("divorce_by") or 0)
    # Offset 61: nivel del arbol del amor (wedding_loveTree_level, 0x0042dc80 sin comprobar). Una
    # fecha ahi cerraba el juego al abrir la info de pareja; la fecha de inicio va en 85/89/93.
    struct.pack_into("<I", body, 61, 0)
    start = datetime.date.fromtimestamp(couple["created"])
    struct.pack_into("<3I", body, 85, start.year, start.month, start.day)
    body[125:125 + MESSAGE] = couple["message"][:MESSAGE - 1].ljust(MESSAGE, b"\0")
    payload = bytes(body) + b"".join(encode_member(*m) for m in members)
    acc_total = sum(min(len(m[4]), 255) for m in members if len(m) > 4)
    assert len(payload) == INFO_SIZE + 4 * acc_total
    return payload
