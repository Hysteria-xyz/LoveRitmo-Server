"""Asistencia de evento (2031/2032, CLBEvent) y sellos mensuales (274/275, Stamp)."""
import calendar
from datetime import date
import random
import struct
import time

from servidor.juego.avatar_inventory import character_gender
from servidor.juego.rewards import level_for_experience

CS_REQ_ATTENDANCE = 2031
SC_SEND_ATTENDANCE = 2032
EVT_SEL_OPEN = 1
EVT_SEL_INFO = 2
EVT_SEL_CLAIM = 3
EVT_NEW_USER = 1
EVT_COMEBACK = 2
EVT_EVERYDAY = 3

CS_REQ_STAMP = 274
SC_ANS_STAMP = 275
STAMP_SEL_INFO = 1
STAMP_SEL_ATTEND = 2
STAMP_SEL_EXCHANGE = 3
STAMP_REWARD_BEAT = 0
STAMP_REWARD_EXP = 101

COMEBACK_INACTIVE_DAYS = 14
EVENT_MAIL_TITLE = b"Premio de asistencia"
EVENT_MAIL_TEXT = b"Recompensa obtenida del evento de asistencia."
STAMP_MAIL_TITLE = b"Sellos LoveRitmo"
STAMP_MAIL_TEXT = b"Recompensa obtenida al canjear sellos LoveRitmo."
MILESTONE_MAIL_TITLE = b"Premio de Sellos"
MILESTONE_MAIL_TEXT = b"Recompensa por dias de asistencia mensual."

# Basado en PARAM/lbevtreward.slk.spak. Las recompensas estan adaptadas para ser siempre reclamables
# por correo (p. ej. cupon de tienda en dia 4 y corazones en dia 7 de asistencia diaria).
EVENT_REWARDS = {
    EVT_NEW_USER: {
        1: {"Male": (8, 622, 1), "Female": (8, 621, 1)},
        2: {"All": (8, 258, 1)},
        3: {"Male": (1, 10434, 1), "Female": (1, 10516, 1)},
        4: {"All": (8, 9, 1)},
        5: {"Male": (1, 10437, 1), "Female": (1, 10606, 1)},
        6: {"All": (8, 265, 1)},
        7: {"All": (8, 124, 1)},
    },
    EVT_COMEBACK: {
        1: {"Male": (8, 622, 1), "Female": (8, 621, 1)},
        2: {"Male": (1, 10492, 1), "Female": (1, 10604, 1)},
        3: {"All": (8, 124, 1)},
        4: {"All": (8, 252, 2)},
        5: {"All": (8, 258, 1)},
        6: {"Male": (1, 10479, 2), "Female": (1, 10505, 2)},
        7: {"Male": (7, 2746, 2), "Female": (7, 2749, 2)},
    },
    EVT_EVERYDAY: {
        1: {"All": (8, 15, 1)},
        2: {"All": (8, 246, 1)},
        3: {"All": (8, 486, 1)},
        4: {"All": (8, 389, 1)},
        5: {"All": (8, 245, 1)},
        6: {"All": (8, 124, 1)},
        7: {"All": (10, 68, 1)},
    },
}

# Recompensas de los 4 botones "Canjear 1 / 3 / 5 / 10 unidades" del calendario de Sellos.
STAMP_TIERS = {
    1: (
        ("beat", 2000),
        ("exp", 500),
        ("item", 10, 1, 1),
        ("item", 8, 312, 1),
        ("item", 8, 9, 1),
    ),
    3: (
        ("beat", 5000),
        ("exp", 1500),
        ("item", 10, 3, 1),
        ("item", 8, 389, 1),
        ("item", 8, 246, 1),
    ),
    5: (
        ("exp", 3500),
        ("item", 8, 262, 1),
        ("item", 8, 245, 1),
        ("item", 8, 7, 1),
    ),
    10: (
        ("exp", 8000),
        ("item", 8, 418, 1),
        ("item", 8, 391, 1),
        ("item", 8, 390, 1),
        ("item", 8, 8, 1),
    ),
}

_MILESTONES = (
    (0, 3, 10, 3, 1),
    (1, 7, 10, 7, 1),
    (2, 15, 10, 15, 1),
)


