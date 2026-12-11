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

def encode_reply(result,uid=0,item_sn=0,balances=(0,0,0,0,0),quantity=1,kind=1,duration=4,expires=0,purchased=0,table_sn=0,state=0):
    # table_sn (tercer u32): con objetos de pareja (tipo 11) el cliente lo busca en su tabla al
    # terminar (0x0046a623) y con un SN que no existe se cierra; en los demas tipos va 0.
    expiry=datetime.fromtimestamp(expires) if expires else None
    date=(expiry.year,expiry.month,expiry.day,expiry.hour,expiry.minute,expiry.second) if expiry else (0,)*6
    # state: byte de estado del objeto (el jardin, tipo 0x11, usa 2 = guardado).
    return RESPONSE.pack(result,kind if result==OK else 0,uid,item_sn,table_sn,state if result==OK else 0,duration if result==OK else 0,expires,purchased,*date,quantity if result==OK else 0,*balances)

def owned_items(store,kind,account=1,now=None):
    now=int(time.time() if now is None else now)
    return store.connection.execute('SELECT uid,item_sn,expires,duration,quantity FROM character_shop_items WHERE account=? AND item_type=? AND (expires=0 OR expires>?) ORDER BY uid',(account,kind,now)).fetchall()

# Objetos generales "Corazon xN": van al inventario y suman al usarlos (184, 0x0046f4ed). El cliente
# no tiene la cantidad en ninguna tabla; sale del nombre del objeto.
HEART_PACKS = {34: 10, 35: 50, 36: 100, 68: 62, 69: 130, 130: 1000}
TITLE_ITEMS = {16: "reset_titles", 17: "set_keep_title", 19: "pop_title"}
CS_REQ_USEITEM, SC_SEND_USEITEM, SC_ITEM_DELETE = 184, 185, 128


