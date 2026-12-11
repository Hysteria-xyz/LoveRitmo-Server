"""Extras de boda por 272/273 (analisis en analisis/paquetes/eventos_y_boda.md). Solo para casados.

  - Historia de amor: 0x97 [97][u32 historia][u32 incremento] -> [97][u32 historia][u32 cuenta];
    0x98 [98] -> [98][1][u32 historia siguiente][u32 0][u8 1] o [98][0] si aun no se cumple.
  - Historia de boda: 0xaa [aa][u32 historia][u32 valor] -> [aa][1][u32 historia][u32 progreso];
    0xab [ab][u32 historia] -> [ab][1][u32 historia siguiente][u32 0] (el boton se envia una sola vez).
  - Recompensas (tablas del cliente en wedding_tables.json): tipo 101 = EXP de boda; los objetos van
    por correo (los de pareja, tipo 11, al inventario de pareja).
  - Nivel de boda (1..25, wedding_level) por EXP de boda; el anillo (273/5 byte 40) es el maximo que
    permite el nivel. No hay paquete propio: se ve al abrir otra vez el diario.
  - Arbol del amor: no hay agua del amor en la tienda, asi que 0xa1 da un inventario vacio y 0xa2, 0xa3
    y 0xa4 contestan que no (sin respuesta la ventana se queda esperando).
  - Recuerdo infinito: 0xa5 [a5][u32 uid] gasta el objeto 357 y deja ese objeto sin caducidad.
"""
import json
import struct
import time
from pathlib import Path

SEL_LOVE_STORY, SEL_LOVE_STORY_REWARD = 0x97, 0x98
SEL_WATER_INVENTORY, SEL_TREE_START, SEL_TREE_END, SEL_TREE_REWARD = 0xA1, 0xA2, 0xA3, 0xA4
SEL_INFINITE_MEMORY = 0xA5
SEL_STORY, SEL_STORY_REWARD = 0xAA, 0xAB
SELECTORS = {SEL_LOVE_STORY, SEL_LOVE_STORY_REWARD, SEL_WATER_INVENTORY, SEL_TREE_START, SEL_TREE_END,
             SEL_TREE_REWARD, SEL_INFINITE_MEMORY, SEL_STORY, SEL_STORY_REWARD}
TREE_LEVEL_ERROR = 3
INFINITE_MEMORY_SN = 357
EXP_TYPE = 101
COUPLE_ITEM = 11
GENERAL_ITEM = 8

_table = json.loads(Path(__file__).with_name("wedding_tables.json").read_text(encoding="utf-8"))
LOVE_STORY = _table["love_story"]
WEDDING_STORY = _table["wedding_story"]
LEVELS = _table["levels"]
COLUMNS = ("wedding_exp", "love_idx", "love_count", "love_done", "story_idx", "story_progress", "story_done")


def wedding_level(exp):
    level = 1
    for number, row in enumerate(LEVELS, 1):
        if exp >= row["exp"]:
            level = number
    return level


def ring(exp):
    return LEVELS[wedding_level(exp) - 1]["ring"]


