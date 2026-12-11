"""Caja de la suerte de la sala de espera (2004/2005).

Solo la sala de espera (CGameStage_WaitingRoom_Renew) escucha el 2005 (0x0053ae07). Subcomandos:
  1 a b c   aparece la caja (CRndInstantObject_DefaultLuckyBox, 0x0059087f). a = clase: 0 normal y
            1 la grande, que ademas dice HUGELUCK_CREATION en el chat. b = numero de caja, que el
            ganador devuelve en el 2004 sub 4. c = premio, que decide el texto al abrirla (0x0059044e):
            0 BEAT_GET, 1 u 8 ITEM_GET, 10 HEART_GET y 101 EXP_GET; la grande siempre HEART_GET.
  2 x y     con y = 0 la caja se va (HUGELUCK_DISAPPEAR si x = 1). El byte de estado de la sala queda
            en 2, asi que al volver a la sala no se vuelve a crear (0x00545325); con y != 0 solo pasa eso.
  3 u32     cuenta del ganador: todos ven la animacion (0x00590c5f) y la caja desaparece sola. Si la
            cuenta es la mia ([0xd5c640]+0xa5) mando 2004 <4, b>.
  4 r       con r = 1 se muestra el texto del premio.
El cliente manda 2004 <3> una sola vez por caja al pulsarla (0x005900fc).

El juego no dice cuando aparece ni que da: las reglas de abajo son propias. Beat y corazones se pagan
con el 136; la experiencia con el 254 SC_ANS_GENERICINFO sub 5 <u16 5 | u32 cuenta | u32 exp>, que la
sala de espera suma y con la que recalcula el nivel (0x00533c02). Los objetos dependen de la caja
aleatoria, que esta sin decidir.
"""
import random
import struct

CS_LUCKY_BOX, SC_LUCKY_BOX = 2004, 2005
APPEAR, LEAVE, WINNER, OPENED = 1, 2, 3, 4
CLICK, OPEN = 3, 4
KIND_BEAT, KIND_HEART, KIND_EXP = 0, 10, 101

# Reglas propias.
LUCKY_MIN_S, LUCKY_MAX_S = 240.0, 600.0   # espera entre cajas en una sala de espera con gente
LUCKY_LIFE_S = 60.0                       # si nadie la pulsa, se va pasado este tiempo
HUGE_CHANCE = 0.1                         # probabilidad de la caja grande
PRIZES = {KIND_BEAT: (300, 0, 0), KIND_HEART: (0, 3, 0), KIND_EXP: (0, 0, 100)}   # (Beat, corazones, exp)
HUGE_PRIZE = (0, 10, 0)


class LuckyBox:
    def __init__(self, rng=random):
        self.rng = rng
        self.box = None
        self.serial = 0

    def appear(self):
        """Saca una caja nueva y devuelve el 2005 sub 1 para toda la sala."""
        self.serial = self.serial % 255 + 1
        huge = self.rng.random() < HUGE_CHANCE
        kind = KIND_HEART if huge else self.rng.choice((KIND_BEAT, KIND_HEART, KIND_EXP))
        self.box = {"huge": huge, "id": self.serial, "kind": kind, "winner": None}
        return self.shown()

    def shown(self):
        """El 2005 sub 1 de la caja que sigue esperando (para quien entra en la sala), o None."""
        box = self.box
        if box is None or box["winner"] is not None:
            return None
        return SC_LUCKY_BOX, bytes((APPEAR, int(box["huge"]), box["id"], box["kind"]))

    def vanish(self):
        """Quita la caja. Si nadie la pulso se ve irse; si ya tenia ganador solo se limpia el estado."""
        box, self.box = self.box, None
        if box is None:
            return None
        if box["winner"] is None:
            return SC_LUCKY_BOX, bytes((LEAVE, int(box["huge"]), 0))
        return SC_LUCKY_BOX, bytes((LEAVE, 0, 1))

    def click(self, account):
        """2004 <3>: el primero que la pulsa se la queda. Devuelve el 2005 sub 3 para todos, o None."""
        box = self.box
        if box is None or box["winner"] is not None:
            return None
        box["winner"] = account
        return SC_LUCKY_BOX, bytes((WINNER,)) + struct.pack("<I", account)

    def open(self, account, box_id):
        """2004 <4, b> del ganador: ((Beat, corazones, exp), 2005 sub 4 para el, 2005 sub 2 para todos), o None."""
        box = self.box
        if box is None or box["winner"] != account or box["id"] != box_id:
            return None
        self.box = None
        prize = HUGE_PRIZE if box["huge"] else PRIZES[box["kind"]]
        return prize, (SC_LUCKY_BOX, bytes((OPENED, 1))), (SC_LUCKY_BOX, bytes((LEAVE, 0, 1)))
