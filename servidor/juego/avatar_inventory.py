"""Inventario mínimo persistente y perfil completo del personaje local.

Receptores originales: 0x005e801f (24), 0x005e0e12 (554).
Los cuerpos 2..5 proceden de GeneralItemTable, no son identificadores de ropa.
"""
from functools import lru_cache
import json
from pathlib import Path
import struct
import time

from servidor.comun.protocol import NO_ITEM, decode_equip_composition, encode_msn_charinfo_not_found

EVENT_ITEM = struct.Struct("<IIQBBIH5B")
# Receptores diferentes: 005e8bdb lee dos uint64 (33 bytes por accesorio),
# 005e8546 no lee cantidad ni fecha de compra (25 bytes por conjunto).
ACCESSORY_ITEM = struct.Struct('<IIQBBQH5B')
SET_ITEM = struct.Struct('<IIQBBH5B')
BODY_ITEMS = {"Form_00_Male": 2, "Form_00_Female": 3,
              "Form_01_Male": 4, "Form_01_Female": 5,
              "Form_02_Male": 71, "Form_02_Female": 72,
              "Form_03_Male": 162, "Form_03_Female": 163}


@lru_cache(maxsize=1)
def avatar_items():
    path = Path(__file__).resolve().parents[2] / "data" / "avatar-items.json"
    if not path.is_file():
        # Sin el juego (GitHub, pruebas) no hay catalogo de ropa: ninguna prenda se reconoce, el
        # cuerpo sale como chico y lo que no es ropa (corazones, objetos generales) sigue funcionando.
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


SLOT_PARTS = ("Head", "Face", "Tunic", "Pants", "Shoes")  # orden de la apariencia y de CS_CHANGE_EQUIPCOMPOSITION


def character_form(appearance):
    forms={avatar_items()[str(sn)]['class'] for sn in appearance if str(sn) in avatar_items()}
    return next(iter(forms)) if len(forms)==1 else None


@lru_cache(maxsize=1)
def basic_body_clothing():
    """Cinco prendas Basic del catalogo local por clase de cuerpo."""
    from servidor.juego.shop_catalog import catalog
    result = {}
    for form in BODY_ITEMS:
        parts = {}
        for item in sorted(catalog().values(), key=lambda e: e['sn']):
            if item['kind'] == 1 and item['avatar_class'] == form and item['condition'] == 'Basic':
                parts.setdefault(item['part'], item['sn'])
        if all(part in parts for part in SLOT_PARTS):
            result[form] = tuple(parts[part] for part in SLOT_PARTS)
    return result


def owned_body_forms(store, account=1):
    from servidor.juego.shop import owned_items
    reverse = {sn: form for form, sn in BODY_ITEMS.items()}
    forms = {character_form(store.profile(account)['appearance'])}
    forms.update(reverse[sn] for _, sn, *_ in owned_items(store, 8, account) if sn in reverse)
    return forms - {None}


def body_starter_items(store, account=1):
    # UIDs reservados, estables y separados de prendas iniciales/compras. Son el
    # equipo basico del cuerpo adquirido, no compras ni cargos adicionales.
    original = character_form(store.profile(account)['appearance'])
    forms = owned_body_forms(store, account) - {original}
    defaults = basic_body_clothing()
    return [(account * 1000000 + 100 + index * 5 + slot, sn)
            for index, form in enumerate(BODY_ITEMS) if form in forms
            for slot, sn in enumerate(defaults[form])]


def selected_form(store, account=1):
    row=store.connection.execute('SELECT body_uid FROM character_equipment_extra WHERE account=?',(account,)).fetchone()
    if row and row[0]!=account*1000000+1:
        from servidor.juego.shop_catalog import catalog,key
        owned=store.connection.execute('SELECT item_sn FROM character_shop_items WHERE uid=? AND account=? AND item_type=8 AND (expires=0 OR expires>?)',(row[0],account,int(time.time()))).fetchone()
        if owned:
            return catalog().get(key(8,owned[0]),{}).get('avatar_class')
    return character_form(store.profile(account)['appearance'])


def item_form_id(item_sn, catalog=None):
    """Indice 1..8 de la clase de cuerpo (0x005e8260 / 0x007fd385) para ropa del inventario."""
    items = avatar_items() if catalog is None else catalog
    form = items.get(str(item_sn), {}).get("class")
    return AVATAR_FORMS.index(form) + 1 if form in AVATAR_FORMS else 1


