"""Compra tipada: pago, tipo, SN, duracion, cupon, UID de cupon.
Emisor 005e9730; receptor 005e996c. Cada tabla tiene su propio espacio de SN.
"""
from datetime import datetime
import json
from pathlib import Path
import re
import struct
import time
from servidor.juego.shop_catalog import catalog, key

CS_ITEM_BUY, SC_ITEM_BUY = 104,105
REQUEST=struct.Struct('<BBIBBI')
RESPONSE=struct.Struct('<BBIIIBBQQH5BI5I')
ITEM_BUY_REQUEST_SIZE,ITEM_BUY_REPLY_SIZE=REQUEST.size,RESPONSE.size
OK,NOBUY,NOMONEY,NOCASH=1,2,4,5
SALE_FOR_COUPLE,WRONG_CONDITION=10,20
COUPLE_ITEM=11   # objetos de pareja (newcoupleiteminfotable)
DAYS={1:1,2:7,3:30,4:0}
# El byte de duracion que llega en la compra (104) es la opcion de la tienda (1 dia, 2 semana, 3 mes,
# 4 indefinido: CPurchaseDayType 0x005a63cc-0x005a65d6), pero en el objeto del inventario (105, 17,
# 18, 24, 2006 y regalos) es el tipo de periodo: 1 = sin caducidad y 2 = tiempo restante. El propio
# cliente, al renovar una prenda (0x00466c8d), pone 1 si la opcion es 4 y 2 si no, y suma 1/7/30 dias.
# Ropa, accesorios y conjuntos: 0/1 = "Ilimitado" y lo demas, tiempo restante (0x005aa75e). Generales
# (0x004ccceb): 0 = "Periodo indefinido", 1 = "%d vez(s)", 2 = tiempo restante. Con 3 la ropa se veia
# bien pero el juego no dejaba ponersela.
PERIOD_NONE,PERIOD_INFINITE,PERIOD_TIME=0,1,2

def period(duration,expires):
    """Tipo de periodo para el cliente a partir de la opcion comprada y su caducidad."""
    return PERIOD_NONE if not duration else PERIOD_TIME if expires else PERIOD_INFINITE

def buy_durations(dates):
    """Duraciones que ofrece la tienda segun strBuyDate: ALL o letras A..D = dia, semana, mes, permanente."""
    if dates=='ALL':return {1,2,3,4}
    return {'ABCD'.index(part)+1 for part in dates.split('|') if part in ('A','B','C','D')}

def load_prices(path=None):
    return json.loads(Path(path).read_text(encoding='utf-8')) if path else catalog()

def parse_request(body):
    if len(body)!=REQUEST.size:raise ValueError('CS_ITEM_BUY debe medir 12 bytes')
    payment,kind,sn,duration,coupon,coupon_uid=REQUEST.unpack(body)
    return dict(payment=payment,item_type=kind,item_sn=sn,duration=duration,coupon=coupon,coupon_uid=coupon_uid)

def encode_reply(result,uid=0,item_sn=0,balances=(0,0,0,0,0),quantity=1,kind=1,duration=4,expires=0,purchased=0,table_sn=0,state=0,date_expires=None):
    # table_sn (tercer u32): con objetos de pareja (tipo 11) el cliente lo busca en su tabla al
    # terminar (0x0046a623) y con un SN que no existe se cierra; en los demas tipos va 0.
    real_expires = expires if date_expires is None else date_expires
    expiry=datetime.fromtimestamp(real_expires) if real_expires else None
    date=(expiry.year,expiry.month,expiry.day,expiry.hour,expiry.minute,expiry.second) if expiry else (0,)*6
    # state: byte de estado del objeto (el jardin, tipo 0x11, usa 2 = guardado).
    return RESPONSE.pack(result,kind if result==OK else 0,uid,item_sn,table_sn,state if result==OK else 0,duration if result==OK else 0,expires,purchased,*date,quantity if result==OK else 0,*balances)

def owned_items(store,kind,account=1,now=None):
    now=int(time.time() if now is None else now)
    return store.connection.execute('SELECT uid,item_sn,expires,duration,quantity FROM character_shop_items WHERE account=? AND item_type=? AND (expires=0 OR expires>?) ORDER BY uid',(account,kind,now)).fetchall()


