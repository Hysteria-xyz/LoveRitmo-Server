"""Amigo secreto (Manito): paquetes 292 CS_GENERIC_MANITO / 293 SC_GENERIC_MANITO.

Leido de LoveRitmo.exe (9-dic-2026):

  292 selector 1  [01, u32 cuenta]  el diario (panel UIContents_ConnetGage, 0x00671fc4) o la sala al
                                    entrar (0x0054412a). La cuenta es la del diario que se mira.
  292 selector 2  [02, u8 eleccion] boton "recoger premio" (0x00672024): 0 en niveles 1-4; en nivel 5
                                    el id 1..10 elegido en CUIContentManitRewardSelectItem.
  292 selector 5  [05]              inicio de partida en la sala (0x0053e480); no espera respuesta.

  293 selector 1  [01, u32 cuenta, u8 oculto, u8 nivel, u16 actual, u16 maximo]  receptor 0x005e9346.
                  La cuenta debe repetir la pedida. oculto != 0 deja el medidor en blanco. El boton
                  se activa solo con actual == maximo y nivel 1-5. maximo debe ser >= 1.
  293 selector 2  [02, u8 resultado, u8 nivel, u16 actual, u16 maximo]  1 = premio entregado
                  (popup UIPopupManitoRewardMsgBox); otro valor solo desbloquea el panel.
  293 selector 3  [03, u8 tipo, u16 puntos, u16 exp, u16 beat]  receptor 0x0085f951, en la partida:
                  tipo 0 con puntos muestra "Manito point"; tipo 1 muestra la bonificacion.

El cliente nunca recibe quien es el amigo secreto de quien: eso solo lo sabe el servidor. Reglas de
este servidor (las originales no se conocen):
  - Al consultar tu propio diario por primera vez se te empareja, en secreto y de forma mutua, con
    otro jugador que tenga personaje y no tenga amigo secreto. Sin candidatos, el medidor sale vacio.
  - Cada partida terminada en la misma sala que tu amigo secreto suma POINTS_PER_GAME puntos.
  - Con el medidor lleno, el boton entrega el premio por correo (el aviso del cliente,
    manito_success_popup.png, dice que lo revises) y sube de nivel; en el nivel 5 se reinicia el
    medidor. Niveles 1-4: oro (beat) en un correo. Nivel 5: el accesorio FootHold elegido
    (Manito_Reward.slk solo trae imagenes; ItemTable_Acc SN 1453-1462 chico, 1463-1472 chica), un mes.
"""
import random
import struct

CS_GENERIC_MANITO = 292
SC_GENERIC_MANITO = 293
SEL_QUERY, SEL_CLAIM, SEL_GAME_POINTS, SEL_GAME_START = 1, 2, 3, 5
MAX_LEVEL = 5
POINTS_PER_GAME = 10
REWARD_CHOICES = range(1, 11)


def points_needed(level):
    """Puntos para llenar el medidor del nivel 1..5 (3, 4, 5, 6 y 7 partidas)."""
    return POINTS_PER_GAME * (level + 2)


def reward_beat(level):
    return 1000 * level


# Nivel 5: accesorio (tipo 7) FootHold<eleccion>, con el SN del genero del personaje. Solo se vende por
# dia, semana o mes (A|B|C): se entrega por un mes.
REWARD_KIND, REWARD_DURATION = 7, 3


def reward_sn(choice, female):
    return (1462 if female else 1452) + choice


class ManitoStore:
    def __init__(self, connection):
        self.connection = connection
        with self.connection:
            self.connection.execute("""CREATE TABLE IF NOT EXISTS manito (
                account INTEGER PRIMARY KEY, partner INTEGER NOT NULL, level INTEGER NOT NULL DEFAULT 1,
                points INTEGER NOT NULL DEFAULT 0)""")

    def row(self, account):
        return self.connection.execute("SELECT partner, level, points FROM manito WHERE account = ?", (account,)).fetchone()

    def partner(self, account):
        row = self.row(account)
        return row[0] if row else None

    def ensure_partner(self, account, rng=random):
        """Empareja a la cuenta si aun no tiene amigo secreto. Devuelve el compañero o None."""
        row = self.row(account)
        if row is not None:
            return row[0]
        has_character = self.connection.execute("SELECT 1 FROM characters WHERE account = ?", (account,)).fetchone()
        if not has_character:
            return None
        candidates = [r[0] for r in self.connection.execute(
            "SELECT account FROM characters WHERE account != ? AND account NOT IN (SELECT account FROM manito)", (account,))]
        if not candidates:
            return None
        partner = rng.choice(candidates)
        with self.connection:
            self.connection.execute("INSERT INTO manito(account, partner) VALUES (?, ?)", (account, partner))
            self.connection.execute("INSERT INTO manito(account, partner) VALUES (?, ?)", (partner, account))
        return partner

    def gauge(self, account):
        """(oculto, nivel, actual, maximo) para el medidor del diario."""
        row = self.row(account)
        if row is None:
            return 1, 0, 0, 1
        _partner, level, points = row
        return 0, level, points, points_needed(level)

    def add_game_points(self, account):
        """Suma los puntos de una partida jugada junto al amigo secreto; devuelve los sumados."""
        row = self.row(account)
        if row is None:
            return 0
        _partner, level, points = row
        gained = min(POINTS_PER_GAME, points_needed(level) - points)
        if gained > 0:
            with self.connection:
                self.connection.execute("UPDATE manito SET points = points + ? WHERE account = ?", (gained, account))
        return max(0, gained)

    def claim(self, account, choice):
        """Cobra el medidor lleno. Devuelve (beat ganado, nuevo estado) o None si no corresponde."""
        row = self.row(account)
        if row is None:
            return None
        _partner, level, points = row
        if not 1 <= level <= MAX_LEVEL or points != points_needed(level):
            return None
        if (level == MAX_LEVEL) != (choice in REWARD_CHOICES) or (level < MAX_LEVEL and choice != 0):
            return None
        new_level = min(level + 1, MAX_LEVEL)
        with self.connection:
            self.connection.execute("UPDATE manito SET level = ?, points = 0 WHERE account = ?", (new_level, account))
        return reward_beat(level), (0, new_level, 0, points_needed(new_level))


def encode_gauge(account, gauge):
    hidden, level, current, maximum = gauge
    return struct.pack("<BIBBHH", SEL_QUERY, account, hidden, level, current, maximum)


def encode_claim(state):
    if state is None:
        return bytes((SEL_CLAIM, 0))
    _hidden, level, current, maximum = state
    return struct.pack("<BBBHH", SEL_CLAIM, 1, level, current, maximum)


def encode_game_points(points):
    return struct.pack("<BBHHH", SEL_GAME_POINTS, 0, points, 0, 0)
