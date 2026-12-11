"""Mensajero (lista de amigos) de LoveRitmo: paquetes 500-569 "MSN".

Formatos leidos de LoveRitmo.exe (9-dic-2026). Todos los receptores viven en CGameStage_Community
(ctor 0x00451ad8), que siempre esta activo. Los identificadores de usuario son los del personaje
(la cuenta). Nombres: char[20] terminados en NUL.

Grupos con significado fijo (0x00442071, receptor 519, menus):
  0 bloqueados · 1 solicitudes enviadas · 2 solicitudes recibidas · 3 amigos · >= 4 grupos propios.
La lista principal oculta los indices 0 y 1; los grupos deben llegar (504) antes que los usuarios (505).

Flujo al entrar al lobby (500): 502 maximo de amigos -> 504 grupos -> 505 usuarios -> 506 por cada
amigo conectado, y 506 propio a los amigos conectados. Al salir, 507 a los amigos conectados.
No se envian 501, 524 ni 552: no tienen receptor en este cliente.
"""
import struct

CS_REQ_MSNON, SC_SEND_MSNON = 500, 502
SC_SEND_GROUPLIST, SC_SEND_MSNLIST, SC_SEND_CONNECT, SC_SEND_UNCONNECT = 504, 505, 506, 507
CS_GROUPADD, SC_GROUPADD, CS_GROUPSUB, SC_GROUPSUB = 508, 509, 510, 511
CS_GROUPRENEW, SC_GROUPRENEW, CS_GROUPMOVE, SC_GROUPMOVE = 512, 513, 514, 515
CS_USERDEL, CS_REQCONNECT, SC_REQCONNECT, SC_SENDCONNECT = 516, 517, 518, 519
CS_REQACCEPT, SC_REQACCEPT, SC_SENDACCEPT = 520, 521, 522
CS_REQWHISPER, SC_REQWHISPER, SC_SENDWHISPER = 536, 537, 538
CS_REQINSTANCE, SC_REQINSTANCE, SC_SENDINSTANCE = 541, 542, 543
CS_CHARINFORENEW = 555
CS_BLOCKED_LIST, SC_BLOCKED_LIST, CS_BLOCKED_ADD, SC_BLOCKED_ADD, CS_BLOCKED_DEL, SC_BLOCKED_DEL = 564, 565, 566, 567, 568, 569

HANDLED = {CS_REQ_MSNON, CS_GROUPADD, CS_GROUPSUB, CS_GROUPRENEW, CS_GROUPMOVE, CS_USERDEL, CS_REQCONNECT,
           CS_REQACCEPT, CS_REQWHISPER, CS_REQINSTANCE, CS_CHARINFORENEW, CS_BLOCKED_LIST, CS_BLOCKED_ADD, CS_BLOCKED_DEL}

GROUP_BLOCKED, GROUP_SENT, GROUP_RECEIVED, GROUP_FRIENDS = 0, 1, 2, 3
SYSTEM_GROUPS = ((GROUP_BLOCKED, b"Bloqueados"), (GROUP_SENT, b"Enviadas"), (GROUP_RECEIVED, b"Solicitudes"), (GROUP_FRIENDS, b"Amigos"))
MAX_CUSTOM_GROUPS = 18          # 0x00441ab9: (grupos - 3) < 20, con 4 de sistema
MAX_FRIENDS = 100
LIST_RECORDS_PER_PACKET = 170   # 46 bytes por registro en un bufer de 0x2000
NAME = 20
ICON = 0                        # +0x21 del usuario: probablemente el genero; sin confirmar

# 518 SC_MSN_REQCONNECT
REQ_OK, REQ_NO_USER, REQ_OVER_LIMIT, REQ_ALREADY, REQ_SELF = 1, 2, 3, 4, 5
# 567 SC_MSN_BLOCKED_ADD
BLOCK_OK, BLOCK_NO_USER, BLOCK_SELF, BLOCK_ALREADY, BLOCK_FRIEND = 1, 2, 3, 4, 5

PROFILE_SIZE = 131              # 555: char[100] descripcion, char[19] cumpleaños, 3 x u32 diario


