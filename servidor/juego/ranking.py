"""Rankings (analisis en analisis/paquetes/ranking.md). Todo va solo a quien pide.

Tipos (primer byte): 0 nivel, 1 popular, 2 tercera lista de jugadores, 3 Fam, 4 pareja, 5 boda, 6 guerra Fam;
+0x10 "esta semana" y +0x20 "semana pasada". Reglas de este servidor (el juego no trae ninguna):
  - Nivel: por nivel y experiencia; el valor es la experiencia.
  - Popular: por cantidad de amigos confirmados en el mensajero.
  - Pareja: por nivel de amor y experiencia de pareja; boda: solo las casadas.
  - Fam y guerra Fam: vacios (no hay Fam).
  - Esta semana repite el total; de la semana pasada no hay foto, asi que sale vacia.

Limites del cliente: 10 filas por tablero en 232 y 286, 7 en 234 y 236 (mas filas escriben fuera del array).
"""
import math
import struct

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
    def __init__(self, characters, messenger=None):
        self.characters = characters
        self.messenger = messenger
        self.connection = characters.connection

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

    def entries(self, kind):
        """Registros del tablero (sin el puesto) para el tipo base, o [] si no hay."""
        base = kind & 0x0F
        if kind & LAST_WEEK or base in (FAM, FAM_WAR):
            return []
        if base in (LEVEL, POPULAR, THIRD):
            return [("user", row) for row in self.users(POPULAR if base == POPULAR else LEVEL)]
        if base in (COUPLE, WEDDING):
            return [("couple", row) for row in self.couples(base == WEDDING)]
        return []

    def record(self, rank, entry):
        shape, row = entry
        if shape == "user":
            account, level, value = row
            # u32 puesto | u32 cuenta | nombre[20] | u8 sexo | u8 nivel | u32 valor | u32 puesto anterior (0 = igual)
            return struct.pack("<II20sBBII", rank, account, name_field(self.name(account)), self.sex(account), min(level, 255), value, 0)
        a, b, level, exp = row
        # 66 B: u32 puesto | u32 | u32 | nombre1[20] | u8 | u32 | nombre2[20] | u8 | u32 valor | u32 puesto anterior
        return struct.pack("<III20sBI20sBII", rank, a, b, name_field(self.name(a)), 0, 0, name_field(self.name(b)), 0, exp, 0)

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
        for index, (shape, row) in enumerate(entries):
            names = [row[0]] if shape == "user" else [row[0], row[1]]
            if wanted and any(self.name(account).upper() == wanted for account in names):
                if index < FIRST_ROWS:
                    return [(SC_RANK_FIND, bytes((kind, 0, 1)) + self.record(index + 1, entries[index]))]
                page = (index - FIRST_ROWS) // PAGE_ROWS + 1
                records = self.rows(kind, FIRST_ROWS + PAGE_ROWS * (page - 1), PAGE_ROWS)
                return [(SC_RANK_FIND, bytes((kind, page, len(records))) + b"".join(records))]
        return [(SC_RANK_FIND, bytes((kind, 0, 0)))]

    def top(self, body):
        """285 <tipo> -> 286 <tipo, n, registros> (como mucho 10, sin paginas)."""
        records = self.rows(body[0], 0, TOP_ROWS)
        return [(SC_RANK_TOP, bytes((body[0], len(records))) + b"".join(records))]

    def request(self, identifier, body):
        if identifier == CS_RANK_SUMMARY:
            return self.summary()
        if identifier == CS_RANK_PAGE and len(body) == 2:
            return self.page(body)
        if identifier == CS_RANK_FIND and len(body) == 1 + NAME:
            return self.find(body)
        if identifier == CS_RANK_TOP and len(body) == 1:
            return self.top(body)
        return []
