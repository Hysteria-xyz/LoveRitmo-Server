if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cliente import first_run

class DistributionTests(unittest.TestCase):
    def test_empty_installation_is_rejected_without_writing(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError): first_run.validate_game(d)
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_unknown_executable_is_rejected_without_modification(self):
        with tempfile.TemporaryDirectory() as d:
            exe=Path(d)/"LoveRitmo.exe";exe.write_bytes(b"unsupported")
            with self.assertRaises(ValueError): first_run.validate_game(d)
            self.assertEqual(exe.read_bytes(), b"unsupported")

    def test_clean_checkout_requires_setup_before_launcher_import(self):
        with tempfile.TemporaryDirectory() as d, patch.object(first_run,"BASE",Path(d)):
            self.assertFalse(first_run.ready())

class DisplayTests(unittest.TestCase):
    def test_every_resolution_has_a_launcher_entry_and_a_valid_shape(self):
        from cliente.display_adapter import SIZES, WIDE
        from cliente.launcher_app import RESOLUTIONS
        self.assertEqual(set(RESOLUTIONS.values()), set(SIZES))
        for key in WIDE:
            width, height = SIZES[key]
            self.assertTrue(width * 3 > height * 4 and width * 5 <= height * 12, key)

    def test_screen_and_monitor_modes_limit_the_choices(self):
        from cliente.display_adapter import fits_screen
        modes = {(1920, 1080), (1600, 900), (1280, 720)}
        self.assertTrue(fits_screen("900p", (1920, 1080), modes))
        self.assertFalse(fits_screen("1440p", (1920, 1080), modes))       # mayor que la pantalla
        self.assertFalse(fits_screen("1050p-16x10", (1920, 1080), modes))  # el monitor no tiene ese modo

    def test_settings_keep_fps_when_only_the_resolution_changes(self):
        from cliente.display_adapter import save_settings, load_settings
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(load_settings(d), {"resolution": "original", "fps": "libre"})
            save_settings(d, "900p", "vsync")
            save_settings(d, "1080p")
            self.assertEqual(load_settings(d), {"resolution": "1080p", "fps": "vsync"})
            with self.assertRaises(ValueError):
                save_settings(d, "900p", "turbo")


def fixed_bot_settings(value):
    """Bots de prueba que no leen data/shop-items.json (lo genera el juego y no esta en git)."""
    profiles = [{"name": f"Bot{i}", "form": "Form_00_Female", "level": 10 * i, "accuracy": 100,
                 "appearance": [0] * 5} for i in range(1, 6)]
    return {"count": int(value.get("count", 0)), "profiles": profiles}


class RealtimeOpcodeConsoleTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("servidor.juego.bots.validate_settings", fixed_bot_settings)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_format_event_includes_direction_hex_and_name(self):
        from herramientas.live_console import format_event
        recv_line, recv_style = format_event({"time": 1700000000, "event": "received", "identifier": 25, "name": "CS_CREATE_ROOM", "payload_bytes": 33})
        sent_line, sent_style = format_event({"time": 1700000000, "event": "sent", "identifier": 26, "name": "SC_CREATE_ROOM", "payload_bytes": 3, "body_hex": "010100"})
        unimpl_line, unimpl_style = format_event({"time": 1700000000, "event": "unimplemented", "identifier": 294, "name": "packet_294", "payload_bytes": 2, "body_hex": "0200"})
        self.assertEqual(recv_style, "recv")
        self.assertIn("<- [CS]", recv_line)
        self.assertIn("25 (0x0019) CS_CREATE_ROOM (33 B)", recv_line)
        self.assertEqual(sent_style, "sent")
        self.assertIn("-> [SC]", sent_line)
        self.assertIn("26 (0x001A) SC_CREATE_ROOM (3 B)  010100", sent_line)
        self.assertEqual(unimpl_style, "warn")
        self.assertIn("!! [CS]", unimpl_line)
        self.assertIn("294 (0x0126)", unimpl_line)
        self.assertIn("SIN RESPUESTA", unimpl_line)

    def test_opcode_console_logger_writes_realtime_to_console_without_file(self):
        from herramientas.live_console import OpcodeConsoleLogger
        lines = []
        with tempfile.TemporaryDirectory() as d:
            logger = OpcodeConsoleLogger(color=False, echo=lines.append)
            self.assertIsNone(logger.log_path)
            logger.banner(Path(d) / "runtime-server.ndjson")
            logger.log_event({"time": 1700000001, "event": "received", "identifier": 901, "name": "CS_KEEPALIVE", "payload_bytes": 0}, show_noise=False)
            self.assertFalse(any("901" in line for line in lines))
            logger.log_event({"time": 1700000002, "event": "received", "identifier": 901, "name": "CS_KEEPALIVE", "payload_bytes": 0}, show_noise=True)
            self.assertTrue(any("901 (0x0385)" in line for line in lines))
            logger.log_event({"time": 1700000003, "event": "unimplemented", "identifier": 555, "name": "packet_555", "payload_bytes": 4, "body_hex": "01020304"})
            self.assertTrue(any("555 (0x022B) packet_555" in line for line in lines))
            summary = "\n".join(logger.summary_lines())
            self.assertIn("paquetes recibidos: 1, enviados: 0", summary)
            self.assertIn("555 packet_555", summary)
            logger.close()
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_incremental_tail_skip_to_end_only_reads_new_events(self):
        from cliente.launcher_app import IncrementalTail
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "runtime-server.ndjson"
            path.write_text('{"event": "received", "identifier": 1}\n', encoding="utf-8")
            tail = IncrementalTail()
            tail.skip_to_end(path)
            self.assertEqual(tail.read(path), [])
            with path.open("a", encoding="utf-8") as stream:
                stream.write('{"event": "sent", "identifier": 2}\n')
            self.assertEqual(tail.read(path), ['{"event": "sent", "identifier": 2}'])

    def test_shop_economy_opcodes_registered_in_contracts_and_protocol(self):
        import json
        from servidor.comun import protocol
        contracts = json.loads((Path(__file__).resolve().parents[1] / "servidor" / "packet_contracts.json").read_text(encoding="utf-8"))
        by_id = {entry["id"]: entry for entry in contracts["packets"]}
        expected = {
            0x0088: "SC_SEND_ECONOMIC",
            0x00B6: "CS_REQ_ECONOMIC",
            0x00D3: "CS_USER_EVENT_SHOP_BUY",
            0x00D4: "SC_USER_EVENT_SHOP_BUY",
            0x00DD: "CS_WORD_EVENT_SHOP_INFO",
            0x00DE: "SC_WORD_EVENT_SHOP_INFO",
            0x00DF: "CS_WORD_EVENT_SHOP_APP",
            0x00E0: "SC_WORD_EVENT_SHOP_APP",
            0x030F: "SC_ANS_CASHEVENT",
            0x080F: "CS_REQ_PRODUCE_PROCESS",
            0x0810: "SC_ANS_PRODUCE_PROCESS",
            0x085F: "CS_REQ_SALESYSTEM",
            0x0860: "SC_ANS_SALESYSTEM",
        }
        for opcode, name in expected.items():
            self.assertEqual(getattr(protocol, name), opcode)
            self.assertIn(opcode, by_id)
            self.assertEqual(by_id[opcode]["name"], name)
            self.assertEqual(by_id[opcode]["transform_selector"], 1)

    def test_extended_opcodes_registered_in_contracts_and_protocol(self):
        import json
        from servidor.comun import protocol
        contracts = json.loads((Path(__file__).resolve().parents[1] / "servidor" / "packet_contracts.json").read_text(encoding="utf-8"))
        by_id = {entry["id"]: entry for entry in contracts["packets"]}
        self.assertEqual(protocol.CS_LOGIN, 0x0001)
        self.assertEqual(by_id[1]["name"], "CS_LOGIN")
        plain = {0x0258: "NULL_PACKET", 0x02BF: "SA_NOTIFY"}
        rc4 = {
            0x0807: "CS_REQ_CHAMPIONSHIP", 0x0808: "SC_ANS_CHAMPIONSHIP",
            0x080B: "CS_REQ_TREASUREHUNT", 0x080C: "SC_ANS_TREASUREHUNT",
            0x080D: "CS_REQ_GAMEMODE_INFO", 0x080E: "SC_ANS_GAMEMODE_INFO",
            0x0825: "CS_REQ_CAPTURE_BATTLE", 0x0826: "SC_ANS_CAPTURE_BATTLE",
            0x0827: "CS_REQ_COUPLESHOPPING", 0x0828: "SC_ANS_COUPLESHOPPING",
            0x0829: "CS_REQ_CURRENT_CAPTURE_INFO", 0x082A: "SC_ANS_CURRENT_CAPTURE_INFO",
            0x082F: "CS_REQ_CHALLENGE", 0x0830: "SC_ANS_CHALLENGE",
            0x0831: "CS_REQ_FIGURE_SKATING", 0x0832: "SC_ANS_FIGURE_SKATING",
            0x0833: "CS_REQ_LIMITEDITEM", 0x0834: "SC_ANS_LIMITEDITEM",
            0x0835: "CS_REQ_STASH", 0x0836: "SC_ANS_STASH",
            0x0837: "CS_REQ_TRADE", 0x0838: "SC_ANS_TRADE",
            0x0839: "CS_REQ_GAMEAI", 0x083A: "SC_ANS_GAMEAI",
            0x0845: "CS_REQ_PUZZLE_BOOK", 0x0846: "SC_ANS_PUZZLE_BOOK",
            0x0847: "CS_REQ_AMAZING_DUO", 0x0848: "SC_ANS_AMAZING_DUO",
            0x084B: "CS_REQ_ITEM_COLOR_DYE", 0x084C: "SC_ANS_ITEM_COLOR_DYE",
            0x0853: "CS_REQ_YEARCOLLECTION", 0x0854: "SC_ANS_YEARCOLLECTION",
            0x0859: "CS_REQ_RESERVEDITEM", 0x085A: "SC_ANS_RESERVEDITEM",
            0x0861: "CS_REQ_SERVERTIME", 0x0862: "SC_ANS_SERVERTIME",
            0x0879: "CS_REQ_ACTIONITEM", 0x087A: "SC_ANS_ACTIONITEM",
        }
        for opcode, name in plain.items():
            self.assertEqual(getattr(protocol, name), opcode)
            self.assertEqual(by_id[opcode]["name"], name)
            self.assertEqual(by_id[opcode]["transform_selector"], 4294967295)
        for opcode, name in rc4.items():
            self.assertEqual(getattr(protocol, name), opcode)
            self.assertEqual(by_id[opcode]["name"], name)
            self.assertEqual(by_id[opcode]["transform_selector"], 1)

    def test_mode_20_event_scoring_rounds_and_bots(self):
        import json, struct
        from types import SimpleNamespace
        from servidor.juego.room_runtime import RoomSession

        with tempfile.TemporaryDirectory() as d:
            songs_path = Path(d) / "songs.json"
            songs_path.write_text(json.dumps([{"ID": 2124, "BPM": 120, "Second": 180, "StartDelayTime": 0}]), encoding="utf-8")
            catalog = SimpleNamespace(entries={"0:2124": {}})
            session = RoomSession(catalog, mode=20, songs_path=songs_path, bot_count=1)
            session.start()

            # Captura real de 18 B en modo 20 subcomando 1 (judge=4 WOW)
            pkt_wow = bytes.fromhex("140001245b00000000f9001d00042fba0043")
            replies = session.mode_score(pkt_wow, slot=0)
            self.assertEqual(len(replies), 1)
            resp_id, resp_body = replies[0]
            self.assertEqual(resp_id, 187)
            self.assertEqual(len(resp_body), 19)
            mode, sub, slot, total, res16, h1, h2, judge, moment = struct.unpack("<HBBIHhHBf", resp_body)
            self.assertEqual((mode, sub, slot, total, judge), (20, 1, 0, 23332, 4))
            self.assertEqual(session.score, 23332)

            # Subcomando 2 (consulta de ronda tras WOW) -> exito (1)
            r2 = session.mode_score(struct.pack("<HBB", 20, 2, 1), slot=0)
            self.assertEqual(r2, [(187, struct.pack("<HBBB", 20, 2, 1, 1))])

            # Subcomando 3 (observado: 140003) -> 4 B limpios
            r3 = session.mode_score(bytes.fromhex("140003"), slot=0)
            self.assertEqual(r3, [(187, struct.pack("<HBB", 20, 3, 0))])

            # Bots en modo 20 emiten 187 de 19 B y suman puntos
            session.bot_clock = 0.0
            bot_pkts = session.tick_bots(now=30.0)
            self.assertTrue(bot_pkts)
            self.assertTrue(all(pid == 187 and len(payload) == 19 for pid, payload in bot_pkts))

    def test_bomb_meeting_nonstop_and_team_modes(self):
        import json, struct
        from types import SimpleNamespace
        from servidor.juego.room_runtime import RoomSession

        with tempfile.TemporaryDirectory() as d:
            songs_path = Path(d) / "songs.json"
            songs_path.write_text(json.dumps([{"ID": 2124, "BPM": 120, "Second": 180, "StartDelayTime": 0}]), encoding="utf-8")
            catalog = SimpleNamespace(entries={"0:2124": {}})

            # Modo Bomba (4): 153 (15B) -> 154 (16B) y 151 (8B)
            bomb = RoomSession(catalog, mode=4, songs_path=songs_path, bot_count=0)
            bomb.start()
            bomb_judge = struct.pack("<IHHHBf", 1200, 1, 2, 0, 4, 1.5)
            pkts = bomb.handle(153, bomb_judge, slot=0)
            self.assertEqual(pkts[0][0], 154)
            self.assertEqual((len(pkts[0][1]), pkts[0][1][0], struct.unpack_from("<I", pkts[0][1], 1)[0]), (16, 0, 1200))
            self.assertEqual([(p, len(b)) for p, b in pkts[1:]], [(151, 8)])

            # Modo Cita (5): 163 (17B) -> 164 (22B)
            meet = RoomSession(catalog, mode=5, songs_path=songs_path, bot_count=0)
            meet.add_human(1, 2, b"Chica", 1, 1)
            meet.start()
            mjudge = struct.pack("<IHHHBfBB", 500, 1, 0, 0, 4, 2.0, 2, 0xff)
            [(pid, mresp)] = meet.handle(163, mjudge, slot=0)
            self.assertEqual((pid, len(mresp), mresp[0], mresp[16], mresp[17]), (164, 22, 0, 2, 0xff))
            self.assertEqual(struct.unpack_from("<I", mresp, 1)[0], 500)

            # Modos Nonstop (17, 18): 186 sub 1 (16B -> 20B) y sub 2 (5B -> 6B)
            nonstop = RoomSession(catalog, mode=17, songs_path=songs_path, bot_count=0)
            nonstop.start()
            n1 = struct.pack("<HBIHHfB", 17, 1, 900, 0, 0, 1.0, 1)
            [(pid, nr1)] = nonstop.handle(186, n1, slot=0)
            self.assertEqual((pid, len(nr1), nr1[3], struct.unpack_from("<I", nr1, 4)[0]), (187, 20, 0, 900))
            [(pid, nr2)] = nonstop.handle(186, struct.pack("<HBH", 17, 2, 10), slot=0)
            self.assertEqual((pid, len(nr2), nr2[3]), (187, 6, 0))

            # Modo Batalla grupal (2): captura real 134 (17B) -> 135 (29B) alineado
            team = RoomSession(catalog, mode=2, songs_path=songs_path, bot_count=1)
            team.assign_teams()
            team.start()
            pkt_134 = bytes.fromhex("71330000000014120001000459c2973f00")
            [(pid, resp135)] = team.handle(134, pkt_134, slot=0)
            self.assertEqual((pid, len(resp135)), (135, 29))
            self.assertEqual(resp135[0], 0)
            self.assertEqual(struct.unpack_from("<I", resp135, 1)[0], 0x3371)
            self.assertEqual(struct.unpack_from("<HHBf", resp135, 7), (18, 1, 4, struct.unpack_from("<f", pkt_134, 12)[0]))

    def test_five_requested_modes_fixes(self):
        import json, struct
        from types import SimpleNamespace
        from unittest import mock
        from servidor.juego import room_runtime

        with tempfile.TemporaryDirectory() as d:
            songs_path = Path(d) / "songs.json"
            songs_path.write_text(json.dumps([{"ID": 2124, "BPM": 120, "Second": 180, "StartDelayTime": 0}]), encoding="utf-8")
            catalog = SimpleNamespace(entries={"0:2124": {}})

            # 1) Mucho Beat (13): sub 1 incluye bots, BeatTime se activa y tick_bots emite 187 de 22 B
            bpp = room_runtime.RoomSession(catalog, mode=13, songs_path=songs_path, bot_count=2)
            bpp.start()
            [(pid, s1)] = bpp.handle(186, bytes.fromhex("0d0001"), slot=0)
            self.assertEqual((pid, s1), (187, struct.pack("<HBB", 13, 1, 3)))
            pkt_13 = bytes.fromhex("0d000280100000000029000000040000403f0000")
            beat_times = []
            with mock.patch.object(room_runtime, "BPP_BEAT_WOWS", 2), mock.patch.object(room_runtime, "BPP_BEAT_NOTES", 2):
                for _ in range(3):
                    [(pid, r)] = bpp.handle(186, pkt_13, slot=0)
                    self.assertEqual((pid, len(r)), (187, 22))
                    beat_times.append(r[19])
            self.assertEqual(beat_times, [0, 1, 1])
            bpp.bot_clock = 0.0
            bpp_bots = bpp.tick_bots(now=4.5)
            self.assertTrue(bpp_bots)
            self.assertTrue(all(p == 187 and len(b) == 22 and b[2] == 2 for p, b in bpp_bots))

            # 2) Batalla Grupal (2 / 7): combo humano en 135 y bots con note_id=1 (sin leer [-1])
            grp = room_runtime.RoomSession(catalog, mode=7, songs_path=songs_path, bot_count=2)
            grp.assign_teams()
            grp.start()
            pkt_134 = bytes.fromhex("71330000000014120001000459c2973f00")
            [(pid, g135)] = grp.handle(134, pkt_134, slot=0)
            red_c, blue_c = struct.unpack_from("<HH", g135, 24)
            self.assertEqual((pid, red_c + blue_c), (135, 0x14))
            grp.bot_clock = 0.0
            grp_bots = grp.tick_bots(now=4.5)
            self.assertTrue(grp_bots)
            self.assertTrue(all(p == 135 and len(b) == 29 and struct.unpack_from("<H", b, 9)[0] == 1 for p, b in grp_bots))

            # 3) Wow Holic (29): 186 de 20 B -> 187 de 21 B y bots activos con 21 B
            wow = room_runtime.RoomSession(catalog, mode=29, songs_path=songs_path, bot_count=2)
            wow.start()
            pkt_29 = bytes.fromhex("1d00010000403f26120000010000002800000004")
            [(pid, w187)] = wow.handle(186, pkt_29, slot=0)
            self.assertEqual((pid, len(w187), w187[3]), (187, 21, 0))
            wow.bot_clock = 0.0
            wow_bots = wow.tick_bots(now=4.5)
            self.assertTrue(wow_bots)
            self.assertTrue(all(p == 187 and len(b) == 21 and b[:3] == b"\x1d\x00\x01" for p, b in wow_bots))

            # 4) Batalla de puntaje (12): permite jugar solo con bots y tick_bots cierra duelos con sub 3
            ace_solo = room_runtime.RoomSession(catalog, mode=12, songs_path=songs_path, bot_count=0)
            self.assertEqual(ace_solo.start(), [(43, b"\x02")])
            ace = room_runtime.RoomSession(catalog, mode=12, songs_path=songs_path, bot_count=3)
            ace.assign_teams()
            start_pkts = ace.start()
            self.assertEqual(start_pkts[0], (43, b"\x01"))
            self.assertTrue(all(ace.team_lists()))
            [(pid, a_s1)] = ace.handle(186, struct.pack("<HB", 12, 1), slot=0)
            self.assertEqual((pid, a_s1[:3]), (187, struct.pack("<HB", 12, 1)))
            ace.bot_clock = 0.0
            with mock.patch.object(room_runtime, "DUEL_NOTES", 2):
                ace_bots = ace.tick_bots(now=8.5)
            self.assertTrue(any(p == 187 and b[2] == 2 and len(b) == 17 for p, b in ace_bots))
            self.assertTrue(any(p == 187 and b[2] == 3 and len(b) == 12 for p, b in ace_bots))

            # 5) Titulo arriba (14): acepta 186 sub 2 de 20 B (1 punto por barra de 3 WOW), sub 4 (0e0004), voto a bots y tick_bots
            title = room_runtime.RoomSession(catalog, mode=14, songs_path=songs_path, bot_count=2)
            title.start()
            pkt_14 = bytes.fromhex("0e0002e93100000000db001a000400c0c6428080")
            [(pid, t2)] = title.handle(186, pkt_14, slot=0)
            self.assertEqual((pid, len(t2), t2[19], struct.unpack_from("<H", t2, 20)[0]), (187, 22, 0, 0))
            title.handle(186, pkt_14, slot=0)
            [(pid, t2_full)] = title.handle(186, pkt_14, slot=0)
            self.assertEqual((pid, len(t2_full), t2_full[19], struct.unpack_from("<H", t2_full, 20)[0]), (187, 22, 1, 1))
            [(pid, t3)] = title.handle(186, struct.pack("<HBB", 14, 3, 1), slot=0)
            self.assertEqual((pid, t3), (187, struct.pack("<HBB", 14, 3, 1)))
            [(pid, t4)] = title.handle(186, bytes.fromhex("0e0004"), slot=0)
            self.assertEqual((pid, t4), (187, struct.pack("<HBB", 14, 4, 1)))
            title.bot_clock = 0.0
            t_bots = title.tick_bots(now=4.5)
            self.assertTrue(t_bots)
            self.assertTrue(all(p == 187 and len(b) == 22 and b[:3] == b"\x0e\x00\x02" for p, b in t_bots))
            title.finish()
            self.assertEqual(title.result_extras, [])

    def test_battle_tournament_18b_packets_and_bots(self):
        import json, struct
        from servidor.juego import room_runtime
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            songs_path = Path(d) / "songs.json"
            songs_path.write_text(json.dumps([{"ID": 2124, "BPM": 120, "StartDelayTime": 0, "Second": 120}]), encoding="utf-8")
            catalog = mock.Mock(entries={"0:2124": {}})
            tour = room_runtime.RoomSession(catalog, mode=27, songs_path=songs_path, bot_count=2)
            tour.start()
            # Paquete real de LoveRitmo.exe: 18 bytes (0x12, dos bytes de relleno al final).
            pkt_18 = bytes.fromhex("1b00010019000032010200042fbae83f0000")
            [(pid, body)] = tour.handle(186, pkt_18, slot=0)
            self.assertEqual((pid, len(body)), (187, 28))
            mode, sub, players, balance, npc, npc_judge, count = struct.unpack_from("<HBIBIBB", body)
            self.assertEqual((mode, sub, players, count), (27, 1, 6400, 1))
            self.assertTrue(1 <= balance <= 100 and npc_judge in range(5))
            # WOW vs WOW mantiene balance sin bajarlo y empata en el incremento; WOW vs BIEN sube rojo y suma menos al NPC.
            from unittest.mock import patch as _patch
            tour2 = room_runtime.RoomSession(catalog, mode=27, songs_path=songs_path, bot_count=0)
            tour2.start()
            pkt_wow = struct.pack("<HBIHHBfHH", 27, 1, 10000, 0x0132, 2, 4, 0.5, 0, 0)[:18]
            with _patch.object(tour2.rng, "choices", return_value=[3]):
                [(_, b_win)] = tour2.handle(186, pkt_wow, slot=0)
            _, _, p1, bal1, n1, nj1, _ = struct.unpack_from("<HBIBIBB", b_win)
            self.assertEqual((nj1, n1), (3, 7500))
            self.assertGreater(p1, n1)
            self.assertGreater(bal1, 50)
            with _patch.object(tour2.rng, "choices", return_value=[4]):
                [(_, b_tie)] = tour2.handle(186, pkt_wow, slot=0)
            _, _, p2, bal2, n2, nj2, _ = struct.unpack_from("<HBIBIBB", b_tie)
            self.assertEqual((nj2, n2 - n1, bal2), (4, 10000, bal1))
            pkt_bien = struct.pack("<HBIHHBfHH", 27, 1, 7500, 0x0132, 2, 3, 1.0, 0, 0)[:18]
            with _patch.object(tour2.rng, "choices", return_value=[4]):
                [(_, b_loss)] = tour2.handle(186, pkt_bien, slot=0)
            _, _, p3, bal3, n3, nj3, _ = struct.unpack_from("<HBIBIBB", b_loss)
            self.assertEqual((nj3, n3 - n2), (4, 10000))
            self.assertLess(bal3, bal2)
            self.assertEqual(struct.unpack_from("<BIHHB", body, 14), (0, 6400, 0x0132, 2, 4))
            tour.bot_clock = 0.0
            bot_pkts = tour.tick_bots(now=4.5)
            self.assertTrue(bot_pkts)
            self.assertTrue(all(p == 187 and len(b) == 28 and b[:3] == b"\x1b\x00\x01" for p, b in bot_pkts))
            last_players = struct.unpack_from("<I", bot_pkts[-1][1], 3)[0]
            self.assertGreater(last_players, 6400)

    def test_ladder_sub1_rung_beat_reward_and_bots(self):
        import json, struct
        from servidor.juego import room_runtime
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            songs_path = Path(d) / "songs.json"
            songs_path.write_text(json.dumps([{"ID": 2124, "BPM": 120, "StartDelayTime": 0, "Second": 120}]), encoding="utf-8")
            catalog = mock.Mock(entries={"0:2124": {}})
            lad = room_runtime.RoomSession(catalog, mode=21, songs_path=songs_path, bot_count=2)
            lad.start()
            # 186 21/1 antes del 89 se acepta sin error y el 89 siguiente no duplica el intro.
            intro_pkts = lad.handle(186, struct.pack("<HB", 21, 1), slot=0)
            self.assertEqual(len(intro_pkts), 1)
            self.assertEqual(intro_pkts[0][0], 187)
            self.assertEqual(lad.handle(89, b"", slot=0), [(90, bytes(4))])
            # Nota WOW -> habilita lapiz -> colocar peldano da tipoBonus 1 (Beat) y suma a pair_beat.
            [(pid5, body5)] = lad.handle(186, struct.pack("<HBIHHHBfBH", 21, 5, 5000, 0, 0, 0, 4, 0.5, 0, 0), slot=0)
            self.assertEqual((pid5, struct.unpack_from("<HBBI", body5)), (187, (21, 5, 0, 5000)))
            a = 1 if lad.teams[0] == 1 else 25
            [(pid3, body3)] = lad.handle(186, struct.pack("<HBBBBBB", 21, 2, 0, a, 0, a, 1), slot=0)
            self.assertEqual((pid3, body3[9]), (187, 1))
            beat_bonus, = struct.unpack_from("<H", body3, 10)
            self.assertIn(beat_bonus, room_runtime.LADDER_RUNG_BEATS)
            self.assertEqual(lad.pair_beat[0], beat_bonus)
            lad.bot_clock = 0.0
            bot_pkts = lad.tick_bots(now=4.5)
            self.assertTrue(bot_pkts)
            self.assertTrue(all(p == 187 and len(b) == 19 and b[:3] == b"\x15\x00\x05" for p, b in bot_pkts))

    def test_wow_fighter_initial_stars_uy_safe_and_f1_even_steal(self):
        import json, struct
        from servidor.juego import room_runtime
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            songs_path = Path(d) / "songs.json"
            songs_path.write_text(json.dumps([{"ID": 2124, "BPM": 120, "StartDelayTime": 0, "Second": 120}]), encoding="utf-8")
            catalog = mock.Mock(entries={"0:2124": {}})
            wf = room_runtime.RoomSession(catalog, mode=23, songs_path=songs_path, bot_count=2)
            wf.start()
            pkts_89 = wf.handle(89, b"", slot=0)
            self.assertEqual(pkts_89[0], (90, bytes(4)))
            init_pid, init_body = pkts_89[1]
            self.assertEqual((init_pid, init_body[3]), (187, 3))
            for idx in range(3):
                rec = init_body[4 + idx * 24:4 + (idx + 1) * 24]
                self.assertEqual(struct.unpack_from("<Hi", rec, 18), (100, 0))
            # Paquete 0xFF (progreso/frase) con f=1: ni quita estrellas ni emite BONE_RSTAR impar.
            tick_f1 = struct.pack("<HBIHBHHBfB", 23, 1, 0, 0, 100, 0xFFFF, 0, 0xFF, 1.0, 1)
            [(pid, body)] = wf.handle(186, tick_f1, slot=0)
            self.assertEqual((pid, body[3]), (187, 1))
            self.assertEqual(struct.unpack_from("<Hi", body[4:], 18), (100, 0))
            # Ambos bots sacan BIEN (3) y solo el humano saca WOW (4) en f=1 -> quita 1 a cada bot (+2 al humano, RSTAR_2 par).
            bien_tail = struct.pack("<HBHHBfB", 0, 10, 1, 0, 3, 1.5, 0)
            wf.wow_fighter_step(1, 3, bien_tail)
            wf.wow_fighter_step(2, 3, bien_tail)
            wow_f1 = struct.pack("<HBIHBHHBfB", 23, 1, 1000, 0, 100, 1, 0, 4, 2.0, 1)
            [(p, b)] = wf.handle(186, wow_f1, slot=0)
            self.assertEqual((p, b[3]), (187, 3))
            thief_rec, v1_rec, v2_rec = b[4:28], b[28:52], b[52:76]
            self.assertEqual(struct.unpack_from("<Hi", thief_rec, 18), (102, 2))
            self.assertEqual(struct.unpack_from("<Hi", v1_rec, 18), (99, -1))
            self.assertEqual(struct.unpack_from("<Hi", v2_rec, 18), (99, -1))
            # Si luego el humano saca BIEN (3) frente a bots que sacaron WOW (4), pierde 1 estrella; si tambien saca WOW, no pierde.
            wf.wow_fighter_step(1, 4, bien_tail)
            wf.wow_fighter_step(2, 4, bien_tail)
            bien_pkt = struct.pack("<HBIHBHHBfB", 23, 1, 500, 0, 100, 2, 0, 3, 2.5, 0)
            [(p_lost, b_lost)] = wf.handle(186, bien_pkt, slot=0)
            self.assertEqual((p_lost, b_lost[3]), (187, 2))
            self.assertEqual(wf.mode_state["stars"][0], 101)
            wf.bot_clock = 0.0
            bot_pkts = wf.tick_bots(now=4.5)
            self.assertTrue(bot_pkts)
            self.assertTrue(all(p == 187 and b[:3] == b"\x17\x00\x01" for p, b in bot_pkts))