def consolidate_general_stacks(store, account=1):
    """Une filas repetidas de objetos generales apilables (sin caducidad) en un solo UID."""
    from servidor.juego.avatar_inventory import BODY_ITEMS
    cat = catalog()
    body_sns = set(BODY_ITEMS.values())
    rows = store.connection.execute(
        'SELECT uid, item_sn, quantity FROM character_shop_items '
        'WHERE account=? AND item_type=8 AND expires=0 ORDER BY uid',
        (account,),
    ).fetchall()
    grouped = {}
    for uid, sn, qty in rows:
        if sn in body_sns or cat.get(key(8, sn), {}).get('dates', 'NoneDateType') != 'NoneDateType':
            continue
        grouped.setdefault(sn, []).append((uid, qty))
    duplicates = [group for group in grouped.values() if len(group) > 1]
    if not duplicates:
        return
    with store.connection:
        for group in duplicates:
            keep_uid = group[0][0]
            total = min(65535, sum(qty for _, qty in group))
            drop_uids = tuple(uid for uid, _ in group[1:])
            store.connection.execute('UPDATE character_shop_items SET quantity=? WHERE uid=? AND account=?', (total, keep_uid, account))
            placeholders = ','.join('?' * len(drop_uids))
            store.connection.execute(f'DELETE FROM character_shop_items WHERE account=? AND uid IN ({placeholders})', (account, *drop_uids))

# Objetos generales "Corazon xN": van al inventario y suman al usarlos (184, 0x0046f4ed). El cliente
# no tiene la cantidad en ninguna tabla; sale del nombre del objeto.
HEART_PACKS = {34: 10, 35: 50, 36: 100, 68: 62, 69: 130, 130: 1000}
TITLE_ITEMS = {16: "reset_titles", 17: "set_keep_title", 19: "pop_title"}
CS_REQ_USEITEM, SC_SEND_USEITEM, CS_ITEM_DELETE, SC_ITEM_DELETE, SC_SEND_INVENTORY_EVENT = 184, 185, 127, 128, 24


def _consume_general_row(connection, account, uid, quantity):
    """Gasta una unidad de un objeto general. Va dentro de la transaccion de quien llama."""
    if quantity > 1:
        connection.execute('UPDATE character_shop_items SET quantity=quantity-1 WHERE uid=? AND account=?', (uid, account))
    else:
        connection.execute('DELETE FROM character_shop_items WHERE uid=? AND account=?', (uid, account))


def _consumed_packets(store, account, uid, quantity):
    """Paquetes que actualizan el cliente tras gastar una unidad; quantity es la que habia antes.
    Fuera de la transaccion: event_inventory confirma la suya y daria por gastado el objeto antes de tiempo."""
    if quantity > 1:
        from servidor.juego.avatar_inventory import event_inventory
        # El 24 recarga la cantidad en [0xd5d968], pero no dispara refresco de UI; 128 sub (1, 0)
        # salta al refresco de inventario ([0xd5983c]+0xe8 y +0x94 en 0x0046ab7e) sin borrar nada.
        return [(SC_SEND_INVENTORY_EVENT, event_inventory(store, account)),
                (SC_ITEM_DELETE, b'\x01\x00')]
    return [(SC_ITEM_DELETE, struct.pack('<BBBI', 1, 1, 8, uid))]


