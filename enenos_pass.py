"""Pases de Cuenta Eñeños (el «portero» de r2beatlatino/coordinador).

El portero entrega al lanzador un JWT firmado con Ed25519 (RFC 8037) que vale unos minutos:
    header  {"alg":"EdDSA","typ":"JWT","kid":...}
    payload {"iss":"r2beat-portero","aud":"<juego>","sub":"<Eñeños ID>","iat":..,"exp":..,"jti":..,["nombre"]}
Este servidor solo COMPRUEBA pases con la clave publica (JWKS); nunca habla con el portero.

Ed25519 escrito aqui segun RFC 8032 (seccion 5.1) con la biblioteca estandar, porque el servidor no
depende de paquetes externos. Verificar no maneja secretos, asi que no necesita tiempo constante.
`sign` existe solo para las pruebas.
"""
import base64
import hashlib
import json
import time

P = 2 ** 255 - 19
L = 2 ** 252 + 27742317777372353535851937790883648493
D = -121665 * pow(121666, P - 2, P) % P
SQRT_M1 = pow(2, (P - 1) // 4, P)
_GY = 4 * pow(5, P - 2, P) % P


def _recover_x(y, sign):
    if y >= P:
        return None
    x2 = (y * y - 1) * pow(D * y * y + 1, P - 2, P) % P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (P + 3) // 8, P)
    if (x * x - x2) % P:
        x = x * SQRT_M1 % P
    if (x * x - x2) % P:
        return None
    if x & 1 != sign:
        x = P - x
    return x


_BX = _recover_x(_GY, 0)
BASE = (_BX, _GY, 1, _BX * _GY % P)


def _add(a, b):
    x1, y1, z1, t1 = a
    x2, y2, z2, t2 = b
    A = (y1 - x1) * (y2 - x2) % P
    B = (y1 + x1) * (y2 + x2) % P
    C = 2 * t1 * t2 * D % P
    Dd = 2 * z1 * z2 % P
    E, F, G, H = B - A, Dd - C, Dd + C, B + A
    return (E * F % P, G * H % P, F * G % P, E * H % P)


def _mul(scalar, point):
    result = (0, 1, 1, 0)
    while scalar:
        if scalar & 1:
            result = _add(result, point)
        point = _add(point, point)
        scalar >>= 1
    return result


def _equal(a, b):
    return (a[0] * b[2] - b[0] * a[2]) % P == 0 and (a[1] * b[2] - b[1] * a[2]) % P == 0


def _compress(point):
    zinv = pow(point[2], P - 2, P)
    x, y = point[0] * zinv % P, point[1] * zinv % P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _decompress(data):
    if len(data) != 32:
        return None
    y = int.from_bytes(data, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    return None if x is None else (x, y, 1, x * y % P)


def _hint(data):
    return int.from_bytes(hashlib.sha512(data).digest(), "little")


def verify(public, message, signature):
    if len(public) != 32 or len(signature) != 64:
        return False
    A = _decompress(public)
    R = _decompress(signature[:32])
    if A is None or R is None:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= L:
        return False
    h = _hint(signature[:32] + public + message) % L
    return _equal(_mul(s, BASE), _add(R, _mul(h, A)))


def _secret_scalar(seed):
    digest = hashlib.sha512(seed).digest()
    a = int.from_bytes(digest[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, digest[32:]


def public_key(seed):
    return _compress(_mul(_secret_scalar(seed)[0], BASE))


def sign(seed, message):
    """Solo para pruebas: firma como lo haria el portero."""
    a, prefix = _secret_scalar(seed)
    public = _compress(_mul(a, BASE))
    r = _hint(prefix + message) % L
    R = _compress(_mul(r, BASE))
    s = (r + _hint(R + public + message) % L * a) % L
    return R + s.to_bytes(32, "little")


# --- JWT ---------------------------------------------------------------------------------------
def b64u(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64u(text):
    if not isinstance(text, str) or not text or len(text) > 4096:
        raise ValueError("base64url invalido")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def load_jwks(document):
    """{kid: clave publica} de las claves Ed25519 de un JWKS (el /clave-publica del portero)."""
    keys = {}
    for key in (document or {}).get("keys", []):
        if key.get("kty") == "OKP" and key.get("crv") == "Ed25519" and key.get("alg", "EdDSA") == "EdDSA":
            raw = unb64u(key["x"])
            if len(raw) == 32:
                keys[str(key.get("kid", ""))] = raw
    if not keys:
        raise ValueError("El JWKS no trae ninguna clave Ed25519")
    return keys


class PassRejected(Exception):
    """El motivo va al registro del servidor; al lanzador solo le llega un rechazo generico."""


def check_pass(token, keys, issuer, audience, now=None, leeway=30, max_lifetime=900):
    """Devuelve la carga de un pase valido o lanza PassRejected. No mira jti repetidos (eso lo hace quien canjea)."""
    if not isinstance(token, str) or len(token) > 4096 or token.count(".") != 2:
        raise PassRejected("formato")
    head, body, signature = token.split(".")
    try:
        header = json.loads(unb64u(head))
        claims = json.loads(unb64u(body))
        raw_signature = unb64u(signature)
    except (ValueError, TypeError):
        raise PassRejected("formato") from None
    if not isinstance(header, dict) or not isinstance(claims, dict) or header.get("alg") != "EdDSA":
        raise PassRejected("algoritmo")
    kid = str(header.get("kid", ""))
    candidates = [keys[kid]] if kid in keys else list(keys.values())
    message = f"{head}.{body}".encode("ascii")
    if not any(verify(key, message, raw_signature) for key in candidates):
        raise PassRejected("firma")
    now = time.time() if now is None else now
    if claims.get("iss") != issuer:
        raise PassRejected("emisor")
    if claims.get("aud") != audience:
        raise PassRejected("juego")
    exp, iat = claims.get("exp"), claims.get("iat", 0)
    if not isinstance(exp, int) or exp + leeway < now:
        raise PassRejected("vencido")
    if not isinstance(iat, int) or iat - leeway > now or exp - iat > max_lifetime:
        raise PassRejected("fechas")
    if not isinstance(claims.get("jti"), str) or not 8 <= len(claims["jti"]) <= 64:
        raise PassRejected("jti")
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub.isdigit() or not 0 < int(sub) < 2 ** 63:
        raise PassRejected("sujeto")
    return claims