class MusicPorterTests(unittest.TestCase):
    def test_find_compatible_packets_exact_and_codebook_splice(self):
        from herramientas.music_porter import find_compatible_packets
        donor_path = Path("17tp_2.ogg.spak")
        prefix = b"P" * 400
        anchor = bytes(range(64))
        tail_donor = anchor + b"XYZ" + b"T" * 120
        donors = [(donor_path, [b"id", b"com", prefix + tail_donor])]

        exact = find_compatible_packets(donors, tail_donor)
        self.assertEqual(len(exact), 1)
        self.assertEqual(exact[0][2], "matching_setup_suffix")
        self.assertEqual(exact[0][1][2], prefix + tail_donor)

        snb_suffix = anchor + b"ABC" + b"T" * 120
        spliced = find_compatible_packets(donors, snb_suffix)
        self.assertEqual(len(spliced), 1)
        self.assertEqual(spliced[0][2], "spliced_setup_codebook")
        self.assertEqual(spliced[0][1][2], prefix + snb_suffix)

        self.assertEqual(find_compatible_packets(donors, b"wrong" + anchor), [])

    def test_update_soundhashtable_hashes_preserves_other_rows(self):
        from herramientas.music_porter import update_soundhashtable_hashes
        body = (
            'ID;PSCALC3\r\n'
            'C;X1;Y1;K"Filename"\r\n'
            'C;X2;Y1;K"MD5"\r\n'
            'C;X1;Y2;K"bkg995.snb"\r\n'
            'C;X2;Y2;K"oldhash"\r\n'
            'C;X1;Y3;K"bkg1000.snb"\r\n'
            'C;X2;Y3;K"keephash"\r\n'
        )
        updated = update_soundhashtable_hashes(body, {"bkg995.snb": "newhash"})
        self.assertIn('C;X2;Y2;K"newhash"\r\n', updated)
        self.assertIn('C;X2;Y3;K"keephash"\r\n', updated)


    def test_find_compatible_packets_anchor_repeated_earlier(self):
        from herramientas.music_porter import find_compatible_packets
        anchor = bytes(range(64))
        donor_setup = b"P" * 50 + anchor + b"Q" * 50 + anchor + b"XYZ" + b"T" * 120
        snb_suffix = anchor + b"ABC" + b"T" * 120
        [(_, packets, method)] = find_compatible_packets([(Path("d.ogg"), [b"id", b"com", donor_setup])], snb_suffix)
        self.assertEqual((method, packets[2]), ("spliced_setup_codebook", donor_setup[:-len(snb_suffix)] + snb_suffix))