def use_item(store, body, account=1, now=None, mail=None, rng=None):
    """184 <I sn>: gasta el objeto mas antiguo de ese SN. Devuelve (paquetes, detalle)."""
    now = int(time.time() if now is None else now)
    if len(body) != 4:
        return [], dict(result='solicitud_invalida')
    sn = struct.unpack('<I', body)[0]
    from servidor.juego import random_boxes
    hearts = HEART_PACKS.get(sn)
    title_action = TITLE_ITEMS.get(sn)
    xmas = random_boxes.is_xmas_box(sn)
    package = random_boxes.is_package_box(sn)
    attend_box = random_boxes.is_attend_box(sn)
    shop_box = random_boxes.is_shop_box(sn)
    is_randbox = xmas or package or attend_box or shop_box
    failed = [(SC_SEND_USEITEM, struct.pack('<IB', sn, 0))]
    if hearts is None and title_action is None and not is_randbox:
        return failed, dict(item_sn=sn, result='uso_pendiente')
    if title_action is not None:
        titles, keep = store.titles(account)
        useless = keep == 1 if title_action == "set_keep_title" else not any(titles)
        if useless:
            return failed, dict(item_sn=sn, action=title_action, result='sin_efecto')
    connection = store.connection
    rewards = None
    with connection:
        row = connection.execute('SELECT uid, quantity FROM character_shop_items WHERE account=? AND item_type=8 AND item_sn=? AND (expires=0 OR expires>?) ORDER BY uid LIMIT 1',
                                 (account, sn, now)).fetchone()
        if row is None:
            return failed, dict(item_sn=sn, result='sin_objeto')
        uid, quantity = row
        # El sorteo va antes de gastar la caja: si no hay premio posible, la caja se conserva.
        if package:
            rewards = random_boxes.package_rewards(sn)
        elif attend_box:
            from servidor.juego.avatar_inventory import selected_form
            rewards = [random_boxes.roll_attend_box(sn, form=selected_form(store, account), rng=rng)]
        elif shop_box:
            from servidor.juego.avatar_inventory import selected_form
            cat = mail.prices if (mail is not None and mail.prices is not None) else catalog()
            form = selected_form(store, account)
            if not random_boxes.has_rewards(sn, cat, form):
                return failed, dict(item_sn=sn, uid=uid, form=form, result='sin_premios_para_el_cuerpo')
            rewards = [random_boxes.roll_shop_box(sn, cat=cat, form=form, rng=rng)]
        elif xmas:
            rewards = [random_boxes.roll_xmas_box(sn, rng=rng)]
        _consume_general_row(connection, account, uid, quantity)
        if hearts is not None:
            connection.execute('INSERT OR IGNORE INTO character_settings(account) VALUES (?)', (account,))
            connection.execute('UPDATE character_settings SET hearts=MIN(2147483647,hearts+?) WHERE account=?', (hearts, account))
        elif title_action is not None:
            # Dentro de la misma transaccion: si falla, el objeto no se pierde.
            getattr(store, title_action)(account=account)
    consume_packets = _consumed_packets(store, account, uid, quantity)
    if is_randbox and rewards:
        if package:
            mail_title, mail_text = random_boxes.PACKAGE_MAIL_TITLE, random_boxes.PACKAGE_MAIL_TEXT
        elif attend_box:
            mail_title, mail_text = random_boxes.ATTEND_MAIL_TITLE, random_boxes.ATTEND_MAIL_TEXT
        elif shop_box:
            mail_title = random_boxes.STARBOX_MAIL_TITLES.get(sn, random_boxes.SHOP_BOX_MAIL_TITLE)
            mail_text = random_boxes.SHOP_BOX_MAIL_TEXT
        else:
            mail_title, mail_text = random_boxes.MAIL_TITLE, random_boxes.MAIL_TEXT
        reward_blob = b''.join(struct.pack('<BIB', rk, rsn, rdur) for rk, rsn, rdur in rewards)
        packets = [(SC_SEND_USEITEM, struct.pack('<IBB', sn, 1, len(rewards)) + reward_blob), *consume_packets]
        if mail is not None:
            for reward_kind, reward_sn, reward_duration in rewards:
                mail_packet = mail.system_mail(account, mail_title, mail_text,
                                               reward_kind, reward_sn, reward_duration)
                if mail_packet is not None:
                    packets.append(mail_packet)
        reward_dicts = [dict(kind=rk, sn=rsn, duration=rdur) for rk, rsn, rdur in rewards]
        return packets, dict(item_sn=sn, uid=uid, remaining=max(0, quantity - 1),
                             reward=reward_dicts[0], rewards=reward_dicts, result='usado')
    if title_action is not None:
        return ([(SC_SEND_USEITEM, struct.pack('<IB', sn, 1)), *consume_packets],
                dict(item_sn=sn, uid=uid, action=title_action, result='usado'))
    return ([(SC_SEND_USEITEM, struct.pack('<IB', sn, 1)), *consume_packets,
             (136, store.economic(account))], dict(item_sn=sn, uid=uid, hearts=hearts, result='usado'))

