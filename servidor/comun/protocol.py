import struct
from dataclasses import dataclass


CS_LOGIN = 0x0001
SC_LOGIN = 0x0002
# Primer byte de SC_LOGIN cuando falla. El receptor (NetComponent_LoginDirect 0x005db259) acepta
# solo 1; cualquier otro valor llega a la ventana 0x005c9461, que muestra el mensaje [valor - 2]
# de esta lista. Un 0 o un 13+ no muestra nada y el juego se queda esperando.
LOGIN_RE, LOGIN_INDEX, LOGIN_ERRID, LOGIN_PASS, LOGIN_BLOCK, LOGIN_DB = 2, 3, 4, 5, 6, 7
LOGIN_IP, LOGIN_ACCOUNT, LOGIN_TIME, LOGIN_VER = 8, 9, 10, 11
LOGIN_FAILURES = {
    "credenciales_incorrectas": LOGIN_PASS,
    "ticket_invalido": LOGIN_PASS,
    "usuario_invalido": LOGIN_ERRID,
    "cuenta_suspendida": LOGIN_BLOCK,
    "demasiados_intentos": LOGIN_BLOCK,
    "ip_bloqueada": LOGIN_IP,
    "formato_no_reconocido": LOGIN_VER,
}


def encode_login_failure(reason):
    """SC_LOGIN de rechazo: codigo del mensaje y el resto del registro a cero."""
    return bytes((LOGIN_FAILURES.get(reason, LOGIN_DB),)) + bytes(40)
