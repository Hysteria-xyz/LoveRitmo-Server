"""Cuentas del servidor privado: contraseñas con scrypt, sesiones y bloqueos.

Las contraseñas nunca se guardan ni se registran en claro. El protocolo del cliente original usa un
intercambio de claves debil (31 bits), asi que cada jugador debe usar una contraseña exclusiva para
este servidor.

Identificadores de cuenta: empiezan en 10. El inventario usa uid = cuenta * 1000000 + n y reserva
2000000..9999999 para compras, asi que las cuentas 1..9 quedan fuera (la 1 es la del modo local).
"""
if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[2]))
import argparse
import getpass
import hashlib
import hmac
import re
import secrets
import sqlite3
import sys
import threading
import time
from functools import wraps
from pathlib import Path

FIRST_ACCOUNT_ID = 10
MAX_ACCOUNT_ID = 4294  # uid de inventario = cuenta * 1000000 debe caber en uint32
USERNAME = re.compile(r"[A-Za-z0-9_]{3,16}")
PASSWORD_MIN, PASSWORD_MAX = 4, 32
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}
# Tickets de un solo uso para Cuenta Eñeños: sin 0/O ni 1/I para poder dictarlos o escribirlos a mano.
TICKET_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ENENOS_PREFIX = "e"


def serialized(method):
    """Serializa el acceso a SQLite: authenticate calcula scrypt en otro hilo sin bloquear el servidor."""
    @wraps(method)
    def wrapper(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)
    return wrapper


def client_secret(password, transform="plain"):
    """Lo que el cliente envia en el paquete de login segun password_transform."""
    if transform == "md5":
        return hashlib.md5(password.encode("latin-1")).hexdigest()
    return password


def validate_username(username):
    if not isinstance(username, str) or not USERNAME.fullmatch(username):
        raise ValueError("Usuario: 3 a 16 caracteres, solo letras, números y guion bajo")
    return username


def validate_password(password):
    if not isinstance(password, str) or not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        raise ValueError(f"Contraseña: entre {PASSWORD_MIN} y {PASSWORD_MAX} caracteres")
    if any(not 33 <= ord(c) <= 126 for c in password):
        raise ValueError("Contraseña: solo caracteres ASCII visibles, sin espacios")
    return password


def _digest(text):
    return hashlib.sha256(text.encode("latin-1", "replace")).hexdigest()


def _hash(secret, salt):
    return hashlib.scrypt(secret.encode("latin-1"), salt=salt, **SCRYPT)