def check(store,prices,request,account=1):
    """Comprobaciones de compra (tambien para regalar: account es quien recibe). Devuelve
    (entrada, moneda, precio) o (None, motivo, codigo)."""
    def fail(reason,code=NOBUY):return None,reason,code
    if store.get(account) is None:return fail('sin_personaje')
    kind,sn,duration=(request[k] for k in ('item_type','item_sn','duration'))
    entry=prices.get(key(kind,sn))
    if kind not in (1,7,8,9) or not entry:return fail('tipo_o_item_desconocido')
    if not entry['sell'] or entry['condition']=='SoldOut':return fail('no_en_venta')
    if request['coupon'] or request['coupon_uid']:return fail('cupon_pendiente')
    if duration not in (1,2,3,4):return fail('duracion_invalida')
    # Sin fecha, las opciones 2-4 darian el mismo objeto a mayor precio (la cantidad real que
    # representan no se conoce): solo se vende la primera.
    if entry['dates']=='NoneDateType' and duration!=1:return fail('duracion_invalida')
    # Solo las opciones que la tienda ofrece (strBuyDate): 'D' es solo indefinido y 'A|B|C' no lo tiene.
    if entry['dates']!='NoneDateType' and duration not in buy_durations(entry['dates']):return fail('duracion_invalida')
    if request['payment'] == 5:
        star_prices = entry.get('star_prices') or ()
        if entry.get('heart') != 'Star' or len(star_prices) < duration:
            return fail('moneda_incompatible')
        field, price = 'points', star_prices[duration - 1]
    else:
        field = {2: 'beat', 3: 'cash'}.get(request['payment'])
        if field is None or {'GMoney': 'beat', 'Cash': 'cash'}.get(entry['currency']) != field:
            return fail('moneda_incompatible')
        price = entry['prices'][duration - 1]
    if price <= 0:
        return fail('precio_no_disponible')
    from servidor.juego.avatar_inventory import character_form
    form=character_form(store.profile(account)['appearance'])
    if kind in (1,7,9) and entry.get('gender') in ('Male','Female') and (not form or not form.endswith('_'+entry['gender'])):
        return fail('cuerpo_o_genero_incompatible')
    if kind in (1,7,9) and entry['avatar_class'].startswith('Form_'):
        if form is None or entry['avatar_class']!=form:return fail('cuerpo_o_genero_incompatible')
    from servidor.juego import random_boxes
    if kind==8 and entry['server_sn']!=sn and sn not in HEART_PACKS and sn not in random_boxes.PACK_ITEMS:return fail('efecto_de_paquete_pendiente')
    if kind==8 and random_boxes.is_shop_box(sn):
        # Hay cajas sin ropa para algunos cuerpos: no se cobran si ninguno de los del personaje puede usarlas.
        from servidor.juego.avatar_inventory import owned_body_forms
        if not any(random_boxes.has_rewards(sn,prices,owned) for owned in owned_body_forms(store,account) or (None,)):
            return fail('cuerpo_o_genero_incompatible')
    if store.level(account)<entry.get('minimum_level',0):return fail('nivel_insuficiente')
    return entry,field,price

def expiry(entry,duration,now):
    days={1:1,2:7,3:30,4:0}[duration]
    return now+days*86400 if days and entry['dates']!='NoneDateType' else 0

def new_uid(connection):
    return connection.execute('SELECT MAX(COALESCE(MAX(uid),2999999)+1,3000000) FROM character_shop_items').fetchone()[0]

