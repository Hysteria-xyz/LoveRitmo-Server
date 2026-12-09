import argparse
import asyncio
import json
import os
import secrets
import struct
import time
import traceback
from datetime import datetime
from pathlib import Path

from characters import CharacterStore
from avatar_inventory import event_inventory, clothing_inventory, character_info, purchased_inventory
from tutorials import CS_REQ_TUTORIAL, SC_SEND_TUTORIAL, TutorialStore
from musicdata import MusicCatalog
from bkg_http import BkgHttpServer
from protocol import CS_REQ_CODYUPDATE, decode_cody_update, TUTORIAL_CLEARED_IDS, encode_tutorial_list, CS_BKG_SERVERLIST, CS_ENTER_LOBBY, SC_BKG_SERVERLIST, encode_bkg_serverlist, CS_REQ_HOTTIME, CS_REQ_MUSIC_HOT, CS_SEND_GOLDENTIME, CS_SEND_ITEMONOFF, SC_ANS_HOTTIME, SC_ANS_MUSIC_HOT, SC_SEND_GOLDENTIME, SC_SEND_ITEMONOFF, encode_goldentime_empty, encode_hottime_ignored, encode_itemonoff_empty, encode_music_hot_empty, parse_channel_layout, CS_INTERIMKEY, CS_MSN_BLOCKED_LIST, CS_REQ_CODYLOAD, CS_REQ_KEY, CS_REQ_MUSICDATA, CS_REQ_PUZZLE, CS_REQ_SVRLIST, CS_REQUEST_GUILDINFO, CS_SEND_NEWCOUPLE, MUSICDATA_KIND_MAX, SC_INTERIMKEY, SC_LOGIN, SC_MSN_BLOCKED_LIST, SC_RESULT_GUILDINFO, SC_SEND_CODYLOAD, SC_SEND_KEY, SC_SEND_MUSICDATA, SC_SEND_NEWCOUPLE, SC_SEND_PUZZLE, SC_SEND_SVRLIST, ServerEntry, decode_musicdata_request, default_channels, encode_channel_info_body, encode_cody_body, encode_guild_info_none, encode_musicdata_body, encode_server_list_body
from protocol import CS_GENERIC_GUILD, GENERIC_GUILD_NEWFAM_INFO, SC_GENERIC_GUILD, encode_newfam_info_none
from protocol import CS_MSN_CHARINFO, CS_REQ_ACCESSGAGE, SC_ANS_ACCESSGAGE, SC_MSN_CHARINFO, decode_msn_charinfo_request, encode_accessgage, encode_msn_charinfo_not_found
from protocol import CS_CREATE_ROOM, CS_REQ_LOGINEVENT, CS_REQ_STAMP, SC_ANS_LOGINEVENT, SC_ANS_STAMP, SC_CREATE_ROOM, STAMP_SELECTOR_ATTEND, decode_create_room_request, encode_create_room_result, encode_loginevent_none, encode_stamp_attend_unavailable
from protocol import ROOM_LOGGED_BODY_IDS, SC_BROADCAST_JOIN_ROOM, SC_BROADCAST_ROOMMASTER, SC_SEND_ROOMINFO, encode_room_info, encode_room_master, encode_room_player
from transport import Codec, read_packet
from room_runtime import RoomSession, encode_chat
from bots import load_settings as load_bots
from match_results import MatchResults
from lobby_replies import lobby_reply
from protocol import CS_CHANGE_EQUIPCOMPOSITION, EQUIP_COMPOSITION_SIZE, SC_CHANGE_EQUIPCOMPOSITION, encode_equip_composition_result
from avatar_inventory import change_composition, body_starter_items, inventory_record
import shop


BUILD = "2026-10-28-inventory-body-starters"


