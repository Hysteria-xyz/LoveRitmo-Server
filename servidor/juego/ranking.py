"""Rankings (analisis en analisis/paquetes/ranking.md). Todo va solo a quien pide.

Tipos (primer byte): 0 nivel, 1 popular, 2 tercera lista de jugadores, 3 Fam, 4 pareja, 5 boda, 6 guerra Fam;
+0x10 "esta semana" y +0x20 "semana pasada". Reglas de este servidor (el juego no trae ninguna):
  - Nivel: por nivel y experiencia; el valor es la experiencia.
  - Popular: por cantidad de amigos confirmados en el mensajero.
  - Pareja: por nivel de amor y experiencia de pareja; boda: solo las casadas.
  - Fam: por puntos de Fam y nivel (A = puntos, B = nivel; cual es cual en pantalla esta sin confirmar).
  - Guerra Fam: Fam con alguna guerra, por puntos de guerra (3 por victoria, 1 por empate).
  - Esta semana repite el total.
  - Semana pasada: la primera consulta de cada semana (lunes a domingo) guarda una foto de todos los
    tableros. El 285 muestra los 10 primeros de esa foto, y el puesto anterior de cada registro sale de
    ella (0 si no estaba). La primera semana no hay foto: sale vacia y todos con 0.

Limites del cliente: 10 filas por tablero en 232 y 286, 7 en 234 y 236 (mas filas escriben fuera del array).
"""
import math
import struct
import time
from datetime import date

CS_RANK_SUMMARY, SC_RANK_SUMMARY = 231, 232
CS_RANK_PAGE, SC_RANK_PAGE = 233, 234
CS_RANK_FIND, SC_RANK_FIND = 235, 236
CS_RANK_TOP, SC_RANK_TOP = 285, 286
HANDLED = {CS_RANK_SUMMARY, CS_RANK_PAGE, CS_RANK_FIND, CS_RANK_TOP}

LEVEL, POPULAR, THIRD, FAM, COUPLE, WEDDING, FAM_WAR = range(7)
THIS_WEEK, LAST_WEEK = 0x10, 0x20
TOP_ROWS, PAGE_ROWS, FIRST_ROWS = 10, 7, 3
MAX_ENTRIES = 1000
NAME = 20


def name_field(name):
    return bytes(name)[:NAME - 1].ljust(NAME, b"\0")


