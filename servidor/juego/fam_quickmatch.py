"""Partida rapida de la Batalla Fam (2040 CS_REQ_QUICKMATCH -> 2041 SC_ANS_QUICKMATCH).

Cada 2041 lo leen a la vez el receptor general (CCommonEvent_SC_ANS_QUICKMATCH, 0x00466116: subs 2, 3,
4, 5, 7, 8 y 9) y la ventana que hizo la peticion (subs 1, 2, 5 y 6), asi que un mismo paquete sirve
para quien pide y para los demas miembros. Cliente -> servidor:
  1           abrir la ventana (0x005d380c) -> 01 | res | [u8 n | n x u32 registrados | u8 m | m x u32 elegibles]
  2 N ids     registrar N (2..4) jugadores, el primero quien pide (0x005d3058) -> 02 | res | [char20 lider]
  4 c s k     el creador ya tiene la sala: u16 canal | u32 sala | char[8] clave (0x005c87b0)
  5           cancelar (0x005d3461) -> 05 | res | [u32 quien cancela]
  6           sondeo cada 10 s tras registrarse (0x005d3b4c) -> 06 | r (0 = sigue en cola, 1 = ya no)
  7           el creador no pudo pasar al canal Fam porque esta lleno (0x005d38f4)
  9 id nombre un invitado ya tenia otra partida pendiente (0x0046672e) -> 09 01 nombre al creador
Servidor -> cliente sin peticion: 03 01 al creador (aviso de 10 s y crea la sala de modo 22 con clave
en un canal de categoria 12 "Fam batalla"), 04 01 | u32 creador | u16 canal | u32 sala | char[8] clave a
los demas (aviso de 10 s y entran con el 27), 07 01 canal lleno y 08 (el creador se fue: vuelven a sondear).
Detalle en analisis/paquetes/fam_quickmatch.md.

Reglas propias: puede registrar cualquier miembro; se emparejan dos Fam distintas con el mismo numero
de jugadores, por orden de llegada, y crea la sala quien registro primero. Si el creador no la crea en
WAIT_ROOM_S, la otra Fam vuelve a la cola.
"""
import struct
import time

CS_REQ_QUICKMATCH, SC_ANS_QUICKMATCH = 2040, 2041
INFO, REGISTER, CREATE, ROOM, CANCEL, POLL, FULL, CREATOR_OUT, DUPLICATE = 1, 2, 3, 4, 5, 6, 7, 8, 9
SIZES = (2, 3, 4)
NAME = 20
WAIT_ROOM_S = 60.0


def name_field(name):
    return bytes(name)[:NAME - 1].ljust(NAME, b"\0")


