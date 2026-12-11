"""Build a new music overlay; source game and existing client remain untouched."""
if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
from pathlib import Path
from servidor.juego.musicdata import (Blowfish, header_packets, ogg_pages, page_body,
                       rebuild_ogg, table_xor)
from cliente.check_sound_hashes import client_md5, read_slk
from servidor.comun.resources import qpack_entries

HERE = Path(__file__).resolve().parents[1]


def directory_link(destination, source):
    # Only creates links in a newly-created overlay; never removes source paths.
    ps = "New-Item -ItemType Junction -Path '" + str(destination).replace("'", "''") + "' -Target '" + str(source).replace("'", "''") + "' | Out-Null"
    subprocess.run(['powershell.exe','-NoProfile','-Command',ps],check=True,capture_output=True)


def collect_donors(media):
    donors = []
    for path in sorted(media.rglob('*.ogg*')):
        data = path.read_bytes()
        if b'OggS' not in data: continue
        try: packets = header_packets(ogg_pages(data,data.find(b'OggS')))
        except (ValueError,IndexError): continue
        if len(packets) == 3 and packets[2].startswith(b'\x05vorbis'):
            donors.append((path,packets))
    return donors


def setup_choices(donors, suffix):
    """Cabeceras candidatas: primero las que acaban exactamente en el sufijo del .snb; si no hay, el
    empalme de codebook por ancla de 64 bytes (como herramientas/music_porter.py). El empalme solo se
    acepta si FFmpeg decodifica la cancion entera sin errores."""
    exact = [(donor,pk,'matching_setup_suffix') for donor,pk in donors if pk[2].endswith(suffix)]
    if exact or len(suffix) < 64:
        return exact[:1]
    spliced = []
    for donor,pk in donors:
        at = len(pk[2])-len(suffix)
        if at > 0 and pk[2][at:at+64] == suffix[:64]:
            spliced.append((donor,[pk[0],pk[1],pk[2][:at]+suffix],'spliced_setup_codebook'))
    return spliced


def reconstruct_snb(path, donors, ffmpeg, temporary):
    """(nombre, ogg o None, prueba) para un .snb del juego."""
    data = path.read_bytes()
    start = data.find(b'OggS')
    pages = ogg_pages(data,start)
    if not pages: return path.name,None,{'status':'no_intact_ogg_pages'}
    suffix = data[768:start]
    if pages[0][5]&1 and int.from_bytes(pages[0][6:14],'little')==0:
        suffix += page_body(pages[0])
    choices = setup_choices(donors,suffix)
    if not choices:
        return path.name,None,{'status':'missing_compatible_setup','source_sha256':hashlib.sha256(data).hexdigest()}
    failure = None
    for donor,pk,mode in choices:
        ogg = rebuild_ogg(data,*pk)
        candidate = temporary/(path.stem+'.ogg')
        candidate.write_bytes(ogg)
        try:
            decoded = subprocess.run([str(ffmpeg),'-v','error','-xerror','-i',str(candidate),'-f','null','-'],capture_output=True,timeout=60)
        except subprocess.TimeoutExpired:
            failure = {'status':'validation_timeout'}
            continue
        if decoded.returncode or decoded.stderr:
            failure = {'status':'decode_failed','detail':decoded.stderr.decode(errors='replace')[:500]}
            continue
        # The original compressed audio packets are preserved byte-for-byte.
        return path.name,ogg,{'status':'validated','mode':mode,'source_sha256':hashlib.sha256(data).hexdigest(),'ogg_sha256':hashlib.sha256(ogg).hexdigest(),'decoded_without_errors':True,'donor':str(donor),'matching_setup_suffix_bytes':len(suffix)}
    return path.name,None,failure


