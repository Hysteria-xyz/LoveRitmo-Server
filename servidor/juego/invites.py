"""Invitaciones a sala (544..549), recuperadas del cliente.

  544 CS_REQ_INVITE      <I        quien invita: cuenta invitada (popup Invitar de la sala, o Comunidad).
  545 SC_REQ_INVITE      <I20sII   al invitado (receptor 0x005cb458): ficha (se devuelve en 546; se usa
                                   la cuenta de quien invita), nombre de quien invita, canal y sala. El
                                   canal debe estar en la lista de servidores (4); si no es el actual, el
                                   cliente cambia de canal. Fuera del lobby contesta 546 con 3 sin popup.
  546 CS_SEND_INVITE     <IB       respuesta del invitado: ficha y 1 acepta, 2 rechaza, 3 no puede.
  547 SC_SEND_INVITE     <I20sB    a quien invita (receptor 0x005c8e16): solo una linea en el chat de la
                                   sala (2 rechazada; 3 no se puede invitar). 1 no muestra nada.
  548 CS_SEND_INVITEINFO <I        el invitado, tras aceptar: numero de sala.
  549 SC_SEND_INVITEINFO <BB8s     resultado (0 = ya no se puede, aviso MSN_NOINIVTE), byte sin uso y
                                   contraseña de la sala. Con resultado distinto de 0 el cliente manda
                                   el 27 de unirse por si mismo con esa contraseña.
"""
import struct
import time

CS_REQ_INVITE, SC_REQ_INVITE = 544, 545
CS_SEND_INVITE, SC_SEND_INVITE = 546, 547
CS_SEND_INVITEINFO, SC_SEND_INVITEINFO = 548, 549
ACCEPTED, REFUSED, UNAVAILABLE = 1, 2, 3
TIMEOUT_S = 30.0


def _name(name):
    return bytes(name).split(b"\0", 1)[0][:19]


def encode_request(inviter, inviter_name, channel, room_id):
    return struct.pack("<I20sII", inviter, _name(inviter_name), channel, room_id)


def encode_result(name, code):
    return struct.pack("<I20sB", 0, _name(name), code)


def encode_info(password=None):
    """549: con contraseña (bytes de 8) se puede entrar; None = la invitacion ya no vale."""
    if password is None:
        return struct.pack("<BB8s", 0, 0, b"")
    return struct.pack("<BB8s", 1, 0, bytes(password)[:8])


class Invites:
    """Una invitacion pendiente por invitado: (quien invita, sala, caduca)."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.pending = {}

    def offer(self, target, inviter, room_id):
        self.pending[target] = (inviter, room_id, self.clock() + TIMEOUT_S)

    def get(self, target):
        entry = self.pending.get(target)
        if entry is None or entry[2] < self.clock():
            self.pending.pop(target, None)
            return None
        return entry[:2]

    def cancel(self, target):
        self.pending.pop(target, None)