CS_REQ_SVRLIST = 0x0003
SC_SEND_SVRLIST = 0x0004
SC_GAMELOGIN = 0x0006
CS_LOGIN_DIRECT = 0x025B
SC_LOGIN_RESULT = 0x025C
CS_REQ_CODYLOAD = 0x00E5
SC_SEND_CODYLOAD = 0x00E6
CS_SEND_NEWCOUPLE = 0x0110
SC_SEND_NEWCOUPLE = 0x0111
CS_MSN_BLOCKED_LIST = 0x0234
SC_MSN_BLOCKED_LIST = 0x0235
CS_REQ_PUZZLE = 0x07EA
SC_SEND_PUZZLE = 0x07EB
CS_REQ_KEY = 0x038E
SC_INTERIMKEY = 0x038F
CS_INTERIMKEY = 0x0390
SC_SEND_KEY = 0x0391
CS_REQ_MUSICDATA = 0x009D
SC_SEND_MUSICDATA = 0x009E
CS_REQUEST_GUILDINFO = 0x0194
SC_RESULT_GUILDINFO = 0x0195
CS_SEND_GOLDENTIME = 0x02FB
SC_SEND_GOLDENTIME = 0x02FC
CS_SEND_ITEMONOFF = 0x02FF
SC_SEND_ITEMONOFF = 0x0300
CS_REQ_MUSIC_HOT = 0x07E4
SC_ANS_MUSIC_HOT = 0x07E5
CS_REQ_HOTTIME = 0x07FD
SC_ANS_HOTTIME = 0x07FE
CS_BKG_SERVERLIST = 0x00CB
SC_BKG_SERVERLIST = 0x00CC
CS_ENTER_LOBBY = 0x007A
CS_MSN_CHARINFO = 0x0229
SC_MSN_CHARINFO = 0x022A
CS_GENERIC_GUILD = 0x01D6
SC_GENERIC_GUILD = 0x01D7
GENERIC_GUILD_NEWFAM_INFO = 1
CS_REQ_ACCESSGAGE = 0x05DE
SC_ANS_ACCESSGAGE = 0x05DF
CS_CHANGE_EQUIPCOMPOSITION = 0x006D
SC_CHANGE_EQUIPCOMPOSITION = 0x006E
EQUIP_COMPOSITION_SIZE = 37
NO_ITEM = 0xFFFFFFFF
CS_CREATE_ROOM = 0x0019
SC_CREATE_ROOM = 0x001A
CS_REQ_STAMP = 0x0112
SC_ANS_STAMP = 0x0113
STAMP_SELECTOR_ATTEND = 2
STAMP_ATTEND_UNAVAILABLE = 5
CS_REQ_LOGINEVENT = 0x030A
SC_ANS_LOGINEVENT = 0x030B
# Tienda y economia (Shop & Economy)
SC_SEND_ECONOMIC = 0x0088
CS_REQ_ECONOMIC = 0x00B6
CS_USER_EVENT_SHOP_BUY = 0x00D3
SC_USER_EVENT_SHOP_BUY = 0x00D4
CS_WORD_EVENT_SHOP_INFO = 0x00DD
SC_WORD_EVENT_SHOP_INFO = 0x00DE
CS_WORD_EVENT_SHOP_APP = 0x00DF
SC_WORD_EVENT_SHOP_APP = 0x00E0
SC_ANS_CASHEVENT = 0x030F
CS_REQ_PRODUCE_PROCESS = 0x080F
SC_ANS_PRODUCE_PROCESS = 0x0810
CS_REQ_SALESYSTEM = 0x085F
SC_ANS_SALESYSTEM = 0x0860
SHOP_ECONOMY_PACKETS = (
    SC_SEND_ECONOMIC, CS_REQ_ECONOMIC,
    CS_USER_EVENT_SHOP_BUY, SC_USER_EVENT_SHOP_BUY,
    CS_WORD_EVENT_SHOP_INFO, SC_WORD_EVENT_SHOP_INFO,
    CS_WORD_EVENT_SHOP_APP, SC_WORD_EVENT_SHOP_APP,
    SC_ANS_CASHEVENT,
    CS_REQ_PRODUCE_PROCESS, SC_ANS_PRODUCE_PROCESS,
    CS_REQ_SALESYSTEM, SC_ANS_SALESYSTEM,
)
# Opcodes adicionales de sistema/eventos incorporados para prueba de compatibilidad
NULL_PACKET = 0x0258
SA_NOTIFY = 0x02BF
CS_REQ_CHAMPIONSHIP = 0x0807
SC_ANS_CHAMPIONSHIP = 0x0808
CS_REQ_TREASUREHUNT = 0x080B
SC_ANS_TREASUREHUNT = 0x080C
CS_REQ_GAMEMODE_INFO = 0x080D
SC_ANS_GAMEMODE_INFO = 0x080E
CS_REQ_CAPTURE_BATTLE = 0x0825
SC_ANS_CAPTURE_BATTLE = 0x0826
CS_REQ_COUPLESHOPPING = 0x0827
SC_ANS_COUPLESHOPPING = 0x0828
CS_REQ_CURRENT_CAPTURE_INFO = 0x0829
SC_ANS_CURRENT_CAPTURE_INFO = 0x082A
CS_REQ_CHALLENGE = 0x082F
SC_ANS_CHALLENGE = 0x0830
CS_REQ_FIGURE_SKATING = 0x0831
SC_ANS_FIGURE_SKATING = 0x0832
CS_REQ_LIMITEDITEM = 0x0833
SC_ANS_LIMITEDITEM = 0x0834
CS_REQ_STASH = 0x0835
SC_ANS_STASH = 0x0836
CS_REQ_TRADE = 0x0837
SC_ANS_TRADE = 0x0838
CS_REQ_GAMEAI = 0x0839
SC_ANS_GAMEAI = 0x083A
CS_REQ_PUZZLE_BOOK = 0x0845
SC_ANS_PUZZLE_BOOK = 0x0846
CS_REQ_AMAZING_DUO = 0x0847
SC_ANS_AMAZING_DUO = 0x0848
CS_REQ_ITEM_COLOR_DYE = 0x084B
SC_ANS_ITEM_COLOR_DYE = 0x084C
CS_REQ_YEARCOLLECTION = 0x0853
SC_ANS_YEARCOLLECTION = 0x0854
CS_REQ_RESERVEDITEM = 0x0859
SC_ANS_RESERVEDITEM = 0x085A
CS_REQ_SERVERTIME = 0x0861
SC_ANS_SERVERTIME = 0x0862
CS_REQ_ACTIONITEM = 0x0879
SC_ANS_ACTIONITEM = 0x087A
EXTENDED_PACKETS = (
    NULL_PACKET, SA_NOTIFY,
    CS_REQ_CHAMPIONSHIP, SC_ANS_CHAMPIONSHIP,
    CS_REQ_TREASUREHUNT, SC_ANS_TREASUREHUNT,
    CS_REQ_GAMEMODE_INFO, SC_ANS_GAMEMODE_INFO,
    CS_REQ_CAPTURE_BATTLE, SC_ANS_CAPTURE_BATTLE,
    CS_REQ_COUPLESHOPPING, SC_ANS_COUPLESHOPPING,
    CS_REQ_CURRENT_CAPTURE_INFO, SC_ANS_CURRENT_CAPTURE_INFO,
    CS_REQ_CHALLENGE, SC_ANS_CHALLENGE,
    CS_REQ_FIGURE_SKATING, SC_ANS_FIGURE_SKATING,
    CS_REQ_LIMITEDITEM, SC_ANS_LIMITEDITEM,
    CS_REQ_STASH, SC_ANS_STASH,
    CS_REQ_TRADE, SC_ANS_TRADE,
    CS_REQ_GAMEAI, SC_ANS_GAMEAI,
    CS_REQ_PUZZLE_BOOK, SC_ANS_PUZZLE_BOOK,
    CS_REQ_AMAZING_DUO, SC_ANS_AMAZING_DUO,
    CS_REQ_ITEM_COLOR_DYE, SC_ANS_ITEM_COLOR_DYE,
    CS_REQ_YEARCOLLECTION, SC_ANS_YEARCOLLECTION,
    CS_REQ_RESERVEDITEM, SC_ANS_RESERVEDITEM,
    CS_REQ_SERVERTIME, SC_ANS_SERVERTIME,
    CS_REQ_ACTIONITEM, SC_ANS_ACTIONITEM,
)
CS_REQ_QUICKMATCH = 0x07F8
SC_ANS_QUICKMATCH = 0x07F9
CS_REQ_INSTANCE = 0x0803
SC_ANS_INSTANCE = 0x0804
CREATE_ROOM_PASSWORD_SIZE = 8