class WeddingExtras:
    def __init__(self, couples, characters, mail=None, gender=None, clock=time.time):
        self.couples = couples
        self.characters = characters
        self.mail = mail
        self.gender = gender or (lambda account: "Male")
        self.clock = clock
        self.connection = couples.connection
        with self.connection:
            columns = {row[1] for row in self.connection.execute("PRAGMA table_info(couples)")}
            for column in COLUMNS:
                if column not in columns:
                    default = 1 if column in ("love_idx", "story_idx") else 0
                    self.connection.execute(f"ALTER TABLE couples ADD COLUMN {column} INTEGER NOT NULL DEFAULT {default}")

    def state(self, account):
        couple = self.couples.couple_of(account)
        if couple is None or not couple.get("married"):
            return None
        row = self.connection.execute(f"SELECT {', '.join(COLUMNS)} FROM couples WHERE idx = ?", (couple["idx"],)).fetchone()
        return dict(couple, **dict(zip(COLUMNS, row)))

    def save(self, idx, **values):
        with self.connection:
            self.connection.execute(f"UPDATE couples SET {', '.join(f'{k} = ?' for k in values)} WHERE idx = ?", (*values.values(), idx))

    def apply_info(self, payload, account):
        """273/5 de casados: anillo por nivel de boda (40), historia de amor (41/45), historia de boda (49/57)."""
        state = self.state(account)
        if state is None:
            return payload
        body = bytearray(payload)
        body[40] = ring(state["wedding_exp"])
        struct.pack_into("<II", body, 41, state["love_idx"], state["love_count"])
        struct.pack_into("<I", body, 49, state["story_idx"])
        struct.pack_into("<I", body, 57, state["story_progress"])
        return bytes(body)

    # --- recompensas ----------------------------------------------------------------------------
    def reward_item(self, state, kind, sn, duration, title):
        if kind == COUPLE_ITEM:
            now = int(self.clock())
            days = {1: 1, 2: 7, 3: 30, 4: 0}.get(duration, 0)
            with self.connection:
                self.connection.execute("INSERT INTO couple_items (couple, sn, duration, expires, purchased) VALUES (?, ?, ?, ?, ?)",
                                        (state["idx"], sn, duration, now + days * 86400 if days else 0, now))
            return []
        if self.mail is None:
            return []
        notices = []
        for member in (state["a"], state["b"]):
            mailed = self.mail.system_mail(member, title, b"Recompensa de la historia de boda.", kind, sn, duration)
            if mailed:
                notices.append((member, [mailed]))
        return notices

    # --- paquetes -------------------------------------------------------------------------------
    def request(self, account, body):
        """272 con selector de extras de boda -> (respuesta para quien pide, avisos [(cuenta, paquetes)], detalle)."""
        selector = body[0]
        if selector == SEL_WATER_INVENTORY and len(body) == 1:
            return bytes((selector, 1, 0)), [], dict(result="sin_agua")
        if selector in (SEL_TREE_START, SEL_TREE_END):
            return bytes((selector, 0)), [], dict(result="sin_agua")
        if selector == SEL_TREE_REWARD:
            return bytes((selector, TREE_LEVEL_ERROR)), [], dict(result="sin_agua")
        state = self.state(account)
        if state is None:
            return bytes((selector, 0)), [], dict(result="sin_boda")
        if selector == SEL_LOVE_STORY and len(body) == 9:
            idx, increment = struct.unpack_from("<II", body, 1)
            if idx == state["love_idx"] and not state["love_done"]:
                target = LOVE_STORY[idx - 1]["target"]
                state["love_count"] = min(target, state["love_count"] + min(increment, target))
                self.save(state["idx"], love_count=state["love_count"])
            return struct.pack("<BII", selector, state["love_idx"], state["love_count"]), [], dict(story=state["love_idx"], count=state["love_count"])
        if selector == SEL_LOVE_STORY_REWARD and len(body) == 1:
            idx = state["love_idx"]
            row = LOVE_STORY[idx - 1]
            if state["love_done"] or state["love_count"] < row["target"]:
                return bytes((selector, 0)), [], dict(story=idx, result="sin_completar")
            last = idx == len(LOVE_STORY)
            exp = state["wedding_exp"] + row["exp"]
            self.save(state["idx"], wedding_exp=exp, love_idx=idx if last else idx + 1, love_count=row["target"] if last else 0, love_done=int(last))
            notices = self.reward_item(state, *row["item"], b"Historia de amor") if row["item"] else []
            return (struct.pack("<BBIIB", selector, 1, idx if last else idx + 1, row["target"] if last else 0, 1), notices,
                    dict(story=idx, exp=row["exp"], level=wedding_level(exp), result="recompensa"))
        if selector == SEL_STORY and len(body) == 9:
            idx, value = struct.unpack_from("<II", body, 1)
            if idx != state["story_idx"] or state["story_done"]:
                return bytes((selector, 0)), [], dict(story=idx, result="otra_historia")
            target = WEDDING_STORY[idx - 1]["target"]
            state["story_progress"] = min(target, state["story_progress"] + min(value, target))
            self.save(state["idx"], story_progress=state["story_progress"])
            return struct.pack("<BBII", selector, 1, idx, state["story_progress"]), [], dict(story=idx, progress=state["story_progress"])
        if selector == SEL_STORY_REWARD and len(body) == 5:
            idx = struct.unpack_from("<I", body, 1)[0]
            row = WEDDING_STORY[state["story_idx"] - 1]
            if idx != state["story_idx"] or state["story_done"] or state["story_progress"] < row["target"]:
                return bytes((selector, 0)), [], dict(story=idx, result="sin_completar")
            last = idx == len(WEDDING_STORY)
            exp = state["wedding_exp"] + row.get("exp", 0)
            self.save(state["idx"], wedding_exp=exp, story_idx=idx if last else idx + 1, story_progress=row["target"] if last else 0, story_done=int(last))
            notices = []
            if "item" in row and self.mail is not None:
                kind, man_sn, woman_sn = row["item"]
                for member in (state["a"], state["b"]):
                    sn = woman_sn if self.gender(member) == "Female" else man_sn
                    mailed = self.mail.system_mail(member, b"Historia de boda", b"Recompensa especial de la historia de boda.", kind, sn, 4)
                    if mailed:
                        notices.append((member, [mailed]))
            return (struct.pack("<BBII", selector, 1, idx if last else idx + 1, row["target"] if last else 0), notices,
                    dict(story=idx, exp=row.get("exp", 0), level=wedding_level(exp), result="recompensa"))
        if selector == SEL_INFINITE_MEMORY and len(body) == 5:
            uid = struct.unpack_from("<I", body, 1)[0]
            now = int(self.clock())
            with self.connection:
                ticket = self.connection.execute(
                    "SELECT uid FROM character_shop_items WHERE account = ? AND item_type = ? AND item_sn = ? AND (expires = 0 OR expires > ?) ORDER BY uid LIMIT 1",
                    (account, GENERAL_ITEM, INFINITE_MEMORY_SN, now)).fetchone()
                chosen = self.connection.execute(
                    "SELECT uid FROM character_shop_items WHERE account = ? AND uid = ? AND expires > ?", (account, uid, now)).fetchone()
                if ticket is None or chosen is None or ticket[0] == uid:
                    return bytes((selector, 0)), [], dict(uid=uid, result="no_valido")
                self.connection.execute("DELETE FROM character_shop_items WHERE uid = ? AND account = ?", (ticket[0], account))
                self.connection.execute("UPDATE character_shop_items SET expires = 0, duration = 4 WHERE uid = ? AND account = ?", (uid, account))
            # El 128 quita el objeto 357 del inventario (como al usar un objeto de corazones).
            return (struct.pack("<BBI", selector, 1, uid), [(account, [(128, struct.pack("<BBBI", 1, 1, GENERAL_ITEM, ticket[0]))])],
                    dict(uid=uid, ticket=ticket[0], result="ilimitado"))
        return None, [], dict(result="solicitud_invalida")
