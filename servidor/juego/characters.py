import sqlite3
import struct
from servidor.juego.progression import experience_for_level


class CharacterStore:
    def __init__(self, path=":memory:"):
        self.connection = sqlite3.connect(path)
        self.connection.execute("CREATE TABLE IF NOT EXISTS characters (account INTEGER PRIMARY KEY, creation BLOB NOT NULL CHECK(length(creation) = 40))")
        self.connection.execute("CREATE TABLE IF NOT EXISTS character_levels (account INTEGER PRIMARY KEY REFERENCES characters(account), level INTEGER NOT NULL CHECK(level BETWEEN 1 AND 99))")
        self.connection.execute("CREATE TABLE IF NOT EXISTS character_settings (account INTEGER PRIMARY KEY REFERENCES characters(account), experience INTEGER NOT NULL DEFAULT 0, cash INTEGER NOT NULL DEFAULT 0, bonus_cash INTEGER NOT NULL DEFAULT 0, beat INTEGER NOT NULL DEFAULT 0, points INTEGER NOT NULL DEFAULT 0, hearts INTEGER NOT NULL DEFAULT 0)")
        self.connection.execute("CREATE TABLE IF NOT EXISTS character_cody (account INTEGER PRIMARY KEY REFERENCES characters(account), text BLOB NOT NULL)")
        self.connection.execute("CREATE TABLE IF NOT EXISTS character_purchases (uid INTEGER PRIMARY KEY AUTOINCREMENT, account INTEGER NOT NULL REFERENCES characters(account), item_sn INTEGER NOT NULL, currency TEXT NOT NULL, price INTEGER NOT NULL, bought_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(account, item_sn))")
        self.connection.execute("CREATE TABLE IF NOT EXISTS character_equipped (account INTEGER PRIMARY KEY REFERENCES characters(account), uids BLOB NOT NULL CHECK(length(uids) = 20))")
        self.connection.execute("CREATE TABLE IF NOT EXISTS character_shop_items (uid INTEGER PRIMARY KEY, account INTEGER NOT NULL REFERENCES characters(account), item_type INTEGER NOT NULL, item_sn INTEGER NOT NULL, duration INTEGER NOT NULL, expires INTEGER NOT NULL, purchased INTEGER NOT NULL, price INTEGER NOT NULL, currency TEXT NOT NULL, quantity INTEGER NOT NULL)")
        self.connection.execute("CREATE TABLE IF NOT EXISTS character_equipment_extra (account INTEGER PRIMARY KEY, body_uid INTEGER NOT NULL, fullset_uid INTEGER NOT NULL, accessories BLOB NOT NULL)")
        self.connection.execute("CREATE TABLE IF NOT EXISTS character_titles (account INTEGER PRIMARY KEY REFERENCES characters(account), title1 INTEGER NOT NULL DEFAULT 0, title2 INTEGER NOT NULL DEFAULT 0, title3 INTEGER NOT NULL DEFAULT 0, keep_title INTEGER NOT NULL DEFAULT 0)")
        self.connection.commit()

    PURCHASE_UID_BASE = 2000000
    BASE_CLOTHING_UID = 2  # uid = cuenta * 1000000 + 2 + ranura (ver avatar_inventory.clothing_inventory)

    def item_for_uid(self, uid, account=1):
        """Numero de objeto (item_sn) de una prenda de la cuenta segun su uid; None si no existe.

        Las cinco prendas con las que se creo el personaje tienen uid cuenta*1000000+2+ranura y las
        compradas BASE + id de compra."""
        creation = self.get(account)
        if creation is None:
            return None
        base = account * 1000000 + self.BASE_CLOTHING_UID
        if base <= uid < base + 5:
            return struct.unpack("<5I", creation[20:])[uid - base]
        if account * 1000000 + 100 <= uid < account * 1000000 + 140:
            from servidor.juego.avatar_inventory import body_starter_items
            return dict(body_starter_items(self, account)).get(uid)
        if uid > self.PURCHASE_UID_BASE:
            row = self.connection.execute("SELECT item_sn,item_type,expires FROM character_shop_items WHERE uid=? AND account=?", (uid,account)).fetchone()
            if row:
                import time
                return row[0] if row[1]==1 and (not row[2] or row[2]>int(time.time())) else None
            row = self.connection.execute("SELECT item_sn FROM character_purchases WHERE uid = ? AND account = ?", (uid - self.PURCHASE_UID_BASE, account)).fetchone()
            return row[0] if row else None
        return None

    def equipped(self, account=1):
        """Cinco uids puestos (cabeza, cara, torso, pantalon, zapatos) o None si nunca se guardo un conjunto."""
        row = self.connection.execute("SELECT uids FROM character_equipped WHERE account = ?", (account,)).fetchone()
        return list(struct.unpack("<5I", row[0])) if row else None

    def set_equipped(self, uids, account=1):
        if self.get(account) is None:
            raise ValueError("Primero crea un personaje dentro del juego")
        if len(uids) != 5 or any(self.item_for_uid(uid, account) is None for uid in uids):
            raise ValueError("El conjunto contiene un objeto que la cuenta no tiene")
        with self.connection:
            self.connection.execute("INSERT INTO character_equipped(account, uids) VALUES (?, ?) ON CONFLICT(account) DO UPDATE SET uids=excluded.uids", (account, struct.pack("<5I", *uids)))

    def current_appearance(self, account=1):
        """Cinco item_sn que lleva puestos el personaje: el conjunto guardado o, si no hay, el de creacion."""
        creation = self.get(account)
        if creation is None:
            raise ValueError("Character does not exist")
        saved = self.equipped(account)
        if saved:
            items = [self.item_for_uid(uid, account) for uid in saved]
            from servidor.juego.avatar_inventory import avatar_items, selected_form, SLOT_PARTS
            catalog=avatar_items()
            form=selected_form(self,account)
            if all((entry:=catalog.get(str(item),{})).get('part')==part and entry.get('class')==form for item,part in zip(items,SLOT_PARTS)):
                return items
        return list(struct.unpack("<5I", creation[20:]))

    def owns(self, item_sn, account=1):
        return self.connection.execute("SELECT 1 FROM character_purchases WHERE account = ? AND item_sn = ?", (account, item_sn)).fetchone() is not None

    def purchases(self, account=1):
        """Objetos comprados como (uid, item_sn); el uid del cliente es BASE + id de la compra."""
        rows = self.connection.execute("SELECT uid,item_sn FROM character_purchases p WHERE account=? AND NOT EXISTS (SELECT 1 FROM character_shop_items t WHERE t.uid=p.uid+? AND t.account=p.account) ORDER BY uid", (account,self.PURCHASE_UID_BASE)).fetchall()
        typed=self.connection.execute("SELECT uid,item_sn FROM character_shop_items WHERE account=? AND item_type=1 AND (expires=0 OR expires>CAST(strftime('%s','now') AS INTEGER)) ORDER BY uid",(account,)).fetchall()
        return [(self.PURCHASE_UID_BASE + uid, item_sn) for uid, item_sn in rows]+typed

    def add_purchase(self, item_sn, currency, price, profile, account=1):
        """Guarda la compra y los saldos nuevos en una sola transaccion; devuelve el uid."""
        value = self.validate_profile(profile)
        with self.connection:
            cursor = self.connection.execute("INSERT INTO character_purchases(account, item_sn, currency, price) VALUES (?, ?, ?, ?)", (account, item_sn, currency, price))
            self.connection.execute("INSERT INTO character_settings VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(account) DO UPDATE SET experience=excluded.experience, cash=excluded.cash, bonus_cash=excluded.bonus_cash, beat=excluded.beat, points=excluded.points, hearts=excluded.hearts",
                                    (account, *(value[k] for k in ("experience", "cash", "bonus_cash", "beat", "points", "hearts"))))
        return self.PURCHASE_UID_BASE + cursor.lastrowid

    def cody(self, account=1):
        """Texto de conjuntos guardados (CS_REQ_CODYUPDATE); vacio si no hay ninguno."""
        row = self.connection.execute("SELECT text FROM character_cody WHERE account = ?", (account,)).fetchone()
        return bytes(row[0]) if row else b""

    def set_cody(self, text, account=1):
        if self.get(account) is None:
            raise ValueError("Primero crea un personaje dentro del juego")
        if not isinstance(text, bytes) or len(text) > 7500 or any(c != 0x5f and not 0x30 <= c <= 0x39 for c in text):
            raise ValueError("El texto de conjuntos solo admite digitos y guion bajo, hasta 7500 bytes")
        with self.connection:
            self.connection.execute("INSERT INTO character_cody(account, text) VALUES (?, ?) ON CONFLICT(account) DO UPDATE SET text=excluded.text", (account, text))

    def account_by_name(self, name):
        """Cuenta cuyo personaje se llama asi (sin distinguir mayusculas), o None."""
        if getattr(self, "_names", None) is None:
            self._names = NameIndex(self.connection, lambda raw: raw.split(b"\0", 1)[0].strip().upper())
        return self._names.lookup(name)

    def get(self, account=1):
        row = self.connection.execute("SELECT creation FROM characters WHERE account = ?", (account,)).fetchone()
        return row[0] if row else None

    def create(self, body, account=1):
        if len(body) != 40:
            raise ValueError("Character creation must contain 40 bytes")
        name = body[:20].split(b"\0", 1)[0]
        if not name.strip():
            raise ValueError("Character name is empty")
        # Las mismas reglas que validate_profile: si no, el panel y los premios en oro fallarian luego.
        if len(name) > 19 or any(c < 32 or c == 127 for c in name):
            raise ValueError("El nombre debe tener entre 1 y 19 bytes, sin caracteres de control")
        try:
            name.decode("cp1252")
        except UnicodeDecodeError as error:
            raise ValueError("El nombre debe usar caracteres occidentales") from error
        with self.connection:
            self.connection.execute("INSERT OR IGNORE INTO characters(account, creation) VALUES (?, ?)", (account, body))
        return self.get(account)

    def detail(self, account=1, tutorial_skip=False):
        creation = self.get(account)
        if creation is None:
            raise ValueError("Character does not exist")
        # SC_CHARINFO_DETAIL (10), receiver 0x005eb361 -> constructor 0x004072ed:
        # offset 4 -> gender flag passed to 0x00823618 (1 = male, 0 = female);
        # offset 61 -> XP (+0xad); byte 65 -> level (+0xb5); offset 57 -> cash (+0x9d);
        # offsets 66/70/74 -> title1/2/3 (+0xb6/ba/be); byte 78 -> keep_title (+0xc2).
        profile = self.profile(account)
        from servidor.juego.avatar_inventory import avatar_body
        title_gender = int(avatar_body(self.current_appearance(account))[0] == 0)
        titles, keep_title = self.titles(account)
        return struct.pack("<IB20s20sIIIIIBIIIBB", account, title_gender, creation[:20], b"", profile["beat"], profile["points"], profile["hearts"], profile["cash"], max(profile["experience"], int(bool(tutorial_skip))), profile["level"], *titles, keep_title, 0)

    def titles(self, account=1):
        """Devuelve ((title1, title2, title3), keep_title) guardados para la cuenta."""
        row = self.connection.execute("SELECT title1, title2, title3, keep_title FROM character_titles WHERE account = ?", (account,)).fetchone()
        return ((row[0], row[1], row[2]), row[3]) if row else ((0, 0, 0), 0)

    def grant_title(self, title_id, account=1):
        """Anade un titulo al primer hueco libre (de derecha a izquierda). False si ya tiene los 3."""
        if not title_id or title_id <= 0 or self.get(account) is None:
            return False
        (t1, t2, t3), keep = self.titles(account)
        if t1 and t2 and t3:
            return False
        updated = (t2, t3, int(title_id))
        with self.connection:
            self.connection.execute(
                "INSERT INTO character_titles VALUES (?, ?, ?, ?, ?) ON CONFLICT(account) DO UPDATE SET title1=excluded.title1, title2=excluded.title2, title3=excluded.title3",
                (account, *updated, keep),
            )
        return True

    def reset_titles(self, account=1):
        """Restaura los tres titulos a cero (sn 16, +0xc2 = 2 en 0x00468f74)."""
        if self.get(account) is None:
            return
        with self.connection:
            self.connection.execute(
                "INSERT INTO character_titles VALUES (?, 0, 0, 0, 2) ON CONFLICT(account) DO UPDATE SET title1=0, title2=0, title3=0, keep_title=2",
                (account,),
            )

    def set_keep_title(self, keep=1, account=1):
        """Activa o cambia la marca keep_title (sn 17, +0xc2 = 1 en 0x00468f08)."""
        if self.get(account) is None:
            return
        with self.connection:
            self.connection.execute(
                "INSERT INTO character_titles VALUES (?, 0, 0, 0, ?) ON CONFLICT(account) DO UPDATE SET keep_title=excluded.keep_title",
                (account, int(keep)),
            )

    def pop_title(self, account=1):
        """Quita el ultimo titulo obtenido (sn 19, desplazando hacia la derecha)."""
        if self.get(account) is None:
            return
        (t1, t2, _t3), keep = self.titles(account)
        with self.connection:
            self.connection.execute(
                "INSERT INTO character_titles VALUES (?, 0, ?, ?, ?) ON CONFLICT(account) DO UPDATE SET title1=0, title2=excluded.title2, title3=excluded.title3",
                (account, t1, t2, keep),
            )

    def profile(self, account=1):
        creation = self.get(account)
        if creation is None:
            raise ValueError("Primero crea un personaje dentro del juego")
        fields = ("experience", "cash", "bonus_cash", "beat", "points", "hearts")
        row = self.connection.execute("SELECT experience, cash, bonus_cash, beat, points, hearts FROM character_settings WHERE account = ?", (account,)).fetchone()
        value = dict(name=creation[:20].split(b"\0", 1)[0].decode("cp1252", errors="replace"),
                    level=self.level(account), appearance=list(struct.unpack("<5I", creation[20:])),
                    **dict(zip(fields, row or (0,) * 6)))
        value["experience"] = experience_for_level(value["level"], value["experience"])
        return value

    @staticmethod
    def validate_profile(profile):
        value = dict(profile)
        try:
            encoded = value["name"].encode("cp1252")
        except (AttributeError, UnicodeEncodeError) as error:
            raise ValueError("El nombre debe usar caracteres occidentales") from error
        if not encoded.strip() or len(encoded) > 19 or any(c < 32 or c == 127 for c in encoded):
            raise ValueError("El nombre debe tener entre 1 y 19 bytes, sin caracteres de control")
        for field in ("level", "experience", "cash", "bonus_cash", "beat", "points", "hearts"):
            maximum, minimum = (99, 1) if field == "level" else (2147483647, 0)
            if type(value[field]) is not int or not minimum <= value[field] <= maximum:
                raise ValueError(f"{field}: debe estar entre {minimum} y {maximum}")
        if len(value["appearance"]) != 5 or any(type(n) is not int or not 0 <= n <= 0xffffffff for n in value["appearance"]):
            raise ValueError("La apariencia debe contener cinco identificadores de 0 a 4294967295")
        value["experience"] = experience_for_level(value["level"], value["experience"])
        return value

    def update_profile(self, profile, account=1):
        value = self.validate_profile(profile)
        if self.get(account) is None:
            raise ValueError("Primero crea un personaje dentro del juego")
        creation = struct.pack("<20s5I", value["name"].encode("cp1252"), *value["appearance"])
        with self.connection:
            if creation[20:] != self.get(account)[20:]:
                # El panel cambio la apariencia base: un conjunto guardado antes ya no corresponde.
                self.connection.execute("DELETE FROM character_equipped WHERE account = ?", (account,))
                self.connection.execute("DELETE FROM character_equipment_extra WHERE account = ?", (account,))
            self.connection.execute("UPDATE characters SET creation = ? WHERE account = ?", (creation, account))
            self.connection.execute("INSERT INTO character_levels(account, level) VALUES (?, ?) ON CONFLICT(account) DO UPDATE SET level = excluded.level", (account, value["level"]))
            self.connection.execute("INSERT INTO character_settings VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(account) DO UPDATE SET experience=excluded.experience, cash=excluded.cash, bonus_cash=excluded.bonus_cash, beat=excluded.beat, points=excluded.points, hearts=excluded.hearts",
                                    (account, *(value[k] for k in ("experience", "cash", "bonus_cash", "beat", "points", "hearts"))))

    def economic(self, account=1):
        # Receiver 0x005e52e9: model +9d, +a1, +95, +99, +d0. El cuarto u32 es el saldo de corazones
        # (0x00468a55, "Mis corazones" 0x0061b94f): antes iban ahi los puntos y salia 0 corazones.
        if self.get(account) is None:
            return b"\0" * 20
        profile = self.profile(account)
        return struct.pack("<5I", *(profile[k] for k in ("cash", "bonus_cash", "beat", "hearts", "points")))

    def transfer_hearts(self, sender, target, count):
        """Pasa corazones de un personaje a otro en una sola transaccion. False si no le alcanzan."""
        if sender == target or count <= 0 or self.get(target) is None:
            return False
        with self.connection:
            for account in (sender, target):
                self.connection.execute("INSERT OR IGNORE INTO character_settings(account) VALUES (?)", (account,))
            if not self.connection.execute("UPDATE character_settings SET hearts = hearts - ? WHERE account = ? AND hearts >= ?",
                                           (count, sender, count)).rowcount:
                return False
            self.connection.execute("UPDATE character_settings SET hearts = MIN(2147483647, hearts + ?) WHERE account = ?", (count, target))
        return True

    def spend_hearts(self, account, count):
        """Gasta corazones del personaje (divorcio inmediato). False si no le alcanzan."""
        with self.connection:
            self.connection.execute("INSERT OR IGNORE INTO character_settings(account) VALUES (?)", (account,))
            return bool(self.connection.execute("UPDATE character_settings SET hearts = hearts - ? WHERE account = ? AND hearts >= ?",
                                                (count, account, count)).rowcount)

    def level(self, account=1):
        row = self.connection.execute("SELECT level FROM character_levels WHERE account = ?", (account,)).fetchone()
        return row[0] if row else 1

    def set_level(self, level, account=1):
        if type(level) is not int or not 1 <= level <= 99:
            raise ValueError("El nivel del laboratorio debe estar entre 1 y 99")
        if self.get(account) is None:
            raise ValueError("Primero crea un personaje dentro del juego")
        with self.connection:
            self.connection.execute("INSERT INTO character_levels(account, level) VALUES (?, ?) ON CONFLICT(account) DO UPDATE SET level = excluded.level", (account, level))

    def close(self):
        self.connection.close()

    def equipment(self, account=1):
        creation = self.get(account)
        if creation is None:
            raise ValueError("Character does not exist")
        appearance = self.current_appearance(account)
        from servidor.juego.avatar_inventory import equipped_extra
        from servidor.juego.avatar_inventory import avatar_body
        whole,accessories=equipped_extra(self,account)
        # Genero e indice de cuerpo: el receptor (0x5e5668) los pasa tal cual a 0x407a1e.
        return (struct.pack("<BIIIIIIIB",*avatar_body(appearance),*appearance,whole,len(accessories))+b''.join(struct.pack('<I',sn) for sn in accessories)).ljust(230,b'\0')


class NameIndex:
    """Nombre de personaje -> cuenta. Recorrer la tabla en cada consulta dejaba que un solo cliente
    bloqueara el servidor con mensajes a nombres inexistentes; el indice se rehace solo cuando la
    base de datos cambia (data_version para otras conexiones, total_changes para esta)."""

    def __init__(self, connection, key, width=20):
        self.connection, self.key, self.width = connection, key, width
        self.version, self.names = None, {}

    def lookup(self, name):
        wanted = self.key(bytes(name))
        if not wanted:
            return None
        version = (self.connection.execute("PRAGMA data_version").fetchone()[0], self.connection.total_changes)
        if version != self.version:
            names = {}
            for account, creation in self.connection.execute("SELECT account, creation FROM characters ORDER BY account"):
                names.setdefault(self.key(bytes(creation[:self.width])), account)
            self.names, self.version = names, version
        return self.names.get(wanted)