MUSICDATA_NAME_SIZE = 16
MUSICDATA_PATH_SIZE = 256
MUSICDATA_KIND_MAX = 4
GUILD_RESULT_HAS_GUILD = 1
GUILD_RESULT_NO_GUILD = 2


@dataclass(frozen=True)
class ServerEntry:
    identifier: int
    name: bytes
    address: bytes
    port: int
    flag_a: int = 0
    flag_b: int = 0


def fixed_field(value, length):
    if not isinstance(value, bytes) or b"\0" in value or len(value) >= length:
        raise ValueError(f"Field must be bytes shorter than {length}, without embedded NUL")
    return value.ljust(length, b"\0")


def encode_server_list_body(entries):
    entries = list(entries)
    if len(entries) > 100:
        raise ValueError("Observed registry capacity is 100 server entries")
    output = bytearray(struct.pack("<H", len(entries)))
    for entry in entries:
        output.extend(struct.pack("<H32s16sHBB", entry.identifier, fixed_field(entry.name, 32), fixed_field(entry.address, 16), entry.port, entry.flag_a, entry.flag_b))
    return bytes(output)


def decode_server_list_body(payload):
    if len(payload) < 2:
        raise ValueError("Missing server count")
    count = struct.unpack_from("<H", payload)[0]
    if count > 100 or len(payload) != 2 + count * 54:
        raise ValueError("Invalid server-list payload length or count")
    entries = []
    for offset in range(2, len(payload), 54):
        identifier, name, address, port, flag_a, flag_b = struct.unpack_from("<H32s16sHBB", payload, offset)
        entries.append(ServerEntry(identifier, name.split(b"\0", 1)[0], address.split(b"\0", 1)[0], port, flag_a, flag_b))
    return entries


CODY_CHUNK_MAX = 500
CODY_CHUNK_COUNT_MAX = 15


def encode_cody_body(text=b""):
    """Cuerpo de SC_SEND_CODYLOAD (receptor 0x005e1f8a).

    uint8 con la cantidad de bloques, y por bloque uint16 little-endian de longitud
    seguido de esos bytes. El cliente concatena los bloques en un buffer de 7501 bytes,
    separa el texto con strtok usando "_" y lo interpreta como: N, y por cada conjunto
    t1..t7, cantidad de accesorios k y k identificadores. Un texto vacio es una lista vacia.
    """
    if not isinstance(text, bytes) or b"\0" in text:
        raise ValueError("Cody text must be bytes without NUL")
    if len(text) > CODY_CHUNK_MAX * CODY_CHUNK_COUNT_MAX:
        raise ValueError("Cody text exceeds the 7500-byte client buffer")
    chunks = [text[offset:offset + CODY_CHUNK_MAX] for offset in range(0, len(text), CODY_CHUNK_MAX)]
    output = bytearray([len(chunks)])
    for chunk in chunks:
        output.extend(struct.pack("<H", len(chunk)) + chunk)
    return bytes(output)


CS_REQ_CODYUPDATE = 0x00E4


def decode_equip_composition(body):
    """CS_CHANGE_EQUIPCOMPOSITION (109): conjunto puesto, 37 bytes.

    Orden deducido de una captura real (los uids coinciden con el inventario enviado por el servidor):
    siete uint32 = cuerpo, cabeza, cara, torso, pantalon, zapatos y conjunto completo (0xffffffff si no
    hay), mas 9 bytes finales que en la captura eran ceros y cuyo significado se desconoce.
    Pendiente de confirmar con mas capturas.
    """
    if len(body) < EQUIP_COMPOSITION_SIZE or body[36]>50 or len(body)!=EQUIP_COMPOSITION_SIZE+body[36]*4:
        raise ValueError("CS_CHANGE_EQUIPCOMPOSITION debe medir 37 bytes")
    body_uid, head, face, top, bottom, shoes, whole_set = struct.unpack_from("<7I", body)
    return dict(body=body_uid, parts=[head, face, top, bottom, shoes], set=whole_set, tail=bytes(body[28:37]),accessories=list(struct.unpack_from(f'<{body[36]}I',body,37)))


def encode_equip_composition_result(ok):
    """SC_CHANGE_EQUIPCOMPOSITION (110): un byte. El receptor 0x0046c932 trata 1 como exito (aplica el
    conjunto y cierra la espera); cualquier otro valor abre una ventana de error."""
    return b"\x01" if ok else b"\x00"


def _parse_cody_chunks(body, fixed=False):
    offset, text = 1, bytearray()
    for _ in range(body[0]):
        if offset + 2 > len(body):
            raise ValueError("CODYUPDATE truncado")
        length = struct.unpack_from("<H", body, offset)[0]
        if length > CODY_CHUNK_MAX or offset + 2 + length > len(body):
            raise ValueError("CODYUPDATE: longitud de bloque invalida")
        text += body[offset + 2:offset + 2 + length]
        offset += 2 + (CODY_CHUNK_MAX if fixed else length)
    return bytes(text)


