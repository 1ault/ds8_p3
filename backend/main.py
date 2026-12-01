# Backend EV SmartCharge: arranque del servicio.
#
# Tareas concurrentes (asyncio):
#   * procesar_mqtt   : consume telemetria/eventos/ACK del nodo -> SQLite -> SSE
#   * subir_nube      : sube la ultima lectura a ThingSpeak (canal)
#   * talkback        : trae comandos escritos en ThingSpeak y los envia al nodo
#   * servidor web    : panel en tiempo real (SSE) + API REST
#
# Uso:
#     python -m backend.main

from __future__ import annotations

import asyncio
import base64
import hmac
import json
import logging
import signal
import time
from pathlib import Path

from aiohttp import web

from . import config
from .cloud import ThingSpeak
from .commands import CommandService, parsear_texto
from .mqtt_bridge import MqttBridge
from .storage import Storage

log = logging.getLogger("backend")
STATIC = Path(__file__).parent / "static"


class Hub:
    # Difunde eventos a los navegadores conectados por SSE.

    def __init__(self):
        self.clientes: set[asyncio.Queue] = set()

    def emitir(self, tipo, datos):
        for q in list(self.clientes):
            if q.qsize() < 200:
                q.put_nowait((tipo, datos))


class Servicio:
    def __init__(self, cfg):
        self.cfg = cfg
        self.storage = Storage(cfg.db_path)
        self.hub = Hub()
        self.bridge = None
        self.cmds = None
        self.nube = ThingSpeak(cfg)
        self.ultima = None
        self.estado_nodo = {}

    async def iniciar(self):
        self.bridge = MqttBridge(self.cfg, asyncio.get_running_loop())
        self.cmds = CommandService(self.cfg, self.storage, self.bridge, self.hub.emitir)
        self.bridge.iniciar()
        self.ultima = self.storage.ultima_lectura()

    async def procesar_mqtt(self):
        while True:
            dev, canal, d, _retain = await self.bridge.cola.get()
            if isinstance(d, dict) and "ts_ms" in d:
                d["ts"] = d["ts_ms"] / 1000.0     # el nodo envia ms enteros (float32 en la Pico)
            try:
                if canal == "telemetry":
                    nuevo = self.storage.guardar_lectura(d)
                    if nuevo:
                        self.ultima_tele = d
                        self.hub.emitir("telemetria", d)
                elif canal == "events":
                    if self.storage.guardar_evento(d):
                        self.hub.emitir("evento", d)
                        log.info("evento %s %s", d.get("type"), d.get("data"))
                elif canal == "ack":
                    self.cmds.recibir_ack(d)
                elif canal == "status":
                    self.estado_nodo = d
                    self.storage.tocar_dispositivo(dev, firmware=d.get("fw"), ip=d.get("ip"),
                                                   online=d.get("online"), arranques=d.get("boots"))
                    self.hub.emitir("status", d)
                elif canal == "history":
                    self.hub.emitir("historial_nodo", d)
            except Exception:  # noqa: BLE001
                log.exception("error procesando %s/%s", dev, canal)

    async def subir_nube(self):
        while True:
            await asyncio.sleep(2)
            t = getattr(self, "ultima_tele", None)
            if t and await self.nube.subir(t):
                self.hub.emitir("nube", self.nube.estado())

    async def talkback(self):
        while True:
            await asyncio.sleep(self.cfg.talkback_interval_s)
            texto = await self.nube.siguiente_comando()
            if texto:
                cmd, args = parsear_texto(texto)
                log.info("TalkBack -> %s %s", cmd, args)
                asyncio.create_task(self.cmds.enviar(cmd, args, origen="thingspeak"))

    def estado(self):
        return {"lectura": self.storage.ultima_lectura(), "nodo": self.estado_nodo,
                "dispositivos": self.storage.dispositivos(),
                "broker": {"host": self.cfg.mqtt_host, "conectado": self.bridge.conectado,
                           "recibidos": self.bridge.recibidos},
                "nube": self.nube.estado(), "ts": time.time()}


# ------------------------------------------------------------------- web
def _credenciales_ok(cfg, cabecera):
    # Sin PANEL_PASSWORD el panel queda abierto (solo para desarrollo local).
    if not cfg.panel_password:
        return True
    if not cabecera or not cabecera.startswith("Basic "):
        return False
    try:
        usuario, _, clave = base64.b64decode(cabecera[6:].strip()).decode("utf-8").partition(":")
    except (ValueError, UnicodeDecodeError):
        return False
    return (hmac.compare_digest(usuario, cfg.panel_user)
            and hmac.compare_digest(clave, cfg.panel_password))