def encrypt_snb(cipher, key, ogg, name):
    encrypted_header = cipher.encrypt(ogg[:256])
    snb = cipher.encrypt(ogg[256:1024])+ogg[1024:]
    if cipher.decrypt(encrypted_header)+cipher.decrypt(snb[:768])+snb[768:] != ogg:
        raise ValueError('Music encryption reconstruction mismatch')
    return snb, {'key_hex':key.hex(),'header_hex':encrypted_header.hex(),'filename':name}


def write_sound_hashes(game, output):
    hash_rows = read_slk(HERE/'evidence'/'tables'/'soundhashtable.slk')
    text = 'ID;PSCALC3\r\nC;X1;Y1;K"Filename"\r\nC;X2;Y1;K"MD5"\r\n'
    for number,row in enumerate(hash_rows[1:],2):
        name = row[1]
        digest = client_md5((output/'Sound'/'BKG'/name).read_bytes())
        text += f'C;X1;Y{number};K"{name}"\r\nC;X2;Y{number};K"{digest}"\r\n'
    text += 'E\r\n'
    plain = text.encode('ascii')
    plain += bytes((-len(plain))%8)
    executable = (game/'LoveRitmo.exe').read_bytes()
    match = re.search(bytes.fromhex('4c6f766562656174')+b'[\x20-\x7E]{6}\x00',executable)
    if not match:
        raise ValueError('PARAM encryption key absent')
    table_cipher = Blowfish(game/'LoveRitmo.exe',match.group(0)[:-1])
    encrypted = table_cipher.encrypt(table_xor(plain))
    if table_xor(table_cipher.decrypt(encrypted)) != plain:
        raise ValueError('PARAM roundtrip mismatch')
    source_pack = game/'MediaPath'/'PARAM'/'soundhashtable.slk.spak'
    entry = next(qpack_entries(source_pack))
    prefix = bytearray(source_pack.read_bytes()[:entry['offset']])
    struct.pack_into('<I',prefix,21+512,len(encrypted))
    (output/'PARAM'/'soundhashtable.slk.spak').write_bytes(prefix+encrypted)
    (output/'soundhashtable.reconstructed.slk').write_text(text,encoding='ascii')


def catalog_entries(successful):
    entries = {}
    for row in read_slk(HERE/'evidence'/'tables'/'lobbymusic.slk')[1:]:
        name = row[2].lower()+'.snb'
        if name in successful:
            entries[f'3:{int(row[1])}'] = successful[name]
    for row in read_slk(HERE/'evidence'/'tables'/'musictable.slk')[1:]:
        name = row[6].lower()+'.snb'
        if name in successful:
            entries[f'0:{int(row[7])}'] = successful[name]
    if 'tutorial_mission.snb' in successful:
        entries['1:1'] = successful['tutorial_mission.snb']
    return entries


def repair(catalog, ffmpeg):
    """Vuelve a intentar, con el empalme de codebook, las pistas que una preparacion anterior no
    recupero. Solo escribe en el overlay (media_root), nunca en la instalacion original."""
    document = json.loads(Path(catalog).read_text(encoding='utf-8'))
    output, media = Path(document['media_root']), Path(document['source_media_root'])
    pending = list(document.get('unrecovered_files', []))
    document['splice_checked'] = True
    repaired = []
    if pending:
        game = media.parent
        donors = collect_donors(media)
        temporary = HERE/'evidence'/'audio-audit'/'validated-ogg'
        temporary.mkdir(parents=True,exist_ok=True)
        key = b'LoveRitmoLab2026'
        cipher = Blowfish(game/'LoveRitmo.exe',key)
        successful = {entry['filename']:entry for entry in document['entries'].values()}
        ready = {}
        for name in pending:
            _, ogg, proof = reconstruct_snb(media/'Sound'/'BKG'/name,donors,ffmpeg,temporary)
            print(f'Audio {name} - {proof["status"]}', flush=True)
            if ogg is None:
                continue
            snb, entry = encrypt_snb(cipher,key,ogg,name)
            ready[name] = snb
            successful[name] = dict(entry,reconstruction=proof['mode'])
            repaired.append(name)
        # Se escribe todo al final, para no dejar a medias la musica que ya funcionaba.
        for name, snb in ready.items():
            (output/'Sound'/'BKG'/name).write_bytes(snb)
        if repaired:
            write_sound_hashes(game,output)
            document['entries'] = catalog_entries(successful)
            document['unrecovered_files'] = [name for name in pending if name not in repaired]
            document['recovered_files'] = len(successful)
    temp = Path(catalog).with_suffix('.tmp')
    temp.write_text(json.dumps(document,indent=2),encoding='utf-8')
    os.replace(temp,catalog)
    return repaired