def diagnostic_body(identifier, body, in_room=False):
    # Nunca registrar credenciales, intercambio de claves ni clave de sala.
    if identifier in {CS_REQ_KEY, CS_INTERIMKEY, SC_INTERIMKEY, SC_SEND_KEY, 1, 2, 5, 6, 0x259, 0x25b, CS_CREATE_ROOM, 38, SC_SEND_ROOMINFO}:
        return {"body_redacted": True}
    # LOVERITMO_LOG_BODIES=1 (lo activa Consola_en_vivo.bat) registra tambien el resto de cuerpos.
    if in_room or os.environ.get("LOVERITMO_LOG_BODIES") == "1" or identifier in ROOM_LOGGED_BODY_IDS or identifier in {CS_REQ_MUSICDATA, SC_SEND_MUSICDATA,104,105,109,110,183,184,2009,2010,1500}:
        return {"body_hex": body[:4096].hex(), "body_truncated": len(body) > 4096}
    return {}


def load_registry(path):
    registry = json.loads(path.read_text(encoding="utf-8"))
    records = {entry["id"]: entry for entry in registry["packets"]}
    modes = {}
    for identifier, entry in records.items():
        if entry["transform_selector"] is not None:
            modes[identifier] = entry["transform_selector"] & 0xffffffff
    return records, modes