def use_item(store, body, account=1, now=None):
    """184 <I sn>: gasta el objeto mas antiguo de ese SN. Devuelve (paquetes, detalle)."""
    now = int(time.time() if now is None else now)
    if len(body) != 4:
        return [], dict(result='solicitud_invalida')
    sn = struct.unpack('<I', body)[0]
    hearts = HEART_PACKS.get(sn)
    title_action = TITLE_ITEMS.get(sn)
    failed = [(SC_SEND_USEITEM, struct.pack('<IB', sn, 0))]
    if hearts is None and title_action is None:
        return failed, dict(item_sn=sn, result='uso_pendiente')
    if title_action is not None:
        titles, keep = store.titles(account)
        useless = keep == 1 if title_action == "set_keep_title" else not any(titles)
        if useless:
            return failed, dict(item_sn=sn, action=title_action, result='sin_efecto')
    connection = store.connection
    with connection:
        row = connection.execute('SELECT uid FROM character_shop_items WHERE account=? AND item_type=8 AND item_sn=? AND (expires=0 OR expires>?) ORDER BY uid LIMIT 1',
                                 (account, sn, now)).fetchone()
        if row is None:
            return failed, dict(item_sn=sn, result='sin_objeto')
        connection.execute('DELETE FROM character_shop_items WHERE uid=? AND account=?', (row[0], account))
        if hearts is not None:
            connection.execute('INSERT OR IGNORE INTO character_settings(account) VALUES (?)', (account,))
            connection.execute('UPDATE character_settings SET hearts=MIN(2147483647,hearts+?) WHERE account=?', (hearts, account))
        else:
            # Dentro de la misma transaccion: si falla, el objeto no se pierde.
            getattr(store, title_action)(account=account)
    if title_action is not None:
        return ([(SC_SEND_USEITEM, struct.pack('<IB', sn, 1)), (SC_ITEM_DELETE, struct.pack('<BBBI', 1, 1, 8, row[0]))],
                dict(item_sn=sn, uid=row[0], action=title_action, result='usado'))
    return ([(SC_SEND_USEITEM, struct.pack('<IB', sn, 1)), (SC_ITEM_DELETE, struct.pack('<BBBI', 1, 1, 8, row[0])),
             (136, store.economic(account))], dict(item_sn=sn, uid=row[0], hearts=hearts, result='usado'))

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
    field={2:'beat',3:'cash'}.get(request['payment'])
    if field is None or {'GMoney':'beat','Cash':'cash'}.get(entry['currency'])!=field:return fail('moneda_incompatible')
    price=entry['prices'][duration-1]
    if price<=0:return fail('precio_no_disponible')
    from servidor.juego.avatar_inventory import character_form
    form=character_form(store.profile(account)['appearance'])
    if kind in (1,7,9) and entry.get('gender') in ('Male','Female') and (not form or not form.endswith('_'+entry['gender'])):
        return fail('cuerpo_o_genero_incompatible')
    if kind in (1,7,9) and entry['avatar_class'].startswith('Form_'):
        if form is None or entry['avatar_class']!=form:return fail('cuerpo_o_genero_incompatible')
    if kind==8 and entry['server_sn']!=sn and sn not in HEART_PACKS:return fail('efecto_de_paquete_pendiente')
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
    expires=expiry(entry,duration,now)
    connection=store.connection
    with connection:
        clothing_count = len(store.purchases(account)) + 5 + len(body_starter_items(store, account))
        count=clothing_count if kind==1 else len(owned_items(store,kind,account,now))
        if kind==8 and entry["avatar_class"] in BODY_ITEMS and entry["avatar_class"] not in owned_body_forms(store, account) and clothing_count+5>250:
            return fail("inventario_lleno",3)
        if count>=250:return fail('inventario_lleno',3)
        limit=entry.get('max_quantity',0)
        if limit>0 and connection.execute('SELECT COUNT(*) FROM character_shop_items WHERE account=? AND item_type=? AND item_sn=? AND (expires=0 OR expires>?)',(account,kind,sn,now)).fetchone()[0]>=limit:return fail('limite_del_objeto')
        connection.execute('INSERT OR IGNORE INTO character_settings(account) VALUES (?)',(account,))
        changed=connection.execute(f'UPDATE character_settings SET {field}={field}-? WHERE account=? AND {field}>=?',(price,account,price)).rowcount
        if not changed:return fail('saldo_insuficiente',NOCASH if field=='cash' else NOMONEY)
        uid=new_uid(connection)
        connection.execute('INSERT INTO character_shop_items VALUES (?,?,?,?,?,?,?,?,?,?)',(uid,account,kind,sn,duration,expires,now,price,field,1))
    profile=store.profile(account)
    balances=tuple(profile[k] for k in ('beat','cash','bonus_cash','hearts','points'))
    return encode_reply(OK,uid,sn,balances,kind=kind,duration=period(duration,expires),expires=expires,purchased=now),dict(request,result='comprado',uid=uid,name=entry['name'],price=price,currency=field,avatar_class=entry['avatar_class'],expires=expires,balance=profile[field])

CS_ITEM_SELL, SC_ITEM_SELL = 198, 199

def sell_price(entry):
    """Lo que muestra el dialogo de venta (texto 332, 0x00487bbe): sobre el precio permanente de la tabla,
    un cuarto si es en Beat y x8 si es en Cash."""
    price=entry['prices'][3]
    return price//4 if entry['currency']=='GMoney' else price*8 if entry['currency']=='Cash' else price

def equipped_uids(store,kind,account):
    if kind==1:return set(store.equipped(account) or [])
    row=store.connection.execute('SELECT fullset_uid,accessories FROM character_equipment_extra WHERE account=?',(account,)).fetchone()
    if not row:return set()
    return {row[0]} if kind==9 else set(struct.unpack(f'<{len(row[1])//4}I',row[1]))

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
    if uid in equipped_uids(store,kind,account):return refused('puesto')
    rings=store.connection.execute("SELECT 1 FROM sqlite_master WHERE name='ring_couples'").fetchone()
    if rings and store.connection.execute('SELECT 1 FROM ring_couples WHERE a_uid=? OR b_uid=?',(uid,uid)).fetchone():
        return refused('anillo_de_pareja')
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
