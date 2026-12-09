"""Pruebas del servidor privado: cuentas, configuracion y login/game server de extremo a extremo.

No necesitan la instalacion del juego: progression (que lee data/levels.json, generado en la
preparacion) se sustituye por un modulo minimo.
"""
import asyncio
import struct
import sys
import tempfile
import types
import unittest
from pathlib import Path

if "progression" not in sys.modules:
    stub = types.ModuleType("progression")
    stub.LEVEL_XP = {level: level * 100 for level in range(1, 100)}
    stub.experience_for_level = lambda level, experience: max(experience, 0)
    sys.modules["progression"] = stub

import server_config
from accounts import AccountStore, client_secret
from auth_protocol import ConnectionGuard, PacketRate, extract_credentials, layout_summary
from lab_server import LabServer
from transport import Codec, read_packet

REGISTRY = Path(__file__).resolve().parent / "packet_contracts.json"


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


def public_config(**overrides):
    return server_config.validate({"mode": "public", "bind_address": "127.0.0.1", "public_address": "198.51.100.20", **overrides})


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.store = AccountStore(clock=self.clock)
        self.limits = public_config()

    def tearDown(self):
        self.store.close()

    def test_ids_start_after_reserved_inventory_range(self):
        self.assertEqual(self.store.create("alice", "secret1"), 10)
        self.assertEqual(self.store.create("bob_2", "secret2"), 11)

    def test_duplicate_and_invalid_names_rejected(self):
        self.store.create("alice", "secret1")
        for name in ("ALICE", "a", "con espacio", "x" * 17):
            with self.assertRaises(ValueError):
                self.store.create(name, "secret1")
        with self.assertRaises(ValueError):
            self.store.create("carol", "abc")

    def test_password_is_not_stored_in_clear(self):
        self.store.create("alice", "secret1")
        row = self.store.connection.execute("SELECT * FROM accounts").fetchone()
        self.assertNotIn(b"secret1", b"".join(v if isinstance(v, bytes) else str(v).encode() for v in row))

    def test_authenticate(self):
        account = self.store.create("alice", "secret1")
        self.assertEqual(self.store.authenticate("alice", "secret1", "10.0.0.1", self.limits), (account, None))
        self.assertEqual(self.store.authenticate("alice", "wrong", "10.0.0.1", self.limits), (None, "credenciales_incorrectas"))
        self.assertEqual(self.store.authenticate("nobody", "secret1", "10.0.0.1", self.limits), (None, "credenciales_incorrectas"))

    def test_lockout_after_repeated_failures_then_expires(self):
        self.store.create("alice", "secret1")
        for _ in range(self.limits["login_failures_per_account"]):
            self.store.authenticate("alice", "bad", "10.0.0.2", self.limits)
        self.assertEqual(self.store.authenticate("alice", "secret1", "10.0.0.3", self.limits)[1], "demasiados_intentos")
        self.clock.now += self.limits["login_failure_window_s"] + 1
        self.assertEqual(self.store.authenticate("alice", "secret1", "10.0.0.3", self.limits)[1], None)

    def test_brute_force_bans_ip(self):
        for index in range(self.limits["login_failures_per_ip"] * 3):
            self.store.authenticate(f"user{index}", "bad", "10.0.0.9", self.limits)
        self.assertTrue(self.store.ip_banned("10.0.0.9"))
        self.assertFalse(self.store.ip_banned("10.0.0.8"))

    def test_suspended_account(self):
        self.store.create("alice", "secret1")
        self.store.ban("alice", 3600, "prueba")
        self.assertEqual(self.store.authenticate("alice", "secret1", "10.0.0.1", self.limits)[1], "cuenta_suspendida")
        self.store.unban("alice")
        self.assertIsNotNone(self.store.authenticate("alice", "secret1", "10.0.0.1", self.limits)[0])

    def test_session_claimed_once_by_ip_and_name(self):
        alice = self.store.create("alice", "secret1")
        self.store.open_session(alice, "10.0.0.1", 60)
        self.assertIsNone(self.store.claim_session("10.0.0.2"))
        self.assertIsNone(self.store.claim_session("10.0.0.1", "bob_2"))
        self.assertEqual(self.store.claim_session("10.0.0.1", "alice"), alice)
        self.assertIsNone(self.store.claim_session("10.0.0.1", "alice"))

    def test_session_expires(self):
        alice = self.store.create("alice", "secret1")
        self.store.open_session(alice, "10.0.0.1", 60)
        self.clock.now += 61
        self.assertIsNone(self.store.claim_session("10.0.0.1"))

    def test_md5_transform(self):
        self.assertEqual(client_secret("abc", "md5"), "900150983cd24fb0d6963f7d28e17f72")


