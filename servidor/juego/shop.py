"""Compra tipada: pago, tipo, SN, duracion, cupon, UID de cupon.
Emisor 005e9730; receptor 005e996c. Cada tabla tiene su propio espacio de SN.
"""
from datetime import datetime
import json
from pathlib import Path
import struct
import time
from servidor.juego.shop_catalog import catalog, key

CS_ITEM_BUY, SC_ITEM_BUY = 104,105
REQUEST=struct.Struct('<BBIBBI')
RESPONSE=struct.Struct('<BBIIIBBQQH5BI5I')
ITEM_BUY_REQUEST_SIZE,ITEM_BUY_REPLY_SIZE=REQUEST.size,RESPONSE.size
OK,NOBUY,NOMONEY,NOCASH=1,2,4,5

def load_prices(path=None):
    return json.loads(Path(path).read_text(encoding='utf-8')) if path else catalog()

def parse_request(body):
    if len(body)!=REQUEST.size:raise ValueError('CS_ITEM_BUY debe medir 12 bytes')
    payment,kind,sn,duration,coupon,coupon_uid=REQUEST.unpack(body)
    return dict(payment=payment,item_type=kind,item_sn=sn,duration=duration,coupon=coupon,coupon_uid=coupon_uid)

def encode_reply(result,uid=0,item_sn=0,balances=(0,0,0,0,0),quantity=1,kind=1,duration=4,expires=0,purchased=0):
    expiry=datetime.fromtimestamp(expires) if expires else None
    date=(expiry.year,expiry.month,expiry.day,expiry.hour,expiry.minute,expiry.second) if expiry else (0,)*6
    return RESPONSE.pack(result,kind if result==OK else 0,uid,item_sn,0,0,duration if result==OK else 0,expires,purchased,*date,quantity if result==OK else 0,*balances)

def owned_items(store,kind,account=1,now=None):
    now=int(time.time() if now is None else now)
    return store.connection.execute('SELECT uid,item_sn,expires,duration,quantity FROM character_shop_items WHERE account=? AND item_type=? AND (expires=0 OR expires>?) ORDER BY uid',(account,kind,now)).fetchall()

def buy(store,prices,body,account=1,now=None):
    now=int(time.time() if now is None else now)
    try:request=parse_request(body)
    except ValueError:return encode_reply(NOBUY),dict(result='solicitud_invalida')
    def fail(reason,code=NOBUY):return encode_reply(code),dict(request,result=reason)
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
    field={2:'beat',3:'cash'}.get(request['payment'])
    if field is None or {'GMoney':'beat','Cash':'cash'}.get(entry['currency'])!=field:return fail('moneda_incompatible')
    price=entry['prices'][duration-1]
    if price<=0:return fail('precio_no_disponible')
    from servidor.juego.avatar_inventory import character_form, body_starter_items, owned_body_forms, BODY_ITEMS
    form=character_form(store.profile(account)['appearance'])
    if kind in (1,7,9) and entry.get('gender') in ('Male','Female') and (not form or not form.endswith('_'+entry['gender'])):
        return fail('cuerpo_o_genero_incompatible')
    if kind in (1,7,9) and entry['avatar_class'].startswith('Form_'):
        if form is None or entry['avatar_class']!=form:return fail('cuerpo_o_genero_incompatible')
    if kind==8 and entry['server_sn']!=sn:return fail('efecto_de_paquete_pendiente')
    if store.level(account)<entry.get('minimum_level',0):return fail('nivel_insuficiente')
    days={1:1,2:7,3:30,4:0}[duration]
    expires=now+days*86400 if days and entry['dates']!='NoneDateType' else 0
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
        uid=connection.execute('SELECT MAX(COALESCE(MAX(uid),2999999)+1,3000000) FROM character_shop_items').fetchone()[0]
        connection.execute('INSERT INTO character_shop_items VALUES (?,?,?,?,?,?,?,?,?,?)',(uid,account,kind,sn,duration,expires,now,price,field,1))
    profile=store.profile(account)
    balances=tuple(profile[k] for k in ('beat','cash','bonus_cash','points','hearts'))
    return encode_reply(OK,uid,sn,balances,kind=kind,duration=duration,expires=expires,purchased=now),dict(request,result='comprado',uid=uid,name=entry['name'],price=price,currency=field,avatar_class=entry['avatar_class'],expires=expires,balance=profile[field])

def explain(detail):return json.dumps(detail,ensure_ascii=False,sort_keys=True)

def append_log(path,detail):
    try:
        with Path(path).open('a',encoding='utf-8') as stream:stream.write(f'{datetime.now().isoformat()} {explain(detail)}\n')
    except OSError:pass