def name_field(name):
    return name[:NAME - 1].ljust(NAME, b"\0")


def read_name(body, offset=0):
    return body[offset:offset + NAME].split(b"\0", 1)[0]


class MessengerStore:
    def __init__(self, connection):
        self.connection = connection
        with self.connection:
            # grp: 1 enviada, 2 recibida, >= 3 amigo en ese grupo.
            self.connection.execute("""CREATE TABLE IF NOT EXISTS msn_relations (
                owner INTEGER NOT NULL, other INTEGER NOT NULL, grp INTEGER NOT NULL,
                PRIMARY KEY (owner, other))""")
            self.connection.execute("""CREATE TABLE IF NOT EXISTS msn_groups (
                owner INTEGER NOT NULL, grp INTEGER NOT NULL, name BLOB NOT NULL, PRIMARY KEY (owner, grp))""")
            self.connection.execute("""CREATE TABLE IF NOT EXISTS msn_blocks (
                owner INTEGER NOT NULL, blocked INTEGER NOT NULL, PRIMARY KEY (owner, blocked))""")
            self.connection.execute("""CREATE TABLE IF NOT EXISTS msn_profile (
                account INTEGER PRIMARY KEY, description BLOB NOT NULL, birthday BLOB NOT NULL,
                background INTEGER NOT NULL, skin INTEGER NOT NULL, pose INTEGER NOT NULL)""")

    # --- personajes ------------------------------------------------------------------------------
    def name_of(self, account):
        row = self.connection.execute("SELECT creation FROM characters WHERE account = ?", (account,)).fetchone()
        return bytes(row[0][:NAME]).split(b"\0", 1)[0] if row else None

    def account_by_name(self, name):
        if getattr(self, "_names", None) is None:
            from servidor.juego.characters import NameIndex
            self._names = NameIndex(self.connection, lambda raw: raw.split(b"\0", 1)[0].upper(), NAME)
        return self._names.lookup(name)

    # --- relaciones ------------------------------------------------------------------------------
    def relation(self, owner, other):
        row = self.connection.execute("SELECT grp FROM msn_relations WHERE owner = ? AND other = ?", (owner, other)).fetchone()
        return row[0] if row else None

    def count(self, owner):
        return self.connection.execute("SELECT COUNT(*) FROM msn_relations WHERE owner = ?", (owner,)).fetchone()[0]

    def relations(self, owner):
        """[(otro, grupo)] de la lista de owner (solicitudes incluidas, bloqueados no)."""
        return self.connection.execute("SELECT other, grp FROM msn_relations WHERE owner = ? ORDER BY rowid", (owner,)).fetchall()

    def friends(self, owner):
        """Amigos confirmados (grupo >= 3)."""
        return [r[0] for r in self.connection.execute("SELECT other FROM msn_relations WHERE owner = ? AND grp >= 3", (owner,))]

    def is_blocked(self, owner, other):
        return self.connection.execute("SELECT 1 FROM msn_blocks WHERE owner = ? AND blocked = ?", (owner, other)).fetchone() is not None

    def request(self, owner, target_name):
        """517: devuelve (resultado, cuenta destino)."""
        target = self.account_by_name(target_name)
        if target is None:
            return REQ_NO_USER, None
        if target == owner:
            return REQ_SELF, target
        if self.is_blocked(target, owner):
            return REQ_NO_USER, None   # no se revela el bloqueo
        if self.relation(owner, target) is not None or self.relation(target, owner) is not None or self.is_blocked(owner, target):
            return REQ_ALREADY, target
        if self.count(owner) >= MAX_FRIENDS or self.count(target) >= MAX_FRIENDS:
            return REQ_OVER_LIMIT, target
        with self.connection:
            self.connection.execute("INSERT INTO msn_relations VALUES (?, ?, ?)", (owner, target, GROUP_SENT))
            self.connection.execute("INSERT INTO msn_relations VALUES (?, ?, ?)", (target, owner, GROUP_RECEIVED))
        return REQ_OK, target

    def accept(self, owner, requester):
        """520: owner acepta la solicitud de requester."""
        if self.relation(owner, requester) != GROUP_RECEIVED or self.relation(requester, owner) != GROUP_SENT:
            return False
        with self.connection:
            self.connection.execute("UPDATE msn_relations SET grp = ? WHERE (owner = ? AND other = ?) OR (owner = ? AND other = ?)",
                                    (GROUP_FRIENDS, owner, requester, requester, owner))
        return True

    def delete(self, owner, other):
        """516: borrar, rechazar o paso previo a bloquear. Quita las dos direcciones."""
        with self.connection:
            cursor = self.connection.execute("DELETE FROM msn_relations WHERE (owner = ? AND other = ?) OR (owner = ? AND other = ?)",
                                             (owner, other, other, owner))
        return cursor.rowcount > 0

    # --- grupos ------------------------------------------------------------------------------------
    def groups(self, owner):
        custom = [(g, bytes(n)) for g, n in self.connection.execute("SELECT grp, name FROM msn_groups WHERE owner = ? ORDER BY grp", (owner,))]
        return list(SYSTEM_GROUPS) + custom

    def add_group(self, owner, name):
        name = name.split(b"\0", 1)[0][:NAME - 1]
        rows = self.connection.execute("SELECT grp, name FROM msn_groups WHERE owner = ?", (owner,)).fetchall()
        if not name.strip() or len(rows) >= MAX_CUSTOM_GROUPS or any(bytes(n).upper() == name.upper() for _, n in rows):
            return None
        group = max([g for g, _ in rows] + [GROUP_FRIENDS]) + 1
        with self.connection:
            self.connection.execute("INSERT INTO msn_groups VALUES (?, ?, ?)", (owner, group, name))
        return group

    def custom_group(self, owner, group):
        return group > GROUP_FRIENDS and self.connection.execute(
            "SELECT 1 FROM msn_groups WHERE owner = ? AND grp = ?", (owner, group)).fetchone() is not None

    def delete_group(self, owner, group):
        if not self.custom_group(owner, group):
            return False
        with self.connection:
            self.connection.execute("UPDATE msn_relations SET grp = ? WHERE owner = ? AND grp = ?", (GROUP_FRIENDS, owner, group))
            self.connection.execute("DELETE FROM msn_groups WHERE owner = ? AND grp = ?", (owner, group))
        return True

    def rename_group(self, owner, group, name):
        name = name.split(b"\0", 1)[0][:NAME - 1]
        if not name.strip() or not self.custom_group(owner, group):
            return False
        with self.connection:
            self.connection.execute("UPDATE msn_groups SET name = ? WHERE owner = ? AND grp = ?", (name, owner, group))
        return True

    def move(self, owner, other, group):
        current = self.relation(owner, other)
        if current is None or current < GROUP_FRIENDS or not (group == GROUP_FRIENDS or self.custom_group(owner, group)):
            return False
        with self.connection:
            self.connection.execute("UPDATE msn_relations SET grp = ? WHERE owner = ? AND other = ?", (group, owner, other))
        return True

    # --- bloqueos ------------------------------------------------------------------------------------
    def blocked(self, owner):
        return [r[0] for r in self.connection.execute("SELECT blocked FROM msn_blocks WHERE owner = ? ORDER BY rowid", (owner,))]

    def block(self, owner, name):
        target = self.account_by_name(name)
        if target is None:
            return BLOCK_NO_USER, None
        if target == owner:
            return BLOCK_SELF, target
        if self.is_blocked(owner, target):
            return BLOCK_ALREADY, target
        if (self.relation(owner, target) or 0) >= GROUP_FRIENDS:
            return BLOCK_FRIEND, target   # el cliente borra al amigo (516) antes de bloquearlo
        with self.connection:
            self.connection.execute("DELETE FROM msn_relations WHERE (owner = ? AND other = ?) OR (owner = ? AND other = ?)",
                                    (owner, target, target, owner))
            self.connection.execute("INSERT INTO msn_blocks VALUES (?, ?)", (owner, target))
        return BLOCK_OK, target

    def unblock(self, owner, name):
        target = self.account_by_name(name)
        if target is None:
            return False
        with self.connection:
            cursor = self.connection.execute("DELETE FROM msn_blocks WHERE owner = ? AND blocked = ?", (owner, target))
        return cursor.rowcount > 0

    # --- perfil del diario (555) -----------------------------------------------------------------
    def save_profile(self, account, body, owns=lambda value: False):
        if len(body) != PROFILE_SIZE:
            return False
        description, birthday = body[:100].split(b"\0", 1)[0], body[100:119].split(b"\0", 1)[0]
        background, skin, pose = (v if v and owns(v) else 0 for v in struct.unpack_from("<3I", body, 119))
        with self.connection:
            self.connection.execute("INSERT OR REPLACE INTO msn_profile VALUES (?, ?, ?, ?, ?, ?)",
                                    (account, description, birthday, background, skin, pose))
        return True

    def profile(self, account):
        row = self.connection.execute("SELECT description, birthday, background, skin, pose FROM msn_profile WHERE account = ?", (account,)).fetchone()
        return (bytes(row[0]), bytes(row[1]), row[2], row[3], row[4]) if row else None


