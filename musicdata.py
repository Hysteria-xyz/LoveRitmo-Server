"""Binary SC_SEND_MUSICDATA catalog for the isolated laboratory client.

The 16-byte field is a Blowfish key and the 256-byte field is encrypted Ogg
header data. They are binary buffers, never display names or URL strings.
"""
import json
from pathlib import Path


class MusicCatalog:
    def __init__(self, path):
        self.path = Path(path)
        self.document = json.loads(self.path.read_text(encoding='utf-8-sig'))
        self.entries = self.document.get('entries', {})
        self.media_root = self.document.get('media_root')
        for identity, entry in self.entries.items():
            key, header = bytes.fromhex(entry['key_hex']), bytes.fromhex(entry['header_hex'])
            if len(key) != 16 or len(header) != 256 or not any(header):
                raise ValueError(f'Invalid binary music metadata: {identity}')

    def get(self, kind, identifier):
        entry = self.entries.get(f'{kind}:{identifier}')
        if entry is None:
            return None
        return bytes.fromhex(entry['key_hex']), bytes.fromhex(entry['header_hex'])

class Blowfish:
    """Standard Blowfish ECB; pi constants are read from the supplied client."""
    def __init__(self, executable, key):
        import struct
        self.struct = struct
        data = Path(executable).read_bytes()
        offset = data.find(struct.pack('<II', 0x243f6a88, 0x85a308d3))
        if offset < 0:
            raise ValueError('Blowfish constants absent from executable')
        self.p = list(struct.unpack_from('<18I', data, offset))
        self.s = list(struct.unpack_from('<1024I', data, offset + 72))
        if len(key) > 56:
            raise ValueError('Blowfish key exceeds 56 bytes')
        key = key + bytes(56-len(key))
        for i in range(18):
            word = 0
            for j in range(4):
                word = (word << 8) | key[(i*4+j) % 56]
            self.p[i] ^= word
        left = right = 0
        for table in (self.p, self.s):
            for index in range(0, len(table), 2):
                left, right = self._encrypt(left, right)
                table[index:index+2] = [left, right]

    def _f(self, value):
        s = self.s
        return ((((s[value >> 24] + s[256+((value >> 16)&255)]) & 0xffffffff)
                 ^ s[512+((value >> 8)&255)]) + s[768+(value&255)]) & 0xffffffff

    def _encrypt(self, left, right):
        for index in range(16):
            left ^= self.p[index]
            right ^= self._f(left)
            left, right = right, left
        return right ^ self.p[17], left ^ self.p[16]

    def encrypt(self, data):
        if len(data) % 8:
            raise ValueError('ECB data length must be a multiple of 8')
        out = bytearray()
        for offset in range(0, len(data), 8):
            left, right = self.struct.unpack_from('>II', data, offset)
            out += self.struct.pack('>II', *self._encrypt(left, right))
        return bytes(out)

    def decrypt(self, data):
        if len(data) % 8:
            raise ValueError('ECB data length must be a multiple of 8')
        out = bytearray()
        for offset in range(0, len(data), 8):
            left, right = self.struct.unpack_from('>II', data, offset)
            for index in range(17, 1, -1):
                left ^= self.p[index]
                right ^= self._f(left)
                left, right = right, left
            out += self.struct.pack('>II', right ^ self.p[0], left ^ self.p[1])
        return bytes(out)


def table_xor(data):
    """The additional reversible XOR used by PARAM tables, not by music."""
    words = (0xed41,0xf319,0xf87b,0xe3d1,0xdac3,0xdb67,0xd489,0xc829,
             0xa49b,0x74a7,0x5a7f,0x1ad7,0x0305,0xe545,0xfee9,0x5597)
    counter = int(f'{len(data):032b}'[::-1], 2)
    out = bytearray(data)
    for offset in range(0, len(data)-1, 2):
        mask = 0
        for bit, word in enumerate(words):
            if counter & (1 << bit):
                mask ^= word
        out[offset] ^= mask & 255
        out[offset+1] ^= mask >> 8
        counter = (counter+1) & 0xffffffff
    return bytes(out)


def ogg_pages(data, start=0):
    pages = []
    while data[start:start+4] == b'OggS' and start+27 <= len(data):
        segments = data[start+26]
        end = start+27+segments
        length = 27+segments+sum(data[start+27:end])
        if start+length > len(data):
            raise ValueError('Truncated Ogg page')
        pages.append(bytearray(data[start:start+length]))
        start += length
    return pages


def page_body(page):
    return bytes(page[27+page[26]:])


def header_packets(pages):
    packets, packet = [], bytearray()
    for page in pages:
        offset = 27+page[26]
        for length in page[27:offset]:
            packet += page[offset:offset+length]
            offset += length
            if length < 255:
                packets.append(bytes(packet))
                packet.clear()
            if len(packets) == 3:
                return packets
    return packets


CRC_TABLE = []
for _number in range(256):
    _crc = _number << 24
    for _bit in range(8):
        _crc = ((_crc << 1) ^ (0x04c11db7 if _crc & 0x80000000 else 0)) & 0xffffffff
    CRC_TABLE.append(_crc)


def update_page(page, serial=None, sequence=None):
    import struct
    page = bytearray(page)
    if serial is not None:
        struct.pack_into('<I', page, 14, serial)
    if sequence is not None:
        struct.pack_into('<I', page, 18, sequence)
    page[22:26] = bytes(4)
    crc = 0
    for value in page:
        crc = ((crc << 8) & 0xffffffff) ^ CRC_TABLE[((crc >> 24) ^ value) & 255]
    struct.pack_into('<I', page, 22, crc)
    return bytes(page)


def make_page(packets, serial, sequence, flags=0):
    import struct
    lacing = []
    for packet in packets:
        lacing.extend([255]*(len(packet)//255)+[len(packet)%255])
    if len(lacing) > 255:
        raise ValueError('Header page too large')
    page = (b'OggS'+bytes([0,flags])+bytes(8)+struct.pack('<II',serial,sequence)
            +bytes(4)+bytes([len(lacing)])+bytes(lacing)+b''.join(packets))
    return update_page(page)


def rebuild_ogg(snb, identification, comment, setup):
    """Retain every original audio packet, replace only reconstructed headers."""
    import struct
    start = snb.find(b'OggS')
    pages = ogg_pages(snb, start)
    if not pages:
        raise ValueError('No intact Ogg pages in SNB')
    if pages[0][5] & 1 and int.from_bytes(pages[0][6:14], 'little') == 0:
        pages = pages[1:]  # This page finishes the reconstructed setup packet.
    serial = struct.unpack_from('<I', pages[0], 14)[0]
    result = make_page([identification],serial,0,2)+make_page([comment,setup],serial,1)
    for sequence, page in enumerate(pages, 2):
        result += update_page(page,serial,sequence)
    return result
