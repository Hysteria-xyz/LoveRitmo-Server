"""Build a new music overlay; source game and existing client remain untouched."""
if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))
import argparse
import concurrent.futures
import hashlib
import json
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
    donors = []
    for path in media.rglob('*.ogg*'):
        data = path.read_bytes()
        if b'OggS' not in data: continue
        try: packets = header_packets(ogg_pages(data,data.find(b'OggS')))
        except (ValueError,IndexError): continue
        if len(packets) == 3 and packets[2].startswith(b'\x05vorbis'):
            donors.append((path,packets))
    temporary = HERE/'evidence'/'audio-audit'/'validated-ogg'
    temporary.mkdir(parents=True,exist_ok=True)
    key = b'LoveRitmoLab2026'
    cipher = Blowfish(game/'LoveRitmo.exe',key)
    successful, failures, results = {}, {}, []

    def reconstruct(path):
        data = path.read_bytes()
        start = data.find(b'OggS')
        pages = ogg_pages(data,start)
        if not pages: return path.name,None,{'status':'no_intact_ogg_pages'}
        suffix = data[768:start]
        if pages[0][5]&1 and int.from_bytes(pages[0][6:14],'little')==0:
            suffix += page_body(pages[0])
        choices = [(donor,pk) for donor,pk in donors if pk[2].endswith(suffix)]
        mode = 'matching_setup_suffix'
        if choices:
            donor,pk = choices[0]
            ogg = rebuild_ogg(data,*pk)
            proof = {'donor':str(donor),'matching_setup_suffix_bytes':len(suffix)}
        else:
            return path.name,None,{'status':'missing_compatible_setup','source_sha256':hashlib.sha256(data).hexdigest()}
        candidate = temporary/(path.stem+'.ogg')
        candidate.write_bytes(ogg)
        try:
            decoded = subprocess.run([str(ffmpeg),'-v','error','-xerror','-i',str(candidate),'-f','null','-'],capture_output=True,timeout=60)
        except subprocess.TimeoutExpired:
            return path.name,None,{'status':'validation_timeout'}
        if decoded.returncode or decoded.stderr:
            return path.name,None,{'status':'decode_failed','detail':decoded.stderr.decode(errors='replace')[:500]}
        # The original compressed audio packets are preserved byte-for-byte.
        return path.name,ogg,{'status':'validated','mode':mode,'source_sha256':hashlib.sha256(data).hexdigest(),'ogg_sha256':hashlib.sha256(ogg).hexdigest(),'decoded_without_errors':True,**proof}

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for name, ogg, proof in pool.map(reconstruct,sorted((media/'Sound'/'BKG').glob('*.snb'))):
            proof['filename'] = name
            results.append(proof)
            print(f'Audio {len(results)}: {name} - {proof["status"]}', flush=True)
            if ogg is None:
                failures[name] = proof
                shutil.copy2(media/'Sound'/'BKG'/name,output/'Sound'/'BKG'/name)
                continue
            encrypted_header = cipher.encrypt(ogg[:256])
            snb = cipher.encrypt(ogg[256:1024])+ogg[1024:]
            if cipher.decrypt(encrypted_header)+cipher.decrypt(snb[:768])+snb[768:] != ogg:
                raise ValueError('Music encryption reconstruction mismatch')
            (output/'Sound'/'BKG'/name).write_bytes(snb)
            successful[name] = {'key_hex':key.hex(),'header_hex':encrypted_header.hex(),'filename':name,'reconstruction':proof['mode']}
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
    source_pack = media/'PARAM'/'soundhashtable.slk.spak'
    entry = next(qpack_entries(source_pack))
    prefix = bytearray(source_pack.read_bytes()[:entry['offset']])
    struct.pack_into('<I',prefix,21+512,len(encrypted))
    (output/'PARAM'/'soundhashtable.slk.spak').write_bytes(prefix+encrypted)
    (output/'soundhashtable.reconstructed.slk').write_text(text,encoding='ascii')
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
    manifest = {'schema':1,'media_root':str(output),'source_media_root':str(media),'entries':entries,'recovered_files':len(successful),'unrecovered_files':list(failures),'originals_modified':False}
    catalog.parent.mkdir(parents=True,exist_ok=True)
    catalog.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    (HERE/'evidence'/'audio-audit'/'overlay-report.json').write_text(json.dumps({'catalog':str(catalog.resolve()),'media_root':str(output),'files':results},indent=2),encoding='utf-8')
    print(json.dumps({'recovered':len(successful),'failed':list(failures),'catalog_entries':len(entries),'media_root':str(output)},indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--game',type=Path,required=True)
    parser.add_argument('--output',type=Path,default=HERE/'data'/'audio-media')
    parser.add_argument('--ffmpeg',type=Path,required=True)
    parser.add_argument('--catalog',type=Path,default=HERE/'data'/'music-catalog.json')
    args = parser.parse_args()
    prepare(args.game,args.output,args.ffmpeg,args.catalog)