class FamQuickMatch:
    def __init__(self, fams, online, clock=time.monotonic):
        self.fams = fams          # FamStore: fam_of, membership, accounts, name_of
        self.online = online      # online(cuenta) -> bool
        self.clock = clock
        self.queue = []           # registros en cola, por orden de llegada
        self.matches = []         # emparejados esperando a que el creador cree la sala

    # --- consulta -------------------------------------------------------------------------------
    def registration_of(self, account):
        for entry in self.queue:
            if account in entry["ids"]:
                return entry
        for match in self.matches:
            for entry in match["regs"]:
                if account in entry["ids"]:
                    return entry
        return None

    def busy(self, account):
        return self.registration_of(account) is not None

    # --- peticiones -----------------------------------------------------------------------------
    def request(self, account, body):
        """Devuelve [(cuenta, cuerpo del 2041)]. El sub 4 lo atiende room(), que necesita la sala."""
        out = self.expire()
        if not body:
            return out
        sub = body[0]
        if sub == INFO:
            return out + [(account, self.info(account))]
        if sub == REGISTER:
            return out + self.register(account, body)
        if sub == POLL:
            entry = self.registration_of(account)
            return out + [(account, bytes((POLL, 0 if entry is not None and entry in self.queue else 1)))]
        if sub == CANCEL:
            return out + self.cancel(account)
        if sub == FULL:
            return out + self.full(account)
        if sub == DUPLICATE and len(body) == 1 + 4 + NAME:
            creator, = struct.unpack_from("<I", body, 1)
            match = next((m for m in self.matches if m["creator"] == creator), None)
            if match is not None:
                for entry in match["regs"]:
                    if account in entry["ids"]:
                        entry["ids"].remove(account)
            return out + [(creator, bytes((DUPLICATE, 1)) + name_field(self.fams.name_of(account)))]
        return out

    def info(self, account):
        member = self.fams.membership(account)
        if member is None:
            return bytes((INFO, 0))
        entry = self.registration_of(account)
        registered = entry["ids"] if entry is not None else []
        eligible = [a for a in self.fams.accounts(member["fam"]) if a != account and self.online(a) and not self.busy(a)]
        return (bytes((INFO, 1, len(registered))) + b"".join(struct.pack("<I", a) for a in registered)
                + bytes((len(eligible),)) + b"".join(struct.pack("<I", a) for a in eligible))

    def register(self, account, body):
        refused = [(account, bytes((REGISTER, 0)))]
        if len(body) < 2 or body[1] not in SIZES or len(body) != 2 + 4 * body[1]:
            return refused
        ids = list(struct.unpack_from(f"<{body[1]}I", body, 2))
        member = self.fams.membership(account)
        if member is None or ids[0] != account or len(set(ids)) != len(ids):
            return refused
        fam_id = member["fam"]
        team = set(self.fams.accounts(fam_id))
        if any(a not in team or not self.online(a) or self.busy(a) for a in ids):
            return refused
        if any(e["fam"] == fam_id for e in self.queue) or any(e["fam"] == fam_id for m in self.matches for e in m["regs"]):
            return refused
        entry = {"fam": fam_id, "leader": account, "ids": ids, "size": len(ids), "seen": self.clock()}
        self.queue.append(entry)
        registered = bytes((REGISTER, 1)) + name_field(self.fams.name_of(account))
        return [(a, registered) for a in ids] + self.pair()

    def pair(self):
        """Empareja dos Fam distintas con el mismo numero de jugadores: 03 01 al creador."""
        for i, first in enumerate(self.queue):
            second = next((e for e in self.queue[i + 1:] if e["size"] == first["size"] and e["fam"] != first["fam"]), None)
            if second is not None:
                self.queue.remove(first)
                self.queue.remove(second)
                self.matches.append({"regs": [first, second], "creator": first["leader"], "since": self.clock()})
                return [(first["leader"], bytes((CREATE, 1)))]
        return []

    def cancel(self, account):
        entry = next((e for e in self.queue if account in e["ids"]), None)
        if entry is None:
            return [(account, bytes((CANCEL, 0)))]
        self.queue.remove(entry)
        cancelled = bytes((CANCEL, 1)) + struct.pack("<I", account)
        return [(a, cancelled) for a in entry["ids"]]

    def room(self, account, channel, room_id, key):
        """Sub 4 del creador: ([(cuenta, 04 01 ...)] para los demas, {cuenta: equipo}) con su Fam en el
        equipo 1 y la otra en el 2; ([], None) si no iba a crear ninguna sala."""
        match = next((m for m in self.matches if m["creator"] == account), None)
        if match is None:
            return [], None
        self.matches.remove(match)
        mine, rival = match["regs"]
        teams = {**{a: 1 for a in mine["ids"]}, **{a: 2 for a in rival["ids"]}}
        packet = bytes((ROOM, 1)) + struct.pack("<IHI", account, channel, room_id) + bytes(key)[:8].ljust(8, b"\0")
        return [(a, packet) for a in teams if a != account], teams

    def full(self, account):
        match = next((m for m in self.matches if m["creator"] == account), None)
        if match is None:
            return []
        self.matches.remove(match)
        return [(a, bytes((FULL, 1))) for entry in match["regs"] for a in entry["ids"] if a != account]

    def abandon(self, match):
        """El creador no creo la sala: su Fam sale (05 01 con su cuenta) y la otra vuelve a la cola (08)."""
        self.matches.remove(match)
        mine, rival = match["regs"]
        out = [(a, bytes((CANCEL, 1)) + struct.pack("<I", match["creator"])) for a in mine["ids"]]
        rival["seen"] = self.clock()
        self.queue.insert(0, rival)
        return out + [(a, bytes((CREATOR_OUT,))) for a in rival["ids"]] + self.pair()

    def expire(self):
        """Para cambiar de canal el cliente se desconecta y vuelve a entrar, asi que una desconexion no
        cancela nada: el creador que no crea la sala en WAIT_ROOM_S la pierde, y sale de la cola el
        registro cuyo lider lleva ese tiempo sin conexion."""
        now, out = self.clock(), []
        for match in [m for m in self.matches if now - m["since"] > WAIT_ROOM_S]:
            out += self.abandon(match)
        for entry in list(self.queue):
            if self.online(entry["leader"]):
                entry["seen"] = now
            elif now - entry["seen"] > WAIT_ROOM_S:
                self.queue.remove(entry)
        return out
