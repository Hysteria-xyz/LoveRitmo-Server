"""Pruebas del servidor privado: cuentas, configuracion y login/game server de extremo a extremo.

No necesitan la instalacion del juego: progression (que lee data/levels.json, generado en la
preparacion) se sustituye por un modulo minimo.
"""
if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))
import asyncio
import hashlib
import json
import os
import struct
import sys
import tempfile
import time
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

if "servidor.juego.progression" not in sys.modules:
    stub = types.ModuleType("servidor.juego.progression")
    stub.LEVEL_XP = {level: level * 100 for level in range(1, 100)}
    stub.experience_for_level = lambda level, experience: max(experience, 0)
    sys.modules["servidor.juego.progression"] = stub

from servidor.comun import server_config
from servidor.login.accounts import AccountStore, client_secret
from servidor.login.auth_protocol import ConnectionGuard, PacketRate, extract_credentials, layout_summary
from servidor.main import LabServer
from servidor.comun.transport import Codec, read_packet
from servidor.juego import room_runtime
from servidor.juego import rooms
from servidor.login import enenos_pass
from servidor.login.enenos_canje import CanjeServer

REGISTRY = Path(__file__).resolve().parents[1] / "servidor" / "packet_contracts.json"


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

    def test_session_by_ip_and_reusable_while_valid(self):
        alice = self.store.create("alice", "secret1")
        self.store.open_session(alice, "10.0.0.1", 60)
        self.assertIsNone(self.store.claim_session("10.0.0.2"))
        self.assertIsNone(self.store.claim_session("10.0.0.1", "bob_2"))
        self.assertEqual(self.store.claim_session("10.0.0.1", "alice"), alice)
        # De fuera solo vale el ticket de la sesion; un nombre o un valor vacio no eligen cuenta.
        self.assertIsNone(self.store.claim_session("10.0.0.1", login_id="alice"))
        self.assertIsNone(self.store.claim_session("10.0.0.1", login_id=""))
        self.store.open_session(alice, "10.0.0.1", 60, login_id="T1")
        self.assertEqual(self.store.claim_session("10.0.0.1", login_id="T1"), alice)
        # El cliente vuelve a entrar al game server al cambiar de canal.
        self.assertEqual(self.store.claim_session("10.0.0.1", ttl=60), alice)
        self.clock.now += 50
        self.store.refresh_session(alice, "10.0.0.1", 60)
        self.clock.now += 50
        self.assertEqual(self.store.claim_session("10.0.0.1"), alice)
        self.clock.now += 61
        self.assertIsNone(self.store.claim_session("10.0.0.1"))

    def test_two_players_behind_one_ip(self):
        alice = self.store.create("alice", "secret1")
        bob = self.store.create("bob_2", "secret2")
        self.store.open_session(alice, "10.0.0.1", 60)
        self.clock.now += 1
        self.store.open_session(bob, "10.0.0.1", 60)
        # Entradas nuevas por orden de llegada.
        self.assertEqual(self.store.claim_session("10.0.0.1", ttl=60), alice)
        self.assertEqual(self.store.claim_session("10.0.0.1", ttl=60, exclude=(alice,)), bob)
        # Alice cambia de canal mientras Bob sigue dentro: recupera su propia sesion, no la de Bob.
        self.clock.now += 5
        self.store.refresh_session(alice, "10.0.0.1", 60)
        self.assertEqual(self.store.claim_session("10.0.0.1", ttl=60, exclude=(bob,)), alice)
        # Con los dos dentro no hay reconexion posible...
        self.assertIsNone(self.store.claim_session("10.0.0.1", exclude=(alice, bob)))
        # ...pero un login nuevo de Bob (su juego anterior se colgo) si entra.
        self.store.open_session(bob, "10.0.0.1", 60)
        self.assertEqual(self.store.claim_session("10.0.0.1", exclude=(alice, bob)), bob)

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


    def test_backup_options(self):
        config = server_config.validate({})
        self.assertEqual((config["backup_interval_s"], config["backup_keep"]), (3600, 48))
        for bad in ({"backup_interval_s": 10}, {"backup_keep": 0}):
            with self.assertRaises(ValueError):
                server_config.validate(bad)


