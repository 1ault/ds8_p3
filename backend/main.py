# Backend EV SmartCharge: arranque del servicio.
#
# Tareas concurrentes (asyncio):
#   * procesar_mqtt   : consume telemetria/eventos/ACK del nodo -> SQLite -> SSE
#   * subir_nube      : sube la ultima lectura a ThingSpeak (canal)
#   * talkback        : trae comandos escritos en ThingSpeak y los envia al nodo
#   * servidor web    : panel en tiempo real (SSE) + API REST
#   * broker local    : MQTT dentro del backend (modo hibrido, LOCAL_BROKER=1).
#                       La Pico se conecta aqui primero y el panel sigue
#                       funcionando sin internet; lo que llega se copia a
#                       HiveMQ y la lectura se sube a ThingSpeak cuando hay red.
#
# RFID (pago prepago SIMULADO):
#   evento "rfid" del nodo     -> se busca la manilla en idtags; si esta
#                                 bloqueada o sin saldo se registra
#                                 "rfid_rechazado" y se manda `stop` al nodo
#   evento "session_end"       -> storage cobra costo al saldo (una sola vez)
#   GET  /api/idtags           -> manillas, saldo y ultima transaccion
#   GET  /api/pagos[?uid=...]  -> historial de pagos (por manilla) y totales
#   POST /api/idtags/recargar  -> {"uid": "01:02:03:04", "monto": 5}
#
# OCPP 1.6J (opcional, OCPP_ENABLED=1; ver docs/ocpp_rfid.md):
#   * ocpp            : gateway que traduce MQTT <-> OCPP con la CSMS
#   * /ocpp/<id>      : CSMS minima de demo (OCPP_CSMS_DEMO=1)
#   GET  /api/ocpp         -> estado del gateway y ultimos mensajes
#   POST /api/ocpp/remoto  -> {"accion": "RemoteStartTransaction", "payload": {...}}
#                             la CSMS de demo se lo pide al cargador
#   Con OCPP activo, la decision sobre una manilla la toma la CSMS (Authorize)
#   y no revisar_rfid: asi hay un solo lugar que puede mandar `stop`.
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

