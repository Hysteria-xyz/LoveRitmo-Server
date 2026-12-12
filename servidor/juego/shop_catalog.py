"""Catalogo por (tipo, SN), generado de las tablas del mismo cliente."""
if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[2]))
import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
from servidor.comun.sylk import rows

BASE = Path(__file__).resolve().parents[2]
# 11: objetos de pareja (pose, fondo, skin y joya), pestana General > Pareja de la tienda (0x005dbf97).
TABLES = {1: 'itemtable', 7: 'itemtable_acc', 8: 'generalitemtable', 9: 'itemtable_set', 11: 'newcoupleiteminfotable'}
# Sube cuando cambia como se genera el catalogo: el lanzador lo rehace solo (2: el lector SYLK
# respeta la posicion de los registros F y ya no pierde filas, como el objeto 124 "Solicitar pareja";
# 3: objetos de pareja; 4: precios en Stars (starpointpricetable).
VERSION = 4
VERSION_FILE = BASE/'data/shop-items.version'


@lru_cache(maxsize=1)
def catalog():
    path = BASE/'data/shop-items.json'
    if not path.is_file():
        return {}   # sin el juego (GitHub, pruebas): tienda vacia; el lanzador la genera al preparar
    return json.loads(path.read_text(encoding='utf-8'))


def key(kind, sn):
    return f'{kind}:{sn}'


def current():
    try:
        return int(VERSION_FILE.read_text(encoding='ascii').strip()) == VERSION
    except (OSError, ValueError):
        return False


def _star_prices(game, decode_table):
    path = game/'MediaPath/PARAM/starpointpricetable.slk.spak'
    if not path.is_file():
        return {}
    table = rows(decode_table(path, game/'LoveRitmo.exe'))
    prices = {}
    for row in table[1:]:
        item = {label: row.get(column, '') for column, label in table[0].items()}
        if not item.get('Itemtype', '').isdecimal() or not item.get('Itemindex', '').isdecimal():
            continue
        cols = ('starprice_day', 'starprice_week', 'starprice_month', 'starPrice_indefinite')
        prices[(int(item['Itemtype']), int(item['Itemindex']))] = [int(item.get(c, '0') or '0') for c in cols]
    return prices


def build(game):
    from servidor.comun.dump_room_themes import decode_table
    target = BASE/'evidence/shop-audit-20261028'
    target.mkdir(parents=True, exist_ok=True)
    result, avatar = {}, {}
    provenance = {}
    stars = _star_prices(game, decode_table)
    for kind, name in TABLES.items():
        source = game/'MediaPath/PARAM'/f'{name}.slk.spak'
        text = decode_table(source, game/'LoveRitmo.exe')
        (target/f'{name}.slk').write_text(text, encoding='utf-8')
        provenance[name] = hashlib.sha256(source.read_bytes()).hexdigest()
        table = rows(text)
        for row in table[1:]:
            item = {label: row.get(column, '') for column, label in table[0].items()}
            if not item.get('iItemSN', '').isdecimal():
                continue
            sn = int(item['iItemSN'])
            columns = ('iPrice','iPrice_Week','iPrice_Month','iPrice_infinite') if kind in (8, 11) else ('iPrice_Day','iPrice_Week','iPrice_Month','iPrice_Indefinite')
            record = dict(kind=kind, sn=sn, name=item.get('strItemName',''),
                          gender=item.get('eGender',''), avatar_class=item.get('byClass',''),
                          part=item.get('ePart',''), file=item.get('strFileName',''),
                          sell=item.get('bSellEnable') == 'Yes', condition=item.get('byCondition',''),
                          currency=item.get('byPriceType',''), dates=item.get('strBuyDate',''),
                          prices=[int(item.get(c,'0') or '0') for c in columns],
                          fixed=int(item.get('iFixedPrice','0') or '0'),
                          server_sn=int(item.get('ServerSendSN','0') or '0') or sn,
                          max_quantity=int(item.get('limit_total_quantity','0') or '0'),
                          single_quantity=int(item.get('limit_single_quantity','0') or '0') or 1,
                          minimum_level=int(item.get('limit_level','0') or '0'))
            if kind == 11:
                record.update(couple_type=item.get('CoupleItemType',''), wedding=item.get('Wedding') == '1')
            elif kind == 8:
                record['heart'] = item.get('Heart', 'No')
            if (kind, sn) in stars:
                record['star_prices'] = stars[(kind, sn)]
            # Numeric eGender in GeneralItemTable is a different enum. Use the
            # explicit body class for wearable geometry, never infer from SN.
            if record['avatar_class'].endswith(('_Male','_Female')):
                record['gender'] = record['avatar_class'].rsplit('_',1)[1]
            if kind == 1:
                avatar[str(sn)] = dict(part=record['part'], **{'class':record['avatar_class']}, gender=record['gender'])
            result[key(kind,sn)] = record
    (BASE/'data/shop-items.json').write_text(json.dumps(result,ensure_ascii=True,separators=(',',':')),encoding='utf-8')
    (BASE/'data/avatar-items.json').write_text(json.dumps(avatar,ensure_ascii=True,separators=(',',':')),encoding='utf-8')
    VERSION_FILE.write_text(str(VERSION), encoding='ascii')
    report = {'client_sha256':hashlib.sha256((game/'LoveRitmo.exe').read_bytes()).hexdigest(),
              'tables_sha256':provenance,'counts':dict(Counter(str(v['kind']) for v in result.values())),
              'missing_names':[k for k,v in result.items() if not v['name'].strip()],
              'missing_files':[k for k,v in result.items() if not v['file'].strip()],
              'unpriced_sellable':[k for k,v in result.items() if v['sell'] and not any(v['prices'])],
              'special_mapped_effects':[k for k,v in result.items() if v['kind']==8 and v['server_sn']!=v['sn']],
              'other_systems_pending':['coupon discounts','random boxes and prize tables','item use and consumption',
                                       'gifting','premium/couple/garden/family shop currencies','dressing room protocol'],
              'runtime_verified':False}
    (target/'catalog-audit.json').write_text(json.dumps(report,indent=2,ensure_ascii=True),encoding='utf-8')
    return report


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('game',type=Path)
    print(json.dumps(build(parser.parse_args().game)))