class BackupTests(unittest.TestCase):
    def test_backup_copies_the_live_database_and_keeps_the_newest(self):
        import sqlite3
        from servidor.comun import backups
        with tempfile.TemporaryDirectory() as folder:
            connection = sqlite3.connect(Path(folder) / "characters.sqlite")
            connection.execute("CREATE TABLE t (v INTEGER)")
            connection.execute("INSERT INTO t VALUES (7)")
            connection.commit()
            target = Path(folder) / "backups"
            paths = [backups.backup(connection, target, "personajes", keep=2, now=1796900000 + 60 * i) for i in range(3)]
            # Las copias del lanzador no se tocan al rotar.
            (target / "launcher-cambio-perfil-1.sqlite").write_bytes(b"")
            backups.backup(connection, target, "personajes", keep=2, now=1796900000 + 600)
            names = sorted(p.name for p in target.iterdir())
            self.assertEqual(len([n for n in names if n.startswith("servidor-personajes-")]), 2)
            self.assertIn("launcher-cambio-perfil-1.sqlite", names)
            self.assertFalse(paths[0].exists())
            copy = sqlite3.connect(paths[2])
            self.assertEqual(copy.execute("SELECT v FROM t").fetchone(), (7,))
            copy.close()
            connection.close()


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
        # El catalogo de ropa sale de la instalacion del juego, que no esta en GitHub: la ropa de
        # creacion se comprueba aparte (CreationAndShopTests) con un catalogo de prueba.
        creation_check = mock.patch("servidor.main.creation_problem", lambda body: None)
        creation_check.start()
        self.addCleanup(creation_check.stop)
        self.login = await asyncio.start_server(self.server.handle, "127.0.0.1", 0)
        self.game = await asyncio.start_server(self.server.handle, "127.0.0.1", 0)
        self.server.game_port = self.game.sockets[0].getsockname()[1]
        self.ports = self.login.sockets[0].getsockname()[1], self.server.game_port

    async def asyncTearDown(self):
        for listener in (self.login, self.game):
            listener.close()
            if hasattr(listener, "close_clients"):
                # Si una prueba falla con clientes abiertos, wait_closed no debe colgarse.
                listener.close_clients()
            await asyncio.wait_for(listener.wait_closed(), 5)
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
        self.assertEqual(body[0], 5)  # LOGIN_PASS: el juego muestra "contraseña incorrecta"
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

    async def enter(self, username, password, character, appearance=(1, 2, 3, 4, 5)):
        client, _ = await self.login_as(username, password)
        client.close()
        game = FakeClient(self.server)
        await game.connect(self.ports[1])
        await game.send(5, username.encode() + b"\0")
        self.assertEqual(await game.receive(), (6, b"\x01\x00\x00"))
        await game.send(11, character.encode().ljust(20, b"\0") + struct.pack("<5I", *appearance))
        self.assertEqual((await game.receive())[0], 12)
        return game

    async def test_lobby_requests_captured_from_real_client(self):
        client, _ = await self.login_as("alice", "secret1")
        client.close()
        game = FakeClient(self.server)
        await game.connect(self.ports[1])
        await game.send(5, b"alice\0")
        await game.receive()
        self.events = []
        self.server.event = lambda kind, **fields: self.events.append({"event": kind, **fields})
        # Avisos sin respuesta: el servidor no contesta y no los registra como pendientes.
        # 225: nota de la cancion al terminar (2 = ni All Wow ni All Combo, 0x11 = juicio medio).
        for identifier, body in ((555, bytes(131)), (183, b""), (774, b"\x01"), (1500, b"\x01"), (292, b"\x05"), (225, b"\x02\x11"), (225, b"\x01\x00")):
            await game.send(identifier, body)
        # Ping del lobby: cinco rondas de 749 -> 750 con latencia 0.
        for _ in range(5):
            await game.send(749, b"\x01")
            self.assertEqual(await game.receive(), (750, b"\x01\x00\x00"))
        await game.send(170, struct.pack("<II", 2, 0))
        # Colgante del destino de otro jugador: resultado 0, sin datos.
        await game.send(270, b"\x02\x0a\x00\x00\x00")
        identifier, body = await game.receive()
        self.assertEqual((identifier, body[:6], len(body)), (271, b"\x02\x0a\x00\x00\x00\x00", 129))
        await asyncio.sleep(0.2)
        pending = [e for e in self.events if e.get("event") == "unimplemented"]
        self.assertEqual(pending, [])
        grades = [(e["grade"], e["spacebar"]) for e in self.events if e.get("event") == "song_grade"]
        self.assertEqual(grades, [("none", 0x11), ("all_wow", 0)])
        game.close()

    async def test_whisper_flood_is_muted(self):
        name = lambda text: text.encode().ljust(20, b"\0")
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await drain(alice)
        await drain(bob)
        for _ in range(12):
            await alice.send(536, name("Alicia") + b"" + name("Roberto") + bytes(4) + b"hi")
        received = [identifier for identifier, _ in await drain_until(bob, lambda p: [i for i, _ in p].count(538) >= 5)]
        answers = [body for identifier, body in await drain_until(alice, lambda p: [i for i, _ in p].count(537) >= 12) if identifier == 537]
        self.assertEqual(received.count(538), 5)
        self.assertEqual(answers.count(b""), 7)
        alice.close()
        bob.close()

    async def test_mail_letter_and_inbox_at_login(self):
        name = lambda text: text.encode().ljust(20, b"\0")
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        letter = lambda to, text: (bytes((1,)) + name("Alicia") + name(to) + bytes(40) + struct.pack("<H", len(text)) + text
                                   + b"\x00" + bytes(5))
        # Carta a Roberto conectado: 528 = 1 a quien envia y el 526 en caliente (es el aviso) a quien recibe.
        await alice.send(527, letter("roberto", b"Hola!"))
        self.assertEqual(await alice.receive(), (528, b"\x01"))
        identifier, body = await bob.receive()
        self.assertEqual(identifier, 526)
        mail_id, kind, sender, receiver, state = struct.unpack_from("<QB20s20sB", body)
        self.assertEqual((kind, sender.rstrip(b"\0"), receiver.rstrip(b"\0"), state), (1, b"Alicia", b"Roberto", 2))
        self.assertEqual(body[50 + 14 + 40:], struct.pack("<H", 5) + b"Hola!" + bytes(8))
        await alice.send(527, letter("Nadie", b"?"))
        self.assertEqual(await alice.receive(), (528, b"\x02"))
        # Leido (530) y despues, al entrar en el mensajero, el buzon llega con el estado 1.
        await bob.send(530, struct.pack("<Q", mail_id))
        await bob.send(500, b"\x01")
        packets = await drain(bob)
        mails = [body for identifier, body in packets if identifier == 526]
        self.assertEqual([(struct.unpack_from("<Q", m)[0], m[49]) for m in mails], [(mail_id, 1)])
        # 529 lo borra y 531 sobre un correo que no existe responde igual (el cliente espera el 532).
        await bob.send(529, struct.pack("<Q", mail_id))
        await bob.send(531, struct.pack("<Q", mail_id))
        self.assertEqual(await bob.receive(), (532, struct.pack("<BIBIBQB", 0, 0, 0xFF, 0, 0, 0, 1)))
        self.assertEqual(self.server.mail.inbox(self.bob), [])
        alice.close()
        bob.close()

    async def test_messenger_friends_whisper_profile_and_block(self):
        name = lambda text: text.encode().ljust(20, b"\0")
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        # Entrada al mensajero: maximo de amigos, los cuatro grupos de sistema y lista vacia.
        await alice.send(500, b"\x01")
        packets = await drain(alice)
        self.assertEqual([p[0] for p in packets], [502, 504, 505])
        self.assertEqual(struct.unpack_from("<I", packets[0][1])[0], 100)
        self.assertEqual(packets[1][1][0], 4)
        self.assertEqual(packets[2][1], b"\x00")
        # Solicitud de amistad por nombre (sin distinguir mayusculas) y aceptacion.
        await alice.send(517, name("roberto"))
        self.assertEqual(await alice.receive(), (518, struct.pack("<BIB", 1, self.bob, 0)))
        self.assertEqual(await bob.receive(), (519, struct.pack("<I", self.alice) + name("Alicia") + b"\x00"))
        await alice.send(517, name("Roberto"))
        self.assertEqual((await alice.receive())[1][0], 4)       # ya solicitado
        await alice.send(517, name("Nadie"))
        self.assertEqual((await alice.receive())[1][0], 2)       # no existe
        await bob.send(520, struct.pack("<I", self.alice))
        self.assertEqual(await bob.receive(), (521, b"\x01"))
        self.assertEqual(await bob.receive(), (506, struct.pack("<I", self.alice)))
        self.assertEqual(await alice.receive(), (522, struct.pack("<I", self.bob)))
        # Al volver a entrar, Bob aparece en el grupo 3 y conectado.
        await alice.send(500, b"\x00")
        packets = dict(await drain(alice))
        self.assertEqual(packets[505][0], 1)
        self.assertEqual(struct.unpack_from("<I", packets[505], 1 + 41)[0], 3)
        self.assertEqual(packets[506], struct.pack("<I", self.bob))
        await drain(bob)
        # Susurro: el remitente siempre es el personaje real, aunque el paquete diga otro.
        text = "hola".encode()
        await alice.send(536, name("Falso") + b"\x01" + name("Roberto") + bytes(4) + bytes((len(text),)) + text)
        self.assertEqual(await alice.receive(), (537, b"\x01"))
        whisper = await bob.receive()
        self.assertEqual((whisper[0], whisper[1][:20], whisper[1][45:]), (538, name("Alicia"), text))
        # Perfil del diario (555) visible para otros en 554.
        # Fondo 7 comprado por Alicia; 8 y 9 no son suyos y se guardan como 0 (los dibuja el cliente de Bob).
        self.server.characters.connection.execute("INSERT INTO character_shop_items VALUES (2000123, ?, 1, 7, 0, 0, 0, 0, 'beat', 1)", (self.alice,))
        profile = b"Me gusta bailar".ljust(100, b"\0") + b"2001-02-03".ljust(19, b"\0") + struct.pack("<3I", 7, 8, 9)
        await alice.send(555, profile)
        await bob.send(553, b"\x00" + name("Alicia"))
        identifier, info = await bob.receive()
        self.assertEqual((identifier, info[58:73], info[319:329]), (554, b"Me gusta bailar", b"2001-02-03"))
        self.assertEqual(struct.unpack_from("<3I", info, 367), (7, 0, 0))
        # Grupo propio: crear, mover al amigo, renombrar y borrar (vuelve al grupo 3).
        await alice.send(508, name("Baile"))
        self.assertEqual(await alice.receive(), (509, struct.pack("<BI", 1, 4)))
        await alice.send(514, struct.pack("<II", self.bob, 4))
        self.assertEqual(await alice.receive(), (515, b"\x01"))
        await alice.send(512, struct.pack("<I", 3) + name("X"))
        self.assertEqual(await alice.receive(), (513, b"\x00"))  # los grupos de sistema no se renombran
        await alice.send(510, struct.pack("<I", 4))
        self.assertEqual(await alice.receive(), (511, b"\x01"))
        self.assertEqual(self.server.messenger.relation(self.alice, self.bob), 3)
        # Borrar y bloquear: Bob deja de recibir susurros de Alicia.
        await bob.send(516, struct.pack("<I", self.alice))
        self.assertEqual(await alice.receive(), (507, struct.pack("<I", self.bob)))
        await bob.send(566, name("Alicia"))
        self.assertEqual(await bob.receive(), (567, struct.pack("<BI", 1, self.alice) + name("Alicia") + b"\x00"))
        await drain(alice)
        await alice.send(536, name("Alicia") + b"\x01" + name("Roberto") + bytes(4) + bytes((len(text),)) + text)
        self.assertEqual(await alice.receive(), (537, b"\x02"))
        await bob.send(564, b"")
        self.assertEqual(await bob.receive(), (565, b"\x01" + struct.pack("<I", self.alice) + name("Alicia") + b"\x00"))
        await bob.send(568, name("Alicia"))
        self.assertEqual(await bob.receive(), (569, b"\x01" + name("Alicia")))
        alice.close()
        bob.close()

    async def test_couple_proposal_diary_pendant_and_breakup(self):
        name = lambda text: text.encode().ljust(20, b"\0")
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        # Sin pareja: nivel 0 y diario vacio.
        await alice.send(2007, b"")
        self.assertEqual(await alice.receive(), (2008, b"\x00"))
        await alice.send(272, b"\x05" + name("Alicia"))
        self.assertEqual(await alice.receive(), (273, b"\x05\x00"))
        # Una respuesta sin propuesta previa es un error para los dos.
        await bob.send(272, b"\x02\x01" + struct.pack("<I", self.alice) + name("Alicia") + struct.pack("<I", self.bob) + name("Roberto"))
        self.assertEqual((await bob.receive())[1][:2], b"\x02\x06")
        await drain(alice)
        # Propuesta: Bob recibe 273/1 con los dos jugadores.
        await alice.send(272, b"\x01" + struct.pack("<I", self.bob) + name("Roberto"))
        pair = struct.pack("<I", self.alice) + name("Alicia") + struct.pack("<I", self.bob) + name("Roberto")
        self.assertEqual(await bob.receive(), (273, b"\x01" + pair))
        # Acepta (1 = si, 2 = no): los dos reciben resultado 1 con el indice de la pareja (54 bytes),
        # pareja creada y nivel 1.
        await bob.send(272, b"\x02\x01" + pair)
        for client in (alice, bob):
            answer = await client.receive()
            couple_index = self.server.couples.couple_of(self.alice)["idx"]
            self.assertEqual(answer, (273, b"\x02\x01" + struct.pack("<I", couple_index) + pair))
            identifier, created = await client.receive()
            self.assertEqual((identifier, created[0], created[5:]), (273, 0x0C, struct.pack("<II", self.alice, self.bob)))
            self.assertEqual(await client.receive(), (2008, b"\x01"))
            # Inventario de pareja con los cuatro basicos (joya, pose, fondo, skin) y el cierre.
            identifier, inventory = await client.receive()
            self.assertEqual((identifier, inventory[:3], len(inventory)), (273, b"\x07\x01\x04", 3 + 4 * 29))
            self.assertEqual([struct.unpack_from("<I", inventory, 3 + 29 * i + 4)[0] for i in range(4)], [1, 2, 3, 4])
            self.assertEqual(await client.receive(), (273, b"\x07\x01\x00"))
        await alice.send(272, b"\x07")
        self.assertEqual([body[:3] for _, body in await drain(alice)], [b"\x07\x01\x04", b"\x07\x01\x00"])
        # Diario de pareja: 493 bytes con nivel, mensaje y los dos miembros.
        message = b"Juntos".ljust(250, b"\0")
        await alice.send(272, b"\x06" + bytes(32) + struct.pack("<IB", 0, 0) + message)
        self.assertEqual(await alice.receive(), (273, b"\x06\x01"))
        await bob.send(272, b"\x05" + name("Alicia"))
        identifier, info = await bob.receive()
        self.assertEqual((identifier, len(info), info[:2], info[34], info[125:131]), (273, 493, b"\x05\x01", 1, b"Juntos"))
        # Sin decoraciones elegidas van las basicas (pose, fondo, skin, joya): con 0 el cliente se cierra.
        self.assertEqual(struct.unpack_from("<4I", info, 6), (2, 3, 4, 1))
        self.assertEqual(struct.unpack_from("<I", info, 61)[0], 0)   # nivel del arbol del amor, no una fecha
        self.assertEqual((struct.unpack_from("<I", info, 375)[0], info[379:386], struct.unpack_from("<I", info, 434)[0]), (self.alice, b"Alicia\0", self.bob))
        # Diario de pareja de un nombre que no existe: sin datos, no el propio.
        await bob.send(272, b"\x05" + name("Nadie"))
        self.assertEqual(await bob.receive(), (273, b"\x05\x00"))
        # Una segunda propuesta con pareja ya formada es un error.
        await alice.send(272, b"\x01" + struct.pack("<I", self.bob) + name("Roberto"))
        self.assertEqual((await alice.receive())[1][:2], b"\x02\x06")
        # Colgante del destino: lo que se guarda con 269 vuelve en 271.
        answers = struct.pack("<30I", *range(1, 31))
        await alice.send(269, b"\x01\x01\x17\x00" + answers)
        await alice.send(269, b"\x02\x02\x12\x1e" + answers)
        await bob.send(270, b"\x01" + struct.pack("<I", self.alice))
        self.assertEqual(await bob.receive(), (271, b"\x01" + struct.pack("<I", self.alice) + b"\x01\x01\x17" + answers))
        await bob.send(270, b"\x02" + struct.pack("<I", self.alice))
        self.assertEqual(await bob.receive(), (271, b"\x02" + struct.pack("<I", self.alice) + b"\x01\x02\x12\x1e" + answers))
        # Ruptura inmediata: confirmacion, aviso al otro, pareja destruida y nivel 0.
        await bob.send(272, b"\x0b")
        self.assertEqual(await bob.receive(), (273, b"\x0b\x01"))
        self.assertEqual(await alice.receive(), (273, b"\x0b\x01"))
        destroyed = struct.pack("<II", self.alice, self.bob)
        for client in (bob, alice):
            identifier, body = await client.receive()
            self.assertEqual((identifier, body[0], body[5:]), (273, 0x0D, destroyed))
            self.assertEqual(await client.receive(), (2008, b"\x00"))
        self.assertIsNone(self.server.couples.couple_of(self.alice))
        alice.close()
        bob.close()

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

    async def test_repeated_login_keeps_account_and_mute(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        for index in range(6):
            await alice.send(47, chat(f"msg {index}"))
        await drain(alice)
        # Un segundo login en la misma conexion se ignora: no cambia la cuenta ni quita el silencio.
        await alice.send(5, b"alice\0")
        await alice.send(1, b"\x00\x01")
        await alice.send(47, chat("otra vez"))
        self.assertEqual(await drain(alice), [])
        self.assertIn(self.alice, self.server.lobby.members)
        # Al salir no queda ningun jugador fantasma en el lobby.
        alice.close()
        await asyncio.sleep(0.3)
        self.assertNotIn(self.alice, self.server.lobby.members)

    async def test_login_server_refuses_game_packets(self):
        client, _ = await self.login_as("alice", "secret1")
        # El chat del lobby solo existe en el game server, donde se registra a los conectados.
        await client.send(47, chat("hola"))
        with self.assertRaises((asyncio.IncompleteReadError, ConnectionError)):
            await asyncio.wait_for(read_packet(client.reader, client.codec), 3)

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


class FakeCatalog:
    entries = {"0:100": {}, "0:200": {}}

    def get(self, kind, identifier):
        return None


def create_room_body(name=b"Sala de prueba", mode=1, password=bytes(8), theme_id=0):
    return bytes((len(name),)) + name + bytes((mode, 0)) + password + struct.pack("<I", theme_id)


TEST_JOIN = 0x7F00


async def drain(client, wait=0.3):
    packets = []
    try:
        while True:
            packets.append(await asyncio.wait_for(read_packet(client.reader, client.codec), wait))
    except asyncio.TimeoutError:
        return packets


async def drain_until(client, done, timeout=5.0):
    """Lee hasta que done(paquetes) se cumple (o pasa timeout) y despues lo que llegue en 0,3 s.
    drain solo deja de leer tras 0,3 s sin paquetes: con el PC cargado (juegos abiertos) el servidor
    puede tardar mas y la prueba fallaba sin que nada estuviera mal."""
    packets = []
    deadline = time.monotonic() + timeout
    while not done(packets) and time.monotonic() < deadline:
        try:
            packets.append(await asyncio.wait_for(read_packet(client.reader, client.codec), max(0.01, deadline - time.monotonic())))
        except asyncio.TimeoutError:
            break
    return packets + await drain(client)


async def wait_for_condition(condition, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    return condition()


class RoomTests(LobbyTests):
    """Salas con varios jugadores. El paquete de entrada aun no esta capturado: se usa uno de prueba."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        songs = Path(self.directory.name) / "songs.json"
        songs.write_text(json.dumps([{"ID": 100, "BPM": 120, "Second": 90, "StartDelayTime": 0},
                                     {"ID": 200, "BPM": 140, "Second": 80, "StartDelayTime": 0}]), encoding="utf-8")
        self.server.songs_path = songs
        self.server.music_catalog = FakeCatalog()
        self.server.room_stage = "full"
        self.server.modes = {**self.server.modes, TEST_JOIN: 1}  # identificador de prueba, cifrado RC4
        patches = [mock.patch("servidor.juego.bots.validate_settings", lambda value: {"count": 0, "profiles": []}),
                   mock.patch.object(rooms, "CS_JOIN_ROOM", TEST_JOIN),
                   mock.patch.object(rooms, "FINISH_GRACE_S", 0.5),
                   mock.patch.object(rooms, "MIN_REWARD_S", 0)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    # Las pruebas del lobby ya corren en LobbyTests.
    test_lobby_chat_reaches_other_players = test_players_in_a_room_do_not_get_lobby_chat = None
    test_chat_antispam = test_channel_occupancy_and_departure = test_profile_of_another_player = None
    test_messenger_friends_whisper_profile_and_block = test_lobby_requests_captured_from_real_client = None
    test_couple_proposal_diary_pendant_and_breakup = None
    test_repeated_login_keeps_account_and_mute = test_login_server_refuses_game_packets = None

    async def two_players_in_a_room(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body())
        created = [identifier for identifier, _ in await drain(alice)]
        self.assertEqual(created[:4], [26, 34, 86, 39])
        await bob.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
        joined = await drain(bob)
        announced = await drain(alice)
        return alice, bob, joined, announced

    async def test_ride_handgrip_garden_and_emote_text(self):
        alice, bob, _, _ = await self.two_players_in_a_room()
        # 2011 -> 2012 a toda la sala, solo si los dos estan en ella.
        ride = struct.pack("<BII", 1, self.alice, self.bob)
        await alice.send(2011, ride)
        self.assertEqual(await alice.receive(), (2012, ride))
        self.assertEqual(await bob.receive(), (2012, ride))
        await alice.send(2011, struct.pack("<BII", 1, self.alice, 999))
        await alice.send(2011, struct.pack("<BII", 1, self.bob, self.alice))  # sub 1 solo con la propia cuenta
        self.assertEqual(await drain(alice), [])
        # 2038 sub 2 -> 2039 a toda la sala.
        grip = bytes.fromhex("020c00000000da5f520000")
        await bob.send(2038, grip)
        self.assertEqual(await alice.receive(), (2039, grip))
        self.assertEqual(await bob.receive(), (2039, grip))
        # 2034 -> 2035 solo a quien lo pide (libera el candado del jardin).
        await alice.send(2034, struct.pack("<BI", 1, 999))  # jardin de alguien que no existe
        self.assertEqual(await drain(alice), [(2035, b"\x00")])
        self.assertEqual(await drain(bob), [])
        # 98 -> 99 (longitud | texto) a toda la sala, tambien al emisor.
        text = b"Alicia saluda a Roberto"
        await alice.send(98, bytes((0, len(text))) + text)
        self.assertEqual(await alice.receive(), (99, bytes((len(text),)) + text))
        self.assertEqual(await bob.receive(), (99, bytes((len(text),)) + text))
        await alice.send(98, bytes((0, 50)) + text)  # longitud que no cuadra
        self.assertEqual(await drain(alice), [])
        alice.close()
        bob.close()

    async def test_join_shows_everyone_to_everyone(self):
        alice, bob, joined, announced = await self.two_players_in_a_room()
        identifiers = [identifier for identifier, _ in joined]
        self.assertEqual(joined[0], (29, b"\x01"))
        self.assertEqual(identifiers[1], 39)
        self.assertEqual(struct.unpack_from("<I", joined[1][1], 1)[0], 1)
        players = [body for identifier, body in joined if identifier == 34]
        self.assertEqual([struct.unpack_from("<I", body)[0] for body in players], [self.alice, self.bob])
        self.assertEqual([body[4] for body in players], [0, 1])
        self.assertIn(86, identifiers)
        self.assertEqual(identifiers.count(69), 2)
        self.assertEqual([identifier for identifier, _ in announced], [34, 41])
        self.assertEqual(announced[0][1][16:23], b"Roberto")
        self.assertEqual(self.server.rooms.listing()[0]["players"], 2)
        alice.close()
        bob.close()

    async def test_room_chat_start_scores_and_shared_results(self):
        alice, bob, _, _ = await self.two_players_in_a_room()
        await bob.send(47, chat("listo"))
        for client in (alice, bob):
            identifier, body = await client.receive()
            self.assertEqual(identifier, 48)
            self.assertEqual(body[3:10], b"Roberto")
        # Solo el dueño puede empezar.
        await bob.send(42, b"")
        self.assertEqual(await drain(bob), [])
        await alice.send(42, b"")
        for client in (alice, bob):
            self.assertEqual(await drain(client), [(43, b"\x01"), (44, b"")])
        seeds = []
        for client in (alice, bob):
            await client.send(70, b"")
            seeds.append(await client.receive())
        self.assertEqual(seeds[0], seeds[1])
        await alice.send(72, struct.pack("<I", 1000) + bytes(14))
        own, seen = await alice.receive(), await bob.receive()
        self.assertEqual(own, seen)
        self.assertEqual((own[0], own[1][0], struct.unpack_from("<I", own[1], 1)[0]), (73, 0, 1000))
        await bob.send(72, struct.pack("<I", 500) + bytes(14))
        own = await bob.receive()
        self.assertEqual((own[1][0], struct.unpack_from("<I", own[1], 1)[0]), (1, 500))
        await alice.receive()
        # Resultados cuando terminan los dos, iguales para ambos.
        await alice.send(80, b"")
        self.assertEqual(await drain(alice), [])
        await bob.send(80, b"")
        results = [await client.receive() for client in (alice, bob)]
        self.assertEqual(results[0], results[1])
        identifier, body = results[0]
        self.assertEqual((identifier, body[26]), (81, 2))
        records = [body[27 + 78 * i:27 + 78 * (i + 1)] for i in range(2)]
        self.assertEqual([(r[0], struct.unpack_from("<I", r, 1)[0]) for r in records], [(0, 1000), (1, 500)])
        saved = self.server.characters.connection.execute("SELECT account, score FROM match_results ORDER BY account").fetchall()
        self.assertEqual(saved, [(self.alice, 1000), (self.bob, 500)])
        alice.close()
        bob.close()

    async def test_secret_friend_gauge_points_and_reward(self):
        alice, bob, _, _ = await self.two_players_in_a_room()
        # Cada uno mira su propio diario: los dos unicos personajes quedan emparejados entre si.
        for client, account in ((alice, self.alice), (bob, self.bob)):
            await client.send(292, struct.pack("<BI", 1, account))
            self.assertEqual(await client.receive(), (293, struct.pack("<BIBBHH", 1, account, 0, 1, 0, 30)))
        self.assertEqual(self.server.manito.partner(self.alice), self.bob)
        # Diario de otro jugador: se responde con su medidor y su cuenta.
        await alice.send(292, struct.pack("<BI", 1, self.bob))
        self.assertEqual((await alice.receive())[1][:5], struct.pack("<BI", 1, self.bob))
        # Una partida juntos: tras los resultados, aviso de puntos (selector 3) para ambos.
        await alice.send(42, b"")
        await drain(alice)
        await drain(bob)
        for client in (alice, bob):
            await client.send(80, b"")
        for client in (alice, bob):
            packets = await drain(client)
            self.assertEqual([p[0] for p in packets], [81, 293])
            self.assertEqual(packets[1][1], struct.pack("<BBHHH", 3, 0, 10, 0, 0))
        # Medidor sin llenar: el premio se rechaza.
        await alice.send(292, b"\x02\x00")
        self.assertEqual(await alice.receive(), (293, b"\x02\x00"))
        # Medidor lleno: siguiente nivel y el oro llega por correo (el aviso del juego dice que se mire el buzon).
        self.server.manito.connection.execute("UPDATE manito SET points = 30 WHERE account = ?", (self.alice,))
        await alice.send(292, b"\x02\x00")
        self.assertEqual(await alice.receive(), (293, struct.pack("<BBBHH", 2, 1, 2, 0, 40)))
        identifier, notice = await alice.receive()
        self.assertEqual((identifier, struct.unpack_from("<II", notice, len(notice) - 8)), (526, (0, 1000)))
        await alice.send(138, notice[:8] + bytes(4))
        self.assertEqual(await alice.receive(), (139, struct.pack("<BBII", 1, 0, 1000, 1000)))
        self.assertEqual((await alice.receive())[0], 136)
        # Nivel 5: el accesorio FootHold elegido, segun el genero del personaje.
        self.server.manito.connection.execute("UPDATE manito SET level = 5, points = 70 WHERE account = ?", (self.alice,))
        await alice.send(292, b"\x02\x03")
        self.assertEqual(await alice.receive(), (293, struct.pack("<BBBHH", 2, 1, 5, 0, 70)))
        identifier, notice = await alice.receive()
        self.assertEqual(identifier, 526)
        self.assertIn(struct.unpack_from("<II", notice, len(notice) - 8), [(7, 1455), (7, 1465)])
        alice.close()
        bob.close()

    async def test_couple_party_mode_pairs_and_scores(self):
        # Fiesta de parejas (modo 3): parejas 1..4 de dos jugadores, 148 con el marcador de la pareja.
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body(mode=3))
        self.assertIn((112, bytes((0, 1))), await drain(alice))
        await bob.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
        joined = await drain(bob)
        self.assertIn((112, bytes((0, 1))), joined)
        self.assertIn((112, bytes((1, 1))), joined)
        self.assertIn((112, bytes((1, 1))), await drain(alice))
        # Roberto se pasa a la pareja 3: la 1 queda a medias y no se puede empezar.
        await bob.send(111, b"\x03")
        for client in (alice, bob):
            self.assertEqual(await drain(client), [(112, bytes((1, 3)))])
        await alice.send(42, b"")
        self.assertEqual(await drain(alice), [(43, b"\x02")])
        await bob.send(111, b"\x05")
        self.assertEqual(await drain(bob), [])
        await bob.send(111, b"\x01")
        await drain(alice)
        await drain(bob)
        await alice.send(42, b"")
        self.assertEqual([i for i, _ in await drain(alice, 1.5)][:2], [43, 44])
        await drain(bob, 1.5)
        note = struct.pack("<HIHBf", 7, 99, 2, 4, 0.5)
        await bob.send(147, note)
        expected = struct.pack("<HB", 7, 1) + struct.pack("<BIHh", 1, 99, 3, 0) + b"\x01\x01" + struct.pack("<I", 99) + note[6:]
        for client in (alice, bob):
            self.assertEqual(await client.receive(), (148, expected))
        await alice.send(147, struct.pack("<HIHBf", 8, 50, 1, 3, 0.5))
        identifier, body = await bob.receive()
        self.assertEqual(struct.unpack_from("<HBBIHhBBI", body), (8, 1, 1, 149, 5, 0, 1, 0, 50))
        await alice.receive()
        for client in (alice, bob):
            await client.send(80, b"")
        results = [body for identifier, body in await drain(alice) if identifier == 81][0]
        self.assertEqual([struct.unpack_from("<BI", results, 27 + 78 * i) for i in range(2)], [(0, 50), (1, 99)])
        alice.close()
        bob.close()

    async def pair_room(self, mode):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body(mode=mode))
        await drain(alice)
        await bob.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
        await drain(bob)
        await drain(alice)
        await alice.send(42, b"")
        self.assertEqual([i for i, _ in await drain(alice, 1.5)][:2], [43, 44])
        await drain(bob, 1.5)
        return alice, bob

    async def test_couple_beat_pang_pang_groups_the_pair(self):
        # Parejas al ataque (15): 186 de 20 bytes -> un 187 con los dos de la pareja en la misma nota.
        alice, bob = await self.pair_room(15)
        attack = lambda note, value, judge, beat: struct.pack("<HBIHHHBfH", 15, 1, value, 0, 2, note, judge, 0.5, beat)
        for note in range(4):
            await bob.send(186, attack(note, 100, 4, 10))
            await alice.send(186, attack(note, 50, 4, 0))
            body = (await bob.receive())[1]
            self.assertEqual((await alice.receive())[1], body)
            head = struct.unpack_from("<HBHBBIBB", body)
            self.assertEqual(head[:6], (15, 1, note, 1, 1, 150 * (note + 1)))
            # Con 7 WOW de la pareja empieza el tiempo de Beat (estado 1).
            self.assertEqual(head[6], 1 if note == 3 else 0)
            self.assertEqual(head[7], 2)
            records = [struct.unpack_from("<BIHHBfH", body, 13 + 16 * i) for i in range(2)]
            self.assertEqual([(r[0], r[1], r[6]) for r in records], [(0, 50 * (note + 1), 0), (1, 100 * (note + 1), 10 * (note + 1))])
        # Si el compañero no juega la nota, la jugada sale sola a los 0,3 s.
        await bob.send(186, attack(9, 100, 3, 0))
        identifier, body = await bob.receive()
        # Sigue el tiempo de Beat (estado 1) y va solo él (n2 = 1).
        self.assertEqual((identifier, body[11], body[12]), (187, 1, 1))
        for client in (alice, bob):
            await client.send(80, b"")
        results = [body for identifier, body in await drain(alice) if identifier == 81][0]
        self.assertEqual([struct.unpack_from("<BI", results, 27 + 78 * i) for i in range(2)], [(0, 200), (1, 500)])
        alice.close()
        bob.close()

    async def test_jump_jump_solo_and_in_pairs(self):
        # Salta salta (19): se puede jugar solo; en pareja los dos saltos van juntos (c = 2).
        alice = await self.enter("alice", "secret1", "Alicia")
        await alice.send(25, create_room_body(mode=19))
        await drain(alice)
        await alice.send(42, b"")
        self.assertEqual([i for i, _ in await drain(alice, 1.5)][:2], [43, 44])
        jump = lambda ok: struct.pack("<HBHHBfB", 19, 1, 0x125 if ok else 0x133, 0, ok, 0.0, 1)
        await alice.send(186, jump(1))
        self.assertEqual(await alice.receive(), (187, struct.pack("<HBHBBBIHB", 19, 1, 0, 1, 1, 1, 100, 1, 1) + struct.pack("<BH", 0, 0x125) + bytes(4)))
        await alice.send(80, b"")
        await drain(alice)
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await bob.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
        self.assertIn((112, bytes((1, 1))), await drain(bob))
        await drain(alice)
        await alice.send(42, b"")
        self.assertEqual([i for i, _ in await drain(alice, 1.5)][:2], [43, 44])
        await drain(bob, 1.5)
        await alice.send(186, jump(1))
        await bob.send(186, jump(1))
        identifier, body = await alice.receive()
        self.assertEqual(struct.unpack_from("<HBHBBBIHB", body), (19, 1, 0, 1, 1, 2, 200, 1, 2))
        self.assertEqual((await bob.receive())[1], body)
        alice.close()
        bob.close()

    async def test_score_relay_modes(self):
        # Modos cuyo 187/154 es lo que manda el cliente con el puesto delante y el total acumulado.
        alice = await self.enter("alice", "secret1", "Alicia")
        cases = {
            17: [(struct.pack("<HBIHHfB", 17, 1, 100, 0, 0, 0.0, 1), [(187, struct.pack("<HBBI", 17, 1, 0, 100) + bytes(12))]),
                 (struct.pack("<HBH", 17, 2, 55), [(187, struct.pack("<HBBH", 17, 2, 0, 55))])],
            13: [(struct.pack("<HB", 13, 1), [(187, struct.pack("<HBB", 13, 1, 1))])],
            20: [(struct.pack("<HBB", 20, 2, 1), [(187, struct.pack("<HBBB", 20, 2, 1, 1))]),
                 (struct.pack("<HB", 20, 5), [(187, struct.pack("<HB", 20, 5))]),
                 (struct.pack("<HB", 20, 5), [])],
            # Peldaño invalido (c != a): la escalera responde que no, solo para desbloquear.
            21: [(struct.pack("<HBB5B", 21, 2, 0, 1, 2, 3, 4, 5)[:8], [(187, struct.pack("<HBB", 21, 2, 0))])],
        }
        beat = struct.pack("<HBIHHHBfH", 13, 2, 200, 1, 2, 3, 4, 0.5, 30)
        cases[13].append((beat, [(187, struct.pack("<HBBI", 13, 2, 0, 200) + beat[7:18] + b"\0" + struct.pack("<H", 20))]))
        for mode in (20, 21):
            note = struct.pack("<HBIHhHBf", mode, 1 if mode == 20 else 5, 10, 0, -1, 5, 4, 0.5)
            cases[mode].insert(0, (note, [(187, note[:3] + b"\0" + struct.pack("<I", 10) + note[7:18])]))
        bomb = struct.pack("<IHHHBf", 70, 1, 2, 3, 4, 0.5)
        # La primera nota del 4 tambien saca la bomba (151) para el primer jugador.
        cases[4] = [(None, [(154, b"\0" + struct.pack("<I", 70) + bomb[4:]), (151, bytes((0, 0xFF, 0)) + bytes(5))])]
        for mode, steps in cases.items():
            await alice.send(25, create_room_body(mode=mode))
            await drain(alice)
            await alice.send(42, b"")
            self.assertEqual([i for i, _ in await drain(alice, 1.5)][:2], [43, 44], mode)
            for body, expected in steps:
                await alice.send(186 if body is not None else 153, body if body is not None else bomb)
                self.assertEqual(await drain(alice), expected, mode)
            await alice.send(30, b"")
            await drain(alice)
        alice.close()

    async def test_team_judgement_is_aligned(self):
        # El 135 no lleva el byte de combo del 134: el carril, el juicio y el tiempo van en su sitio.
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body(mode=2))
        await drain(alice)
        await bob.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
        await drain(bob)
        await drain(alice)
        await alice.send(42, b"")
        await drain(alice, 1.5)
        await drain(bob, 1.5)
        await alice.send(134, struct.pack("<IHBhHBfB", 100, 7, 9, 3, 0, 4, 0.5, 1))
        identifier, body = await bob.receive()
        self.assertEqual(identifier, 135)
        fields = struct.unpack("<BIHhHBfIIHHB", body)
        self.assertEqual(fields[:7], (0, 100, 7, 3, 0, 4, 0.5))
        self.assertEqual(fields[-1], 0)
        alice.close()
        bob.close()

    async def test_fam_battle_starts_and_decides_rounds(self):
        # Batalla Fam (22): la cancion arranca con el 187 sub 2 cuando todos estan listos.
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body(mode=22))
        await drain(alice)
        await bob.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
        await drain(bob)
        await drain(alice)
        teams = self.server.rooms.get(1).session.teams
        self.assertEqual(sorted((teams[0], teams[1])), [1, 2])
        await alice.send(42, b"")
        await drain(alice, 1.5)
        await drain(bob, 1.5)
        await alice.send(186, struct.pack("<HB", 22, 2))
        self.assertEqual(await drain(alice), [])
        await bob.send(186, struct.pack("<HB", 22, 2))
        for client in (alice, bob):
            self.assertEqual(await client.receive(), (187, struct.pack("<HB", 22, 2)))
        for client, value in ((alice, 100), (bob, 50)):
            await client.send(186, struct.pack("<HBIhhHBf", 22, 3, value, 0, -1, 0, 4, 0.5))
            for other in (alice, bob):
                identifier, body = await other.receive()
                self.assertEqual(body[:3], struct.pack("<HB", 22, 3))
        for client in (alice, bob):
            await client.send(186, struct.pack("<HB", 22, 4))
        winner = teams[0]
        wins = (1, 0) if winner == 1 else (0, 1)
        for client in (alice, bob):
            self.assertEqual(await client.receive(), (187, struct.pack("<HBBBB", 22, 4, winner, *wins)))
        alice.close()
        bob.close()

    async def started_room(self, mode, players=1):
        names = [("alice", "secret1", "Alicia"), ("bob_2", "secret2", "Roberto")][:players]
        clients = [await self.enter(*name) for name in names]
        await clients[0].send(25, create_room_body(mode=mode))
        await drain(clients[0])
        for client in clients[1:]:
            await client.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
            await drain(client)
            await drain(clients[0])
        await clients[0].send(42, b"")
        self.assertEqual([i for i, _ in await drain(clients[0], 1.5)][:2], [43, 44], mode)
        for client in clients[1:]:
            await drain(client, 1.5)
        return clients

    async def test_second_batch_solo_modes(self):
        # Torneo (27), Capturar WOW (23), Titulo arriba (14) y los subcomandos 4/5 del monstruo (30).
        alice, = await self.started_room(27)
        await alice.send(283, b"\x02\x01\x00")
        self.assertEqual(await alice.receive(), (284, b"\x02\x01\x01\x00"))
        await alice.send(186, struct.pack("<HBIHHBf", 27, 1, 100, 0, 0, 4, 0.5))
        identifier, body = await alice.receive()
        mode, sub, players, balance, npc, npc_judge, count = struct.unpack_from("<HBIBIBB", body)
        self.assertEqual((identifier, mode, sub, players, count, len(body)), (187, 27, 1, 100, 1, 28))
        self.assertTrue(1 <= balance <= 100 and npc_judge in range(5))
        self.assertEqual(struct.unpack_from("<BI", body, 14), (0, 100))
        await alice.send(186, struct.pack("<HBIHHBfH", 27, 1, 50, 1, 1, 3, 1.0, 0))
        identifier2, body2 = await alice.receive()
        self.assertEqual((identifier2, len(body2), struct.unpack_from("<BI", body2, 14)), (187, 28, (0, 150)))
        alice.close()

    async def test_wow_fighter_title_and_monster_subcommands(self):
        alice, = await self.started_room(23)
        await alice.send(89, b"")
        r90, intro = await alice.receive(), await alice.receive()
        self.assertEqual(r90, (90, bytes(4)))
        self.assertEqual(intro[0], 187)
        self.assertEqual(struct.unpack_from("<Hi", intro[1], 22), (room_runtime.STARS_START, 0))
        note = struct.pack("<HBIHBHHBfB", 23, 1, 10, 0, 0, 0xFFFF, 0, 4, 0.5, 0)
        await alice.send(186, note)
        self.assertEqual(await alice.receive(), (187, struct.pack("<HBBBI", 23, 1, 1, 0, 10) + note[7:20] + struct.pack("<Hi", room_runtime.STARS_START, 0)))
        await alice.send(30, b"")
        await drain(alice)
        await alice.send(25, create_room_body(mode=14))
        await drain(alice)
        await alice.send(42, b"")
        await drain(alice, 1.5)
        await alice.send(186, struct.pack("<HB", 14, 1))
        identifier, body = await alice.receive()
        self.assertEqual(body[:3], struct.pack("<HB", 14, 1))
        title_id = struct.unpack_from("<I", body, 3)[0]
        self.assertIn(title_id, range(1, 190))
        note = struct.pack("<HBIHHHBf", 14, 2, 5, 0, 1, 2, 4, 0.5)
        for step in (1, 2, 3):
            await alice.send(186, note)
            expected_points = 1 if step == 3 else 0
            expected_marca = bytes((1 if step == 3 else 0,))
            self.assertEqual(await alice.receive(), (187, struct.pack("<HBBI", 14, 2, 0, 5 * step) + note[7:18] + expected_marca + struct.pack("<H", expected_points)))
        await alice.send(186, struct.pack("<HBB", 14, 3, 0))
        self.assertEqual(await alice.receive(), (187, struct.pack("<HBB", 14, 3, 0)))
        await alice.send(186, struct.pack("<HBB", 14, 3, 0))
        self.assertEqual(await drain(alice), [])
        await alice.send(80, b"")
        packets = await drain(alice)
        # El voto a uno mismo se acepta pero no cuenta: no hay ganador ni titulo guardado.
        self.assertEqual([i for i, _ in packets][:2], [187, 81])
        self.assertEqual(packets[0][1], struct.pack("<HBB", 14, 4, 0xFF))
        self.assertEqual(self.server.characters.titles(self.alice), ((0, 0, 0), 0))
        # Con un ganador real se guarda el titulo y el 34 va antes del 187 sub 4 (que no se cambia).
        winner = rooms.Seat(self.alice, 0, None, b"Alicia", self.server.characters.current_appearance(self.alice), 1, 1)
        fake_room = types.SimpleNamespace(session=types.SimpleNamespace(mode=14, mode_state={"title": title_id}), seats={0: winner},
                                    on_title_award=self.server.award_title)
        awarded = rooms.Room._apply_title_award(fake_room, [(187, struct.pack("<HBB", 14, 4, 0))])
        self.assertEqual([i for i, _ in awarded], [34, 187])
        self.assertEqual(struct.unpack_from("<3IB", awarded[0][1], 56), (0, 0, title_id, 0))
        self.assertEqual(awarded[1][1], struct.pack("<HBB", 14, 4, 0))
        self.assertEqual(struct.unpack_from("<3IB", self.server.characters.detail(self.alice), 66), (0, 0, title_id, 0))
        # Llenar los 3 huecos (0, T1, T2) -> (T1, T2, T3) y comprobar limite + objetos de tienda 16/17/19.
        self.assertTrue(self.server.characters.grant_title(12, self.alice))
        self.assertTrue(self.server.characters.grant_title(25, self.alice))
        self.assertFalse(self.server.characters.grant_title(33, self.alice))
        self.assertEqual(self.server.characters.titles(self.alice), ((title_id, 12, 25), 0))
        from servidor.juego import shop
        for uid, sn in ((1, 17), (2, 19), (3, 16)):
            self.server.characters.connection.execute(
                "INSERT INTO character_shop_items VALUES (?, ?, 8, ?, 1, 0, 0, 0, 'Cash', 1)", (900 + uid, self.alice, sn)
            )
        replies_keep, detail_keep = shop.use_item(self.server.characters, struct.pack("<I", 17), self.alice)
        self.assertEqual(detail_keep["action"], "set_keep_title")
        self.assertEqual(replies_keep[0], (shop.SC_SEND_USEITEM, struct.pack("<IB", 17, 1)))
        self.assertEqual(self.server.characters.titles(self.alice), ((title_id, 12, 25), 1))
        _, _ = shop.use_item(self.server.characters, struct.pack("<I", 19), self.alice)
        self.assertEqual(self.server.characters.titles(self.alice), ((0, title_id, 12), 1))
        _, _ = shop.use_item(self.server.characters, struct.pack("<I", 16), self.alice)
        self.assertEqual(self.server.characters.titles(self.alice), ((0, 0, 0), 2))
        alice.close()

    def give(self, account, beat=0, hearts=0):
        profile = self.server.characters.profile(account)
        profile["beat"], profile["hearts"] = beat, hearts
        self.server.characters.update_profile(profile, account)

    async def test_monster_hit_points_and_cards(self):
        # Derrota al monstruo (30): jefe elegido con 2024/2025, coste en Beat, vida al empezar, daño y
        # ataques en cada registro y cartas de premio siempre entre 1 y 8.
        from servidor.juego import room_runtime
        alice = await self.enter("alice", "secret1", "Alicia")
        await alice.send(25, create_room_body(mode=30))
        await drain(alice)
        await alice.send(2024, b"\x01")
        self.assertEqual(await alice.receive(), (2025, struct.pack("<BHB", 1, 1, 1)))
        await alice.send(2024, struct.pack("<BHB", 2, 2, 3))
        self.assertEqual(await alice.receive(), (2025, struct.pack("<BBHB", 2, 1, 2, 3)))
        await alice.send(2024, struct.pack("<BHB", 2, 9, 1))
        self.assertEqual(await drain(alice), [])
        self.give(self.alice, beat=999)
        await alice.send(42, b"")
        self.assertEqual(await drain(alice), [(2025, bytes((4, 1, 0))), (43, b"\x02")])  # nivel 3 = 1000
        self.give(self.alice, beat=1500)
        with mock.patch.object(room_runtime, "MONSTER_HP", 100), mock.patch.object(room_runtime, "MONSTER_ATTACK_EVERY", (2, 2, 2)):
            await alice.send(42, b"")
            packets = await drain(alice, 1.5)
            self.assertEqual(packets[:3], [(43, b"\x01"), (2025, struct.pack("<BII", 3, 300, 0)), (44, b"")])
            self.assertIn((136, self.server.characters.economic(self.alice)), packets)
            self.assertEqual(self.server.characters.profile(self.alice)["beat"], 500)
            await alice.send(186, struct.pack("<HB", 30, 4) + b"\xff")
            self.assertEqual(await drain(alice), [])  # jefe vivo: no hay cartas
            await alice.send(186, struct.pack("<HBI3xh2xBfB", 30, 1, 40, 2, 4, 0.5, 0))
            identifier, body = await alice.receive()
            self.assertEqual((struct.unpack_from("<II", body, 4 + 22), body[4 + 21], body[4 + 30:]), ((40, 300), 1, b"\0\0"))
            # Segunda nota: toca atacar, pero la nota trae baile -1 y el ataque espera.
            await alice.send(186, struct.pack("<HBI3xh2xBfB", 30, 1, 40, -1, 1, 0.5, 0))
            identifier, body = await alice.receive()
            self.assertEqual((body[4 + 21], body[4 + 30:]), (0, b"\0\0"))
            await alice.send(186, struct.pack("<HBI3xh2xBfB", 30, 1, 40, 3, 4, 0.5, 0))
            identifier, body = await alice.receive()
            self.assertEqual((struct.unpack_from("<II", body, 4 + 22), body[4 + 30:]), ((120, 300), bytes((2, 1, 0))))
            await alice.send(186, struct.pack("<HBI3xh2xBfB", 30, 1, 500, 2, 4, 0.5, 0))
            identifier, body = await alice.receive()
            self.assertEqual((struct.unpack_from("<II", body, 4 + 22), body[4 + 30:]), ((300, 300), b"\0\0"))  # muerto: no ataca
        await alice.send(186, struct.pack("<HBB", 30, 4, 0xFF))
        identifier, body = await alice.receive()
        ok, slot, prize, card, kind = struct.unpack_from("<BBIBB", body, 3)
        self.assertEqual((body[:3], ok, slot, card, kind), (struct.pack("<HB", 30, 4), 1, 0, 1, 1))
        self.assertIn(prize, room_runtime.MONSTER_CARD_BEAT)
        await alice.send(186, struct.pack("<HBB", 30, 5, 7))
        identifier, body = await alice.receive()
        self.assertEqual(body[9], 7)
        self.assertEqual(await drain(alice), [])  # la 1.ª no paga corazones
        alice.close()

    async def test_monster_second_card_costs_hearts(self):
        from servidor.juego import room_runtime
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body(mode=30))
        await drain(alice)
        await bob.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
        await drain(bob)
        await drain(alice)
        self.give(self.alice, beat=100)
        self.give(self.bob, beat=100, hearts=7)
        with mock.patch.object(room_runtime, "MONSTER_HP", 50):
            await alice.send(42, b"")
            await drain(alice, 1.5)
        await drain(bob, 1.5)
        self.assertEqual((self.server.characters.profile(self.alice)["beat"], self.server.characters.profile(self.bob)["beat"]), (0, 0))
        await alice.send(186, struct.pack("<HBI3xh2xBfB", 30, 1, 200, 2, 4, 0.5, 0))
        await drain(alice)
        await drain(bob)
        await bob.send(186, struct.pack("<HBB", 30, 5, 3))
        packets = await drain(bob)
        self.assertEqual([i for i, _ in packets], [187, 136])
        self.assertEqual(self.server.characters.profile(self.bob)["hearts"], 2)
        alice.close()
        bob.close()

    async def test_flower_garden_grow_and_harvest(self):
        from servidor.juego import garden
        alice = await self.enter("alice", "secret1", "Alicia")
        basic = garden.BASIC_SKIN_UID + self.alice
        # El 2033 (ultimo de la respuesta al 15) siempre lleva la piel basica (en uso). La ropa del 15 sale de
        # la instalacion del juego, que no esta en GitHub: se comprueba solo el 2033.
        inventory = self.server.gardens.inventory(self.alice)
        self.assertEqual(inventory[:1 + 10], bytes((1,)) + struct.pack("<II", basic, 1) + b"\0\0")
        self.assertEqual(inventory[17], garden.IN_USE)
        async def ask(*parts):
            await alice.send(2034, b"".join(parts))
            return await drain(alice)
        opened = (await ask(struct.pack("<BI", 1, self.alice)))[0][1]
        self.assertEqual(struct.unpack_from("<BBIBIIBB", opened), (1, 1, self.alice, 1, 0, 1, garden.HELPS_PER_DAY, 56))
        self.assertEqual(len(opened), 17 + 56 * 60)
        self.give(self.alice, beat=100000)
        async def buy(sn):
            await alice.send(104, struct.pack("<BBIBBI", 2, 0x11, sn, 1, 0, 0))
            identifier, body = await alice.receive()
            self.assertEqual((identifier, body[:2]), (105, bytes((1, 0x11))))
            return struct.unpack_from("<I", body, 2)[0]
        pot, seed = await buy(6), await buy(35)
        await alice.send(104, struct.pack("<BBIBBI", 2, 0x11, 1, 1, 0, 0))  # la piel basica no se vende
        self.assertEqual((await alice.receive())[1][0], 2)
        self.assertEqual(await ask(struct.pack("<BBI", 2, 4, pot)), [(2035, b"\x00")])  # hueco 4 cerrado en nivel 1
        self.assertEqual(await ask(struct.pack("<BBI", 2, 0, pot)), [(2035, bytes((1, 2, 0)) + struct.pack("<I", pot))])
        self.assertEqual(await ask(struct.pack("<BBI", 4, 0, seed)), [(2035, bytes((1, 4, 0)) + struct.pack("<I", seed))])
        self.assertEqual(await ask(bytes((6, 0))), [(2035, bytes((1, 6, 0)) + struct.pack("<4H4H", 0, 0, 5, 0, 0, 1, 0, 0))])
        self.assertEqual(await ask(bytes((7, 0, 1))), [(2035, b"\x00")])  # aun no ha crecido
        later = time.time() + 400
        with mock.patch.object(garden, "clock", lambda: later):
            packets = await ask(bytes((7, 0, 1)))
        self.assertEqual([i for i, _ in packets], [2035, 199, 2035, 136])
        harvested = struct.unpack_from("<BBBIIIIIBIB", packets[0][1])
        self.assertEqual(harvested[:9], (1, 7, 1, 2, 100000 - 1300 - 5000 + 4, 3, 1, 0, 0))
        # El 199 de tipo 0x11 quita la semilla cosechada del almacen del cliente.
        self.assertEqual(packets[1], (199, struct.pack("<BBII", 1, 0x11, seed, 100000 - 1300 - 5000 + 4)))
        self.assertEqual(packets[2], (2035, bytes((1, 11))))
        opened = (await ask(struct.pack("<BI", 1, self.alice)))[0][1]
        self.assertEqual(struct.unpack_from("<IIII", opened, 17 + 3), (6, pot, 0, 0))
        # Vender: no lo que esta en uso; la maceta guardada devuelve la mitad.
        await alice.send(198, struct.pack("<BI", 0x11, pot))
        self.assertEqual((await drain(alice))[0][1][0], 0)
        self.assertEqual(await ask(bytes((3, 0))), [(2035, bytes((1, 3, 0)))])
        await alice.send(198, struct.pack("<BI", 0x11, pot))
        packets = await drain(alice)
        self.assertEqual(packets[0], (199, struct.pack("<BBII", 1, 0x11, pot, 100000 - 1300 - 5000 + 4 + 650)))
        self.assertEqual(await ask(struct.pack("<BI", 10, basic)), [(2035, bytes((1, 10)) + struct.pack("<I", basic))])
        self.assertEqual(await ask(bytes((8, 0)) + bytes(5)), [(2035, b"\x00")])  # ayudantes: sin hacer
        alice.close()

    async def test_flower_garden_helpers(self):
        # Roberto visita el jardin de Alicia y pide ayudar; Alicia acepta y al cosechar los dos ganan.
        from servidor.juego import garden
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        self.give(self.alice, beat=100000)
        pot, seed = (self.server.gardens.buy(self.alice, struct.pack("<BBIBBI", 2, 0x11, sn, 1, 0, 0))[1]["uid"] for sn in (6, 35))
        for request in (struct.pack("<BI", 1, self.alice), struct.pack("<BBI", 2, 0, pot), struct.pack("<BBI", 4, 0, seed), bytes((6, 0))):
            await alice.send(2034, request)
            self.assertEqual((await alice.receive())[1][0], 1)
        await bob.send(2034, struct.pack("<BI", 1, self.alice))
        opened = (await bob.receive())[1]
        self.assertEqual(opened[17 + 1], garden.GROWING)
        await bob.send(2034, struct.pack("<BBIB", 8, 0, self.alice, 0))
        self.assertEqual(await bob.receive(), (2035, struct.pack("<BBBI", 1, 8, 0, 0)))
        await bob.receive()  # 136
        name = lambda text: text.encode().ljust(20, b"\0")
        self.assertEqual(await alice.receive(), (2035, struct.pack("<BBBIB20s", 1, 13, 0, self.bob, 1, name("Roberto"))))
        await bob.send(2034, struct.pack("<BBIB", 8, 0, self.alice, 0))  # ya es ayudante
        self.assertEqual(await drain(bob), [(2035, b"\x00")])
        await alice.send(2034, bytes((9, 0, 0)))
        self.assertEqual(await alice.receive(), (2035, bytes((1, 9, 0, 0))))
        self.assertEqual(await bob.receive(), (2035, struct.pack("<BBBBIB20s", 1, 15, 0, 0, self.alice, 0, name("Alicia"))))
        later = time.time() + 400
        with mock.patch.object(garden, "clock", lambda: later):
            await alice.send(2034, bytes((7, 0, 1)))
            self.assertEqual([i for i, _ in await drain(alice)], [2035, 199, 2035, 136])
        self.assertEqual(await bob.receive(), (136, self.server.characters.economic(self.bob)))
        self.assertEqual(self.server.characters.profile(self.bob)["beat"], 2)  # Reward_Helper_Gmoney de la semilla 35
        self.assertEqual(self.server.gardens.garden(self.bob)["exp"], 2)
        alice.close()
        bob.close()

    async def test_ladder_of_destiny(self):
        # Escalera del destino (21): casillas al cargar, peldaños con WOW y resultado una vez por cliente.
        alice, bob = await self.started_room(21, 2)
        session = self.server.rooms.get(1).session
        await alice.send(89, b"")
        packets = await drain(alice)
        self.assertEqual(packets[0], (90, bytes(4)))
        intro = packets[1][1]
        self.assertEqual((packets[1][0], intro[:4]), (187, struct.pack("<HBB", 21, 1, 2)))
        places = dict(zip(intro[4::2], intro[5::2]))
        self.assertEqual(set(places), {0, 1})
        await alice.send(89, b"")
        self.assertEqual(await drain(alice), [(90, bytes(4))])
        rung = struct.pack("<HBB", 21, 2, 0) + (bytes((1, 0, 1, 1)) if session.teams[0] == 1 else bytes((25, 0, 25, 1)))
        await alice.send(186, rung)
        self.assertEqual(await drain(alice), [(187, struct.pack("<HBB", 21, 2, 0))])  # sin WOW
        await alice.send(186, struct.pack("<HBIHHHBfBH", 21, 5, 10, 0, 0, 0, 4, 0.5, 0, 0))
        await drain(alice)
        await drain(bob)
        await alice.send(186, rung)
        self.assertEqual(await alice.receive(), (187, struct.pack("<HBB", 21, 2, 1)))
        alice_rung = await alice.receive()
        bob_rung = await bob.receive()
        self.assertEqual(alice_rung, bob_rung)
        self.assertEqual(alice_rung[0], 187)
        self.assertEqual(alice_rung[1][:9], struct.pack("<HBBB", 21, 3, 0, 0) + rung[4:8])
        bonus_type = alice_rung[1][9]
        bonus_val, = struct.unpack_from("<H", alice_rung[1], 10)
        self.assertEqual(bonus_type, 1)
        self.assertIn(bonus_val, room_runtime.LADDER_RUNG_BEATS)
        self.assertEqual(session.pair_beat[0], bonus_val)
        await bob.send(186, rung)  # Roberto no tiene WOW
        self.assertEqual(await drain(bob), [(187, struct.pack("<HBB", 21, 2, 0))])
        await alice.send(186, struct.pack("<HB", 21, 4))
        identifier, body = await alice.receive()
        self.assertEqual((identifier, body[:4], len(body)), (187, struct.pack("<HBB", 21, 4, 4), 24))
        ends = sorted(body[6::5])
        self.assertEqual((sorted(body[4::5]), ends), ([0, 1, 2, 3], [4, 5, 6, 7]))
        await alice.send(186, struct.pack("<HB", 21, 4))
        self.assertEqual(await drain(alice), [])
        await bob.send(186, struct.pack("<HB", 21, 4))
        self.assertEqual(await bob.receive(), (187, body))
        self.assertEqual(await drain(alice), [])
        alice.close()
        bob.close()

    def test_ladder_paths_swap_lanes(self):
        session = room_runtime.RoomSession.__new__(room_runtime.RoomSession)
        session.mode_state = {"rungs": [False] * 72}
        self.assertEqual(session.ladder_paths(), [(0, 4), (1, 5), (2, 6), (3, 7)])
        session.mode_state["rungs"][0] = True   # a = 1, carriles 0 y 1
        session.mode_state["rungs"][4] = True   # fila 1, col 1: a = 4, carriles 1 y 2
        self.assertEqual(session.ladder_paths(), [(0, 6), (1, 4), (2, 5), (3, 7)])

    async def test_team_pang_pang_scores_by_team(self):
        alice, bob = await self.started_room(25, 2)
        await alice.send(186, struct.pack("<HBIHHHBfH", 25, 1, 40, 1, 0xFFFF, 0, 4, 0.5, 5))
        identifier, body = await bob.receive()
        self.assertEqual((identifier, len(body)), (187, 34))
        team = self.server.rooms.get(1).session.teams[0]
        points = struct.unpack_from("<II", body, 3)
        self.assertEqual(points[team - 1], 40)
        self.assertEqual(struct.unpack_from("<BIHHBfH", body, 18), (0, 40, 1, 0xFFFF, 4, 0.5, 5))
        alice.close()
        bob.close()

    async def test_survival_eliminates_after_misses(self):
        alice, bob = await self.started_room(8, 2)
        for miss in range(10):
            await alice.send(179, struct.pack("<IHHHBf", 0, 0, 0, 0, 0, 0.5))
            body = (await bob.receive())[1]
            self.assertEqual(body[-1], 1 if miss == 9 else 0)
        alice.close()
        bob.close()

    async def test_bomb_passes_and_explodes(self):
        alice, bob = await self.started_room(4, 2)
        note = lambda value, judge: struct.pack("<IHHHBf", value, 0, 1, 1, judge, 0.5)
        await alice.send(153, note(100, 3))
        packets = [await bob.receive(), await bob.receive()]
        self.assertEqual([i for i, _ in packets], [154, 151])
        self.assertEqual(packets[1][1], bytes((0, 0xFF, 0)) + bytes(5))
        # Alicia lleva la bomba y hace WOW: pasa a Roberto.
        await alice.send(153, note(100, 4))
        packets = [await bob.receive(), await bob.receive()]
        self.assertEqual(packets[1], (151, bytes((1, 0, 0)) + bytes(5)))
        await drain(alice)
        # Roberto falla con la bomba: explota y pierde el 20 %.
        await bob.send(153, note(500, 2))
        self.assertEqual([i for i, _ in await drain(alice)], [154])
        self.assertEqual(self.server.rooms.get(1).session.scores[1], 400)
        # Tras la explosion los dos piden la siguiente (149): sale una sola vez, para Alicia.
        await drain(bob)
        await bob.send(149, b"")
        await alice.send(149, b"")
        for client in (alice, bob):
            self.assertEqual(await drain(client), [(151, bytes((0, 1, 0)) + bytes(5))])
        alice.close()
        bob.close()

    async def test_lucky_box_in_waiting_room(self):
        from servidor.juego import lucky_box
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body(mode=1))
        await drain(alice)
        await bob.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
        await drain(bob)
        await drain(alice)
        room = self.server.rooms.get(1)
        bob_account = room.seats[1].account
        room.lucky.rng = mock.Mock(random=lambda: 0.5, choice=lambda kinds: lucky_box.KIND_BEAT)
        await room.deliver(room.members(), [room.lucky.appear()])
        for client in (alice, bob):
            self.assertEqual(await client.receive(), (2005, bytes((1, 0, 1, 0))))
        # Roberto la pulsa primero: todos ven que es suya; lo que pulse despues Alicia no cuenta.
        await bob.send(2004, b"\x03")
        for client in (alice, bob):
            self.assertEqual(await client.receive(), (2005, b"\x03" + struct.pack("<I", bob_account)))
        await alice.send(2004, b"\x03")
        await alice.send(2004, b"\x04\x01")
        self.assertEqual(await drain(alice), [])
        beat = self.server.characters.profile(bob_account)["beat"]
        await bob.send(2004, b"\x04\x01")
        packets = await drain(bob)
        self.assertEqual([i for i, _ in packets], [136, 2005, 2005])
        self.assertEqual(packets[1:], [(2005, b"\x04\x01"), (2005, b"\x02\x00\x01")])
        self.assertEqual(self.server.characters.profile(bob_account)["beat"], beat + 300)
        self.assertEqual(await drain(alice), [(2005, b"\x02\x00\x01")])
        # Caja de experiencia: el 254 sub 5 se la suma en la sala de espera.
        room.lucky.rng = mock.Mock(random=lambda: 0.5, choice=lambda kinds: lucky_box.KIND_EXP)
        await room.deliver(room.members(), [room.lucky.appear()])
        self.assertEqual(await bob.receive(), (2005, bytes((1, 0, 2, 101))))
        experience = self.server.characters.profile(bob_account)["experience"]
        await bob.send(2004, b"\x03")
        await bob.send(2004, b"\x04\x02")
        packets = await drain(bob)
        self.assertIn((254, struct.pack("<HII", 5, bob_account, 100)), packets)
        self.assertEqual(self.server.characters.profile(bob_account)["experience"], experience + 100)
        self.assertEqual(room.session.humans[1]["experience"], experience + 100)
        await drain(alice)
        # Una caja sin abrir se va al empezar la partida.
        await room.deliver(room.members(), [room.lucky.appear()])
        await drain(bob)
        await drain(alice)
        await alice.send(42, b"")
        self.assertEqual((await drain(bob, 1.5))[0], (2005, bytes((2, 0, 0))))
        alice.close()
        bob.close()

    async def test_meeting_party_orders_and_pairs(self):
        with mock.patch.object(rooms.Room, "genders", lambda room: {0: 0, 1: 1}):
            alice, bob = await self.started_room(5, 2)
            await alice.send(161, b"")
            for client in (alice, bob):
                self.assertEqual(await client.receive(), (162, bytes((2, 0, 0, 1, 0))))
            await bob.send(163, struct.pack("<IHHHBfBB", 30, 0, 1, 0, 4, 0.5, 2, 0xFF))
            identifier, body = await alice.receive()
            self.assertEqual((identifier, body[0], struct.unpack_from("<I", body, 1)[0], body[16:18], len(body)), (164, 1, 30, bytes((2, 0xFF)), 22))
            await drain(bob)
            await bob.send(165, b"\x01")
            self.assertEqual(await drain(bob), [])
            await alice.send(165, b"\x01")
            await bob.send(165, b"\x00")
            for client in (alice, bob):
                self.assertEqual(await client.receive(), (166, bytes((1, 0, 1))))
        alice.close()
        bob.close()

    async def test_score_battle_duels(self):
        # Batalla de puntaje (12): cruces al cargar, juicios con el total y fin de duelo decidido aqui.
        from servidor.juego import room_runtime
        with mock.patch.object(room_runtime, "DUEL_NOTES", 2):
            alice, bob = await self.started_room(12, 2)
            teams = self.server.rooms.get(1).session.teams
            await alice.send(186, struct.pack("<HB", 12, 1))
            red, blue = (0, 1) if teams[0] == 1 else (1, 0)
            for client in (alice, bob):
                self.assertEqual(await client.receive(), (187, struct.pack("<HBIIB", 12, 1, 0, 0, 2) + bytes((red, 1, blue, 1))))
            await alice.send(186, struct.pack("<HBIHHBf", 12, 2, 100, 0, 0, 4, 0.5))
            self.assertEqual((await bob.receive())[1], struct.pack("<HBBIIB", 12, 2, 0, 100, 1, 4) + struct.pack("<f", 0.5))
            await alice.receive()
            await bob.send(186, struct.pack("<HBIHHBf", 12, 2, 50, 0, 0, 1, 0.5))
            packets = [await alice.receive(), await alice.receive(), await alice.receive()]
            self.assertEqual(packets[0][1][:3], struct.pack("<HB", 12, 2))
            wins = (1, 0) if teams[0] == 1 else (0, 1)
            self.assertEqual(packets[1], (187, struct.pack("<HBBII", 12, 3, teams[0], *wins)))
            # Ciclo siguiente de 187 sub 1 para que la partida continue sin vaciar duelistas.
            self.assertEqual(packets[2], (187, struct.pack("<HBIIB", 12, 1, 0, 0, 2) + bytes((red, 1, blue, 1))))
        # En tick_bots de modo 12 solo envian los bots que estan en el duelo activo (sin +1,000 de relleno)
        # y al cerrar un duelo con humano sincronizado esperan a que el cliente avance de ronda.
        session = room_runtime.RoomSession(
            {}, mode=12, bot_count=0, songs_path=self.server.songs_path
        )
        session.bots = {
            1: {"name": "Luna", "level": 10, "accuracy": 100, "appearance": [7, 6, 624, 199, 13]},
            2: {"name": "Kai", "level": 20, "accuracy": 100, "appearance": [20, 19, 23, 21, 22]},
            3: {"name": "Mika", "level": 30, "accuracy": 100, "appearance": [2, 1, 5, 3, 4]},
        }
        session.bot_count = 3
        session.bot_scores = {1: 0, 2: 0, 3: 0}
        session.bot_combos = {1: 0, 2: 0, 3: 0}
        session.bot_wows = {1: 0, 2: 0, 3: 0}
        session.songs = {1: {"BPM": 120.0, "StartDelayTime": 0.0, "Second": 60.0}}
        session.song_id = 1
        session.teams = {0: 2, 1: 1, 2: 2, 3: 1}
        session.start()
        session.bot_clock = 0.0
        # Reloj fijo: con tiempos de prueba (0, 2.5...) el resultado no debe depender de cuanto lleva
        # encendida la maquina (en CI recien creada time.monotonic() es menor de 300 s). Sin await dentro.
        with mock.patch.object(room_runtime, "DUEL_NOTES", 2), mock.patch.object(room_runtime.time, "monotonic", return_value=1_000_000.0):
            r1 = session.handle(186, struct.pack("<HB", 12, 1), slot=0)
            self.assertEqual(len(r1), 1)
            bot_packets = session.tick_bots(now=2.5)
            slots_sent = {body[3] for _, body in bot_packets if len(body) >= 4 and body[2] == 2}
            self.assertEqual(slots_sent, {session.mode_state["red"][0]})
            # Cliente reporta ronda 1 y cierra duelo 0 -> bots del duelo 1 esperan a ronda 2.
            n1 = session.handle(186, struct.pack("<HBIHHBf", 12, 2, 100, 1, 1, 4, 2.5), slot=0)
            self.assertTrue(any(p == 187 and b[2] == 3 for p, b in n1))
            self.assertEqual(session.tick_bots(now=4.5), [])
            # Al llegar ronda 2 (duelo 1 en 2vs2) se reanudan los bots del duelo 1 y se encola ciclo 2.
            n2 = session.handle(186, struct.pack("<HBIHHBf", 12, 2, 0, 2, 2, 0, 10.5), slot=0)
            self.assertTrue(any(p == 187 and b[2] == 1 for p, b in n2))
            bot_packets2 = session.tick_bots(now=12.5)
            slots_sent2 = {body[3] for _, body in bot_packets2 if len(body) >= 4 and body[2] == 2}
            self.assertEqual(slots_sent2, {session.mode_state["red"][1], session.mode_state["blue"][1]})
        alice.close()
        bob.close()

    async def test_dance_fighter_fights(self):
        # Baile 1:1 (16): eco de saltar la intro, juicio con el total y fin de pelea.
        from servidor.juego import room_runtime
        with mock.patch.object(room_runtime, "FIGHT_NOTES", 2):
            alice, bob = await self.started_room(16, 2)
            teams = self.server.rooms.get(1).session.teams
            await bob.send(186, struct.pack("<HB", 16, 4))
            self.assertEqual(await alice.receive(), (187, struct.pack("<HBB", 16, 4, 0)))
            await bob.receive()
            await alice.send(186, struct.pack("<HBIHHBf", 16, 1, 100, 3, 9, 4, 0.5))
            self.assertEqual((await bob.receive())[1], struct.pack("<HBBIHHBf", 16, 1, 0, 100, 3, 9, 4, 0.5))
            await alice.receive()
            await bob.send(186, struct.pack("<HBIHHBf", 16, 1, 50, 3, 10, 255, 0.5))
            packets = [await alice.receive(), await alice.receive()]
            self.assertEqual(packets[0][1][13], 0)  # juicio fuera de 0..4 -> Miss
            points = (100, 50) if teams[0] == 1 else (50, 100)
            wins = (1, 0) if teams[0] == 1 else (0, 1)
            self.assertEqual(packets[1], (187, struct.pack("<HBBIIII", 16, 2, teams[0], *points, *wins)))
        alice.close()
        bob.close()

    async def test_duel_modes_need_both_teams(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        await alice.send(25, create_room_body(mode=12))
        await drain(alice)
        await alice.send(42, b"")
        self.assertEqual(await drain(alice), [(43, b"\x02")])
        alice.close()

    async def test_couple_play_relays_notes_and_earns_experience(self):
        alice, bob, _, _ = await self.two_players_in_a_room()
        self.server.couples.propose(self.alice, self.bob)
        self.server.couples.answer(self.bob, self.alice, True)
        await alice.send(42, b"")
        # Margen amplio: con el juego abierto el inicio de partida puede tardar mas de 0,3 s.
        await drain(alice, 1.5)
        await drain(bob, 1.5)
        # Cada nota del juego en pareja llega a toda la sala con el puesto de quien la toco.
        note = struct.pack("<HIHBf", 7, 99, 2, 1, 0.5)
        await bob.send(147, note)
        for client in (alice, bob):
            self.assertEqual(await client.receive(), (148, note[:2] + b"\x00\x01\x01" + note[2:]))
        for client in (alice, bob):
            await client.send(80, b"")
        for client in (alice, bob):
            packets = await drain(client)
            self.assertEqual([p[0] for p in packets], [81, 273])
            exp = self.server.couples.couple_of(self.alice)["exp"]
            self.assertEqual(packets[1][1], struct.pack("<BBIB", 8, 1, exp, 1))
        self.assertGreaterEqual(self.server.couples.couple_of(self.alice)["exp"], 100)
        alice.close()
        bob.close()

    async def test_early_finish_and_stale_timer_do_not_end_a_game(self):
        alice, bob, _, _ = await self.two_players_in_a_room()
        # Fin de cancion en la sala de espera: se ignora y no arranca el temporizador.
        await bob.send(80, b"")
        await asyncio.sleep(0.1)
        await alice.send(42, b"")
        await drain(alice)
        await drain(bob)
        await asyncio.sleep(0.8)
        self.assertNotIn(81, [identifier for identifier, _ in await drain(alice)])
        # Partida completa: el temporizador de Alicia no debe cortar la siguiente partida.
        await alice.send(80, b"")
        await bob.send(80, b"")
        self.assertIn(81, [identifier for identifier, _ in await drain(alice)])
        await drain(bob)
        await alice.send(42, b"")
        await drain(alice)
        await drain(bob)
        await asyncio.sleep(0.8)
        self.assertNotIn(81, [identifier for identifier, _ in await drain(alice)])
        alice.close()
        bob.close()

    async def test_start_and_song_change_are_ignored_during_a_game(self):
        alice, bob, _, _ = await self.two_players_in_a_room()
        await alice.send(42, b"")
        await drain(alice)
        await drain(bob)
        await bob.send(72, struct.pack("<I", 500) + bytes(14))
        await drain(alice)
        await drain(bob)
        song = self.server.rooms.get(1).session.song_id
        # Un segundo inicio no reinicia las puntuaciones ni la partida.
        await alice.send(42, b"")
        self.assertNotIn(44, [identifier for identifier, _ in await drain(bob)])
        self.assertEqual(self.server.rooms.get(1).session.scores[1], 500)
        # Cambiar de cancion a mitad de partida: se rechaza y se reenvia la actual.
        other = 200 if song == 100 else 100
        await alice.send(68, struct.pack("<BBI6BHHBB", 1, 1, other, 1, 1, 1, 0, 0, 0, 70, 310, 0, 0))
        replies = await drain(alice)
        self.assertEqual(self.server.rooms.get(1).session.song_id, song)
        self.assertEqual([struct.unpack_from("<I", body, 2)[0] for identifier, body in replies if identifier == 69], [song])
        alice.close()
        bob.close()

    async def test_abandoned_game_does_not_lock_the_room(self):
        alice, bob, _, _ = await self.two_players_in_a_room()
        await alice.send(42, b"")
        await drain(alice)
        await drain(bob)
        # Nadie termino la cancion ni toca notas: el dueño puede volver a empezar.
        with mock.patch.object(rooms, "PLAYING_IDLE_S", 0.1):
            await bob.send(72, struct.pack("<I", 500) + bytes(14))
            await drain(bob)
            await asyncio.sleep(0.2)
            await alice.send(42, b"")
            self.assertEqual([identifier for identifier, _ in await drain(bob)][-2:], [43, 44])
        self.assertEqual(self.server.rooms.get(1).session.scores[1], 0)
        alice.close()
        bob.close()

    async def test_newcomer_joins_a_team_in_team_modes(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body(mode=2))
        await drain(alice)
        await bob.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
        joined = await drain(bob)
        announced = await drain(alice)
        teams = self.server.rooms.get(1).session.teams
        self.assertEqual(sorted((teams[0], teams[1])), [1, 2])
        self.assertIn((112, bytes((1, teams[1]))), joined)
        self.assertIn((112, bytes((1, teams[1]))), announced)
        alice.close()
        bob.close()

    async def test_results_wait_for_players_still_playing(self):
        alice, bob, _, _ = await self.two_players_in_a_room()
        await alice.send(42, b"")
        await drain(alice)
        await drain(bob)
        # Alicia "termina" al empezar; Roberto sigue enviando juicios mas alla de la espera.
        await alice.send(80, b"")
        for _ in range(4):
            await bob.send(72, struct.pack("<I", 100) + bytes(14))
            await asyncio.sleep(0.25)
            self.assertNotIn(81, [identifier for identifier, _ in await drain(alice, 0.05)])
        await bob.send(80, b"")
        self.assertIn(81, [identifier for identifier, _ in await drain(alice)])
        alice.close()
        bob.close()

    async def test_instant_games_give_no_couple_experience(self):
        alice, bob, _, _ = await self.two_players_in_a_room()
        self.server.couples.propose(self.alice, self.bob)
        self.server.couples.answer(self.bob, self.alice, True)
        with mock.patch.object(rooms, "MIN_REWARD_S", 30):
            await alice.send(42, b"")
            await drain(alice)
            await drain(bob)
            for client in (alice, bob):
                await client.send(80, b"")
            for client in (alice, bob):
                self.assertEqual([p[0] for p in await drain(client)], [81])
        self.assertEqual(self.server.couples.couple_of(self.alice)["exp"], 0)
        alice.close()
        bob.close()

    async def test_results_do_not_wait_forever_for_a_stuck_player(self):
        alice, bob, _, _ = await self.two_players_in_a_room()
        await alice.send(42, b"")
        await drain(alice)
        await drain(bob)
        await alice.send(80, b"")
        identifier, body = await asyncio.wait_for(read_packet(alice.reader, alice.codec), 3)
        self.assertEqual((identifier, body[26]), (81, 2))
        alice.close()
        bob.close()

    async def test_master_leaves_and_ownership_moves(self):
        alice, bob, _, _ = await self.two_players_in_a_room()
        await alice.send(30, b"")
        self.assertEqual(await alice.receive(), (31, b"\x01"))
        # Primero la plaza que queda libre (plaza 0, bloque 0) y despues el nuevo dueño.
        self.assertEqual(await bob.receive(), (35, b"\x00\x00"))
        self.assertEqual(await bob.receive(), (88, b"\x00\x00\x02"))  # vuelve a estar abierta
        identifier, body = await bob.receive()
        self.assertEqual(identifier, 86)
        self.assertEqual((body[0], struct.unpack_from("<I", body, 2)[0]), (1, self.bob))
        await bob.send(42, b"")
        self.assertEqual([i for i, _ in await drain(bob)], [43, 44])
        bob.close()
        self.assertTrue(await wait_for_condition(lambda: self.server.rooms.listing() == []))
        alice.close()

    async def test_join_refusals(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body(password=b"clave\0\0\0"))
        await drain(alice)
        for body, code in ((struct.pack("<I", 1) + bytes(8), 4), (struct.pack("<I", 9) + bytes(8), 2)):
            await bob.send(TEST_JOIN, body)
            self.assertEqual(await drain(bob), [(29, bytes((code,)))])
        self.assertEqual(self.server.rooms.listing()[0]["players"], 1)
        await bob.send(TEST_JOIN, struct.pack("<I", 1) + b"clave\0\0\0")
        self.assertIn(39, [identifier for identifier, _ in await drain(bob)])
        alice.close()
        bob.close()

    async def test_lobby_room_list_follows_rooms(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await bob.send(91, b"")
        self.assertEqual(await drain(bob), [(95, b"")])
        await alice.send(25, create_room_body(password=b"clave\0\0\0"))
        await drain(alice)
        listed = await drain(bob)
        self.assertEqual([identifier for identifier, _ in listed], [96])
        entry = listed[0][1]
        self.assertEqual(len(entry), 73)
        self.assertEqual(struct.unpack_from("<I", entry)[0], 1)
        self.assertEqual((entry[4], entry[5], entry[31], entry[32]), (0, 1, 1, 8))
        self.assertEqual(entry[34:41], bytes((3,) * 7))
        # Quien entra despues en el lobby recibe la lista entera tras 95.
        self.accounts.create("carol", "secret3")
        carol = await self.enter("carol", "secret3", "Carolina")
        await carol.send(91, b"")
        self.assertEqual([identifier for identifier, _ in await drain(carol)], [95, 96])
        await carol.send(92, b"")
        self.assertEqual(await drain(carol), [(93, b"")])
        alice.close()
        await asyncio.sleep(0.3)
        self.assertEqual(await drain(bob), [(97, struct.pack("<I", 1))])
        self.assertEqual(await drain(carol), [])
        bob.close()
        carol.close()

    async def test_account_gender_reaches_the_game(self):
        # La pantalla de crear personaje ofrece chico o chica segun el segundo byte de SC_GAMELOGIN.
        self.accounts.create("dana", "secret4", gender=1)
        client, _ = await self.login_as("dana", "secret4")
        client.close()
        game = FakeClient(self.server)
        await game.connect(self.ports[1])
        await game.send(5, b"dana\0")
        self.assertEqual(await game.receive(), (6, b"\x01\x01\x00"))
        game.close()
        self.accounts.set_gender("dana", 0)
        with self.assertRaises(ValueError):
            self.accounts.set_gender("dana", 2)

    async def test_room_invite_flow(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body())
        await drain(alice)
        await drain(bob)
        # Invita y Roberto, en el lobby, recibe 545 con quien invita, canal y sala.
        await alice.send(544, struct.pack("<I", self.bob))
        [(identifier, body)] = [packet for packet in await drain(bob) if packet[0] == 545]
        token, name, channel, room_id = struct.unpack("<I20sII", body)
        self.assertEqual((token, name.rstrip(b"\0"), room_id), (self.alice, b"Alicia", 1))
        # Acepta: Alicia lo ve (547 con 1), Roberto pide la contraseña y entra con el 27.
        await bob.send(546, struct.pack("<IB", token, 1))
        self.assertIn((547, struct.pack("<I20sB", 0, b"Roberto", 1)), await drain(alice))
        await bob.send(548, struct.pack("<I", room_id))
        self.assertEqual(await drain(bob), [(549, struct.pack("<BB8s", 1, 0, b""))])
        await bob.send(TEST_JOIN, struct.pack("<I", room_id) + bytes(8))
        self.assertEqual((await drain(bob))[0], (29, b"\x01"))
        # Ya no vale otra vez, y no se puede invitar a quien esta en una sala.
        await bob.send(548, struct.pack("<I", room_id))
        self.assertEqual(await drain(bob), [(549, bytes(10))])
        await drain(alice)
        await alice.send(544, struct.pack("<I", self.bob))
        self.assertEqual(await drain(alice), [(547, struct.pack("<I20sB", 0, b"Roberto", 3))])
        alice.close()
        bob.close()

    async def test_room_slots_open_and_close(self):
        # Sin el 88 el cliente cree que no hay puestos libres: "Cantidad posible de invitacion: 0".
        alice = await self.enter("alice", "secret1", "Alicia")
        await alice.send(25, create_room_body())
        slots = [body for identifier, body in await drain(alice) if identifier == 88]
        self.assertEqual(slots, [bytes((slot, 0, 2)) for slot in range(1, 8)] + [bytes((slot, 1, 2)) for slot in range(8)])
        # El dueño cierra el puesto 5: la sala lo muestra cerrado y deja de ser libre.
        await alice.send(87, bytes((5, 0, 3)))
        self.assertIn((88, bytes((5, 0, 3))), await drain(alice))
        room = self.server.rooms.room_of(self.alice)
        self.assertEqual((room.open_count(), 5 in room.closed), (7, True))
        await alice.send(87, bytes((0, 0, 3)))  # su propio puesto: no se puede
        self.assertEqual(await drain(alice), [])
        alice.close()

    async def test_room_detail_from_the_lobby_list(self):
        # 196 <I sala> -> 197: cabecera de 49 bytes y dos listas de jugadores de 24 bytes.
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body())
        await drain(alice)
        await alice.send(87, bytes((4, 0, 3)))
        await drain(alice)
        await drain(bob)
        await bob.send(196, struct.pack("<I", 1))
        [(identifier, body)] = await drain(bob)
        self.assertEqual(identifier, 197)
        header = struct.unpack_from("<IBBBIBBHH6I8s", body)
        self.assertEqual(header[:3], (1, 0, 1))           # sala 1, sin jugar, una persona
        self.assertEqual(header[-1], bytes((2, 2, 2, 2, 3, 2, 2, 2)))
        record = struct.unpack_from("<BBBB20s", body, 49)
        self.assertEqual((record[0], record[2], record[4].rstrip(b"\0")), (0, 1, b"Alicia"))
        self.assertEqual(body[73:], b"\x00")              # espectadores: ninguno
        await bob.send(196, struct.pack("<I", 99))         # sala inexistente: sin respuesta
        self.assertEqual(await drain(bob), [])
        alice.close()
        bob.close()

    async def test_name_master_moves_the_room_master(self):
        alice, bob, _, _ = await self.two_players_in_a_room()
        await drain(alice)
        await drain(bob)
        await bob.send(175, b"\x01\x00\x00")                  # quien no es master: se ignora
        self.assertEqual(await drain(alice), [])
        await alice.send(175, b"\x01\x01\x00")
        for client in (alice, bob):
            identifier, body = (await drain(client, 1.5))[0]
            self.assertEqual((identifier, body[0], struct.unpack_from("<I", body, 2)[0]), (86, 1, self.bob))
        self.assertEqual(self.server.rooms.room_of(self.alice).master, 1)
        alice.close()
        bob.close()

    async def test_hearts_are_sent_bought_and_shown(self):
        alice, bob, _, _ = await self.two_players_in_a_room()
        # El 136 lleva los corazones en el cuarto u32 (antes salian los puntos).
        profile = self.server.characters.profile(self.alice)
        profile["hearts"], profile["points"] = 30, 7
        self.server.characters.update_profile(profile, self.alice)
        self.assertEqual(struct.unpack("<5I", self.server.characters.economic(self.alice))[3:], (30, 7))
        await alice.send(226, struct.pack("<II", self.bob, 12))
        sent = await drain(alice)
        answer = lambda result: (227, struct.pack("<BI20sI20sI", result, self.alice, b"Alicia", self.bob, b"Roberto", 12))
        self.assertEqual([sent[0], sent[2]], [answer(1), answer(3)])
        self.assertEqual(sent[1][0], 136)
        self.assertEqual([packet for packet in await drain(bob)], [answer(1), answer(3)])
        self.assertEqual((self.server.characters.profile(self.alice)["hearts"], self.server.characters.profile(self.bob)["hearts"]), (18, 12))
        await alice.send(226, struct.pack("<II", self.bob, 500))  # no le alcanzan
        self.assertEqual((await drain(alice))[0][1][0], 2)
        # "Corazon x10": la compra va al inventario y al usarlo (184) suma 10, lo borra (128) y manda 136.
        from servidor.juego import shop
        prices = {"8:34": dict(kind=8, sn=34, name="Corazon x10", sell=True, condition="Default", currency="Cash",
                               dates="NoneDateType", prices=[800, 0, 0, 0], server_sn=37, avatar_class="Common",
                               gender="1", max_quantity=0, minimum_level=0)}
        profile = self.server.characters.profile(self.alice)
        profile["cash"] = 1000
        self.server.characters.update_profile(profile, self.alice)
        reply, detail = shop.buy(self.server.characters, prices, shop.REQUEST.pack(3, 8, 34, 1, 0, 0), self.alice)
        self.assertEqual((reply[0], detail["result"]), (1, "comprado"))
        self.assertEqual(self.server.characters.profile(self.alice)["hearts"], 18)
        await alice.send(184, struct.pack("<I", 34))
        used = await drain(alice)
        self.assertEqual(used[:2], [(185, struct.pack("<IB", 34, 1)), (128, struct.pack("<BBBI", 1, 1, 8, detail["uid"]))])
        self.assertEqual((used[2][0], struct.unpack("<5I", used[2][1])[3]), (136, 28))
        await alice.send(184, struct.pack("<I", 34))           # ya no queda: falla en silencio
        self.assertEqual(await drain(alice), [(185, struct.pack("<IB", 34, 0))])
        alice.close()
        bob.close()

    async def test_ring_shop_checks_the_partner(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(237, b"Roberto".ljust(20, b"\0") + b"\x01")
        gender = self.server.account_gender(self.bob) + 1    # 1 chico, 2 chica
        self.assertEqual(await drain(alice), [(238, b"\x01" + b"Roberto".ljust(20, b"\0") + bytes((1, gender)))])
        await alice.send(237, b"Nadie".ljust(20, b"\0") + b"\x01")
        self.assertEqual(await drain(alice), [(238, b"\x01" + b"Nadie".ljust(20, b"\0") + b"\x00"), (240, struct.pack("<IB", 0, 2))])
        # Una compra con un cuerpo que no es el del juego se cierra con 20 en vez de quedarse colgada.
        await alice.send(239, b"\x01" + struct.pack("<I", 853) + bytes(629))
        self.assertEqual(await drain(alice), [(240, struct.pack("<IB", 853, 20))])
        alice.close()

    async def test_ring_purchase_delivers_rings_to_both(self):
        name = lambda text, size=20: text.encode().ljust(size, b"\0")
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await drain(alice)
        await drain(bob)
        ring = lambda sn, gender: dict(kind=7, sn=sn, name="Anillo", sell=True, condition="Default", currency="Cash",
                                       dates="", prices=[2000, 4000, 8000, 24000], server_sn=sn, avatar_class="Form_00_" + gender,
                                       gender=gender, max_quantity=1, minimum_level=0)
        self.server.item_prices = {"8:853": dict(ring(853, "Male"), kind=8, avatar_class="Common", gender="1"),
                                   "7:3913": ring(3913, "Male"), "7:3917": ring(3917, "Female")}
        profile = self.server.characters.profile(self.alice)
        profile["cash"] = 10000
        self.server.characters.update_profile(profile, self.alice)
        # 239 tal como lo manda el juego: anillo 853 por un mes (3) con la version de chico y la de chica.
        purchase = (b"\x03" + struct.pack("<IBI", 853, 0, 0) + name("Roberto") + name("", 50)
                    + struct.pack("<BBIBI", 3, 7, 3913, 7, 3917) + bytes(40) + struct.pack("<H", 2) + b"ss")
        await alice.send(239, purchase)
        sent = await drain(alice)
        self.assertEqual(sent[0], (240, struct.pack("<IB", 853, 1)))
        self.assertEqual((sent[1][0], self.server.characters.profile(self.alice)["cash"]), (136, 2000))
        record = self.server.rings.records_of(self.alice)[0]
        self.assertEqual((record["a"], record["b"], record["duration"]), (self.alice, self.bob, 3))
        # Cada uno recibe su anillo (2006, 39 bytes) y la pareja de anillo (242, 134 bytes).
        for client, account, uid, packets in ((alice, self.alice, record["a_uid"], sent[2:]), (bob, self.bob, record["b_uid"], await drain(bob))):
            self.assertEqual([identifier for identifier, _ in packets], [2006, 242])
            reward, added = packets[0][1], packets[1][1]
            expected_sn = 3913 if account == self.alice else 3917   # primero el de quien compra
            self.assertEqual(len(reward), 39)
            self.assertEqual(struct.unpack_from("<BBII", reward), (1, 7, uid, expected_sn))
            self.assertEqual(struct.unpack_from("<QQ", reward, 12), (uid, record["id"]))
            self.assertEqual((len(added), added[0], struct.unpack_from("<Q", added, 1)[0]), (134, 1, record["id"]))
            self.assertEqual(struct.unpack_from("<I", added, 9)[0], self.alice)
            self.assertEqual(struct.unpack_from("<Q", added, 9 + 25)[0], record["a_uid"])
            self.assertEqual(struct.unpack_from("<Q", added, 42 + 25)[0], record["b_uid"])
            # El cliente activa el anillo con 243 y el servidor contesta 244.
            await client.send(243, struct.pack("<QB", record["id"], 1))
            self.assertEqual(await drain(client), [(244, struct.pack("<BQB", 1, record["id"], 1))])
        # Al entrar en el juego (245): una pagina con la pareja de anillo y el 00 final.
        await bob.send(245, b"")
        pages = await drain(bob)
        self.assertEqual([(identifier, body[0], len(body)) for identifier, body in pages], [(246, 1, 134), (246, 0, 1)])
        self.assertEqual(struct.unpack_from("<QBB", pages[0][1], 1), (record["id"], 1, 3))
        # En el inventario de accesorios (18) el anillo lleva su clave y el id de la pareja de anillo.
        from servidor.juego.avatar_inventory import purchased_inventory, ACCESSORY_ITEM
        inventory = purchased_inventory(self.server.characters, 7, self.bob)[0]
        uid, sn, key, _, _, ring_id = ACCESSORY_ITEM.unpack_from(inventory, 1)[:6]
        self.assertEqual((uid, key, ring_id), (record["b_uid"], record["b_uid"], record["id"]))
        # Repetir la misma compra para la misma pareja no se cobra.
        await alice.send(239, purchase)
        self.assertEqual(await drain(alice), [(240, struct.pack("<IB", 853, 20))])
        # Un 243 de quien no es miembro no recibe 244 (el cliente leeria NULL).
        self.accounts.create("carol", "secret3")
        carol = await self.enter("carol", "secret3", "Carolina")
        await drain(carol)
        await carol.send(243, struct.pack("<QB", record["id"], 1))
        self.assertEqual(await drain(carol), [])
        for client in (alice, bob, carol):
            client.close()

    async def test_wedding_and_divorce(self):
        name = lambda text: text.encode().ljust(20, b"\0")
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        couples = self.server.couples
        couples.propose(self.alice, self.bob)
        couples.answer(self.bob, self.alice, True)
        await drain(alice)
        await drain(bob)
        pair = struct.pack("<I", self.alice) + name("Alicia") + struct.pack("<I", self.bob) + name("Roberto")
        propose = lambda kind: b"\x65" + bytes((kind,)) + struct.pack("<I", self.bob) + name("Roberto")
        # Sin el objeto "Gran boda" (356), o "Boda feliz" con nivel de amor < 15: error para quien pide.
        await alice.send(272, propose(2))
        self.assertEqual(await drain(alice), [(273, b"\x66\x06\x02" + pair)])
        connection = self.server.characters.connection
        with connection:
            for uid, sn in ((4000001, 356), (4000002, 355)):
                connection.execute("INSERT INTO character_shop_items VALUES (?,?,?,?,?,?,?,?,?,?)", (uid, self.alice, 8, sn, 1, 0, 0, 0, "cash", 1))
        await alice.send(272, propose(1))
        self.assertEqual(await drain(alice), [(273, b"\x66\x06\x01" + pair)])
        # Con el objeto: Bob recibe la peticion (273/0x65) y la acepta (1 = si).
        await alice.send(272, propose(2))
        self.assertEqual(await drain(bob), [(273, b"\x65\x02" + pair)])
        await bob.send(272, b"\x66\x01\x02" + pair)
        sent_alice, sent_bob = await drain(alice), await drain(bob)
        self.assertEqual(sent_alice[0], (128, struct.pack("<BBBI", 1, 1, 8, 4000001)))
        for packets in (sent_alice[1:], sent_bob):
            self.assertEqual(packets[:2], [(273, b"\x66\x01\x02" + pair), (273, b"\x67\x02" + pair)])
            identifier, info = packets[2]
            self.assertEqual((identifier, len(info), info[:2], info[39], info[40]), (273, 493, b"\x05\x01", 1, 1))
            self.assertNotEqual(struct.unpack_from("<I", info, 97)[0], 0)      # anio de la boda
            self.assertEqual(struct.unpack_from("<I", info, 61)[0], 0)
        self.assertEqual(couples.couple_of(self.alice)["married"], 1)
        self.assertFalse(self.server.owns_item(self.alice, 4000001))
        # Una segunda peticion de boda ya casados es un error.
        await alice.send(272, propose(2))
        self.assertEqual((await drain(alice))[0][1][:2], b"\x66\x06")
        # Divorcio pedido por Alicia: confirmacion y el diario muestra quien lo pidio; Roberto acepta (0x6e).
        await alice.send(272, b"\x6d")
        sent = await drain(alice)
        self.assertEqual(sent[0], (273, b"\x6d\x01"))
        self.assertEqual(struct.unpack_from("<I", sent[1][1], 121)[0], self.alice)
        await drain(bob)
        await alice.send(272, b"\x6e")                      # quien lo pidio no puede aceptarlo
        self.assertEqual(await drain(alice), [(273, b"\x6e\x02")])
        await bob.send(272, b"\x6e")
        sent_bob = await drain(bob)
        idx = struct.unpack_from("<I", sent_bob[1][1], 1)[0]
        destroyed = struct.pack("<BIII", 0x71, idx, self.alice, self.bob)
        self.assertEqual([sent_bob[0], sent_bob[1]], [(273, b"\x6e\x01"), (273, destroyed)])
        self.assertEqual([(identifier, body[0]) for identifier, body in sent_bob[2:]], [(273, 0x0D), (2008, 0)])
        self.assertIsNone(couples.couple_of(self.alice))
        await drain(alice)
        # Divorcio inmediato (0x6f): cuesta 20 corazones; sin ellos falla.
        couples.propose(self.alice, self.bob)
        couples.answer(self.bob, self.alice, True)
        couples.marry(self.alice, 1)
        await bob.send(272, b"\x6f")
        self.assertEqual(await drain(bob), [(273, b"\x6f\x02")])
        profile = self.server.characters.profile(self.bob)
        profile["hearts"] = 25
        self.server.characters.update_profile(profile, self.bob)
        await bob.send(272, b"\x6f")
        sent_bob = await drain(bob)
        self.assertEqual(sent_bob[0], (273, b"\x6f\x01"))
        self.assertEqual((sent_bob[1][0], struct.unpack("<5I", sent_bob[1][1])[3]), (136, 5))
        self.assertEqual([body[0] for _, body in sent_bob[2:4]], [0x71, 0x0D])
        self.assertIsNone(couples.couple_of(self.bob))
        alice.close()
        bob.close()

    async def test_couple_shop_items(self):
        name = lambda text: text.encode().ljust(20, b"\0")
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        couples = self.server.couples
        item = lambda sn, kind, **extra: dict(dict(kind=11, sn=sn, name="Objeto", sell=True, condition="Default", currency="Cash",
                                                   dates="ALL", prices=[100, 200, 400, 1200], server_sn=sn, avatar_class="Common",
                                                   gender="1", max_quantity=1, minimum_level=0, couple_type=kind, wedding=False), **extra)
        self.server.item_prices = {"11:22": item(22, "NEW_COUPLE_ITEM_POS"), "11:5": item(5, "NEW_COUPLE_ITEM_JEWEL", dates="A|B|C"),
                                   "11:37": item(37, "NEW_COUPLE_ITEM_JEWEL", wedding=True), "11:1": item(1, "NEW_COUPLE_ITEM_JEWEL", condition="Basic")}
        profile = self.server.characters.profile(self.alice)
        profile["cash"] = 1000
        self.server.characters.update_profile(profile, self.alice)
        buy = lambda sn, duration=4: struct.pack("<BBIBBI", 3, 11, sn, duration, 0, 0)
        # Sin pareja: SHOP_SALE_FOR_COUPLE (10).
        await alice.send(104, buy(22))
        self.assertEqual((await drain(alice))[0][1][0], 10)
        couples.propose(self.alice, self.bob)
        couples.answer(self.bob, self.alice, True)
        # Compra de la pose 22 por un dia: el 105 lleva el SN tambien en el tercer u32 (con otro el cliente se cierra).
        await alice.send(104, buy(22, 1))
        reply = (await drain(alice))[0]
        self.assertEqual(reply[0], 105)
        result, kind, uid, sn, table_sn = struct.unpack_from("<BBIII", reply[1])
        self.assertEqual((result, kind, sn, table_sn), (1, 11, 22, 22))
        self.assertGreater(uid, 1000)
        self.assertEqual(self.server.characters.profile(self.alice)["cash"], 900)
        # Los dos ven el objeto en el inventario de pareja (272/7): los cuatro basicos y la pose.
        await bob.send(272, b"\x07")
        pages = await drain(bob)
        self.assertEqual([body[:3] for _, body in pages], [b"\x07\x01\x05", b"\x07\x01\x00"])
        self.assertEqual(struct.unpack_from("<II", pages[0][1], 3 + 4 * 29), (uid, 22))
        # Repetida, de boda sin estar casados, basica, o con una duracion que no se vende: no.
        for sn, duration, code in ((22, 4, 2), (37, 4, 20), (1, 4, 2), (5, 4, 2)):
            await alice.send(104, buy(sn, duration))
            self.assertEqual((await drain(alice))[0][1][0], code, sn)
        await alice.send(104, buy(5, 3))
        self.assertEqual((await drain(alice))[0][1][0], 1)
        self.assertEqual(self.server.characters.profile(self.alice)["cash"], 500)
        # Casados ya pueden comprar la joya de boda, pero no les alcanza: NOCASH (5).
        couples.marry(self.alice, 2)
        await alice.send(104, buy(37, 4))
        self.assertEqual((await drain(alice))[0][1][0], 5)
        # El diario usa la pose comprada; cuando la pareja ya no la tiene vuelve a la basica.
        message = b"Juntos".ljust(250, b"\0")
        await alice.send(272, b"\x06" + struct.pack("<8I", 22, uid, 3, 3, 4, 4, 1, 1) + struct.pack("<IB", 0, 0) + message)
        self.assertEqual(await drain(alice), [(273, b"\x06\x01")])
        await bob.send(272, b"\x05" + name("Alicia"))
        self.assertEqual(struct.unpack_from("<4I", (await drain(bob))[0][1], 6), (22, 3, 4, 1))
        with couples.connection:
            couples.connection.execute("UPDATE couple_items SET expires = 1 WHERE uid = ?", (uid,))
        await bob.send(272, b"\x05" + name("Alicia"))
        self.assertEqual(struct.unpack_from("<4I", (await drain(bob))[0][1], 6), (2, 3, 4, 1))
        # Al romper la pareja se pierden sus objetos.
        couples.break_up(self.alice)
        self.assertEqual(couples.connection.execute("SELECT COUNT(*) FROM couple_items").fetchone()[0], 0)
        alice.close()
        bob.close()

    async def test_dressing_room_toggle_is_answered(self):
        # Sin la respuesta 2010 la sala se queda bloqueada y no se puede ni salir.
        alice = await self.enter("alice", "secret1", "Alicia")
        await alice.send(25, create_room_body())
        await drain(alice)
        request = bytes.fromhex("0100000001000000000004")
        await alice.send(2009, request)
        self.assertEqual(await drain(alice), [(2010, request)])
        alice.close()

    async def test_community_and_invite_player_lists(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body())
        await drain(alice)
        # Comunidad > Canal: lista entera con reinicio; Alicia en la sala 1, Roberto en el lobby.
        await bob.send(171, b"")
        [(identifier, body)] = await drain(bob)
        self.assertEqual((identifier, body[0], body[1]), (172, 1, 2))
        rows = {struct.unpack_from("<I", body, 2 + 31 * i)[0]: struct.unpack_from("<I20sBBBI", body, 2 + 31 * i) for i in range(2)}
        self.assertEqual(rows[self.alice][1].rstrip(b"\0"), b"Alicia")
        self.assertEqual((rows[self.alice][4], rows[self.alice][5]), (0, 1))
        self.assertEqual(rows[self.bob][5], 0xFFFF)
        self.assertGreaterEqual(rows[self.bob][3], 1)
        # Invitar desde la sala: solo quien esta en el lobby, sin quien pregunta.
        await alice.send(131, b"")
        [(identifier, body)] = await drain(alice)
        self.assertEqual((identifier, body[0]), (132, 1))
        self.assertEqual(struct.unpack_from("<I", body, 1)[0], self.bob)
        self.assertEqual(body[7:27].rstrip(b"\0"), b"Roberto")
        alice.close()
        bob.close()

    async def test_room_is_full_at_eight(self):
        # 8 jugadores; despues entran a mirar hasta 8 espectadores, y luego la sala esta llena.
        session = room_runtime.RoomSession(FakeCatalog(), songs_path=self.server.songs_path)
        room = rooms.Room(1, session, rooms.Seat(1, 0, None, b"A", [0] * 5, 1, 1))
        for account in range(2, 17):
            room.join(rooms.Seat(account, 0, None, b"P", [0] * 5, 1, 1))
        with self.assertRaises(rooms.JoinRefused):
            room.join(rooms.Seat(99, 0, None, b"Z", [0] * 5, 1, 1))
        self.assertEqual((sorted(room.seats), sorted(room.watchers)), (list(range(8)), list(range(8))))
        self.assertEqual(sorted(session.humans), list(range(8)))
        watcher = room.watchers[0]
        self.assertEqual((watcher.account, watcher.group), (9, 1))
        # Los espectadores se anuncian con el grupo 1 (34 byte 5) y sin 41.
        self.assertEqual([(i, b[4:6]) for i, b in room.player_packets(watcher)], [(34, bytes((0, 1)))])

    async def test_watchers_toggle_chat_and_master(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body())
        await drain(alice)
        await bob.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
        await drain(bob)
        await drain(alice)
        room = self.server.rooms.room_of(self.alice)
        # 36: Roberto pasa a mirar; el 37 (resultado, puesto y grupo viejos y nuevos) llega a los dos.
        await bob.send(36, b"")
        moved = (37, bytes((1, 1, 0, 0, 1)))
        self.assertEqual((await drain_until(bob, lambda p: len(p) >= 1), await drain_until(alice, lambda p: len(p) >= 1)), ([moved], [moved]))
        self.assertEqual((sorted(room.seats), sorted(room.watchers), sorted(room.session.humans)), ([0], [0], [0]))
        # Lo que hace un espectador lleva su grupo delante: movimiento 50 y chat 48.
        await bob.send(49, bytes(20))
        self.assertEqual(await drain_until(alice, lambda p: len(p) >= 1), [(50, bytes((1, 0)) + bytes(20))])
        await drain(bob)
        await bob.send(47, b"\x00\x02hi")
        self.assertEqual((await drain_until(alice, lambda p: len(p) >= 1))[0][1][:3], bytes((0, 1, 0)))
        await drain(bob)
        # Un espectador no juega: sus notas no tienen respuesta.
        await bob.send(72, bytes(8))
        self.assertEqual(await drain(alice), [])
        # La lista de detalles de la sala lo cuenta como espectador.
        await alice.send(196, struct.pack("<I", 1))
        detail = (await drain_until(alice, lambda p: len(p) >= 1))[0][1]
        self.assertEqual((detail[49 + 24], detail[49 + 24 + 1 + 4:49 + 24 + 1 + 11]), (1, b"Roberto"))
        # El dueño no puede pasar a mirar (alguien tiene que llevar la sala): rechazo solo para el.
        await alice.send(36, b"")
        self.assertEqual((await drain_until(alice, lambda p: len(p) >= 1), await drain(bob)), ([(37, bytes(5))], []))
        # 175 sub 2 del dueño: devuelve a Roberto a jugar.
        await alice.send(175, bytes((2, 0, 1)))
        back = (37, bytes((1, 0, 1, 1, 0)))
        self.assertEqual((await drain_until(alice, lambda p: len(p) >= 1), await drain_until(bob, lambda p: len(p) >= 1)), ([back], [back]))
        self.assertEqual((sorted(room.seats), room.watchers, sorted(room.session.humans)), ([0, 1], {}, [0, 1]))
        alice.close()
        bob.close()

    async def test_horoscope_event_shop_and_special_emotion(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        await drain(alice)
        await alice.send(298, bytes((2, 7)))
        self.assertEqual(await alice.receive(), (299, b"\x00"))          # sin corazones
        profile = self.server.characters.profile(self.alice)
        profile.update(hearts=5)
        self.server.characters.update_profile(profile, self.alice)
        await alice.send(298, bytes((2, 7)))
        self.assertEqual(await alice.receive(), (299, bytes((1, 2, 7)) + struct.pack("<I", 4)))
        await alice.send(211, bytes((1,)) + struct.pack("<I", 1))
        self.assertEqual(await alice.receive(), (212, b"\x01"))
        # Emocion especial: sin sala u objeto, 1505 = 0; en la sala, gasta el objeto y la sala ve el efecto.
        await alice.send(1504, struct.pack("<I", 77))
        self.assertEqual(await alice.receive(), (1505, b"\x00"))
        await alice.send(25, create_room_body())
        await drain(alice)
        self.server.characters.connection.execute("INSERT INTO character_shop_items VALUES (3000050, ?, 8, 77, 4, 0, 0, 0, 'cash', 1)", (self.alice,))
        await alice.send(1504, struct.pack("<I", 77))
        self.assertEqual(await drain_until(alice, lambda p: len(p) >= 2),
                         [(128, struct.pack("<BBBI", 1, 1, 8, 3000050)), (1505, struct.pack("<BIII", 1, self.alice, 77, 0))])
        alice.close()

    async def test_shout_megaphone_and_visit_friend(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await drain(alice)
        # Grito gratis: llega a todos, tambien a quien grita; el segundo antes de 120 s no sale.
        await alice.send(539, b"\x04hola")
        expected = (540, b"Alicia".ljust(20, b"\0") + b"\x04hola")
        self.assertEqual((await alice.receive(), await bob.receive()), (expected, expected))
        await alice.send(539, b"\x04otra")
        self.assertEqual(await drain(bob), [])
        # Altavoz con Cash: sin saldo, 07; con saldo, 01 + 136 y el FF a todos.
        text = b"x" * 130
        request = bytes((3, 1, 2, 3, len(text))) + text
        await bob.send(560, request[:5 - 1] + bytes((4,)) + b"hola")
        self.assertEqual(await bob.receive(), (561, b"\x07"))
        profile = self.server.characters.profile(self.bob)
        profile.update(cash=1000)
        self.server.characters.update_profile(profile, self.bob)
        await bob.send(560, bytes((3, 1, 2, 3, 4)) + b"hola")
        self.assertEqual(await bob.receive(), (561, b"\x01"))
        self.assertEqual((await bob.receive())[0], 136)
        broadcast = (561, b"\xff" + b"Roberto".ljust(20, b"\0") + bytes((1, 2, 3, 4)) + b"hola")
        self.assertEqual((await bob.receive(), await alice.receive()), (broadcast, broadcast))
        self.assertEqual(self.server.characters.profile(self.bob)["cash"], 120)
        # Visitar: sin ser amigos, canal 0; siendo amigos, su canal y sala 303 (esta en el lobby).
        await bob.send(562, b"Alicia".ljust(20, b"\0"))
        identifier, answer = await bob.receive()
        self.assertEqual((identifier, struct.unpack_from("<HBI", answer, 20)), (563, (0, 0, 303)))
        self.server.messenger.request(self.bob, b"Alicia")
        self.server.messenger.accept(self.alice, self.bob)
        await drain(alice)
        await bob.send(562, b"Alicia".ljust(20, b"\0"))
        identifier, answer = await bob.receive()
        channel, flag, room_id = struct.unpack_from("<HBI", answer, 20)
        self.assertEqual((identifier, channel != 0, flag, room_id, answer[27:33]), (563, True, 0, 303, b"Alicia"))
        alice.close()
        bob.close()

    async def test_kick_dual_emotion_and_event_gauge(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body())
        await drain(alice)
        await bob.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
        await drain(bob)
        await drain(alice)
        # Emocion de dos: 58 -> 59 a B, 60 -> 61 a A, y el 66 llega a toda la sala como 67.
        await alice.send(58, struct.pack("<II", self.bob, 5))
        self.assertEqual(await bob.receive(), (59, struct.pack("<II", self.alice, 5)))
        await bob.send(60, struct.pack("<IBI", self.alice, 1, 5))
        self.assertEqual(await alice.receive(), (61, struct.pack("<BII", 1, self.bob, 5)))
        both = struct.pack("<IB", 5, 2) + struct.pack("<I16x", self.alice) + struct.pack("<I16x", self.bob)
        await alice.send(66, both)
        self.assertEqual((await alice.receive(), await bob.receive()), ((67, both), (67, both)))
        await alice.send(58, struct.pack("<II", 999, 5))   # no esta en la sala: texto 540, sin buscar cuentas
        self.assertEqual(await alice.receive(), (61, struct.pack("<BII", 3, 999, 5)))
        # Barra de tiempo de un evento: 2019 (sub, 3) desbloquea el boton.
        await bob.send(2018, struct.pack("<IBB", 0, 0, 7))
        self.assertEqual(await bob.receive(), (2019, bytes((7, 3))))
        # Solo el dueño expulsa. El expulsado recibe 31 <02>; los demas, 35 y 88 de su puesto.
        await bob.send(108, bytes((0, 0)))
        self.assertEqual(await drain(alice), [])
        await alice.send(108, bytes((1, 0)))
        self.assertEqual(await bob.receive(), (31, b"\x02"))
        packets = await drain(alice)
        self.assertIn((35, bytes((1, 0))), packets)
        self.assertIn((88, bytes((1, 0, 2))), packets)
        room = self.server.rooms.room_of(self.alice)
        self.assertEqual((room.seat_of(self.bob), self.bob in room.banned), (None, True))
        # No puede volver a esa sala (29 = 6).
        await bob.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
        self.assertEqual(await bob.receive(), (29, b"\x06"))
        alice.close()
        bob.close()

    async def test_watcher_becomes_master_when_players_leave(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await alice.send(25, create_room_body())
        await drain(alice)
        await bob.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
        await drain(bob)
        await bob.send(36, b"")
        await drain(bob)
        await drain(alice)
        room = self.server.rooms.room_of(self.alice)
        await alice.send(30, b"")
        packets = await drain(bob)
        self.assertIn((35, bytes((0, 0))), packets)
        self.assertIn((37, bytes((1, 0, 1, 0, 0))), packets)
        self.assertEqual([body[:2] for identifier, body in packets if identifier == 86], [bytes((0, 0))])
        self.assertEqual((sorted(room.seats), room.watchers, room.master_seat().account), ([0], {}, self.bob))
        bob.close()
        alice.close()

    async def test_watchers_stay_out_of_the_game(self):
        session = room_runtime.RoomSession(FakeCatalog(), songs_path=self.server.songs_path)
        room = rooms.Room(1, session, rooms.Seat(1, 0, None, b"A", [0] * 5, 1, 1))
        room.join(rooms.Seat(2, 0, None, b"B", [0] * 5, 1, 1))
        room.move(room.seats[1])
        self.assertEqual((sorted(session.humans), sorted(session.scores), sorted(room.watchers)), ([0], [0], [0]))
        # El 160 de un espectador lleva el grupo 1 delante.
        sent = []
        async def send(identifier, body):
            sent.append((identifier, body))
        room.seats[0].send = room.watchers[0].send = send
        await room.handle(room.watchers[0], 159, b"\x03")
        self.assertEqual(sent, [(160, bytes((1, 0, 3)))] * 2)

    async def test_quickmatch_and_note_box(self):
        alice = await self.enter("alice", "secret1", "Alicia")
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await drain(alice)
        await drain(bob)
        # Partida rapida de Fam sin Fam: la ventana falla, cancelar no puede y el sondeo se para.
        await alice.send(2040, b"\x01")
        self.assertEqual(await drain(alice), [(2041, b"\x01\x00")])
        await alice.send(2040, b"\x04" + bytes(14))
        await alice.send(2040, b"\x05")
        await alice.send(2040, b"\x06")
        self.assertEqual(await drain(alice), [(2041, b"\x05\x00"), (2041, b"\x06\x01")])
        # Mensaje instantaneo (541): Roberto lo ve (543) y le queda una nota en el buzon (2052 sub 2).
        name = lambda text: text.ljust(20, b"\0")
        await alice.send(541, name(b"Alicia") + b"\x01" + name(b"Roberto") + struct.pack("<IB", 7, 4) + b"hola")
        packets = await drain(bob)
        self.assertEqual([i for i, _ in packets], [543, 2052])
        note = packets[1][1]
        note_id, decoration = struct.unpack_from("<QI", note, 2)
        self.assertEqual((note[:2], decoration, note[14:20], note[34:39], len(note)), (b"\x02\x01", 7, b"Alicia", b"hola\0", 161))
        self.assertEqual(await drain(alice), [(542, b"\x01")])
        # Solo el dueño la borra (2051 sub 3), y una sola vez.
        await alice.send(2051, struct.pack("<BQ", 3, note_id))
        self.assertEqual(await drain(alice), [(2052, b"\x03\x00")])
        await bob.send(2051, struct.pack("<BQ", 3, note_id))
        self.assertEqual(await drain(bob), [(2052, struct.pack("<BBQ", 3, 1, note_id))])
        await bob.send(2051, struct.pack("<BQ", 3, note_id))
        self.assertEqual(await drain(bob), [(2052, b"\x03\x00")])
        alice.close()
        bob.close()

    async def test_vip_room_theme_persists_in_room_info_and_lobby_list(self):
        with self.server.characters.connection:
            self.server.characters.connection.execute(
                "INSERT INTO character_shop_items VALUES (3000099, ?, 8, 1406, 4, 0, 0, 0, 'cash', 1)",
                (self.alice,),
            )
        bob = await self.enter("bob_2", "secret2", "Roberto")
        await drain(bob)
        await bob.send(rooms.CS_ROOMLIST_LISTEN, b"")
        await drain(bob)
        alice = await self.enter("alice", "secret1", "Alicia")
        await drain(alice)
        await alice.send(25, create_room_body(b"Navidad VIP", theme_id=1406))
        packets = await drain_until(alice, lambda batch: any(pid == 39 for pid, _ in batch))
        pids = [pid for pid, _ in packets]
        self.assertLess(pids.index(86), pids.index(39))
        room_info = next(body for pid, body in packets if pid == 39)
        self.assertEqual(struct.unpack_from("<I", room_info, 34)[0], 1406)

        lobby_packets = await drain_until(bob, lambda batch: any(pid == 96 for pid, _ in batch))
        room_list_entry = [body for pid, body in lobby_packets if pid == 96][-1]
        self.assertEqual(struct.unpack_from("<I", room_list_entry, 27)[0], 1406)

        await bob.send(TEST_JOIN, struct.pack("<I", 1) + bytes(8))
        bob_packets = await drain_until(bob, lambda batch: any(pid == 39 for pid, _ in batch))
        bob_info = next(body for pid, body in bob_packets if pid == 39)
        self.assertEqual(struct.unpack_from("<I", bob_info, 34)[0], 1406)
        await drain(alice)

        # Editar la sala (38) a un tema no poseido revierte a 0 y a uno poseido vuelve a 1406.
        edit_header = bytes((2,)) + b"Navidad VIP".ljust(20, b"\0") + bytes((1,)) + bytes(8)
        await alice.send(38, edit_header + struct.pack("<I", 9999))
        updated = await drain_until(alice, lambda batch: any(pid == 39 for pid, _ in batch))
        self.assertEqual(struct.unpack_from("<I", next(body for pid, body in updated if pid == 39), 34)[0], 0)
        await drain(bob)

        await alice.send(38, edit_header + struct.pack("<I", 1406))
        restored = await drain_until(alice, lambda batch: any(pid == 39 for pid, _ in batch))
        self.assertEqual(struct.unpack_from("<I", next(body for pid, body in restored if pid == 39), 34)[0], 1406)

        # Un objeto general que no es tema (Corazon x10) no sirve como sala VIP aunque se tenga.
        with self.server.characters.connection:
            self.server.characters.connection.execute(
                "INSERT INTO character_shop_items VALUES (3000100, ?, 8, 34, 4, 0, 0, 0, 'cash', 1)", (self.alice,))
        await alice.send(38, edit_header + struct.pack("<I", 34))
        hearts = await drain_until(alice, lambda batch: any(pid == 39 for pid, _ in batch))
        self.assertEqual(struct.unpack_from("<I", next(body for pid, body in hearts if pid == 39), 34)[0], 0)
        await drain(bob)

        await bob.send(30, b"")
        await alice.send(30, b"")
        await drain(bob)
        await drain(alice)

        # Quien no posee el VIP crea sala normal (theme_id=0) aunque envie 1406.
        await bob.send(25, create_room_body(b"Sin VIP", theme_id=1406))
        no_vip_packets = await drain_until(bob, lambda batch: any(pid == 39 for pid, _ in batch))
        self.assertEqual(struct.unpack_from("<I", next(body for pid, body in no_vip_packets if pid == 39), 34)[0], 0)
        alice.close()
        bob.close()


PORTERO_SEED = bytes(range(32))
PORTERO_URL = "https://portero.example/cuentas"


def make_pass(seed=PORTERO_SEED, now=None, **claims):
    now = int(time.time() if now is None else now)
    header = {"alg": "EdDSA", "typ": "JWT", "kid": "prueba"}
    payload = {"iss": "r2beat-portero", "aud": "loveritmo", "sub": "10000231", "iat": now, "exp": now + 300,
               "jti": "jti-" + os.urandom(6).hex(), **claims}
    a = enenos_pass.b64u(json.dumps(header).encode())
    b = enenos_pass.b64u(json.dumps(payload).encode())
    return f"{a}.{b}." + enenos_pass.b64u(enenos_pass.sign(seed, f"{a}.{b}".encode()))


def portero_keys(seed=PORTERO_SEED):
    return enenos_pass.load_jwks({"keys": [{"kty": "OKP", "crv": "Ed25519", "alg": "EdDSA", "kid": "prueba",
                                            "x": enenos_pass.b64u(enenos_pass.public_key(seed))}]})


class MessengerStoreTests(unittest.TestCase):
    def test_friend_limit_applies_to_the_receiver_too(self):
        import sqlite3
        from servidor.juego import messenger
        connection = sqlite3.connect(":memory:")
        connection.execute("CREATE TABLE characters (account INTEGER PRIMARY KEY, creation BLOB)")
        for account in range(1, 5):
            connection.execute("INSERT INTO characters VALUES (?, ?)", (account, f"P{account}".encode().ljust(20, b"\0")))
        store = messenger.MessengerStore(connection)
        with mock.patch.object(messenger, "MAX_FRIENDS", 2):
            self.assertEqual(store.request(2, b"P1")[0], messenger.REQ_OK)
            self.assertEqual(store.request(3, b"P1")[0], messenger.REQ_OK)
            # P1 ya tiene dos solicitudes recibidas: una tercera no cabe en su lista.
            self.assertEqual(store.request(4, b"P1")[0], messenger.REQ_OVER_LIMIT)


class CreationAndShopTests(unittest.TestCase):
    ITEMS = {f"1:{sn}": {"condition": condition, "part": part, "avatar_class": form}
             for sn, condition, part, form in [
                 (7, "Basic", "Head", "Form_00_Female"), (6, "Basic", "Face", "Form_00_Female"),
                 (624, "Basic", "Tunic", "Form_00_Female"), (199, "Basic", "Pants", "Form_00_Female"),
                 (13, "Basic", "Shoes", "Form_00_Female"), (64, "SoldOut", "Head", "Form_00_Female"),
                 (90, "Basic", "Head", "Form_00_Male")]}

    def test_shop_guild_list_gets_an_answer_for_any_flag(self):
        # La tienda espera 471 a la lista de Fam (selector 15) antes de quitar el "Cargando".
        from servidor.juego.lobby_replies import lobby_reply
        for flag in (0, 0x62):
            self.assertEqual(lobby_reply(470, bytes((15, flag))), (471, bytes((15, 1, 0))))

    def test_song_rewards_and_levels(self):
        from servidor.juego.rewards import song_rewards, level_for_experience
        self.assertEqual(song_rewards(0), (0, 0))
        self.assertEqual(song_rewards(40180, 1, 2), (72, 360))   # primer puesto con dos personas: +20 %
        self.assertEqual(song_rewards(40180, 1, 1), (60, 300))
        self.assertEqual(song_rewards(10 ** 9), (32767, 32767))  # int16 del paquete 81
        from servidor.juego.progression import LEVEL_XP
        self.assertEqual((level_for_experience(LEVEL_XP[2] - 1), level_for_experience(LEVEL_XP[2])), (1, 2))

    def test_avatar_body_index_follows_the_clothes(self):
        # Primer y segundo argumento de 0x407a1e: genero e indice de cuerpo (1 chico, 2 chica).
        from servidor.juego import avatar_inventory
        from servidor.comun.protocol import encode_room_player
        catalog = {"7": {"part": "Head", "class": "Form_00_Female"}, "6": {"part": "Face", "class": "Form_00_Female"},
                   "624": {"part": "Tunic", "class": "Form_00_Female"}, "199": {"part": "Pants", "class": "Form_00_Female"},
                   "13": {"part": "Shoes", "class": "Form_00_Female"}}
        with mock.patch.object(avatar_inventory, "avatar_items", return_value=catalog):
            self.assertEqual(avatar_inventory.avatar_body([7, 6, 624, 199, 13]), (1, 2))
            body = encode_room_player(11, b"Probadora", [7, 6, 624, 199, 13])
            self.assertEqual((body[10], struct.unpack_from("<I", body, 105)[0]), (1, 2))
            self.assertEqual(avatar_inventory.avatar_body([1, 2, 3, 4, 5]), (0, 1))

    def test_only_basic_clothing_of_one_body_at_creation(self):
        from servidor.juego.avatar_inventory import creation_problem
        name = b"Alicia".ljust(20, b"\0")
        self.assertIsNone(creation_problem(name + struct.pack("<5I", 7, 6, 624, 199, 13), self.ITEMS))
        self.assertEqual(creation_problem(name + struct.pack("<5I", 64, 6, 624, 199, 13), self.ITEMS), "prenda_que_no_es_de_creacion")
        self.assertEqual(creation_problem(name + struct.pack("<5I", 90, 6, 624, 199, 13), self.ITEMS), "cuerpos_mezclados")
        self.assertEqual(creation_problem(name + struct.pack("<5I", 6, 7, 624, 199, 13), self.ITEMS), "ranuras_desordenadas")
        self.assertEqual(creation_problem(name + struct.pack("<5I", 1, 2, 3, 4, 5), self.ITEMS), "prenda_que_no_es_de_creacion")

    def test_creation_rejects_names_the_profile_panel_cannot_use(self):
        from servidor.juego.characters import CharacterStore
        store = CharacterStore(":memory:")
        self.addCleanup(store.close)
        for name in (b"A" * 20, b"Ali\x01cia", b"Ali\x81cia"):
            with self.assertRaises(ValueError):
                store.create(name.ljust(20, b"\0")[:20] + bytes(20), 1)
        store.create("Aliçia".encode("cp1252").ljust(20, b"\0") + bytes(20), 1)

    def test_name_lookup_sees_new_and_renamed_characters(self):
        from servidor.juego.characters import CharacterStore
        store = CharacterStore(":memory:")
        self.addCleanup(store.close)
        self.assertIsNone(store.account_by_name(b"ALICIA"))
        store.create(b"Alicia".ljust(20, b"\0") + bytes(20), 1)
        self.assertEqual(store.account_by_name(b"alicia"), 1)
        with store.connection:
            store.connection.execute("UPDATE characters SET creation = ? WHERE account = 1", (b"Marta".ljust(20, b"\0") + bytes(20),))
        self.assertIsNone(store.account_by_name(b"alicia"))
        self.assertEqual(store.account_by_name(b"MARTA"), 1)

    def test_large_inventories_fit_in_packets(self):
        from servidor.juego.avatar_inventory import inventory_packets
        for size in (25, 29, 33):
            packets = inventory_packets([bytes(size)] * 600)
            self.assertTrue(all(len(packet) <= 8188 for packet in packets), size)
            self.assertEqual(sum(packet[0] for packet in packets), 600)

    def test_unknown_tutorials_are_not_stored(self):
        from servidor.juego.tutorials import TutorialStore
        store = TutorialStore()
        self.addCleanup(store.close)
        store.complete(b"\x01" + struct.pack("<I", 3), 1)
        with self.assertRaises(ValueError):
            store.complete(b"\x01" + struct.pack("<I", 777777), 1)
        self.assertEqual(store.ids(1), (3,))


class RankingTests(unittest.TestCase):
    def setUp(self):
        from servidor.juego import ranking
        from servidor.juego.characters import CharacterStore
        from servidor.juego.couple import CoupleStore
        self.ranking = ranking
        self.store = CharacterStore(":memory:")
        for account, name, level in ((1, b"Alicia", 3), (2, b"Roberto", 9), (3, b"Carla", 5), (4, b"Dani", 1), (5, b"Eva", 2)):
            self.store.create(name.ljust(20, b"\0") + struct.pack("<5I", 1, 2, 3, 4, 5), account)
            profile = self.store.profile(account)
            profile.update(level=level, experience=level * 100)
            self.store.update_profile(profile, account)
        couples = CoupleStore(self.store.connection)
        couples.propose(1, 2)
        couples.answer(2, 1, True)
        self.rankings = ranking.Rankings(self.store)

    def test_summary_has_both_parts_with_matching_counts(self):
        (first_id, first), (second_id, second) = self.rankings.summary()
        self.assertEqual((first_id, second_id, first[0], second[0]), (232, 232, 0, 1))
        self.assertEqual(first[1:3], bytes((1, 5)))                    # una pagina, 5 jugadores
        rank, account, name, sex, level, value, before = struct.unpack_from("<II20sBBII", first, 3)
        self.assertEqual((rank, account, name.rstrip(b"\0"), level, value), (1, 2, b"Roberto", 9, 900))
        users = 3 + 3 * 5 * 38
        self.assertEqual(first[users:users + 2], bytes((1, 0)))        # Fam vacio
        self.assertEqual(first[users + 2:users + 4], bytes((1, 1)))    # una pareja
        self.assertEqual(len(first), users + 4 + 66 + 2 + 2)           # bodas y guerra vacias
        self.assertEqual(len(second), 1 + 2 * 5 * 38 + 66)

    def test_pages_search_and_top(self):
        [(identifier, body)] = self.rankings.page(bytes((0, 1)))       # puestos 4 y 5
        self.assertEqual((identifier, body[:2], struct.unpack_from("<I", body, 2)[0]), (234, bytes((0, 2)), 4))
        self.assertEqual(self.rankings.find(bytes((0,)) + b"roberto".ljust(20, b"\0"))[0][1][:3], bytes((0, 0, 1)))
        self.assertEqual(self.rankings.find(bytes((0,)) + b"Dani".ljust(20, b"\0"))[0][1][:3], bytes((0, 1, 2)))
        self.assertEqual(self.rankings.find(bytes((0,)) + b"Nadie".ljust(20, b"\0")), [(236, bytes((0, 0, 0)))])
        self.assertEqual(self.rankings.top(bytes((0x20,))), [(286, bytes((0x20, 0)))])   # sin foto de la semana pasada
        self.assertEqual(self.rankings.top(bytes((4,)))[0][1][:2], bytes((4, 1)))

    def test_last_week_snapshot_and_previous_rank(self):
        now = [1_700_000_000.0]
        rankings = self.ranking.Rankings(self.store, clock=lambda: now[0])
        self.assertEqual(rankings.request(285, bytes((0x20,))), [(286, bytes((0x20, 0)))])   # primera semana: sin foto
        profile = self.store.profile(4)
        profile.update(level=20, experience=2000)
        self.store.update_profile(profile, 4)
        self.assertEqual(rankings.request(285, bytes((0x20,))), [(286, bytes((0x20, 0)))])   # misma semana
        now[0] += 7 * 86400
        [(_, last)] = rankings.request(285, bytes((0x20,)))
        self.assertEqual((last[:2], struct.unpack_from("<II", last, 2)), (bytes((0x20, 5)), (1, 4)))   # Dani ya era primero
        profile.update(level=1, experience=100)
        self.store.update_profile(profile, 4)
        (_, first), _ = rankings.request(231, b"")
        rank, account, _, _, _, _, before = struct.unpack_from("<II20sBBII", first, 3)
        self.assertEqual((rank, account, before), (1, 2, 2))                                      # Roberto era segundo
        self.assertEqual(struct.unpack_from("<II", first, 3 + 4 * 38), (5, 4))                     # Dani, quinto, era primero
        self.assertEqual(struct.unpack_from("<I", first, 3 + 4 * 38 + 34)[0], 1)
        self.assertEqual(self.ranking.Rankings(self.store, clock=lambda: now[0]).request(285, bytes((0x24,)))[0][1][:2], bytes((0x24, 1)))


class ChangeEquipTests(unittest.TestCase):
    def test_change_equip_layout(self):
        from servidor.comun import protocol
        with mock.patch("servidor.juego.avatar_inventory.avatar_body", lambda appearance: (2, 2)):
            body = protocol.encode_change_equip(7, b"Eva", [11, 12, 13, 14, 15])
        self.assertEqual(len(body), 58)
        self.assertEqual(struct.unpack_from("<8I", body), (7, 2, 11, 12, 13, 14, 15, 0xFFFFFFFF))
        self.assertEqual((body[37:40], body[57]), (b"Eva", 0))


class FamTests(unittest.TestCase):
    def setUp(self):
        from servidor.juego import fam
        from servidor.juego.characters import CharacterStore
        self.fam = fam
        self.store = CharacterStore(":memory:")
        for account, name in ((1, b"Alicia"), (2, b"Roberto"), (3, b"Carla")):
            self.store.create(name.ljust(20, b"\0") + struct.pack("<5I", 1, 2, 3, 4, 5), account)
        self.now = 1_700_000_000.0
        self.fams = fam.FamStore(self.store, clock=lambda: self.now)
        self.online = lambda account: True

    def send(self, account, identifier, body=b""):
        return self.fams.request(account, identifier, bytes(body), self.online)

    def create(self):
        self.store.connection.execute("INSERT INTO character_shop_items VALUES (3000001, 1, 8, 1, 4, 0, 0, 0, 'beat', 1)")
        return self.send(1, 408, b"Bailarines".ljust(20, b"\0") + b"Hola".ljust(100, b"\0") + struct.pack("<I", 7))

    def test_create_info_and_members(self):
        self.assertEqual(self.send(1, 404), [(None, 405, b"\x02")])
        self.assertEqual(self.send(1, 408, b"Bailarines".ljust(20, b"\0") + bytes(104)), [(None, 409, b"\x04")])   # sin el objeto
        self.assertEqual(self.create(), [(None, 128, struct.pack("<BBBI", 1, 1, 8, 3000001)), (None, 409, b"\x01")])
        [(_, identifier, info)] = self.send(1, 404)
        self.assertEqual((identifier, len(info), info[0], struct.unpack_from("<I", info, 1)[0], info[5:15]), (405, 1162, 1, 7, b"Bailarines"))
        self.assertEqual(info[25:31], b"Alicia")
        ranks_payload = b"".join(name.ljust(20, b"\0") for name in (b"Lider", b"Sub", b"Vet", b"Act", b"Miem"))
        self.assertEqual(self.send(1, 432, ranks_payload), [(1, 434, ranks_payload)])
        [(_, _, info_after_ranks)] = self.send(1, 404)
        self.assertEqual((len(info_after_ranks), info_after_ranks[978:1078]), (1162, ranks_payload))
        [(_, identifier, members)] = self.send(1, 406)
        self.assertEqual((identifier, len(members), members[0], members[1 + 6:1 + 12], members[1 + 26]), (407, 40, 1, b"Alicia", 1))
        with mock.patch("servidor.juego.avatar_inventory.avatar_body", lambda appearance: (1, 2)):
            [(_, _, female_members)] = self.send(1, 406)
            self.assertEqual(female_members[1 + 5], 1)
            [(_, _, female_newfam)] = self.send(1, 470, b"\x01" + b"Alicia".ljust(20, b"\0"))
            self.assertEqual(female_newfam[1127 + 24], 1)
        self.assertEqual(self.fams.tag(1), (7, b"Bailarines"))
        self.assertEqual(self.send(2, 408, b"bailarines".ljust(20, b"\0") + bytes(104)), [(None, 409, b"\x02")])  # nombre usado

    def test_invite_join_class_chat_and_kick(self):
        self.create()
        self.assertEqual(self.send(1, 410, b"Roberto".ljust(20, b"\0")),
                         [(2, 412, struct.pack("<I", 7) + b"Bailarines".ljust(20, b"\0") + b"Alicia".ljust(20, b"\0")),
                          (None, 411, b"\x01" + b"Roberto".ljust(20, b"\0"))])
        joined = self.send(2, 413, b"\x01" + struct.pack("<I", 7) + b"Alicia".ljust(20, b"\0"))
        self.assertEqual([(target, identifier) for target, identifier, _ in joined], [(1, 415), (2, 415), (1, 411)])
        self.assertEqual(len(joined[0][2]), 32)
        self.assertEqual(self.send(2, 410, b"Carla".ljust(20, b"\0"))[0][1:], (411, b"\x04" + b"Carla".ljust(20, b"\0")))   # sin autoridad
        self.assertEqual(self.send(1, 423, struct.pack("<IB", 2, 2)), [(1, 424, struct.pack("<IB", 2, 2)), (2, 424, struct.pack("<IB", 2, 2))])
        self.assertEqual(self.send(2, 423, struct.pack("<IB", 1, 3)), [])                                                    # al lider no
        self.assertEqual(self.send(2, 437, b"\x02hi"), [(1, 438, b"Roberto".ljust(20, b"\0") + b"\x02hi"), (2, 438, b"Roberto".ljust(20, b"\0") + b"\x02hi")])
        self.assertEqual(self.send(1, 421), [(None, 422, b"\x02")])                                                       # quedan miembros
        self.assertEqual(self.send(1, 418, struct.pack("<I", 1)), [(None, 419, struct.pack("<BII", 3, 1, 1))])            # el lider no sale
        kicked = self.send(1, 418, struct.pack("<I", 2))
        self.assertEqual(kicked, [(1, 419, struct.pack("<BII", 1, 1, 2)), (2, 419, struct.pack("<BII", 1, 1, 2))])
        self.assertIsNone(self.fams.membership(2))
        self.assertEqual(self.send(1, 421), [(None, 422, b"\x01")])
        self.assertIsNone(self.fams.fam_of(1))

    def test_new_fam_requests_attendance_inventory_and_board(self):
        self.create()
        name = b"Bailarines".ljust(20, b"\0")
        [(_, _, info)] = self.send(3, 470, b"\x01" + name)
        self.assertEqual((info[:2], len(info), info[6:16], struct.unpack_from("<II", info, 26)), (bytes((1, 1)), 1127 + 38, b"Bailarines", (7, 1)))
        self.assertEqual(self.send(3, 470, b"\x01" + b"Carla".ljust(20, b"\0")), [(None, 471, bytes((1, 0)))])
        [(_, _, by_char)] = self.send(3, 470, b"\x01" + b"Alicia".ljust(20, b"\0"))
        self.assertEqual((by_char[:2], len(by_char), by_char[6:16]), (bytes((1, 1)), 1127 + 38, b"Bailarines"))
        self.assertEqual(self.send(3, 470, b"\x01" + b"Nadie".ljust(20, b"\0")), [(None, 471, bytes((1, 0)))])
        self.assertEqual(self.send(3, 470, b"\x0a" + name), [(None, 471, b"\x0a\x01" + name)])
        self.assertEqual(self.send(3, 470, b"\x09"), [(None, 471, b"\x09\x01" + name)])
        [(_, _, requests)] = self.send(1, 470, b"\x0c")
        self.assertEqual((requests[:3], struct.unpack_from("<I", requests, 3)[0], requests[8:13]), (bytes((0x0C, 1, 1)), 3, b"Carla"))
        text = b"Bienvenida a %FAMNAME%"
        answer = self.send(1, 470, b"\x0d" + struct.pack("<IBB", 3, 1, len(text)) + text)
        self.assertEqual([entry[:2] for entry in answer], [(1, 415), (3, 415), ("mail", 3), (None, 471)])
        self.assertEqual(answer[2][2], b"Bienvenida a Bailarines")
        self.assertEqual(self.fams.membership(3)["class"], 5)
        # Asistencia una vez al dia: +10 puntos de Fam.
        attend = self.send(3, 470, b"\x03")[0][2]
        self.assertEqual((attend[:2], len(attend)), (bytes((3, 1)), 12))
        self.assertEqual(self.send(3, 470, b"\x03"), [(None, 471, bytes((3, 0)))])
        self.assertEqual(self.fams.fam_of(1)["points"], 10)
        self.assertEqual(self.send(1, 470, b"\x04"), [(None, 471, bytes((4, 0)))])              # faltan puntos para el nivel 2
        # Inventario: el skin y la pagina vacia que cierra la lista.
        inventory = self.send(1, 470, b"\x0f")
        self.assertEqual([payload[:3] for _, _, payload in inventory], [bytes((0x0F, 1, 1)), bytes((0x0F, 1, 0))])
        self.assertEqual((len(inventory[0][2]), struct.unpack_from("<I", inventory[0][2], 7)[0]), (3 + 29, 1))
        # Tablon: escribir devuelve la lista, borrar devuelve el id.
        [(_, identifier, page)] = self.send(3, 2036, b"\x02" + b"Hola Fam".ljust(100, b"\0"))
        self.assertEqual((identifier, page[:4], len(page), page[8:13]), (2037, bytes((2, 1, 1, 1)), 4 + 131, b"Carla"))
        [(_, b_id, b_page)] = self.send(1, 2036, b"\x01" + b"Alicia".ljust(20, b"\0"))
        self.assertEqual((b_id, b_page[:4], len(b_page)), (2037, bytes((1, 1, 1, 1)), 4 + 131))
        post = struct.unpack_from("<I", page, 4)[0]
        self.assertEqual(self.send(2, 2036, b"\x03" + struct.pack("<I", post)), [(None, 2037, b"\x04")])      # no es de su Fam
        self.assertEqual(self.send(1, 2036, b"\x03" + struct.pack("<I", post)), [(None, 2037, struct.pack("<BI", 3, post))])
        self.assertEqual(self.fams.presence(1, 1), [(3, 486, struct.pack("<IBB", 1, 1, 1))])

    def test_story_war_and_fam_ranking(self):
        from servidor.juego import ranking
        self.create()
        self.send(1, 410, b"Roberto".ljust(20, b"\0"))
        self.send(2, 413, b"\x01" + struct.pack("<I", 7) + b"Alicia".ljust(20, b"\0"))
        fam_id = self.fams.fam_of(1)["id"]
        # Historia 1: objetivo 10, recompensa 1000 puntos de Fam.
        self.assertEqual(self.send(1, 2083, struct.pack("<HIQ", 1, 4, fam_id)), [(None, 2084, struct.pack("<BHHIQ", 0, 1, 0, 4, 0))])
        self.assertEqual(self.send(1, 470, b"\x13" + struct.pack("<H", 1)), [(None, 471, bytes((0x13, 0)))])   # aun no llega
        self.assertEqual(self.send(2, 2083, struct.pack("<HIQ", 1, 50, fam_id))[0][2], struct.pack("<BHHIQ", 0, 1, 0, 10, 0))
        self.assertEqual(self.send(3, 2083, struct.pack("<HIQ", 1, 5, 0)), [])                                     # sin Fam
        state = struct.pack("<BHHI", 1, 2, 0, 0)
        self.assertEqual(self.send(1, 470, b"\x13" + struct.pack("<H", 1)), [(None, 471, b"\x13" + state), (2, 471, b"\x12" + state)])
        self.assertEqual(self.fams.fam_of(1)["points"], 1000)
        [(_, _, info)] = self.send(1, 470, b"\x01" + b"Bailarines".ljust(20, b"\0"))
        # Guerra: Carla crea otra Fam y gana a la de Alicia en Batalla Fam.
        self.store.connection.execute("INSERT INTO character_shop_items VALUES (3000002, 3, 8, 1, 4, 0, 0, 0, 'beat', 1)")
        self.send(3, 408, b"Rivales".ljust(20, b"\0") + bytes(100) + struct.pack("<I", 9))
        self.assertIsNone(self.fams.record_war({1: [1], 2: [2]}, {1: 2, 2: 1}))                                  # misma Fam
        war = self.fams.record_war({1: [1, 2], 2: [3]}, {1: 1, 2: 2})
        self.assertEqual(war["results"], {1: self.fam.WAR_LOSS, 2: self.fam.WAR_WIN})
        [(_, _, records)] = self.send(1, 470, b"\x06")
        self.assertEqual((records[:2], len(records), records[6:13], records[26:29], records[30]), (bytes((6, 1)), 2 + 29, b"Rivales", struct.pack("<H", 2023) + bytes((11,)), 3))
        self.assertEqual(self.send(3, 470, b"\x07"), [(None, 471, bytes((7, 1)) + struct.pack("<6I", 1, 0, 0, 3, 0, 0))])
        # Ganadores de la Batalla Fam (0x18): la semana en curso aun no cuenta; la siguiente, Rivales gana la 1.
        self.assertEqual(self.send(1, 470, b"\x18"), [(None, 471, bytes((0x18, 0)))])
        monday = datetime.fromtimestamp(self.now).date() - timedelta(days=datetime.fromtimestamp(self.now).weekday())
        self.now += 7 * 86400
        end = monday + timedelta(days=6)
        self.assertEqual(self.send(1, 470, b"\x18"), [(None, 471, bytes((0x18, 1)) + struct.pack("<I20s6I", 1, b"Rivales", monday.year, monday.month,
                                                                                            monday.day, end.year, end.month, end.day))])
        self.now -= 7 * 86400
        # Ranking: Fam por puntos (Alicia 1000 + 5) y guerra (solo Fam con guerras).
        rankings = ranking.Rankings(self.store)
        [(_, fams)] = rankings.top(bytes((3,)))
        self.assertEqual((fams[:2], len(fams), fams[10:20], struct.unpack_from("<I", fams, 30)[0], fams[34:40]), (bytes((3, 2)), 2 + 2 * 69, b"Bailarines", 7, b"Alicia"))
        self.assertEqual(struct.unpack_from("<II", fams, 2 + 57), (1005, 1))
        [(_, wars)] = rankings.top(bytes((6,)))
        self.assertEqual((wars[:2], len(wars), wars[10:17], struct.unpack_from("<I", wars, 2 + 57)[0]), (bytes((6, 2)), 2 + 2 * 81, b"Rivales", 3))
        self.assertEqual(rankings.find(bytes((3,)) + b"rivales".ljust(20, b"\0"))[0][1][:3], bytes((3, 0, 1)))
        self.assertEqual(rankings.find(bytes((3,)) + b"Nadie".ljust(20, b"\0")), [(236, bytes((3, 0, 0)))])

    def test_fam_tag_in_room_and_profile(self):
        from servidor.comun import protocol
        with mock.patch("servidor.juego.avatar_inventory.avatar_body", lambda appearance: (1, 1)):
            player = protocol.encode_room_player(5, b"Eva", [1, 2, 3, 4, 5], fam=(7, b"Bailarines"))
        self.assertEqual((struct.unpack_from("<I", player, 73)[0], player[77:87], player[16:19]), (7, b"Bailarines", b"Eva"))
        info = self.fam.apply_charinfo(bytes(413), (7, b"Bailarines"))
        self.assertEqual((struct.unpack_from("<I", info, 28)[0], info[32:42]), (7, b"Bailarines"))
        self.assertEqual(self.fam.apply_charinfo(bytes(413), None), bytes(413))


class FamQuickMatchTests(unittest.TestCase):
    def setUp(self):
        from servidor.juego import fam_quickmatch
        self.qm_module = fam_quickmatch
        # Fam 1: cuentas 11, 12, 13; Fam 2: 21, 22; Fam 3: 31, 32. Todas conectadas salvo la 13.
        fams = mock.Mock()
        fams.membership = lambda a: {"fam": a // 10} if a // 10 in (1, 2, 3) else None
        fams.accounts = lambda fam: [a for a in (11, 12, 13, 21, 22, 31, 32) if a // 10 == fam]
        fams.name_of = lambda a: b"P%d" % a
        self.now = 0.0
        self.qm = fam_quickmatch.FamQuickMatch(fams, lambda a: a != 13, clock=lambda: self.now)

    def register(self, *ids):
        return self.qm.request(ids[0], bytes((2, len(ids))) + struct.pack(f"<{len(ids)}I", *ids))

    def test_register_pair_room_and_teams(self):
        qm = self.qm
        self.assertEqual(qm.request(11, b"\x01"), [(11, bytes((1, 1, 0, 1)) + struct.pack("<I", 12))])
        # No vale: sin conexion (13), de otra Fam (21) o sin ser el primero quien pide.
        for ids in ((11, 13), (11, 21)):
            self.assertEqual(self.register(*ids), [(ids[0], b"\x02\x00")])
        self.assertEqual(qm.request(11, b"\x02\x02" + struct.pack("<II", 12, 11)), [(11, b"\x02\x00")])
        registered = b"\x02\x01" + b"P11".ljust(20, b"\0")
        self.assertEqual(self.register(11, 12), [(11, registered), (12, registered)])
        self.assertEqual(qm.request(12, b"\x06"), [(12, b"\x06\x00")])
        self.assertEqual(qm.request(11, b"\x01"), [(11, bytes((1, 1, 2)) + struct.pack("<II", 11, 12) + b"\x00")])
        # Otra Fam de dos: se emparejan y crea la sala quien registro primero.
        out = self.register(21, 22)
        self.assertEqual(out[-1], (11, b"\x03\x01"))
        self.assertEqual(qm.request(22, b"\x06"), [(22, b"\x06\x01")])
        self.assertEqual(qm.request(22, b"\x05"), [(22, b"\x05\x00")])
        replies, teams = qm.room(11, 501, 7, b"1234")
        self.assertEqual(teams, {11: 1, 12: 1, 21: 2, 22: 2})
        joined = b"\x04\x01" + struct.pack("<IHI", 11, 501, 7) + b"1234".ljust(8, b"\0")
        self.assertEqual(replies, [(12, joined), (21, joined), (22, joined)])
        self.assertEqual(qm.room(11, 501, 7, b"1234"), ([], None))

    def test_cancel_and_creator_timeout(self):
        qm = self.qm
        self.register(31, 32)
        self.assertEqual(qm.request(32, b"\x05"), [(31, b"\x05\x01" + struct.pack("<I", 32)), (32, b"\x05\x01" + struct.pack("<I", 32))])
        self.register(11, 12)
        self.register(21, 22)
        # El creador (11) no crea la sala a tiempo: su Fam sale y la otra vuelve a la cola (08).
        self.now += self.qm_module.WAIT_ROOM_S + 1
        out = qm.request(21, b"\x06")
        self.assertIn((21, b"\x08"), out)
        self.assertIn((12, b"\x05\x01" + struct.pack("<I", 11)), out)
        self.assertEqual(out[-1], (21, b"\x06\x00"))


class AudioOverlayTests(unittest.TestCase):
    def test_setup_choices_exact_then_spliced_codebook(self):
        from cliente.prepare_audio_overlay import setup_choices
        setup = lambda body: [b"id", b"comment", b"\x05vorbis" + body]
        tail = bytes(range(64)) + b"resto del codebook"
        exact, other = ("a.ogg", setup(b"cabecera" + tail)), ("b.ogg", setup(b"otra" + bytes(range(64)) + b"distinto del final"))
        self.assertEqual([(d, m) for d, _, m in setup_choices([other, exact], tail)], [("a.ogg", "matching_setup_suffix")])
        # Sin sufijo exacto: empalme en el punto donde empieza el ancla de 64 bytes.
        same = len(other[1][2]) - len(tail)
        [(donor, packets, mode)] = setup_choices([other], tail)
        self.assertEqual((donor, mode, packets[2]), ("b.ogg", "spliced_setup_codebook", other[1][2][:same] + tail))
        self.assertEqual(setup_choices([other], b"corto"), [])
        self.assertEqual(setup_choices([other], bytes(64) + b"x"), [])


class WeddingExtrasTests(unittest.TestCase):
    def setUp(self):
        from servidor.juego import wedding
        from servidor.juego.characters import CharacterStore
        from servidor.juego.couple import CoupleStore
        self.wedding = wedding
        self.store = CharacterStore(":memory:")
        for account, name in ((1, b"Alicia"), (2, b"Roberto")):
            self.store.create(name.ljust(20, b"\0") + struct.pack("<5I", 1, 2, 3, 4, 5), account)
        self.couples = CoupleStore(self.store.connection)
        self.couples.propose(1, 2)
        self.couples.answer(2, 1, True)
        self.mailed = []
        mail = mock.Mock()
        mail.system_mail.side_effect = lambda owner, title, text, kind, sn, duration: self.mailed.append((owner, kind, sn)) or (526, b"m")
        self.extras = wedding.WeddingExtras(self.couples, self.store, mail, gender=lambda a: "Female" if a == 1 else "Male", clock=lambda: 1000)

    def test_single_couples_get_no_wedding_extras(self):
        self.assertEqual(self.extras.request(1, bytes((0x98,)))[0], bytes((0x98, 0)))
        self.assertEqual(self.extras.request(1, bytes((0xA1,)))[0], bytes((0xA1, 1, 0)))
        self.assertEqual(self.extras.request(1, bytes((0xA4,)))[0], bytes((0xA4, 3)))

    def test_love_story_wedding_story_and_ring(self):
        self.couples.marry(1, 1)
        love = lambda *values: struct.pack("<BII", 0x97, *values)
        self.assertEqual(self.extras.request(1, love(1, 4))[0], love(1, 4))
        self.assertEqual(self.extras.request(1, bytes((0x98,)))[0], bytes((0x98, 0)))     # faltan 6 de 10
        self.assertEqual(self.extras.request(2, love(1, 50))[0], love(1, 10))              # la cuenta es de la pareja
        self.assertEqual(self.extras.request(1, bytes((0x98,)))[0], struct.pack("<BBIIB", 0x98, 1, 2, 0, 1))
        self.assertEqual(self.extras.request(1, love(1, 5))[0], love(2, 0))                # historia ya cobrada
        # Historia de boda 1 (objetivo 2, 800 EXP) y despues la 2.
        self.assertEqual(self.extras.request(1, struct.pack("<BII", 0xAA, 1, 2))[0], struct.pack("<BBII", 0xAA, 1, 1, 2))
        self.assertEqual(self.extras.request(2, struct.pack("<BI", 0xAB, 1))[0], struct.pack("<BBII", 0xAB, 1, 2, 0))
        self.assertEqual(self.extras.request(2, struct.pack("<BI", 0xAB, 2))[0], bytes((0xAB, 0)))
        state = self.extras.state(1)
        self.assertEqual((state["wedding_exp"], self.wedding.wedding_level(state["wedding_exp"]), self.wedding.ring(state["wedding_exp"])), (3800, 2, 1))
        self.assertEqual(self.wedding.ring(28127807), 12)
        payload = self.extras.apply_info(bytes(375), 1)
        self.assertEqual((payload[40], struct.unpack_from("<II", payload, 41), struct.unpack_from("<I", payload, 49)[0]), (1, (2, 0), 2))
        # La recompensa especial (accesorio) llega por correo a cada uno con el SN de su genero.
        self.couples.connection.execute("UPDATE couples SET story_idx = 210, story_progress = 50000")
        self.extras.request(1, struct.pack("<BI", 0xAB, 210))
        self.assertEqual(self.mailed, [(1, 7, 3377), (2, 7, 3376)])

    def test_infinite_memory_removes_expiry(self):
        self.couples.marry(1, 1)
        connection = self.store.connection
        connection.execute("INSERT INTO character_shop_items VALUES (3000001, 1, 8, 357, 4, 0, 0, 0, 'cash', 1)")
        connection.execute("INSERT INTO character_shop_items VALUES (3000002, 1, 1, 60, 2, 999999, 0, 0, 'beat', 1)")
        reply, notices, _ = self.extras.request(1, struct.pack("<BI", 0xA5, 3000002))
        self.assertEqual((reply, notices), (struct.pack("<BBI", 0xA5, 1, 3000002), [(1, [(128, struct.pack("<BBBI", 1, 1, 8, 3000001))])]))
        self.assertEqual(connection.execute("SELECT expires FROM character_shop_items WHERE uid = 3000002").fetchone(), (0,))
        self.assertEqual(self.extras.request(1, struct.pack("<BI", 0xA5, 3000002))[0], bytes((0xA5, 0)))   # ya no hay 357


class ShoutTests(unittest.TestCase):
    def setUp(self):
        from servidor.juego import shout
        from servidor.juego.characters import CharacterStore
        self.shout = shout
        self.store = CharacterStore(":memory:")
        self.store.create(b"Alicia".ljust(20, b"\0") + struct.pack("<5I", 1, 2, 3, 4, 5), 1)
        self.now = 1000.0
        self.shouts = shout.Shouts(self.store, {}, clock=lambda: self.now)

    def test_free_shout_waits_two_minutes(self):
        self.assertEqual(self.shouts.free(1, b"Alicia", b"\x02hi"), (540, b"Alicia".ljust(20, b"\0") + b"\x02hi"))
        self.assertIsNone(self.shouts.free(1, b"Alicia", b"\x02hi"))
        self.now += 120
        self.assertIsNotNone(self.shouts.free(1, b"Alicia", b"\x02hi"))
        self.assertIsNone(self.shouts.free(1, b"Alicia", b"\x05hi"))      # longitud que no cuadra

    def test_megaphone_hearts_coupon_and_limits(self):
        profile = self.store.profile(1)
        profile.update(hearts=100)
        self.store.update_profile(profile, 1)
        mine, everyone, detail = self.shouts.paid(1, b"Alicia", bytes((4, 2, 0, 0, 2)) + b"hi")
        self.assertEqual((mine[0], everyone[1][21:25], detail["price"]), ((561, b"\x01"), bytes((2, 0, 0, 2)), 24))
        self.assertEqual(self.store.profile(1)["hearts"], 76)
        self.assertEqual(self.shouts.paid(1, b"Alicia", bytes((3, 1, 10, 0, 2)) + b"hi")[0], [(561, b"\x08")])   # categoria > 9
        long = b"y" * 200
        self.assertEqual(len(self.shout.encode_broadcast(b"A", 1, 0, 0, long)), 1 + 20 + 4 + 120)
        # Cupon por 184: gasta el cupon (128) y difunde; sin cupon, 08.
        coupon = struct.pack("<I", 25) + bytes((1, 0, 0, 2)) + b"hi"
        self.assertEqual(self.shouts.coupon(1, b"Alicia", coupon)[0], [(561, b"\x08")])
        self.store.connection.execute("INSERT INTO character_shop_items VALUES (4000001, 1, 8, 25, 0, 0, 0, 0, 'cash', 1)")
        mine, everyone, _ = self.shouts.coupon(1, b"Alicia", coupon)
        self.assertEqual(mine, [(561, b"\x01"), (128, struct.pack("<BBBI", 1, 1, 8, 4000001))])
        self.assertIsNone(self.shouts.coupon(1, b"Alicia", struct.pack("<I", 34)))   # corazones: lo usa la tienda


class ShopSellTests(unittest.TestCase):
    def setUp(self):
        from servidor.juego import shop
        from servidor.juego.characters import CharacterStore
        self.shop = shop
        self.store = CharacterStore(":memory:")
        self.store.create(b"Alicia".ljust(20, b"\0") + struct.pack("<5I", 1, 2, 3, 4, 5), 1)
        item = lambda kind, sn, currency, permanent: dict(kind=kind, sn=sn, name="x", sell=True, condition="Default", currency=currency,
                                                          dates="ALL", prices=[1, 2, 3, permanent], server_sn=sn, avatar_class="Common",
                                                          gender="1", max_quantity=0, minimum_level=0)
        self.prices = {"7:50": item(7, 50, "GMoney", 1000), "1:60": item(1, 60, "Cash", 100), "9:70": item(9, 70, "GMoney", 400)}
        self.uid = 3000000
        for kind, sn in ((7, 50), (1, 60), (9, 70)):
            self.store.connection.execute("INSERT INTO character_shop_items VALUES (?,?,?,?,?,?,?,?,?,?)",
                                          (self.uid + kind, 1, kind, sn, 4, 0, 0, 0, "beat", 1))

    def sell(self, kind):
        return self.shop.sell(self.store, self.prices, struct.pack("<BI", kind, self.uid + kind), 1)[0]

    def test_refund_matches_the_sell_dialog(self):
        # Beat: un cuarto del precio permanente; Cash: x8 (lo que muestra el texto 332 del juego).
        self.assertEqual(self.sell(7), (199, struct.pack("<BBII", 1, 7, self.uid + 7, 250)))
        self.assertEqual(self.sell(1), (199, struct.pack("<BBII", 1, 1, self.uid + 1, 1050)))
        self.assertEqual(self.shop.owned_items(self.store, 7, 1), [])
        # Ya vendido, tipo general (8) o lo que no es suyo: rechazo, pero siempre con 199.
        self.assertEqual(self.sell(7)[1][0], 0)
        self.assertEqual(self.shop.sell(self.store, self.prices, struct.pack("<BI", 8, 1), 1)[0][1][:2], bytes((0, 8)))

    def test_bought_period_shows_in_the_game(self):
        # En la compra 1 = 1 dia y 4 = indefinido; en el objeto, 1 = sin caducidad y 2 = tiempo restante (como 0x00466c8d).
        from servidor.juego.avatar_inventory import purchased_inventory
        self.store.connection.execute("INSERT OR IGNORE INTO character_settings(account) VALUES (1)")
        self.store.connection.execute("UPDATE character_settings SET beat = 10000 WHERE account = 1")
        now = int(time.time())   # el inventario filtra con la hora real
        buy = lambda duration: self.shop.buy(self.store, self.prices, self.shop.REQUEST.pack(2, 7, 50, duration, 0, 0), 1, now)
        day, detail = buy(1)
        self.assertEqual((day[0], day[15], struct.unpack_from("<Q", day, 16)[0], detail["price"]), (1, 2, now + 86400, 1))
        forever, detail = buy(4)
        self.assertEqual((forever[15], struct.unpack_from("<Q", forever, 16)[0], detail["price"]), (1, 0, 1000))
        [records] = purchased_inventory(self.store, 7, 1)
        periods = {struct.unpack_from("<I", records, 1 + 33 * i)[0]: records[1 + 33 * i + 17] for i in range(records[0])}
        self.assertEqual(periods, {self.uid + 7: 1, day[2] | day[3] << 8 | day[4] << 16 | day[5] << 24: 2, struct.unpack_from("<I", forever, 2)[0]: 1})
        # Solo las opciones que ofrece la tienda: "D" es solo indefinido.
        self.prices["7:50"]["dates"] = "D"
        self.assertEqual(buy(1)[1]["result"], "duracion_invalida")

    def test_equipped_items_are_not_sold(self):
        self.store.connection.execute("INSERT INTO character_equipment_extra VALUES (1, 0, ?, ?)",
                                      (self.uid + 9, struct.pack("<I", self.uid + 7)))
        self.assertEqual((self.sell(7)[1][0], self.sell(9)[1][0]), (0, 0))
        self.assertEqual(self.store.profile(1)["beat"], 0)

    def test_delete_item_127_removes_owned_or_expired_and_protects_equipped(self):
        # Agrega un item temporal ya caducado (expires=100) y uno de pareja/cuerpo equipado para verificar guardas.
        self.store.connection.execute("INSERT INTO character_shop_items VALUES (3000099, 1, 1, 60, 1, 100, 10, 1, 'cash', 1)")
        packets, detail = self.shop.delete_item(self.store, struct.pack("<BI", 1, 3000099), account=1)
        self.assertEqual(detail["result"], "eliminado")
        self.assertEqual(packets, [(128, struct.pack("<BBBI", 1, 1, 1, 3000099))])
        self.assertIsNone(self.store.connection.execute("SELECT 1 FROM character_shop_items WHERE uid=3000099").fetchone())

        # Protege prendas/sets/accesorios/cuerpos equipados.
        self.store.connection.execute("INSERT INTO character_shop_items VALUES (3000088, 1, 8, 999, 4, 0, 10, 1, 'cash', 1)")
        self.store.connection.execute("INSERT INTO character_equipment_extra VALUES (1, 3000088, ?, ?)",
                                      (self.uid + 9, struct.pack("<I", self.uid + 7)))
        self.assertEqual(self.shop.delete_item(self.store, struct.pack("<BI", 7, self.uid + 7), account=1)[1]["result"], "puesto")
        self.assertEqual(self.shop.delete_item(self.store, struct.pack("<BI", 9, self.uid + 9), account=1)[1]["result"], "puesto")
        self.assertEqual(self.shop.delete_item(self.store, struct.pack("<BI", 8, 3000088), account=1)[1]["result"], "puesto")

        # Permite borrar un item no equipado (p. ej. ropa repetida), dejando el registro borrado en DB.
        packets, detail = self.shop.delete_item(self.store, struct.pack("<BI", 1, self.uid + 1), account=1)
        self.assertEqual((detail["result"], packets), ("eliminado", [(128, struct.pack("<BBBI", 1, 1, 1, self.uid + 1))]))
        self.assertEqual(self.shop.owned_items(self.store, 1, 1), [])


class MailStoreTests(unittest.TestCase):
    def setUp(self):
        from servidor.juego import mail, shop
        from servidor.juego.characters import CharacterStore
        from servidor.juego.messenger import MessengerStore
        self.mail_module, self.shop = mail, shop
        self.store = CharacterStore(":memory:")
        for account, name in ((1, b"Alicia"), (2, b"Roberto")):
            self.store.create(name.ljust(20, b"\0") + struct.pack("<5I", 1, 2, 3, 4, 5), account)
        self.messenger = MessengerStore(self.store.connection)
        # Catalogo minimo: el de verdad (data/shop-items.json) sale de la instalacion del juego.
        general = lambda sn, name, price, server_sn: dict(kind=8, sn=sn, name=name, sell=True, condition="Default", currency="Cash",
                                                          dates="NoneDateType", prices=[price, 0, 0, 0], server_sn=server_sn,
                                                          avatar_class="Common", gender="1", max_quantity=0, minimum_level=0)
        prices = {"8:9": general(9, "Dobla tu EXP", 1200, 9), "8:34": general(34, "Corazon x10", 800, 37)}
        self.mail = mail.MailStore(self.store, self.messenger, prices)

    def set(self, account, **values):
        profile = self.store.profile(account)
        profile.update(values)
        self.store.update_profile(profile, account)

    @staticmethod
    def gift(kind, sn, duration=1, payment=3, to=b"Roberto", mail_type=3):
        return (bytes((mail_type,)) + b"Alicia".ljust(20, b"\0") + to.ljust(20, b"\0") + bytes(40) + struct.pack("<H", 0)
                + struct.pack("<BBIBB", 1, kind, sn, duration, payment) + bytes(5))

    def test_shop_gift_charges_sender_and_goes_to_inventory(self):
        self.set(1, cash=5000)
        packets, target, notice = self.mail.add(1, self.gift(8, 9))   # "Dobla tu EXP", 1200 Cash
        self.assertEqual((packets[0], [i for i, _ in packets], target), ((528, b"\x01"), [528, 136], 2))
        self.assertEqual(self.store.profile(1)["cash"], 3800)
        mail_id = struct.unpack_from("<Q", notice[1])[0]
        self.assertEqual(struct.unpack_from("<II", notice[1], len(notice[1]) - 8), (8, 9))
        self.assertEqual(self.mail.item_info(2, struct.pack("<Q", mail_id)),
                         [(532, struct.pack("<BIBIBQB", 0, mail_id, 8, 9, 1, 0, 2))])
        # Recoger: 139 con el registro largo de 37 bytes; el objeto ya es de Roberto. Una segunda vez falla.
        [(identifier, body)] = self.mail.take(2, struct.pack("<QI", mail_id, 0))
        self.assertEqual((identifier, body[:2], len(body)), (139, bytes((1, 8)), 2 + 37))
        uid, sn = struct.unpack_from("<II", body, 2)
        self.assertEqual([row[:2] for row in self.shop.owned_items(self.store, 8, 2)], [(uid, 9)])
        self.assertEqual(self.mail.take(2, struct.pack("<QI", mail_id, mail_id)), [(139, b"\x08")])
        # Sin saldo o con un objeto que no se vende: MAIL_ITEMFAIL y no se cobra nada.
        self.set(1, cash=1000)
        self.assertEqual(self.mail.add(1, self.gift(8, 9))[0], [(528, b"\x05")])
        self.assertEqual(self.mail.add(1, self.gift(8, 999999))[0], [(528, b"\x05")])
        self.assertEqual(self.store.profile(1)["cash"], 1000)

    def test_sending_hearts_and_wishes(self):
        self.set(1, hearts=10)
        self.set(2, hearts=1)
        packets, target, notice = self.mail.add(1, self.gift(10, 4, payment=4))
        self.assertEqual(self.store.profile(1)["hearts"], 6)
        mail_id = struct.unpack_from("<Q", notice[1])[0]
        # Formato corto: el valor es el total nuevo.
        self.assertEqual(self.mail.take(2, struct.pack("<QI", mail_id, 0))[0], (139, struct.pack("<BBII", 1, 10, 4, 5)))
        self.assertEqual(self.mail.add(1, self.gift(10, 7, payment=4))[0], [(528, b"\x05")])   # no le alcanza
        # Un deseo muestra el objeto pero no cobra ni se puede recoger.
        packets, target, notice = self.mail.add(1, self.gift(8, 9, mail_type=4))
        self.assertEqual(packets, [(528, b"\x01")])
        self.assertEqual(self.mail.take(2, struct.pack("<QI", struct.unpack_from("<Q", notice[1])[0], 0)), [(139, b"\x08")])

    def test_blocked_and_full_inbox(self):
        letter = lambda: (b"\x01" + bytes(20) + b"Roberto".ljust(20, b"\0") + bytes(40) + struct.pack("<H", 2) + b"hi" + bytes(6))
        self.messenger.block(2, b"Alicia")
        self.assertEqual(self.mail.add(1, letter())[0], [(528, b"\x03")])
        self.messenger.connection.execute("DELETE FROM msn_blocks")
        for _ in range(self.mail_module.INBOX_MAX):
            self.assertEqual(self.mail.add(1, letter())[0], [(528, b"\x01")])
        self.assertEqual(self.mail.add(1, letter())[0], [(528, b"\x04")])
        # El texto de 526 nunca pasa de 200 bytes (con mas de 500 el cliente se cierra al leerlo).
        mail = self.mail.inbox(2)[0]
        mail["text"] = b"x" * 900
        self.assertLessEqual(len(self.mail.encode(mail)), 50 + 14 + 40 + 2 + 200 + 8)

    def test_garden_seed_prize_by_mail(self):
        from servidor.juego import garden
        gardens = garden.GardenStore(self.store)
        gardens.mail = self.mail
        seed, pot = garden.ITEMS[61], garden.ITEMS[6]   # Magnolia: 1 % de "Corazon x10" (SN 34)
        with mock.patch.object(garden, "chance", lambda: 0.5):
            self.assertIsNone(gardens.prize(1, seed, pot))
        with mock.patch.object(garden, "chance", lambda: 0.0):
            identifier, body = gardens.prize(1, seed, pot)
        self.assertEqual((identifier, struct.unpack_from("<II", body, len(body) - 8)), (526, (8, 34)))
        self.assertEqual(struct.unpack_from("<20s", body, 9)[0].rstrip(b"\0"), b"LoveRitmo")
        mail_id = struct.unpack_from("<Q", body)[0]
        self.assertEqual(self.mail.take(1, struct.pack("<QI", mail_id, 0))[0][1][:2], bytes((1, 8)))
        self.assertIsNone(gardens.prize(1, garden.ITEMS[35], pot))   # semilla sin premio


class GardenStoreTests(unittest.TestCase):
    def setUp(self):
        from servidor.juego import garden
        from servidor.juego.characters import CharacterStore
        self.garden = garden
        self.store = CharacterStore(":memory:")
        for account, name in ((1, b"Alicia"), (2, b"Roberto")):
            self.store.create(name.ljust(20, b"\0") + struct.pack("<5I", 1, 2, 3, 4, 5), account)
        self.gardens = garden.GardenStore(self.store)
        self.set(1, beat=100000)
        self.pot, self.seed = (self.gardens.buy(1, struct.pack("<BBIBBI", 2, 0x11, sn, 1, 0, 0))[1]["uid"] for sn in (6, 35))
        for request in (struct.pack("<BBI", 2, 0, self.pot), struct.pack("<BBI", 4, 0, self.seed), bytes((6, 0))):
            self.assertEqual(self.gardens.request(1, request)[0][1][0], 1)

    def set(self, account, **values):
        profile = self.store.profile(account)
        profile.update(values)
        self.store.update_profile(profile, account)

    def test_complete_now_costs_hearts(self):
        self.gardens.request(1, struct.pack("<BI", 1, 1))
        self.assertEqual(self.gardens.request(1, struct.pack("<BBIB", 8, 0, 2, 0)), [(2035, b"\xfb")])  # sin corazones
        self.set(1, hearts=5)
        reply = self.gardens.request(1, struct.pack("<BBIB", 8, 0, 2, 0))[0][1]
        self.assertEqual(struct.unpack("<BBB4H4HI", reply)[:7] + struct.unpack("<BBB4H4HI", reply)[-1:], (1, 14, 0, 0, 0, 0, 0, 4))
        self.assertEqual([i for i, _ in self.gardens.request(1, bytes((7, 0, 1)))], [2035, 199, 2035, 136])

    def test_couple_seed_gives_love_experience(self):
        from servidor.juego.couple import CoupleStore
        couples = CoupleStore(self.store.connection)
        self.assertTrue(couples.propose(1, 2))
        couples.answer(2, 1, True)
        gardens = self.garden.GardenStore(self.store, couples)
        with self.store.connection:
            self.store.connection.execute("INSERT INTO gardens (account, exp) VALUES (1, 1500) ON CONFLICT(account) DO UPDATE SET exp = 1500")
        self.set(1, cash=10000)
        pot = gardens.buy(1, struct.pack("<BBIBBI", 2, 0x11, 6, 1, 0, 0))[1]["uid"]
        seed = gardens.buy(1, struct.pack("<BBIBBI", 3, 0x11, 82, 1, 0, 0))[1]["uid"]
        for request in (struct.pack("<BBI", 2, 1, pot), struct.pack("<BBI", 4, 1, seed), bytes((6, 1))):
            self.assertEqual(gardens.request(1, request)[0][1][0], 1)
        later = time.time() + 1680 * 60 + 5
        with mock.patch.object(self.garden, "clock", lambda: later):
            reply = gardens.request(1, bytes((7, 1, 1)))[0][1]
        self.assertEqual(couples.couple_of(1)["exp"], 384)  # Reward_Couple_exp de la semilla 82
        self.assertEqual(struct.unpack_from("<I", reply, 2 + 1 + 16)[0], 384)

    def test_keeping_a_seed_returns_it_to_storage(self):
        # Sub 5 = "Conservar semillas": la maceta se vacia y la semilla sigue siendo del jugador.
        reply = self.gardens.request(1, bytes((5, 0)))
        self.assertEqual(reply[0][1][:3], bytes((1, 5, 0)))
        self.assertIn(self.seed, self.gardens.items(1))
        self.assertNotIn(self.seed, self.gardens.in_use(1))
        self.assertEqual(self.gardens.pots(1)[0]["seed_uid"], 0)

    def test_helping_without_free_helps_costs_three_hearts(self):
        self.gardens.request(2, struct.pack("<BI", 1, 1))
        with mock.patch.object(self.garden, "HELPS_PER_DAY", 0):
            self.assertEqual(self.gardens.request(2, struct.pack("<BBIB", 8, 0, 1, 0)), [(2035, bytes((0xFF, 0)))])
            self.assertEqual(self.gardens.request(2, struct.pack("<BBIB", 8, 1, 1, 0)), [(2035, b"\xfb")])
            self.set(2, hearts=4)
            self.assertEqual(self.gardens.request(2, struct.pack("<BBIB", 8, 1, 1, 0))[0], (2035, struct.pack("<BBBI", 1, 8, 0, 1)))
        self.assertEqual([target for target, *_ in self.gardens.pushes], [1])
        # Rechazar al ayudante deja la maceta creciendo sin ayudante.
        self.assertEqual(self.gardens.request(1, bytes((9, 1, 0))), [(2035, bytes((1, 9, 1, 0)))])
        self.assertEqual(self.gardens.pots(1)[0]["helper"], 0)


class CoupleStoreTests(unittest.TestCase):
    def test_experience_levels_up_and_caps(self):
        import sqlite3
        from servidor.juego.couple import CoupleStore, MAX_LEVEL, exp_needed
        store = CoupleStore(sqlite3.connect(":memory:"), clock=lambda: 1_700_000_000.0)
        self.assertTrue(store.propose(1, 2))
        self.assertFalse(store.answer(2, 3, True))           # otra persona no puede responder
        self.assertEqual(store.answer(2, 1, True)["level"], 1)
        self.assertFalse(store.propose(3, 1))                # ya tiene pareja
        # Experiencia acumulada con la tabla del cliente: 1575 = nivel 2.
        self.assertEqual(store.add_exp(2, exp_needed(1) - 1), (1, 1, 1574))
        self.assertEqual(store.add_exp(2, 1), (1, 2, 1575))
        self.assertEqual(store.add_exp(1, 10**9)[1], MAX_LEVEL)
        self.assertEqual(store.level(2), MAX_LEVEL)
        self.assertEqual(store.break_up(2)["a"], 1)
        self.assertEqual(store.level(1), 0)


class ManitoStoreTests(unittest.TestCase):
    def setUp(self):
        import sqlite3
        from servidor.juego.manito import ManitoStore
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE characters (account INTEGER PRIMARY KEY, creation BLOB)")
        self.db.executemany("INSERT INTO characters VALUES (?, x'00')", [(10,), (11,), (12,)])
        self.store = ManitoStore(self.db)

    def test_pairs_are_mutual_and_exclusive(self):
        partner = self.store.ensure_partner(10)
        self.assertIn(partner, (11, 12))
        self.assertEqual(self.store.partner(partner), 10)
        self.assertEqual(self.store.ensure_partner(10), partner)
        # El tercero se queda sin candidatos libres: medidor oculto.
        third = ({11, 12} - {partner}).pop()
        self.assertIsNone(self.store.ensure_partner(third))
        self.assertEqual(self.store.gauge(third), (1, 0, 0, 1))
        # Sin personaje no se empareja.
        self.assertIsNone(self.store.ensure_partner(99))

    def test_points_cap_and_level_rules(self):
        self.store.ensure_partner(10)
        for _ in range(5):
            self.store.add_game_points(10)
        self.assertEqual(self.store.gauge(10), (0, 1, 30, 30))
        self.assertIsNone(self.store.claim(10, 3))   # niveles 1-4: la eleccion debe ser 0
        self.assertEqual(self.store.claim(10, 0), (1000, (0, 2, 0, 40)))
        self.db.execute("UPDATE manito SET level = 5, points = 70 WHERE account = 10")
        self.assertIsNone(self.store.claim(10, 0))   # nivel 5: hay que elegir 1..10
        self.assertEqual(self.store.claim(10, 4), (5000, (0, 5, 0, 70)))
        self.assertIsNone(self.store.claim(10, 4))   # ya cobrado


class EnenosPassTests(unittest.TestCase):
    def check(self, token, **kwargs):
        return enenos_pass.check_pass(token, portero_keys(), "r2beat-portero", "loveritmo", **kwargs)

    def test_rfc8032_vector(self):
        seed = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
        self.assertEqual(enenos_pass.public_key(seed).hex(), "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
        signature = enenos_pass.sign(seed, b"")
        self.assertTrue(signature.hex().startswith("e5564300c360ac729086e2cc806e828a"))
        self.assertTrue(enenos_pass.verify(enenos_pass.public_key(seed), b"", signature))

    def test_valid_and_invalid_passes(self):
        self.assertEqual(self.check(make_pass())["sub"], "10000231")
        for token, reason in ((make_pass(aud="eda"), "juego"), (make_pass(iss="otro"), "emisor"),
                              (make_pass(now=time.time() - 400), "vencido"), (make_pass(seed=bytes(32)), "firma"),
                              (make_pass(sub="abc"), "sujeto"), ("no.es.jwt", "formato"), (None, "formato")):
            with self.assertRaises(enenos_pass.PassRejected) as raised:
                self.check(token)
            self.assertEqual(str(raised.exception), reason)
        a, b, c = make_pass().split(".")
        forged = json.loads(enenos_pass.unb64u(b))
        forged["sub"] = "1"
        with self.assertRaises(enenos_pass.PassRejected):
            self.check(".".join((a, enenos_pass.b64u(json.dumps(forged).encode()), c)))

    def test_config(self):
        with self.assertRaises(ValueError):
            public_config(auth="enenos")
        with self.assertRaises(ValueError):
            public_config(auth="enenos", enenos_portero_url="http://inseguro.example")
        with self.assertRaises(ValueError):
            server_config.validate({"auth": "enenos", "enenos_portero_url": PORTERO_URL})
        self.assertEqual(public_config(auth="enenos", enenos_portero_url=PORTERO_URL)["ticket_length"], 10)


def direct_login_body(identifier_text):
    """Paquete 1 del login directo capturado con el juego: uint32 + ID de 20 bytes (sin contraseña)."""
    return struct.pack("<I", 4) + identifier_text.encode("ascii").ljust(20, b"\0")


class TicketGateTestCase(ServerTestCase):
    auth = {}
    keys = {}

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.config = self.server.config = public_config(**self.auth)
        self.canje = await asyncio.start_server(CanjeServer(self.config, self.accounts, self.keys, lambda *a, **k: None).handle, "127.0.0.1", 0)
        self.canje_port = self.canje.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.canje.close()
        await self.canje.wait_closed()
        await super().asyncTearDown()

    async def http(self, method, path, payload=None):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.canje_port)
        body = json.dumps(payload).encode() if payload is not None else b""
        writer.write(f"{method} {path} HTTP/1.1\r\nHost: x\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body)
        await writer.drain()
        response = await asyncio.wait_for(reader.read(), 5)
        writer.close()
        head, _, data = response.partition(b"\r\n\r\n")
        return int(head.split()[1]), json.loads(data)

    async def direct_login(self, ticket):
        client = FakeClient(self.server)
        await client.connect(self.ports[0])
        await client.send(1, direct_login_body(ticket))
        identifier, body = await client.receive()
        self.assertEqual(identifier, 2)
        return client, body


class PasswordTicketTests(TicketGateTestCase):
    async def test_direct_login_with_password_ticket(self):
        self.assertEqual(await self.http("GET", "/info"), (200, {"auth": "local", "juego": "loveritmo", "portero": ""}))
        status, answer = await self.http("POST", "/entrar", {"usuario": "alice", "clave": "secret1"})
        self.assertEqual((status, answer["usuario"], len(answer["ticket"])), (200, "alice", 10))
        client, body = await self.direct_login(answer["ticket"])
        self.assertEqual((body[0], struct.unpack_from("<I", body, 1)[0]), (1, self.alice))
        client.close()
        # Paquete 5 como el del juego real (48 bytes: constantes e IP local en texto). El juego se
        # reconecta al game server al cambiar de canal: las dos entradas deben ser de alice.
        real_packet_5 = struct.pack("<7I", 1, 196610, 285624614, 0, 0, 0, 0) + b"192.168.10.123" + bytes(6)
        for _ in range(2):
            game = FakeClient(self.server)
            await game.connect(self.ports[1])
            await game.send(5, real_packet_5)
            self.assertEqual(await game.receive(), (6, bytes((1, 0, 0))))
            await asyncio.sleep(0.1)
            self.assertIs(self.server.online.get(self.alice) is not None, True)
            game.close()
            await asyncio.sleep(0.2)
        # Un solo uso.
        client, body = await self.direct_login(answer["ticket"])
        self.assertEqual(body[0], 5)
        client.close()

    async def test_password_rejections(self):
        self.assertEqual(await self.http("POST", "/entrar", {"usuario": "alice", "clave": "mala"}), (401, {"error": "credenciales_incorrectas"}))
        self.assertEqual(await self.http("POST", "/entrar", {"usuario": "nadie", "clave": "secret1"}), (401, {"error": "credenciales_incorrectas"}))
        self.assertEqual((await self.http("POST", "/canje", {"pase": "x"}))[0], 404)
        self.accounts.ban("bob_2", 3600, "prueba")
        self.assertEqual(await self.http("POST", "/entrar", {"usuario": "bob_2", "clave": "secret2"}), (403, {"error": "cuenta_suspendida"}))

    async def test_anonymous_failures_do_not_lock_other_players(self):
        for _ in range(6):
            self.accounts.redeem_ticket(None, "NOEXISTE00", "203.0.113.50", self.config)
        status, answer = await self.http("POST", "/entrar", {"usuario": "alice", "clave": "secret1"})
        client, body = await self.direct_login(answer["ticket"])
        self.assertEqual(body[0], 1)
        client.close()


class EnenosLoginTests(TicketGateTestCase):
    auth = {"auth": "enenos", "enenos_portero_url": PORTERO_URL}
    keys = portero_keys()

    async def test_pass_ticket_and_game_login(self):
        self.assertEqual(await self.http("GET", "/info"), (200, {"auth": "enenos", "juego": "loveritmo", "portero": PORTERO_URL}))
        status, answer = await self.http("POST", "/canje", {"pase": make_pass(nombre="Lunita")})
        self.assertEqual(status, 200)
        self.assertEqual((answer["usuario"], answer["servidor"], len(answer["ticket"])), ("e10000231", "198.51.100.20", 10))
        client, body = await self.login_as(answer["usuario"], answer["ticket"])
        self.assertEqual(body[0], 1)
        account = struct.unpack_from("<I", body, 1)[0]
        self.assertGreaterEqual(account, 10)
        client.close()
        # El ticket sirve una sola vez.
        client, body = await self.login_as(answer["usuario"], answer["ticket"])
        self.assertEqual(body[0], 5)
        client.close()
        # Un segundo pase de la misma persona vuelve a la misma cuenta local.
        status, again = await self.http("POST", "/canje", {"pase": make_pass()})
        client, body = await self.login_as(again["usuario"], hashlib.md5(again["ticket"].encode()).hexdigest())
        self.assertEqual((body[0], struct.unpack_from("<I", body, 1)[0]), (1, account))
        client.close()
        self.assertEqual(self.accounts.enenos_links(), [(10000231, "e10000231", "", account)])

    async def test_rejections(self):
        token = make_pass()
        self.assertEqual((await self.http("POST", "/canje", {"pase": token}))[0], 200)
        self.assertEqual(await self.http("POST", "/canje", {"pase": token}), (403, {"error": "pase_repetido"}))
        self.assertEqual(await self.http("POST", "/canje", {"pase": make_pass(aud="eda")}), (401, {"error": "pase_invalido"}))
        self.assertEqual((await self.http("GET", "/canje"))[0], 405)
        self.assertEqual((await self.http("POST", "/otra", {}))[0], 404)
        # Las cuentas con contraseña local no entran en modo Eñeños.
        client, body = await self.login_as("alice", "secret1")
        self.assertEqual(body[0], 5)
        client.close()
        # Suspendida en este servidor: no recibe tickets.
        self.accounts.ban("e10000231", 3600, "prueba")
        self.assertEqual(await self.http("POST", "/canje", {"pase": make_pass()}), (403, {"error": "cuenta_suspendida"}))

    async def test_ticket_is_bound_to_the_ip(self):
        _, ticket, _ = self.accounts.redeem_pass(enenos_pass.check_pass(make_pass(), portero_keys(), "r2beat-portero", "loveritmo"), "203.0.113.9", 120, 10)
        self.assertEqual(self.accounts.redeem_ticket("e10000231", ticket, "127.0.0.1", self.config), (None, "ticket_invalido"))
        self.assertEqual(self.accounts.redeem_ticket("e10000231", ticket, "203.0.113.9", self.config)[1], None)

    async def test_direct_login_with_enenos_ticket(self):
        status, answer = await self.http("POST", "/canje", {"pase": make_pass()})
        client, body = await self.direct_login(answer["ticket"])
        self.assertEqual(body[0], 1)
        client.close()

    async def test_rate_limit(self):
        statuses = [(await self.http("POST", "/canje", {"pase": "x.y.z"}))[0] for _ in range(12)]
        self.assertEqual(statuses[:10], [401] * 10)
        self.assertEqual(statuses[-1], 429)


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


class ClothingFormAndCodyTests(unittest.TestCase):
    def test_clothing_inventory_encodes_form_id_for_client(self):
        from servidor.juego import avatar_inventory, characters
        store = characters.CharacterStore(":memory:")
        try:
            appearance = (11, 12, 13, 14, 15)
            store.create(b"Yoshi".ljust(20, b"\0") + struct.pack("<5I", *appearance), account=1)
            fake_avatar = {
                "11": {"part": "Head", "class": "Form_01_Female", "gender": "Female"},
                "12": {"part": "Face", "class": "Form_01_Female", "gender": "Female"},
                "13": {"part": "Tunic", "class": "Form_01_Female", "gender": "Female"},
                "14": {"part": "Pants", "class": "Form_01_Female", "gender": "Female"},
                "15": {"part": "Shoes", "class": "Form_01_Female", "gender": "Female"},
                "21": {"part": "Head", "class": "Form_01_Female", "gender": "Female"},
                "31": {"part": "Head", "class": "Form_03_Female", "gender": "Female"},
                "32": {"part": "Face", "class": "Form_03_Female", "gender": "Female"},
                "33": {"part": "Tunic", "class": "Form_03_Female", "gender": "Female"},
                "34": {"part": "Pants", "class": "Form_03_Female", "gender": "Female"},
                "35": {"part": "Shoes", "class": "Form_03_Female", "gender": "Female"},
            }
            uid_timed = 3000001
            store.connection.execute(
                "INSERT INTO character_shop_items VALUES (?, 1, 1, 21, 1, ?, 1700000000, 1, 'cash', 120)",
                (uid_timed, int(time.time()) + 3600),
            )
            uid_f4 = 3000003
            store.connection.execute(
                "INSERT INTO character_shop_items VALUES (3000002, 1, 8, 163, 4, 0, 1700000000, 1, 'cash', 4000)"
            )
            store.connection.execute(
                "INSERT INTO character_shop_items VALUES (?, 1, 1, 31, 4, 0, 1700000000, 1, 'cash', 600)",
                (uid_f4,),
            )
            store.connection.commit()
            with mock.patch("servidor.juego.avatar_inventory.avatar_items", lambda: fake_avatar), \
                 mock.patch("servidor.juego.avatar_inventory.basic_body_clothing", lambda: {"Form_03_Female": (31, 32, 33, 34, 35)}):
                raw = avatar_inventory.clothing_inventory(store, account=1)
            records = {}
            for i in range(raw[0]):
                uid, sn, exp, sel, dur, form_id, *_ = avatar_inventory.EVENT_ITEM.unpack_from(raw, 1 + i * avatar_inventory.EVENT_ITEM.size)
                records[uid] = (sn, dur, form_id)
            self.assertEqual(records[1000002], (11, 0, 4))
            self.assertEqual(records[uid_timed], (21, 2, 4))
            self.assertEqual(records[uid_f4], (31, 1, 8))
            self.assertEqual(records[1000135], (31, 0, 8))
        finally:
            store.close()

    def test_decode_cody_update_accepts_compact_blocks_inside_7531_buffer(self):
        from servidor.comun import protocol
        payload = b"1_4_11468_12035_12488_12492_12499_-1_0_"
        buf = bytearray([15]) + struct.pack("<H", len(payload)) + payload + b"\x00\x00" * 14
        buf.extend(b"\xe8\x1c\x0a\x0f\xff\xff" * ((7531 - len(buf)) // 6 + 1))
        body = bytes(buf[:7531])
        self.assertEqual(protocol.decode_cody_update(body), payload)


def game_catalog():
    """Tienda y ropa de prueba con los SN que usan las cajas, los paquetes y los eventos.

    La de verdad (data/shop-items.json) sale de la instalacion del juego y no esta en GitHub. Devuelve
    (shop-items, avatar-items, ropa basica por cuerpo). Las prendas 1..5 son las basicas de Form_01_Female."""
    from servidor.juego import attendance, random_boxes as boxes
    from servidor.juego.avatar_inventory import BODY_ITEMS, SLOT_PARTS
    cat = {}

    def add(kind, sn, **values):
        # El primero que se anade manda: lo concreto va antes que el relleno del final.
        cat.setdefault(f"{kind}:{sn}", {
            **dict(kind=kind, sn=sn, name=f"Objeto {kind}:{sn}", gender="1", avatar_class="Common", part="", file="x",
                   sell=True, condition="Default", currency="Cash", dates="NoneDateType" if kind == 8 else "ALL",
                   prices=[100, 200, 400, 1200], fixed=0, server_sn=sn, max_quantity=1000, single_quantity=1,
                   minimum_level=0, heart="No"), **values})

    def wear(form, items):
        for kind, sn, *_ in items:
            add(kind, sn, avatar_class=form, gender=form.rsplit("_", 1)[1], part="Tunic" if kind == 1 else "")

    basics = {}
    for index, form in enumerate(BODY_ITEMS):
        first = 1 if form == "Form_01_Female" else 90001 + index * 10
        basics[form] = tuple(range(first, first + 5))
        for sn, part in zip(basics[form], SLOT_PARTS):
            add(1, sn, avatar_class=form, gender=form.rsplit("_", 1)[1], part=part, condition="Basic")
        add(8, BODY_ITEMS[form], avatar_class=form)
    for sn, part in zip((11788, 11468, 1564, 6159, 10461), SLOT_PARTS):
        add(1, sn, avatar_class="Form_01_Female", gender="Female", part=part)
    wear("Form_01_Female", ((9, 608), (7, 110), (7, 3226)))
    for table in (boxes._BODY_REWARDS, boxes._EXTRA_BODY_ITEMS, boxes._GOLDEN_WINGS, boxes._HALLOWEEN_EXTRAS,
                  boxes._DEMON_EXTRAS, boxes._ANGEL_EXTRAS, boxes._ANIMAL_POLO_1, boxes._ANIMAL_POLO_2,
                  boxes._MEME_SHIRTS, boxes._DISFRAZ_SETS, boxes._CARNIVAL_LUXURY):
        for form, items in table.items():
            wear(form, items)
    for table in (boxes._LETTER_SHIRT_RANGES, boxes._ANIMAL_MASK1_RANGES, boxes._SEA_MASK_RANGES, boxes._ANIMAL_MASK2_RANGES):
        for form, sns in table.items():
            wear(form, ((1, sn) for sn in sns))
    for form, sn in boxes._CARNIVAL_MASK.items():
        wear(form, ((7, sn),))
    for male, male_sn, female, female_sn in boxes._LUCKY_WINGS.values():
        wear(male, ((7, male_sn),))
        wear(female, ((7, female_sn),))
    for gender, items in boxes._PET_SHEEP.items():
        for kind, sn, _ in items:
            add(kind, sn, gender=gender)
    for items in boxes.FASHION_PACKAGES.values():
        wear("Form_01_Female", items)
    for steps in attendance.EVENT_REWARDS.values():
        for options in steps.values():
            for gender, (kind, sn, _) in options.items():
                if kind in (1, 7):
                    wear("Form_00_Male" if gender == "Male" else "Form_01_Female", ((kind, sn),))
    for pack_sn, (target_sn, quantity) in boxes.PACK_ITEMS.items():
        add(8, pack_sn, server_sn=target_sn, single_quantity=quantity)
    for sn, stars in ((247, 9), (248, 15), (249, 25), (250, 20)):
        add(8, sn, heart="Star", star_prices=[stars] * 4, prices=[0] * 4)
    for _, sn in boxes._VIP_ROOMS + boxes._SKINS + boxes._SPECIAL_POSES + boxes._SPECIAL_DANCES:
        add(8, sn, dates="A|B|C")
    for sn in (251, 252, 396):
        add(8, sn, dates="A|B|C")
    for sn in range(1, 1434):
        add(8, sn)
    avatar = {str(e["sn"]): {"part": e["part"], "class": e["avatar_class"], "gender": e["gender"]}
              for e in cat.values() if e["kind"] == 1}
    return cat, avatar, basics


class XmasBoxTests(ServerTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.cat, avatar, self.basics = game_catalog()
        for target, value in (("servidor.juego.avatar_inventory.avatar_items", avatar),
                              ("servidor.juego.avatar_inventory.basic_body_clothing", self.basics),
                              ("servidor.juego.shop_catalog.catalog", self.cat), ("servidor.juego.shop.catalog", self.cat)):
            patch = mock.patch(target, lambda value=value: value)
            patch.start()
            self.addCleanup(patch.stop)
        songs = Path(self.directory.name) / "songs.json"
        songs.write_text("{}", encoding="utf-8")
        self.server.songs_path = songs

    async def enter(self, username, password, character, appearance=(1, 2, 3, 4, 5)):
        client, _ = await self.login_as(username, password)
        client.close()
        game = FakeClient(self.server)
        await game.connect(self.ports[1])
        await game.send(5, username.encode() + b"\0")
        self.assertEqual(await game.receive(), (6, b"\x01\x00\x00"))
        await game.send(11, character.encode().ljust(20, b"\0") + struct.pack("<5I", *appearance))
        self.assertEqual((await game.receive())[0], 12)
        return game

    def _xmas_prices(self):
        from servidor.juego import random_boxes
        prices = {
            f"8:{box_sn}": dict(kind=8, sn=box_sn, name=f"X-mas Box {box_sn}", sell=True, condition="New",
                               currency="Cash", dates="NoneDateType", prices=[1600, 1600, 1600, 1600],
                               server_sn=box_sn, avatar_class="Common", gender="2", max_quantity=1000,
                               single_quantity=1, minimum_level=0)
            for box_sn in random_boxes.XMAS_BOX_BODIES
        }
        for pack_sn, (target_sn, qty) in random_boxes.PACK_ITEMS.items():
            prices[f"8:{pack_sn}"] = dict(
                kind=8, sn=pack_sn, name=f"Pack {pack_sn}", sell=True, condition="New", currency="Cash",
                dates="NoneDateType", prices=[16000, 16000, 16000, 16000], server_sn=target_sn,
                avatar_class="Common", gender="2", max_quantity=1000, single_quantity=qty, minimum_level=0,
            )
            prices.setdefault(
                f"8:{target_sn}",
                dict(kind=8, sn=target_sn, name=f"Item {target_sn}", sell=True, condition="Discount",
                     currency="Cash", dates="NoneDateType", prices=[500, 500, 500, 500],
                     server_sn=target_sn, avatar_class="Common", gender="1", max_quantity=100,
                     single_quantity=1, minimum_level=0),
            )
        for box_sn, form in random_boxes.XMAS_BOX_BODIES.items():
            for kind, sn, _, timed in random_boxes.xmas_pool(box_sn):
                if kind == 10:
                    continue
                prices.setdefault(
                    f"{kind}:{sn}",
                    dict(kind=kind, sn=sn, name=f"Reward {kind}:{sn}", sell=True, condition="Default",
                         currency="Cash", dates="ALL" if timed else "NoneDateType",
                         prices=[400, 800, 1600, 4800], server_sn=sn,
                         avatar_class=form if kind in (1, 7, 9) else "Common",
                         gender="Male" if form.endswith("_Male") else "Female",
                         max_quantity=100, single_quantity=1, minimum_level=0),
                )
        return prices

    def test_xmas_box_tables_and_pack_purchase_all_bodies(self):
        import random
        from servidor.juego import random_boxes, shop
        prices = self._xmas_prices()
        store = self.server.characters
        store.create(b"Alicia".ljust(20, b"\0") + struct.pack("<5I", 1, 2, 3, 4, 5), account=self.alice)
        profile = store.profile(self.alice)
        profile["cash"] = 500000
        store.update_profile(profile, self.alice)

        # Cada uno de los 6 paquetes (10+1) entrega 11 unidades de la caja individual correspondiente.
        xmas_packs = {p: v for p, v in random_boxes.PACK_ITEMS.items() if v[0] in random_boxes.XMAS_BOX_BODIES}
        self.assertEqual(len(xmas_packs), 6)
        for pack_sn, (box_sn, expected_qty) in xmas_packs.items():
            reply, detail = shop.buy(store, prices, shop.REQUEST.pack(3, 8, pack_sn, 1, 0, 0), self.alice, now=1700000000)
            self.assertEqual((detail["result"], detail["granted_sn"], detail["quantity"]), ("comprado", box_sn, expected_qty))
            result, kind, uid, out_sn, table_sn = struct.unpack_from("<BBIII", reply)
            self.assertEqual((result, kind, out_sn, table_sn), (1, 8, box_sn, pack_sn))
            self.assertEqual(struct.unpack_from("<I", reply, 39)[0], expected_qty)

            # Cada cuerpo devuelve premios validos para su piscina y actualiza cantidad 11 -> 10.
            packets, use_detail = shop.use_item(store, struct.pack("<I", box_sn), account=self.alice, now=1700000010,
                                                mail=self.server.mail, rng=random.Random(box_sn))
            self.assertEqual((use_detail["result"], use_detail["remaining"]), ("usado", 10))
            self.assertEqual(packets[0][0], shop.SC_SEND_USEITEM)
            out_box, ok, count, r_kind, r_sn, r_dur = struct.unpack("<IBBBIB", packets[0][1])
            self.assertEqual((out_box, ok, count), (box_sn, 1, 1))
            self.assertIn(r_kind, (1, 7, 8, 9, 10))
            self.assertEqual(packets[1][0], shop.SC_SEND_INVENTORY_EVENT)
            self.assertEqual(packets[2], (shop.SC_ITEM_DELETE, b"\x01\x00"))
            self.assertEqual(packets[3][0], 526)

    async def test_xmas_box_end_to_end_use_mail_claim_and_notify(self):
        from servidor.juego import lobby_replies, random_boxes, shop
        from servidor.juego.avatar_inventory import ACCESSORY_ITEM, EVENT_ITEM, purchased_inventory
        self.server.item_prices = self._xmas_prices()
        self.server.mail.prices = self.server.item_prices
        alice = await self.enter("alice", "secret1", "Alicia")
        await drain(alice)
        profile = self.server.characters.profile(self.alice)
        profile["cash"] = 40000
        self.server.characters.update_profile(profile, self.alice)

        # Compra 1 X-mas Box F2 (1425) -> al usarla entrega premio por correo y borra la caja (128).
        await alice.send(104, shop.REQUEST.pack(3, 8, 1425, 1, 0, 0))
        buy_packets = await drain(alice)
        self.assertEqual(buy_packets[0][0], 105)
        uid = struct.unpack_from("<I", buy_packets[0][1], 2)[0]

        await alice.send(184, struct.pack("<I", 1425))
        use_packets = await drain(alice)
        self.assertEqual([p[0] for p in use_packets], [185, 128, 526])
        box_sn, ok, count, r_kind, r_sn, r_dur = struct.unpack("<IBBBIB", use_packets[0][1])
        self.assertEqual((box_sn, ok, count), (1425, 1, 1))
        self.assertEqual(use_packets[1][1], struct.pack("<BBBI", 1, 1, 8, uid))
        mail_id, = struct.unpack_from("<Q", use_packets[2][1], 0)

        # Compra X-mas Box F2 (10+1) (1431) -> al abrir una baja a 10 y envia 24 + 128(1, 0) para refrescar UI.
        await alice.send(104, shop.REQUEST.pack(3, 8, 1431, 1, 0, 0))
        await drain(alice)
        await alice.send(184, struct.pack("<I", 1425))
        stack_packets = await drain(alice)
        self.assertEqual([p[0] for p in stack_packets], [185, 24, 128, 526])
        self.assertEqual(stack_packets[2][1], b"\x01\x00")
        inv_count = stack_packets[1][1][0]
        stacked_qty = [
            EVENT_ITEM.unpack_from(stack_packets[1][1], 1 + i * EVENT_ITEM.size)[5]
            for i in range(inv_count)
            if EVENT_ITEM.unpack_from(stack_packets[1][1], 1 + i * EVENT_ITEM.size)[1] == 1425
        ]
        self.assertEqual(stacked_qty, [10])

        # Accesorio normal comprado en tienda (105), recibido por correo (139) y en inventario (18) lleva couple_uid=0.
        await alice.send(104, shop.REQUEST.pack(3, 7, 110, 4, 0, 0))
        acc_buy = await drain(alice)
        self.assertEqual(acc_buy[0][0], 105)
        self.assertEqual(struct.unpack_from("<Q", acc_buy[0][1], 24)[0], 0)

        acc_mail = self.server.mail.system_mail(self.alice, random_boxes.MAIL_TITLE, random_boxes.MAIL_TEXT, 7, 110, 4)
        await drain(alice)
        acc_mail_id, = struct.unpack_from("<Q", acc_mail[1], 0)
        await alice.send(138, struct.pack("<QI", acc_mail_id, 0))
        acc_claim = await drain(alice)
        self.assertEqual(struct.unpack_from("<BB", acc_claim[0][1]), (1, 7))
        self.assertEqual(struct.unpack_from("<Q", acc_claim[0][1], 20)[0], 0)

        acc_inv = purchased_inventory(self.server.characters, 7, self.alice)[0]
        self.assertGreaterEqual(acc_inv[0], 2)
        for idx in range(acc_inv[0]):
            self.assertEqual(ACCESSORY_ITEM.unpack_from(acc_inv, 1 + idx * ACCESSORY_ITEM.size)[5], 0)

        # Recoge el premio del correo (531 -> 532 y 138 -> 139).
        await alice.send(531, struct.pack("<Q", mail_id))
        info_packets = await drain(alice)
        self.assertEqual(info_packets[0][0], 532)
        self.assertEqual(struct.unpack_from("<BIBIB", info_packets[0][1])[:4], (0, mail_id & 0xFFFFFFFF, r_kind, r_sn))
        await alice.send(138, struct.pack("<QI", mail_id, 0))
        claim_packets = await drain(alice)
        self.assertEqual((claim_packets[0][0], claim_packets[0][1][0]), (139, 1))

        # Tambien verifica que los packs 255..260/352..353 en correo expanden y apilan su cantidad real al recoger.
        prev_244 = sum(q for _, s, _, _, q in shop.owned_items(self.server.characters, 8, self.alice) if s == 244)
        notice = self.server.mail.system_mail(self.alice, random_boxes.MAIL_TITLE, random_boxes.MAIL_TEXT, 8, 255, 1)
        await drain(alice)
        pack_mail_id, = struct.unpack_from("<Q", notice[1], 0)
        await alice.send(138, struct.pack("<QI", pack_mail_id, 0))
        pack_claim = await drain(alice)
        self.assertEqual(pack_claim[0][0], 139)
        self.assertEqual(struct.unpack_from("<BB", pack_claim[0][1]), (1, 8))
        self.assertGreaterEqual(struct.unpack_from("<I", pack_claim[0][1], 2)[0], 3000000)
        self.assertEqual(struct.unpack_from("<I", pack_claim[0][1], 6)[0], 244)
        self.assertEqual(struct.unpack_from("<I", pack_claim[0][1], 35)[0], prev_244 + 6)

        # Aviso de drop raro (2081 CS_REQ_ITEM_NOTIFY_CAST) y cierre de popup paquete (1500 sub 3) son aceptados.
        self.assertTrue(lobby_replies.is_notice(2081, b"\x01\x01\x04\x00test"))
        randbox_close = b"\x03" + struct.pack("<IB", 1083, 4) + b"\x01\x00"
        self.assertTrue(lobby_replies.is_notice(1500, randbox_close))
        await alice.send(2081, b"\x01\x01\x04\x00test")
        await alice.send(1500, randbox_close)
        self.assertEqual(await drain(alice), [])
        alice.close()

    def test_fashion_packages_catalog_and_all_bodies(self):
        from servidor.juego import random_boxes, shop

        catalog = self.cat
        self.assertEqual(sorted(random_boxes.FASHION_PACKAGES), list(range(1076, 1098)))
        for pkg_sn, rewards in random_boxes.FASHION_PACKAGES.items():
            pkg_entry = catalog[shop.key(8, pkg_sn)]
            self.assertTrue(pkg_entry["sell"])
            for r_kind, r_sn in rewards:
                entry = catalog[shop.key(r_kind, r_sn)]
                self.assertEqual(entry["dates"], "ALL")

        store = self.server.characters
        # Prueba un personaje F y un personaje M de distinto cuerpo: ambos pueden comprar y abrir todos los paquetes.
        for acc, name, appearance in ((self.alice, b"Alicia", (1, 2, 3, 4, 5)), (self.bob, b"Beto", self.basics["Form_00_Male"])):
            store.create(name.ljust(20, b"\0") + struct.pack("<5I", *appearance), account=acc)
            profile = store.profile(acc)
            profile["cash"] = 1_000_000
            store.update_profile(profile, acc)
            for pkg_sn, expected_rewards in random_boxes.FASHION_PACKAGES.items():
                reply, buy_detail = shop.buy(store, catalog, shop.REQUEST.pack(3, 8, pkg_sn, 1, 0, 0), acc, now=1700000000)
                self.assertEqual(buy_detail["result"], "comprado", (acc, pkg_sn))
                uid = struct.unpack_from("<I", reply, 2)[0]
                packets, use_detail = shop.use_item(store, struct.pack("<I", pkg_sn), account=acc, now=1700000010, mail=self.server.mail)
                self.assertEqual(use_detail["result"], "usado")
                self.assertEqual(packets[0][0], shop.SC_SEND_USEITEM)
                out_sn, ok, count = struct.unpack_from("<IBB", packets[0][1])
                self.assertEqual((out_sn, ok, count), (pkg_sn, 1, len(expected_rewards)))
                unpacked = [
                    struct.unpack_from("<BIB", packets[0][1], 6 + idx * 6)
                    for idx in range(count)
                ]
                self.assertEqual(unpacked, [(k, sn, 4) for k, sn in expected_rewards])
                self.assertEqual(packets[1], (shop.SC_ITEM_DELETE, struct.pack("<BBBI", 1, 1, 8, uid)))
                mail_packets = packets[2:]
                self.assertEqual(len(mail_packets), len(expected_rewards))
                self.assertTrue(all(cmd == 526 for cmd, _ in mail_packets))

    async def test_fashion_package_end_to_end_mail_claim(self):
        from servidor.juego import random_boxes, shop
        from servidor.juego.avatar_inventory import clothing_inventory

        self.server.item_prices = self.cat
        self.server.mail.prices = self.server.item_prices
        alice = await self.enter("alice", "secret1", "Alicia")
        await drain(alice)
        profile = self.server.characters.profile(self.alice)
        profile["cash"] = 100000
        self.server.characters.update_profile(profile, self.alice)

        # Verano No. 4 (F2, SN 1086): 2 prendas individuales + 1 set = 3 recompensas ilimitadas.
        await alice.send(104, shop.REQUEST.pack(3, 8, 1086, 1, 0, 0))
        buy_packets = await drain(alice)
        self.assertEqual(buy_packets[0][0], 105)
        self.assertEqual(buy_packets[0][1][0], 1)

        await alice.send(184, struct.pack("<I", 1086))
        use_packets = await drain(alice)
        self.assertEqual([p[0] for p in use_packets], [185, 128, 526, 526, 526])
        expected = random_boxes.package_rewards(1086)
        self.assertEqual(struct.unpack_from("<IBB", use_packets[0][1]), (1086, 1, len(expected)))
        await alice.send(1500, b"\x03" + struct.pack("<IB", 1086, len(expected)))
        self.assertEqual(await drain(alice), [])

        claimed_sns = []
        for mail_cmd, mail_body in use_packets[2:]:
            self.assertEqual(mail_cmd, 526)
            mail_id, = struct.unpack_from("<Q", mail_body, 0)
            await alice.send(531, struct.pack("<Q", mail_id))
            info_packets = await drain(alice)
            self.assertEqual(info_packets[0][0], 532)
            await alice.send(138, struct.pack("<QI", mail_id, 0))
            claim_packets = await drain(alice)
            self.assertEqual(claim_packets[0][0], 139)
            ok, c_kind, _, c_sn = struct.unpack_from("<BBII", claim_packets[0][1])
            self.assertEqual(ok, 1)
            self.assertEqual(struct.unpack_from("<BBQ", claim_packets[0][1], 10), (0, shop.PERIOD_INFINITE, 0))
            claimed_sns.append((c_kind, c_sn))
        self.assertEqual(claimed_sns, [(1, 12426), (9, 914), (1, 12439)])

        from servidor.juego.avatar_inventory import clothing_inventory, purchased_inventory
        clothes_pkt = clothing_inventory(self.server.characters, self.alice)
        set_pkt = purchased_inventory(self.server.characters, 9, self.alice)[0]
        self.assertIn(12426, [row[1] for row in self.server.characters.purchases(self.alice)])
        self.assertIn(12439, [row[1] for row in self.server.characters.purchases(self.alice)])
        self.assertIn(914, [row[1] for row in shop.owned_items(self.server.characters, 9, self.alice)])
        self.assertGreater(clothes_pkt[0], 0)
        self.assertGreater(set_pkt[0], 0)
        alice.close()

    async def test_item_delete_127_persists_across_relogin(self):
        from servidor.juego import shop

        self.server.item_prices = self.cat
        alice = await self.enter("alice", "secret1", "Alicia")
        await drain(alice)
        profile = self.server.characters.profile(self.alice)
        profile["cash"] = 50000
        self.server.characters.update_profile(profile, self.alice)

        # Compra un rostro temporal de F2_Timida (11468) como en el inventario real y lo borra con 127 CS_ITEM_DELETE.
        await alice.send(104, shop.REQUEST.pack(3, 1, 11468, 3, 0, 0))
        buy_packets = await drain(alice)
        self.assertEqual(buy_packets[0][0], 105)
        deleted_uid = struct.unpack_from("<I", buy_packets[0][1], 2)[0]

        await alice.send(shop.CS_ITEM_DELETE, struct.pack("<BI", 1, deleted_uid))
        del_packets = await drain(alice)
        self.assertEqual(del_packets, [(shop.SC_ITEM_DELETE, struct.pack("<BBBI", 1, 1, 1, deleted_uid))])
        alice.close()

        # Al volver a entrar, el inventario (17) no debe volver a traer ese uid borrado.
        client, _ = await self.login_as("alice", "secret1")
        client.close()
        relog = FakeClient(self.server)
        await relog.connect(self.ports[1])
        await relog.send(5, b"alice\0")
        self.assertEqual(await relog.receive(), (6, b"\x01\x01\x00"))
        await relog.send(15, b"")
        relog_packets = await drain(relog)
        inv17 = next(body for cmd, body in relog_packets if cmd == 17)
        count = inv17[0]
        from servidor.juego.avatar_inventory import EVENT_ITEM
        uids = [EVENT_ITEM.unpack_from(inv17, 1 + i * EVENT_ITEM.size)[0] for i in range(count)]
        self.assertNotIn(deleted_uid, uids)
        relog.close()

    async def test_equipped_set_and_accessories_in_charinfo_room_equip_and_couple(self):
        from servidor.comun import protocol
        from servidor.juego import couple, messenger, shop

        self.server.item_prices = self.cat
        f2_app = (11788, 11468, 1564, 6159, 10461)
        alice = await self.enter("alice", "secret1", "Alicia", appearance=f2_app)
        bob = await self.enter("bob_2", "secret2", "Roberto", appearance=f2_app)
        await drain(alice)
        await drain(bob)

        profile = self.server.characters.profile(self.alice)
        profile["cash"] = 50000
        self.server.characters.update_profile(profile, self.alice)

        # Compra un conjunto F (608 = F2_Muchacha linda) y dos accesorios compatibles (110, 3226) en tienda.
        await alice.send(104, shop.REQUEST.pack(3, 9, 608, 4, 0, 0))
        buy_set = await drain(alice)
        set_uid = struct.unpack_from("<I", buy_set[0][1], 2)[0]
        await alice.send(104, shop.REQUEST.pack(3, 7, 110, 4, 0, 0))
        buy_acc1 = await drain(alice)
        acc1_uid = struct.unpack_from("<I", buy_acc1[0][1], 2)[0]
        await alice.send(104, shop.REQUEST.pack(3, 7, 3226, 4, 0, 0))
        buy_acc2 = await drain(alice)
        acc2_uid = struct.unpack_from("<I", buy_acc2[0][1], 2)[0]

        # Alicia crea una sala (25) y Roberto entra (27); luego equipa set + 2 accesorios (109 -> 83 a Roberto).
        room_name = b"SalaRopa"
        await alice.send(25, bytes((len(room_name),)) + room_name + bytes((1, 0)) + bytes(8) + struct.pack("<I", 0))
        create_reply = await drain(alice)
        room_id, = struct.unpack_from("<H", next(body for cmd, body in create_reply if cmd == 26), 1)
        await bob.send(27, struct.pack("<I", room_id) + bytes(8))
        await drain(bob)

        base = 1000000 * self.alice
        # 109 CS_CHANGE_EQUIPCOMPOSITION: body(4), 5 prendas(20), set(4), tail(9 con body[36]=n_acc), n_acc * u32.
        equip_body = (
            struct.pack("<7I", base + 1, *(base + 2 + i for i in range(5)), set_uid)
            + bytes(8)
            + bytes((2,))
            + struct.pack("<2I", acc1_uid, acc2_uid)
        )
        await alice.send(109, equip_body)
        equip_reply = await drain(alice)
        self.assertIn((110, b"\x01"), equip_reply)
        bob_packets = await drain(bob)
        change83 = next(body for cmd, body in bob_packets if cmd == 83)
        self.assertEqual(struct.unpack_from("<I", change83, 28)[0], 608)
        self.assertEqual(change83[57], 2)
        self.assertEqual(struct.unpack_from("<2I", change83, 58), (110, 3226))

        # Al consultar Info personal (553 -> 554), deben venir el conjunto (362) y los 2 accesorios (366..375),
        # preservando la pose/fondo/piel del diario y el visible=1 al final (412 + 8).
        self.assertTrue(self.server.messenger.save_profile(
            self.alice, struct.pack("<100s19s3I", b"Hola", b"2000-01-01", 11, 22, 33), owns=lambda _: True
        ))
        await alice.send(553, struct.pack("<B20s", 0, b"Alicia".ljust(20, b"\0")))
        charinfo = next(body for cmd, body in await drain(alice) if cmd == 554)
        self.assertEqual(len(charinfo), 413 + 8)
        self.assertEqual(struct.unpack_from("<I", charinfo, 362)[0], 608)
        self.assertEqual(charinfo[366], 2)
        self.assertEqual(struct.unpack_from("<2I", charinfo, 367), (110, 3226))
        self.assertEqual(struct.unpack_from("<3I", charinfo, 375), (11, 22, 33))
        self.assertEqual(charinfo[-1], 1)

        # Tambien verifica el 34 al entrar un tercer jugador y el 273/5 de info de pareja.
        self.accounts.create("carla", "secret3")
        carla = await self.enter("carla", "secret3", "Carla", appearance=f2_app)
        await drain(carla)
        await carla.send(27, struct.pack("<I", room_id) + bytes(8))
        carla_packets = await drain(carla)
        alice_room34 = next(body for cmd, body in carla_packets if cmd == 34 and struct.unpack_from("<I", body, 0)[0] == self.alice)
        self.assertEqual(struct.unpack_from("<I", alice_room34, 129)[0], 608)
        self.assertEqual(alice_room34[164], 2)
        self.assertEqual(struct.unpack_from("<2I", alice_room34, 165), (110, 3226))

        couple_row = dict(idx=1, a=self.alice, b=self.bob, deco=b"", title=0, level=1, exp=0, title_flag=0, married=0, wedding_date=0, created=1700000000, divorce_by=0, message=b"")
        app = self.server.characters.current_appearance(self.alice)
        payload = couple.encode_info(couple_row, [(self.alice, b"Alicia", app, 608, (110, 3226)), (self.bob, b"Roberto", app, 0xFFFFFFFF, ())])
        self.assertEqual(len(payload), couple.INFO_SIZE + 8)
        self.assertEqual(struct.unpack_from("<I", payload, 375 + 25 + 24)[0], 608)
        self.assertEqual(payload[375 + 25 + 32:375 + 25 + 34], bytes((1, 2)))
        self.assertEqual(struct.unpack_from("<2I", payload, 375 + 25 + 34), (110, 3226))

        carla.close()
        bob.close()
        alice.close()

    async def test_event_attendance_and_stamp_calendar_flow(self):
        from datetime import datetime
        import random
        from servidor.juego import attendance, mail, random_boxes, shop

        self.server.item_prices = self.cat
        self.server.mail.prices = self.server.item_prices
        day = [datetime(2026, 12, 1, 10, 0).timestamp()]
        self.server.attendance.clock = lambda: day[0]
        self.server.attendance.rng = random.Random(7)

        f2_app = (11788, 11468, 1564, 6159, 10461)
        alice = await self.enter("alice", "secret1", "Alicia", appearance=f2_app)
        await drain(alice)

        # Al abrir Evento (2031 [1, 1]) responde [1, 1, 1, 0]; al consultar pestañas (2, 1..3) el dia 1
        # queda disponible en Nuevo (1) y Diaria (3), mientras Inactivos (2) arranca en 0.
        await alice.send(2031, bytes((1, 1)))
        self.assertIn((2032, bytes((1, 1, 1, 0))), await drain(alice))
        for tab, expected in ((1, (1, 0)), (2, (0, 0)), (3, (1, 0))):
            await alice.send(2031, bytes((2, tab)))
            self.assertIn((2032, bytes((2, tab, 1, *expected))), await drain(alice))

        # Reclama dia 1 de Nuevo -> manda correo con Premio de asistencia (8:621 para chica) y [3, 1, 1];
        # un segundo reclamo el mismo dia devuelve error [3, 1, 0].
        await alice.send(2031, bytes((3, 1, 1)))
        claim_packets = await drain(alice)
        self.assertIn((2032, bytes((3, 1, 1))), claim_packets)
        mail_notice = next(body for cmd, body in claim_packets if cmd == mail.SC_MSN_MAIL)
        mail_id = struct.unpack_from("<Q", mail_notice, 0)[0]
        self.assertEqual(self.server.mail.mail(self.alice, mail_id)["item_sn"], 621)

        await alice.send(2031, bytes((3, 1, 1)))
        self.assertIn((2032, bytes((3, 1, 0))), await drain(alice))

        # Recoge el premio del correo (138 -> 139) y lo abre (184 -> 185 + 526).
        await alice.send(138, struct.pack("<QI", mail_id, 0))
        take_packets = await drain(alice)
        take_reply = next(body for cmd, body in take_packets if cmd == 139)
        self.assertEqual(take_reply[:2], bytes((mail.TAKEN, 8)))
        await alice.send(184, struct.pack("<I", 621))
        open_packets = await drain(alice)
        open_reply = next(body for cmd, body in open_packets if cmd == 185)
        self.assertEqual(struct.unpack_from("<IBB", open_reply, 0), (621, 1, 1))
        self.assertTrue(any(cmd == mail.SC_MSN_MAIL for cmd, _ in open_packets))

        # Al iniciar sesion marca automaticamente la asistencia del calendario (274 [1], [2, 0]).
        await alice.send(274, b"\x01")
        info39 = next(body for cmd, body in await drain(alice) if cmd == 275)
        self.assertEqual(len(info39), 39)
        self.assertEqual(info39[:9], struct.pack("<BBIBB", 1, 1, 0, 0, 1) + b"\x00")

        await alice.send(274, b"\x02\x00")
        attend_packets = await drain(alice)
        self.assertEqual(attend_packets, [(275, struct.pack("<BBBBB", 2, 1, 1, 1, 1))])
        # Marcar dos veces el mismo dia devuelve resultado 5 ("Una estampa por cada dia!").
        await alice.send(274, b"\x02\x00")
        self.assertEqual(await drain(alice), [(275, struct.pack("<BBBBB", 2, 5, 1, 1, 1))])

        # Sin estampas suficientes para canjear 3 -> error [3, 2]; con 1 sello si canjea -> [3, 1, ...].
        await alice.send(274, b"\x03\x03")
        self.assertEqual(await drain(alice), [(275, bytes((3, 2)))])
        await alice.send(274, b"\x03\x01")
        ex_packets = await drain(alice)
        ex_reply = next(body for cmd, body in ex_packets if cmd == 275)
        self.assertEqual((ex_reply[0], ex_reply[1], struct.unpack_from("<I", ex_reply, 2)[0]), (3, 1, 0))

        # Todos los paquetes nuevos (265, 486, 15) resuelven su cantidad real.
        self.assertEqual(random_boxes.resolve_pack(8, 265), (262, 25))
        self.assertEqual(random_boxes.resolve_pack(8, 486), (485, 5))
        self.assertEqual(random_boxes.resolve_pack(8, 15), (21, 1))
        alice.close()

    def test_attendance_progression_milestones_and_exchange_rewards(self):
        from datetime import datetime, timedelta
        import random
        from servidor.juego import attendance, characters, mail, messenger, shop

        prices = self.cat
        store = characters.CharacterStore(":memory:")
        self.addCleanup(store.connection.close)
        store.create(struct.pack("<20s5I", b"Alicia", 11788, 11468, 1564, 6159, 10461), account=1)
        msn = messenger.MessengerStore(store.connection)
        mailbox = mail.MailStore(store, msn, prices=prices)
        current = [datetime(2026, 12, 1, 9, 0)]
        att = attendance.AttendanceStore(store.connection, store, mail=mailbox, clock=lambda: current[0].timestamp(), rng=random.Random(1))

        # Simula 15 dias seguidos: hitos en dia 3 (3 corazones), 7 (7 corazones) y 15 (15 corazones).
        milestone_results = []
        for idx in range(15):
            current[0] = datetime(2026, 12, 1, 9, 0) + timedelta(days=idx)
            att.sync_on_login(1)
            replies = att.stamp_attend(1)
            milestone_results.append((idx + 1, replies[-1][1][1], len(replies)))
        self.assertEqual([r[1] for r in milestone_results if r[1] == 2], [2, 2, 2])
        info = att.stamp_info(1)[0][1]
        stamps, attend_count, can_attend = struct.unpack_from("<IBB", info, 2)
        self.assertEqual((stamps, attend_count, can_attend), (15, 15, 0))

        # Cambio de mes reinicia las casillas del calendario, pero conserva los sellos acumulados.
        current[0] = datetime(2027, 1, 1, 9, 0)
        jan_info = att.stamp_info(1)[0][1]
        self.assertEqual(struct.unpack_from("<IBB", jan_info, 2), (15, 0, 1))

        # Verifica que Inactivos (ComebackUser) se activa tras 14+ dias sin entrar y que todos los premios
        # de EVENT_REWARDS se pueden recoger del correo sin error.
        current[0] = datetime(2027, 1, 20, 9, 0)
        att.sync_on_login(1)
        cb_info = att.handle_event(1, bytes((2, 2)))[0][1]
        self.assertEqual(cb_info, bytes((2, 2, 1, 1, 0)))

        for ev_type, steps in attendance.EVENT_REWARDS.items():
            for step in steps:
                kind, sn, duration = att._resolve_event_reward(1, ev_type, step)
                mail_pkt = mailbox.system_mail(1, b"Test", b"Test", kind, sn, duration)
                mail_id = struct.unpack_from("<Q", mail_pkt[1], 0)[0]
                take = mailbox.take(1, struct.pack("<QI", mail_id, 0))
                self.assertEqual(take[0][1][0], mail.TAKEN, f"Fallo al recoger {ev_type}:{step} -> {(kind, sn, duration)}")

        # Fuerza cada tipo de recompensa de Sellos (Beat, EXP y objeto por correo) y comprueba su efecto.
        start_beat = store.profile(1)["beat"]
        start_exp = store.profile(1)["experience"]
        with mock.patch.object(att.rng, "choice", side_effect=[("beat", 2000), ("exp", 3500), ("item", 8, 9, 1)]):
            r_beat = att.stamp_exchange(1, b"\x03\x01")
            r_exp = att.stamp_exchange(1, b"\x03\x05")
            r_item = att.stamp_exchange(1, b"\x03\x01")
        self.assertEqual(r_beat[-1][1][6], attendance.STAMP_REWARD_BEAT)
        self.assertEqual(struct.unpack_from("<IBI", r_beat[-1][1], 2), (14, attendance.STAMP_REWARD_BEAT, 2000))
        self.assertEqual(store.profile(1)["beat"], start_beat + 2000)
        self.assertEqual(r_exp[-1][1][6], attendance.STAMP_REWARD_EXP)
        self.assertEqual(struct.unpack_from("<IBI", r_exp[-1][1], 2), (9, attendance.STAMP_REWARD_EXP, 3500))
        self.assertEqual(store.profile(1)["experience"], start_exp + 3500)
        self.assertEqual(r_item[-1][1][6], 8)
        self.assertEqual(struct.unpack_from("<IBI", r_item[-1][1], 2), (8, 8, 9))
        self.assertTrue(any(cmd == mail.SC_MSN_MAIL for cmd, _ in r_item))

    async def test_starbox_and_shop_random_boxes_buy_open_and_mail_claim(self):
        import random
        from servidor.juego import mail, random_boxes, shop

        cat = self.cat
        self.server.item_prices = cat
        self.server.mail.prices = cat

        f2_app = (11788, 11468, 1564, 6159, 10461)
        alice = await self.enter("alice", "secret1", "Alicia", appearance=f2_app)
        await drain(alice)
        profile = self.server.characters.profile(self.alice)
        profile["cash"] = 200000
        profile["beat"] = 500000
        profile["points"] = 500
        self.server.characters.update_profile(profile, self.alice)

        # Las 4 Starbox (247..250) rechazan Cash (precio 0) y se compran con Stars (payment=5).
        await alice.send(104, shop.REQUEST.pack(3, 8, 250, 1, 0, 0))
        self.assertEqual((await drain(alice))[0][1][0], shop.NOBUY)

        for sn in (247, 248, 249, 250, 418, 911, 995, 996, 997, 998, 999, 1000, 1283, 1287, 1326):
            entry = cat[f"8:{sn}"]
            payment = 5 if entry.get("heart") == "Star" else (3 if entry["currency"] == "Cash" else 2)
            await alice.send(104, shop.REQUEST.pack(payment, 8, sn, 1, 0, 0))
            buy_pkts = await drain(alice)
            self.assertEqual(buy_pkts[0][1][0], shop.OK, f"Fallo al comprar 8:{sn}")
        self.assertEqual(self.server.characters.profile(self.alice)["points"], 500 - (9 + 15 + 25 + 20))

        for sn in (247, 248, 249, 250, 418, 911, 995, 996, 997, 998, 999, 1000, 1283, 1287, 1326):
            await alice.send(184, struct.pack("<I", sn))
            use_pkts = await drain(alice)
            use_reply = next(body for cmd, body in use_pkts if cmd == 185)
            self.assertEqual(struct.unpack_from("<IBB", use_reply, 0), (sn, 1, 1))
            mail_notice = next(body for cmd, body in use_pkts if cmd == mail.SC_MSN_MAIL)
            mail_id = struct.unpack_from("<Q", mail_notice, 0)[0]

            await alice.send(138, struct.pack("<QI", mail_id, 0))
            take_pkts = await drain(alice)
            take_reply = next(body for cmd, body in take_pkts if cmd == 139)
            self.assertEqual(take_reply[0], mail.TAKEN, f"Fallo al cobrar premio de 8:{sn}")

        # Premios fieles a cada caja tematica.
        rng = random.Random(42)
        for _ in range(15):
            self.assertIn(random_boxes.roll_shop_box(418, cat=cat, form="Form_01_Female", rng=rng)[:2], ((7, 2215), (7, 2217), (7, 2219)))
            self.assertIn(random_boxes.roll_shop_box(418, cat=cat, form="Form_00_Male", rng=rng)[:2], ((7, 2214), (7, 2216), (7, 2218)))
            rk, rsn, rdur = random_boxes.roll_shop_box(301, cat=cat, form="Form_01_Female", rng=rng)
            self.assertTrue(rk == 1 and 5839 <= rsn <= 5864 and rdur == 2)
            rk, rsn, rdur = random_boxes.roll_shop_box(427, cat=cat, form="Form_01_Female", rng=rng)
            self.assertTrue(rk == 1 and 7617 <= rsn <= 7634 and rdur == 2)
            rk, rsn, rdur = random_boxes.roll_shop_box(499, cat=cat, form="Form_01_Female", rng=rng)
            self.assertTrue(rk == 1 and 8174 <= rsn <= 8183 and rdur == 2)
            rk, rsn, rdur = random_boxes.roll_shop_box(695, cat=cat, form="Form_01_Female", rng=rng)
            self.assertTrue(rk == 1 and 9223 <= rsn <= 9236 and rdur == 2)
            rk, rsn, rdur = random_boxes.roll_shop_box(938, cat=cat, form="Form_01_Female", rng=rng)
            self.assertTrue(rk == 8 and 940 <= rsn <= 944)

        # Verifica que todas las cajas registradas en SHOP_BOX_KINDS arrojan premios cobrables en correo.
        for sn in sorted(random_boxes.SHOP_BOX_KINDS):
            for form in random_boxes._ALL_FORMS:
                if not random_boxes.has_rewards(sn, cat, form):
                    continue   # caja sin ropa para ese cuerpo: ni se vende ni se abre
                rk, rsn, rdur = random_boxes.roll_shop_box(sn, cat=cat, form=form, rng=rng)
                mail_pkt = self.server.mail.system_mail(self.alice, b"Caja", b"Premio", rk, rsn, rdur)
                mid = struct.unpack_from("<Q", mail_pkt[1], 0)[0]
                take = self.server.mail.take(self.alice, struct.pack("<QI", mid, 0))
                if take[0][1][0] == mail.INVENTORY_FULL:
                    with self.server.characters.connection:
                        self.server.characters.connection.execute("DELETE FROM character_shop_items WHERE account=?", (self.alice,))
                    take = self.server.mail.take(self.alice, struct.pack("<QI", mid, 0))
                self.assertEqual(take[0][1][0], mail.TAKEN, f"Premio invalido para 8:{sn} ({form}): {(rk, rsn, rdur)}")

        # Paquetes de cajas (5+1, 10+3, 20+7) resuelven su cantidad real.
        self.assertEqual(random_boxes.resolve_pack(8, 1157), (1057, 6))
        self.assertEqual(random_boxes.resolve_pack(8, 1179), (866, 13))
        self.assertEqual(random_boxes.resolve_pack(8, 1186), (868, 27))
        alice.close()

    async def test_general_item_stacking_and_unique_key64(self):
        from servidor.juego import avatar_inventory, mail, shop

        cat = self.cat
        self.server.item_prices = cat
        self.server.mail.prices = cat

        f2_app = (11788, 11468, 1564, 6159, 10461)
        alice = await self.enter("alice", "secret1", "Alicia", appearance=f2_app)
        await drain(alice)
        profile = self.server.characters.profile(self.alice)
        profile["points"] = 500
        self.server.characters.update_profile(profile, self.alice)

        # Comprar Caja platina (250) dos veces debe reutilizar el mismo UID, sumar cantidad=2
        # y llevar key64=uid en 105 (evita colision en mapa 0x34 del cliente al abrir/borrar).
        await alice.send(104, shop.REQUEST.pack(5, 8, 250, 1, 0, 0))
        buy1 = next(body for cmd, body in await drain(alice) if cmd == 105)
        uid1 = struct.unpack_from("<I", buy1, 2)[0]
        key64_1 = struct.unpack_from("<Q", buy1, 16)[0]
        qty1 = struct.unpack_from("<I", buy1, 39)[0]
        self.assertEqual((key64_1, qty1), (uid1, 1))

        await alice.send(104, shop.REQUEST.pack(5, 8, 250, 1, 0, 0))
        buy2 = next(body for cmd, body in await drain(alice) if cmd == 105)
        uid2 = struct.unpack_from("<I", buy2, 2)[0]
        qty2 = struct.unpack_from("<I", buy2, 39)[0]
        self.assertEqual((uid2, qty2), (uid1, 2))

        # Inserta una fila duplicada heredada en SQLite y verifica que event_inventory (24) las fusione
        # en un solo casillero con key64=uid para cada objeto distinto.
        with self.server.characters.connection:
            dup_uid = shop.new_uid(self.server.characters.connection)
            self.server.characters.connection.execute(
                "INSERT INTO character_shop_items VALUES (?,?,?,?,?,?,?,?,?,?)",
                (dup_uid, self.alice, 8, 250, 1, 0, 1700000000, 20, "points", 3),
            )
        await alice.send(104, shop.REQUEST.pack(5, 8, 247, 1, 0, 0))
        buy_silver = next(body for cmd, body in await drain(alice) if cmd == 105)
        silver_uid = struct.unpack_from("<I", buy_silver, 2)[0]
        self.assertNotEqual(silver_uid, uid1)

        inv24 = avatar_inventory.event_inventory(self.server.characters, self.alice)
        records = [avatar_inventory.EVENT_ITEM.unpack_from(inv24, 1 + i * avatar_inventory.EVENT_ITEM.size) for i in range(inv24[0])]
        plat_rows = [r for r in records if r[1] == 250]
        self.assertEqual(len(plat_rows), 1)
        self.assertEqual((plat_rows[0][0], plat_rows[0][2], plat_rows[0][5]), (uid1, uid1, 5))
        keys64 = [r[2] for r in records]
        self.assertEqual(len(keys64), len(set(keys64)))

        # Abrir todas las Caja de plata (1 -> 0 -> 128) y una Caja platina debe limpiar sin colision.
        await alice.send(184, struct.pack("<I", 247))
        use_silver = await drain(alice)
        self.assertIn((128, struct.pack("<BBBI", 1, 1, 8, silver_uid)), use_silver)

        # Recoger otra Caja platina desde correo (138 -> 139) tambien apila sobre el mismo UID.
        mail_pkt = self.server.mail.system_mail(self.alice, b"Regalo", b"Caja", 8, 250, 1)
        await drain(alice)
        mid = struct.unpack_from("<Q", mail_pkt[1], 0)[0]
        await alice.send(138, struct.pack("<QI", mid, 0))
        take_reply = next(body for cmd, body in await drain(alice) if cmd == 139)
        self.assertEqual(struct.unpack_from("<BBII", take_reply, 0)[:4], (mail.TAKEN, 8, uid1, 250))
        self.assertEqual(struct.unpack_from("<Q", take_reply, 12)[0], uid1)
        self.assertEqual(struct.unpack_from("<I", take_reply, 35)[0], 6)
        alice.close()

    def _character(self, form, account=None):
        store, account = self.server.characters, account or self.alice
        store.create(b"Alicia".ljust(20, b"\0") + struct.pack("<5I", *self.basics[form]), account=account)
        store.update_profile({**store.profile(account), "cash": 100000}, account)
        return store

    def _give_item(self, sn, quantity):
        with self.server.characters.connection as connection:
            connection.execute("INSERT INTO character_shop_items VALUES (3000500,?,8,?,1,0,0,0,'cash',?)", (self.alice, sn, quantity))

    def _quantity(self, sn):
        return sum(row[4] for row in self.server.characters.connection.execute(
            "SELECT uid,item_sn,0,0,quantity FROM character_shop_items WHERE account=? AND item_sn=?", (self.alice, sn)))

    def test_failed_use_keeps_stacked_item(self):
        from servidor.juego import shop
        store = self._character("Form_01_Female")
        self._give_item(418, 2)
        with mock.patch("servidor.juego.random_boxes.roll_shop_box", side_effect=RuntimeError("sorteo")):
            with self.assertRaises(RuntimeError):
                shop.use_item(store, struct.pack("<I", 418), self.alice, mail=self.server.mail)
        self.assertEqual(self._quantity(418), 2)
        store.connection.execute("DELETE FROM character_shop_items")
        self._give_item(17, 2)
        with mock.patch.object(store, "set_keep_title", side_effect=RuntimeError("titulo")):
            with self.assertRaises(RuntimeError):
                shop.use_item(store, struct.pack("<I", 17), self.alice)
        self.assertEqual(self._quantity(17), 2)
        self.assertEqual(shop.use_item(store, struct.pack("<I", 17), self.alice)[1]["result"], "usado")
        self.assertEqual(self._quantity(17), 1)

    def test_boxes_without_clothes_for_the_body_are_neither_sold_nor_opened(self):
        from servidor.juego import shop
        store = self._character("Form_02_Male")
        request = shop.REQUEST.pack(3, 8, 187, 1, 0, 0)   # Polos Meme: solo hay para Form_00_Male y Form_01_Female
        _, detail = shop.buy(store, self.cat, request, self.alice)
        self.assertEqual(detail["result"], "cuerpo_o_genero_incompatible")
        self.assertEqual(store.profile(self.alice)["cash"], 100000)
        self._give_item(187, 1)
        packets, detail = shop.use_item(store, struct.pack("<I", 187), self.alice, mail=self.server.mail)
        self.assertEqual((packets, detail["result"]), ([(185, struct.pack("<IB", 187, 0))], "sin_premios_para_el_cuerpo"))
        self.assertEqual(self._quantity(187), 1)
        self._character("Form_00_Male", self.bob)
        self.assertEqual(shop.buy(store, self.cat, request, self.bob)[1]["result"], "comprado")

    def test_mixed_boxes_only_give_clothes_for_the_body(self):
        import random
        from servidor.juego import random_boxes
        rng = random.Random(3)
        for form in ("Form_01_Male", "Form_00_Female"):
            for sn in (250, 866, 867, 868, 1000):
                for _ in range(60):
                    kind, item, _ = random_boxes.roll_shop_box(sn, cat=self.cat, form=form, rng=rng)
                    if kind in (1, 7, 9):
                        self.assertEqual(self.cat[f"{kind}:{item}"]["avatar_class"], form, (sn, kind, item))

    def test_stamp_experience_never_lowers_level(self):
        store = self._character("Form_01_Female")
        store.set_level(50, self.alice)
        self.server.attendance.stamp_attend(self.alice)
        with mock.patch.object(self.server.attendance.rng, "choice", return_value=("exp", 500)):
            self.server.attendance.stamp_exchange(self.alice, b"\x03\x01")
        self.assertEqual(store.level(self.alice), 50)


if __name__ == "__main__":
    unittest.main()