class AttendanceStore:
    """Persistente en sqlite para eventos de conexion (2031/2032) y sellos (274/275)."""

    def __init__(self, connection, characters, mail=None, clock=time.time, rng=None):
        self.connection = connection
        self.characters = characters
        self.mail = mail
        self.clock = clock
        self.rng = rng or random
        with self.connection:
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS attendance_events (
                    account INTEGER PRIMARY KEY,
                    new_count INTEGER NOT NULL DEFAULT 0,
                    new_claimed INTEGER NOT NULL DEFAULT 0,
                    new_last_day TEXT NOT NULL DEFAULT '',
                    comeback_count INTEGER NOT NULL DEFAULT 0,
                    comeback_claimed INTEGER NOT NULL DEFAULT 0,
                    comeback_last_day TEXT NOT NULL DEFAULT '',
                    everyday_count INTEGER NOT NULL DEFAULT 0,
                    everyday_claimed INTEGER NOT NULL DEFAULT 0,
                    everyday_last_day TEXT NOT NULL DEFAULT ''
                )
                """
            )
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS stamp_attendance (
                    account INTEGER PRIMARY KEY,
                    month_key TEXT NOT NULL DEFAULT '',
                    stamps INTEGER NOT NULL DEFAULT 0,
                    days_mask INTEGER NOT NULL DEFAULT 0,
                    milestones INTEGER NOT NULL DEFAULT 0
                )
                """
            )

    def _today(self):
        return date.fromtimestamp(self.clock())

    def sync_on_login(self, account):
        """Actualiza los contadores diarios de asistencia al iniciar sesion."""
        today = self._today()
        today_iso = today.isoformat()
        with self.connection:
            row = self.connection.execute(
                "SELECT new_count, new_claimed, new_last_day, "
                "comeback_count, comeback_claimed, comeback_last_day, "
                "everyday_count, everyday_claimed, everyday_last_day "
                "FROM attendance_events WHERE account = ?",
                (account,),
            ).fetchone()
            if row is None:
                self.connection.execute(
                    "INSERT INTO attendance_events VALUES (?, 1, 0, ?, 0, 0, ?, 1, 0, ?)",
                    (account, today_iso, today_iso, today_iso),
                )
                return
            (
                new_count, new_claimed, new_last,
                cb_count, cb_claimed, cb_last,
                ev_count, ev_claimed, ev_last,
            ) = row
            if new_last != today_iso:
                if new_count < 7:
                    new_count += 1
                new_last = today_iso
            if cb_last != today_iso:
                prev_cb = date.fromisoformat(cb_last) if cb_last else None
                if prev_cb is not None and (today - prev_cb).days >= COMEBACK_INACTIVE_DAYS:
                    cb_count = 1
                    cb_claimed = 0
                elif 0 < cb_count < 7:
                    cb_count += 1
                cb_last = today_iso
            if ev_last != today_iso:
                if ev_count >= 7 and ev_claimed >= 7:
                    ev_count = 1
                    ev_claimed = 0
                elif ev_count < 7:
                    ev_count += 1
                ev_last = today_iso
            self.connection.execute(
                "UPDATE attendance_events SET "
                "new_count=?, new_claimed=?, new_last_day=?, "
                "comeback_count=?, comeback_claimed=?, comeback_last_day=?, "
                "everyday_count=?, everyday_claimed=?, everyday_last_day=? "
                "WHERE account=?",
                (
                    new_count, new_claimed, new_last,
                    cb_count, cb_claimed, cb_last,
                    ev_count, ev_claimed, ev_last,
                    account,
                ),
            )

    def _event_state(self, account, ev_type):
        col = {EVT_NEW_USER: "new", EVT_COMEBACK: "comeback", EVT_EVERYDAY: "everyday"}[ev_type]
        row = self.connection.execute(
            f"SELECT {col}_count, {col}_claimed FROM attendance_events WHERE account = ?",
            (account,),
        ).fetchone()
        if row is None:
            self.sync_on_login(account)
            row = self.connection.execute(
                f"SELECT {col}_count, {col}_claimed FROM attendance_events WHERE account = ?",
                (account,),
            ).fetchone()
        return row[0], row[1]

    def _resolve_event_reward(self, account, ev_type, step):
        entry = EVENT_REWARDS[ev_type][step]
        if "All" in entry:
            return entry["All"]
        gender = character_gender(self.characters.current_appearance(account)) or "Female"
        return entry.get(gender, entry["Female"])

    def handle_event(self, account, body):
        """Atiende 2031 (CS_REQ_ATTENDANCE) y devuelve lista de (opcode, payload)."""
        if body == bytes((EVT_SEL_OPEN, 1)):
            self._event_state(account, EVT_NEW_USER)
            return [(SC_SEND_ATTENDANCE, bytes((EVT_SEL_OPEN, 1, 1, 0)))]
        if len(body) == 2 and body[0] == EVT_SEL_INFO and body[1] in EVENT_REWARDS:
            ev_type = body[1]
            count, claimed = self._event_state(account, ev_type)
            return [(SC_SEND_ATTENDANCE, bytes((EVT_SEL_INFO, ev_type, 1, count, claimed)))]
        if len(body) == 3 and body[0] == EVT_SEL_CLAIM and body[1] in EVENT_REWARDS:
            ev_type, step = body[1], body[2]
            col = {EVT_NEW_USER: "new", EVT_COMEBACK: "comeback", EVT_EVERYDAY: "everyday"}[ev_type]
            count, claimed = self._event_state(account, ev_type)
            if not (1 <= step <= 7) or step != count or claimed >= count:
                return [(SC_SEND_ATTENDANCE, bytes((EVT_SEL_CLAIM, ev_type, 0)))]
            kind, sn, duration = self._resolve_event_reward(account, ev_type, step)
            packets = []
            with self.connection:
                changed = self.connection.execute(
                    f"UPDATE attendance_events SET {col}_claimed = ? "
                    f"WHERE account = ? AND {col}_count = ? AND {col}_claimed < ?",
                    (step, account, step, step),
                ).rowcount
                if not changed:
                    return [(SC_SEND_ATTENDANCE, bytes((EVT_SEL_CLAIM, ev_type, 0)))]
            if self.mail is not None:
                mail_packet = self.mail.system_mail(
                    account, EVENT_MAIL_TITLE, EVENT_MAIL_TEXT, kind, sn, duration
                )
                if mail_packet is not None:
                    packets.append(mail_packet)
            packets.append((SC_SEND_ATTENDANCE, bytes((EVT_SEL_CLAIM, ev_type, 1))))
            return packets
        return []

    def _stamp_state(self, account):
        today = self._today()
        month_key = today.strftime("%Y-%m")
        with self.connection:
            row = self.connection.execute(
                "SELECT month_key, stamps, days_mask, milestones FROM stamp_attendance WHERE account = ?",
                (account,),
            ).fetchone()
            if row is None:
                self.connection.execute(
                    "INSERT INTO stamp_attendance VALUES (?, ?, 0, 0, 0)",
                    (account, month_key),
                )
                return today, month_key, 0, 0, 0
            stored_month, stamps, days_mask, milestones = row
            if stored_month != month_key:
                days_mask = 0
                milestones = 0
                self.connection.execute(
                    "UPDATE stamp_attendance SET month_key = ?, days_mask = 0, milestones = 0 WHERE account = ?",
                    (month_key, account),
                )
            return today, month_key, stamps, days_mask, milestones

    def stamp_info(self, account):
        """275 selector 1: estado del mes actual y total de sellos."""
        today, _, stamps, days_mask, _ = self._stamp_state(account)
        attend_count = bin(days_mask).count("1")
        can_attend = 0 if (days_mask & (1 << (today.day - 1))) else 1
        days_bytes = bytes(1 if (days_mask & (1 << day)) else 0 for day in range(31))
        return [(SC_ANS_STAMP, struct.pack("<BBIBB", STAMP_SEL_INFO, 1, stamps, attend_count, can_attend) + days_bytes)]

    def stamp_attend(self, account):
        """274 selector 2: marca la asistencia de hoy, entrega sellos y premios por hitos."""
        today, month_key, stamps, days_mask, milestones = self._stamp_state(account)
        today_bit = 1 << (today.day - 1)
        attend_count = bin(days_mask).count("1")
        if days_mask & today_bit:
            return [(SC_ANS_STAMP, struct.pack("<BBBBB", STAMP_SEL_ATTEND, 5, min(255, stamps), today.day, attend_count))]
        new_mask = days_mask | today_bit
        new_count = bin(new_mask).count("1")
        new_stamps = min(9999, stamps + 1)
        new_milestones = milestones
        milestone_rewards = []
        for bit, threshold, kind, sn, dur in _MILESTONES:
            if new_count >= threshold and not (new_milestones & (1 << bit)):
                new_milestones |= 1 << bit
                milestone_rewards.append((kind, sn, dur))
        month_days = calendar.monthrange(today.year, today.month)[1]
        if new_count >= month_days and not (new_milestones & (1 << 3)):
            new_milestones |= 1 << 3
            milestone_rewards.append((10, 30, 1))
        with self.connection:
            self.connection.execute(
                "UPDATE stamp_attendance SET month_key=?, stamps=?, days_mask=?, milestones=? WHERE account=?",
                (month_key, new_stamps, new_mask, new_milestones, account),
            )
        packets = []
        if self.mail is not None:
            for kind, sn, dur in milestone_rewards:
                mail_packet = self.mail.system_mail(
                    account, MILESTONE_MAIL_TITLE, MILESTONE_MAIL_TEXT, kind, sn, dur
                )
                if mail_packet is not None:
                    packets.append(mail_packet)
        result = 2 if packets else 1
        packets.append((SC_ANS_STAMP, struct.pack("<BBBBB", STAMP_SEL_ATTEND, result, min(255, new_stamps), today.day, new_count)))
        return packets

    def stamp_exchange(self, account, body):
        """274 selector 3: canjea 1, 3, 5 o 10 Sellos LoveRitmo por Beat, EXP u objeto por correo."""
        failed = [(SC_ANS_STAMP, bytes((STAMP_SEL_EXCHANGE, 2)))]
        if len(body) != 2 or body[0] != STAMP_SEL_EXCHANGE or body[1] not in STAMP_TIERS:
            return failed
        cost = body[1]
        _, _, stamps, _, _ = self._stamp_state(account)
        if stamps < cost:
            return failed
        reward = self.rng.choice(STAMP_TIERS[cost])
        packets = []
        with self.connection:
            changed = self.connection.execute(
                "UPDATE stamp_attendance SET stamps = stamps - ? WHERE account = ? AND stamps >= ?",
                (cost, account, cost),
            ).rowcount
            if not changed:
                return failed
            new_stamps = self.connection.execute(
                "SELECT stamps FROM stamp_attendance WHERE account = ?",
                (account,),
            ).fetchone()[0]
            if reward[0] == "beat":
                amount = reward[1]
                self.connection.execute("INSERT OR IGNORE INTO character_settings(account) VALUES (?)", (account,))
                self.connection.execute(
                    "UPDATE character_settings SET beat = MIN(2147483647, beat + ?) WHERE account = ?",
                    (amount, account),
                )
                sn_or_amount, reward_kind, reward_dur = amount, STAMP_REWARD_BEAT, 0
            elif reward[0] == "exp":
                amount = reward[1]
                self.connection.execute("INSERT OR IGNORE INTO character_settings(account) VALUES (?)", (account,))
                row = self.connection.execute(
                    "SELECT experience FROM character_settings WHERE account = ?",
                    (account,),
                ).fetchone()
                current_exp = row[0] if row else 0
                new_exp = min(2147483647, current_exp + amount)
                self.connection.execute(
                    "UPDATE character_settings SET experience = ? WHERE account = ?",
                    (new_exp, account),
                )
                if self.characters.get(account) is not None:
                    # Como el resto del servidor: la experiencia sube el nivel, nunca lo baja (puede estar puesto a mano).
                    level = min(99, max(self.characters.level(account), level_for_experience(new_exp)))
                    self.connection.execute(
                        "INSERT INTO character_levels(account, level) VALUES (?, ?) "
                        "ON CONFLICT(account) DO UPDATE SET level = excluded.level",
                        (account, level),
                    )
                sn_or_amount, reward_kind, reward_dur = amount, STAMP_REWARD_EXP, 0
            else:
                _, reward_kind, sn_or_amount, reward_dur = reward
        if reward[0] == "beat":
            packets.append((136, self.characters.economic(account)))
        elif reward[0] == "item" and self.mail is not None:
            mail_packet = self.mail.system_mail(
                account, STAMP_MAIL_TITLE, STAMP_MAIL_TEXT, reward_kind, sn_or_amount, reward_dur
            )
            if mail_packet is not None:
                packets.append(mail_packet)
        packets.append(
            (
                SC_ANS_STAMP,
                struct.pack(
                    "<BBIBIB",
                    STAMP_SEL_EXCHANGE,
                    1,
                    new_stamps,
                    reward_kind,
                    sn_or_amount,
                    reward_dur,
                ),
            )
        )
        return packets

    def handle_stamp(self, account, body):
        """Atiende 274 (CS_REQ_STAMP) para los selectores 1, 2 y 3."""
        if body == bytes((STAMP_SEL_INFO,)):
            return self.stamp_info(account)
        if len(body) == 2 and body[0] == STAMP_SEL_ATTEND:
            return self.stamp_attend(account)
        if len(body) == 2 and body[0] == STAMP_SEL_EXCHANGE:
            return self.stamp_exchange(account, body)
        return []
