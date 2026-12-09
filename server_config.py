"""Configuracion del servidor privado (login server + game server).

El archivo server.json (no se sube al repositorio) se crea a partir de server.example.json.
Modo "local": comportamiento original del laboratorio (solo 127.0.0.1, una cuenta, sin contraseña).
Modo "public": cuentas reales, escucha en bind_address y anuncia public_address a los clientes.
"""
import ipaddress
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent

DEFAULTS = {
    "mode": "local",
    "bind_address": "127.0.0.1",
    "public_address": "127.0.0.1",
    "login_port": 16101,
    "game_port": 16102,
    "bkg_port": 16180,
    "accounts_database": "data/accounts.sqlite",
    "characters_database": "data/characters.sqlite",
    "allow_registration": False,
    "password_transform": "plain",
    "max_connections": 200,
    "max_connections_per_ip": 6,
    "handshake_timeout_s": 15,
    "idle_timeout_s": 120,
    "max_packets_per_second": 300,
    "login_failures_per_ip": 8,
    "login_failures_per_account": 5,
    "login_failure_window_s": 300,
    "lockout_s": 900,
    "session_ttl_s": 120,
    "capture_login_layout": False,
}

MODES = ("local", "public")
PASSWORD_TRANSFORMS = ("plain", "md5")


def _address(value, field):
    try:
        return str(ipaddress.IPv4Address(value))
    except (ipaddress.AddressValueError, ValueError) as error:
        raise ValueError(f"{field}: se espera una IPv4 como 203.0.113.7") from error


def _integer(value, field, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{field}: debe ser un entero entre {minimum} y {maximum}")
    return value


def validate(raw):
    unknown = set(raw) - set(DEFAULTS) - {"_comentario"}
    if unknown:
        raise ValueError("Opciones desconocidas en server.json: " + ", ".join(sorted(unknown)))
    config = {**DEFAULTS, **{k: v for k, v in raw.items() if k in DEFAULTS}}
    if config["mode"] not in MODES:
        raise ValueError("mode: usa 'local' o 'public'")
    config["bind_address"] = _address(config["bind_address"], "bind_address")
    config["public_address"] = _address(config["public_address"], "public_address")
    # El parche del cliente reemplaza IP de 15 caracteres: una IPv4 siempre cabe.
    for field in ("login_port", "game_port", "bkg_port"):
        _integer(config[field], field, 1024, 65535)
    if len({config["login_port"], config["game_port"], config["bkg_port"]}) != 3:
        raise ValueError("login_port, game_port y bkg_port deben ser distintos")
    if config["password_transform"] not in PASSWORD_TRANSFORMS:
        raise ValueError("password_transform: usa 'plain' o 'md5'")
    for field, low, high in (("max_connections", 1, 5000), ("max_connections_per_ip", 1, 100),
                             ("handshake_timeout_s", 3, 120), ("idle_timeout_s", 30, 3600),
                             ("max_packets_per_second", 20, 10000), ("login_failures_per_ip", 1, 1000),
                             ("login_failures_per_account", 1, 1000), ("login_failure_window_s", 10, 86400),
                             ("lockout_s", 10, 604800), ("session_ttl_s", 10, 3600)):
        _integer(config[field], field, low, high)
    for field in ("allow_registration", "capture_login_layout"):
        if type(config[field]) is not bool:
            raise ValueError(f"{field}: debe ser true o false")
    if config["mode"] == "local":
        if config["bind_address"] != "127.0.0.1":
            raise ValueError("El modo local solo escucha en 127.0.0.1; usa mode 'public' para abrir el servidor")
    elif config["capture_login_layout"] and config["bind_address"] != "127.0.0.1":
        raise ValueError("capture_login_layout solo se permite con bind_address 127.0.0.1 (pruebas en tu PC)")
    for field in ("accounts_database", "characters_database"):
        path = Path(config[field])
        config[field] = path if path.is_absolute() else BASE / path
    return config


def load(path=None):
    path = Path(path) if path else BASE / "server.json"
    if not path.is_file():
        return validate({})
    return validate(json.loads(path.read_text(encoding="utf-8-sig")))