def decode_cody_update(body):
    """Texto de conjuntos de CS_REQ_CODYUPDATE (228, 7531 bytes en el cliente real).

    En 0x006a404e-0x006a4108 el cliente fija la longitud de paquete en 7531 bytes y escribe 15
    bloques consecutivos (uint16 + sus bytes, sin avanzar 500 bytes por bloque vacio), dejando
    basura de pila en el relleno final.
    """
    if not body or body[0] > CODY_CHUNK_COUNT_MAX:
        raise ValueError("CODYUPDATE: cantidad de bloques invalida")
    try:
        return _parse_cody_chunks(body, fixed=False)
    except ValueError:
        if len(body) != 1 + CODY_CHUNK_COUNT_MAX * (2 + CODY_CHUNK_MAX):
            raise
        return _parse_cody_chunks(body, fixed=True)


def encode_musicdata_body(kind, identifier, key=b"", header=b""):
    """SC_SEND_MUSICDATA: kind/id, binary key[16], encrypted OGG header[256].

    The client copies these fields with memcpy (0x8179a1/0x8179c2).
    They are binary fields, not filenames; embedded NUL and full-length data are valid.
    """
    if not 0 <= kind <= MUSICDATA_KIND_MAX:
        raise ValueError("Music data kind out of the range the client accepts")
    for value, maximum in ((key, MUSICDATA_NAME_SIZE), (header, MUSICDATA_PATH_SIZE)):
        if not isinstance(value, bytes) or len(value) > maximum:
            raise ValueError(f"Binary music field exceeds {maximum} bytes")
    return struct.pack("<II16s256s", kind, identifier, key, header)


def decode_musicdata_request(body):
    """CS_REQ_MUSICDATA (157): dos uint32 little-endian (tipo, identificador)."""
    if len(body) != 8:
        raise ValueError("CS_REQ_MUSICDATA body must be 8 bytes")
    return struct.unpack("<II", body)


def encode_guild_info_none():
    """Cuerpo de SC_RESULT_GUILDINFO (405) para un personaje sin guild.

    Receptor 0x005e6ebc: el primer byte es el resultado. 1 = tiene guild (lee identificador,
    nombres, textos y contadores, y despues pide CS_REQUEST_GUILDMEMBERLIST). 2 = sin guild:
    apaga la bandera global y completa el componente por vtbl[4](0x00d5a0dc), como las demas
    listas vacias. Cualquier otro valor se ignora y el cliente se queda esperando.
    """
    return bytes([GUILD_RESULT_NO_GUILD])


# Categorias de canal: primer indicador de cada entrada de SC_SEND_SVRLIST (receptor 0x005f56e2,
# objeto creado en 0x008131b2). Cada categoria 1..14 crea un tipo distinto de boton de canal (tabla
# de saltos 0x0050d92b); con 0 o mas de 14 el canal no se muestra. Tipos segun las clases del cliente:
CHANNEL_CATEGORY_NAMES = {
    1: "Principiantes", 2: "Idol", 3: "Idol dificultad 6", 4: "Idol -13", 5: "Idol +20", 6: "Adultos +30",
    7: "Estrella", 8: "Libre", 9: "Hierro", 10: "Charla", 11: "Charla +20", 12: "Fam batalla",
    13: "Fam amistad", 14: "Solo",
}
# La categoria tambien fija el rango de niveles (1 -> 1..3, 2 -> 1..6, 7 -> 1..8, 8 -> 1..10,
# 12 -> 1..10 con bandera Fam, 14 -> 1..6).
#
# Banners de la pantalla de canales. Cada boton de grupo llama a ChangeGroup(n) (0x00518c2d) desde
# su manejador de clic: LatinGame1 -> 1 (0x0050c575), LatinGame2 -> 2 (0x0050c58f),
# LatinGame3 -> 4 (0x0050c5dd) y LatinGame4 -> 5 (0x0050c5c3). La lista enseña los canales cuyo
# id // 100 es ese grupo (0x0050d692). El grupo 3 no lo abre ningun boton latino: sus canales
# no aparecen nunca. (Un analisis anterior suponia que LatinGame1..4 abrian los grupos 1..4.)
LOBBY_GROUPS = {"Principiantes": 1, "Normal 1": 2, "Profesional": 4, "FAM": 5}
# Grupo (banner) donde se coloca cada categoria. Asignacion por rango de niveles y por nombre del
# tipo de canal; no esta confirmada contra un servidor original.
CHANNEL_CATEGORY_GROUPS = {1: 1, 2: 2, 3: 2, 4: 2, 5: 2, 6: 2, 14: 2, 7: 4, 8: 4, 9: 4, 10: 4, 11: 4, 12: 5, 13: 5}
# Canales por categoria en el diseno por defecto. El orden fija los ids dentro de cada grupo.
# Un canal "Libre 1" (niveles 1..10) y un "Fam batalla 1": el juego no dice en que canal entra, asi
# que los dos llevan al mismo servidor y comparten salas. El de Fam hace falta para la partida rapida
# de la Batalla Fam: quien crea la sala busca un canal de categoria 12 y, sin el, se queda parado
# (0x0060ee4b). --layout permite otro diseno (ej. 1:3,2:4,14:1,7:3,8:4,12:2,13:2).
CHANNEL_CATEGORY_COUNTS = {8: 1, 12: 1}


