import struct


class RC4:
    def __init__(self, key):
        if not key:
            raise ValueError("Empty RC4 key")
        self.permutation = list(range(256))
        position = 0
        for index in range(256):
            position = (position + self.permutation[index] + key[index % len(key)]) & 255
            self.permutation[index], self.permutation[position] = self.permutation[position], self.permutation[index]
        self.index = 0
        self.position = 0

    def transform(self, payload):
        output = bytearray()
        for value in payload:
            self.index = (self.index + 1) & 255
            self.position = (self.position + self.permutation[self.index]) & 255
            self.permutation[self.index], self.permutation[self.position] = self.permutation[self.position], self.permutation[self.index]
            key = self.permutation[(self.permutation[self.index] + self.permutation[self.position]) & 255]
            output.append(value ^ key)
        return bytes(output)


class Codec:
    def __init__(self, modes):
        self.modes = modes
        self.transmit = None
        self.receive = None

    def seed(self, key):
        self.transmit = RC4(key)
        self.receive = RC4(key)

    def encode(self, identifier, payload):
        mode = self.modes[identifier]
        if mode == 0:
            payload = bytes(((value << 2) | (value >> 6)) & 255 for value in payload)
        elif mode == 1:
            if self.transmit is None:
                raise ValueError("RC4 exchange has not completed")
            padding = self.transmit.transform(b"\0")[0] >> 5
            payload = self.transmit.transform(payload + b"\0" * padding)
        elif mode != 0xffffffff:
            raise ValueError(f"Unsupported transform selector: {mode}")
        if len(payload) > 8188:
            raise ValueError("Packet exceeds observed client buffer")
        return struct.pack("<HH", len(payload), identifier) + payload

    def decode(self, identifier, payload):
        mode = self.modes[identifier]
        if mode == 0:
            return bytes(((value >> 2) | (value << 6)) & 255 for value in payload)
        if mode == 1:
            if self.receive is None:
                raise ValueError("RC4 exchange has not completed")
            padding = self.receive.transform(b"\0")[0] >> 5
            plain = self.receive.transform(payload)
            if padding > len(plain):
                raise ValueError("Cipher padding exceeds packet length")
            return plain[:-padding] if padding else plain
        if mode == 0xffffffff:
            return payload
        raise ValueError(f"Unsupported transform selector: {mode}")


async def read_packet(reader, codec):
    length, identifier = struct.unpack("<HH", await reader.readexactly(4))
    if length > 8188:
        raise ValueError("Packet exceeds observed client buffer")
    payload = await reader.readexactly(length)
    return identifier, codec.decode(identifier, payload)