class AccountStore:
    def __init__(self, path=":memory:", transform="plain", clock=time.time):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path, timeout=10, check_same_thread=False)
        self.lock = threading.RLock()
        self.transform = transform
        self.clock = clock
        if path != ":memory:":
            # Login server y game server pueden ser procesos distintos sobre el mismo archivo.
            self.connection.execute("PRAGMA journal_mode=WAL")
        with self.connection:
            self.connection.execute("""CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY CHECK(id >= 10), username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                salt BLOB NOT NULL, secret_hash BLOB NOT NULL, created REAL NOT NULL,
                banned_until REAL NOT NULL DEFAULT 0, ban_reason TEXT NOT NULL DEFAULT '',
                last_login REAL NOT NULL DEFAULT 0, last_ip TEXT NOT NULL DEFAULT '')""")
            self.connection.execute("""CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY, account INTEGER NOT NULL REFERENCES accounts(id),
                ip TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL, claimed INTEGER NOT NULL DEFAULT 0)""")
            self.connection.execute("""CREATE TABLE IF NOT EXISTS login_failures (
                ip TEXT NOT NULL, username TEXT NOT NULL COLLATE NOCASE, at REAL NOT NULL)""")
            self.connection.execute("CREATE INDEX IF NOT EXISTS login_failures_at ON login_failures(at)")
            self.connection.execute("""CREATE TABLE IF NOT EXISTS ip_bans (
                ip TEXT PRIMARY KEY, until REAL NOT NULL, reason TEXT NOT NULL)""")
            # Cuenta Eñeños: su ID (el `sub` del pase) apunta a una cuenta local, creada la primera vez.
            self.connection.execute("""CREATE TABLE IF NOT EXISTS enenos_links (
                enenos_id INTEGER PRIMARY KEY, account INTEGER NOT NULL UNIQUE REFERENCES accounts(id),
                name TEXT NOT NULL DEFAULT '', linked REAL NOT NULL)""")
            # Solo huellas sha256 del ticket (y de su md5, por si el cliente envia la clave en md5).
            self.connection.execute("""CREATE TABLE IF NOT EXISTS tickets (
                plain_digest TEXT PRIMARY KEY, md5_digest TEXT NOT NULL, account INTEGER NOT NULL,
                ip TEXT NOT NULL, expires REAL NOT NULL)""")
            # Cada pase se canjea una vez: su jti se recuerda mientras podria seguir siendo valido.
            self.connection.execute("""CREATE TABLE IF NOT EXISTS used_passes (
                jti TEXT PRIMARY KEY, expires REAL NOT NULL)""")
            # login_id: lo que el cliente envio como ID al entrar (el ticket); el game server lo usa para
            # encontrar la sesion si el paquete 5 repite ese ID en lugar del usuario.
            if "login_id" not in {row[1] for row in self.connection.execute("PRAGMA table_info(sessions)")}:
                self.connection.execute("ALTER TABLE sessions ADD COLUMN login_id TEXT NOT NULL DEFAULT ''")
            # Genero de la cuenta (0 chico, 1 chica): el juego lo recibe en SC_GAMELOGIN y con el
            # decide que personaje se puede crear.
            if "gender" not in {row[1] for row in self.connection.execute("PRAGMA table_info(accounts)")}:
                self.connection.execute("ALTER TABLE accounts ADD COLUMN gender INTEGER NOT NULL DEFAULT 0")

    # --- cuentas -------------------------------------------------------------------------------
    @serialized
    def create(self, username, password, gender=0):
        validate_username(username)
        validate_password(password)
        if gender not in (0, 1):
            raise ValueError("Género: 0 chico o 1 chica")
        salt = secrets.token_bytes(16)
        digest = _hash(client_secret(password, self.transform), salt)
        with self.connection:
            identifier = self._insert_account(username, salt, digest)
            self.connection.execute("UPDATE accounts SET gender = ? WHERE id = ?", (gender, identifier))
            return identifier

    def gender(self, account):
        with self.lock:
            row = self.connection.execute("SELECT gender FROM accounts WHERE id = ?", (account,)).fetchone()
        return row[0] if row else 0

    @serialized
    def set_gender(self, username, gender):
        if gender not in (0, 1):
            raise ValueError("Género: 0 chico o 1 chica")
        with self.connection:
            if not self.connection.execute("UPDATE accounts SET gender = ? WHERE username = ?", (gender, username)).rowcount:
                raise ValueError("No existe esa cuenta")

    def _insert_account(self, username, salt, digest):
        if self.connection.execute("SELECT 1 FROM accounts WHERE username = ?", (username,)).fetchone():
            raise ValueError("Ese usuario ya existe")
        identifier = max(FIRST_ACCOUNT_ID - 1, self.connection.execute("SELECT COALESCE(MAX(id), 0) FROM accounts").fetchone()[0]) + 1
        if identifier > MAX_ACCOUNT_ID:
            raise ValueError("Se alcanzó el máximo de cuentas admitido por el inventario")
        self.connection.execute("INSERT INTO accounts(id, username, salt, secret_hash, created) VALUES (?, ?, ?, ?, ?)",
                                (identifier, username, salt, digest, self.clock()))
        return identifier

    @serialized
    def set_password(self, username, password):
        validate_password(password)
        salt = secrets.token_bytes(16)
        digest = _hash(client_secret(password, self.transform), salt)
        with self.connection:
            changed = self.connection.execute("UPDATE accounts SET salt = ?, secret_hash = ? WHERE username = ?", (salt, digest, username)).rowcount
        if not changed:
            raise ValueError("No existe ese usuario")

    @serialized
    def ban(self, username, seconds, reason):
        until = self.clock() + seconds if seconds else 2 ** 40
        with self.connection:
            changed = self.connection.execute("UPDATE accounts SET banned_until = ?, ban_reason = ? WHERE username = ?", (until, reason, username)).rowcount
            self.connection.execute("DELETE FROM sessions WHERE account = (SELECT id FROM accounts WHERE username = ?)", (username,))
        if not changed:
            raise ValueError("No existe ese usuario")

    @serialized
    def unban(self, username):
        with self.connection:
            if not self.connection.execute("UPDATE accounts SET banned_until = 0, ban_reason = '' WHERE username = ?", (username,)).rowcount:
                raise ValueError("No existe ese usuario")

    @serialized
    def list(self):
        return self.connection.execute("SELECT id, username, created, banned_until, ban_reason, last_login, last_ip FROM accounts ORDER BY id").fetchall()

    @serialized
    def username(self, account):
        row = self.connection.execute("SELECT username FROM accounts WHERE id = ?", (account,)).fetchone()
        return row[0] if row else None

    # --- bloqueos ------------------------------------------------------------------------------
    @serialized
    def ban_ip(self, ip, seconds, reason):
        with self.connection:
            self.connection.execute("INSERT INTO ip_bans VALUES (?, ?, ?) ON CONFLICT(ip) DO UPDATE SET until = excluded.until, reason = excluded.reason",
                                    (ip, self.clock() + seconds if seconds else 2 ** 40, reason))

    @serialized
    def unban_ip(self, ip):
        with self.connection:
            self.connection.execute("DELETE FROM ip_bans WHERE ip = ?", (ip,))

    @serialized
    def ip_banned(self, ip):
        row = self.connection.execute("SELECT until FROM ip_bans WHERE ip = ?", (ip,)).fetchone()
        return bool(row and row[0] > self.clock())

    def _recent_failures(self, column, value, window):
        return self.connection.execute(f"SELECT COUNT(*) FROM login_failures WHERE {column} = ? AND at > ?",
                                       (value, self.clock() - window)).fetchone()[0]

    @serialized
    def locked(self, ip, username, limits):
        window = limits["login_failure_window_s"]
        # Sin usuario (login directo con ticket) solo cuenta la IP: los fallos anonimos de otras IPs
        # no deben bloquear a nadie.
        return (self._recent_failures("ip", ip, window) >= limits["login_failures_per_ip"]
                or bool(username) and self._recent_failures("username", username, window) >= limits["login_failures_per_account"])

    @serialized
    def record_failure(self, ip, username, limits):
        now = self.clock()
        with self.connection:
            self.connection.execute("INSERT INTO login_failures VALUES (?, ?, ?)", (ip, username[:32], now))
            self.connection.execute("DELETE FROM login_failures WHERE at < ?", (now - max(limits["login_failure_window_s"], limits["lockout_s"]),))
        if self._recent_failures("ip", ip, limits["login_failure_window_s"]) >= limits["login_failures_per_ip"] * 3:
            # Fuerza bruta evidente: se bloquea la IP durante el tiempo de bloqueo.
            self.ban_ip(ip, limits["lockout_s"], "demasiados intentos de login")

    # --- autenticacion ------------------------------------------------------------------------
    def authenticate(self, username, secret, ip, limits):
        """Devuelve (cuenta, None) o (None, motivo). El motivo es para el registro, no para el cliente.

        Puede llamarse desde un hilo: solo las consultas toman el candado; scrypt corre fuera de el.
        """
        with self.lock:
            if self.ip_banned(ip):
                return None, "ip_bloqueada"
            if not isinstance(username, str) or not USERNAME.fullmatch(username):
                self.record_failure(ip, str(username)[:32], limits)
                return None, "usuario_invalido"
            if self.locked(ip, username, limits):
                # Se sigue contando por IP (no por cuenta) para detectar fuerza bruta sin bloquear mas
                # tiempo la cuenta de la victima.
                self.record_failure(ip, "", limits)
                return None, "demasiados_intentos"
            row = self.connection.execute("SELECT id, salt, secret_hash, banned_until FROM accounts WHERE username = ?", (username,)).fetchone()
        # Se calcula el hash aunque la cuenta no exista para no revelar usuarios por tiempo de respuesta.
        salt, expected = (row[1], row[2]) if row else (b"\0" * 16, b"\0" * 32)
        valid = hmac.compare_digest(_hash(secret, salt), expected) and row is not None
        with self.lock:
            if not valid:
                self.record_failure(ip, username, limits)
                return None, "credenciales_incorrectas"
            if row[3] > self.clock():
                return None, "cuenta_suspendida"
            with self.connection:
                self.connection.execute("UPDATE accounts SET last_login = ?, last_ip = ? WHERE id = ?", (self.clock(), ip, row[0]))
            return row[0], None

    @serialized
    def open_session(self, account, ip, ttl, login_id=""):
        token = secrets.token_hex(16)
        now = self.clock()
        with self.connection:
            self.connection.execute("DELETE FROM sessions WHERE expires < ? OR account = ?", (now, account))
            self.connection.execute("INSERT INTO sessions(token, account, ip, created, expires, claimed, login_id) VALUES (?, ?, ?, ?, ?, 0, ?)",
                                    (token, account, ip, now, now + ttl, login_id or ""))
        return token

    @serialized
    def claim_session(self, ip, username=None, account=None, ttl=None, exclude=(), login_id=None):
        """El game server identifica la cuenta por la sesion abierta en el login server.

        El cliente real no envia nada que identifique la cuenta (ver auth_protocol.is_game_login): solo
        la IP. La sesion puede reutilizarse mientras siga vigente (el cliente vuelve a entrar al cambiar
        de canal); con ttl se renueva al usarla. Con varios jugadores detras de la misma IP:
          - una reconexion nunca toma la sesion de una cuenta que ya esta dentro (exclude); un login
            nuevo de esa cuenta si, y el game server cierra entonces la conexion anterior;
          - primero las sesiones recien abiertas en el login server, por orden de llegada;
          - despues las reconexiones, empezando por la cuenta que salio mas recientemente.
        """
        now = self.clock()
        query = "SELECT s.token, s.account FROM sessions s JOIN accounts a ON a.id = s.account WHERE s.ip = ? AND s.expires >= ? AND a.banned_until <= ?"
        params = [ip, now, now]
        excluded = [int(value) for value in exclude]
        if excluded:
            query += " AND (s.claimed = 0 OR s.account NOT IN (%s))" % ",".join("?" * len(excluded))
            params.extend(excluded)
        if account is not None:
            query += " AND s.account = ?"
            params.append(account)
        elif username:
            query += " AND (a.username = ? OR s.login_id = ?)"
            params.extend((username, username))
        elif login_id is not None:
            # El ticket con el que entro al login server: secreto y de esa sesion.
            if not login_id:
                return None
            query += " AND s.login_id = ?"
            params.append(login_id)
        order = " ORDER BY (s.claimed = 0) DESC, CASE WHEN s.claimed = 0 THEN s.created ELSE -s.expires END LIMIT 1"
        row = self.connection.execute(query + order, params).fetchone()
        if row is None:
            return None
        with self.connection:
            if ttl is None:
                self.connection.execute("UPDATE sessions SET claimed = claimed + 1 WHERE token = ?", (row[0],))
            else:
                self.connection.execute("UPDATE sessions SET claimed = claimed + 1, expires = MAX(expires, ?) WHERE token = ?", (now + ttl, row[0]))
        return row[1]

    @serialized
    def refresh_session(self, account, ip, ttl):
        """Al salir del game server la sesion sigue valida ttl segundos, para volver a entrar."""
        with self.connection:
            self.connection.execute("UPDATE sessions SET expires = MAX(expires, ?) WHERE account = ? AND ip = ?", (self.clock() + ttl, account, ip))

    # --- Cuenta Eñeños -------------------------------------------------------------------------
    @serialized
    def redeem_pass(self, claims, ip, ttl, length):
        """Canjea la carga de un pase YA verificado por un ticket de un solo uso.

        Devuelve (usuario local, ticket, vence). Lanza ValueError si el pase ya se uso o la cuenta esta suspendida.
        """
        now = self.clock()
        enenos_id = int(claims["sub"])
        username = f"{ENENOS_PREFIX}{enenos_id}"
        if not USERNAME.fullmatch(username):
            raise ValueError("Eñeños ID demasiado largo para un usuario del juego")
        name = str(claims.get("nombre", ""))[:32]
        with self.connection:
            self.connection.execute("DELETE FROM used_passes WHERE expires < ?", (now,))
            self.connection.execute("DELETE FROM tickets WHERE expires < ?", (now,))
            try:
                self.connection.execute("INSERT INTO used_passes VALUES (?, ?)", (claims["jti"], max(now, claims["exp"]) + 3600))
            except sqlite3.IntegrityError:
                raise ValueError("pase_repetido") from None
            row = self.connection.execute("SELECT l.account, a.banned_until FROM enenos_links l JOIN accounts a ON a.id = l.account WHERE l.enenos_id = ?", (enenos_id,)).fetchone()
            if row is None:
                # Cuenta local sin contraseña utilizable: solo se entra con tickets.
                account = self._insert_account(username, secrets.token_bytes(16), secrets.token_bytes(32))
                self.connection.execute("INSERT INTO enenos_links VALUES (?, ?, ?, ?)", (enenos_id, account, name, now))
            else:
                account = row[0]
                if row[1] > now:
                    raise ValueError("cuenta_suspendida")
                self.connection.execute("UPDATE enenos_links SET name = ? WHERE enenos_id = ?", (name, enenos_id))
            ticket = self._issue_ticket(account, ip, now + ttl, length)
        return username, ticket, now + ttl

    def _issue_ticket(self, account, ip, expires, length):
        self.connection.execute("DELETE FROM tickets WHERE account = ? OR expires < ?", (account, self.clock()))
        ticket = "".join(secrets.choice(TICKET_ALPHABET) for _ in range(length))
        self.connection.execute("INSERT INTO tickets VALUES (?, ?, ?, ?, ?)",
                                (_digest(ticket), _digest(hashlib.md5(ticket.encode("ascii")).hexdigest()), account, ip, expires))
        return ticket

    def password_ticket(self, username, password, ip, limits, ttl, length):
        """Cuentas propias: valida usuario y contraseña (scrypt) y da un ticket. Devuelve (ticket, vence) o (None, motivo)."""
        account, reason = self.authenticate(username, client_secret(password, self.transform) if isinstance(password, str) else "", ip, limits)
        if account is None:
            return None, reason
        with self.lock, self.connection:
            expires = self.clock() + ttl
            return self._issue_ticket(account, ip, expires, length), expires

    @serialized
    def redeem_ticket(self, username, secret, ip, limits):
        """Entrada al login server con un ticket. Devuelve (cuenta, None) o (None, motivo).

        username=None: login directo del cliente, que solo envia el ID (ahi va el ticket).
        """
        if self.ip_banned(ip):
            return None, "ip_bloqueada"
        if username is not None and (not isinstance(username, str) or not USERNAME.fullmatch(username)) or not isinstance(secret, str) or not 6 <= len(secret) <= 64:
            self.record_failure(ip, str(username or "")[:32], limits)
            return None, "usuario_invalido"
        if self.locked(ip, username or "", limits):
            self.record_failure(ip, "", limits)
            return None, "demasiados_intentos"
        now = self.clock()
        candidates = (_digest(secret), _digest(secret.upper()), _digest(secret.lower()))
        query = ("SELECT t.plain_digest, t.account, a.banned_until FROM tickets t JOIN accounts a ON a.id = t.account "
                 "WHERE t.ip = ? AND t.expires >= ? AND (t.plain_digest IN (?, ?, ?) OR t.md5_digest IN (?, ?, ?))")
        params = [ip, now, *candidates, *candidates]
        if username is not None:
            query += " AND a.username = ?"
            params.append(username)
        row = self.connection.execute(query, params).fetchone()
        if row is None:
            self.record_failure(ip, username or "", limits)
            return None, "ticket_invalido"
        with self.connection:
            self.connection.execute("DELETE FROM tickets WHERE plain_digest = ?", (row[0],))
            if row[2] > now:
                return None, "cuenta_suspendida"
            self.connection.execute("UPDATE accounts SET last_login = ?, last_ip = ? WHERE id = ?", (now, ip, row[1]))
        return row[1], None

    @serialized
    def enenos_links(self):
        return self.connection.execute("SELECT l.enenos_id, a.username, l.name, a.id FROM enenos_links l JOIN accounts a ON a.id = l.account ORDER BY l.enenos_id").fetchall()

    def close(self):
        self.connection.close()