def default_channels(port, address=b"127.0.0.1", layout=None):
    entries, counters = [], {}
    for category, count in (layout or CHANNEL_CATEGORY_COUNTS).items():
        group = CHANNEL_CATEGORY_GROUPS.get(category, 2)
        label = CHANNEL_CATEGORY_NAMES.get(category, f"Tipo {category}")
        for number in range(1, count + 1):
            counters[group] = counters.get(group, 0) + 1
            if counters[group] >= 100:
                raise ValueError("A lobby group supports at most 99 channel identifiers")
            identifier = group * 100 + counters[group]
            entries.append(ServerEntry(identifier, f"{label} {number}".encode(), address, port, category, 0))
    return entries


TUTORIAL_LIST_MAX = 1500
# Ids que el cliente consulta: 1..4 (0x00942f27) y 3000 + 0..25 (0x004617f9, 0x00461805). Los
# desconocidos se ignoran (0x00816c2e no hace nada si el id no existe), asi que se manda un rango amplio.
TUTORIAL_CLEARED_IDS = tuple(range(1, 100)) + tuple(range(3000, 3100))


def encode_tutorial_list(ids=()):
    """Cuerpo de SC_SEND_TUTORIALLIST (143), receptor 0x005f674c.

    uint16 cantidad y, por entrada, uint32 id de tutorial ya completado (el receptor marca el
    byte [entrada+0x54] = 1 y pone la fecha local). Con la lista vacia el cliente trata todos los
    tutoriales como pendientes y arranca la mision de tutorial.
    """
    ids = list(ids)
    if len(ids) > TUTORIAL_LIST_MAX:
        raise ValueError("Tutorial list exceeds the 6002-byte client buffer")
    return struct.pack("<H", len(ids)) + b"".join(struct.pack("<I", value) for value in ids)


BKG_URL_SIZE = 100
BKG_URL_MAX = 8


def encode_bkg_serverlist(hosts=(), selected=0):
    """Cuerpo de SC_BKG_SERVERLIST (204), receptor 0x005f5a1a.

    uint8 indice del servidor elegido, uint8 cantidad y, por entrada, 100 bytes de texto
    (relleno con ceros). Cada texto es un host ("127.0.0.1:16180") o una URL que empieza por
    "http://". Cuando un .snb local falta o su MD5 no coincide con PARAM\\SoundHashTable.slk,
    el cliente lo descarga de "<url>/BKG/<archivo>.snb" (formatos "%s/BKG/%s" o
    "http://%s/BKG/%s", leidos en 0x819588). Con la lista vacia (`00 00`) no hay descarga posible.
    Un indice fuera de rango vuelve a 0 (0x817a3a).
    """
    hosts = [host if isinstance(host, bytes) else host.encode("ascii") for host in hosts]
    if len(hosts) > BKG_URL_MAX:
        raise ValueError("Too many music servers")
    if hosts and not 0 <= selected < len(hosts):
        raise ValueError("Selected music server out of range")
    return bytes([selected if hosts else 0, len(hosts)]) + b"".join(fixed_field(host, BKG_URL_SIZE) for host in hosts)


def encode_channel_info_body(occupancy):
    """Cuerpo de SC_SEND_CHANNELINFO (130), receptor 0x005e044a.

    uint8 con la cantidad y, por canal, uint32 identificador (se compara con el identificador
    de la lista de servidores) y uint32 de usuarios. 200 o mas marca el canal como lleno.
    Solo actualiza canales ya conocidos; no crea ninguno. Maximo 100 (registro: 801 bytes).
    """
    occupancy = list(occupancy)
    if len(occupancy) > 100:
        raise ValueError("Observed registry capacity is 100 channels")
    return bytes([len(occupancy)]) + b"".join(struct.pack("<II", identifier, users) for identifier, users in occupancy)


# Respuestas de arranque del lobby (receptores desensamblados; ver evidence/lobby-findings.md).
# Ninguna se ha confirmado todavia con el cliente real.

def encode_goldentime_empty():
    """SC_SEND_GOLDENTIME (764), receptor 0x00467714.

    Primer byte = tipo. Con 1 o 2 lee un uint16 de cantidad (0 apaga la bandera de tiempo
    dorado y no lee mas). Con 4 lee un mensaje de texto. Cualquier otro tipo se ignora.
    """
    return b"\x01\x00\x00"


def encode_itemonoff_empty():
    """SC_SEND_ITEMONOFF (768), receptor cerca de 0x004681xx (log en 0x00468203).

    Primer byte = tipo. Con 1 o 2 limpia las listas, lee un uint16 de cantidad y, por entrada,
    un byte y un uint32. Con 3 solo limpia. Cantidad 0 = ningun objeto deshabilitado.
    """
    return b"\x01\x00\x00"


def encode_music_hot_empty():
    """SC_ANS_MUSIC_HOT (2021), receptor con log en 0x00465e49.

    Limpia cuatro listas y lee un byte de cantidad; con 0 salta el bucle de entradas.
    """
    return b"\x00"


