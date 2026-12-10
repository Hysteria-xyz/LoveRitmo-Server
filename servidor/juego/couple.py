"""Parejas (sistema nuevo, 272/273), nivel de pareja (2007/2008) y Colgante del destino (269/270/271).

Formatos leidos de LoveRitmo.exe (9-dic-2026, analisis estatico). Ver SERVIDOR.md, seccion Parejas.

Propuesta: 272/1 [1][u32 destino][char20] -> el servidor reenvia 273/1 al destino (49 bytes), que abre
la ventana aceptar/rechazar. Respuesta 272/2 [2][u8 respuesta][u32 solicitante][char20][u32 yo][char20]:
la respuesta va invertida, 0 = acepta y 1 = rechaza. El servidor avisa a los dos con 273/2 (resultado
1 si, 2 no, 6 error), y al aceptar envia tambien 273/0xc (pareja creada: el cliente pone el nombre de la
pareja en el personaje) y 2008 con el nivel.

Diario de pareja: 272/5 [5][char20 nombre] -> 273/5 [5][1] + 491 bytes, o [5][0] si no tiene pareja.
Ruptura: 272/9 y 272/0xb -> [sel][1] a quien la pide, [0xa][1] / [0xb][1] al otro y 273/0xd a los dos.

No se implementa el sistema antiguo de anillos (239-246, solo lista vacia), ni las bodas (selectores
0x65 en adelante), ni el inventario de objetos de pareja (272/7 contesta lista vacia).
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

NAME = 20
MESSAGE = 250
MAX_LEVEL = 15                 # 0x00471fe1: el objeto 0x163 solo sirve con nivel < 15
EXP_PER_GAME = 10              # partida terminada en la misma sala que la pareja
PROPOSAL_TTL_S = 120

DESTINY_QUESTIONS = 30         # [0xb6bf24]
DESTINY_SIZE = 4 + 4 * DESTINY_QUESTIONS   # 269: [sel][3 bytes][30 x u32] = 124
INFO_SIZE = 493
MODIFY_SIZE = 288


def exp_needed(level):
    """Experiencia para pasar de level a level + 1."""
    return 50 * level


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

    # --- parejas -------------------------------------------------------------------------------
    def couple_of(self, account):
        row = self.connection.execute(
            "SELECT idx, a, b, level, exp, created, deco, title, title_flag, message FROM couples WHERE a = ? OR b = ?",
            (account, account)).fetchone()
        if row is None:
            return None
        keys = ("idx", "a", "b", "level", "exp", "created", "deco", "title", "title_flag", "message")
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
        return couple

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
        level, exp = couple["level"], couple["exp"] + amount
        while level < MAX_LEVEL and exp >= exp_needed(level):
            exp -= exp_needed(level)
            level += 1
        if level >= MAX_LEVEL:
            exp = 0
        with self.connection:
            self.connection.execute("UPDATE couples SET level = ?, exp = ? WHERE idx = ?", (level, exp, couple["idx"]))
        return couple["level"], level, exp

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
    """272/2 -> (acepta, solicitante, quien responde)."""
    if len(body) != 50 or body[0] != SEL_ANSWER or body[1] > 1:
        return None
    return body[1] == 0, struct.unpack_from("<I", body, 2)[0], struct.unpack_from("<I", body, 26)[0]


def encode_pair(selector, first, first_name, second, second_name, result=None):
    head = bytes((selector,)) if result is None else bytes((selector, result))
    return head + struct.pack("<I", first) + name_field(first_name) + struct.pack("<I", second) + name_field(second_name)


def encode_created(selector, couple):
    return struct.pack("<BIII", selector, couple["idx"], couple["a"], couple["b"])


def encode_exp(old_level, new_level, exp):
    return struct.pack("<BBIB", SEL_EXP, new_level, exp, old_level)


def encode_member(account, name, appearance):
    from servidor.juego.avatar_inventory import avatar_body
    head, face, top, bottom, shoes = appearance
    # Mismo orden que 554: indice de cuerpo, ranura 1 (cara), ranura 0 (cabeza), 2, 3, 4 y conjunto completo.
    return (struct.pack("<I", account) + name_field(name) + b"\0"
            + struct.pack("<7I", avatar_body(appearance)[1], face, head, top, bottom, shoes, 0xFFFFFFFF)
            + struct.pack("<I", 0) + b"\x01\x00")


def encode_info(couple, members):
    """273/5 con exito. members: [(cuenta, nombre, apariencia)] de a y b."""
    body = bytearray(375)
    body[0:2] = bytes((SEL_INFO, 1))
    struct.pack_into("<I", body, 2, couple["idx"])
    deco = couple["deco"].ljust(16, b"\0")
    body[6:22] = deco[:16]
    struct.pack_into("<I", body, 22, couple["title"])
    body[34] = couple["level"]
    struct.pack_into("<I", body, 35, couple["exp"])
    body[40] = couple["title_flag"]
    struct.pack_into("<I", body, 61, int(couple["created"]))
    start = datetime.date.fromtimestamp(couple["created"])
    struct.pack_into("<3I", body, 85, start.year, start.month, start.day)
    body[125:125 + MESSAGE] = couple["message"][:MESSAGE - 1].ljust(MESSAGE, b"\0")
    payload = bytes(body) + b"".join(encode_member(*m) for m in members)
    assert len(payload) == INFO_SIZE
    return payload


def encode_judgement_relay(slot, body):
    """147 [u16 nota][u32][u16 carril][u8 juicio][f32] -> 148 con una sola entrada de la segunda lista."""
    note = body[:2]
    return note + b"\0" + b"\x01" + bytes((slot,)) + body[2:]