from . import auth, certificados, config
from .broker_local import BrokerLocal
from .cloud import ThingSpeak
from .commands import CommandService, firmar_cuerpo, parsear_texto
from .mqtt_bridge import crear_puentes
from .ocpp_csms import CsmsDemo
from .ocpp_gateway import OcppError, OcppGateway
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
        self.broker = None
        self.cmds = None
        self.nube = ThingSpeak(cfg)
        self.ultima = None
        self.estado_nodo = {}
        self.ocpp = None
        self.csms = None
        # Lista de manillas que se le publico a la Pico: su contenido (para
        # saber si cambio) y su hora (la "version" que la Pico informa en la
        # telemetria como wallet_ts).
        self.lista_publicada = None
        self.lista_ts = 0

    async def iniciar(self):
        ca_local = await self.iniciar_broker_local()
        self.bridge = crear_puentes(self.cfg, asyncio.get_running_loop(), ca_local)
        self.cmds = CommandService(self.cfg, self.storage, self.bridge, self.hub.emitir)
        self.bridge.iniciar()
        self.ultima = self.storage.ultima_lectura()
        if self.cfg.ocpp_csms_demo:
            self.csms = CsmsDemo(self.cfg, self.storage)
        if self.cfg.ocpp_enabled:
            self.ocpp = OcppGateway(self.cfg, self.storage, self.cmds, self.hub.emitir)

    async def iniciar_broker_local(self) -> str:
        # Arranca el broker local. Devuelve la ruta de la CA con la que el
        # backend valida su certificado ("" si va sin TLS o esta apagado).
        if not self.cfg.local_broker:
            return ""
        contexto, ca = None, ""
        if self.cfg.local_broker_tls:
            try:
                # La primera vez se crean los certificados (hace falta openssl,
                # que viene con Git). La Pico necesita la CA en secretos.py.
                if not certificados.existen():
                    certificados.generar()
                    log.info("certificados del broker local creados en %s", certificados.CARPETA)
                if certificados.escribir_en_secretos(certificados.ca_base64()):
                    log.info("MQTT_CA_LOCAL al dia en firmware/secretos.py")
                contexto = certificados.contexto_servidor()
                ca = str(certificados.CARPETA / "ca.crt")
            except (OSError, RuntimeError, ValueError) as exc:
                log.warning("broker local SIN TLS: no hay certificados (%s)", exc)
        self.broker = BrokerLocal(self.cfg.local_broker_host, self.cfg.local_broker_port,
                                  contexto, self.cfg.local_broker_user,
                                  self.cfg.local_broker_password)
        try:
            await self.broker.iniciar()
        except OSError as exc:
            # El puerto ocupado no impide arrancar: queda solo la nube.
            log.error("no se pudo abrir el broker local (%s); solo HiveMQ", exc)
            self.broker = None
        return ca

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
                        if self.ocpp:
                            self.ocpp.recibir("telemetry", d)
                elif canal == "events":
                    if self.storage.guardar_evento(d):
                        self.hub.emitir("evento", d)
                        log.info("evento %s %s", d.get("type"), d.get("data"))
                        self.revisar_rfid(dev, d)
                        if self.ocpp:
                            self.ocpp.recibir("events", d)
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

    def revisar_rfid(self, dev, evento):
        # Reacciona a los eventos del RFID despues de guardarlos.
        #   rfid (ok)    : la Pico ya autorizo con su billetera (la copia
        #                  local de saldos). Aqui se confirma contra idtags,
        #                  como segunda revision: si la manilla no existe,
        #                  esta bloqueada o no tiene saldo (por ejemplo, se
        #                  bloqueo hace un instante y la lista nueva aun no
        #                  llego), se registra "rfid_rechazado" y se ordena
        #                  `stop`.
        #   session_end  : el cobro ya lo hizo guardar_evento; solo se avisa
        #                  al panel para refrescar los saldos.
        tipo = evento.get("type")
        datos = evento.get("data") or {}
        if tipo == "rfid" and datos.get("ok") and getattr(self, "ocpp", None) is None:
            ok, nombre, saldo = self.storage.autorizar_uid(datos.get("uid"))
            if not ok:
                motivo = ("desconocida" if nombre is None else
                          "sin saldo" if saldo is not None and saldo <= 0 else "bloqueada")
                info = {"uid": datos.get("uid"), "idtag": nombre, "saldo_usd": saldo,
                        "motivo": motivo}
                self.storage.registrar_evento_backend(dev, "rfid_rechazado", info, "warning")
                self.hub.emitir("evento", {"type": "rfid_rechazado", "level": "warning",
                                           "data": info})
                log.warning("manilla %s rechazada (%s): se detiene la sesion",
                            datos.get("uid"), motivo)
                asyncio.create_task(self.cmds.enviar("stop", {}, origen="rfid", device=dev))
            self.hub.emitir("idtags", self.storage.idtags())
        elif tipo in ("rfid", "session_end", "rfid_denegado"):
            self.hub.emitir("idtags", self.storage.idtags())

    def publicar_manillas(self, dev=None) -> bool:
        # Publica la lista firmada de manillas y saldos para la billetera de
        # la Pico (firmware/billetera.py), RETENIDA en el broker: la Pico la
        # recibe apenas se conecta, aunque se haya publicado hace horas.
        # Solo se publica si el contenido cambio (recarga, bloqueo, un cobro
        # nuevo...). Devuelve True si publico.
        dev = dev or self.cfg.device_id
        if not self.cfg.cmd_key or not self.bridge or not self.bridge.conectado:
            return False
        contenido = self.storage.lista_manillas(dev)
        if contenido == self.lista_publicada:
            return False
        ts = int(time.time() * 1000)
        msg = firmar_cuerpo(self.cfg.cmd_key, dict(contenido, dev=dev, ts_ms=ts))
        if not self.bridge.publicar(self.cfg.topic("idtags", dev), msg, qos=1, retain=True):
            return False
        self.lista_publicada = contenido
        self.lista_ts = ts
        self.hub.emitir("billetera", self.estado_billetera())
        log.info("lista de manillas publicada (%d manillas, %d cobros confirmados)",
                 len(contenido["manillas"]), len(contenido["cobrados"]))
        return True

    def estado_billetera(self):
        # La version que publico el backend y la que dice tener la Pico.
        t = getattr(self, "ultima_tele", None) or {}
        return {"publicada_ts": self.lista_ts, "pico_ts": t.get("wallet_ts"),
                "pendientes": t.get("wallet_pend"),
                "al_dia": bool(self.lista_ts) and t.get("wallet_ts") == self.lista_ts}

    async def vigilar_manillas(self):
        # Cada pocos segundos revisa si la lista cambio. Asi cubre todos los
        # caminos sin tocarlos uno por uno: recargas del panel, la CLI (que es
        # otro proceso), bloqueos y los cobros que llegan con session_end.
        while True:
            try:
                self.publicar_manillas()
            except Exception:  # noqa: BLE001
                log.exception("no se pudo publicar la lista de manillas")
            await asyncio.sleep(3)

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
                "ultima_transaccion": self.storage.ultima_transaccion(),
                "dispositivos": self.storage.dispositivos(),
                "broker": {"host": self.cfg.mqtt_host, "conectado": self.bridge.conectado,
                           "recibidos": self.bridge.recibidos,
                           "puentes": self.bridge.estado(),
                           "local": self.broker.estado() if self.broker else None},
                "nube": self.nube.estado(), "ocpp": self.estado_ocpp(),
                "billetera": self.estado_billetera(), "ts": time.time()}

    def estado_ocpp(self):
        estado = self.ocpp.estado() if self.ocpp else {"activo": False}
        if self.csms:
            estado["csms_demo"] = self.csms.estado()
        return estado