# --- paquetes ----------------------------------------------------------------------------------
def encode_msnon(max_friends=MAX_FRIENDS):
    return struct.pack("<IIBBB", max_friends, 0, 0, 0, 0)


def encode_group_list(groups):
    return bytes((len(groups),)) + b"".join(struct.pack("<I", g) + name_field(n) for g, n in groups)


def encode_user_lists(users):
    """users: [(cuenta, nombre, grupo)] -> uno o varios 505 (cada uno con su contador)."""
    packets = []
    for start in range(0, len(users), LIST_RECORDS_PER_PACKET) or [0]:
        chunk = users[start:start + LIST_RECORDS_PER_PACKET]
        packets.append(bytes((len(chunk),)) + b"".join(
            struct.pack("<I", a) + name_field(n) + bytes((ICON,)) + bytes(16) + struct.pack("<IB", g, 0) for a, n, g in chunk))
    return packets


def encode_blocked_list(users):
    return bytes((len(users),)) + b"".join(struct.pack("<I", a) + name_field(n) + bytes((ICON,)) for a, n in users)


def encode_whisper(sender, target, text):
    return name_field(sender) + name_field(target) + struct.pack("<IB", 0, len(text)) + text


def decode_whisper(body):
    """536: char[20] remitente, u8 1, char[20] destino, u32 0, u8 n, char[n]. Devuelve (destino, texto) o None."""
    if len(body) < 46 or len(body) != 46 + body[45]:
        return None
    return read_name(body, 21), body[46:46 + body[45]]