# Monedas del personaje (tabla character_settings de la base de personajes). El "oro" de la
# tienda (GMoney) es el campo beat.
CURRENCY_FLAGS = {"oro": "beat", "cash": "cash", "cash-extra": "bonus_cash", "puntos": "points", "corazones": "hearts"}
CURRENCY_MAX = 2147483647


def give_currency(store, config, username, amounts):
    """Suma (o resta, con negativos) monedas al personaje; el jugador las ve al volver a entrar."""
    from servidor.juego.characters import CharacterStore
    row = store.connection.execute("SELECT id FROM accounts WHERE username = ?", (username,)).fetchone()
    if row is None:
        raise ValueError("Esa cuenta no existe")
    characters = CharacterStore(config["characters_database"])
    try:
        profile = characters.profile(row[0])
        for field, amount in amounts.items():
            profile[field] = max(0, min(CURRENCY_MAX, profile[field] + amount))
        characters.update_profile(profile, row[0])
        return "Saldo de {}: oro {:,}, cash {:,}, cash extra {:,}, puntos {:,}, corazones {:,}. Se ve al volver a entrar al juego.".format(
            username, profile["beat"], profile["cash"], profile["bonus_cash"], profile["points"], profile["hearts"])
    finally:
        characters.close()


def main(argv=None):
    from servidor.comun.server_config import load
    parser = argparse.ArgumentParser(description="Administra las cuentas del servidor privado")
    parser.add_argument("--config", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("crear")
    create.add_argument("usuario")
    create.add_argument("--genero", choices=("chico", "chica"), default="chico", help="personaje que se podrá crear")
    gender = sub.add_parser("genero", help="cambia el género de una cuenta que aún no tiene personaje")
    gender.add_argument("usuario")
    gender.add_argument("genero", choices=("chico", "chica"))
    sub.add_parser("clave").add_argument("usuario")
    sub.add_parser("listar")
    sub.add_parser("enenos", help="cuentas vinculadas a Cuenta Eñeños")
    give = sub.add_parser("dar", help="suma oro, cash u otras monedas al personaje de una cuenta")
    give.add_argument("usuario")
    for flag, field in CURRENCY_FLAGS.items():
        give.add_argument(f"--{flag}", dest=field, type=int, default=0)
    ban = sub.add_parser("suspender")
    ban.add_argument("usuario")
    ban.add_argument("--horas", type=float, default=0, help="0 = indefinido")
    ban.add_argument("--motivo", default="suspendida por el administrador")
    sub.add_parser("reactivar").add_argument("usuario")
    ipban = sub.add_parser("bloquear-ip")
    ipban.add_argument("ip")
    ipban.add_argument("--horas", type=float, default=0)
    sub.add_parser("desbloquear-ip").add_argument("ip")
    args = parser.parse_args(argv)
    config = load(args.config)
    store = AccountStore(config["accounts_database"], config["password_transform"])
    try:
        if args.command in ("crear", "clave"):
            password = getpass.getpass("Contraseña (no se muestra): ")
            if password != getpass.getpass("Repite la contraseña: "):
                raise ValueError("Las contraseñas no coinciden")
            if args.command == "crear":
                identifier = store.create(args.usuario, password, int(args.genero == "chica"))
                print(f"Cuenta creada: {args.usuario} (id {identifier}, {args.genero})")
            else:
                store.set_password(args.usuario, password)
                print("Contraseña cambiada.")
        elif args.command == "genero":
            store.set_gender(args.usuario, int(args.genero == "chica"))
            print(f"Género cambiado: {args.genero}. Si la cuenta ya tiene personaje, manda el del personaje.")
        elif args.command == "listar":
            now = time.time()
            for identifier, username, created, banned, reason, last_login, last_ip in store.list():
                state = f"suspendida ({reason})" if banned > now else "activa"
                seen = time.strftime("%Y-%m-%d %H:%M", time.localtime(last_login)) if last_login else "nunca"
                print(f"{identifier:5d}  {username:16s}  {state:30s}  último acceso: {seen} {last_ip}")
        elif args.command == "dar":
            print(give_currency(store, config, args.usuario, {field: getattr(args, field) for field in CURRENCY_FLAGS.values()}))
        elif args.command == "enenos":
            for enenos_id, username, name, identifier in store.enenos_links():
                print(f"Eñeños ID {enenos_id:<12d} usuario {username:16s} cuenta {identifier:5d}  {name}")
        elif args.command == "suspender":
            store.ban(args.usuario, int(args.horas * 3600), args.motivo)
            print("Cuenta suspendida.")
        elif args.command == "reactivar":
            store.unban(args.usuario)
            print("Cuenta reactivada.")
        elif args.command == "bloquear-ip":
            store.ban_ip(args.ip, int(args.horas * 3600), "bloqueo manual")
            print("IP bloqueada.")
        elif args.command == "desbloquear-ip":
            store.unban_ip(args.ip)
            print("IP desbloqueada.")
    except ValueError as error:
        print("Error:", error, file=sys.stderr)
        return 1
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