class ConfigTests(unittest.TestCase):
    def test_local_default_keeps_loopback(self):
        self.assertEqual(server_config.validate({})["bind_address"], "127.0.0.1")
        with self.assertRaises(ValueError):
            server_config.validate({"bind_address": "0.0.0.0"})

    def test_public_validation(self):
        config = server_config.validate({"mode": "public", "bind_address": "0.0.0.0", "public_address": "203.0.113.7"})
        self.assertEqual(config["public_address"], "203.0.113.7")
        for bad in ({"public_address": "mi.servidor.com"}, {"login_port": 80}, {"game_port": 16101}, {"desconocida": 1},
                    {"capture_login_layout": True}):
            with self.assertRaises(ValueError):
                server_config.validate({"mode": "public", "bind_address": "0.0.0.0", "public_address": "203.0.113.7", **bad})


class ProtocolHelperTests(unittest.TestCase):
    def test_extract_credentials(self):
        self.assertEqual(extract_credentials(b"alice\0\0\0secret1\0\x05\0"), ("alice", "secret1"))
        self.assertIsNone(extract_credentials(b"\0\0\0\0"))

    def test_layout_summary_hides_content(self):
        summary = layout_summary(1, b"alice\0secret1\0")
        self.assertNotIn("alice", str(summary))
        self.assertEqual(summary["strings"], [{"offset": 0, "length": 5}, {"offset": 6, "length": 7}])

    def test_guard_limits(self):
        guard = ConnectionGuard(3, 2)
        self.assertTrue(guard.admit("a") and guard.admit("a"))
        self.assertFalse(guard.admit("a"))
        self.assertTrue(guard.admit("b"))
        self.assertFalse(guard.admit("c"))
        guard.release("a")
        self.assertTrue(guard.admit("c"))

    def test_packet_rate(self):
        clock = Clock()
        rate = PacketRate(3, clock)
        self.assertFalse(any(rate.exceeded() for _ in range(3)))
        self.assertTrue(rate.exceeded())
        clock.now += 2
        self.assertFalse(rate.exceeded())


class FakeClient:
    """Cliente minimo con el mismo intercambio de claves y cifrado que el juego."""

    def __init__(self, server):
        self.codec = Codec(server.modes)

    async def connect(self, port):
        self.reader, self.writer = await asyncio.open_connection("127.0.0.1", port)
        await self.send(910, b"")
        identifier, body = await self.receive()
        assert identifier == 911
        generator, prime, server_public = struct.unpack("<QQQ", body)
        private = 123456789
        await self.send(912, struct.pack("<QQQ", pow(generator, private, prime), 0, 0))
        self.codec.seed(pow(server_public, private, prime).to_bytes(8, "little"))
        identifier, body = await self.receive()
        assert (identifier, body) == (913, b"\x01")

    async def send(self, identifier, body):
        self.writer.write(self.codec.encode(identifier, body))
        await self.writer.drain()

    async def receive(self):
        return await asyncio.wait_for(read_packet(self.reader, self.codec), 5)

    async def closed(self):
        try:
            data = await asyncio.wait_for(self.reader.read(1), 5)
        except ConnectionError:
            data = b""
        self.close()
        return data == b""

    def close(self):
        self.writer.close()


class ServerTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.config = public_config()
        self.accounts = AccountStore(transform=self.config["password_transform"])
        self.alice = self.accounts.create("alice", "secret1")
        self.bob = self.accounts.create("bob_2", "secret2")
        self.server = LabServer(REGISTRY, database=":memory:", config=self.config, accounts=self.accounts, base=self.directory.name)
        self.server.event = lambda *args, **kwargs: None
        self.login = await asyncio.start_server(self.server.handle, "127.0.0.1", 0)
        self.game = await asyncio.start_server(self.server.handle, "127.0.0.1", 0)
        self.server.game_port = self.game.sockets[0].getsockname()[1]
        self.ports = self.login.sockets[0].getsockname()[1], self.server.game_port

    async def asyncTearDown(self):
        for listener in (self.login, self.game):
            listener.close()
            await listener.wait_closed()
        self.server.characters.close()
        self.server.tutorials.close()
        self.accounts.close()
        self.directory.cleanup()

    async def login_as(self, username, password):
        client = FakeClient(self.server)
        await client.connect(self.ports[0])
        await client.send(1, username.encode() + b"\0" + password.encode() + b"\0")
        identifier, body = await client.receive()
        self.assertEqual(identifier, 2)
        return client, body


class EndToEndTests(ServerTestCase):

    async def test_login_then_game_server_per_account(self):
        client, body = await self.login_as("alice", "secret1")
        self.assertEqual(body[0], 1)
        self.assertEqual(struct.unpack_from("<I", body, 1)[0], self.alice)
        await client.send(3, b"")
        identifier, servers = await client.receive()
        self.assertEqual(identifier, 4)
        self.assertIn(b"198.51.100.20", servers)
        self.assertIn(struct.pack("<H", self.ports[1]), servers)
        client.close()

        game = FakeClient(self.server)
        await game.connect(self.ports[1])
        await game.send(5, b"alice\0")
        self.assertEqual(await game.receive(), (6, b"\x01\x00\x00"))
        await game.send(8, b"")
        self.assertEqual(await game.receive(), (9, b"\x00"))
        creation = b"Alicia".ljust(20, b"\0") + struct.pack("<5I", 1, 2, 3, 4, 5)
        await game.send(11, creation)
        self.assertEqual(await game.receive(), (12, struct.pack("<IB", self.alice, 1)))
        game.close()
        self.assertIsNotNone(self.server.characters.get(self.alice))
        self.assertIsNone(self.server.characters.get(self.bob))
        self.assertIsNone(self.server.characters.get(1))

    async def test_character_names_are_unique_between_accounts(self):
        self.server.characters.create(b"Alicia".ljust(20, b"\0") + bytes(20), self.alice)
        client, _ = await self.login_as("bob_2", "secret2")
        client.close()
        game = FakeClient(self.server)
        await game.connect(self.ports[1])
        await game.send(5, b"bob_2\0")
        await game.receive()
        await game.send(11, b"ALICIA".ljust(20, b"\0") + bytes(20))
        self.assertEqual(await game.receive(), (12, struct.pack("<IB", self.bob, 4)))
        game.close()

    async def test_wrong_password_is_rejected_and_closed(self):
        client, body = await self.login_as("alice", "nope")
        self.assertEqual(body[0], 0)
        self.assertTrue(await client.closed())

    async def test_game_server_requires_login_session(self):
        game = FakeClient(self.server)
        await game.connect(self.ports[1])
        await game.send(5, b"alice\0")
        self.assertEqual(await game.receive(), (6, b"\x00\x00\x00"))
        self.assertTrue(await game.closed())

    async def test_packets_before_login_close_the_connection(self):
        client = FakeClient(self.server)
        await client.connect(self.ports[0])
        await client.send(8, b"")
        self.assertTrue(await client.closed())

    async def test_duplicate_game_login_closes_previous(self):
        first, _ = await self.login_as("alice", "secret1")
        first.close()
        game1 = FakeClient(self.server)
        await game1.connect(self.ports[1])
        await game1.send(5, b"alice\0")
        await game1.receive()
        second, _ = await self.login_as("alice", "secret1")
        second.close()
        game2 = FakeClient(self.server)
        await game2.connect(self.ports[1])
        await game2.send(5, b"alice\0")
        self.assertEqual(await game2.receive(), (6, b"\x01\x00\x00"))
        self.assertTrue(await game1.closed())
        game2.close()

    async def test_connection_limit_per_ip(self):
        self.server.guard.max_per_ip = 1
        first = FakeClient(self.server)
        await first.connect(self.ports[0])
        reader, writer = await asyncio.open_connection("127.0.0.1", self.ports[0])
        self.assertEqual(await asyncio.wait_for(reader.read(1), 5), b"")
        writer.close()
        first.close()