def encode_hottime_ignored():
    """SC_ANS_HOTTIME (2046), receptor 0x0046598d.

    Primer byte = tipo; solo 1, 2 y 3 hacen algo. Cualquier otro valor sale sin efectos, asi que
    `00` equivale a 'sin hot time' sin tocar el estado del cliente.
    """
    return b"\x00"


MSN_CHARINFO_NAME_SIZE = 20
MSN_CHARINFO_REQUEST_SIZE = 1 + MSN_CHARINFO_NAME_SIZE
MSN_CHARINFO_NOT_FOUND_SIZE = 158


def decode_msn_charinfo_request(body):
    """CS_MSN_CHARINFO (553): un byte de bandera y el nombre del personaje (20 bytes).

    Observado en el cliente real: `00` + "Jugador" rellenado con ceros, es decir, el cliente
    consulta su propio personaje justo despues de CS_REQUEST_GUILDINFO.
    """
    if len(body) != MSN_CHARINFO_REQUEST_SIZE:
        raise ValueError("CS_MSN_CHARINFO body must be 21 bytes")
    return body[0], body[1:]


def encode_msn_charinfo_not_found(name, character_id=1):
    """Cuerpo de SC_MSN_CHARINFO (554) que cierra la consulta por la ruta de fallo.

    Receptor `NetComponent_RequestCharacterInfo::OnRecv_SC_MSN_CHARINFO` (0x005e0e12).
    Sin esta respuesta el componente nunca completa su paso de carga y el cliente queda
    esperando (en el log: ultima solicitud sin respuesta = 553, luego solo keepalives).

    Orden de lectura (desplazamiento: tipo):
        0    uint8  resultado; distinto de 0 sale SIN completar el paso, asi que debe ser 0
        1    uint32 identificador del personaje (se guarda en 0x00d5c81c+0x54 y 0x00d5c840+0x8c)
        5    char[20] nombre; el cliente lo compara en mayusculas con el nombre pedido
                      (toupper en ambos lados). Si no coincide, sale sin completar
        25   uint16, 27 uint8, 28 uint32, 32 char[20], 52 uint8
        53   uint8  "encontrado". 0 -> escribe "...OnRecv_SC_MSN_CHARINFO failure" en el log y
                      completa el paso por vtbl[4](0x00d5a0dc), igual que otras listas vacias
        54   uint32, 58 char[100]
    Con "encontrado" distinto de 0 el receptor sigue leyendo apariencia, lista de objetos y
    estadisticas (formato sin descifrar por completo); por eso aqui solo se usa la ruta de
    fallo, que esta totalmente decodificada. Total: 158 bytes.
    Pendiente de confirmar con el cliente real.
    """
    if not isinstance(name, bytes) or len(name) != MSN_CHARINFO_NAME_SIZE:
        raise ValueError("Character name must be exactly 20 bytes")
    return struct.pack("<BI20sHBI20sBBI100s", 0, character_id, name, 0, 0, 0, bytes(20), 0, 0, 0, bytes(100))


def encode_accessgage(request_body, percent=0, extra=0):
    """Cuerpo de SC_ANS_ACCESSGAGE (1503) para CS_REQ_ACCESSGAGE (1502, `03 01000000`).

    Receptor 0x005beeae: omite un byte y un uint32 (eco de la solicitud) y lee dos bytes:
    porcentaje (0x64 = completo) y un segundo valor, que alimentan la barra (gauge) de la
    interfaz. Con 0 y 0 la barra queda vacia. Este receptor solo anima la barra; no se ha
    visto que bloquee la carga, pero el cliente reintenta la solicitud mientras no recibe nada.
    Pendiente de confirmar con el cliente real.
    """
    if len(request_body) != 5:
        raise ValueError("CS_REQ_ACCESSGAGE body must be 5 bytes")
    if not (0 <= percent <= 255 and 0 <= extra <= 255):
        raise ValueError("Gauge values are single bytes")
    return bytes(request_body) + bytes([percent, extra])


def encode_newfam_info_none(request_body):
    """Cuerpo de SC_GENERIC_GUILD (471) para CS_GENERIC_GUILD (470) con subcomando 1: sin Fam.

    Emisor: NetComponent_RequestNewFamInfo::OnEvent (0x005f0ee7). Envia 470 con 21 bytes:
    `01` + nombre del personaje (20 bytes) y deja la bandera global 0x00d59bc4 en 1 hasta
    recibir la respuesta. Receptor (0x005f059a): primer byte = subcomando (debe ser 1; otro
    valor se ignora y la bandera queda en 1), segundo byte = resultado. Con resultado distinto
    de 1 anula el registro del receptor 471, pone la bandera a 0 y completa el paso de carga
    por vtbl[4](0x00d5a0dc), sin leer mas. Con 1 sigue leyendo los datos de la Fam (sin
    descifrar por completo), por eso solo se usa la ruta "sin Fam".
    Pendiente de confirmar con el cliente real.
    """
    if len(request_body) != 21 or request_body[0] != GENERIC_GUILD_NEWFAM_INFO:
        raise ValueError("Expected CS_GENERIC_GUILD subcommand 1 with a 20-byte name")
    return bytes([GENERIC_GUILD_NEWFAM_INFO, 0])