class Rankings:
    def __init__(self, characters, messenger=None, clock=time.time):
        self.characters = characters
        self.messenger = messenger
        self.connection = characters.connection
        self.clock = clock
        self.previous = {}
        self.snapshot_week = None
        with self.connection:
            self.connection.execute("""CREATE TABLE IF NOT EXISTS ranking_snapshot (
                kind INTEGER NOT NULL, position INTEGER NOT NULL, key TEXT NOT NULL, record BLOB NOT NULL,
                PRIMARY KEY (kind, position))""")
            self.connection.execute("CREATE TABLE IF NOT EXISTS ranking_week (id INTEGER PRIMARY KEY CHECK (id = 1), week TEXT NOT NULL)")

    # --- foto semanal ------------------------------------------------------------------------------
    def week(self):
        year, week, _ = date.fromtimestamp(self.clock()).isocalendar()
        return f"{year}-{week:02d}"

    @staticmethod
    def key(shape, row):
        if shape in ("fam", "war"):
            return f"f{row[0]}"
        return str(row[0]) if shape == "user" else f"{row[0]}-{row[1]}"

    def refresh_week(self):
        """Al empezar una semana nueva guarda la foto de todos los tableros (la "semana pasada")."""
        week = self.week()
        if week == self.snapshot_week:
            return
        stored = self.connection.execute("SELECT week FROM ranking_week WHERE id = 1").fetchone()
        if stored is None or stored[0] != week:
            boards = {kind: self.entries(kind, previous=False) for kind in range(7)} if stored is not None else {}
            with self.connection:
                self.connection.execute("INSERT OR REPLACE INTO ranking_week (id, week) VALUES (1, ?)", (week,))
                if stored is not None:
                    self.connection.execute("DELETE FROM ranking_snapshot")
                    self.connection.executemany(
                        "INSERT INTO ranking_snapshot (kind, position, key, record) VALUES (?, ?, ?, ?)",
                        [(kind, i + 1, self.key(*entry[:2]), self.record(i + 1, entry) if i < TOP_ROWS else b"")
                         for kind, entries in boards.items() for i, entry in enumerate(entries)])
        self.previous = {(kind, key): position for kind, position, key in
                         self.connection.execute("SELECT kind, position, key FROM ranking_snapshot")}
        self.snapshot_week = week

    # --- datos -------------------------------------------------------------------------------------
    def name(self, account):
        creation = self.characters.get(account)
        return creation[:20].split(b"\0", 1)[0] if creation else b"?"

    def sex(self, account):
        """1 chico, 2 chica (con otro valor el icono sale al azar)."""
        from servidor.juego.avatar_inventory import character_gender
        try:
            return 2 if character_gender(self.characters.current_appearance(account)) == "Female" else 1
        except (OSError, ValueError, KeyError):
            return 1

    def users(self, kind):
        rows = self.connection.execute(
            "SELECT c.account, COALESCE(l.level, 1), COALESCE(s.experience, 0) FROM characters c "
            "LEFT JOIN character_levels l ON l.account = c.account LEFT JOIN character_settings s ON s.account = c.account").fetchall()
        if kind == POPULAR:
            friends = dict(self.connection.execute("SELECT owner, COUNT(*) FROM msn_relations WHERE grp >= 3 GROUP BY owner").fetchall()) \
                if self.connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'msn_relations'").fetchone() else {}
            ordered = sorted(rows, key=lambda r: (-friends.get(r[0], 0), -r[1], -r[2], r[0]))
            return [(account, level, friends.get(account, 0)) for account, level, _ in ordered][:MAX_ENTRIES]
        ordered = sorted(rows, key=lambda r: (-r[1], -r[2], r[0]))
        return [(account, level, experience) for account, level, experience in ordered][:MAX_ENTRIES]

    def couples(self, married):
        if not self.connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'couples'").fetchone():
            return []
        columns = {r[1] for r in self.connection.execute("PRAGMA table_info(couples)")}
        where = " WHERE married = 1" if married and "married" in columns else (" WHERE 0" if married else "")
        return self.connection.execute(f"SELECT a, b, level, exp FROM couples{where} ORDER BY level DESC, exp DESC, idx").fetchall()[:MAX_ENTRIES]

    def fams(self, war):
        if not self.connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'fams'").fetchone():
            return []
        rows = self.connection.execute("SELECT id, name, mark, master, points, level FROM fams").fetchall()
        if not war:
            return sorted(rows, key=lambda r: (-r[4], -r[5], r[0]))[:MAX_ENTRIES]
        counts = {}
        for fam, result, count in self.connection.execute("SELECT fam, result, COUNT(*) FROM fam_wars GROUP BY fam, result"):
            counts.setdefault(fam, [0, 0, 0])[result - 1] = count
        rows = [row + tuple(counts[row[0]]) for row in rows if row[0] in counts]
        return sorted(rows, key=lambda r: (-(3 * r[6] + r[7]), -r[6], r[0]))[:MAX_ENTRIES]

    def entries(self, kind, previous=True):
        """Registros del tablero (forma, fila, puesto anterior) para el tipo base, o [] si no hay."""
        base = kind & 0x0F
        if kind & LAST_WEEK:
            return []
        if base in (FAM, FAM_WAR):
            rows = [("fam" if base == FAM else "war", row) for row in self.fams(base == FAM_WAR)]
        elif base in (LEVEL, POPULAR, THIRD):
            rows = [("user", row) for row in self.users(POPULAR if base == POPULAR else LEVEL)]
        elif base in (COUPLE, WEDDING):
            rows = [("couple", row) for row in self.couples(base == WEDDING)]
        else:
            return []
        lookup = self.previous if previous else {}
        return [(shape, row, lookup.get((base, self.key(shape, row)), 0)) for shape, row in rows]

    def last_week(self, kind):
        """Los 10 primeros de la foto de la semana pasada, ya codificados."""
        return [record for record, in self.connection.execute(
            "SELECT record FROM ranking_snapshot WHERE kind = ? AND position <= ? ORDER BY position", (kind & 0x0F, TOP_ROWS))]

    def record(self, rank, entry):
        shape, row, before = entry
        if shape in ("fam", "war"):
            fam_id, name, mark, master, points, level = row[:6]
            # Fam, 69 B: u32 puesto | u32 Fam | nombre[20] | u32 | lider[20] | u8 sexo | u32 | u32 A | u32 B | u32 puesto anterior.
            head = struct.pack("<II20sI20sBI", rank, fam_id, name_field(name), mark, name_field(self.name(master)), self.sex(master), 0)
            if shape == "fam":
                return head + struct.pack("<III", points, level, before)
            wins, draws, losses = row[6:9]
            # Guerra, 81 B: lo mismo y 6 u32 (el ultimo, el puesto anterior).
            return head + struct.pack("<6I", 3 * wins + draws, wins, draws, losses, points, before)
        if shape == "user":
            account, level, value = row
            # u32 puesto | u32 cuenta | nombre[20] | u8 sexo | u8 nivel | u32 valor | u32 puesto anterior (0 = igual)
            return struct.pack("<II20sBBII", rank, account, name_field(self.name(account)), self.sex(account), min(level, 255), value, before)
        a, b, level, exp = row
        # 66 B: u32 puesto | u32 | u32 | nombre1[20] | u8 | u32 | nombre2[20] | u8 | u32 valor | u32 puesto anterior
        return struct.pack("<III20sBI20sBII", rank, a, b, name_field(self.name(a)), 0, 0, name_field(self.name(b)), 0, exp, before)

    def rows(self, kind, start, count):
        entries = self.entries(kind)
        return [self.record(start + i + 1, entry) for i, entry in enumerate(entries[start:start + count])]

    @staticmethod
    def pages(total):
        return max(1, math.ceil(max(0, total - FIRST_ROWS) / PAGE_ROWS))

    # --- paquetes ----------------------------------------------------------------------------------
    def summary(self):
        """231 -> dos 232: sub 0 con los totales (y paginas) y sub 1 con los de esta semana; el sub 1 usa
        las cantidades del sub 0, asi que cada tablero semanal tiene la misma longitud que el total."""
        boards = {}
        for kind in (LEVEL, POPULAR, THIRD, FAM, COUPLE, WEDDING, FAM_WAR):
            boards[kind] = self.entries(kind)
        user_count = min(TOP_ROWS, len(boards[LEVEL]))
        top = lambda kind, count: b"".join(self.record(i + 1, entry) for i, entry in enumerate(boards[kind][:count]))
        head = lambda kind, count: bytes((min(255, self.pages(len(boards[kind]))), count))
        counts = {kind: min(TOP_ROWS, len(boards[kind])) for kind in (FAM, COUPLE, WEDDING, FAM_WAR)}
        first = (b"\x00" + head(LEVEL, user_count) + top(LEVEL, user_count) + top(POPULAR, user_count) + top(THIRD, user_count)
                 + head(FAM, counts[FAM]) + top(FAM, counts[FAM]) + head(COUPLE, counts[COUPLE]) + top(COUPLE, counts[COUPLE])
                 + head(WEDDING, counts[WEDDING]) + top(WEDDING, counts[WEDDING]) + head(FAM_WAR, counts[FAM_WAR]) + top(FAM_WAR, counts[FAM_WAR]))
        second = (b"\x01" + top(LEVEL, user_count) + top(POPULAR, user_count) + top(COUPLE, counts[COUPLE])
                  + top(WEDDING, counts[WEDDING]) + top(FAM, counts[FAM]) + top(FAM_WAR, counts[FAM_WAR]))
        return [(SC_RANK_SUMMARY, first), (SC_RANK_SUMMARY, second)]

    def page(self, body):
        """233 <tipo, pagina desde 1> -> 234 <tipo, n, registros>: filas 4..10 de la tabla."""
        kind, page = body[0], max(1, body[1])
        records = self.rows(kind, FIRST_ROWS + PAGE_ROWS * (page - 1), PAGE_ROWS)
        return [(SC_RANK_PAGE, bytes((kind, len(records))) + b"".join(records))]

    def find(self, body):
        """235 <tipo, nombre[20]> -> 236 <tipo, pagina, n, registros>. No encontrado: (tipo, 0, 0) (texto 304/305).
        Entre los tres primeros, pagina 0 con un registro (ventana); si no, la pagina donde esta."""
        kind, wanted = body[0], bytes(body[1:1 + NAME]).split(b"\0", 1)[0].upper()
        entries = self.entries(kind)
        for index, (shape, row, _) in enumerate(entries):
            if shape in ("fam", "war"):
                found = bytes(row[1]).upper() == wanted
            else:
                names = [row[0]] if shape == "user" else [row[0], row[1]]
                found = any(self.name(account).upper() == wanted for account in names)
            if wanted and found:
                if index < FIRST_ROWS:
                    return [(SC_RANK_FIND, bytes((kind, 0, 1)) + self.record(index + 1, entries[index]))]
                page = (index - FIRST_ROWS) // PAGE_ROWS + 1
                records = self.rows(kind, FIRST_ROWS + PAGE_ROWS * (page - 1), PAGE_ROWS)
                return [(SC_RANK_FIND, bytes((kind, page, len(records))) + b"".join(records))]
        return [(SC_RANK_FIND, bytes((kind, 0, 0)))]

    def top(self, body):
        """285 <tipo> -> 286 <tipo, n, registros> (como mucho 10, sin paginas)."""
        records = self.last_week(body[0]) if body[0] & LAST_WEEK else self.rows(body[0], 0, TOP_ROWS)
        return [(SC_RANK_TOP, bytes((body[0], len(records))) + b"".join(records))]

    def request(self, identifier, body):
        self.refresh_week()
        if identifier == CS_RANK_SUMMARY:
            return self.summary()
        if identifier == CS_RANK_PAGE and len(body) == 2:
            return self.page(body)
        if identifier == CS_RANK_FIND and len(body) == 1 + NAME:
            return self.find(body)
        if identifier == CS_RANK_TOP and len(body) == 1:
            return self.top(body)
        return []