def prepare(game, output, ffmpeg, catalog):
    game, output = game.resolve(), output.resolve()
    media = game / 'MediaPath'
    if output.exists() or output == media or media in output.parents:
        raise ValueError('Overlay must be a new directory outside the original MediaPath')
    output.mkdir(parents=True)
    (output/'Sound'/'BKG').mkdir(parents=True)
    shutil.copytree(media/'PARAM',output/'PARAM')
    for child in media.iterdir():
        if child.name in ('PARAM','Sound'):
            continue
        if child.is_dir():
            directory_link(output/child.name, child)
        elif child.is_file():
            shutil.copy2(child,output/child.name)
    for child in (media/'Sound').iterdir():
        if child.name == 'BKG':
            continue
        if child.is_dir():
            directory_link(output/'Sound'/child.name,child)
        else:
            shutil.copy2(child,output/'Sound'/child.name)
    donors = collect_donors(media)
    temporary = HERE/'evidence'/'audio-audit'/'validated-ogg'
    temporary.mkdir(parents=True,exist_ok=True)
    key = b'LoveRitmoLab2026'
    cipher = Blowfish(game/'LoveRitmo.exe',key)
    successful, failures, results = {}, {}, []

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for name, ogg, proof in pool.map(lambda path: reconstruct_snb(path,donors,ffmpeg,temporary),sorted((media/'Sound'/'BKG').glob('*.snb'))):
            proof['filename'] = name
            results.append(proof)
            print(f'Audio {len(results)}: {name} - {proof["status"]}', flush=True)
            if ogg is None:
                failures[name] = proof
                shutil.copy2(media/'Sound'/'BKG'/name,output/'Sound'/'BKG'/name)
                continue
            snb, entry = encrypt_snb(cipher,key,ogg,name)
            (output/'Sound'/'BKG'/name).write_bytes(snb)
            successful[name] = dict(entry,reconstruction=proof['mode'])
    write_sound_hashes(game,output)
    entries = catalog_entries(successful)
    manifest = {'schema':1,'media_root':str(output),'source_media_root':str(media),'entries':entries,'recovered_files':len(successful),'unrecovered_files':list(failures),'originals_modified':False,'splice_checked':True}
    catalog.parent.mkdir(parents=True,exist_ok=True)
    catalog.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    (HERE/'evidence'/'audio-audit'/'overlay-report.json').write_text(json.dumps({'catalog':str(catalog.resolve()),'media_root':str(output),'files':results},indent=2),encoding='utf-8')
    print(json.dumps({'recovered':len(successful),'failed':list(failures),'catalog_entries':len(entries),'media_root':str(output)},indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--game',type=Path)
    parser.add_argument('--output',type=Path,default=HERE/'data'/'audio-media')
    parser.add_argument('--ffmpeg',type=Path,required=True)
    parser.add_argument('--catalog',type=Path,default=HERE/'data'/'music-catalog.json')
    parser.add_argument('--reparar',action='store_true',help='reintentar solo las pistas no recuperadas de una preparacion anterior')
    args = parser.parse_args()
    if args.reparar:
        print(json.dumps({'reparadas':repair(args.catalog,args.ffmpeg)}))
    elif args.game is None:
        parser.error('falta --game (o --reparar)')
    else:
        prepare(args.game,args.output,args.ffmpeg,args.catalog)