@dataclass(frozen=True)
class CreateRoomRequest:
    name: bytes
    mode: int
    option: int
    password: bytes
    music_id: int


def decode_create_room_request(body):
    """CS_CREATE_ROOM (25), emisor 0x005d2259.

    uint8 longitud del nombre, nombre, uint8 modo (tambien se guarda como tipo de sala actual),
    uint8 adicional, contrasena de 8 bytes rellena con ceros y uint32 de cancion (0 si no hay).
    Observado en el cliente real: nombre de 18 bytes, modo 1, resto a cero (33 bytes).
    """
    if not body or len(body) != body[0] + 15:
        raise ValueError("CS_CREATE_ROOM body must be name length + 15 bytes")
    size = body[0]
    password = body[3 + size:3 + size + CREATE_ROOM_PASSWORD_SIZE]
    (music_id,) = struct.unpack_from("<I", body, 3 + size + CREATE_ROOM_PASSWORD_SIZE)
    return CreateRoomRequest(body[1:1 + size], body[1 + size], body[2 + size], password, music_id)


def encode_create_room_result(room_id):
    """SC_CREATE_ROOM (26), receptor 0x005d216a: salta un byte y lee el uint16 de la sala.

    El receptor no examina el primer byte; se envia 1. Despues completa el paso de creacion.
    Pendiente de confirmar con el cliente real.
    """
    if not 0 <= room_id <= 0xFFFF:
        raise ValueError("Room identifier must fit in uint16")
    return b"\x01" + struct.pack("<H", room_id)


def encode_stamp_attend_unavailable():
    """SC_ANS_STAMP selector 2 (asistencia), receptor 0x005f5cb0.

    El segundo byte 3, 4 o 5 toma la ruta sin cambios de estado y completa el paso; se usa 5.
    El significado exacto de cada codigo no esta resuelto. Pendiente de confirmar con el cliente real.
    """
    return bytes([STAMP_SELECTOR_ATTEND, STAMP_ATTEND_UNAVAILABLE])


def encode_loginevent_none():
    """SC_ANS_LOGINEVENT, receptor 0x00465d8b: un byte distinto de cero no abre la ventana de evento."""
    return b"\x01"


def parse_channel_layout(text):
    """Convierte '1:1,2:2,7:3' en {categoria: cantidad}. 'all' = categorias 1..20 con un canal."""
    text = (text or "").strip().lower()
    if text == "all":
        return {category: 1 for category in range(1, 21)}
    layout = {}
    for part in text.split(","):
        category, _, count = part.partition(":")
        category, count = int(category), int(count or 1)
        if not 0 <= category <= 255 or not 1 <= count <= 9:
            raise ValueError("Category must be 0-255 and count 1-9")
        layout[category] = count
    if not layout or sum(layout.values()) > 100:
        raise ValueError("Layout must define between 1 and 100 channels")
    return layout


# Sala de espera (CGameStage_WaitingRoom_Renew). Formatos sacados del desensamblado de los
# receptores; los campos marcados "sin confirmar" se envian a cero hasta probarlos con el
# cliente real (ver evidence/room-findings.md).
SC_BROADCAST_JOIN_ROOM = 0x0022
SC_SEND_ROOMINFO = 0x0027
SC_BROADCAST_ROOMMASTER = 0x0056

ROOM_NAME_SIZE = 20
ROOM_SLOT_BYTES = 24
ROOM_INFO_SIZE = 74
ROOM_PLAYER_FIXED_SIZE = 164
ROOM_MASTER_SIZE = 10
# Paquetes de sala cuyo cuerpo se guarda en el registro para el reporte.
ROOM_LOGGED_BODY_IDS = (0x001A, SC_BROADCAST_JOIN_ROOM, SC_SEND_ROOMINFO, SC_BROADCAST_ROOMMASTER)


def encode_room_info(master_id, name, mode, password, music_id, slots=None, map_id=0, value_a=0, value_b=0):
    """SC_SEND_ROOMINFO (39), receptor 0x005453f0 (74 bytes, igual al registro).

    Orden de lectura: 1 byte que se salta (se envia 1), uint32 que se guarda como identificador
    de la sala/duenio (obj+0x0c), nombre de 20 bytes, uint8 de modo (obj+0x21), contrasena de
    8 bytes, uint32 de cancion, 24 bytes de estado de slots (uno por slot, sin confirmar su
    codigo), y tres uint32: map_id (se busca en la tabla 0xd5c798; si no existe se ignoran los
    dos siguientes), value_a y value_b (obj+0xfb / obj+0xff).
    El uint32 de cancion se busca en la tabla 0xd5c730: con 3 o sin coincidencia el cliente
    muestra el texto alternativo en lugar del titulo; con coincidencia muestra el titulo.
    """
    slots = bytes(ROOM_SLOT_BYTES) if slots is None else bytes(slots)
    if len(slots) != ROOM_SLOT_BYTES:
        raise ValueError("Room info needs exactly 24 slot bytes")
    if len(password) != CREATE_ROOM_PASSWORD_SIZE:
        raise ValueError("Room password must be 8 bytes")
    return struct.pack("<BI20sB8sI24sIII", 1, master_id, fixed_field(name, ROOM_NAME_SIZE), mode, password, music_id, slots, map_id, value_a, value_b)