def inventory_record(uid,sn,expires=0,selected=0,duration=0,quantity=1,key64=None):
    from datetime import datetime
    expiry=datetime.fromtimestamp(expires) if expires else None
    date=(expiry.year,expiry.month,expiry.day,expiry.hour,expiry.minute,expiry.second) if expiry else (0,)*6
    return EVENT_ITEM.pack(uid,sn,expires if key64 is None else key64,selected,duration,quantity,*date)


def inventory_packets(records, limit=8188):
    # Contador uint8 del receptor y cuerpo de como mucho 8188 bytes (transporte): con registros de
    # 33 bytes caben 248, no 250.
    step = min(250, (limit - 1) // max(1, len(records[0]))) if records else 250
    return [bytes((len(records[i:i+step]),))+b''.join(records[i:i+step]) for i in range(0,len(records),step)] or [b'\0']


def creation_problem(body, items=None):
    """Motivo por el que la ropa de un personaje nuevo no vale, o None.

    La pantalla de creacion solo ofrece prendas Basic del mismo cuerpo, una por ranura y en el
    orden de SLOT_PARTS (comprobado con un personaje creado por el cliente real)."""
    if len(body) != 40:
        return "longitud"
    if items is None:
        from servidor.juego.shop_catalog import catalog
        items = catalog()
    entries = [items.get(f"1:{sn}") for sn in struct.unpack_from("<5I", body, 20)]
    if any(entry is None or entry.get("condition") != "Basic" for entry in entries):
        return "prenda_que_no_es_de_creacion"
    if [entry.get("part") for entry in entries] != list(SLOT_PARTS):
        return "ranuras_desordenadas"
    forms = {entry.get("avatar_class") for entry in entries}
    if len(forms) != 1 or not forms <= set(BODY_ITEMS):
        return "cuerpos_mezclados"
    return None


def purchased_inventory(store,kind,account=1):
    from servidor.juego.shop import owned_items
    extra=store.connection.execute('SELECT fullset_uid,accessories FROM character_equipment_extra WHERE account=?',(account,)).fetchone()
    selected=({extra[0]}|set(struct.unpack(f'<{len(extra[1])//4}I',extra[1]))) if extra else set()
    from datetime import datetime
    rings={}
    if kind==7 and store.connection.execute("SELECT 1 FROM sqlite_master WHERE name='ring_couples'").fetchone():
        # Anillos de pareja (rings.py): primer u64 = clave del objeto (la del bloque de miembro de
        # 242/246) y segundo = id de la pareja de anillo; asi el cliente los asocia y los activa.
        rings={uid:ring for ring,a_uid,b_uid in store.connection.execute('SELECT id,a_uid,b_uid FROM ring_couples') for uid in (a_uid,b_uid)}
    records=[]
    from servidor.juego.shop import period
    for uid,sn,expires,duration,quantity in owned_items(store,kind,account):
        duration=period(duration,expires)
        expiry=datetime.fromtimestamp(expires) if expires else None
        date=(expiry.year,expiry.month,expiry.day,expiry.hour,expiry.minute,expiry.second) if expiry else (0,)*6
        if kind==7 and uid in rings:
            records.append(ACCESSORY_ITEM.pack(uid,sn,uid,int(uid in selected),duration,rings[uid],*date))
        elif kind==7:
            # Fuera de ring_couples el segundo u64 debe ser 0 (couple_uid): cualquier valor != 0 hace
            # que 0x0046a55f trate el accesorio como item de pareja y muestre "No puede ser equipado."
            records.append(ACCESSORY_ITEM.pack(uid,sn,expires,int(uid in selected),duration,0,*date))
        elif kind==9:
            records.append(SET_ITEM.pack(uid,sn,expires,int(uid in selected),duration,*date))
        else:
            raise ValueError('El serializador requiere tipo 7 o 9')
    return inventory_packets(records)


def equipped_extra(store,account=1):
    from servidor.juego.shop import owned_items
    row=store.connection.execute('SELECT fullset_uid,accessories FROM character_equipment_extra WHERE account=?',(account,)).fetchone()
    if not row:return 0xffffffff,[]
    sets={r[0]:r[1] for r in owned_items(store,9,account)}
    accessories={r[0]:r[1] for r in owned_items(store,7,account)}
    return sets.get(row[0],0xffffffff),[accessories[uid] for uid in struct.unpack(f'<{len(row[1])//4}I',row[1]) if uid in accessories]


# Indice de cuerpo que el cliente pasa a 0x407a1e (segundo argumento) junto con el genero (primero).
# Al crear personaje (0x5eb2e9) usa 1 si la cuenta es chico y 2 si es chica; el resto sigue el orden
# de las clases (sin comprobar en el juego para Form_01..03). Con 1 a una chica se le pone el
# esqueleto de chico y se deforman hombros, codos y manos.
AVATAR_FORMS = ("Form_00_Male", "Form_00_Female", "Form_01_Male", "Form_01_Female",
                "Form_02_Male", "Form_02_Female", "Form_03_Male", "Form_03_Female")


def avatar_body(appearance):
    """(genero 0 chico / 1 chica, indice de cuerpo 1..8) segun las prendas puestas."""
    try:
        form = character_form(appearance)
    except (OSError, ValueError, KeyError):
        form = None
    if form in AVATAR_FORMS:
        return int(form.endswith("Female")), AVATAR_FORMS.index(form) + 1
    return 0, 1


def character_gender(appearance):
    """Genero ("Male"/"Female") de las prendas con las que se creo el personaje; None si no se sabe."""
    form=character_form(appearance)
    return form.rsplit('_',1)[1] if form else None


def fits_gender(item_sn, gender):
    """False solo si el objeto es una prenda conocida de otro genero. Lo que no es prenda no se oculta."""
    entry = avatar_items().get(str(item_sn))
    return entry is None or gender is None or entry["gender"] == gender


def change_composition(store, body, account=1):
    """Guarda el conjunto de CS_CHANGE_EQUIPCOMPOSITION (109). Devuelve (ok, detalle para el registro).

    Valida que el cuerpo sea el de la cuenta, que cada uid exista, que la prenda corresponda a su ranura
    (cabeza, cara, torso, pantalon, zapatos) y que sea del genero del personaje. Si algo falla no se guarda nada.
    """
    try:
        request = decode_equip_composition(body)
    except ValueError as error:
        return False, dict(reason="tamano", detail=str(error))
    detail = dict(uids=request["parts"], set=request["set"], tail=request["tail"].hex())
    if store.get(account) is None:
        return False, dict(detail, reason="sin_personaje")
    form=character_form(store.profile(account)['appearance'])
    if request['body']!=account*1000000+1:
        from servidor.juego.shop import owned_items
        from servidor.juego.shop_catalog import catalog as shop_catalog,key
        bodies={uid:sn for uid,sn,*_ in owned_items(store,8,account)}
        form=shop_catalog().get(key(8,bodies.get(request['body'],0)),{}).get('avatar_class')
        if form not in BODY_ITEMS:return False,dict(detail,reason='cuerpo_distinto')
    gender=form.rsplit('_',1)[-1] if form else None
    catalog = avatar_items()
    for slot, uid in enumerate(request["parts"]):
        item_sn = store.item_for_uid(uid, account)
        entry = catalog.get(str(item_sn)) if item_sn is not None else None
        if item_sn is None:
            return False, dict(detail, reason="uid_desconocido", slot=SLOT_PARTS[slot], uid=uid)
        if entry is None or entry["part"] != SLOT_PARTS[slot]:
            return False, dict(detail, reason="parte_incorrecta", slot=SLOT_PARTS[slot], item_sn=item_sn)
        if not fits_gender(item_sn, gender):
            return False, dict(detail, reason="otro_genero", slot=SLOT_PARTS[slot], item_sn=item_sn)
        if entry['class']!=form:
            return False,dict(detail,reason='otro_cuerpo',slot=SLOT_PARTS[slot],item_sn=item_sn)
    from servidor.juego.shop import owned_items
    from servidor.juego.shop_catalog import catalog as shop_catalog,key
    accessories={uid:sn for uid,sn,*_ in owned_items(store,7,account)}
    sets={uid:sn for uid,sn,*_ in owned_items(store,9,account)}
    chosen=request.get('accessories',[])
    if len(set(chosen))!=len(chosen) or any(uid not in accessories for uid in chosen):return False,dict(detail,reason='accesorio_no_poseido')
    for uid in chosen:
        entry=shop_catalog()[key(7,accessories[uid])]
        cls=entry['avatar_class']
        if cls.startswith('Form_') and cls!=form:return False,dict(detail,reason='accesorio_incompatible')
        if entry.get('gender') in ('Male','Female') and (not form or not form.endswith('_'+entry['gender'])):return False,dict(detail,reason='accesorio_incompatible')
    if request['set']!=0xffffffff and (request['set'] not in sets or shop_catalog()[key(9,sets[request['set']])]['avatar_class']!=form):
        return False,dict(detail,reason='conjunto_incompatible')
    with store.connection:
        store.connection.execute('INSERT INTO character_equipped VALUES (?,?) ON CONFLICT(account) DO UPDATE SET uids=excluded.uids',(account,struct.pack('<5I',*request['parts'])))
        store.connection.execute('INSERT INTO character_equipment_extra VALUES (?,?,?,?) ON CONFLICT(account) DO UPDATE SET body_uid=excluded.body_uid,fullset_uid=excluded.fullset_uid,accessories=excluded.accessories',(account,request['body'],request['set'],struct.pack(f'<{len(chosen)}I',*chosen)))
    return True, dict(detail, reason="guardado", item_sns=store.current_appearance(account))


def body_item(appearance):
    form=character_form(appearance)
    if form in BODY_ITEMS:return BODY_ITEMS[form]
    raise ValueError("La apariencia no contiene un tipo de cuerpo reconocido")


def event_inventory(store, account=1):
    if store.get(account) is None:
        return b"\0"
    profile = store.profile(account)
    selected = body_item(profile["appearance"])
    connection = store.connection
    with connection:
        connection.execute("CREATE TABLE IF NOT EXISTS character_event_inventory (account INTEGER PRIMARY KEY REFERENCES characters(account), uid INTEGER NOT NULL UNIQUE, item_sn INTEGER NOT NULL, selected INTEGER NOT NULL CHECK(selected = 1))")
        connection.execute("INSERT INTO character_event_inventory VALUES (?, ?, ?, 1) ON CONFLICT(account) DO UPDATE SET item_sn=excluded.item_sn",
                           (account, account * 1000000 + 1, selected))
    uid, item_sn, state = connection.execute("SELECT uid, item_sn, selected FROM character_event_inventory WHERE account = ?", (account,)).fetchone()
    # uid, GeneralItemSN, expiration64, equipped state, duration mode, quantity,
    # expiration year/month/day/hour/minute/second. Basic bodies are permanent.
    from servidor.juego.shop import consolidate_general_stacks, owned_items, period
    consolidate_general_stacks(store, account)
    extra=connection.execute('SELECT body_uid FROM character_equipment_extra WHERE account=?',(account,)).fetchone()
    general=owned_items(store,8,account)
    selected_uid=extra[0] if extra and extra[0] in {uid}|{row[0] for row in general} else uid
    records=[inventory_record(uid,item_sn,selected=int(uid==selected_uid),key64=uid)]
    records += [inventory_record(u,s,e,int(u==selected_uid),period(d,e),q,key64=u) for u,s,e,d,q in general]
    if len(records)>255:raise ValueError('Inventario general supera contador uint8')
    return bytes((len(records),))+b''.join(records)


def clothing_inventory(store, account=1):
    if store.get(account) is None:
        return b"\0"
    appearance = store.profile(account)["appearance"]
    catalog = avatar_items()
    for identifier in appearance:
        if str(identifier) not in catalog:
            raise ValueError(f"Prenda no encontrada en los recursos: {identifier}")
    connection = store.connection
    with connection:
        connection.execute("CREATE TABLE IF NOT EXISTS character_clothing_inventory (account INTEGER NOT NULL REFERENCES characters(account), slot INTEGER NOT NULL, uid INTEGER NOT NULL UNIQUE, item_sn INTEGER NOT NULL, PRIMARY KEY(account, slot))")
        for slot, item_sn in enumerate(appearance):
            connection.execute("INSERT INTO character_clothing_inventory VALUES (?, ?, ?, ?) ON CONFLICT(account, slot) DO UPDATE SET item_sn=excluded.item_sn",
                               (account, slot, account * 1000000 + 2 + slot, item_sn))
    entries = connection.execute("SELECT uid, item_sn FROM character_clothing_inventory WHERE account=? ORDER BY slot", (account,)).fetchall()
    # Same 29-byte wire record as packet24; 0x005e8260 sets its internal
    # type=1 (ItemTable). State=1 fills all five equipped slots in 0x00809d15.
    # Los objetos comprados se envian sin equipar (estado 0) tras las cinco prendas puestas.
    bought = store.purchases(account)
    # Estado 1 = puesto. Sin conjunto guardado se llevan las cinco prendas de creacion; con uno guardado,
    # las del conjunto. Los objetos de otro genero que el personaje no se envian al inventario.
    saved = store.equipped(account)
    form=selected_form(store,account)
    owned_forms=owned_body_forms(store,account)
    valid_saved=saved and all((entry:=catalog.get(str(store.item_for_uid(uid,account)),{})).get('part')==part and entry.get('class')==form for uid,part in zip(saved,SLOT_PARTS))
    worn = set(saved) if valid_saved else {uid for uid, _ in entries}
    gender = character_gender(appearance)
    # El receptor 0x005e8260 (17) guarda el cuarto u32 (offset +0x12) como indice de clase/cuerpo 1..8,
    # no como cantidad; 0x00488a56->0x004889d8 y 0x0048f8ca rechazan equipar si no coincide con el cuerpo.
    records = [inventory_record(uid,item_sn,selected=int(uid in worn),quantity=item_form_id(item_sn,catalog))
               for uid,item_sn in entries if catalog.get(str(item_sn),{}).get('class') in owned_forms]
    shop=__import__('servidor.juego.shop', fromlist=['owned_items'])
    typed={uid:(expires,shop.period(duration,expires),quantity) for uid,_,expires,duration,quantity in shop.owned_items(store,1,account)}
    records += [inventory_record(uid,item_sn,typed.get(uid,(0,0,1))[0],selected=int(uid in worn),
                                 duration=typed.get(uid,(0,0,1))[1],quantity=item_form_id(item_sn,catalog))
                for uid,item_sn in bought if catalog.get(str(item_sn),{}).get('class') in owned_forms]
    records += [inventory_record(uid, sn, selected=int(uid in worn), quantity=item_form_id(sn, catalog))
                for uid, sn in body_starter_items(store, account)]
    if len(records)>255:raise ValueError('Inventario de ropa supera contador uint8; dividir antes de enviar')
    return bytes((len(records),)) + b"".join(records)


def character_info(store, requested_name, account=1):
    creation = store.get(account)
    if creation is None or requested_name.split(b"\0", 1)[0].upper() != creation[:20].split(b"\0", 1)[0].upper():
        return encode_msn_charinfo_not_found(requested_name, account)
    profile = store.profile(account)
    # Header level at 53 also gates the receiver's successful path; zero is
    # not-found. Offset 54 is XP, not an unused field.
    appearance = store.current_appearance(account)
    head, face, top, bottom, shoes = appearance
    whole, accessories = equipped_extra(store, account)
    accessories = tuple(accessories)[:255]
    extra_bytes = 4 * len(accessories)
    packet = bytearray(413 + extra_bytes)
    struct.pack_into("<BI20sHBI20sBBI100s", packet, 0, 0, account, creation[:20],
                     0, 0, 0, b"", 0, profile["level"], profile["experience"], b"")
    # Additional optional profile strings and social information remain empty.
    packet[158:178] = creation[:20]
    # Receiver builds the appearance in order: header52, A, C, B, D, E, F, G.
    # Slot0=head, slot1=face, slot2=top, slot3=bottom, slot4=shoes; G=whole set.
    # El primer uint32 es el indice de cuerpo (0x0058b9c2 lee [0xd5bf1c + i*4]): 1 chico, 2 chica...
    # Con el numero de cuenta, cualquier cuenta distinta de 1 cerraba el juego al abrir la ficha.
    gender, form = avatar_body(appearance)
    packet[52] = gender  # primer argumento de 0x407a1e (genero); con 0 a una chica le falta la cara
    struct.pack_into("<7I", packet, 338, form, face, head, top, bottom, shoes, whole)
    packet[366] = len(accessories)
    if accessories:
        struct.pack_into(f"<{len(accessories)}I", packet, 367, *accessories)
    packet[412 + extra_bytes] = 1  # appearance visible (model+0x95)
    return bytes(packet)
