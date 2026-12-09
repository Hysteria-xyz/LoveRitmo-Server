"""Cuentas del servidor privado: contraseñas con scrypt, sesiones y bloqueos.

Las contraseñas nunca se guardan ni se registran en claro. El protocolo del cliente original usa un
intercambio de claves debil (31 bits), asi que cada jugador debe usar una contraseña exclusiva para
este servidor.

Identificadores de cuenta: empiezan en 10. El inventario usa uid = cuenta * 1000000 + n y reserva
2000000..9999999 para compras, asi que las cuentas 1..9 quedan fuera (la 1 es la del modo local).
"""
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

    # --- cuentas -------------------------------------------------------------------------------
    @serialized
    def create(self, username, password):
        validate_username(username)
        validate_password(password)
        salt = secrets.token_bytes(16)
        digest = _hash(client_secret(password, self.transform), salt)
        with self.connection:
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
        return (self._recent_failures("ip", ip, window) >= limits["login_failures_per_ip"]
                or self._recent_failures("username", username, window) >= limits["login_failures_per_account"])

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
    def open_session(self, account, ip, ttl):
        token = secrets.token_hex(16)
        now = self.clock()
        with self.connection:
            self.connection.execute("DELETE FROM sessions WHERE expires < ? OR account = ?", (now, account))
            self.connection.execute("INSERT INTO sessions VALUES (?, ?, ?, ?, ?, 0)", (token, account, ip, now, now + ttl))
        return token

    @serialized
    def claim_session(self, ip, username=None):
        """El game server identifica la cuenta por la sesion abierta en el login server.

        Si el paquete de entrada trae el usuario, se exige que coincida; si no, se toma la sesion
        mas reciente de esa IP (dos jugadores detras de la misma IP deben entrar uno por vez).
        """
        now = self.clock()
        query = "SELECT s.token, s.account FROM sessions s JOIN accounts a ON a.id = s.account WHERE s.ip = ? AND s.expires >= ? AND s.claimed = 0 AND a.banned_until <= ?"
        params = [ip, now, now]
        if username:
            query += " AND a.username = ?"
            params.append(username)
        row = self.connection.execute(query + " ORDER BY s.created DESC LIMIT 1", params).fetchone()
        if row is None:
            return None
        with self.connection:
            self.connection.execute("UPDATE sessions SET claimed = 1 WHERE token = ?", (row[0],))
        return row[1]

    def close(self):
        self.connection.close()


def main(argv=None):
    from server_config import load
    parser = argparse.ArgumentParser(description="Administra las cuentas del servidor privado")
    parser.add_argument("--config", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("crear").add_argument("usuario")
    sub.add_parser("clave").add_argument("usuario")
    sub.add_parser("listar")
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
                print(f"Cuenta creada: {args.usuario} (id {store.create(args.usuario, password)})")
            else:
                store.set_password(args.usuario, password)
                print("Contraseña cambiada.")
        elif args.command == "listar":
            now = time.time()
            for identifier, username, created, banned, reason, last_login, last_ip in store.list():
                state = f"suspendida ({reason})" if banned > now else "activa"
                seen = time.strftime("%Y-%m-%d %H:%M", time.localtime(last_login)) if last_login else "nunca"
                print(f"{identifier:5d}  {username:16s}  {state:30s}  último acceso: {seen} {last_ip}")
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