def encode_room_master(slot, flag, master_id, value=0):
    """SC_BROADCAST_ROOMMASTER (86), receptor 0x005356f1 (10 bytes).

    uint8 y uint8 (se pasan a 0x00806c8e / 0x00806ce4; el primero parece el slot), uint32 que
    se guarda como obj+0x0c (identificador del duenio) y uint32 adicional. Sin confirmar.
    """
    return struct.pack("<BBII", slot, flag, master_id, value)


SC_SEND_CHANGEEQUIP = 83


def encode_change_equip(player_id, name, appearance, whole_set=0xFFFFFFFF, accessories=()):
    """83 a los demas de la sala tras guardar ropa (receptor 0x00544b77): u32 cuenta | 7 u32 (forma, cabeza,
    cara, torso, pantalon, zapatos, conjunto; como el 34 en 105..129) | u32 0 | u8 0 | nombre[20] |
    u8 cantidad de accesorios + accesorios (u32[]). Busca la cuenta sin comprobar nulo: solo a quien la tiene en su sala."""
    from servidor.juego.avatar_inventory import avatar_body
    _gender, form = avatar_body(appearance)
    head, face, top, bottom, shoes = appearance
    acc_list = tuple(accessories)[:255]
    return (struct.pack("<I7IIB", player_id, form, head, face, top, bottom, shoes, whole_set, 0, 0)
            + fixed_field(name, ROOM_NAME_SIZE)
            + bytes((len(acc_list),)) + b"".join(struct.pack("<I", sn) for sn in acc_list))


def encode_room_player(player_id, name, appearance, slot=0, level=1, experience=0, group=0, fam=None, titles=(0, 0, 0), keep_title=0, whole_set=0xFFFFFFFF, accessories=()):
    """SC_BROADCAST_JOIN_ROOM (34), receptor 0x005438b5: un jugador por paquete.

    Desplazamientos (cuerpo) verificados en el desensamblado: 0 uint32 identificador del
    jugador; 4..11 ocho uint8 (el primero se usa como slot, sin confirmar; el de 10 es el primer
    byte del avatar, igual que en SC_SEND_EQUIPITEMLIST); 12 uint32; 16 y 36 nombres de 20
    bytes; 56, 60, 64 tres uint32 de titulos; 68 uint8 conservar titulo; 69 y 73 uint32;
    77 nombre de 20 bytes; 97..132 nueve uint32 de los que 105, 109, 113, 117, 121, 125 y 129
    son, en ese orden, los siete uint32 del avatar (1, cabeza, cara, torso, pantalon, zapatos,
    conjunto completo); 73 marca de la Fam (con != 0 sale «[Fam]») y 77 su nombre (0x00543afc);
    133 uint32, 137 uint8 y 138 nombre de 20 bytes van a otro gestor (0x00543c8f), no a la Fam;
    158, 159 uint8; 160 uint32; 164 uint8 con la cantidad de accesorios seguido de esa
    cantidad de uint32 y una cola de uint32, uint32 y uint8.
    Nivel en 11 y experiencia en 12: secuencia de argumentos a 0x4074d5.
    El resto de campos no confirmados se mantiene a cero.
    """
    if len(appearance) != 5:
        raise ValueError("The avatar needs five appearance identifiers")
    body = bytearray(ROOM_PLAYER_FIXED_SIZE)
    from servidor.juego.avatar_inventory import avatar_body
    gender, form = avatar_body(appearance)
    struct.pack_into("<I", body, 0, player_id)
    body[4] = slot
    body[5] = group  # 0 jugadores, 1 espectadores (info+9, 0x0054394a)
    body[10] = gender  # primer argumento de 0x407a1e
    body[11] = level
    struct.pack_into("<I", body, 12, experience)
    for offset in (16, 36, 77):
        body[offset:offset + ROOM_NAME_SIZE] = fixed_field(name, ROOM_NAME_SIZE)
    struct.pack_into("<3IB", body, 56, *(int(t) for t in titles), keep_title & 0xFF)
    if fam is not None:
        # Fam (0x00543afc): 73 = marca (con != 0 el jugador lleva «[Fam]») y 77 = nombre de la Fam.
        struct.pack_into("<I", body, 73, fam[0])
        body[77:77 + ROOM_NAME_SIZE] = fixed_field(fam[1], ROOM_NAME_SIZE)
    struct.pack_into("<I", body, 105, form)  # indice de cuerpo: 1 chico, 2 chica
    # 14 reordena cabeza/cara al llamar a 0x407a1e (0x5e5752..0x5e5767).
    # 34 llama con cara de 113 y cabeza de 109 (0x543e7a..0x543e9a).
    for offset, value in zip((109, 113, 117, 121, 125), appearance):
        struct.pack_into("<I", body, offset, value)
    struct.pack_into("<I", body, 129, whole_set)
    acc_list = tuple(accessories)[:255]
    return (bytes(body) + bytes((len(acc_list),))
            + b"".join(struct.pack("<I", sn) for sn in acc_list) + struct.pack("<IIB", 0, 0, 0))
