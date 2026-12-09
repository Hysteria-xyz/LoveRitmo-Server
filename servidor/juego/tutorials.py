"""Tutorial completion contract recovered from the original client.

CS_REQ_TUTORIAL (144), emitters 0x00925087/0x0092a918: byte 1 + uint32 ID.
The registry allocates 13 bytes but the emitter only fills the first five.
SC_SEND_TUTORIAL (145), receivers 0x00924f69/0x0092a82a: uint32 ID + byte result.
Result 2 marks a completed/repeated tutorial without awarding XP or currency.
Remaining registry bytes are reserved and sent as zero.
"""
import sqlite3
import struct

CS_REQ_TUTORIAL = 144
SC_SEND_TUTORIAL = 145


def decode_tutorial_completion(body):
    if len(body) not in (5, 13) or body[0] != 1:
        raise ValueError("Tutorial completion must contain type 1 and a uint32 ID")
    identifier = struct.unpack_from("<I", body, 1)[0]
    from servidor.comun.protocol import TUTORIAL_CLEARED_IDS
    # Ids que el cliente conoce: guardar cualquier otro llenaria la lista hasta que no cupiera en 143.
    if identifier not in TUTORIAL_CLEARED_IDS:
        raise ValueError("Tutorial ID desconocido")
    return identifier


def encode_tutorial_completed(identifier):
    if not 1 <= identifier <= 0xffffffff:
        raise ValueError("Tutorial ID must be a nonzero uint32")
    return struct.pack("<IB8x", identifier, 2)


class TutorialStore:
    def __init__(self, path=":memory:"):
        self.connection = sqlite3.connect(path)
        self.connection.execute("CREATE TABLE IF NOT EXISTS completed_tutorials (account INTEGER NOT NULL, tutorial INTEGER NOT NULL, PRIMARY KEY(account, tutorial))")
        self.connection.commit()

    def ids(self, account=1):
        return tuple(row[0] for row in self.connection.execute("SELECT tutorial FROM completed_tutorials WHERE account = ? ORDER BY tutorial", (account,)))

    def complete(self, body, account=1):
        identifier = decode_tutorial_completion(body)
        with self.connection:
            self.connection.execute("INSERT OR IGNORE INTO completed_tutorials VALUES (?, ?)", (account, identifier))
        return encode_tutorial_completed(identifier)

    def close(self):
        self.connection.close()
