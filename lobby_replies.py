"""Respuestas de las solicitudes de lobby que quedaban sin contestar.

Cada contrato se leyo del desensamblado de LoveRitmo.exe; ver evidence/lobby-queue-findings.md.
Ninguna esta confirmada todavia con el cliente real.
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
READDESTINY_SIZE = 129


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
    if identifier == CS_REQ_COUPLELEVELINFO and not body:
        # Receptor 0x005d010f: un byte que se guarda en el personaje (+0xcf) y completa el componente.
        return SC_ANS_COUPLELEVELINFO, b"\0"
    if identifier == CS_GENERIC_MANITO and len(body) == 5 and body[0] == 1:
        # Receptor 0x005e9346, igual que dentro de una sala: selector, cuenta y seis bytes vacios.
        return SC_GENERIC_MANITO, body + bytes(6)
    if identifier == CS_GENERIC_GUILD and body == bytes([GUILD_SELECTOR_LIST, 0]):
        # Receptor 0x005f145f (selector 15): selector, resultado 1 y cantidad. Cantidad 0 toma la
        # ruta de lista vacia y completa el componente por [this+0x2c]. Sin confirmar con el cliente.
        return SC_GENERIC_GUILD, bytes([GUILD_SELECTOR_LIST, 1, 0])
    if identifier == CS_REQ_READDESTINY and len(body) == 5 and body[0] == READDESTINY_SELECTOR:
        # NetComponent_ReadDestiny, receptor 0x005f1976: selector, uint32 que debe coincidir con
        # el de la solicitud y un byte de resultado; distinto de 1 toma la ruta de error que
        # registra el fallo y completa el componente. Se rellena hasta los 129 bytes del registro.
        return SC_ANS_READDESTINY, (body + b"\0").ljust(READDESTINY_SIZE, b"\0")
    return None