def chat(text):
    data = text.encode("cp1252")
    return bytes((0, len(data))) + data


class LobbyTests(ServerTestCase):
    """Varios jugadores en el mismo game server."""

    async def enter(self, username, password, character):
        client, _ = await self.login_as(username, password)
        client.close()
        game = FakeClient(self.server)
        await game.connect(self.ports[1])
        await game.send(5, username.encode() + b"\0")
        self.assertEqual(await game.receive(), (6, b"\x01\x00\x00"))
        await game.send(11, character.encode().ljust(20, b"\0") + struct.pack("<5I", 1, 2, 3, 4, 5))
        self.assertEqual((await game.receive())[0], 12)
        return game

    async def test_lobby_chat_reaches_other_players(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(47, chat("hola a todos"))
        identifier, mine = await alice.receive()
        self.assertEqual(identifier, 48)
        self.assertEqual(await bob.receive(), (48, mine))
        self.assertEqual(mine[3:9], b"Alicia")
        self.assertTrue(mine.endswith(b"hola a todos"))
        alice.close()
        bob.close()

    async def test_players_in_a_room_do_not_get_lobby_chat(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        self.server.lobby.set_in_room(self.bob, True)
        await alice.send(47, chat("solo lobby"))
        await alice.receive()
        with self.assertRaises(asyncio.TimeoutError):
            await asyncio.wait_for(read_packet(bob.reader, bob.codec), 0.5)
        alice.close()
        bob.close()

    async def test_chat_antispam(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        for index in range(6):
            await alice.send(47, chat(f"msg {index}"))
        received = 0
        try:
            while True:
                await asyncio.wait_for(read_packet(alice.reader, alice.codec), 0.5)
                received += 1
        except asyncio.TimeoutError:
            pass
        self.assertEqual(received, 5)
        alice.close()

    async def test_channel_occupancy_and_departure(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(0x81, b"")
        identifier, body = await alice.receive()
        self.assertEqual(identifier, 0x82)
        self.assertEqual(struct.unpack_from("<I", body, 5)[0], 2)
        bob.close()
        await asyncio.sleep(0.3)
        self.assertEqual(self.server.lobby.online_count(), 1)
        alice.close()

    async def test_profile_of_another_player(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(553, b"\0" + b"Roberto".ljust(20, b"\0"))
        identifier, body = await alice.receive()
        self.assertEqual(identifier, 554)
        self.assertEqual(struct.unpack_from("<I", body, 1)[0], self.bob)
        self.assertEqual(body[5:12], b"Roberto")
        alice.close()


class LocalModeTests(unittest.IsolatedAsyncioTestCase):
    async def test_local_mode_keeps_single_account_without_password(self):
        server = LabServer(REGISTRY, database=":memory:")
        server.event = lambda *args, **kwargs: None
        listener = await asyncio.start_server(server.handle, "127.0.0.1", 0)
        client = FakeClient(server)
        await client.connect(listener.sockets[0].getsockname()[1])
        await client.send(1, b"")
        identifier, body = await client.receive()
        self.assertEqual((identifier, body[0], struct.unpack_from("<I", body, 1)[0]), (2, 1, 1))
        client.close()
        listener.close()
        await listener.wait_closed()
        server.characters.close()
        server.tutorials.close()


if __name__ == "__main__":
    unittest.main()
