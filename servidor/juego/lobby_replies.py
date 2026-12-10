"""Respuestas de las solicitudes de lobby que quedaban sin contestar.

Cada contrato se leyo del desensamblado de LoveRitmo.exe; ver evidence/lobby-queue-findings.md.
Ninguna esta confirmada todavia con el cliente real. Los avisos sin respuesta estan en NOTICES.
"""

CS_REQ_ATTENDANCE = 2031
SC_SEND_ATTENDANCE = 2032
CS_REQ_COLLECTION = 2022
SC_SEND_COLLECTION = 2023
CS_ITEM_BUY = 104
SC_ITEM_BUY = 105
ITEM_BUY_DENIED = 2
ITEM_BUY_SIZE = 63
CS_REQ_COUPLELEVELINFO = 2007
SC_ANS_COUPLELEVELINFO = 2008
CS_GENERIC_MANITO = 292
SC_GENERIC_MANITO = 293
CS_GENERIC_GUILD = 470
SC_GENERIC_GUILD = 471
GUILD_SELECTOR_LIST = 15
CS_REQ_READDESTINY = 270
SC_ANS_READDESTINY = 271
CS_SEND_NEWCOUPLE = 272
SC_SEND_NEWCOUPLE = 273

NEWCOUPLE_SELECTOR_INVENTORY = 7
COLLECTION_SELECTOR_LIST = 1
ATTENDANCE_SELECTOR_INFO = 1
ATTENDANCE_TYPE_EVENT = 1
ATTENDANCE_SELECTOR_CLAIM = 2
READDESTINY_SELECTOR = 1
READDESTINY_SELECTOR_TARGET = 2
READDESTINY_SIZE = 129
CS_CHECKPING = 749
SC_CHECKPING = 750
CHECKPING_SELECTOR_LOBBY = 1

# 555 CS_MSN_CHARINFORENEW tampoco tiene respuesta, pero se guarda: ver messenger.py.
# Avisos del cliente que no tienen respuesta en el protocolo: el componente que los envia se da por
# terminado justo despues de enviarlos (llamada [this+0x2c]->OnComplete). Se aceptan en silencio.
# Leido de LoveRitmo.exe el 9-dic-2026.
NOTICES = {
    183: "CS_REQ_SAVEITEM",        # 0x00475917: al entrar en la tienda (CGameStage_Market), sin cuerpo
    774: "CheckTimeGauge",         # 0x005ce8af: NetComponent_CheckTimeGauge, un byte 1
    1500: "CheckRandBox",          # 0x005ce7a3: NetComponent_CheckRandBox, un byte 1
    170: "CheckPing resultado",    # 0x005ce4b2: latencia medida tras cinco 750, dos uint32
}
MANITO_SELECTOR_GAME_START = 5   # 0x0053e480: OnRecv_SC_BROADCAST_GAME_START; el receptor 293 de la sala no lee el cuerpo


def is_notice(identifier, body):
    """Paquetes del cliente que no esperan respuesta."""
    if identifier == CS_GENERIC_MANITO:
        return body == bytes([MANITO_SELECTOR_GAME_START])
    if identifier == 183:
        return not body
    if identifier in (774, 1500):
        return body == b"\x01"
    if identifier == 170:
        return len(body) <= 16
    return False


