"""Correo del mensajero y regalos (analisis en analisis/paquetes/correo_y_regalos.md).

Un regalo es un correo de tipo 3 con un adjunto. El cliente no pide la lista: el servidor manda un
526 por correo al entrar en el mensajero y otro en caliente cuando llega uno nuevo (es el aviso).
Para ver el adjunto pide 531 -> 532, y para recogerlo 138 -> 139, que mete el objeto en su
inventario sin reenviar la cadena del 15.
"""
from datetime import datetime
import struct
import time

from servidor.juego import shop
from servidor.juego.messenger import NAME, name_field, read_name

CS_CHECK_MAILITEM, CS_REQ_PRESENTITEM, SC_SEND_PRESENTITEM = 137, 138, 139
SC_MSN_MAIL, CS_MSN_ADDMAIL, SC_MSN_ADDMAIL = 526, 527, 528
CS_MSN_SUBMAIL, CS_MSN_CHECKMAIL, CS_MSN_MAILITEM, SC_MSN_MAILITEM = 529, 530, 531, 532
# Buzon de notas (4.a pestaña del buzon, CNoteBox [0xd5c860]): copia de cada mensaje instantaneo (541).
# 2052 sub 2 la da de alta (receptor 0x004512dd; el cliente nunca la pide) y 2051 <3, u64 id> la borra
# -> 2052 <3, 1, u64 id>. Se guardan en la tabla del correo con el tipo 9, asi los ids nunca coinciden
# con los de una carta (al pulsar una nota el cliente tambien la busca en el buzon, 0x00432039).
CS_REQ_NOTE, SC_ANS_NOTE = 2051, 2052
NOTE_ADD, NOTE_DELETE = 2, 3
NOTE_TEXT = 120   # char[120] y char[20] seguidos en la pila y sin NUL forzado: siempre con NUL al final
HANDLED = {CS_CHECK_MAILITEM, CS_REQ_PRESENTITEM, CS_MSN_ADDMAIL, CS_MSN_SUBMAIL, CS_MSN_CHECKMAIL, CS_MSN_MAILITEM}

# Tipos de correo (CMail+0x10): 1 carta, 3 regalo, 4 deseo (el objeto que se pide, sin cobrar).
LETTER, GIFT, WISH, NOTE = 1, 3, 4, 9
# 528: resultado del envio (MAIL_SEND, MAIL_NOUSER, MAIL_BLOCK, MAIL_FULL, MAIL_ITEMFAIL).
SENT, NO_USER, BLOCKED, FULL, ITEM_FAIL = 1, 2, 3, 4, 5
# 139: 1 recibido, 3 inventario lleno, 8 "Falla en la obtencion del item".
TAKEN, INVENTORY_FULL, TAKE_FAILED = 1, 3, 8
# Tipos de adjunto: los de la tienda (1 ropa, 7 accesorio, 8 general, 9 conjunto), 0 Beat, 10 corazones
# y 17 jardin. Pago 4 = corazones (CUIContents_SendHeart: kind 10, SN = cantidad).
BEAT, HEARTS, GARDEN = 0, 10, 17
SHOP_KINDS = (1, 7, 8, 9)
PAY_HEARTS = 4
# Estado del adjunto: 0 sin adjunto, 2 sin recoger, 1 recogido; 3 = deseo (se muestra, no se recoge).
NONE, PENDING, COLLECTED, WISHED = 0, 2, 1, 3
INBOX_MAX = 100
MAIL_DAYS = 30
TEXT_MAX = 200    # el cliente escribe hasta 200; con mas de 500 se cuelga al leerlo (0x00450615)
TITLE = 40
SYSTEM_NAME = b"LoveRitmo"
UNKNOWN_KIND = 0xFF   # 532 sin adjunto: "Request Item Info Failure", sin dejar la vista esperando
INVENTORY_MAX = 250


def clock():
    return time.time()


def system_date(moment):
    stamp = datetime.fromtimestamp(moment)
    return struct.pack("<H5B", stamp.year, stamp.month, stamp.day, stamp.hour, stamp.minute, stamp.second)