def buy(store,prices,body,account=1,now=None):
    now=int(time.time() if now is None else now)
    try:request=parse_request(body)
    except ValueError:return encode_reply(NOBUY),dict(result='solicitud_invalida')
    def fail(reason,code=NOBUY):return encode_reply(code),dict(request,result=reason)
    entry,field,price=check(store,prices,request,account)
    if entry is None:return fail(field,price)
    kind,sn,duration=(request[k] for k in ('item_type','item_sn','duration'))
    from servidor.juego.avatar_inventory import body_starter_items, owned_body_forms, BODY_ITEMS
    from servidor.juego import random_boxes
    granted_sn, granted_qty = random_boxes.resolve_pack(kind, sn, entry, HEART_PACKS)
    granted_entry = prices.get(key(kind, granted_sn), entry)
    expires=expiry(granted_entry,duration,now)
    connection=store.connection
    stackable = kind == 8 and expires == 0 and granted_entry['dates'] == 'NoneDateType'
    with connection:
        existing = connection.execute(
            'SELECT uid, quantity FROM character_shop_items '
            'WHERE account=? AND item_type=8 AND item_sn=? AND expires=0 ORDER BY uid LIMIT 1',
            (account, granted_sn),
        ).fetchone() if stackable else None
        clothing_count = len(store.purchases(account)) + 5 + len(body_starter_items(store, account))
        count=clothing_count if kind==1 else len(owned_items(store,kind,account,now))
        if kind==8 and entry["avatar_class"] in BODY_ITEMS and entry["avatar_class"] not in owned_body_forms(store, account) and clothing_count+5>250:
            return fail("inventario_lleno",3)
        if existing is None and count>=250:return fail('inventario_lleno',3)
        limit=granted_entry.get('max_quantity',0) or entry.get('max_quantity',0)
        owned_qty=connection.execute('SELECT COALESCE(SUM(quantity),0) FROM character_shop_items WHERE account=? AND item_type=? AND item_sn=? AND (expires=0 OR expires>?)',(account,kind,granted_sn,now)).fetchone()[0]
        if limit>0 and owned_qty+granted_qty>limit:return fail('limite_del_objeto')
        connection.execute('INSERT OR IGNORE INTO character_settings(account) VALUES (?)',(account,))
        changed=connection.execute(f'UPDATE character_settings SET {field}={field}-? WHERE account=? AND {field}>=?',(price,account,price)).rowcount
        if not changed:return fail('saldo_insuficiente',NOCASH if field=='cash' else NOMONEY)
        if existing is not None:
            uid, prev_qty = existing
            total_qty = min(65535, prev_qty + granted_qty)
            connection.execute('UPDATE character_shop_items SET quantity=?, purchased=? WHERE uid=? AND account=?', (total_qty, now, uid, account))
        else:
            uid=new_uid(connection)
            total_qty = granted_qty
            connection.execute('INSERT INTO character_shop_items VALUES (?,?,?,?,?,?,?,?,?,?)',(uid,account,kind,granted_sn,duration,expires,now,price,field,granted_qty))
    profile=store.profile(account)
    balances=tuple(profile[k] for k in ('beat','cash','bonus_cash','hearts','points'))
    key64 = uid if kind == 8 else expires
    return encode_reply(OK,uid,granted_sn,balances,quantity=total_qty,kind=kind,duration=period(duration,expires),expires=key64,date_expires=expires,purchased=0 if kind==7 else now,table_sn=sn if granted_sn!=sn else 0),dict(request,granted_sn=granted_sn,quantity=total_qty,result='comprado',uid=uid,name=entry['name'],price=price,currency=field,avatar_class=entry['avatar_class'],expires=expires,balance=profile[field])

CS_ITEM_SELL, SC_ITEM_SELL = 198, 199

def sell_price(entry):
    """Lo que muestra el dialogo de venta (texto 332, 0x00487bbe): sobre el precio permanente de la tabla,
    un cuarto si es en Beat y x8 si es en Cash."""
    price=entry['prices'][3]
    return price//4 if entry['currency']=='GMoney' else price*8 if entry['currency']=='Cash' else price

def equipped_uids(store,kind,account):
    if kind==1:return set(store.equipped(account) or [])
    row=store.connection.execute('SELECT body_uid,fullset_uid,accessories FROM character_equipment_extra WHERE account=?',(account,)).fetchone()
    if not row:return set()
    if kind==8:return {row[0]} if row[0] else set()
    return {row[1]} if kind==9 else set(struct.unpack(f'<{len(row[2])//4}I',row[2]))

def _protected_item_reason(store,kind,uid,account):
    """Indica si un objeto no puede venderse ni borrarse (puesto o anillo de pareja)."""
    if uid in equipped_uids(store,kind,account):return 'puesto'
    rings=store.connection.execute("SELECT 1 FROM sqlite_master WHERE name='ring_couples'").fetchone()
    if rings and store.connection.execute('SELECT 1 FROM ring_couples WHERE a_uid=? OR b_uid=?',(uid,uid)).fetchone():
        return 'anillo_de_pareja'
    return None

