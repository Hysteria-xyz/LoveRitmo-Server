if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))
import argparse
import hashlib
import json
from pathlib import Path

import pefile


ORIGINAL_SHA256 = "c9d6f39b0cd6d41cafea6f6cac479cdd3bc38b706c915c68a2adfa165e788803"


VSYNC_ADDRESS = 0x0096bd8a
VSYNC_BEFORE = bytes.fromhex("c7464400000080")   # mov dword [esi+0x44], D3DPRESENT_INTERVAL_IMMEDIATE
VSYNC_AFTER = bytes.fromhex("c7464401000000")    # mov dword [esi+0x44], D3DPRESENT_INTERVAL_ONE
# Arreglos de fallos del propio cliente: (direccion, bytes originales, bytes nuevos, motivo).
CLIENT_FIXES = (
    # CUIPopupContent_NewCouple_Request (0x0062ac2e) no marca el popup como activo (+0x0c): el gestor
    # de popups (0x0061a00a) lo borra en el siguiente frame y quien recibe la propuesta de pareja no
    # ve nada. Se salta a un hueco de relleno (0xcc) que pone la vtable y +0x0c = 1, como los demas.
    (0x0062ac77, "c7037421b000", "e9b43a390090", "Saltar al arreglo del popup de propuesta de pareja"),
    (0x009be730, "cccccccccccccccccccccccccccccc", "c7037421b000c6430c01e93ec5c6ff",
     "mov [ebx], vtable; mov byte [ebx+0x0c], 1; jmp 0x0062ac7d (popup de propuesta de pareja activo)"),
)


