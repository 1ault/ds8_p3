# Sesiones del panel con una cookie firmada (HMAC-SHA256).
#
# Antes el panel pedia usuario y clave con la ventana del navegador (Basic
# Auth). Esa ventana no aparece en todos los navegadores (por ejemplo, en el
# panel del navegador de algunas apps) y no hay forma de "cerrar sesion".
# Ahora hay una pagina /login: al entrar, el servidor deja una cookie con el
# usuario y la hora de vencimiento, firmada con un secreto. Nadie puede
# inventarse o alterar la cookie sin el secreto, y el servidor no tiene que
# guardar ninguna sesion.
#
#   cookie = <cuerpo en base64>.<firma>
#   cuerpo = {"u": "admin", "exp": 1767312000}
#
# El secreto sale de PANEL_SECRET. Si no esta definido se genera uno al azar
# cada vez que arranca el backend: funciona igual, solo que al reiniciar hay
# que volver a entrar.

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

NOMBRE_COOKIE = "evcharge_sesion"
DURACION_S = 8 * 3600


def secreto_nuevo() -> str:
    return secrets.token_hex(32)


def _b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).decode("ascii").rstrip("=")


def _de_b64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def _firma(cuerpo: str, secreto: str) -> str:
    return hmac.new(secreto.encode("utf-8"), cuerpo.encode("utf-8"), hashlib.sha256).hexdigest()


def crear_token(usuario: str, secreto: str, duracion_s: int = DURACION_S) -> str:
    cuerpo = _b64(json.dumps({"u": usuario, "exp": int(time.time()) + duracion_s},
                             separators=(",", ":")).encode("utf-8"))
    return "%s.%s" % (cuerpo, _firma(cuerpo, secreto))


def verificar_token(token: str | None, secreto: str) -> dict | None:
    # Devuelve el contenido si la firma es correcta y no vencio; si no, None.
    if not token or "." not in token:
        return None
    cuerpo, _, firma = token.partition(".")
    if not hmac.compare_digest(firma, _firma(cuerpo, secreto)):
        return None
    try:
        datos = json.loads(_de_b64(cuerpo).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(datos, dict) or int(datos.get("exp", 0)) < int(time.time()):
        return None
    return datos


def credenciales_validas(usuario: str, clave: str, cfg) -> bool:
    # Las dos comparaciones se hacen siempre y en tiempo constante, para no
    # dar pistas por cuanto tarda la respuesta.
    usuario_ok = hmac.compare_digest((usuario or "").encode("utf-8"),
                                     cfg.panel_user.encode("utf-8"))
    clave_ok = hmac.compare_digest((clave or "").encode("utf-8"),
                                   cfg.panel_password.encode("utf-8"))
    return usuario_ok and clave_ok
