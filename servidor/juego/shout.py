"""Gritos y altavoz (analisis en analisis/paquetes/mensajero_gritos.md).

539 <u8 len, texto> -> 540 <nombre[20], u8 len, texto> a todos los conectados, tambien a quien grita (el
cliente no pinta su propio grito hasta que llega el 540). Gratis; el cliente espera 120 s entre gritos.

Altavoz (Chat::UI::CPopupShout): 560 <u8 pago (3 Cash, 4 corazones), u8 alcance (1 servidor, 2 canal),
u8 categoria 0..9, u8 estilo 0..4, u8 len <= 120, texto>. Con cupon va por 184 <u32 sn, alcance, categoria,
estilo, len, texto>. Respuesta 561 a quien paga: 01 bien, 07 sin saldo, 08 error (sin ella el cliente se
queda ocupado). Despues 561 FF <nombre[20], alcance, categoria, estilo, len, texto> a todos: con mas de
120 bytes el cliente pisa la pila, asi que se recorta. Hay un solo canal, asi que los dos alcances llegan
a todos.

Precios: el del catalogo (8:14 «Mensaje Altavoz», 880 Cash; 8:15, 240 Cash). En corazones el juego no
trae precio: regla propia, una decima parte del de Cash (88 y 24).
"""
import struct
import time

CS_SHOUT, SC_SHOUT = 539, 540
CS_MEGAPHONE, SC_MEGAPHONE = 560, 561
PAY_CASH, PAY_HEARTS = 3, 4
SCOPE_SERVER, SCOPE_CHANNEL = 1, 2
OK, NO_CASH, ERROR, BROADCAST = 1, 7, 8, 0xFF
TEXT_MAX = 120
SHOUT_MAX = 255
SHOUT_WAIT = 120
PRICE_SN = {SCOPE_SERVER: 14, SCOPE_CHANNEL: 15}
DEFAULT_PRICE = {SCOPE_SERVER: 880, SCOPE_CHANNEL: 240}
# Cupones de altavoz (objetos generales, tipo 8): servidor 25 (y el antiguo 14), canal 21 (y el 15).
COUPONS = {25: SCOPE_SERVER, 14: SCOPE_SERVER, 21: SCOPE_CHANNEL, 15: SCOPE_CHANNEL}
NAME = 20


def name_field(name):
    return bytes(name)[:NAME - 1].ljust(NAME, b"\0")


def decode_shout(body):
    """539: (texto) o None."""
    if not body or len(body) != 1 + body[0] or body[0] == 0:
        return None
    return bytes(body[1:])


def encode_shout(name, text):
    text = bytes(text)[:SHOUT_MAX]
    return name_field(name) + bytes((len(text),)) + text


def decode_megaphone(body, offset=0):
    """(alcance, categoria, estilo, texto) desde offset, o None si no es valido."""
    if len(body) < offset + 4:
        return None
    scope, category, style, length = body[offset:offset + 4]
    text = bytes(body[offset + 4:])
    if scope not in (SCOPE_SERVER, SCOPE_CHANNEL) or category > 9 or style > 4 or length != len(text) or not text:
        return None
    return scope, category, style, text[:TEXT_MAX]


def encode_broadcast(name, scope, category, style, text):
    text = bytes(text)[:TEXT_MAX]
    return bytes((BROADCAST,)) + name_field(name) + bytes((scope, category, style, len(text))) + text


class Shouts:
    def __init__(self, characters, prices=None, clock=time.monotonic):
        self.characters = characters
        self.prices = prices or {}
        self.clock = clock
        self.last = {}

    def free(self, account, name, body):
        """539 -> (paquete 540 para todos) o None (cuerpo malo o antes de 120 s)."""
        text = decode_shout(body)
        now = self.clock()
        if text is None or now - self.last.get(account, -SHOUT_WAIT) < SHOUT_WAIT:
            return None
        self.last[account] = now
        return (SC_SHOUT, encode_shout(name, text))

    def price(self, scope, payment):
        entry = self.prices.get(f"8:{PRICE_SN[scope]}") or {}
        cash = (entry.get("prices") or [DEFAULT_PRICE[scope]])[0] or DEFAULT_PRICE[scope]
        return cash if payment == PAY_CASH else max(1, cash // 10)

    def paid(self, account, name, body):
        """560 -> (paquetes para quien paga, paquete para todos o None, detalle)."""
        request = decode_megaphone(body, 1) if body else None
        if request is None or body[0] not in (PAY_CASH, PAY_HEARTS):
            return [(SC_MEGAPHONE, bytes((ERROR,)))], None, dict(result="solicitud_invalida")
        scope, category, style, text = request
        field = "cash" if body[0] == PAY_CASH else "hearts"
        price = self.price(scope, body[0])
        connection = self.characters.connection
        with connection:
            connection.execute("INSERT OR IGNORE INTO character_settings(account) VALUES (?)", (account,))
            changed = connection.execute(f"UPDATE character_settings SET {field} = {field} - ? WHERE account = ? AND {field} >= ?",
                                         (price, account, price)).rowcount
        if not changed:
            return [(SC_MEGAPHONE, bytes((NO_CASH,)))], None, dict(result="sin_saldo", currency=field, price=price)
        return ([(SC_MEGAPHONE, bytes((OK,))), (136, self.characters.economic(account))],
                (SC_MEGAPHONE, encode_broadcast(name, scope, category, style, text)),
                dict(result="enviado", currency=field, price=price, scope=scope))

    def coupon(self, account, name, body, now=None):
        """184 con cupon de altavoz -> (paquetes para quien lo usa, paquete para todos o None, detalle),
        o None si el 184 no es de altavoz."""
        if len(body) < 8:
            return None
        sn = struct.unpack_from("<I", body)[0]
        if sn not in COUPONS:
            return None
        request = decode_megaphone(body, 4)
        if request is None:
            return [(SC_MEGAPHONE, bytes((ERROR,)))], None, dict(item_sn=sn, result="solicitud_invalida")
        scope, category, style, text = request
        now = int(time.time() if now is None else now)
        connection = self.characters.connection
        sns = [s for s, s_scope in COUPONS.items() if s_scope == scope]
        with connection:
            row = connection.execute(
                f"SELECT uid, item_sn FROM character_shop_items WHERE account = ? AND item_type = 8 AND item_sn IN ({','.join('?' * len(sns))}) "
                "AND (expires = 0 OR expires > ?) ORDER BY item_sn = ? DESC, uid LIMIT 1", (account, *sns, now, sn)).fetchone()
            if row is None:
                return [(SC_MEGAPHONE, bytes((ERROR,)))], None, dict(item_sn=sn, result="sin_cupon")
            connection.execute("DELETE FROM character_shop_items WHERE uid = ? AND account = ?", (row[0], account))
        # 128 <1, 1, tipo 8, uid>: quita el cupon del inventario como al usar corazones.
        return ([(SC_MEGAPHONE, bytes((OK,))), (128, struct.pack("<BBBI", 1, 1, 8, row[0]))],
                (SC_MEGAPHONE, encode_broadcast(name, scope, category, style, text)),
                dict(item_sn=row[1], uid=row[0], result="enviado", scope=scope))
