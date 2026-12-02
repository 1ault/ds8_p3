# ---------------------------------------------------------------------------
# Pruebas del login del panel (cookie firmada, sin ventana emergente).
# ---------------------------------------------------------------------------
#
# Se levanta la app web de verdad en un puerto libre, con un servicio de
# mentira que solo tiene la configuracion y una base SQLite temporal (las
# rutas que se prueban no usan MQTT).

import asyncio
import base64
import time
from types import SimpleNamespace

import aiohttp
from aiohttp import web

from backend import auth
from backend.config import Config
from backend.main import crear_app
from backend.storage import Storage

CLAVE = "clave-de-prueba"


def _cfg():
    cfg = Config()
    cfg.panel_user = "admin"
    cfg.panel_password = CLAVE
    cfg.panel_secret = "secreto-de-prueba"
    return cfg


def test_token_valido_alterado_y_vencido():
    tok = auth.crear_token("admin", "s1")
    assert auth.verificar_token(tok, "s1")["u"] == "admin"
    assert auth.verificar_token(tok, "otro") is None
    cuerpo, _, firma = tok.partition(".")
    assert auth.verificar_token(cuerpo + "x." + firma, "s1") is None
    assert auth.verificar_token(auth.crear_token("admin", "s1", duracion_s=-1), "s1") is None
    assert auth.verificar_token(None, "s1") is None


def test_login_cookie_y_sin_popup(tmp_path):
    async def run():
        st = Storage(tmp_path / "panel.db")
        srv = SimpleNamespace(cfg=_cfg(), storage=st, csms=None)
        runner = web.AppRunner(crear_app(srv))
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        base = "http://127.0.0.1:%d" % site._server.sockets[0].getsockname()[1]
        try:
            # unsafe=True: aiohttp por defecto no guarda cookies de una IP
            # (127.0.0.1); un navegador si las guarda.
            async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as http:
                # Sin sesion: la API dice 401 en JSON y SIN WWW-Authenticate
                # (esa cabecera es la que abria la ventana del navegador).
                async with http.get(base + "/api/idtags") as r:
                    assert r.status == 401
                    assert "WWW-Authenticate" not in r.headers
                # Una pagina manda al login.
                async with http.get(base + "/", allow_redirects=False) as r:
                    assert r.status == 302 and r.headers["Location"] == "/login"
                async with http.get(base + "/login") as r:
                    assert r.status == 200 and "Entrar" in await r.text()
                # Clave mala: vuelve al login con error y sin cookie.
                t0 = time.monotonic()
                async with http.post(base + "/login", data={"usuario": "admin", "clave": "no"},
                                     allow_redirects=False) as r:
                    assert r.headers["Location"] == "/login?error=1"
                    assert auth.NOMBRE_COOKIE not in r.cookies
                assert time.monotonic() - t0 >= 0.4
                # Clave buena: cookie httponly y la API responde.
                async with http.post(base + "/login", data={"usuario": "admin", "clave": CLAVE},
                                     allow_redirects=False) as r:
                    assert r.status == 302 and r.headers["Location"] == "/"
                    galleta = r.cookies[auth.NOMBRE_COOKIE]
                    assert galleta["httponly"] and galleta["samesite"] == "Strict"
                async with http.get(base + "/api/idtags") as r:
                    assert r.status == 200 and len((await r.json())["idtags"]) == 4
                # Salir borra la cookie.
                async with http.post(base + "/logout", allow_redirects=False) as r:
                    assert r.headers["Location"] == "/login"
                http.cookie_jar.clear()
                async with http.get(base + "/api/idtags") as r:
                    assert r.status == 401
            # curl y los scripts pueden seguir usando Basic Auth.
            basic = "Basic " + base64.b64encode(("admin:" + CLAVE).encode()).decode()
            async with aiohttp.ClientSession(headers={"Authorization": basic}) as http:
                async with http.get(base + "/api/idtags") as r:
                    assert r.status == 200
        finally:
            await runner.cleanup()
            st.cerrar()

    asyncio.run(run())