class LabServer:
    def __init__(self, registry, game_port=16102, log=None, database=":memory:", layout=None, bkg_hosts=(), tutorial_ids=(), music_catalog=None, room_stage="info", room_theme=None, tutorial_replay=False):
        self.records, self.modes = load_registry(registry)
        self.game_port = game_port
        self.log = log
        self.characters = CharacterStore(database)
        try:
            self.item_prices = shop.load_prices()
        except (OSError, ValueError):
            self.item_prices = {}
        self.tutorials = TutorialStore(database)
        self.results = MatchResults(self.characters.connection)
        self.layout = layout
        self.bkg_hosts = tuple(bkg_hosts)
        self.tutorial_ids = tuple(tutorial_ids)
        self.tutorial_replay = tutorial_replay
        self.music_catalog = music_catalog
        if room_stage not in ("info", "full"):
            raise ValueError("room_stage must be 'info' or 'full'")
        self.room_stage = room_stage
        self.room_theme = room_theme

    def event(self, event, **fields):
        record = {"time": time.time(), "event": event, **fields}
        line = json.dumps(record)
        print(line, flush=True)
        if self.log:
            with self.log.open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")

    async def announce_room(self, send, room, room_id):
        """Informacion de la sala tras SC_CREATE_ROOM (receptores 0x005453f0, 0x005438b5, 0x005356f1)."""
        # El uint32 de este campo es la clave de WaitingRoomThemeTable (0xd5c730), no un id de cancion
        # ni de musica de lobby; room_theme permite probar un id real de esa tabla.
        music_id = self.room_theme if self.room_theme is not None else 0
        await send(SC_SEND_ROOMINFO, encode_room_info(1, room.name[:19], room.mode, room.password, music_id))
        self.event("room_state", room_id=room_id, theme_id=music_id, stage=self.room_stage)
        creation = self.characters.get()
        if self.room_stage == "full" and creation is not None:
            name = creation[:20].split(b"\0", 1)[0][:19]
            appearance = self.characters.current_appearance()
            await send(SC_BROADCAST_JOIN_ROOM, encode_room_player(1, name, appearance, level=self.characters.level(), experience=self.characters.profile()["experience"]))
            await send(SC_BROADCAST_ROOMMASTER, encode_room_master(0, 0, 1))

    async def handle(self, reader, writer):
        peer = writer.get_extra_info("peername")
        if not peer or peer[0] != "127.0.0.1":
            writer.close()
            return
        codec = Codec(self.modes)
        private = secrets.randbelow(2147483644) + 2
        prime, generator = 2147483647, 5
        exchange_sent = False
        logged_in = False
        in_room = False
        last_received = None
        last_sent = None
        room_session = None
        bot_task = None
        connection_id = secrets.token_hex(6)

        def event(kind, **fields):
            self.event(kind, connection_id=connection_id, peer_port=peer[1], **fields)

        event("connection", server_port=writer.get_extra_info("sockname")[1])

        async def send(identifier, body):
            nonlocal last_sent
            writer.write(codec.encode(identifier, body))
            await writer.drain()
            last_sent = identifier
            extra = diagnostic_body(identifier, body, in_room)
            event("sent", identifier=identifier, name=self.records.get(identifier, {}).get("name"), payload_bytes=len(body), **extra)

        async def run_bots():
            try:
                while not writer.is_closing():
                    await asyncio.sleep(0.05)
                    session = room_session
                    if session is not None:
                        match_id = session.match_id
                        for response, payload in session.tick_bots():
                            if session is not room_session or not session.started or session.match_id != match_id:
                                break
                            await send(response, payload)
            except (ConnectionError, asyncio.CancelledError):
                pass
            except Exception as error:
                event("bots_error", detail=str(error), traceback=traceback.format_exc())

        bot_task = asyncio.create_task(run_bots())
        try:
            while True:
                identifier, body = await asyncio.wait_for(read_packet(reader, codec), 120)
                last_received = identifier
                if identifier == CS_CREATE_ROOM:
                    in_room = True
                event("received", identifier=identifier, name=self.records.get(identifier, {}).get("name"), payload_bytes=len(body), **diagnostic_body(identifier, body, in_room))
                if identifier == CS_REQ_KEY:
                    if exchange_sent or codec.transmit is not None:
                        raise ValueError("Repeated key exchange")
                    exchange_sent = True
                    await send(SC_INTERIMKEY, struct.pack("<QQQ", generator, prime, pow(generator, private, prime)))
                elif identifier == CS_INTERIMKEY:
                    if not exchange_sent or len(body) != 24 or codec.transmit is not None:
                        raise ValueError("Invalid exchange state or payload")
                    public = struct.unpack_from("<Q", body)[0]
                    if not 1 < public < prime:
                        raise ValueError("Invalid client public value")
                    codec.seed(pow(public, private, prime).to_bytes(8, "little"))
                    await send(SC_SEND_KEY, b"\x01")
                elif identifier in (1, 0x259, 0x25b):
                    if codec.transmit is None:
                        raise ValueError("Login before key exchange")
                    logged_in = True
                    response = b"\x01" + struct.pack("<I", 1) + b"\0" * 16 + struct.pack("<I", int(time.time())) + b"\0" * 16
                    await send(SC_LOGIN, response)
                elif identifier == CS_REQ_SVRLIST and logged_in:
                    await send(SC_SEND_SVRLIST, encode_server_list_body(default_channels(self.game_port, layout=self.layout)))
                    await send(SC_SEND_SVRLIST, encode_server_list_body([]))
                elif identifier == CS_BKG_SERVERLIST and logged_in:
                    await send(SC_BKG_SERVERLIST, encode_bkg_serverlist(self.bkg_hosts))
                elif identifier == CS_ENTER_LOBBY and logged_in and not body:
                    # El emisor (0x5d2584) manda 122 y completa su paso sin esperar respuesta.
                    self.event("handled_no_reply", identifier=identifier, name=self.records.get(identifier, {}).get("name"))
                elif identifier == 177 and logged_in and not body:
                    # 0x005e0895 consumes SC_SEND_CHANNELOUT without reading a body.
                    await send(178, b"")
                elif identifier == 0x81 and logged_in:
                    await send(0x82, encode_channel_info_body((entry.identifier, 0) for entry in default_channels(self.game_port, layout=self.layout)))
                elif identifier == 5 and codec.transmit is not None:
                    logged_in = True
                    await send(6, b"\x01\x00\x00")
                elif identifier == 8 and logged_in:
                    if self.characters.get() is None:
                        await send(9, b"\x00")
                    else:
                        await send(9, b"\x01")
                        detail = bytearray(self.characters.detail(tutorial_skip=bool(self.tutorial_ids)))
                        if self.tutorial_replay:
                            struct.pack_into("<I", detail, 61, 0)
                        await send(10, bytes(detail))
                elif identifier == 11 and logged_in:
                    try:
                        self.characters.create(body)
                    except ValueError as error:
                        await send(12, struct.pack("<IB", 1, 4))
                        self.event("character_rejected", detail=str(error))
                    else:
                        await send(12, struct.pack("<IB", 1, 1))
                        self.event("character_saved", account=1)
                elif identifier == 13 and logged_in and self.characters.get() is not None:
                    await send(14, self.characters.equipment())
                elif identifier == 15 and logged_in:
                    current = datetime.now()
                    await send(16, struct.pack("<HBBBBB", current.year, current.month, current.day, current.hour, current.minute, current.second))
                    await send(0x18, event_inventory(self.characters))
                    await send(0x11, clothing_inventory(self.characters))
                    for packet in (0x12,0x13,0x14,0x15,0x16,0x17,0xbc,0x5e2,0x7f1):
                        kind={0x12:7,0xbc:9}.get(packet)
                        for payload in purchased_inventory(self.characters,kind) if kind else [b'\0']:
                            await send(packet,payload)
                elif identifier == 500 and logged_in:
                    await send(502, b"\0" * 11)
                elif identifier == 100 and logged_in:
                    await send(101, b"")
                elif identifier == 142 and logged_in:
                    completed = [] if self.tutorial_replay else sorted(set(self.tutorial_ids) | set(self.tutorials.ids()))
                    await send(143, encode_tutorial_list(completed))
                elif identifier == CS_REQ_TUTORIAL and logged_in:
                    await send(SC_SEND_TUTORIAL, self.tutorials.complete(body))
                elif identifier == 288 and logged_in and len(body) == 5 and body[0] == 1:
                    await send(289, body + b"\0")
                elif identifier == 253 and logged_in and body == b"\1\0":
                    await send(254, struct.pack("<HII", 1, 0, 0))
                elif identifier == 245 and logged_in:
                    await send(246, b"\0")
                elif identifier == 274 and logged_in and body == b"\1":
                    await send(275, b"\1" + b"\0" * 38)
                elif identifier == CS_REQ_STAMP and logged_in and len(body) == 2 and body[0] == STAMP_SELECTOR_ATTEND:
                    # El segundo byte de esta solicitud no esta definido por el emisor (0x005f5e80).
                    await send(SC_ANS_STAMP, encode_stamp_attend_unavailable())
                elif identifier == CS_REQ_LOGINEVENT and logged_in and not body:
                    await send(SC_ANS_LOGINEVENT, encode_loginevent_none())
                elif identifier == CS_CREATE_ROOM and logged_in and body and len(body) == body[0] + 15:
                    room = decode_create_room_request(body)
                    creation = self.characters.get()
                    try:
                        bot_settings = load_bots(Path(__file__).resolve().parent)
                    except (OSError, ValueError, TypeError) as error:
                        event("bots_config_rejected", detail=str(error))
                        bot_settings = {"count": 0}
                    room_session = RoomSession(self.music_catalog, room.mode, character_name=creation[:20] if creation else b"Jugador", level=self.characters.level(), results=self.results, experience=max(1, self.characters.profile()["experience"]), room_name=room.name, password=room.password, theme_id=self.room_theme if self.room_theme is not None else 0, bot_count=bot_settings["count"] if self.room_stage == "full" else 0, bot_profiles=bot_settings.get("profiles"))
                    self.event("create_room", name=room.name.decode("latin-1"), mode=room.mode, option=room.option, has_password=any(room.password), music_id=room.music_id)
                    await send(SC_CREATE_ROOM, encode_create_room_result(1))
                    await self.announce_room(send, room, 1)
                    if self.room_stage == "full" and creation is not None:
                        for response, payload in room_session.bot_join_packets(self.characters.current_appearance()):
                            await send(response, payload)
                        if room_session.mode in (2, 7, 8):
                            for response, payload in room_session.assign_teams():
                                await send(response, payload)
                        event("bots_joined", count=room_session.bot_count, behavior="independent", names=[p["name"] for p in room_session.bots.values()])
                    if self.room_stage == "full" and room_session.info() is not None:
                        # El receptor desplaza cancion actual a anterior. Dos sincronizaciones
                        # inicializan ambas y evitan la consulta de MusicTable[-1] en 0x54d954.
                        await send(69, room_session.info())
                        await send(69, room_session.info())
                        event("room_music_initialized", music_id=room_session.song_id)
                elif room_session is not None and logged_in and (identifier in (186, 111, 134, 179, 38, 68, 42, 70, 45, 49, 201, 159, 40, 89, 47, 72, 74, 80, 84, 56, 36) or (identifier == 749 and len(body) == 3 and body[0] == 2) or (identifier == 292 and len(body) == 5 and body[0] == 1)):
                    try:
                        replies = room_session.handle(identifier, body)
                    except ValueError as error:
                        event("room_request_rejected", identifier=identifier, detail=str(error))
                        replies = [(39, room_session.room_info())] if identifier == 38 else ([(69, room_session.info())] if identifier == 68 and room_session.info() is not None else [])
                    if replies is None:
                        event("room_request_rejected", identifier=identifier, detail="Longitud o estado no admitidos")
                    else:
                        for response, payload in replies:
                            await send(response, payload)
                        event("room_request_handled", identifier=identifier, music_id=room_session.song_id, started=room_session.started, score=room_session.score)
                elif identifier == 30 and logged_in and not body:
                    # Receptor 0x0053cd59: resultado 1 limpia el estado de sala del cliente.
                    await send(31, b"\x01")
                    room_session = None
                    in_room = False
                    event("room_left")
                elif identifier == 47 and logged_in:
                    try:
                        creation = self.characters.get()
                        await send(48, encode_chat(body, creation[:20] if creation else b"Jugador"))
                    except ValueError as error:
                        event("chat_rejected", detail=str(error))
                elif identifier == 278 and logged_in:
                    await send(277, b"\0" * 29)
                elif identifier == 231 and logged_in:
                    await send(232, b"\0" * 9)
                elif identifier == 283 and logged_in and body == b"\1":
                    await send(284, b"\1\0\0")
                elif identifier == 294 and logged_in and body in (b"\0", b"\1"):
                    await send(295, body + b"\0\0")
                elif identifier == 182 and logged_in:
                    await send(136, self.characters.economic())
                elif identifier == CS_CHANGE_EQUIPCOMPOSITION and logged_in:
                    # Guardar conjunto: el cliente espera 110 con un byte (1 = aplicado).
                    saved, detail = change_composition(self.characters, body)
                    event("equip_composition", ok=saved, **detail)
                    await send(SC_CHANGE_EQUIPCOMPOSITION, encode_equip_composition_result(saved))
                elif identifier == CS_REQ_CODYLOAD and logged_in:
                    await send(SC_SEND_CODYLOAD, encode_cody_body(self.characters.cody()))
                elif identifier == CS_REQ_CODYUPDATE and logged_in:
                    # El registro no define respuesta para 228: se guarda y no se contesta.
                    try:
                        self.characters.set_cody(decode_cody_update(body))
                        event("cody_saved", bytes=len(self.characters.cody()))
                    except ValueError as error:
                        event("cody_rejected", detail=str(error))
                elif identifier == CS_MSN_BLOCKED_LIST and logged_in:
                    await send(SC_MSN_BLOCKED_LIST, b"\x00")
                elif identifier == CS_SEND_NEWCOUPLE and logged_in and len(body) == 21 and body[0] == 5:
                    await send(SC_SEND_NEWCOUPLE, b"\x05\x00")
                elif identifier == CS_REQ_PUZZLE and logged_in and body == b"\x01":
                    await send(SC_SEND_PUZZLE, b"\x01\x00")
                elif identifier == CS_REQUEST_GUILDINFO and logged_in and not body:
                    await send(SC_RESULT_GUILDINFO, encode_guild_info_none())
                elif identifier == CS_MSN_CHARINFO and logged_in and len(body) == 21:
                    # El cliente consulta su propio personaje tras CS_REQUEST_GUILDINFO y no sigue
                    # cargando hasta recibir 554 (receptor 0x005e0e12). Ruta de fallo: completa el paso.
                    _, requested_name = decode_msn_charinfo_request(body)
                    self.event("msn_charinfo", name=requested_name.split(b"\0", 1)[0].decode("latin-1"))
                    await send(SC_MSN_CHARINFO, character_info(self.characters, requested_name))
                elif identifier == CS_GENERIC_GUILD and logged_in and len(body) == 21 and body[0] == GENERIC_GUILD_NEWFAM_INFO:
                    # NetComponent_RequestNewFamInfo: el cliente espera 471 para seguir cargando.
                    await send(SC_GENERIC_GUILD, encode_newfam_info_none(body))
                elif identifier == CS_REQ_ACCESSGAGE and logged_in and len(body) == 5:
                    await send(SC_ANS_ACCESSGAGE, encode_accessgage(body))
                elif identifier == CS_REQ_MUSICDATA and logged_in and len(body) == 8 and decode_musicdata_request(body)[0] <= MUSICDATA_KIND_MAX:
                    kind, music_id = decode_musicdata_request(body)
                    self.event("musicdata_request", kind=kind, music_id=music_id)
                    metadata = self.music_catalog.get(kind, music_id) if self.music_catalog else (b"", b"")
                    if metadata is None:
                        self.event("musicdata_unavailable", kind=kind, music_id=music_id)
                    else:
                        await send(SC_SEND_MUSICDATA, encode_musicdata_body(kind, music_id, *metadata))
                elif identifier == CS_SEND_GOLDENTIME and logged_in and body == b"\x01":
                    await send(SC_SEND_GOLDENTIME, encode_goldentime_empty())
                elif identifier == CS_SEND_ITEMONOFF and logged_in and body == b"\x01":
                    await send(SC_SEND_ITEMONOFF, encode_itemonoff_empty())
                elif identifier == CS_REQ_MUSIC_HOT and logged_in and not body:
                    await send(SC_ANS_MUSIC_HOT, encode_music_hot_empty())
                elif identifier == CS_REQ_HOTTIME and logged_in and body == b"\x01":
                    await send(SC_ANS_HOTTIME, encode_hottime_ignored())
                elif identifier in (91, 94) and logged_in:
                    await send(95, b"")
                elif identifier == 92 and logged_in:
                    await send(93, b"")
                elif identifier == 0x385:
                    await send(0x386, b"")
                elif identifier == 0x387:
                    break
                elif identifier == shop.CS_ITEM_BUY and logged_in:
                    starter_uids = {uid for uid, _ in body_starter_items(self.characters)}
                    reply, detail = shop.buy(self.characters, self.item_prices, body)
                    event("item_buy", **detail)
                    if self.log:
                        shop.append_log(self.log.parent / "compras.log", detail)
                    if detail.get('result') == 'comprado' and detail.get('item_type') == 8:
                        # El nuevo cuerpo no puede llegar al inventario sin ropa para su preview.
                        starters = [inventory_record(uid, sn) for uid, sn in body_starter_items(self.characters) if uid not in starter_uids]
                        if starters:
                            await send(17, bytes((len(starters),)) + b''.join(starters))
                            event('body_starter_clothing_sent', count=len(starters), avatar_class=detail.get('avatar_class'))
                    await send(shop.SC_ITEM_BUY, reply)
                elif logged_in and lobby_reply(identifier, body) is not None:
                    await send(*lobby_reply(identifier, body))
                else:
                    extra = diagnostic_body(identifier, body, True)
                    event("unimplemented", identifier=identifier, name=self.records.get(identifier, {}).get("name"), payload_bytes=len(body), **extra, subcommand=body[0] if identifier == 294 and body else None)
        except (asyncio.IncompleteReadError, ConnectionError) as error:
            event("disconnected", reason=type(error).__name__, last_received=last_received, last_sent=last_sent, in_room=in_room)
        except (ValueError, KeyError, TimeoutError) as error:
            event("protocol_error", detail=str(error), traceback=traceback.format_exc(), last_received=last_received, last_sent=last_sent)
        except Exception as error:
            event("server_error", detail=str(error), traceback=traceback.format_exc(), last_received=last_received, last_sent=last_sent)
        finally:
            if bot_task is not None:
                bot_task.cancel()
                await bot_task
            event("connection_closed", last_received=last_received, last_sent=last_sent, in_room=in_room)
            writer.close()
            try:
                await writer.wait_closed()
            except ConnectionError:
                pass