def lobby_reply(identifier, body):
    """Devuelve (identificador, cuerpo) de la respuesta, o None si no aplica."""
    if identifier == CS_SEND_NEWCOUPLE and body == bytes([NEWCOUPLE_SELECTOR_INVENTORY]):
        # NetComponent_RequestNewCoupleInventory (receptor 0x005ede21): selector, exito y cantidad.
        # Cantidad 0 toma la ruta de lista vacia y completa el componente.
        return SC_SEND_NEWCOUPLE, bytes([NEWCOUPLE_SELECTOR_INVENTORY, 1, 0])
    if identifier == CS_REQ_COLLECTION and body == bytes([COLLECTION_SELECTOR_LIST]):
        # NetComponent_Collection (receptor 0x005cf010), selector 1: cantidad de elementos.
        # Cantidad 0 deja la coleccion vacia y completa el componente.
        return SC_SEND_COLLECTION, bytes([COLLECTION_SELECTOR_LIST, 0])
    if identifier == CS_REQ_ATTENDANCE and body == bytes([ATTENDANCE_SELECTOR_INFO, ATTENDANCE_TYPE_EVENT]):
        # Receptor 0x00502d5d: el cliente espera el selector, el tipo y dos banderas.
        # Con ambas a cero no hay asistencia registrada ni premio pendiente.
        return SC_SEND_ATTENDANCE, bytes([ATTENDANCE_SELECTOR_INFO, ATTENDANCE_TYPE_EVENT, 0, 0])
    if identifier == CS_REQ_ATTENDANCE and body == bytes([ATTENDANCE_SELECTOR_CLAIM, ATTENDANCE_TYPE_EVENT]):
        # Mismo receptor 0x00502d5d, selector 2 (reclamar): con resultado 0 guarda ceros,
        # refresca la ventana y no entrega premio. Sin confirmar con el cliente real.
        return SC_SEND_ATTENDANCE, bytes([ATTENDANCE_SELECTOR_CLAIM, ATTENDANCE_TYPE_EVENT, 0, 0, 0])
    if identifier == CS_ITEM_BUY and len(body) == 12:
        # Receptor 0x005e996c: byte de resultado; distinto de 1 toma la ruta de error. El codigo 2
        # muestra el mensaje SHOP_NOBUY en lugar de un cartel vacio. No hay economia en el servidor,
        # asi que ninguna compra se concede (los demas receptores de 105 tambien salen por el error).
        return SC_ITEM_BUY, bytes([ITEM_BUY_DENIED]).ljust(ITEM_BUY_SIZE, b"\0")
    if identifier == CS_REQ_ATTENDANCE and len(body) == 2 and body[0] == ATTENDANCE_SELECTOR_CLAIM and body[1] in (2, 3):
        # Mismo receptor 0x00502d5d, selector 2 tipo 2 (rama 0x00502f09): resultado 0 guarda ceros.
        return SC_SEND_ATTENDANCE, bytes([ATTENDANCE_SELECTOR_CLAIM, body[1], 0, 0, 0])
    if identifier == CS_REQ_COLLECTION and len(body) == 5 and body[0] == 2:
        # Receptor 0x005cf010, selector 2 (rama 0x005cf219): uint32 de personaje, un byte con la cantidad
        # del primer listado (pares de bytes) y, siempre, otro byte con la del segundo (0x005cf2c2). Con un
        # solo byte el cliente leeria el segundo contador de datos viejos del buffer, asi que van los dos a 0.
        return SC_SEND_COLLECTION, body + b"\0\0"
    if identifier == CS_GENERIC_GUILD and len(body) == 2 and body[0] == GUILD_SELECTOR_LIST:
        # El segundo byte varia (0 con larusa, 0x62 con una chica nueva al abrir la tienda); sin
        # respuesta la tienda se queda en "Cargando".
        # Receptor 0x005f145f (selector 15): selector, resultado 1 y cantidad. Cantidad 0 toma la
        # ruta de lista vacia y completa el componente por [this+0x2c]. Sin confirmar con el cliente.
        return SC_GENERIC_GUILD, bytes([GUILD_SELECTOR_LIST, 1, 0])
    if identifier == CS_CHECKPING and body == bytes([CHECKPING_SELECTOR_LOBBY]):
        # NetComponent_CheckPing, receptor 0x005ce542: selector 1 y un uint16, la latencia de referencia
        # del servidor. Tras cinco respuestas promedia la referencia (R) y la compara con su propia medida
        # (M) en 0x005ce436: el nivel queda en 3 si R >= M/5 y en 5 si R == 0; los niveles 1, 2 y 4 no
        # salen nunca por esa formula. Iconos MediaPath/UI/PingState/net01..05: 05 = cinco barras verdes.
        # Con R = 0 todos ven la mejor senal; una referencia real solo podria bajarla a tres barras.
        return SC_CHECKPING, bytes([CHECKPING_SELECTOR_LOBBY, 0, 0])
    return None