def delete_item(store,body,account=1):
    """127 <u8 tipo, u32 uid>: elimina permanentemente un objeto del inventario del personaje."""
    if len(body)!=5:
        return [],dict(result='solicitud_invalida')
    kind,uid=struct.unpack('<BI',body)
    if kind not in (1,7,8,9):
        return [],dict(item_type=kind,uid=uid,result='tipo_no_borrable')
    if store.get(account) is None:
        return [],dict(item_type=kind,uid=uid,result='sin_personaje')
    protected=_protected_item_reason(store,kind,uid,account)
    if protected is not None:
        return [],dict(item_type=kind,uid=uid,result=protected)
    connection=store.connection
    with connection:
        row=connection.execute('SELECT item_sn FROM character_shop_items WHERE uid=? AND account=? AND item_type=?',(uid,account,kind)).fetchone()
        if row is not None:
            item_sn=row[0]
            connection.execute('DELETE FROM character_shop_items WHERE uid=? AND account=? AND item_type=?',(uid,account,kind))
        elif kind==1 and uid>store.PURCHASE_UID_BASE:
            legacy_uid=uid-store.PURCHASE_UID_BASE
            legacy=connection.execute('SELECT item_sn FROM character_purchases WHERE uid=? AND account=?',(legacy_uid,account)).fetchone()
            if legacy is None:
                return [],dict(item_type=kind,uid=uid,result='sin_objeto')
            item_sn=legacy[0]
            connection.execute('DELETE FROM character_purchases WHERE uid=? AND account=?',(legacy_uid,account))
        else:
            return [],dict(item_type=kind,uid=uid,result='sin_objeto')
    return [(SC_ITEM_DELETE,struct.pack('<BBBI',1,1,kind,uid))],dict(item_type=kind,uid=uid,item_sn=item_sn,result='eliminado')

def sell(store,prices,body,account=1,now=None):
    """198 <u8 tipo, u32 uid> (ropa 1, accesorio 7, conjunto 9) -> 199 <u8 resultado, u8 tipo, u32 uid, u32 Beat>.
    Siempre se responde: el 199 suelta el candado de venta del cliente (0x0046c635) y con resultado 1 el
    cliente borra el objeto y pone el Beat el solo."""
    now=int(time.time() if now is None else now)
    kind,uid=struct.unpack('<BI',body)
    beat=lambda:store.profile(account)['beat'] if store.get(account) is not None else 0
    refused=lambda reason:((SC_ITEM_SELL,struct.pack('<BBII',0,kind,uid,beat())),dict(item_type=kind,uid=uid,result=reason))
    if kind not in (1,7,9):return refused('tipo_no_vendible')
    row=store.connection.execute('SELECT item_sn FROM character_shop_items WHERE uid=? AND account=? AND item_type=? AND (expires=0 OR expires>?)',(uid,account,kind,now)).fetchone()
    if row is None:return refused('sin_objeto')
    protected=_protected_item_reason(store,kind,uid,account)
    if protected is not None:return refused(protected)
    entry=prices.get(key(kind,row[0]))
    if not entry:return refused('fuera_del_catalogo')
    refund=sell_price(entry)
    with store.connection:
        store.connection.execute('DELETE FROM character_shop_items WHERE uid=? AND account=?',(uid,account))
        store.connection.execute('INSERT OR IGNORE INTO character_settings(account) VALUES (?)',(account,))
        store.connection.execute('UPDATE character_settings SET beat=MIN(2147483647,beat+?) WHERE account=?',(refund,account))
    return (SC_ITEM_SELL,struct.pack('<BBII',1,kind,uid,beat())),dict(item_type=kind,uid=uid,item_sn=row[0],refund=refund,result='vendido')

def explain(detail):return json.dumps(detail,ensure_ascii=False,sort_keys=True)

def append_log(path,detail):
    try:
        with Path(path).open('a',encoding='utf-8') as stream:stream.write(f'{datetime.now().isoformat()} {explain(detail)}\n')
    except OSError:pass