def crear_app(srv: Servicio) -> web.Application:
    @web.middleware
    async def exigir_auth(request, handler):
        if _credenciales_ok(srv.cfg, request.headers.get("Authorization", "")):
            return await handler(request)
        return web.Response(
            status=401,
            text="EV SmartCharge: autenticacion requerida\n",
            headers={"WWW-Authenticate": 'Basic realm="EV SmartCharge"'},
        )

    app = web.Application(middlewares=[exigir_auth])
    rutas = web.RouteTableDef()
    if not srv.cfg.panel_password:
        log.warning("panel sin autenticacion (define PANEL_PASSWORD en .env)")

    @rutas.get("/")
    async def index(_r):
        return web.FileResponse(STATIC / "index.html")

    @rutas.get("/api/estado")
    async def api_estado(_r):
        return web.json_response(srv.estado())

    @rutas.get("/api/historico")
    async def api_hist(r):
        return web.json_response(srv.storage.historico(float(r.query.get("horas", 1))))

    @rutas.get("/api/eventos")
    async def api_eventos(r):
        return web.json_response(srv.storage.eventos(int(r.query.get("n", 30))))

    @rutas.get("/api/comandos")
    async def api_cmds(r):
        return web.json_response(srv.storage.comandos(int(r.query.get("n", 20))))

    @rutas.get("/api/sesiones")
    async def api_ses(_r):
        return web.json_response(srv.storage.sesiones())

    @rutas.get("/api/estadisticas")
    async def api_stats(r):
        return web.json_response(srv.storage.estadisticas(float(r.query.get("horas", 24))))

    @rutas.post("/api/comando")
    async def api_cmd(r):
        try:
            body = await r.json()
        except json.JSONDecodeError:
            return web.json_response({"ok": False, "error": "JSON invalido"}, status=400)
        res = await srv.cmds.enviar(body.get("cmd"), body.get("args") or {}, origen="panel")
        return web.json_response(res, status=200 if res.get("estado") != "INVALIDO" else 400)

    @rutas.get("/api/stream")
    async def stream(r):
        resp = web.StreamResponse(headers={"Content-Type": "text/event-stream",
                                           "Cache-Control": "no-cache"})
        await resp.prepare(r)
        q: asyncio.Queue = asyncio.Queue()
        srv.hub.clientes.add(q)
        try:
            while True:
                try:
                    tipo, datos = await asyncio.wait_for(q.get(), 15)
                    await resp.write(("event: %s\ndata: %s\n\n" % (tipo, json.dumps(datos))).encode())
                except asyncio.TimeoutError:
                    await resp.write(b": keepalive\n\n")
        except (ConnectionResetError, asyncio.CancelledError):
            pass
        finally:
            srv.hub.clientes.discard(q)
        return resp

    app.add_routes(rutas)
    app.router.add_static("/static", STATIC)
    return app


async def principal():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)-8s %(message)s",
                        datefmt="%H:%M:%S")
    cfg = config.cargar()
    if not cfg.panel_password and cfg.web_host not in ("127.0.0.1", "localhost"):
        raise SystemExit("PANEL_PASSWORD es obligatorio si WEB_HOST no es local")
    srv = Servicio(cfg)
    await srv.iniciar()
    log.info("SQLite en %s | nube ThingSpeak %s | TalkBack %s", cfg.db_path,
             "ACTIVA" if srv.nube.activa else "desactivada",
             "ACTIVO" if srv.nube.talkback else "desactivado")
    tareas = [asyncio.create_task(srv.procesar_mqtt()), asyncio.create_task(srv.subir_nube()),
              asyncio.create_task(srv.talkback())]
    runner = web.AppRunner(crear_app(srv), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, cfg.web_host, cfg.web_port).start()
    log.info("panel en http://%s:%d", cfg.web_host, cfg.web_port)
    parar = asyncio.Event()
    try:
        asyncio.get_running_loop().add_signal_handler(signal.SIGINT, parar.set)
    except NotImplementedError:
        pass  # Windows: Ctrl+C lanza KeyboardInterrupt
    try:
        await parar.wait()
    finally:
        for t in tareas:
            t.cancel()
        srv.bridge.detener()
        await srv.nube.cerrar()
        await runner.cleanup()
        srv.storage.cerrar()


if __name__ == "__main__":
    try:
        asyncio.run(principal())
    except KeyboardInterrupt:
        pass
