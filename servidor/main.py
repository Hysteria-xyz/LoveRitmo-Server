if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))
import argparse
import asyncio
import json
import os
import secrets
import sqlite3
import struct
import time
import traceback
from datetime import datetime
from pathlib import Path

from servidor.juego.characters import CharacterStore
from servidor.juego.avatar_inventory import event_inventory, clothing_inventory, character_info, purchased_inventory, creation_problem
from servidor.juego.tutorials import CS_REQ_TUTORIAL, SC_SEND_TUTORIAL, TutorialStore
from servidor.juego.musicdata import MusicCatalog
from servidor.login.bkg_http import BkgHttpServer
from servidor.comun.protocol import CS_REQ_CODYUPDATE, decode_cody_update, TUTORIAL_CLEARED_IDS, encode_tutorial_list, CS_BKG_SERVERLIST, CS_ENTER_LOBBY, SC_BKG_SERVERLIST, encode_bkg_serverlist, CS_REQ_HOTTIME, CS_REQ_MUSIC_HOT, CS_SEND_GOLDENTIME, CS_SEND_ITEMONOFF, SC_ANS_HOTTIME, SC_ANS_MUSIC_HOT, SC_SEND_GOLDENTIME, SC_SEND_ITEMONOFF, encode_goldentime_empty, encode_hottime_ignored, encode_itemonoff_empty, encode_music_hot_empty, parse_channel_layout, CS_INTERIMKEY, CS_MSN_BLOCKED_LIST, CS_REQ_CODYLOAD, CS_REQ_KEY, CS_REQ_MUSICDATA, CS_REQ_PUZZLE, CS_REQ_SVRLIST, CS_REQUEST_GUILDINFO, CS_SEND_NEWCOUPLE, MUSICDATA_KIND_MAX, SC_INTERIMKEY, SC_LOGIN, SC_MSN_BLOCKED_LIST, SC_RESULT_GUILDINFO, SC_SEND_CODYLOAD, SC_SEND_KEY, SC_SEND_MUSICDATA, SC_SEND_NEWCOUPLE, SC_SEND_PUZZLE, SC_SEND_SVRLIST, ServerEntry, decode_musicdata_request, default_channels, encode_channel_info_body, encode_cody_body, encode_guild_info_none, encode_musicdata_body, encode_server_list_body
from servidor.comun.protocol import CS_GENERIC_GUILD, GENERIC_GUILD_NEWFAM_INFO, SC_GENERIC_GUILD, encode_newfam_info_none
from servidor.comun.protocol import CS_MSN_CHARINFO, CS_REQ_ACCESSGAGE, SC_ANS_ACCESSGAGE, SC_MSN_CHARINFO, decode_msn_charinfo_request, encode_accessgage, encode_msn_charinfo_not_found
from servidor.comun.protocol import encode_login_failure
from servidor.comun.protocol import CS_CREATE_ROOM, CS_REQ_LOGINEVENT, SC_ANS_LOGINEVENT, SC_CREATE_ROOM, decode_create_room_request, encode_create_room_result, encode_loginevent_none
from servidor.comun.protocol import ROOM_LOGGED_BODY_IDS, SC_BROADCAST_JOIN_ROOM, SC_BROADCAST_ROOMMASTER, SC_SEND_ROOMINFO, encode_room_info, encode_room_master, encode_room_player
from servidor.comun.transport import Codec, read_packet
from servidor.juego.room_runtime import PAIR_MODES, TEAM_MODES, RoomSession, encode_chat
from servidor.juego.bots import load_settings as load_bots
from servidor.juego.match_results import MatchResults
from servidor.juego.lobby_replies import is_notice, lobby_reply
from servidor.juego import attendance
from servidor.juego import manito
from servidor.juego import fam_quickmatch
from servidor.juego.manito import ManitoStore
from servidor.juego import messenger
from servidor.juego.messenger import MessengerStore
from servidor.juego import couple
from servidor.juego import garden
from servidor.juego import mail
from servidor.juego import ranking
from servidor.juego import shout
from servidor.juego import wedding
from servidor.juego import fam
CS_HOROSCOPE, SC_HOROSCOPE, HOROSCOPE_HEARTS = 298, 299, 1
CS_SN_EMOTION, SC_SN_EMOTION = 1504, 1505
CS_EVENT_REWARD, SC_EVENT_REWARD = 211, 212
CS_VISIT_FRIEND, SC_VISIT_FRIEND, VISIT_NO_ROOM = 562, 563, 303
from servidor.juego.couple import CoupleStore
from servidor.juego import rings
from servidor.juego.rings import RingStore
from servidor.comun.protocol import CS_REQ_ECONOMIC, CS_REQ_INSTANCE, CS_REQ_QUICKMATCH, EXTENDED_PACKETS, SC_ANS_QUICKMATCH, SC_SEND_ECONOMIC, SHOP_ECONOMY_PACKETS
from servidor.comun.protocol import CS_CHANGE_EQUIPCOMPOSITION, EQUIP_COMPOSITION_SIZE, SC_CHANGE_EQUIPCOMPOSITION, encode_equip_composition_result
from servidor.juego.avatar_inventory import change_composition, body_starter_items, inventory_record
from servidor.juego.lobby import Lobby
from servidor.juego import lobby
from servidor.juego import invites

# Corazones (226 -> 227), datos de un jugador (237 -> 238) y anillos de la tienda (239 -> 240).
CS_REQ_SENDHEART, SC_ANS_SENDHEART = 226, 227
# Nota de la cancion al terminar (225, sin respuesta). Lo envia la pantalla de resultados
# (0x0072c7ec): [tipo][valor], con tipo 1 "All Wow", 0 "All Combo" y 2 ninguno; el valor
# es el juicio medio de la barra espaciadora. El cliente no espera nada del servidor.
CS_REQ_ALLWOWCOMBO = 225
ALLWOW_GRADES = {1: "all_wow", 0: "all_combo", 2: "none"}
CS_REQ_USERINFO = 237
# Peticiones cuya respuesta es la peticion + 1 (99, 2012 y 2039).
CS_DESC_EVENT, CS_REQ_VEHICLES, CS_REQ_HANDGRIP = 98, 2011, 2038
CS_REQ_MAKECOUPLE, SC_ANS_MAKECOUPLE = 239, 240
from servidor.juego import rooms
from servidor.juego.rooms import JoinRefused, RoomRegistry, Seat
from servidor.login.auth_protocol import ConnectionGuard, PacketRate, extract_credentials, extract_username, parse_direct_login, is_game_login, record_layout, LOGIN_PACKETS, GAME_LOGIN_PACKET
from servidor.juego import shop


BUILD = "2026-10-28-inventory-body-starters"
SEND_DRAIN_TIMEOUT_S = 10      # un cliente que no lee en este tiempo se desconecta
SEND_BUFFER_LIMIT = 1 << 20    # o si acumula mas de 1 MiB sin leer
LOGIN_DEADLINE_S = 60          # tiempo maximo de una conexion sin autenticar
# Lo unico que envia el cliente real al login server (capturado): claves, login, listas y canales.
LOGIN_PORT_PACKETS = {CS_REQ_KEY, CS_INTERIMKEY, *LOGIN_PACKETS, CS_REQ_SVRLIST, CS_BKG_SERVERLIST, 0x81, 177, 0x385, 0x387}


def diagnostic_body(identifier, body, in_room=False):
    # Nunca registrar credenciales, intercambio de claves ni clave de sala.
    if identifier in {CS_REQ_KEY, CS_INTERIMKEY, SC_INTERIMKEY, SC_SEND_KEY, 1, 2, 5, 6, 0x259, 0x25b, CS_CREATE_ROOM, 38, SC_SEND_ROOMINFO} or (rooms.CS_JOIN_ROOM is not None and identifier == rooms.CS_JOIN_ROOM):
        return {"body_redacted": True}
    # LOVERITMO_LOG_BODIES=1 (lo activa Consola_en_vivo.bat) registra tambien el resto de cuerpos.
    if in_room or os.environ.get("LOVERITMO_LOG_BODIES") == "1" or identifier in ROOM_LOGGED_BODY_IDS or identifier in {CS_REQ_MUSICDATA, SC_SEND_MUSICDATA,104,105,109,110,183,184,2009,2010,1500,*SHOP_ECONOMY_PACKETS,*EXTENDED_PACKETS}:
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


LOCAL_ACCOUNT = 1


# Objetos de sala VIP: columna ItemSN de PARAM/waitingroomthemetable (el cliente envia este SN al crear o
# editar la sala). Cualquier otro objeto general (p. ej. corazones) no es un tema.
VIP_ROOM_ITEMS = frozenset({111, 115, 131, 157, 168, 176, 182, 183, 192, 251, 252, 359, 367, 396, 420, 424, 444,
                            479, 493, 504, 567, 624, 631, 704, 705, 716, 753, 763, 979, 1406})