def parse_add(body):
    """527: tipo | remitente[20] | destinatario[20] | titulo[40] | u16 len | texto | u8 adjunto
    [u8 kind | u32 SN | u8 duracion | u8 pago] | u8 cupon | u32 uid de cupon."""
    head = 1 + NAME * 2 + TITLE
    if len(body) < head + 2:
        raise ValueError("527 demasiado corto")
    length, = struct.unpack_from("<H", body, head)
    offset = head + 2 + length
    if len(body) < offset + 1:
        raise ValueError("527 con texto incompleto")
    has_item = body[offset]
    expected = offset + 1 + (7 if has_item else 0) + 5
    if has_item not in (0, 1) or len(body) != expected:
        raise ValueError("527 con longitud inesperada")
    item = None
    if has_item:
        kind, sn, duration, payment = struct.unpack_from("<BIBB", body, offset + 1)
        item = dict(kind=kind, sn=sn, duration=duration, payment=payment)
    coupon, coupon_uid = struct.unpack_from("<BI", body, expected - 5)
    return dict(type=body[0], receiver=read_name(body, 1 + NAME), title=bytes(body[1 + NAME * 2:head]),
                text=bytes(body[head + 2:offset]), item=item, coupon=coupon, coupon_uid=coupon_uid)


class MailStore:
    def __init__(self, characters, messenger, prices=None):
        self.characters = characters
        self.messenger = messenger
        self.connection = characters.connection
        # Precios de la tienda (shop.load_prices); sin ellos no se pueden regalar objetos.
        self.prices = prices
        with self.connection:
            self.connection.execute("""CREATE TABLE IF NOT EXISTS mail (
                id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER NOT NULL, type INTEGER NOT NULL,
                sender BLOB NOT NULL, receiver BLOB NOT NULL, title BLOB NOT NULL, text BLOB NOT NULL,
                sent INTEGER NOT NULL, expires INTEGER NOT NULL, state INTEGER NOT NULL DEFAULT 2,
                item_kind INTEGER NOT NULL DEFAULT 0, item_sn INTEGER NOT NULL DEFAULT 0,
                item_duration INTEGER NOT NULL DEFAULT 0, item_state INTEGER NOT NULL DEFAULT 0,
                price INTEGER NOT NULL DEFAULT 0, currency TEXT NOT NULL DEFAULT '')""")
            self.connection.execute("CREATE INDEX IF NOT EXISTS mail_owner ON mail(owner)")

    # --- consulta -------------------------------------------------------------------------------
    def mail(self, owner, mail_id):
        row = self.connection.execute("SELECT * FROM mail WHERE id = ? AND owner = ? AND expires > ?",
                                      (mail_id, owner, int(clock()))).fetchone()
        if row is None:
            return None
        columns = [d[0] for d in self.connection.execute("SELECT * FROM mail LIMIT 0").description]
        return dict(zip(columns, row))

    def inbox(self, owner):
        ids = [r[0] for r in self.connection.execute("SELECT id FROM mail WHERE owner = ? AND expires > ? AND type != ? ORDER BY id",
                                                     (owner, int(clock()), NOTE))]
        return [self.mail(owner, i) for i in ids]

    def packets(self, owner):
        """Un 526 por correo vivo: se mandan al entrar en el mensajero."""
        return [(SC_MSN_MAIL, self.encode(m)) for m in self.inbox(owner)]

    @staticmethod
    def encode(mail):
        """526: u64 id | u8 tipo | remitente[20] | destinatario[20] | u8 estado | fecha envio | fecha caducidad |
        titulo[40] | u16 len | texto | u32 tipo de adjunto | u32 SN o cantidad (receptor 0x00450400)."""
        text = mail["text"][:TEXT_MAX]
        return (struct.pack("<QB20s20sB", mail["id"], mail["type"], name_field(mail["sender"]), name_field(mail["receiver"]),
                            mail["state"]) + system_date(mail["sent"]) + system_date(mail["expires"])
                + bytes(mail["title"][:TITLE]).ljust(TITLE, b"\0") + struct.pack("<H", len(text)) + text
                + struct.pack("<II", mail["item_kind"], mail["item_sn"]))

    # --- enviar ---------------------------------------------------------------------------------
    def deliver(self, owner, kind, sender, receiver, title=b"", text=b"", item=None, item_state=NONE, price=0, currency=""):
        """Guarda un correo y devuelve el 526 para avisar al destinatario si esta conectado."""
        now = int(clock())
        item = item or dict(kind=0, sn=0, duration=0)
        with self.connection:
            cursor = self.connection.execute(
                "INSERT INTO mail (owner, type, sender, receiver, title, text, sent, expires, item_kind, item_sn, item_duration, "
                "item_state, price, currency) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (owner, kind, bytes(sender), bytes(receiver), bytes(title), bytes(text)[:TEXT_MAX], now, now + MAIL_DAYS * 86400,
                 item["kind"], item["sn"], item["duration"], item_state, price, currency))
        return SC_MSN_MAIL, self.encode(self.mail(owner, cursor.lastrowid))

    # --- notas (mensajes instantaneos guardados) -------------------------------------------------
    def note(self, owner, sender, receiver, text, decoration=0):
        """Guarda la copia de un 541 y devuelve su 2052 sub 2. La decoracion va en item_sn."""
        now = int(clock())
        with self.connection:
            cursor = self.connection.execute(
                "INSERT INTO mail (owner, type, sender, receiver, title, text, sent, expires, state, item_sn) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)",
                (owner, NOTE, bytes(sender), bytes(receiver), b"", bytes(text)[:NOTE_TEXT - 1], now, now + MAIL_DAYS * 86400, decoration))
        return self.encode_note(self.mail(owner, cursor.lastrowid))

    def notes(self, owner):
        """Un 2052 sub 2 por nota viva: se mandan al entrar en el mensajero."""
        rows = self.connection.execute("SELECT id FROM mail WHERE owner = ? AND expires > ? AND type = ? ORDER BY id",
                                       (owner, int(clock()), NOTE)).fetchall()
        return [self.encode_note(self.mail(owner, row[0])) for row in rows]

    @staticmethod
    def encode_note(note):
        """2052 sub 2 (161 bytes con sub y resultado): u64 id | u32 decoracion | char[20] remitente |
        char[120] texto | fecha (la caducidad: el buzon muestra los dias que quedan)."""
        return SC_ANS_NOTE, (struct.pack("<BBQI", NOTE_ADD, 1, note["id"], note["item_sn"]) + name_field(note["sender"])
                             + bytes(note["text"])[:NOTE_TEXT - 1].ljust(NOTE_TEXT, b"\0") + system_date(note["expires"]))

    def delete_note(self, owner, body):
        """2051 <3, u64 id> -> 2052 <3, 1, u64 id> si la nota era suya; si no, <sub, 0>."""
        if len(body) == 9 and body[0] == NOTE_DELETE:
            note_id, = struct.unpack_from("<Q", body, 1)
            with self.connection:
                deleted = self.connection.execute("DELETE FROM mail WHERE id = ? AND owner = ? AND type = ?", (note_id, owner, NOTE)).rowcount
            if deleted:
                return SC_ANS_NOTE, struct.pack("<BBQ", NOTE_DELETE, 1, note_id)
        return SC_ANS_NOTE, bytes((body[0] if body else 0, 0))

    def system_mail(self, owner, title, text, kind, sn, duration=4):
        """Correo con un objeto de regalo del propio servidor (premio del jardin)."""
        return self.deliver(owner, GIFT, SYSTEM_NAME, self.messenger.name_of(owner) or b"", title, text,
                            dict(kind=kind, sn=sn, duration=duration), PENDING)

    def prize(self, owner, kind, sn, title, text):
        """Regalo del servidor con un objeto de la tienda; la duracion es la primera que se vende."""
        entry = self.prices.get(shop.key(kind, sn)) if self.prices is not None else None
        if entry is None:
            return None
        duration = 1 if entry["dates"] == "NoneDateType" else min(shop.buy_durations(entry["dates"]) or {1})
        return self.system_mail(owner, title, text, kind, sn, duration)

    def add(self, account, body):
        """527. Devuelve (paquetes para quien envia, destinatario, 526 para el o None)."""
        try:
            request = parse_add(body)
        except ValueError:
            return [(SC_MSN_ADDMAIL, bytes((ITEM_FAIL,)))], None, None
        reply = lambda code: ([(SC_MSN_ADDMAIL, bytes((code,)))], None, None)
        target = self.messenger.account_by_name(request["receiver"]) if request["receiver"] else None
        if target is None or self.characters.get(target) is None:
            return reply(NO_USER)
        if self.messenger.is_blocked(target, account):
            return reply(BLOCKED)
        if self.connection.execute("SELECT COUNT(*) FROM mail WHERE owner = ? AND expires > ? AND type != ?", (target, int(clock()), NOTE)).fetchone()[0] >= INBOX_MAX:
            return reply(FULL)
        kind, item = request["type"], request["item"]
        sender = self.messenger.name_of(account) or b""
        receiver = self.messenger.name_of(target) or request["receiver"]
        args = (target, kind, sender, receiver, request["title"], request["text"])
        extra = []
        if kind == LETTER:
            if item is not None or not 1 <= len(request["text"]) <= TEXT_MAX:
                return reply(ITEM_FAIL)
            notice = self.deliver(*args)
        elif kind == WISH:
            # "Pedir" en la tienda: muestra el objeto deseado; no se cobra ni se puede recoger.
            if item is None or item["kind"] not in SHOP_KINDS or self.prices is None or self.prices.get(shop.key(item["kind"], item["sn"])) is None:
                return reply(ITEM_FAIL)
            notice = self.deliver(*args, item=item, item_state=WISHED)
        elif kind == GIFT and item is not None and item["kind"] == HEARTS and item["payment"] == PAY_HEARTS:
            amount = item["sn"]
            with self.connection:
                self.connection.execute("INSERT OR IGNORE INTO character_settings(account) VALUES (?)", (account,))
                if not 1 <= amount <= 1000 or not self.connection.execute(
                        "UPDATE character_settings SET hearts = hearts - ? WHERE account = ? AND hearts >= ?",
                        (amount, account, amount)).rowcount:
                    return reply(ITEM_FAIL)
            notice = self.deliver(*args, item=dict(kind=HEARTS, sn=amount, duration=1), item_state=PENDING, price=amount, currency="hearts")
            extra.append((136, self.characters.economic(account)))
        elif kind == GIFT and item is not None and item["kind"] in SHOP_KINDS and self.prices is not None:
            # Mismas comprobaciones que la compra (104), pero el objeto tiene que servirle a quien lo recibe.
            entry, field, price = shop.check(self.characters, self.prices, dict(
                payment=item["payment"], item_type=item["kind"], item_sn=item["sn"], duration=item["duration"],
                coupon=request["coupon"], coupon_uid=request["coupon_uid"]), target)
            if entry is None:
                return reply(ITEM_FAIL)
            with self.connection:
                self.connection.execute("INSERT OR IGNORE INTO character_settings(account) VALUES (?)", (account,))
                if not self.connection.execute(f"UPDATE character_settings SET {field} = {field} - ? WHERE account = ? AND {field} >= ?",
                                               (price, account, price)).rowcount:
                    return reply(ITEM_FAIL)
            notice = self.deliver(*args, item=item, item_state=PENDING, price=price, currency=field)
            # El 528 no toca el saldo del cliente (0x0045d22f): el 136 lo pone al dia.
            extra.append((136, self.characters.economic(account)))
        else:
            return reply(ITEM_FAIL)
        return [(SC_MSN_ADDMAIL, bytes((SENT,)))] + extra, target, notice

    # --- leer, borrar y recoger ------------------------------------------------------------------
    def read(self, account, body):
        if len(body) == 8:
            with self.connection:
                self.connection.execute("UPDATE mail SET state = 1 WHERE id = ? AND owner = ?", (struct.unpack("<Q", body)[0], account))

    def delete(self, account, body):
        if len(body) == 8:
            with self.connection:
                self.connection.execute("DELETE FROM mail WHERE id = ? AND owner = ?", (struct.unpack("<Q", body)[0], account))

    def item_info(self, account, body):
        """531 -> 532: u8 0 | u32 id de adjunto (= id del correo) | u8 kind | u32 SN o cantidad | u8 duracion |
        u64 0 | u8 estado (2 sin recoger, 1 recogido). Siempre hay respuesta: el cliente la espera."""
        mail = self.mail(account, struct.unpack("<Q", body)[0]) if len(body) == 8 else None
        if mail is None or mail["item_state"] == NONE:
            return [(SC_MSN_MAILITEM, struct.pack("<BIBIBQB", 0, 0, UNKNOWN_KIND, 0, 0, 0, COLLECTED))]
        state = COLLECTED if mail["item_state"] == COLLECTED else PENDING
        return [(SC_MSN_MAILITEM, struct.pack("<BIBIBQB", 0, mail["id"] & 0xFFFFFFFF, mail["item_kind"], mail["item_sn"],
                                              mail["item_duration"], 0, state))]

    def take(self, account, body):
        """138 <u64 correo | u32 adjunto (0 = recibir todo)> -> 139. Siempre hay respuesta: sin ella la
        ventana de "recibir todo" se queda abierta."""
        failed = [(SC_SEND_PRESENTITEM, bytes((TAKE_FAILED,)))]
        mail = self.mail(account, struct.unpack_from("<Q", body)[0]) if len(body) == 12 else None
        if mail is None or mail["item_state"] != PENDING:
            return failed
        kind, sn, duration, now = mail["item_kind"], mail["item_sn"], mail["item_duration"], int(clock())
        connection = self.connection
        if kind in (BEAT, HEARTS):
            field = "beat" if kind == BEAT else "hearts"
            with connection:
                connection.execute("INSERT OR IGNORE INTO character_settings(account) VALUES (?)", (account,))
                connection.execute(f"UPDATE character_settings SET {field} = MIN(2147483647, {field} + ?) WHERE account = ?", (sn, account))
                connection.execute("UPDATE mail SET item_state = ? WHERE id = ?", (COLLECTED, mail["id"]))
            total = self.characters.profile(account)[field]
            # Formato corto: el valor es el total nuevo, no lo que se suma (0x005f258b).
            return [(SC_SEND_PRESENTITEM, struct.pack("<BBII", TAKEN, kind, sn, total)), (136, self.characters.economic(account))]
        stackable = False
        if kind in SHOP_KINDS:
            entry = self.prices.get(shop.key(kind, sn)) if self.prices is not None else None
            if entry is None or duration not in (1, 2, 3, 4):
                return failed  # un SN que el cliente no tiene en su tabla lo cerraria (0x005f2551)
            from servidor.juego import random_boxes
            granted_sn, quantity = random_boxes.resolve_pack(kind, sn, entry, shop.HEART_PACKS)
            granted_entry = self.prices.get(shop.key(kind, granted_sn), entry)
            expires = shop.expiry(granted_entry, duration, now)
            stackable = kind == 8 and expires == 0 and granted_entry.get("dates") == "NoneDateType"
            count = len(shop.owned_items(self.characters, kind, account, now)) + (len(self.characters.purchases(account)) if kind == 1 else 0)
        elif kind == GARDEN:
            from servidor.juego import garden
            if sn not in garden.ITEMS:
                return failed
            granted_sn, quantity = sn, 1
            expires = 0
            count = len(shop.owned_items(self.characters, kind, account, now))
        else:
            return failed
        existing = connection.execute(
            "SELECT uid, quantity FROM character_shop_items "
            "WHERE account = ? AND item_type = 8 AND item_sn = ? AND expires = 0 ORDER BY uid LIMIT 1",
            (account, granted_sn),
        ).fetchone() if stackable else None
        if existing is None and count >= INVENTORY_MAX:
            return [(SC_SEND_PRESENTITEM, bytes((INVENTORY_FULL,)))]
        with connection:
            if existing is not None:
                uid, prev_qty = existing
                quantity = min(65535, prev_qty + quantity)
                connection.execute(
                    "UPDATE character_shop_items SET quantity = ?, purchased = ? WHERE uid = ? AND account = ?",
                    (quantity, now, uid, account),
                )
            else:
                uid = shop.new_uid(connection)
                connection.execute("INSERT INTO character_shop_items VALUES (?,?,?,?,?,?,?,?,?,?)",
                                   (uid, account, kind, granted_sn, duration, expires, now, mail["price"], mail["currency"] or "regalo", quantity))
            connection.execute("UPDATE mail SET item_state = ? WHERE id = ?", (COLLECTED, mail["id"]))
        date = system_date(expires) if expires else bytes(7)
        # Registro largo de 37 bytes, como el del inventario: uid | SN | equipado | duracion | caduca | compra |
        # fecha de caducidad | cantidad (0x005f2266).
        # Los objetos del jardin van "guardados" (2), como en la compra (105); el estado 1 los esconde.
        state = 2 if kind == GARDEN else 0
        shown = duration if kind == GARDEN else shop.period(duration, expires)
        couple_uid = 0 if kind == 7 else now
        key64 = uid if kind == 8 else expires
        record = struct.pack("<IIBBQQ", uid, granted_sn, state, shown, key64, couple_uid) + date + struct.pack("<I", quantity)
        return [(SC_SEND_PRESENTITEM, bytes((TAKEN, kind)) + record)]