async def run(args):
    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
    args.database.parent.mkdir(parents=True, exist_ok=True)
    music_catalog = MusicCatalog(args.music_catalog)
    if music_catalog.media_root:
        catalog_media = Path(music_catalog.media_root).resolve()
        if args.media_root and args.media_root.resolve() != catalog_media:
            raise ValueError("El catalogo de musica y MediaPath pertenecen a copias distintas del cliente")
        args.media_root = catalog_media
    bkg_hosts = ()
    if args.media_root:
        bkg_hosts = (f"127.0.0.1:{args.bkg_port}",)
    implementation = LabServer(args.registry, args.game_port, args.log, args.database, args.layout, bkg_hosts, TUTORIAL_CLEARED_IDS if args.tutorials == "skip" else (), music_catalog, room_stage=args.room_stage, room_theme=args.room_theme, tutorial_replay=args.tutorials == "replay")
    servers = []
    try:
        if args.media_root:
            bkg = BkgHttpServer(args.media_root, implementation.event)
            http_server = await asyncio.start_server(bkg.handle, "127.0.0.1", args.bkg_port)
            servers.append(http_server)
            implementation.event("listening", address="127.0.0.1", port=args.bkg_port, scope="bkg-http", directory=str(bkg.directory), exists=bkg.directory.is_dir())
        for port in dict.fromkeys((args.port, args.game_port)):
            server = await asyncio.start_server(implementation.handle, "127.0.0.1", port)
            servers.append(server)
            implementation.event("listening", address="127.0.0.1", port=port, scope="prototype-character-bootstrap", build=BUILD, log_bodies=os.environ.get("LOVERITMO_LOG_BODIES") == "1")
        await asyncio.gather(*(server.serve_forever() for server in servers))
    finally:
        for server in servers:
            server.close()
            await server.wait_closed()
        implementation.characters.close()
        implementation.tutorials.close()
        implementation.results.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=16101)
    parser.add_argument("--game-port", type=int, default=16102)
    parser.add_argument("--registry", type=Path, default=Path(__file__).parent / "packet_contracts.json")
    parser.add_argument("--log", type=Path)
    parser.add_argument("--database", type=Path, default=Path(__file__).parent / "data" / "characters.sqlite")
    parser.add_argument("--music-catalog", type=Path, default=Path(__file__).parent / "data" / "music-catalog.json", help="Claves y cabeceras binarias de los recursos de musica del laboratorio")
    parser.add_argument("--media-root", type=Path, default=os.environ.get("LOVERITMO_MEDIA_ROOT") or None, help="MediaPath del cliente original; activa el servidor HTTP de musica (/BKG/<archivo>.snb)")
    parser.add_argument("--tutorials", choices=("skip", "pending", "replay"), default="skip", help="skip: manda los tutoriales como completados; pending: lista vacia (el cliente arranca la mision de tutorial)")
    parser.add_argument("--bkg-port", type=int, default=16180)
    parser.add_argument("--layout", type=parse_channel_layout, default=os.environ.get("LOVERITMO_LAYOUT") or None, help="categoria:cantidad separadas por coma (ej. 1:1,2:2) o 'all' para probar las categorias 1..20")
    parser.add_argument("--room-stage", choices=("info", "full"), default=os.environ.get("LOVERITMO_ROOM_STAGE") or "full", help="full: sala con jugador, duenio y configuracion musical; info: solo informacion basica para diagnostico")
    parser.add_argument("--room-theme", type=int, default=int(os.environ["LOVERITMO_ROOM_THEME"]) if os.environ.get("LOVERITMO_ROOM_THEME", "").isdigit() else None, help="Identificador (WaitingRoomThemeTable) que se envia en SC_SEND_ROOMINFO; consulta los validos con dump_room_themes.py")
    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