class LabServer:
    def __init__(self, registry, game_port=16102, log=None, database=":memory:", layout=None, bkg_hosts=(), tutorial_ids=(), music_catalog=None, room_stage="info", room_theme=None, tutorial_replay=False, config=None, accounts=None, base=None):
        self.records, self.modes = load_registry(registry)
        self.game_port = game_port
        self.log = log
        # config=None conserva el laboratorio original: solo 127.0.0.1 y una unica cuenta.
        self.config = config or {"mode": "local"}
        self.public = self.config["mode"] == "public"
        if self.public and accounts is None:
            raise ValueError("El modo publico necesita la base de cuentas")
        self.accounts = accounts
        self.base = Path(base) if base else Path(__file__).resolve().parents[1]
        self.public_address = self.config.get("public_address", "127.0.0.1").encode("ascii")
        self.guard = ConnectionGuard(self.config["max_connections"], self.config["max_connections_per_ip"]) if self.public else None
        self.online = {}
        # Lambda: respeta un self.event reemplazado despues (registro o pruebas).
        self.lobby = Lobby(lambda *args, **fields: self.event(*args, **fields))
        self.rooms = RoomRegistry(lambda *args, **fields: self.event(*args, **fields))
        self.songs_path = None  # evidence/songs.json por defecto (RoomSession)
        self.characters = CharacterStore(database)
        try:
            self.item_prices = shop.load_prices()
        except (OSError, ValueError):
            self.item_prices = {}
        self.tutorials = TutorialStore(database)
        self.results = MatchResults(self.characters.connection)
        self.manito = ManitoStore(self.characters.connection)
        self.messenger = MessengerStore(self.characters.connection)
        self.couples = CoupleStore(self.characters.connection)
        self.rings = RingStore(self.characters.connection)
        self.gardens = garden.GardenStore(self.characters, self.couples)
        self.mail = mail.MailStore(self.characters, self.messenger, self.item_prices)
        self.gardens.mail = self.mail
        self.rankings = ranking.Rankings(self.characters, self.messenger)
        self.shouts = shout.Shouts(self.characters, self.item_prices)
        self.fams = fam.FamStore(self.characters)
        self.quickmatch = fam_quickmatch.FamQuickMatch(self.fams, self.is_online)
        self.wedding = wedding.WeddingExtras(self.couples, self.characters, self.mail, gender=self.gender_name)
        self.attendance = attendance.AttendanceStore(self.characters.connection, self.characters, mail=self.mail)
        self.invites = invites.Invites()
        self.rooms.on_results = self.room_results
        self.rooms.on_title_award = self.award_title
        self.rooms.resolve_theme = self.resolve_room_theme
        self.rooms.wallet = self
        self.layout = layout
        self.bkg_hosts = tuple(bkg_hosts)
        self.tutorial_ids = tuple(tutorial_ids)
        self.tutorial_replay = tutorial_replay
        self.music_catalog = music_catalog
        if room_stage not in ("info", "full"):
            raise ValueError("room_stage must be 'info' or 'full'")
        self.room_stage = room_stage
        self.room_theme = room_theme

    def resolve_room_theme(self, account, requested=0):
        """Tema VIP elegido al crear o editar la sala (si el jugador posee ese objeto general)."""
        if self.room_theme is not None:
            return self.room_theme
        if requested not in VIP_ROOM_ITEMS:
            return 0
        owned = {sn for _, sn, *_ in shop.owned_items(self.characters, 8, account)}
        return requested if requested in owned else 0

    def award_title(self, seat, title_id):
        """Concede el titulo ganado en Titulo arriba (14) si el jugador tiene hueco."""
        if not self.characters.grant_title(title_id, seat.account):
            return False
        seat.titles, seat.keep_title = self.characters.titles(seat.account)
        self.event("title_awarded", account_id=seat.account, title_id=title_id, titles=list(seat.titles))
        return True

    def beat_of(self, account):
        return self.characters.profile(account)["beat"] if self.characters.get(account) is not None else 0

    def charge(self, account, beat=0, hearts=0):
        """Cobra Beat y corazones de una vez (Derrota al monstruo). Devuelve el 136 o None si no alcanza."""
        if self.characters.get(account) is None:
            return None
        profile = self.characters.profile(account)
        if profile["beat"] < beat or profile["hearts"] < hearts:
            return None
        profile["beat"] -= beat
        profile["hearts"] -= hearts
        self.characters.update_profile(profile, account)
        return 136, self.characters.economic(account)

    def give(self, account, beat=0, hearts=0):
        """Suma Beat y corazones (caja de la suerte) y devuelve el 136 con los saldos nuevos."""
        profile = self.characters.profile(account)
        profile["beat"] = min(2147483647, profile["beat"] + beat)
        profile["hearts"] = min(2147483647, profile["hearts"] + hearts)
        self.characters.update_profile(profile, account)
        return 136, self.characters.economic(account)

    def give_experience(self, account, amount):
        """Suma experiencia (caja de la suerte) y sube el nivel. Devuelve el 254 sub 5 que la sala de espera
        suma a la experiencia del jugador y con el que recalcula su nivel (0x00533c02)."""
        from servidor.juego.rewards import level_for_experience
        profile = self.characters.profile(account)
        profile["experience"] = min(2147483647, profile["experience"] + amount)
        try:
            profile["level"] = min(99, max(profile["level"], level_for_experience(profile["experience"])))
        except ValueError:
            pass  # sin LevelTable (instalacion del juego) el nivel no cambia
        self.characters.update_profile(profile, account)
        return 254, struct.pack("<HII", 5, account, amount)

    def level_of(self, account):
        profile = self.characters.profile(account)
        return profile["level"], profile["experience"]

    def add_beat(self, account, amount):
        """Suma oro (beat) al personaje y devuelve el paquete 136 con los saldos nuevos."""
        profile = self.characters.profile(account)
        profile["beat"] = min(2147483647, profile["beat"] + amount)
        self.characters.update_profile(profile, account)
        return 136, self.characters.economic(account)

    async def room_results(self, room):
        if room.session.played_s < rooms.MIN_REWARD_S:
            self.event("room_rewards_skipped", room_id=room.id, played_s=round(room.session.played_s, 1))
            return
        for hook in (self.song_rewards, self.manito_results, self.couple_results, self.fam_results):
            try:
                await hook(room)
            except Exception as error:
                self.event("room_results_hook_failed", room_id=room.id, hook=hook.__name__, detail=str(error))

    async def song_rewards(self, room):
        """Guarda la Exp y el Beat que el paquete 81 acaba de mostrar (el cliente ya los sumo)."""
        from servidor.juego.rewards import level_for_experience
        for slot, (experience, beat) in room.session.rewards.items():
            human = room.session.humans.get(slot)
            if human is None or self.characters.get(human["account"]) is None:
                continue
            account = human["account"]
            profile = self.characters.profile(account)
            total = min(2147483647, profile["experience"] + experience)
            profile["level"] = min(99, max(profile["level"], level_for_experience(total)))
            profile["experience"] = total
            profile["beat"] = min(2147483647, profile["beat"] + beat)
            self.characters.update_profile(profile, account)
            # La siguiente partida parte de la XP nueva (el cliente suma sobre la de la sala).
            human["level"], human["experience"] = profile["level"], self.characters.profile(account)["experience"]
            self.event("song_rewards", account=account, experience=experience, beat=beat, level=profile["level"])

    async def couple_results(self, room):
        """Experiencia de pareja cuando los dos terminan una partida en la misma sala."""
        present = {seat.account: seat for seat in room.seats.values()}
        done = set()
        for account in present:
            partner = self.couples.partner(account)
            if partner not in present or account in done:
                continue
            done.update((account, partner))
            rewards = getattr(room.session, "rewards", {})
            song_exp = sum(rewards.get(present[member].slot, (0, 0))[0] for member in (account, partner))
            old, new, exp = self.couples.add_exp(account, couple.EXP_PER_GAME + couple.EXP_SONG_FACTOR * song_exp)
            self.event("couple_exp", room_id=room.id, level=new, exp=exp)
            packets = [(couple.SC_SEND_NEWCOUPLE, couple.encode_exp(old, new, exp))]
            if new != old:
                packets.append((couple.SC_ANS_COUPLELEVELINFO, bytes((new,))))
            await room.deliver([present[account], present[partner]], packets)

    async def ring_purchase(self, account, body, send, event):
        """239 -> 240. Con exito, a cada miembro conectado: su anillo (2006) y la pareja de anillo
        (242). El cliente de quien compra no se lo anade solo (0x004e6bd2)."""
        request = rings.decode_purchase(body)
        sn = struct.unpack_from("<I", body, 1)[0] if len(body) >= 5 else 0
        if request is None:
            event("ring_purchase", result="solicitud_invalida", item_sn=sn)
            await send(rings.SC_ANS_MAKECOUPLE, struct.pack("<IB", sn, rings.WRONG_CONDITION))
            return
        partner = self.characters.account_by_name(request["partner"])
        result, record, reason = self.rings.buy(self.item_prices, account, partner, request)
        event("ring_purchase", result=reason, item_sn=sn, duration=request["duration"], partner=partner)
        await send(rings.SC_ANS_MAKECOUPLE, struct.pack("<IB", sn, result))
        if record is None:
            return
        await send(136, self.characters.economic(account))
        added = rings.encode_add(record, self.player_name)
        for member, uid in ((record["a"], record["a_uid"]), (record["b"], record["b_uid"])):
            item_sn = self.characters.connection.execute("SELECT item_sn FROM character_shop_items WHERE uid = ?", (uid,)).fetchone()[0]
            reward = rings.encode_reward_item(uid, item_sn, record["id"], record["duration"], record["expires"])
            if member == account:
                await send(2006, reward)
                await send(rings.SC_SEND_ADDCOUPLE, added)
            else:
                await self.push(member, 2006, reward)
                await self.push(member, rings.SC_SEND_ADDCOUPLE, added)

    async def wedding_packet(self, account, body, send, event, names):
        """Bodas y divorcio (272/273, selectores 0x65 en adelante). False si no tiene la forma esperada."""
        c = self.couples
        selector = body[0]
        if couple.decode_wedding_propose(body) is not None:
            kind, target = couple.decode_wedding_propose(body)
            item = couple.WEDDING_ITEMS.get(kind)
            ok = (item is not None and self.is_online(target) and self.owns_item(account, item)
                  and c.propose_wedding(account, target, kind))
            event("wedding_propose", ok=bool(ok), wedding_type=kind, target=target)
            if ok:
                await self.push(target, couple.SC_SEND_NEWCOUPLE, couple.encode_wedding(couple.SEL_WEDDING_PROPOSE, kind, account, names(account), target, names(target)))
            else:
                await send(couple.SC_SEND_NEWCOUPLE, couple.encode_wedding(couple.SEL_WEDDING_ANSWER, kind, account, names(account), target, names(target), couple.ANSWER_ERROR))
        elif couple.decode_wedding_answer(body) is not None:
            accepted, kind, requester = couple.decode_wedding_answer(body)
            pending = c.answer_wedding(account, requester, kind)
            married = None
            if pending and accepted:
                uid = self.take_item(requester, couple.WEDDING_ITEMS[kind])
                married = c.marry(account, kind) if uid is not None else None
                if married is not None:
                    await self.push(requester, shop.SC_ITEM_DELETE, struct.pack("<BBBI", 1, 1, 8, uid))
            result = couple.ANSWER_YES if married else (couple.ANSWER_NO if pending and not accepted else couple.ANSWER_ERROR)
            event("wedding_answer", result=result, wedding_type=kind, requester=requester)
            reply = couple.encode_wedding(couple.SEL_WEDDING_ANSWER, kind, requester, names(requester), account, names(account), result)
            for member in (requester, account):
                await self.push(member, couple.SC_SEND_NEWCOUPLE, reply)
            if married:
                # La ceremonia sale en la sala (0x67); el propio personaje solo queda casado con 273/5.
                notice = couple.encode_wedding(couple.SEL_WEDDING_MARRY, kind, requester, names(requester), account, names(account))
                await self.couple_notice(married, notice)
                await self.send_couple_info(married)
        elif selector == couple.SEL_CEREMONY_END and len(body) == 1:
            pass   # fin de la animacion de la boda: el cliente no espera respuesta
        elif selector == couple.SEL_DIVORCE and len(body) == 1:
            ok = c.request_divorce(account)
            event("divorce_request", ok=ok)
            await send(couple.SC_SEND_NEWCOUPLE, bytes((couple.SEL_DIVORCE, 1 if ok else 2)))
            if ok:
                await self.send_couple_info(c.couple_of(account))
        elif selector in (couple.SEL_DIVORCE_ACCEPT, couple.SEL_DIVORCE_NOW) and len(body) == 1:
            if selector == couple.SEL_DIVORCE_NOW:
                # Divorcio inmediato: cuesta 20 corazones (el cliente no los descuenta).
                info = c.couple_of(account)
                paid = info is not None and info["married"] and self.characters.spend_hearts(account, couple.DIVORCE_NOW_HEARTS)
                broken = c.break_up(account) if paid else None
            else:
                broken = c.accept_divorce(account)
            event("divorce", ok=broken is not None, now=selector == couple.SEL_DIVORCE_NOW)
            await send(couple.SC_SEND_NEWCOUPLE, bytes((selector, 1 if broken else 2)))
            if broken:
                if selector == couple.SEL_DIVORCE_NOW:
                    await send(136, self.characters.economic(account))
                await self.couple_notice(broken, couple.encode_wedding_destroyed(broken))
                for member in (broken["a"], broken["b"]):
                    await self.push(member, couple.SC_SEND_NEWCOUPLE, couple.encode_created(couple.SEL_DESTROYED, broken))
                    await self.push(member, couple.SC_ANS_COUPLELEVELINFO, b"\0")
        else:
            return False
        return True

    async def couple_notice(self, info, payload):
        """273 a los dos miembros y a quien este en sus salas (el cliente comprueba que esten)."""
        targets = {info["a"], info["b"]}
        for member in (info["a"], info["b"]):
            room = self.rooms.room_of(member)
            if room is not None:
                targets.update(seat.account for seat in room.members())
        for target in targets:
            await self.push(target, couple.SC_SEND_NEWCOUPLE, payload)

    async def send_couple_info(self, info):
        """273/5 a los dos: es lo unico que pone \"casado\" en el propio personaje (0x005ec994)."""
        if info is None:
            return
        names = lambda a: self.messenger.name_of(a) or b""
        from servidor.juego.avatar_inventory import equipped_extra
        members = [(m, names(m), self.characters.current_appearance(m), *equipped_extra(self.characters, m))
                   for m in (info["a"], info["b"])]
        owned = {item[1] for item in self.couples.inventory(info["a"]) or ()}
        for member in (info["a"], info["b"]):
            await self.push(member, couple.SC_SEND_NEWCOUPLE, self.wedding.apply_info(couple.encode_info(info, members, owned), info["a"]))

    def take_item(self, account, sn):
        """Gasta el objeto general sn mas antiguo; devuelve su uid o None."""
        connection = self.characters.connection
        with connection:
            row = connection.execute("SELECT uid FROM character_shop_items WHERE account = ? AND item_type = 8 AND item_sn = ? "
                                     "AND (expires = 0 OR expires > ?) ORDER BY uid LIMIT 1", (account, sn, int(time.time()))).fetchone()
            if row is not None:
                connection.execute("DELETE FROM character_shop_items WHERE uid = ? AND account = ?", (row[0], account))
        return row[0] if row else None

    def couple_item_buy(self, account, body):
        """104 de tipo 11: objeto de pareja (General > Pareja). Se guarda en la pareja; el cliente
        vuelve a pedir el inventario de pareja (272/7) el solo al recibir el 105 (0x005ee1a4)."""
        request = shop.parse_request(body)
        sn, duration, now = request["item_sn"], request["duration"], int(time.time())
        def fail(reason, code=shop.NOBUY):
            return shop.encode_reply(code), dict(request, result=reason)
        entry = self.item_prices.get(f"{shop.COUPLE_ITEM}:{sn}")
        if not entry or not entry["sell"] or entry["condition"] in ("Basic", "SoldOut"):
            return fail("no_en_venta")
        if request["coupon"] or request["coupon_uid"]:
            return fail("cupon_pendiente")
        if duration not in shop.buy_durations(entry["dates"]):
            return fail("duracion_invalida")
        field = {2: "beat", 3: "cash"}.get(request["payment"])
        if field is None or {"GMoney": "beat", "Cash": "cash"}.get(entry["currency"]) != field:
            return fail("moneda_incompatible")
        price = entry["prices"][duration - 1]
        if price <= 0:
            return fail("precio_no_disponible")
        info = self.couples.couple_of(account)
        if info is None:
            return fail("sin_pareja", shop.SALE_FOR_COUPLE)
        if entry.get("wedding") and not info["married"]:
            return fail("solo_casados", shop.WRONG_CONDITION)
        days = shop.DAYS[duration]
        expires = now + days * 86400 if days else 0
        connection = self.characters.connection
        def pay():
            connection.execute("INSERT OR IGNORE INTO character_settings(account) VALUES (?)", (account,))
            return bool(connection.execute(f"UPDATE character_settings SET {field} = {field} - ? WHERE account = ? AND {field} >= ?",
                                           (price, account, price)).rowcount)
        result, uid = self.couples.buy_item(account, sn, duration, expires, pay)
        if uid is None:
            code = {"saldo_insuficiente": shop.NOCASH if field == "cash" else shop.NOMONEY}.get(result, shop.NOBUY)
            return fail(result, code)
        profile = self.characters.profile(account)
        balances = tuple(profile[k] for k in ("beat", "cash", "bonus_cash", "hearts", "points"))
        reply = shop.encode_reply(shop.OK, uid, sn, balances, kind=shop.COUPLE_ITEM, duration=duration, expires=expires,
                                  purchased=now, table_sn=sn)
        return reply, dict(request, result="comprado", uid=uid, name=entry["name"], price=price, currency=field,
                           expires=expires, balance=profile[field], couple=info["idx"])

    async def couple_packet(self, account, identifier, body, send, event):
        """Parejas y colgante del destino; devuelve False si el paquete no tiene la forma esperada."""
        c = self.couples
        names = lambda a: self.messenger.name_of(a) or b""
        if identifier == couple.CS_REQ_COUPLELEVELINFO and not body:
            await send(couple.SC_ANS_COUPLELEVELINFO, bytes((c.level(account),)))
        elif identifier == couple.CS_REQ_WRITEDESTINY and len(body) == couple.DESTINY_SIZE:
            event("destiny_saved", ok=c.write_destiny(account, body), selector=body[0])
        elif identifier == couple.CS_REQ_READDESTINY and len(body) == 5 and body[0] in (1, 2):
            await send(couple.SC_ANS_READDESTINY, c.read_destiny(body[0], struct.unpack_from("<I", body, 1)[0]))
        elif identifier != couple.CS_SEND_NEWCOUPLE or not body:
            return False
        elif couple.decode_propose(body) is not None:
            target = couple.decode_propose(body)
            ok = self.is_online(target) and c.propose(account, target)
            event("couple_propose", ok=bool(ok), target=target)
            if ok:
                await self.push(target, couple.SC_SEND_NEWCOUPLE, couple.encode_pair(couple.SEL_PROPOSE, account, names(account), target, names(target)))
            else:
                await send(couple.SC_SEND_NEWCOUPLE, couple.encode_pair(couple.SEL_ANSWER, account, names(account), target, names(target), couple.ANSWER_ERROR))
        elif couple.decode_answer(body) is not None:
            accepted, requester, _ = couple.decode_answer(body)
            created = c.answer(account, requester, accepted)
            result = couple.ANSWER_ERROR if created is False else (couple.ANSWER_YES if created else couple.ANSWER_NO)
            event("couple_answer", result=result, requester=requester, raw=body[1])
            reply = couple.encode_answer(requester, names(requester), account, names(account), result, created["idx"] if created else 0)
            for member in (requester, account):
                await self.push(member, couple.SC_SEND_NEWCOUPLE, reply)
                if created:
                    await self.push(member, couple.SC_SEND_NEWCOUPLE, couple.encode_created(couple.SEL_CREATED, created))
                    await self.push(member, couple.SC_ANS_COUPLELEVELINFO, bytes((created["level"],)))
                    for packet in couple.encode_inventory(c.inventory(member)):
                        await self.push(member, couple.SC_SEND_NEWCOUPLE, packet)
        elif body[0] == couple.SEL_INFO and len(body) == 21:
            target = self.characters.account_by_name(body[1:21])
            info = c.couple_of(target) if target is not None else None
            if info is None:
                await send(couple.SC_SEND_NEWCOUPLE, bytes((couple.SEL_INFO, 0)))
            else:
                from servidor.juego.avatar_inventory import equipped_extra
                members = [(m, names(m), self.characters.current_appearance(m), *equipped_extra(self.characters, m))
                           for m in (info["a"], info["b"])]
                owned = {item[1] for item in c.inventory(target)}
                await send(couple.SC_SEND_NEWCOUPLE, self.wedding.apply_info(couple.encode_info(info, members, owned), info["a"]))
        elif body[0] == couple.SEL_MODIFY and len(body) == couple.MODIFY_SIZE:
            await send(couple.SC_SEND_NEWCOUPLE, bytes((couple.SEL_MODIFY, int(c.modify(account, body)))))
        elif body[0] == couple.SEL_INVENTORY and len(body) == 1:
            for packet in couple.encode_inventory(c.inventory(account)):
                await send(couple.SC_SEND_NEWCOUPLE, packet)
        elif body[0] in (couple.SEL_BREAKUP, couple.SEL_BREAKUP_NOW) and len(body) == 1:
            broken = c.break_up(account)
            event("couple_breakup", ok=broken is not None)
            # 0xb solo admite 1 o 2: con cualquier otro valor el cliente se queda esperando.
            await send(couple.SC_SEND_NEWCOUPLE, bytes((body[0], 1 if broken else 2)))
            if broken:
                partner = broken["b"] if broken["a"] == account else broken["a"]
                ack = couple.SEL_BREAKUP_ACK if body[0] == couple.SEL_BREAKUP else couple.SEL_BREAKUP_NOW
                await self.push(partner, couple.SC_SEND_NEWCOUPLE, bytes((ack, 1)))
                for member in (account, partner):
                    await self.push(member, couple.SC_SEND_NEWCOUPLE, couple.encode_created(couple.SEL_DESTROYED, broken))
                    await self.push(member, couple.SC_ANS_COUPLELEVELINFO, b"\0")
        elif body[0] == couple.SEL_BREAKUP_ACK and len(body) == 1:
            await send(couple.SC_SEND_NEWCOUPLE, bytes((couple.SEL_BREAKUP_ACK, 1)))
        elif body[0] in wedding.SELECTORS:
            # Historias de amor y de boda, arbol del amor y recuerdo infinito (servidor/juego/wedding.py).
            reply, notices, detail = self.wedding.request(account, body)
            event("wedding_extra", selector=body[0], **detail)
            if reply is None:
                return False
            await send(couple.SC_SEND_NEWCOUPLE, reply)
            for member, packets in notices:
                for packet in packets:
                    if member == account:
                        await send(*packet)
                    else:
                        await self.push(member, *packet)
        elif body[0] >= couple.SEL_WEDDING_PROPOSE:
            return await self.wedding_packet(account, body, send, event, names)
        else:
            return False
        return True

    async def fam_results(self, room):
        """Al terminar una partida: puntos de Fam por cada miembro que jugo (regla propia)."""
        for seat in list(room.seats.values()):
            self.fams.add_points(seat.account, fam.SONG_POINTS)
        session = room.session
        if session.mode == 22 and getattr(session, "round_state", None):
            # Batalla Fam: si cada equipo es de una Fam distinta, cuenta como guerra de Fam.
            teams = {}
            for slot, human in session.humans.items():
                teams.setdefault(session.teams.get(slot, 0), []).append(human["account"])
            war = self.fams.record_war({team: teams.get(team, []) for team in (1, 2)}, session.round_state.get("wins", {}))
            if war is not None:
                self.event("fam_war", room_id=room.id, **war)

    async def manito_results(self, room):
        """Al terminar una partida: puntos para quien jugo en la misma sala que su amigo secreto."""
        present = {seat.account: seat for seat in room.seats.values()}
        for account, seat in present.items():
            if self.manito.partner(account) in present:
                gained = self.manito.add_game_points(account)
                if gained:
                    self.event("manito_points", room_id=room.id, account_id=account, points=gained)
                    await room.deliver([seat], [(manito.SC_GENERIC_MANITO, manito.encode_game_points(gained))])

    def owns_item(self, account, value):
        """True si value es el uid o el numero de un objeto vigente del jugador."""
        return self.characters.connection.execute(
            "SELECT 1 FROM character_shop_items WHERE account = ? AND (uid = ? OR item_sn = ?) AND (expires = 0 OR expires > ?)",
            (account, value, value, int(time.time()))).fetchone() is not None

    # --- mensajero -----------------------------------------------------------------------------
    def is_online(self, account):
        return account in self.lobby.members

    async def push_all(self, identifier, payload):
        """A todos los conectados al game server (lobby y salas), tambien a quien lo origina."""
        for member in list(self.lobby.members):
            await self.push(member, identifier, payload)

    async def fam_packet(self, account, identifier, body, send, event):
        """Fam: guild antigua (404-497), Fam nueva (470/471) y tablon (2036/2037)."""
        packets = self.fams.request(account, identifier, body, self.is_online)
        event("fam", identifier=identifier, subcommand=body[0] if identifier in (fam.CS_GENERIC, fam.CS_BOARD) and body else None, replies=len(packets))
        for target, *packet in packets:
            if target == "mail":
                # Respuesta a una solicitud (470/0xd): el cliente ya redacta el correo.
                applicant, text = packet
                notice = self.mail.deliver(applicant, mail.LETTER, mail.SYSTEM_NAME, self.messenger.name_of(applicant) or b"",
                                           b"Fam", text[:mail.TEXT_MAX])
                if notice:
                    await self.push(applicant, *notice)
            elif target is None or target == account:
                await send(*packet)
            else:
                await self.push(target, *packet)

    async def fam_presence(self, account, state):
        """486 a los demas miembros de su Fam al entrar (1) o salir (2)."""
        for target, *packet in self.fams.presence(account, state):
            if self.is_online(target):
                await self.push(target, *packet)

    async def social_packet(self, account, identifier, body, send, event):
        """Grito gratis (539 -> 540), altavoz (560 -> 561) y visitar a un amigo (562 -> 563)."""
        name = self.player_name(account)
        if identifier == shout.CS_SHOUT:
            packet = self.shouts.free(account, name, body) if self.lobby.allow_chat(account) else None
            event("shout", sent=packet is not None)
            if packet is not None:
                await self.push_all(*packet)
        elif identifier == shout.CS_MEGAPHONE:
            packets, everyone, detail = self.shouts.paid(account, name, body)
            event("megaphone", **detail)
            for packet in packets:
                await send(*packet)
            if everyone is not None:
                await self.push_all(*everyone)
        elif identifier == CS_VISIT_FRIEND and len(body) == messenger.NAME:
            # 563 <nombre[20], u16 canal, u8 indicador, u32 sala, nombre[20]>: canal 0 = no se puede;
            # sala 303 = esta en el lobby (sin sala).
            wanted = messenger.read_name(body)
            friend = self.messenger.account_by_name(wanted)
            ok = friend is not None and friend in self.messenger.friends(account) and self.is_online(friend)
            channel = default_channels(self.game_port, address=self.public_address, layout=self.layout)[0].identifier if ok else 0
            current = self.rooms.room_of(friend) if ok else None
            event("visit_friend", target=friend, online=ok, room_id=current.id if current else None)
            await send(SC_VISIT_FRIEND, messenger.name_field(wanted) + struct.pack("<HBI", channel, 0, current.id if current else VISIT_NO_ROOM)
                       + messenger.name_field(self.player_name(friend) if ok else wanted))

    async def push(self, account, identifier, payload):
        """Envia a otro jugador conectado al game server; un cliente lento no frena a nadie."""
        member = self.lobby.members.get(account)
        if member is None:
            return False
        try:
            await asyncio.wait_for(member.send(identifier, payload), 5)
            return True
        except (ConnectionError, RuntimeError, OSError, asyncio.TimeoutError):
            return False

    async def send_hearts(self, account, send, room, target, count):
        """226 -> 227 <BI20sI20sI>: 1 enviado / recibido, 2 fallo, 3 efecto en la sala (0x00466da3)."""
        def answer(result):
            return SC_ANS_SENDHEART, struct.pack("<BI20sI20sI", result, account, self.player_name(account), target,
                                                 self.player_name(target), count)
        if not 1 <= count <= 999 or not self.is_online(target) or not self.characters.transfer_hearts(account, target, count):
            await send(*answer(2))
            return
        self.event("hearts_sent", account_id=account, target=target, count=count)
        await send(*answer(1))
        await send(136, self.characters.economic(account))
        await self.push(target, *answer(1))
        if room is not None and room.seat_of(target) is not None:
            await room.deliver(room.members(), [answer(3)])

    def player_name(self, account):
        creation = self.characters.get(account)
        return creation[:20].split(b"\0", 1)[0][:19] if creation else b""

    async def invite(self, account, send, room, target):
        """544: invita a alguien del lobby a la sala de quien invita."""
        member = self.lobby.members.get(target)
        name = self.player_name(target) or self.player_name(account)
        if (room is None or target == account or member is None or member.in_room or not self.player_name(target)
                or room.session.started or room.open_slot() is None):
            await send(invites.SC_SEND_INVITE, invites.encode_result(name, invites.UNAVAILABLE))
            return
        channel = default_channels(self.game_port, address=self.public_address, layout=self.layout)[0].identifier
        self.invites.offer(target, account, room.id)
        if not await self.push(target, invites.SC_REQ_INVITE, invites.encode_request(account, self.player_name(account), channel, room.id)):
            self.invites.cancel(target)
            await send(invites.SC_SEND_INVITE, invites.encode_result(name, invites.UNAVAILABLE))

    async def invite_answer(self, account, token, code):
        """546: el invitado acepta o rechaza; quien invita lo ve en el chat de la sala."""
        pending = self.invites.get(account)
        if pending is None or pending[0] != token:
            return
        if code != invites.ACCEPTED:
            self.invites.cancel(account)
        await self.push(token, invites.SC_SEND_INVITE, invites.encode_result(self.player_name(account), code if code in (1, 2, 3) else invites.UNAVAILABLE))

    def invite_info(self, account, room_id):
        """548: tras aceptar, la contraseña para entrar (el cliente manda luego el 27 solo)."""
        pending = self.invites.get(account)
        self.invites.cancel(account)
        room = self.rooms.get(room_id)
        if (pending is None or pending[1] != room_id or room is None or room.session.started
                or room.open_slot() is None or self.rooms.room_of(account) is not None):
            return invites.encode_info(None)
        return invites.encode_info(room.session.password)

    async def messenger_login(self, account, send):
        m = self.messenger
        await send(messenger.SC_SEND_MSNON, messenger.encode_msnon())
        await send(messenger.SC_SEND_GROUPLIST, messenger.encode_group_list(m.groups(account)))
        users = [(other, m.name_of(other) or b"?", group) for other, group in m.relations(account)]
        for payload in messenger.encode_user_lists(users):
            await send(messenger.SC_SEND_MSNLIST, payload)
        mine = struct.pack("<I", account)
        for other in m.friends(account):
            if self.is_online(other) and other != account:
                await send(messenger.SC_SEND_CONNECT, struct.pack("<I", other))
                if account in m.friends(other):
                    await self.push(other, messenger.SC_SEND_CONNECT, mine)
        # El cliente no pide el buzon: un 526 por correo (0x00450400).
        for packet in self.mail.packets(account):
            await send(*packet)
        for packet in self.mail.notes(account):
            await send(*packet)

    async def mail_packet(self, account, identifier, body, send, event):
        """Correo del mensajero y regalos (servidor/juego/mail.py)."""
        if identifier == mail.CS_MSN_ADDMAIL:
            packets, target, notice = self.mail.add(account, body)
            for packet in packets:
                await send(*packet)
            if notice is not None:
                # El 526 en caliente es el aviso de correo nuevo.
                await self.push(target, *notice)
            event("mail_sent", result=packets[0][1][0], mail_type=body[0] if body else None)
        elif identifier == mail.CS_MSN_CHECKMAIL:
            self.mail.read(account, body)
        elif identifier == mail.CS_MSN_SUBMAIL:
            self.mail.delete(account, body)
        elif identifier == mail.CS_MSN_MAILITEM:
            for packet in self.mail.item_info(account, body):
                await send(*packet)
        elif identifier == mail.CS_REQ_PRESENTITEM:
            packets = self.mail.take(account, body)
            for packet in packets:
                await send(*packet)
            event("mail_item_taken", result=packets[0][1][0])
        # 137 (deseo ya regalado) no espera respuesta.

    async def messenger_logout(self, account):
        mine = struct.pack("<I", account)
        for other in self.messenger.friends(account):
            if other != account:
                await self.push(other, messenger.SC_SEND_UNCONNECT, mine)

    async def messenger_packet(self, account, identifier, body, send, event):
        """Paquetes del mensajero; devuelve False si el cuerpo no tiene la forma esperada."""
        m = self.messenger
        me = m.name_of(account) or b""
        u32 = lambda value: struct.pack("<I", value)
        if identifier == messenger.CS_REQ_MSNON and len(body) == 1:
            await self.messenger_login(account, send)
        elif identifier == messenger.CS_BLOCKED_LIST and not body:
            await send(messenger.SC_BLOCKED_LIST, messenger.encode_blocked_list([(b, m.name_of(b) or b"?") for b in m.blocked(account)]))
        elif identifier == messenger.CS_REQCONNECT and len(body) == messenger.NAME:
            result, target = m.request(account, messenger.read_name(body))
            event("msn_request", result=result, target=target)
            await send(messenger.SC_REQCONNECT, struct.pack("<BIB", result, target or 0, messenger.ICON))
            if result == messenger.REQ_OK:
                await self.push(target, messenger.SC_SENDCONNECT, u32(account) + messenger.name_field(me) + bytes((messenger.ICON,)))
        elif identifier == messenger.CS_REQACCEPT and len(body) == 4:
            requester = struct.unpack("<I", body)[0]
            accepted = m.accept(account, requester)
            event("msn_accept", ok=accepted, requester=requester)
            await send(messenger.SC_REQACCEPT, bytes((int(accepted),)))
            if accepted and self.is_online(requester):
                await self.push(requester, messenger.SC_SENDACCEPT, u32(account))
                await send(messenger.SC_SEND_CONNECT, u32(requester))
        elif identifier == messenger.CS_USERDEL and len(body) == 4:
            other = struct.unpack("<I", body)[0]
            if m.delete(account, other):
                await self.push(other, messenger.SC_SEND_UNCONNECT, u32(account))
        elif identifier == messenger.CS_GROUPADD and len(body) == messenger.NAME:
            group = m.add_group(account, body)
            await send(messenger.SC_GROUPADD, struct.pack("<BI", int(group is not None), group or 0))
        elif identifier == messenger.CS_GROUPSUB and len(body) == 4:
            await send(messenger.SC_GROUPSUB, bytes((int(m.delete_group(account, struct.unpack("<I", body)[0])),)))
        elif identifier == messenger.CS_GROUPRENEW and len(body) == 4 + messenger.NAME:
            await send(messenger.SC_GROUPRENEW, bytes((int(m.rename_group(account, struct.unpack_from("<I", body)[0], body[4:])),)))
        elif identifier == messenger.CS_GROUPMOVE and len(body) == 8:
            await send(messenger.SC_GROUPMOVE, bytes((int(m.move(account, *struct.unpack("<II", body))),)))
        elif identifier == messenger.CS_BLOCKED_ADD and len(body) == messenger.NAME:
            name = messenger.read_name(body)
            result, target = m.block(account, name)
            event("msn_block", result=result, target=target)
            await send(messenger.SC_BLOCKED_ADD, struct.pack("<BI", result, target or 0) + messenger.name_field(name) + bytes((messenger.ICON,)))
            if result == messenger.BLOCK_OK:
                await self.push(target, messenger.SC_SEND_UNCONNECT, u32(account))
        elif identifier == messenger.CS_BLOCKED_DEL and len(body) == messenger.NAME:
            name = messenger.read_name(body)
            await send(messenger.SC_BLOCKED_DEL, bytes((int(m.unblock(account, name)),)) + messenger.name_field(name))
        elif identifier in (messenger.CS_REQWHISPER, messenger.CS_REQINSTANCE) and not self.lobby.allow_chat(account):
            event("msn_message_rejected", detail="antispam")
            await send(messenger.SC_REQWHISPER if identifier == messenger.CS_REQWHISPER else messenger.SC_REQINSTANCE,
                       b"\x02" if identifier == messenger.CS_REQWHISPER else b"\x01")
        elif identifier == messenger.CS_REQWHISPER and messenger.decode_whisper(body) is not None:
            target_name, text = messenger.decode_whisper(body)
            target = m.account_by_name(target_name)
            # El remitente es siempre el personaje de la conexion, no el nombre que trae el paquete.
            delivered = (target is not None and target != account and not m.is_blocked(target, account)
                         and await self.push(target, messenger.SC_SENDWHISPER, messenger.encode_whisper(me, m.name_of(target), text)))
            event("msn_whisper", delivered=bool(delivered), length=len(text))
            await send(messenger.SC_REQWHISPER, b"\x01" if delivered else b"\x02")
        elif identifier == messenger.CS_REQINSTANCE and messenger.decode_instance(body) is not None:
            names, text, decoration = messenger.decode_instance(body)
            delivered = 0
            for name in names[:20]:
                target = m.account_by_name(name)
                if target is not None and target != account and not m.is_blocked(target, account):
                    delivered += await self.push(target, messenger.SC_SENDINSTANCE, messenger.encode_instance(me, m.name_of(target), text))
                    # Copia en el buzon de notas del destinatario (2052 sub 2): le llega ahora o al entrar.
                    await self.push(target, *self.mail.note(target, me, m.name_of(target) or b"", text, decoration))
            event("msn_instance", recipients=len(names), delivered=delivered)
            await send(messenger.SC_REQINSTANCE, b"\x01")
        elif identifier == messenger.CS_CHARINFORENEW and m.save_profile(account, body, lambda value: self.owns_item(account, value)):
            event("msn_profile_saved")
        else:
            return False
        return True

    def event(self, event, **fields):
        record = {"time": time.time(), "event": event, **fields}
        line = json.dumps(record)
        print(line, flush=True)
        if self.log:
            with self.log.open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")

    def manito_prize(self, account, level, choice, beat):
        """Premio del amigo secreto por correo: el accesorio elegido en el nivel 5 y oro en los demas."""
        title = b"Premio del amigo secreto"
        if level == manito.MAX_LEVEL:
            from servidor.juego.avatar_inventory import character_gender
            try:
                female = character_gender(self.characters.current_appearance(account)) == "Female"
            except (OSError, ValueError, KeyError):
                female = False
            notice = self.mail.system_mail(account, title, b"", manito.REWARD_KIND, manito.reward_sn(choice, female), manito.REWARD_DURATION)
        else:
            notice = self.mail.system_mail(account, title, b"", mail.BEAT, beat, 0)
        return notice

    def gender_name(self, account):
        from servidor.juego.avatar_inventory import character_gender
        try:
            return character_gender(self.characters.current_appearance(account))
        except (OSError, ValueError, KeyError):
            return "Male"

    def account_gender(self, account):
        from servidor.juego.avatar_inventory import avatar_body
        if self.characters.get(account) is not None:
            return avatar_body(self.characters.current_appearance(account))[0]
        gender = getattr(self.accounts, "gender", None)
        return gender(account) if gender else 0

    def players(self, lobby_only=False, exclude=None):
        """Jugadores conectados con personaje para las listas de Comunidad e Invitar."""
        from servidor.juego.avatar_inventory import character_gender
        players = []
        for account, member in list(self.lobby.members.items()):
            creation = self.characters.get(account)
            if account == exclude or creation is None or (lobby_only and member.in_room):
                continue
            try:
                gender = int(character_gender(self.characters.current_appearance(account)) == "Female")
            except (OSError, ValueError, KeyError):
                gender = 0
            room = self.rooms.room_of(account)
            players.append(lobby.Player(account, creation[:20], gender, max(1, self.characters.level(account)),
                                        room.id if room else 0, bool(room and room.session.started)))
        return players

    async def announce_room(self, send, room, room_id, account=LOCAL_ACCOUNT, theme_id=0):
        """Informacion de la sala tras SC_CREATE_ROOM (receptores 0x005453f0, 0x005438b5, 0x005356f1)."""
        # El uint32 de este campo es la clave de WaitingRoomThemeTable (0xd5c730), no un id de cancion
        # ni de musica de lobby; room_theme permite probar un id real de esa tabla.
        music_id = self.room_theme if self.room_theme is not None else theme_id
        creation = self.characters.get(account)
        if self.room_stage == "full" and creation is not None:
            name = creation[:20].split(b"\0", 1)[0][:19]
            appearance = self.characters.current_appearance(account)
            titles, keep_title = self.characters.titles(account)
            # 34 y 86 van antes que 39: en 0x00535a46, SC_BROADCAST_ROOMMASTER devuelve la sala a la
            # basica (envia 38 con tema 0) si el cliente local recibe el rango de dueño con un tema VIP ya activo.
            await send(SC_BROADCAST_JOIN_ROOM, encode_room_player(account, name, appearance, level=self.characters.level(account), experience=self.characters.profile(account)["experience"], fam=self.fams.tag(account), titles=titles, keep_title=keep_title))
            await send(SC_BROADCAST_ROOMMASTER, encode_room_master(0, 0, account))
        # El uint32 es el numero de sala: el cliente trata 301 y 302 como salas especiales.
        await send(SC_SEND_ROOMINFO, encode_room_info(room_id, room.name[:19], room.mode, room.password, music_id))
        self.event("room_state", room_id=room_id, theme_id=music_id, stage=self.room_stage)

    async def authenticate(self, identifier, body, ip, event):
        """Comprueba el paquete de login contra la base de cuentas; devuelve (cuenta o None, motivo)."""
        if self.config.get("capture_login_layout"):
            record_layout(self.base, identifier, body)
        ticket = parse_direct_login(body) if identifier == 1 else None
        if ticket is not None:
            # Login directo del cliente de laboratorio: el ID es el ticket que dio el lanzador.
            account, reason = await asyncio.to_thread(self.accounts.redeem_ticket, None, ticket, ip, self.config)
            if account is None:
                event("login_rejected", reason=reason, method="ticket")
                return None, reason
            self.accounts.open_session(account, ip, self.config["session_ttl_s"], login_id=ticket)
            event("login_accepted", method="ticket", account_id=account, username=self.accounts.username(account))
            return account, None
        credentials = extract_credentials(body)
        if credentials is None:
            event("login_rejected", reason="formato_no_reconocido", payload_bytes=len(body))
            return None, "formato_no_reconocido"
        username, secret = credentials
        if self.config.get("auth") == "enenos":
            # Cuenta Eñeños: la "contraseña" es el ticket de un solo uso que dio el canje.
            account, reason = await asyncio.to_thread(self.accounts.redeem_ticket, username, secret, ip, self.config)
        else:
            # scrypt tarda decimas de segundo: en otro hilo, para no congelar a los demas jugadores.
            account, reason = await asyncio.to_thread(self.accounts.authenticate, username, secret, ip, self.config)
        if account is None:
            # Nunca se registra la contraseña; el usuario si, para auditar intentos.
            event("login_rejected", reason=reason, username=username[:16])
            return None, reason
        self.accounts.open_session(account, ip, self.config["session_ttl_s"])
        event("login_accepted", username=username, account_id=account)
        return account, None

    async def replace_online(self, account, writer, event):
        """Una cuenta solo puede estar una vez en el game server: la sesion anterior se cierra."""
        previous = self.online.get(account)
        if previous is not None and previous is not writer and not previous.is_closing():
            event("duplicate_login_closed", account_id=account)
            # abort: un cliente colgado no vaciaria su bufer y close() lo dejaria abierto.
            previous.transport.abort()
        self.online[account] = writer

    async def handle(self, reader, writer):
        peer = writer.get_extra_info("peername")
        if not peer:
            writer.close()
            return
        ip = peer[0]
        if not self.public:
            if ip != "127.0.0.1":
                writer.close()
                return
        elif self.accounts.ip_banned(ip) or not self.guard.admit(ip):
            self.event("connection_refused", ip=ip, reason="bloqueada_o_limite")
            writer.close()
            return
        try:
            await self._session(reader, writer, peer)
        finally:
            if self.public:
                self.guard.release(ip)

    async def _session(self, reader, writer, peer):
        ip = peer[0]
        codec = Codec(self.modes)
        private = secrets.randbelow(2147483644) + 2
        prime, generator = 2147483647, 5
        exchange_sent = False
        logged_in = False
        # El modo local usa siempre la cuenta 1; el publico la fija el login o la sesion.
        account = None if self.public else LOCAL_ACCOUNT
        in_room = False
        last_received = None
        last_sent = None
        room = None
        seat = None
        bot_task = None
        connection_id = secrets.token_hex(6)
        rate = PacketRate(self.config["max_packets_per_second"]) if self.public else None
        timeout = self.config["handshake_timeout_s"] if self.public else 120
        login_deadline = asyncio.get_running_loop().time() + LOGIN_DEADLINE_S
        on_login_port = writer.get_extra_info("sockname")[1] != self.game_port

        def event(kind, **fields):
            # La IP solo se registra en modo publico (en local siempre es 127.0.0.1).
            self.event(kind, connection_id=connection_id, peer_port=peer[1], **({"ip": ip, "account": account} if self.public else {}), **fields)

        event("connection", server_port=writer.get_extra_info("sockname")[1])

        async def send(identifier, body):
            nonlocal last_sent
            if writer.is_closing():
                raise ConnectionError("Conexion cerrada")
            writer.write(codec.encode(identifier, body))
            try:
                if writer.transport.get_write_buffer_size() > SEND_BUFFER_LIMIT:
                    raise asyncio.TimeoutError
                await asyncio.wait_for(writer.drain(), SEND_DRAIN_TIMEOUT_S)
            except asyncio.TimeoutError:
                # El cliente no lee: se corta para no acumular datos ni frenar a quien le envia.
                event("send_stalled", identifier=identifier)
                writer.transport.abort()
                raise ConnectionError("El cliente no lee sus paquetes") from None
            last_sent = identifier
            extra = diagnostic_body(identifier, body, in_room)
            event("sent", identifier=identifier, name=self.records.get(identifier, {}).get("name"), payload_bytes=len(body), **extra)

        def make_seat(require_character=True):
            from servidor.juego.avatar_inventory import equipped_extra
            creation = self.characters.get(account)
            if creation is None and require_character:
                raise ValueError("Primero crea un personaje")
            name = (creation[:20] if creation is not None else b"Jugador").split(b"\0", 1)[0][:19] or b"Jugador"
            titles, keep_title = self.characters.titles(account) if creation is not None else ((0, 0, 0), 0)
            appearance = self.characters.current_appearance(account) if creation is not None else [0] * 5
            whole_set, accessories = equipped_extra(self.characters, account) if creation is not None else (0xFFFFFFFF, ())
            return Seat(account, 0, send, name, appearance,
                        self.characters.level(account), max(1, self.characters.profile(account)["experience"]),
                        fam=self.fams.tag(account), titles=titles, keep_title=keep_title,
                        whole_set=whole_set, accessories=tuple(accessories))

        async def leave_room():
            nonlocal room, seat, in_room
            if room is None:
                return
            current = room
            room, seat, in_room = None, None, False
            packets = self.rooms.leave(current, account)
            if packets:
                await current.deliver(current.members(), packets)
            self.lobby.set_in_room(account, False)
            await self.rooms.refresh(current)
            event("room_left", room_id=current.id, remaining=len(current.seats))

        try:
            while True:
                wait = timeout
                if self.public and not logged_in:
                    wait = min(timeout, login_deadline - asyncio.get_running_loop().time())
                    if wait <= 0:
                        raise TimeoutError("Sin autenticar dentro del plazo")
                identifier, body = await asyncio.wait_for(read_packet(reader, codec), wait)
                last_received = identifier
                if room is not None and room.seat_of(account) is None:
                    # El dueño lo expulso (108): ya no esta en la sala aunque esta conexion no hiciera nada.
                    room, seat, in_room = None, None, False
                    self.lobby.set_in_room(account, False)
                if rate is not None:
                    if logged_in:
                        timeout = self.config["idle_timeout_s"]
                    if rate.exceeded():
                        event("rate_limited", identifier=identifier)
                        break
                    if not logged_in and identifier not in (CS_REQ_KEY, CS_INTERIMKEY, *LOGIN_PACKETS, GAME_LOGIN_PACKET, 0x385, 0x387):
                        # Antes de autenticarse solo se admite el intercambio de claves y el login.
                        event("unauthenticated_packet", identifier=identifier)
                        break
                    if on_login_port and identifier not in LOGIN_PORT_PACKETS:
                        # Chat, salas o mensajero en el login server saltarian el registro de conectados.
                        event("login_port_packet_refused", identifier=identifier)
                        break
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
                elif identifier in (*LOGIN_PACKETS, GAME_LOGIN_PACKET) and logged_in:
                    event("repeated_login_ignored", identifier=identifier)
                elif identifier in LOGIN_PACKETS:
                    if codec.transmit is None:
                        raise ValueError("Login before key exchange")
                    if self.public:
                        account, reason = await self.authenticate(identifier, body, ip, event)
                        if account is None:
                            # El juego muestra el mensaje que corresponde al motivo (contraseña, bloqueo...).
                            await send(SC_LOGIN, encode_login_failure(reason))
                            await asyncio.sleep(1)
                            break
                        if not on_login_port:
                            # Login directo en el game server: igual que el paquete 5.
                            await self.replace_online(account, writer, event)
                            self.lobby.join(account, send)
                            await self.fam_presence(account, fam.ONLINE)
                    logged_in = True
                    response = b"\x01" + struct.pack("<I", account) + b"\0" * 16 + struct.pack("<I", int(time.time())) + b"\0" * 16
                    await send(SC_LOGIN, response)
                elif identifier == CS_REQ_SVRLIST and logged_in:
                    await send(SC_SEND_SVRLIST, encode_server_list_body(default_channels(self.game_port, address=self.public_address, layout=self.layout)))
                    await send(SC_SEND_SVRLIST, encode_server_list_body([]))
                elif identifier == CS_BKG_SERVERLIST and logged_in:
                    await send(SC_BKG_SERVERLIST, encode_bkg_serverlist(self.bkg_hosts))
                elif identifier == CS_ENTER_LOBBY and logged_in and not body:
                    # El emisor (0x5d2584) manda 122 y completa su paso sin esperar respuesta.
                    self.event("handled_no_reply", identifier=identifier, name=self.records.get(identifier, {}).get("name"))
                elif identifier == lobby.CS_USERLIST_LISTEN and logged_in and not body:
                    # Comunidad > Canal: lista entera cada vez (el cliente la vuelve a pedir cada 3 s).
                    for payload in lobby.encode_channel_users(self.players()):
                        await send(lobby.SC_USERLIST_ANSWER, payload)
                elif identifier == CS_REQ_SENDHEART and logged_in and len(body) == 8:
                    await self.send_hearts(account, send, room, *struct.unpack("<II", body))
                elif identifier == CS_REQ_USERINFO and logged_in and len(body) == 21:
                    # 237 [char20 nombre][u8 para que]: la tienda de anillos (1) comprueba a quien se manda.
                    # 238 [para que][char20][1 existe][genero 1 chico / 2 chica] o [..][0]; sin respuesta
                    # la compra se queda colgada.
                    target = self.characters.account_by_name(body[:20])
                    reply = bytes((body[20],)) + body[:20]
                    if target is None or target == account:
                        await send(CS_REQ_USERINFO + 1, reply + b"\0")
                        if body[20] == 1:
                            await send(SC_ANS_MAKECOUPLE, struct.pack("<IB", 0, 2))
                    else:
                        await send(CS_REQ_USERINFO + 1, reply + b"\x01" + (bytes((self.account_gender(target) + 1,)) if body[20] == 1 else b""))
                elif identifier == CS_REQ_MAKECOUPLE and logged_in:
                    await self.ring_purchase(account, body, send, event)
                elif identifier == rings.CS_REQ_RENEWCOUPLE and logged_in and len(body) == 9 and body[8] == 1:
                    # 243: el cliente recibio un anillo de pareja (2006); se activa solo para sus miembros.
                    ring_id = struct.unpack_from("<Q", body)[0]
                    record = self.rings.get(ring_id)
                    if record is not None and account in (record["a"], record["b"]):
                        await send(rings.SC_ANS_RENEWCOUPLE, rings.encode_renew(ring_id))
                    event("ring_renew", ok=record is not None and account in (record["a"], record["b"]), ring_id=ring_id)
                elif identifier == rooms.CS_REQ_VIEWROOM_DETAIL and logged_in and len(body) == 4:
                    # Al elegir una sala en la lista del lobby; sin respuesta el panel no sale.
                    target = self.rooms.get(struct.unpack("<I", body)[0])
                    if target is not None:
                        await send(*target.detail_packet())
                elif identifier == invites.CS_REQ_INVITE and logged_in and len(body) == 4:
                    await self.invite(account, send, room, struct.unpack("<I", body)[0])
                elif identifier == invites.CS_SEND_INVITE and logged_in and len(body) == 5:
                    await self.invite_answer(account, *struct.unpack("<IB", body))
                elif identifier == invites.CS_SEND_INVITEINFO and logged_in and len(body) == 4:
                    await send(invites.SC_SEND_INVITEINFO, self.invite_info(account, struct.unpack("<I", body)[0]))
                elif identifier == lobby.CS_REQ_USERLIST and logged_in and not body:
                    # Invitar (sala de espera): quien esta en el lobby, sin el que pregunta.
                    await send(lobby.SC_SEND_USERLIST, lobby.encode_invite_users(self.players(lobby_only=True, exclude=account)))
                elif identifier == 177 and logged_in and not body:
                    # 0x005e0895 consumes SC_SEND_CHANNELOUT without reading a body.
                    await send(178, b"")
                elif identifier == 0x81 and logged_in:
                    await send(0x82, encode_channel_info_body((entry.identifier, self.lobby.online_count()) for entry in default_channels(self.game_port, address=self.public_address, layout=self.layout)))
                elif identifier == GAME_LOGIN_PACKET and codec.transmit is not None:
                    if self.public and account is None:
                        if self.config.get("capture_login_layout"):
                            record_layout(self.base, identifier, body)
                        ttl = self.config["session_ttl_s"]
                        # Las cuentas ya conectadas nunca se reasignan (varios jugadores en la misma IP).
                        inside = tuple(key for key, other in self.online.items() if not other.is_closing())
                        if is_game_login(body):
                            # El cliente real solo permite reconocer la sesion por la IP.
                            account = self.accounts.claim_session(ip, ttl=ttl, exclude=inside)
                        else:
                            # Elegir la cuenta por su nombre solo se admite desde esta maquina: desde
                            # Internet, alguien detras de la misma IP podria escoger a quien suplantar.
                            # De fuera solo vale el ticket de esa sesion.
                            claimed = extract_username(body)
                            if ip in ("127.0.0.1", "::1"):
                                account = self.accounts.claim_session(ip, claimed, ttl=ttl, exclude=inside)
                            else:
                                account = self.accounts.claim_session(ip, ttl=ttl, exclude=inside, login_id=claimed or "")
                        if account is None:
                            event("game_login_rejected", reason="sin_sesion_de_login")
                            await send(6, b"\x00\x00\x00")
                            await asyncio.sleep(1)
                            break
                        await self.replace_online(account, writer, event)
                    logged_in = True
                    # SC_GAMELOGIN: [1 ok][genero 0 chico / 1 chica][?] (0x5d5b51). El genero decide el
                    # personaje que ofrece la pantalla de crear; si ya hay personaje, manda el suyo.
                    await send(6, bytes((1, self.account_gender(account), 0)))
                    self.attendance.sync_on_login(account)
                    self.lobby.join(account, send)
                    await self.fam_presence(account, fam.ONLINE)
                elif identifier == 8 and logged_in:
                    if self.characters.get(account) is None:
                        await send(9, b"\x00")
                    else:
                        await send(9, b"\x01")
                        detail = bytearray(self.characters.detail(account, tutorial_skip=bool(self.tutorial_ids)))
                        if self.tutorial_replay:
                            struct.pack_into("<I", detail, 61, 0)
                        await send(10, bytes(detail))
                elif identifier == 11 and logged_in:
                    try:
                        if self.public and len(body) == 40:
                            owner = self.characters.account_by_name(body[:20])
                            if owner is not None and owner != account:
                                raise ValueError("Ese nombre de personaje ya pertenece a otra cuenta")
                        problem = creation_problem(body)
                        if problem:
                            raise ValueError(f"Ropa de creacion no valida: {problem}")
                        self.characters.create(body, account)
                    except ValueError as error:
                        await send(12, struct.pack("<IB", account, 4))
                        self.event("character_rejected", detail=str(error), account=account)
                    else:
                        await send(12, struct.pack("<IB", account, 1))
                        self.event("character_saved", account=account)
                elif identifier == 13 and logged_in and self.characters.get(account) is not None:
                    await send(14, self.characters.equipment(account))
                elif identifier == 15 and logged_in:
                    current = datetime.now()
                    await send(16, struct.pack("<HBBBBB", current.year, current.month, current.day, current.hour, current.minute, current.second))
                    await send(0x18, event_inventory(self.characters, account))
                    await send(0x11, clothing_inventory(self.characters, account))
                    for packet in (0x12,0x13,0x14,0x15,0x16,0x17,0xbc,0x5e2):
                        kind={0x12:7,0xbc:9}.get(packet)
                        for payload in purchased_inventory(self.characters, kind, account) if kind else [b'\0']:
                            await send(packet,payload)
                    # El 2033 cierra la cadena (0x005e8b4d). Con 00 el jardin propio se cuelga al abrirse:
                    # lleva siempre la piel basica (0x0085418d).
                    await send(garden.SC_SEND_INVENTORY_FLOWERGARDEN, self.gardens.inventory(account))
                elif logged_in and identifier in mail.HANDLED:
                    await self.mail_packet(account, identifier, body, send, event)
                elif logged_in and identifier in fam.HANDLED:
                    await self.fam_packet(account, identifier, body, send, event)
                elif logged_in and identifier in (shout.CS_SHOUT, shout.CS_MEGAPHONE, CS_VISIT_FRIEND):
                    await self.social_packet(account, identifier, body, send, event)
                elif logged_in and identifier in messenger.HANDLED and await self.messenger_packet(account, identifier, body, send, event):
                    pass
                elif identifier == 100 and logged_in:
                    await send(101, b"")
                elif identifier == 142 and logged_in:
                    completed = [] if self.tutorial_replay else sorted(set(self.tutorial_ids) | set(self.tutorials.ids(account)))
                    await send(143, encode_tutorial_list(completed))
                elif identifier == CS_REQ_TUTORIAL and logged_in:
                    await send(SC_SEND_TUTORIAL, self.tutorials.complete(body, account))
                elif identifier == 288 and logged_in and len(body) == 5 and body[0] == 1:
                    await send(289, body + b"\0")
                elif identifier == 253 and logged_in and body == b"\1\0":
                    await send(254, struct.pack("<HII", 1, 0, 0))
                elif identifier == rings.CS_REQ_COUPLEINFO and logged_in:
                    # Parte del inicio de sesion: las parejas de anillo del jugador y siempre un 00 final.
                    for page in rings.encode_info(self.rings.records_of(account), self.player_name):
                        await send(rings.SC_ANS_COUPLEINFO, page)
                elif identifier == attendance.CS_REQ_STAMP and logged_in:
                    replies = self.attendance.handle_stamp(account, body)
                    for packet in replies:
                        await send(*packet)
                    if not replies:
                        extra = diagnostic_body(identifier, body, in_room)
                        event("unimplemented", identifier=identifier, name=self.records.get(identifier, {}).get("name"), payload_bytes=len(body), **extra)
                elif identifier == CS_REQ_LOGINEVENT and logged_in and not body:
                    await send(SC_ANS_LOGINEVENT, encode_loginevent_none())
                elif identifier == CS_CREATE_ROOM and logged_in and body and len(body) == body[0] + 15:
                    request = decode_create_room_request(body)
                    await leave_room()
                    in_room = True
                    creation = self.characters.get(account)
                    if self.public:
                        # En el servidor privado los slots son para personas, no para bots del anfitrion.
                        bot_settings = {"count": 0}
                    else:
                        try:
                            bot_settings = load_bots(Path(__file__).resolve().parents[1])
                        except (OSError, ValueError, TypeError) as error:
                            event("bots_config_rejected", detail=str(error))
                            bot_settings = {"count": 0}
                    theme_id = self.resolve_room_theme(account, request.music_id)
                    room_session = RoomSession(self.music_catalog, request.mode, character_name=creation[:20] if creation else b"Jugador", level=self.characters.level(account), results=self.results, experience=max(1, self.characters.profile(account)["experience"]), room_name=request.name, password=request.password, theme_id=theme_id, bot_count=bot_settings["count"] if self.room_stage == "full" else 0, bot_profiles=bot_settings.get("profiles"), account=account, songs_path=self.songs_path)
                    seat = make_seat(require_character=False)
                    room = self.rooms.create(room_session, seat)
                    self.event("create_room", room_id=room.id, name=request.name.decode("latin-1"), mode=request.mode, option=request.option, has_password=any(request.password), music_id=request.music_id, theme_id=theme_id)
                    await send(SC_CREATE_ROOM, encode_create_room_result(room.id))
                    self.lobby.set_in_room(account, True)
                    await self.announce_room(send, request, room.id, account, theme_id=theme_id)
                    if self.room_stage == "full" and creation is not None:
                        for response, payload in room_session.bot_join_packets(self.characters.current_appearance(account)):
                            await send(response, payload)
                        if room_session.mode in TEAM_MODES:
                            for response, payload in room_session.assign_teams():
                                await send(response, payload)
                        event("bots_joined", count=room_session.bot_count, behavior="independent", names=[p["name"] for p in room_session.bots.values()])
                    if self.room_stage == "full" and room_session.mode in PAIR_MODES:
                        # Quien crea una sala con parejas empieza en la pareja 1.
                        await send(112, bytes((seat.slot, room_session.teams[seat.slot])))
                    if self.room_stage == "full" and room_session.info() is not None:
                        # El receptor desplaza cancion actual a anterior. Dos sincronizaciones
                        # inicializan ambas y evitan la consulta de MusicTable[-1] en 0x54d954.
                        await send(69, room_session.info())
                        await send(69, room_session.info())
                        event("room_music_initialized", music_id=room_session.song_id)
                    for response, payload in room.slot_packets():
                        await send(response, payload)
                    self.rooms.stop(account, send)
                    await self.rooms.refresh(room)
                elif identifier == rooms.CS_JOIN_ROOM and logged_in:
                    # Entrar en la sala de otro jugador desde la lista, por numero o ingreso rapido.
                    try:
                        room_id, password = rooms.decode_join_request(body)
                        target = self.rooms.get(room_id)
                        if target is None:
                            raise JoinRefused("sala_inexistente", rooms.JOIN_MISSING)
                        if target is room:
                            raise JoinRefused("ya_esta_en_la_sala")
                        new_seat = make_seat()
                        await leave_room()
                        newcomer, announcement = target.join(new_seat, password)
                    except (JoinRefused, ValueError) as error:
                        event("join_refused", room_id=locals().get("room_id"), reason=str(error))
                        await send(rooms.SC_JOIN_ROOM_RESULT, rooms.encode_join_result(getattr(error, "code", rooms.JOIN_ERROR)))
                    else:
                        room, seat, in_room = target, new_seat, True
                        self.lobby.set_in_room(account, True)
                        self.rooms.stop(account, send)
                        # Tras 29 el cliente monta la sala igual que tras crearla (0x00603f39).
                        await send(rooms.SC_JOIN_ROOM_RESULT, rooms.encode_join_result(rooms.JOIN_OK))
                        await room.deliver([seat], newcomer)
                        await room.deliver(room.others(seat), announcement)
                        await self.rooms.refresh(room)
                        event("room_joined", room_id=room.id, slot=seat.slot, players=len(room.seats))
                elif identifier == manito.CS_GENERIC_MANITO and logged_in and len(body) == 5 and body[0] == manito.SEL_QUERY:
                    # Diario (cualquier jugador) o entrada en sala (el propio). El receptor de la sala
                    # ignora el cuerpo; el del diario necesita el medidor real.
                    target = struct.unpack_from("<I", body, 1)[0]
                    if target == account:
                        self.manito.ensure_partner(account)
                    await send(manito.SC_GENERIC_MANITO, manito.encode_gauge(target, self.manito.gauge(target)))
                elif identifier == manito.CS_GENERIC_MANITO and logged_in and len(body) == 2 and body[0] == manito.SEL_CLAIM:
                    level = (self.manito.row(account) or (0, 0, 0))[1]
                    claimed = self.manito.claim(account, body[1])
                    await send(manito.SC_GENERIC_MANITO, manito.encode_claim(claimed and claimed[1]))
                    if claimed:
                        event("manito_reward", account_id=account, beat=claimed[0], level=level)
                        await send(*self.manito_prize(account, level, body[1], claimed[0]))
                elif identifier == couple.CS_SEND_COUPLEJUDGEMENT and room is not None and logged_in and len(body) == 13 and room.session.started and seat.group == 0:
                    # Juego en pareja: cada nota suma al total de quien la toco y al marcador de su
                    # pareja, y llega a toda la sala (tambien a quien la toco: su puntuacion sale del 148).
                    room.note_activity(seat.slot)
                    await room.deliver(room.members(), [(couple.SC_BROADCAST_COUPLEJUDGEMENT, room.session.couple_judgement(seat.slot, body))])
                elif identifier == CS_REQ_ALLWOWCOMBO and logged_in and len(body) == 2 and body[0] in ALLWOW_GRADES:
                    event("song_grade", account_id=account, grade=ALLWOW_GRADES[body[0]], spacebar=body[1], in_room=in_room)
                elif identifier == CS_REQ_VEHICLES and room is not None and logged_in and len(body) == 9 and body[0] in (1, 2):
                    # Montar juntos o ir de la mano (menu de un jugador en la sala): sub 1 enlaza A con B y
                    # sub 2 los suelta. El receptor del 2012 (0x0054322e) busca a los dos por cuenta y se
                    # cuelga si solo uno esta en la sala: se reenvia a todos solo si estan los dos.
                    first, second = struct.unpack_from("<II", body, 1)
                    if (body[0] != 1 or first == account) and room.seat_of(first) is not None and room.seat_of(second) is not None:
                        await room.deliver(room.members(), [(CS_REQ_VEHICLES + 1, bytes(body))])
                    else:
                        event("room_request_rejected", identifier=identifier, detail="jugadores_fuera_de_la_sala")
                elif identifier == CS_REQ_HANDGRIP and logged_in and len(body) == 11 and body[0] in (1, 2):
                    # Ir de la mano en la sala 3D. El 2039 con sub 1 forma la pareja solo si los dos estan en
                    # la sala; con otro sub la deshace sin buscar a nadie (0x0053eb31). Sin el sub 2 la
                    # pareja queda registrada y no deja enlazarse de nuevo.
                    targets = room.members() if room is not None else None
                    if targets is not None:
                        await room.deliver(targets, [(CS_REQ_HANDGRIP + 1, bytes(body))])
                    elif body[0] == 2:
                        await send(CS_REQ_HANDGRIP + 1, bytes(body))
                elif identifier == garden.CS_REQ_FLOWERGARDEN and logged_in and body:
                    # El jardin de flores (y su tienda) se bloquea hasta recibir cualquier 2035 (0x005d566a).
                    for packet in self.gardens.request(account, body):
                        await send(*packet)
                    # Avisos a otros jugadores conectados (ayudantes: sub 13 al dueño, sub 15 al ayudante).
                    pushes, self.gardens.pushes = self.gardens.pushes, []
                    for target, *packet in pushes:
                        await self.push(target, *packet)
                    event("flower_garden", subcommand=body[0])
                elif identifier == garden.CS_ITEM_SELL and logged_in and len(body) == 5 and body[0] == garden.GARDEN_ITEM:
                    for packet in self.gardens.sell(account, body):
                        await send(*packet)
                elif identifier == shop.CS_ITEM_DELETE and logged_in and len(body) == 5:
                    # Borrado directo desde la papelera del inventario (items temporales, repetidos o caducados).
                    packets, detail = shop.delete_item(self.characters, body, account)
                    for packet in packets:
                        await send(*packet)
                    event("item_deleted", **detail)
                elif identifier == shop.CS_ITEM_SELL and logged_in and len(body) == 5:
                    # Venta desde la papelera del inventario de la tienda.
                    reply, detail = shop.sell(self.characters, self.item_prices, body, account)
                    await send(*reply)
                    event("item_sold", **detail)
                elif identifier == CS_DESC_EVENT and logged_in and len(body) >= 2 and body[0] in (0, 1) and body[1] == len(body) - 2 <= 120:
                    # Linea de texto en el chat de los demas: emocion (tipo 0, con los nombres ya puestos) o
                    # felicitacion por un objeto raro (tipo 1). El 99 es u8 longitud | texto (0x0040cdd3) y
                    # el emisor tampoco la pinta por su cuenta.
                    if not self.lobby.allow_chat(account):
                        event("chat_rejected", detail="antispam")
                    elif room is not None:
                        await room.deliver(room.members(), [(CS_DESC_EVENT + 1, bytes(body[1:]))])
                    else:
                        await send(CS_DESC_EVENT + 1, bytes(body[1:]))
                        await self.lobby.broadcast(account, CS_DESC_EVENT + 1, bytes(body[1:]))
                elif identifier == 2009 and room is not None and logged_in and len(body) == 11 and body[:8] == bytes((1, 0, 0, 0, 1, 0, 0, 0)):
                    # Vestidor de la sala: [1][1][3 bytes]. El receptor de 2010 (0x0054583c, selector 1)
                    # lee lo mismo y marca el estado (3 o 4 en el ultimo byte). Sin respuesta la sala se
                    # queda bloqueada (no se puede ni salir); se reenvia a todos para que lo vean igual.
                    await room.deliver(room.members(), [(2010, bytes(body))])
                elif identifier == 47 and room is not None and logged_in and not self.lobby.allow_chat(account):
                    event("chat_rejected", detail="antispam", in_room=True)
                elif room is not None and logged_in and (identifier in (186, 111, 134, 149, 153, 161, 2004, 163, 165, 179, rooms.CS_REQ_MONSTERHUNT, rooms.CS_REQ_BAN, rooms.CS_DUAL_EMOTION, rooms.CS_DUAL_EMOTION_ANSWER, rooms.CS_MULTI_EMOTION, 38, 68, 42, 70, 45, 49, 201, 159, 40, 89, 47, 72, 74, 80, 84, 56, 36, rooms.CS_REQ_SLOT, rooms.CS_REQ_MASTERPOWER) or (identifier == 749 and len(body) == 3 and body[0] == 2)):
                    room_session = room.session
                    try:
                        handled = await room.handle(seat, identifier, body)
                    except ValueError as error:
                        event("room_request_rejected", identifier=identifier, detail=str(error))
                        fallback = [room.info_packet()] if identifier == 38 else ([(69, room_session.info())] if identifier == 68 and room_session.info() is not None else [])
                        await room.deliver([seat], fallback)
                    else:
                        if not handled:
                            event("room_request_rejected", identifier=identifier, detail="Longitud, estado o permiso no admitidos")
                        else:
                            event("room_request_handled", room_id=room.id, identifier=identifier, music_id=room_session.song_id, started=room_session.started, score=room_session.slot_score(seat.slot))
                            if room is not None:
                                await self.rooms.refresh(room)
                elif identifier == 30 and logged_in and not body:
                    # Receptor 0x0053cd59: resultado 1 limpia el estado de sala del cliente.
                    await send(31, b"\x01")
                    await leave_room()
                elif identifier == 47 and logged_in:
                    try:
                        creation = self.characters.get(account)
                        payload = encode_chat(body, creation[:20] if creation else b"Jugador")
                    except ValueError as error:
                        event("chat_rejected", detail=str(error))
                    else:
                        if self.lobby.allow_chat(account):
                            await send(48, payload)
                            delivered = await self.lobby.broadcast(account, 48, payload)
                            event("lobby_chat", recipients=delivered)
                        else:
                            event("chat_rejected", detail="antispam")
                elif identifier == 278 and logged_in:
                    await send(277, b"\0" * 29)
                elif identifier == CS_HOROSCOPE and logged_in and len(body) == 2:
                    # Horoscopo del diario: 299 [1][sangre][signo][u32 corazones] (el texto lo elige el cliente).
                    # Precio: regla propia (el cliente no lo trae).
                    ok = body[0] <= 3 and body[1] <= 11 and self.characters.connection.execute(
                        "UPDATE character_settings SET hearts = hearts - ? WHERE account = ? AND hearts >= ?",
                        (HOROSCOPE_HEARTS, account, HOROSCOPE_HEARTS)).rowcount == 1
                    self.characters.connection.commit()
                    event("horoscope", ok=ok)
                    await send(SC_HOROSCOPE, bytes((1, body[0], body[1])) + struct.pack("<I", self.characters.profile(account)["hearts"]) if ok else b"\x00")
                elif identifier == CS_SN_EMOTION and logged_in and len(body) == 4:
                    # Emocion especial de la sala de espera: gasta el objeto (tipo 8) y la sala ve el efecto.
                    sn = struct.unpack("<I", body)[0]
                    connection = self.characters.connection
                    with connection:
                        row = connection.execute("SELECT uid FROM character_shop_items WHERE account = ? AND item_type = 8 AND item_sn = ? "
                                                 "AND (expires = 0 OR expires > ?) ORDER BY uid LIMIT 1", (account, sn, int(time.time()))).fetchone()
                        if row is not None and room is not None and seat is not None:
                            connection.execute("DELETE FROM character_shop_items WHERE uid = ? AND account = ?", (row[0], account))
                    event("sn_emotion", item_sn=sn, ok=row is not None and room is not None)
                    if row is None or room is None or seat is None:
                        await send(SC_SN_EMOTION, b"\x00")
                    else:
                        await send(128, struct.pack("<BBBI", 1, 1, 8, row[0]))
                        await room.deliver(room.members(), [(SC_SN_EMOTION, struct.pack("<BIII", 1, account, sn, 0))])
                elif identifier == CS_EVENT_REWARD and logged_in and len(body) == 5:
                    # Tienda de evento: no hay eventos activos (nunca se envia 208), asi que falta cantidad (texto 244).
                    await send(SC_EVENT_REWARD, b"\x01")
                elif identifier == 2018 and logged_in and len(body) == 6:
                    # Barra de tiempo de un evento: el boton espera el 2019. 3 = "No es tiempo del evento".
                    await send(2019, bytes((body[5], 3)))
                elif identifier in ranking.HANDLED and logged_in:
                    # Rankings calculados de la base de datos (servidor/juego/ranking.py).
                    for packet in self.rankings.request(identifier, body):
                        await send(*packet)
                elif identifier == 283 and logged_in and body == b"\1":
                    await send(284, b"\1\0\0")
                elif identifier == 283 and logged_in and len(body) == 3 and body[0] == 2:
                    # CS_REQ_BATTLETOURNAMENT: solo tiene sentido en Torneo de batalla (27); fuera de el, solo a quien pide.
                    reply = b"\x02\x01" + body[1:3]
                    if room is not None and room.session.mode == 27:
                        await room.deliver(room.members(), [(284, reply)])
                    else:
                        await send(284, reply)
                elif identifier == 294 and logged_in and body in (b"\0", b"\1"):
                    await send(295, body + b"\0\0")
                elif identifier == CS_REQ_ECONOMIC and logged_in:
                    await send(SC_SEND_ECONOMIC, self.characters.economic(account))
                elif identifier == CS_CHANGE_EQUIPCOMPOSITION and logged_in:
                    # Guardar conjunto: el cliente espera 110 con un byte (1 = aplicado).
                    saved, detail = change_composition(self.characters, body, account)
                    event("equip_composition", ok=saved, **detail)
                    await send(SC_CHANGE_EQUIPCOMPOSITION, encode_equip_composition_result(saved))
                    if saved and room is not None and seat is not None and not room.session.started:
                        # Los demas de la sala ven la ropa nueva (83) y los 34 siguientes la llevan.
                        from servidor.comun.protocol import SC_SEND_CHANGEEQUIP, encode_change_equip
                        from servidor.juego.avatar_inventory import equipped_extra
                        try:
                            seat.appearance = self.characters.current_appearance(account)
                            seat.whole_set, acc_list = equipped_extra(self.characters, account)
                            seat.accessories = tuple(acc_list)
                            change = encode_change_equip(account, seat.name, seat.appearance, seat.whole_set, seat.accessories)
                        except (OSError, ValueError, KeyError) as error:
                            event("change_equip_skipped", detail=str(error))
                        else:
                            await room.deliver(room.others(seat), [(SC_SEND_CHANGEEQUIP, change)])
                elif identifier == CS_REQ_CODYLOAD and logged_in:
                    await send(SC_SEND_CODYLOAD, encode_cody_body(self.characters.cody(account)))
                elif identifier == CS_REQ_CODYUPDATE and logged_in:
                    # El registro no define respuesta para 228: se guarda y no se contesta.
                    try:
                        self.characters.set_cody(decode_cody_update(body), account)
                        event("cody_saved", bytes=len(self.characters.cody(account)))
                    except ValueError as error:
                        event("cody_rejected", detail=str(error))
                elif logged_in and identifier in couple.HANDLED and await self.couple_packet(account, identifier, body, send, event):
                    pass
                elif identifier == CS_REQ_PUZZLE and logged_in and body == b"\x01":
                    await send(SC_SEND_PUZZLE, b"\x01\x00")
                elif identifier == CS_REQUEST_GUILDINFO and logged_in and not body:
                    await send(SC_RESULT_GUILDINFO, encode_guild_info_none())
                elif identifier == CS_MSN_CHARINFO and logged_in and len(body) == 21:
                    # El cliente consulta su propio personaje tras CS_REQUEST_GUILDINFO y no sigue
                    # cargando hasta recibir 554 (receptor 0x005e0e12). Ruta de fallo: completa el paso.
                    _, requested_name = decode_msn_charinfo_request(body)
                    self.event("msn_charinfo", name=requested_name.split(b"\0", 1)[0].decode("latin-1"))
                    target = self.characters.account_by_name(requested_name) or account
                    # Perfil del diario guardado con 555 (descripcion, cumpleaños, fondo, piel y pose).
                    info = messenger.apply_profile(character_info(self.characters, requested_name, target), self.messenger.profile(target))
                    await send(SC_MSN_CHARINFO, fam.apply_charinfo(info, self.fams.tag(target)))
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
                elif identifier == rooms.CS_ROOMLIST_LISTEN and logged_in and room is None:
                    await self.rooms.listen(account, send)
                elif identifier in (rooms.CS_ROOMLIST_LISTEN, 94) and logged_in:
                    await send(rooms.SC_ROOMLIST_RENEW, b"")
                elif identifier == rooms.CS_ROOMLIST_STOP and logged_in:
                    self.rooms.stop(account, send)
                    await send(rooms.SC_ROOMLIST_STOP, b"")
                elif identifier == 0x385:
                    await send(0x386, b"")
                elif identifier == 0x387:
                    break
                elif identifier == shop.CS_ITEM_BUY and logged_in and len(body) == shop.ITEM_BUY_REQUEST_SIZE and body[1] == garden.GARDEN_ITEM:
                    reply, detail = self.gardens.buy(account, body)
                    event("item_buy", **detail)
                    if self.log:
                        shop.append_log(self.log.parent / "compras.log", detail)
                    await send(shop.SC_ITEM_BUY, reply)
                elif identifier == shop.CS_ITEM_BUY and logged_in and len(body) == shop.ITEM_BUY_REQUEST_SIZE and body[1] == shop.COUPLE_ITEM:
                    reply, detail = self.couple_item_buy(account, body)
                    event("item_buy", **detail)
                    if self.log:
                        shop.append_log(self.log.parent / "compras.log", detail)
                    await send(shop.SC_ITEM_BUY, reply)
                elif identifier == shop.CS_ITEM_BUY and logged_in:
                    starter_uids = {uid for uid, _ in body_starter_items(self.characters, account)}
                    reply, detail = shop.buy(self.characters, self.item_prices, body, account)
                    event("item_buy", **detail)
                    if self.log:
                        shop.append_log(self.log.parent / "compras.log", detail)
                    if detail.get('result') == 'comprado' and detail.get('item_type') == 8:
                        # El nuevo cuerpo no puede llegar al inventario sin ropa para su preview.
                        starters = [inventory_record(uid, sn) for uid, sn in body_starter_items(self.characters, account) if uid not in starter_uids]
                        if starters:
                            await send(17, bytes((len(starters),)) + b''.join(starters))
                            event('body_starter_clothing_sent', count=len(starters), avatar_class=detail.get('avatar_class'))
                    await send(shop.SC_ITEM_BUY, reply)
                elif identifier == CS_REQ_QUICKMATCH and logged_in and body:
                    # Partida rapida de la Batalla Fam (servidor/juego/fam_quickmatch.py).
                    sub = body[0]
                    event("quickmatch_request", account_id=account, subcommand=sub)
                    if sub == fam_quickmatch.ROOM and len(body) == 15:
                        channel, room_id = struct.unpack_from("<HI", body, 1)
                        room = self.rooms.get(room_id)
                        master = room.master_seat() if room is not None else None
                        replies = []
                        if master is not None and master.account == account and room.session.mode == 22:
                            # La clave de la sala, no la del paquete (puede traer basura tras el NUL).
                            replies, teams = self.quickmatch.room(account, channel, room_id, room.session.password)
                            if teams:
                                await room.deliver(room.members(), room.fix_teams(teams))
                                event("quickmatch_room", room_id=room_id, teams=teams)
                    else:
                        replies = self.quickmatch.request(account, body)
                    for target, payload in replies:
                        await self.push(target, SC_ANS_QUICKMATCH, payload)
                elif identifier == CS_REQ_INSTANCE and logged_in and len(body) == 9:
                    # 2051 no son instancias: borra una nota del buzon (servidor/juego/mail.py).
                    reply = self.mail.delete_note(account, body)
                    event("note_delete", account_id=account, deleted=reply[1][1] == 1)
                    await send(*reply)
                elif identifier == shop.CS_REQ_USEITEM and logged_in:
                    coupon = self.shouts.coupon(account, self.player_name(account), body)
                    if coupon is not None:
                        # Altavoz pagado con cupon: 184 <sn, alcance, categoria, estilo, len, texto>.
                        packets, everyone, detail = coupon
                        event("megaphone", **detail)
                        for packet in packets:
                            await send(*packet)
                        if everyone is not None:
                            await self.push_all(*everyone)
                    else:
                        packets, detail = shop.use_item(self.characters, body, account, mail=self.mail)
                        event("item_use", **detail)
                        for packet in packets:
                            await send(*packet)
                        if seat is not None and room is not None and detail.get("result") == "usado" and "action" in detail:
                            seat.titles, seat.keep_title = self.characters.titles(account)
                            # El 34 actualizado para que el resto de la sala vea los titulos nuevos.
                            await room.deliver(room.members(), rooms.Room.player_packets(seat)[:1])
                elif identifier == attendance.CS_REQ_ATTENDANCE and logged_in:
                    replies = self.attendance.handle_event(account, body)
                    for packet in replies:
                        await send(*packet)
                    if not replies:
                        extra = diagnostic_body(identifier, body, in_room)
                        event("unimplemented", identifier=identifier, name=self.records.get(identifier, {}).get("name"), payload_bytes=len(body), **extra)
                elif logged_in and lobby_reply(identifier, body) is not None:
                    await send(*lobby_reply(identifier, body))
                elif logged_in and is_notice(identifier, body):
                    pass
                else:
                    extra = diagnostic_body(identifier, body, in_room)
                    event("unimplemented", identifier=identifier, name=self.records.get(identifier, {}).get("name"), payload_bytes=len(body), **extra, subcommand=body[0] if identifier == 294 and body else None)
        except (asyncio.IncompleteReadError, ConnectionError) as error:
            event("disconnected", reason=type(error).__name__, last_received=last_received, last_sent=last_sent, in_room=in_room)
        except (ValueError, KeyError, TimeoutError) as error:
            event("protocol_error", detail=str(error), traceback=traceback.format_exc(), last_received=last_received, last_sent=last_sent)
        except Exception as error:
            event("server_error", detail=str(error), traceback=traceback.format_exc(), last_received=last_received, last_sent=last_sent)
        finally:
            self.rooms.stop(account, send)
            try:
                await leave_room()
            except Exception as error:
                event("room_cleanup_failed", detail=str(error))
            if account is not None and self.online.get(account) is writer:
                del self.online[account]
                if self.public and logged_in and writer.get_extra_info("sockname")[1] == self.game_port:
                    # El cliente vuelve a entrar al game server al cambiar de canal: la sesion de su IP
                    # sigue valida unos minutos despues de cada desconexion.
                    try:
                        self.accounts.refresh_session(account, ip, self.config["session_ttl_s"])
                    except Exception as error:
                        event("session_refresh_failed", detail=str(error))
            if account is not None:
                if logged_in and self.lobby.members.get(account) is not None and self.lobby.members[account].send is send:
                    try:
                        await self.fam_presence(account, fam.OFFLINE)
                        await self.messenger_logout(account)
                    except Exception as error:
                        event("msn_logout_failed", detail=str(error))
                self.lobby.leave(account, send)
            if bot_task is not None:
                bot_task.cancel()
                await bot_task
            event("connection_closed", last_received=last_received, last_sent=last_sent, in_room=in_room)
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), 5)
            except (ConnectionError, asyncio.TimeoutError):
                writer.transport.abort()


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
    config, accounts, bind = None, None, "127.0.0.1"
    if args.config:
        from servidor.comun.server_config import load
        from servidor.login.accounts import AccountStore
        config = load(args.config)
        if config["mode"] == "public":
            bind = config["bind_address"]
            args.port, args.game_port, args.bkg_port = config["login_port"], config["game_port"], config["bkg_port"]
            args.database = config["characters_database"]
            args.database.parent.mkdir(parents=True, exist_ok=True)
            accounts = AccountStore(config["accounts_database"], config["password_transform"])
            # La musica nunca se sirve a Internet: cada jugador usa su copia local en 127.0.0.1.
            bkg_hosts = (f"127.0.0.1:{args.bkg_port}",)
        else:
            config = None
    implementation = LabServer(args.registry, args.game_port, args.log, args.database, args.layout, bkg_hosts, TUTORIAL_CLEARED_IDS if args.tutorials == "skip" else (), music_catalog, room_stage=args.room_stage, room_theme=args.room_theme, tutorial_replay=args.tutorials == "replay", config=config, accounts=accounts)
    ports = {"both": (args.port, args.game_port), "login": (args.port,), "game": (args.game_port,)}[args.role]
    servers = []
    from servidor.comun import backups
    from servidor.comun.server_config import DEFAULTS as CONFIG_DEFAULTS
    settings = config or CONFIG_DEFAULTS
    backup_folder = Path(args.database).parent / "backups"
    databases = [("personajes", implementation.characters.connection)] + ([("cuentas", accounts.connection)] if accounts is not None else [])

    def make_backups(reason):
        for name, connection in databases:
            try:
                path = backups.backup(connection, backup_folder, name, settings["backup_keep"])
                implementation.event("backup", database=name, reason=reason, file=path.name)
            except (sqlite3.Error, OSError, ValueError) as error:
                implementation.event("backup_failed", database=name, reason=reason, detail=str(error))

    async def periodic_backups():
        while True:
            await asyncio.sleep(settings["backup_interval_s"])
            make_backups("periodica")

    make_backups("arranque")
    backup_task = asyncio.create_task(periodic_backups())
    try:
        if args.media_root and args.role != "login":
            bkg = BkgHttpServer(args.media_root, implementation.event)
            http_server = await asyncio.start_server(bkg.handle, "127.0.0.1", args.bkg_port)
            servers.append(http_server)
            implementation.event("listening", address="127.0.0.1", port=args.bkg_port, scope="bkg-http", directory=str(bkg.directory), exists=bkg.directory.is_dir())
        if config is not None and args.role != "game":
            # Puerta de tickets: el cliente de laboratorio solo envia un ID, asi que el lanzador
            # consigue antes un ticket (usuario y contraseña del servidor, o pase de Cuenta Eñeños).
            from servidor.login.enenos_canje import CanjeServer, load_keys
            keys = {}
            if config["auth"] == "enenos":
                try:
                    keys = load_keys(config["enenos_jwks"])
                except (OSError, ValueError, KeyError) as error:
                    raise SystemExit(f"Cuenta Eñeños: no se pudo leer la clave pública del portero ({config['enenos_jwks']}): {error}")
            canje = CanjeServer(config, accounts, keys, implementation.event)
            servers.append(await asyncio.start_server(canje.handle, bind, config["canje_port"], limit=16384))
            implementation.event("listening", address=bind, port=config["canje_port"], scope="tickets", auth=config["auth"], keys=len(keys))
        for port in dict.fromkeys(ports):
            server = await asyncio.start_server(implementation.handle, bind, port)
            servers.append(server)
            scope = ("login-server" if port == args.port else "game-server") if implementation.public else "prototype-character-bootstrap"
            implementation.event("listening", address=bind, port=port, scope=scope, build=BUILD, log_bodies=os.environ.get("LOVERITMO_LOG_BODIES") == "1")
        await asyncio.gather(*(server.serve_forever() for server in servers))
    finally:
        for server in servers:
            server.close()
            await server.wait_closed()
        backup_task.cancel()
        make_backups("cierre")
        implementation.characters.close()
        implementation.tutorials.close()
        implementation.results.close()
        if accounts is not None:
            accounts.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=16101)
    parser.add_argument("--game-port", type=int, default=16102)
    parser.add_argument("--registry", type=Path, default=Path(__file__).resolve().parent / "packet_contracts.json")
    parser.add_argument("--log", type=Path)
    parser.add_argument("--database", type=Path, default=Path(__file__).resolve().parents[1] / "data" / "characters.sqlite")
    parser.add_argument("--music-catalog", type=Path, default=Path(__file__).resolve().parents[1] / "data" / "music-catalog.json", help="Claves y cabeceras binarias de los recursos de musica del laboratorio")
    parser.add_argument("--media-root", type=Path, default=os.environ.get("LOVERITMO_MEDIA_ROOT") or None, help="MediaPath del cliente original; activa el servidor HTTP de musica (/BKG/<archivo>.snb)")
    parser.add_argument("--tutorials", choices=("skip", "pending", "replay"), default="skip", help="skip: manda los tutoriales como completados; pending: lista vacia (el cliente arranca la mision de tutorial)")
    parser.add_argument("--bkg-port", type=int, default=16180)
    parser.add_argument("--layout", type=parse_channel_layout, default=os.environ.get("LOVERITMO_LAYOUT") or None, help="categoria:cantidad separadas por coma (ej. 1:1,2:2) o 'all' para probar las categorias 1..20")
    parser.add_argument("--room-stage", choices=("info", "full"), default=os.environ.get("LOVERITMO_ROOM_STAGE") or "full", help="full: sala con jugador, duenio y configuracion musical; info: solo informacion basica para diagnostico")
    parser.add_argument("--room-theme", type=int, default=int(os.environ["LOVERITMO_ROOM_THEME"]) if os.environ.get("LOVERITMO_ROOM_THEME", "").isdigit() else None, help="Identificador (WaitingRoomThemeTable) que se envia en SC_SEND_ROOMINFO; consulta los validos con dump_room_themes.py")
    parser.add_argument("--config", type=Path, help="server.json del servidor privado (mode public: cuentas reales y escucha en bind_address)")
    parser.add_argument("--role", choices=("both", "login", "game"), default="both", help="Puertos a abrir en este proceso: login server, game server o ambos")
    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