# ------------------------------------------------------------------- web
# Acceso al panel:
#   * el navegador entra por /login y recibe una cookie firmada (ver auth.py);
#   * curl, scripts y la CLI pueden seguir usando Basic Auth (-u admin:clave);
#   * sin ninguna de las dos, una pagina redirige a /login y la API responde
#     401 en JSON. La API ya NO manda "WWW-Authenticate": esa cabecera es la
#     que hacia aparecer la ventana emergente del navegador.
#   * sin PANEL_PASSWORD el panel queda abierto (solo para desarrollo local).
PUBLICAS = ("/login", "/logout")


def _basic_ok(cfg, cabecera):
    if not cabecera or not cabecera.startswith("Basic "):
        return False
    try:
        usuario, _, clave = base64.b64decode(cabecera[6:].strip()).decode("utf-8").partition(":")
    except (ValueError, UnicodeDecodeError):
        return False
    return (hmac.compare_digest(usuario, cfg.panel_user)
            and hmac.compare_digest(clave, cfg.panel_password))


def crear_app(srv: Servicio) -> web.Application:
    cfg = srv.cfg
    secreto = cfg.panel_secret or auth.secreto_nuevo()

    def autenticado(request):
        if not cfg.panel_password:
            return True
        if auth.verificar_token(request.cookies.get(auth.NOMBRE_COOKIE), secreto):
            return True
        return _basic_ok(cfg, request.headers.get("Authorization", ""))

    @web.middleware
    async def exigir_auth(request, handler):
        # /ocpp/ es el WebSocket de la CSMS de demo: no usa la clave del panel
        # sino la del cargador (OCPP_PASSWORD), que revisa ocpp_csms.py.
        if (request.path in PUBLICAS or request.path.startswith("/ocpp/")
                or autenticado(request)):
            return await handler(request)
        if request.path.startswith("/api/"):
            return web.json_response({"ok": False, "error": "sesion requerida"}, status=401)
        raise web.HTTPFound("/login")

    app = web.Application(middlewares=[exigir_auth])
    rutas = web.RouteTableDef()

    @rutas.get("/login")
    async def pagina_login(r):
        if autenticado(r):
            raise web.HTTPFound("/")
        return web.FileResponse(STATIC / "login.html")

    @rutas.post("/login")
    async def entrar(r):
        form = await r.post()
        usuario = str(form.get("usuario", ""))
        if not auth.credenciales_validas(usuario, str(form.get("clave", "")), cfg):
            log.warning("login fallido para '%s'", usuario[:40])
            await asyncio.sleep(0.5)       # frena un poco a quien prueba claves
            raise web.HTTPFound("/login?error=1")
        resp = web.HTTPFound("/")
        # httponly: el JavaScript de la pagina no puede leer la cookie.
        # samesite=Strict: otro sitio no puede usarla para mandar comandos.
        resp.set_cookie(auth.NOMBRE_COOKIE, auth.crear_token(usuario, secreto),
                        max_age=auth.DURACION_S, httponly=True, samesite="Strict", path="/")
        log.info("login correcto de '%s'", usuario)
        raise resp

    @rutas.post("/logout")
    async def salir(_r):
        resp = web.HTTPFound("/login")
        resp.del_cookie(auth.NOMBRE_COOKIE, path="/")
        raise resp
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

    @rutas.get("/api/idtags")
    async def api_idtags(_r):
        return web.json_response({"idtags": srv.storage.idtags(),
                                  "ultima_transaccion": srv.storage.ultima_transaccion()})

    @rutas.get("/api/pagos")
    async def api_pagos(r):
        # Historial de pagos con manilla. ?uid=01:02:03:04 filtra por manilla.
        try:
            n = max(1, min(500, int(r.query.get("n", 50))))
        except ValueError:
            return web.json_response({"error": "n invalido"}, status=400)
        return web.json_response({"pagos": srv.storage.pagos(r.query.get("uid") or None, n),
                                  "resumen": srv.storage.resumen_pagos()})

    @rutas.post("/api/idtags/recargar")
    async def api_recargar(r):
        # Recarga SIMULADA de saldo. Body: {"uid": "01:02:03:04", "monto": 5}.
        try:
            body = await r.json()
            saldo = srv.storage.recargar_saldo(body.get("uid"), body.get("monto"))
        except (json.JSONDecodeError, AttributeError):
            return web.json_response({"ok": False, "error": "JSON invalido"}, status=400)
        except (TypeError, ValueError) as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        if saldo is None:
            return web.json_response({"ok": False, "error": "manilla desconocida"}, status=404)
        srv.hub.emitir("idtags", srv.storage.idtags())
        return web.json_response({"ok": True, "uid": body.get("uid"), "saldo_usd": saldo})

    @rutas.get("/api/ocpp")
    async def api_ocpp(r):
        return web.json_response({"estado": srv.estado_ocpp(),
                                  "mensajes": srv.storage.ocpp_mensajes(int(r.query.get("n", 30)))})

    @rutas.post("/api/ocpp/remoto")
    async def api_ocpp_remoto(r):
        # Solo para la demo: la CSMS local le pide algo al cargador, como lo
        # haria una CSMS real. Body: {"accion": "RemoteStopTransaction",
        # "payload": {"transactionId": 3}}.
        if srv.csms is None:
            return web.json_response({"ok": False, "error": "OCPP_CSMS_DEMO apagado"}, status=409)
        try:
            body = await r.json()
            res = await srv.csms.pedir(srv.cfg.ocpp_cp_id, body.get("accion"),
                                       body.get("payload") or {})
        except (json.JSONDecodeError, AttributeError):
            return web.json_response({"ok": False, "error": "JSON invalido"}, status=400)
        except ValueError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        except (ConnectionError, asyncio.TimeoutError) as exc:
            return web.json_response({"ok": False, "error": str(exc) or "sin respuesta"},
                                     status=503)
        except OcppError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=502)
        return web.json_response({"ok": True, "respuesta": res})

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
    if srv.csms:
        srv.csms.registrar_rutas(app)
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
              asyncio.create_task(srv.talkback()), asyncio.create_task(srv.vigilar_manillas())]
    runner = web.AppRunner(crear_app(srv), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, cfg.web_host, cfg.web_port).start()
    log.info("panel en http://%s:%d", cfg.web_host, cfg.web_port)
    # El gateway arranca despues del servidor web para que, con la CSMS de
    # demo, su primer intento de conexion ya encuentre /ocpp/ escuchando.
    if srv.ocpp:
        tareas.append(asyncio.create_task(srv.ocpp.run()))
        log.info("OCPP 1.6J -> %s%s", srv.ocpp.url, " (CSMS de demo local)" if srv.csms else "")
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
        if srv.broker:
            await srv.broker.detener()
        await srv.nube.cerrar()
        await runner.cleanup()
        srv.storage.cerrar()


if __name__ == "__main__":
    try:
        asyncio.run(principal())
    except KeyboardInterrupt:
        pass