class MusicPorterRepairTests(unittest.TestCase):
    """Reparar canciones en el overlay sin el juego: tablas en texto plano y sin cifrado."""

    HEADER = ("ID", "Title", "Artist", "Difficulty", "BPM", "FileName", "SoundSourceSN")

    def setUp(self):
        from herramientas import music_porter as mp
        self.mp = mp
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.overlay = self.root / "overlay"
        (self.overlay / "PARAM").mkdir(parents=True)
        (self.overlay / "Sound" / "BKG").mkdir(parents=True)
        for target, fake in (("decode_spak_table", lambda path, exe: (b"", path.read_text(encoding="utf-8"), "utf-8")),
                             ("encode_spak_table", lambda prefix, text, exe, encoding="utf-8": text.encode(encoding)),
                             ("encrypt_ogg_to_snb", lambda ogg, exe: (b"SNB" + ogg, "aa", "bb"))):
            patcher = patch.object(mp, target, fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def sylk(self, rows):
        lines = ["ID;PWXL;N;E"]
        for y, row in enumerate(rows, 1):
            for x, value in enumerate(row, 1):
                cell = f"K{value}" if (y > 1 and x in self.mp.NUMERIC_MUSIC_COLS) else f'K"{value}"'
                lines.append(f"C;Y{y};X{x};{cell}")
        return "\r\n".join(lines) + "\r\nE\r\n"

    def install(self, rows, hashes, catalog=None, files=()):
        (self.overlay / "PARAM" / "musictable.slk.spak").write_text(self.sylk([self.HEADER, *rows]), encoding="utf-8")
        (self.overlay / "PARAM" / "soundhashtable.slk.spak").write_text(
            self.sylk([("Filename", "MD5"), *hashes.items()]), encoding="utf-8")
        for name in files:
            (self.overlay / "Sound" / "BKG" / name).write_bytes(b"original")
        self.ctx = {"overlay": self.overlay, "target_exe": self.root / "x.exe", "catalog": {"entries": dict(catalog or {})},
                    "settings": {}, "server_root": self.root, "songs_path": self.root / "songs.json",
                    "catalog_path": self.root / "catalog.json", "settings_path": self.root / "settings.json"}
        self.ctx["songs_path"].write_text("[]", encoding="utf-8")

    def item(self, *row):
        header = {i: name for i, name in enumerate(self.HEADER, 1)}
        return header, {i: str(v) for i, v in enumerate(row, 1)}, b"OggS" + bytes(2000)

    def musictable(self):
        return (self.overlay / "PARAM" / "musictable.slk.spak").read_text(encoding="utf-8")

    def test_repairs_missing_catalog_entry_and_songs_json(self):
        self.install([(100, "Tema", "Autor", 1, 120, "a01", 100)], {"a01.snb": "h"}, files=["a01.snb"])
        before = self.musictable()
        [result] = self.mp._apply_ogg_songs_to_overlay(self.ctx, [self.item(100, "Tema", "Autor", 1, 120, "a01", 100)])
        self.assertEqual((result["status"], result["id"]), ("repaired", 100))
        self.assertIn("0:100", self.ctx["catalog"]["entries"])
        self.assertEqual(self.musictable(), before)
        songs = json.loads(self.ctx["songs_path"].read_text(encoding="utf-8"))
        self.assertEqual([s["ID"] for s in songs], [100])

    def test_same_title_and_id_from_other_artist_is_a_new_song(self):
        self.install([(100, "Tema", "Autor", 1, 120, "a01", 100)], {"a01.snb": "h"},
                     catalog={"0:100": {"filename": "a01.snb", "header_hex": "", "key_hex": ""}}, files=["a01.snb"])
        [result] = self.mp._apply_ogg_songs_to_overlay(self.ctx, [self.item(100, "Tema", "Otro", 1, 120, "b01", 100)])
        self.assertEqual(result["status"], "imported")
        self.assertNotEqual(result["id"], 100)
        self.assertEqual((self.overlay / "Sound" / "BKG" / "a01.snb").read_bytes(), b"original")

    def test_does_not_repair_audio_shared_with_another_song(self):
        self.install([(100, "Tema", "Autor", 1, 120, "s01", 100), (101, "Otro", "Gente", 1, 120, "s01", 100)],
                     {"s01.snb": "h"}, files=["s01.snb"])
        [result] = self.mp._apply_ogg_songs_to_overlay(self.ctx, [self.item(100, "Tema", "Autor", 1, 120, "s01", 100)])
        self.assertEqual(result["status"], "shared_audio")
        self.assertEqual((self.overlay / "Sound" / "BKG" / "s01.snb").read_bytes(), b"original")
        self.assertEqual(self.ctx["catalog"]["entries"], {})


class BotBalanceTests(unittest.TestCase):
    """Equilibrio con bots en Capturar WOW (23) y Torneo de batalla (27)."""

    def session(self, mode, directory):
        import json
        from unittest import mock
        from servidor.juego import bots, room_runtime
        songs = Path(directory) / "songs.json"
        songs.write_text(json.dumps([{"ID": 1, "BPM": 120, "Second": 120, "StartDelayTime": 0}]), encoding="utf-8")
        profiles = [{"name": f"B{i}", "level": 1, "accuracy": 100, "appearance": [0] * 5, "form": "Form_00_Female"} for i in range(2)]
        with mock.patch.object(bots, "validate_settings", lambda settings: {"count": 2, "profiles": profiles}):
            session = room_runtime.RoomSession(mock.Mock(entries={"0:1": {}}), mode=mode, songs_path=songs, bot_count=2)
        session.song_id = 1
        session.start()
        session.bot_clock = 0.0
        return session

    def test_wow_fighter_one_star_per_rival_wow(self):
        import struct
        with tempfile.TemporaryDirectory() as d:
            s = self.session(23, d)
            s.tick_bots(now=2.1)                     # un compas: los dos bots sacan WOW
            note = struct.pack("<HBIHBHHBfB", 23, 1, 10, 0, 0, 0xFFFF, 0, 3, 0.5, 0)
            for _ in range(10):
                s.handle(186, note, slot=0)
            # Cada WOW cobra como mucho una estrella a cada rival: 2 bots -> 2 estrellas, no una por nota.
            self.assertEqual(s.mode_state["stars"][0], 98)
            self.assertEqual((s.mode_state["stars"][1], s.mode_state["stars"][2]), (101, 101))

    def test_tournament_bot_notes_play_against_rival(self):
        import struct
        with tempfile.TemporaryDirectory() as d:
            s = self.session(27, d)
            packets = s.tick_bots(now=20.0)
            judges = {struct.unpack_from("<HBIBIBB", b)[5] for p, b in packets if p == 187}
            self.assertGreater(s.mode_state["npc"], 0)
            self.assertGreater(len(judges), 1)

    def test_tournament_balance_clamp_is_not_stored(self):
        import struct
        with tempfile.TemporaryDirectory() as d:
            s = self.session(27, d)
            s.mode_state.update(balance=30, npc=0)
            s.scores[0] = 5000
            body = s.tournament_packet(0, 5000, bytes(9), 2)
            self.assertEqual(struct.unpack_from("<HBIB", body)[3], 51)   # se envia del lado de quien va ganando
            self.assertEqual(s.mode_state["balance"], 30)                # pero la barra guardada no salta


if __name__ == "__main__": unittest.main()
