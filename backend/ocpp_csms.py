# CSMS minima de OCPP 1.6J, solo para la demo local.
#
# Una CSMS (Charging Station Management System) es el sistema central que
# administra cargadores: los da de alta, autoriza tarjetas, numera las
# transacciones y puede pedir que una carga empiece o termine. En produccion
# es un servicio aparte (de la empresa electrica o de un operador); aqui, para
# poder mostrar OCPP sin depender de nadie, el mismo backend expone una muy
# basica en:
#
#     ws://127.0.0.1:<WEB_PORT>/ocpp/<id del cargador>
#
# El gateway (ocpp_gateway.py) se conecta a ella como si fuera una externa.
# Para usar una CSMS real basta con poner su direccion en OCPP_URL y apagar
# OCPP_CSMS_DEMO; el gateway no cambia.
#
# Lo que responde:
#   BootNotification   -> Accepted, con la hora y el intervalo de heartbeat
#   Heartbeat          -> la hora actual
#   Authorize          -> segun la tabla idtags (saldo y bloqueo)
#   StartTransaction   -> un transactionId nuevo y el estado del idTag
#   StopTransaction    -> el estado del idTag
#   StatusNotification, MeterValues -> {} (solo los anota)
# Y puede pedirle al cargador RemoteStart/StopTransaction y
# Set/ClearChargingProfile (lo usa la API /api/ocpp/remoto del panel).

from __future__ import annotations

import asyncio
import base64
import hmac
import json
import logging
import uuid

from aiohttp import WSMsgType, web

from .ocpp_gateway import CALL, CALLERROR, CALLRESULT, IDTAG_LOCAL, OcppError, iso

log = logging.getLogger("csms")

# Pedidos que la CSMS de demo puede mandarle al cargador.
REMOTAS = ("RemoteStartTransaction", "RemoteStopTransaction", "SetChargingProfile",
           "ClearChargingProfile")


class CsmsDemo:
    def __init__(self, cfg, storage):
        self.cfg = cfg
        self.storage = storage
        self.conectados: dict[str, web.WebSocketResponse] = {}
        self._pendientes: dict[str, asyncio.Future] = {}
        self._ultimo_tx = storage.ultimo_tx_id()
        self.transacciones: dict[int, dict] = {}
        self.estados: dict[str, str] = {}

    def estado(self) -> dict:
        return {"cargadores": sorted(self.conectados), "estados": dict(self.estados),
                "ultimo_tx": self._ultimo_tx}

    # ------------------------------------------------------------ autenticacion
    def _auth_ok(self, request, cp_id) -> bool:
        # Si hay OCPP_PASSWORD se exige Basic Auth "<cp_id>:<clave>" (perfil 1).
        if not self.cfg.ocpp_password:
            return True
        cab = request.headers.get("Authorization", "")
        if not cab.startswith("Basic "):
            return False
        try:
            usuario, _, clave = base64.b64decode(cab[6:].strip()).decode("utf-8").partition(":")
        except (ValueError, UnicodeDecodeError):
            return False
        return hmac.compare_digest(usuario, cp_id) and hmac.compare_digest(clave,
                                                                           self.cfg.ocpp_password)

    # ------------------------------------------------------------ respuestas
    def _id_tag_info(self, idtag) -> dict:
        # LOCAL = sesion del boton o del panel: no se cobra, siempre pasa.
        # Una manilla desconocida es Invalid; bloqueada o sin saldo, Blocked.
        if idtag == IDTAG_LOCAL:
            return {"status": "Accepted"}
        ok, nombre, _saldo = self.storage.autorizar_uid(idtag)
        if ok:
            return {"status": "Accepted"}
        return {"status": "Invalid" if nombre is None else "Blocked"}

    def responder(self, cp_id, accion, p) -> dict:
        if accion == "BootNotification":
            return {"status": "Accepted", "currentTime": iso(),
                    "interval": int(self.cfg.ocpp_heartbeat_s)}
        if accion == "Heartbeat":
            return {"currentTime": iso()}
        if accion == "Authorize":
            return {"idTagInfo": self._id_tag_info(p["idTag"])}
        if accion == "StartTransaction":
            self._ultimo_tx += 1
            self.transacciones[self._ultimo_tx] = {"cp": cp_id, "idTag": p["idTag"],
                                                   "meterStart": p["meterStart"]}
            return {"transactionId": self._ultimo_tx, "idTagInfo": self._id_tag_info(p["idTag"])}
        if accion == "StopTransaction":
            self.transacciones.pop(p["transactionId"], None)
            if p.get("idTag"):
                return {"idTagInfo": self._id_tag_info(p["idTag"])}
            return {}
        if accion == "StatusNotification":
            self.estados[cp_id] = p.get("status")
            return {}
        if accion == "MeterValues":
            return {}
        raise OcppError("NotImplemented", "accion no soportada: %s" % accion)

    # ------------------------------------------------------------ socket
    async def manejar(self, request):
        cp_id = request.match_info["cp_id"]
        if not self._auth_ok(request, cp_id):
            return web.Response(status=401, headers={"WWW-Authenticate": 'Basic realm="OCPP"'})
        ws = web.WebSocketResponse(protocols=("ocpp1.6",))
        await ws.prepare(request)
        if ws.ws_protocol != "ocpp1.6":
            await ws.close(code=1002, message=b"se requiere el subprotocolo ocpp1.6")
            return ws
        self.conectados[cp_id] = ws
        log.info("cargador %s conectado a la CSMS de demo", cp_id)
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    await self._mensaje(cp_id, ws, msg.data)
        finally:
            if self.conectados.get(cp_id) is ws:
                del self.conectados[cp_id]
            log.info("cargador %s desconectado", cp_id)
        return ws

    async def _mensaje(self, cp_id, ws, texto):
        try:
            frame = json.loads(texto)
            tipo, mid = int(frame[0]), str(frame[1])
        except (ValueError, TypeError, IndexError):
            return
        if tipo == CALL:
            try:
                res = [CALLRESULT, mid, self.responder(cp_id, frame[2], frame[3])]
            except OcppError as exc:
                res = [CALLERROR, mid, exc.codigo, str(exc), {}]
            except (KeyError, TypeError, IndexError) as exc:
                res = [CALLERROR, mid, "FormationViolation", "falta %s" % exc, {}]
            await ws.send_str(json.dumps(res))
            return
        fut = self._pendientes.get(mid)
        if fut is None or fut.done():
            return
        if tipo == CALLRESULT:
            fut.set_result(frame[2])
        else:
            fut.set_exception(OcppError(frame[2], frame[3] if len(frame) > 3 else ""))

    async def pedir(self, cp_id, accion, payload, timeout=None) -> dict:
        # Le manda un pedido al cargador y espera su respuesta.
        if accion not in REMOTAS:
            raise ValueError("accion no permitida: %s" % accion)
        ws = self.conectados.get(cp_id)
        if ws is None:
            raise ConnectionError("el cargador %s no esta conectado" % cp_id)
        mid = uuid.uuid4().hex
        fut = asyncio.get_running_loop().create_future()
        self._pendientes[mid] = fut
        try:
            await ws.send_str(json.dumps([CALL, mid, accion, payload]))
            return await asyncio.wait_for(fut, timeout or self.cfg.ocpp_timeout_s)
        finally:
            self._pendientes.pop(mid, None)

    def registrar_rutas(self, app: web.Application) -> None:
        app.router.add_get("/ocpp/{cp_id}", self.manejar)