def patch(original, destination, resolution=None, server_ip="127.0.0.1", fps=None):
    import ipaddress
    server_ip = str(ipaddress.IPv4Address(server_ip))
    original = original.resolve(strict=True)
    destination = destination.resolve(strict=True)
    if original == destination or original.samefile(destination):
        raise ValueError("Refusing to modify the original executable")
    data = original.read_bytes()
    if hashlib.sha256(data).hexdigest() != ORIGINAL_SHA256:
        raise ValueError("Unsupported executable build")
    output = bytearray(data)
    image = pefile.PE(data=data, fast_load=True)
    address = 0x005db1bb
    offset = image.get_offset_from_rva(address - image.OPTIONAL_HEADER.ImageBase)
    expected = bytes.fromhex("8b442408894634")
    replacement = bytes.fromhex("c7463404000000")
    if data[offset:offset + len(expected)] != expected:
        raise ValueError("Login-mode constructor instructions do not match")
    output[offset:offset + len(expected)] = replacement
    changes = [{"address": hex(address), "file_offset": offset, "before": expected.hex(), "after": replacement.hex(), "meaning": "Set NetComponent_LoginDirect mode field at this+0x34 to existing laboratory mode 4"}]
    for fix_address, before, after, meaning in CLIENT_FIXES:
        before, after = bytes.fromhex(before), bytes.fromhex(after)
        fix_offset = image.get_offset_from_rva(fix_address - image.OPTIONAL_HEADER.ImageBase)
        if data[fix_offset:fix_offset + len(before)] != before:
            raise ValueError("Client fix bytes do not match at " + hex(fix_address))
        output[fix_offset:fix_offset + len(after)] = after
        changes.append({"address": hex(fix_address), "file_offset": fix_offset, "before": before.hex(), "after": after.hex(), "meaning": meaning})
    for server in ("216.177.209.145", "216.177.209.20", "211.54.74.42"):
        pattern = server.encode("utf-16le") + b"\0\0"
        if data.count(pattern) != 1:
            raise ValueError(f"Expected exactly one UTF-16 default endpoint: {server}")
        position = data.index(pattern)
        # Una IPv4 ocupa como maximo 15 caracteres, igual que las direcciones originales.
        local = (server_ip.encode("utf-16le") + b"\0\0").ljust(len(pattern), b"\0")
        output[position:position + len(pattern)] = local
        changes.append({"file_offset": position, "before": pattern.hex(), "after": local.hex(), "meaning": f"Replace built-in default endpoint with {server_ip}, preserving byte length"})
    from cliente.display_adapter import load_settings, SIZES, WIDE, FPS_MODES
    from cliente.hud_wide_patch import install
    settings = load_settings(Path(__file__).resolve().parents[1])
    resolution = resolution or settings['resolution']
    fps = fps or settings['fps']
    if resolution not in SIZES:
        raise ValueError('Resolucion no admitida')
    if fps not in FPS_MODES:
        raise ValueError('Modo de FPS no admitido')
    if fps == 'vsync':
        offset = image.get_offset_from_rva(VSYNC_ADDRESS - image.OPTIONAL_HEADER.ImageBase)
        if data[offset:offset + len(VSYNC_BEFORE)] != VSYNC_BEFORE:
            raise ValueError("Present-interval instruction does not match")
        output[offset:offset + len(VSYNC_AFTER)] = VSYNC_AFTER
        changes.append({"address": hex(VSYNC_ADDRESS), "file_offset": offset, "before": VSYNC_BEFORE.hex(), "after": VSYNC_AFTER.hex(), "meaning": "Device settings: PresentationInterval ONE (vsync) instead of IMMEDIATE"})
    base_output = bytes(output)
    variants = {'original': (base_output, {'resolution_key':'original','resolution':[1024,768],'layout':'original'})}
    for key in WIDE:
        if key != resolution and key not in ('720p', '1080p'):
            continue   # solo se construye la elegida (y las de siempre, para reconocer copias anteriores)
        wide, details = install(base_output,SIZES[key])
        details['resolution_key']=key
        variants[key]=(wide,details)
    output, display = variants[resolution]
    fingerprint = hashlib.sha256(output).hexdigest()
    existing = hashlib.sha256(destination.read_bytes()).hexdigest()
    recognized = {ORIGINAL_SHA256,
        '2e6ff12c399e622865dc2e325725699eef1634b4d1b24688ca8383ed0b5c1a8e',
        # Prior display builds, retained for reversible upgrade.
        'fade22d403425ae41d9696f529a4f5b8f952e029a8eaa810008e92b55c107c26',
        '61057ba0ac1170b6a9a4ada5280492f39e6888f220e611650458e6c481df724c',
        '82116205675c4b6a5b5d83bc61afa1c689c915ac7b9ea55e1c5a907d8fe1182c',

        'e4b5774679846be74769037ab5b578d2632a398a3d5d3201d5c91e576196e67a',
        'a17b84eb238709feaba8adf09c06cdf521e2721f02e140fbf0ebca6096c01592',
        '4f0d30cc9a8696ec4a39ece6d4b7b334b3bb37b2361026d14247a24ac4bdb8ef',
        '75f0b46c495ff0ab9c8514acf9add73ec8803e1c028fb233d01b546ba402248a',
        'eac095f7303c2dbf032b547b87ff427d2ff1b49e25a26dd0d8a5f883e27ae755',
        '06da8b16252474f9b8d0fcc12623cedb73e051b2aabe2861e57c7a5c222353e3',
        '9035e10d51693611edb70e9aa2fb647793517de41e9103a6a0400e58fe40ee18'} | {hashlib.sha256(value[0]).hexdigest() for value in variants.values()}
    manifest_path = destination.with_suffix(".lab-patch.json")
    if manifest_path.is_file():
        # Copia ya parcheada por este proyecto (por ejemplo, con otra IP de servidor).
        try:
            recognized.add(json.loads(manifest_path.read_text(encoding="utf-8"))["patched_sha256"])
        except (ValueError, KeyError):
            pass
    if existing not in recognized:
        raise ValueError("Destination contains unrecognized modifications")
    if existing != fingerprint:
        destination.write_bytes(output)
    manifest = {"original": str(original), "destination": str(destination), "original_sha256": ORIGINAL_SHA256, "patched_sha256": fingerprint, "changes": changes, "limits": ["Laboratory-only copy. Original executable bytes are unchanged.", "Only the existing login mode and built-in default server addresses are changed.", "This does not implement character data, lobby, rooms, gameplay or anti-cheat functionality.", "Resources remain local and retain their original formats."]}
    manifest['display'] = display
    manifest['fps'] = fps
    manifest['server_ip'] = server_ip
    manifest['limits'][1] = 'Local login/endpoints plus selected, reversible display profile.'
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("original", type=Path)
    parser.add_argument("copy", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--server-ip", default="127.0.0.1", help="IPv4 del servidor privado (por defecto, este PC)")
    args = parser.parse_args()
    manifest = patch(args.original, args.copy, server_ip=args.server_ip)
    if args.manifest:
        args.manifest.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({"patched_sha256": manifest["patched_sha256"], "changes": len(manifest["changes"]), "original_modified": False}))


if __name__ == "__main__":
    main()