def decode_instance(body):
    """541: char[20] remitente, u8 n, n x char[20], u32 decoracion, u8 len (<= 120), texto.
    Devuelve (destinos, texto, decoracion) o None. La decoracion se busca en la tabla [0xd5c6a4] (0x0052fb9f)."""
    if len(body) < 26:
        return None
    count = body[20]
    end = 21 + NAME * count
    if len(body) < end + 5:
        return None
    length = body[end + 4]
    if length > 120 or len(body) != end + 5 + length:
        return None
    decoration, = struct.unpack_from("<I", body, end)
    return [read_name(body, 21 + NAME * i) for i in range(count)], body[end + 5:], decoration


def encode_instance(sender, target, text):
    return name_field(sender) + name_field(target) + struct.pack("<IB", 0, len(text)) + text


def apply_profile(packet, profile):
    """Escribe el perfil guardado en un 554 (descripcion 58, cumpleaños 319, diario 367/371/375 + 4k)."""
    if profile is None:
        return packet
    packet = bytearray(packet)
    description, birthday, background, skin, pose = profile
    if packet[53] == 0:   # ruta de "no encontrado"
        return bytes(packet)
    packet[58:158] = description[:99].ljust(100, b"\0")
    packet[319:338] = birthday[:18].ljust(19, b"\0")
    base = 367 + 4 * packet[366]
    if base + 12 <= len(packet):
        struct.pack_into("<3I", packet, base, background, skin, pose)
    return bytes(packet)
