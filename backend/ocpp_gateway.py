# Gateway OCPP 1.6J: el backend habla OCPP con la CSMS en nombre de la Pico.
#
# La Pico no sabe nada de OCPP: sigue publicando por MQTT como siempre. Este
# modulo lee lo que llega por MQTT y lo traduce a OCPP, y lo que pide la CSMS
# lo convierte en comandos MQTT. Asi la Pico no gasta RAM en WebSocket y JSON
# extra, y Wokwi web sigue funcionando aunque la CSMS este en otra red.
#
#   Pico --MQTT--> HiveMQ --MQTT--> backend (este gateway) --WebSocket--> CSMS
#
# Mapeo MQTT -> OCPP (lo que manda el cargador):
#   conexion nueva            -> BootNotification, StatusNotification y Heartbeat
#   evento state              -> StatusNotification (AVAILABLE -> Available, ...)
#   evento rfid (ok)          -> Authorize; si la CSMS acepta, StartTransaction
#   evento session_start      -> StartTransaction con idTag "LOCAL" (boton)
#   telemetria con sesion     -> StartTransaction si nadie la abrio (start
#                                desde el panel, la CLI o TalkBack)
#   telemetria                -> MeterValues mientras hay transaccion
#   evento session_end        -> StopTransaction
#
# Mapeo OCPP -> MQTT (lo que pide la CSMS):
#   RemoteStartTransaction    -> comando start
#   RemoteStopTransaction     -> comando stop
#   SetChargingProfile        -> comando demand_response:<kW>
#   ClearChargingProfile      -> comando demand_response:off
#   La respuesta a la CSMS (Accepted / Rejected) sale del ACK del nodo.
#
# Un solo dueno de los comandos: el gateway nunca publica en MQTT directamente.
# Todo pasa por CommandService.enviar() con origen "ocpp", igual que el panel,
# la CLI y TalkBack, y queda auditado en la tabla comandos. La Pico conserva
# su veto: si hay E-STOP, falla, calor o no hay auto, rechaza el start en su
# ACK y la CSMS recibe "Rejected".
#
# Mensajes OCPP-J (JSON sobre WebSocket, subprotocolo "ocpp1.6"):
#   [2, id, accion, payload]   CALL: un pedido
#   [3, id, payload]           CALLRESULT: la respuesta
#   [4, id, codigo, texto, {}] CALLERROR: el pedido fallo
# Cada id es un uuid4 nuevo: nunca se repite.

from __future__ import annotations

import asyncio
import base64
import json
import logging
import ssl
import time
import uuid

import aiohttp

from .storage import normalizar_uid

log = logging.getLogger("ocpp")

CALL, CALLRESULT, CALLERROR = 2, 3, 4
CONECTOR = 1                 # el cargador tiene un solo conector
IDTAG_LOCAL = "LOCAL"        # idTag de las sesiones sin manilla (boton, panel)
V_FASE = 230.0               # para pasar amperios a kW; el cargador es monofasico
GRACIA_TELEMETRIA_S = 10     # espera antes de abrir por telemetria (ver _telemetria)
MAX_COLA = 100               # mensajes guardados como mucho mientras no hay conexion

ESTADOS_OCPP = {
    "AVAILABLE": "Available",
    "CONNECTED": "Preparing",
    "CHARGING": "Charging",
    "PAUSED": "SuspendedEVSE",
    "FAULT": "Faulted",
}

# Motivo de fin de sesion del nodo -> "reason" de StopTransaction. Se busca
# por pedazo de texto porque el nodo usa frases ("parada de emergencia").
MOTIVOS_STOP = (
    ("emergencia", "EmergencyStop"),
    ("remot", "Remote"),
    ("boton", "Local"),
    ("usuario", "Local"),
    ("vehiculo", "EVDisconnected"),
    ("rfid", "DeAuthorized"),
)


class OcppError(Exception):
    def __init__(self, codigo, texto=""):
        super().__init__("%s: %s" % (codigo, texto))
        self.codigo = codigo


def iso(ts=None) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if ts is None else ts))


def wh(kwh) -> int:
    return int(round(float(kwh or 0) * 1000))


def estado_ocpp(estado) -> str | None:
    return ESTADOS_OCPP.get(str(estado or "").upper())


def motivo_stop(motivo) -> str:
    texto = str(motivo or "").lower()
    for pedazo, razon in MOTIVOS_STOP:
        if pedazo in texto:
            return razon
    return "Other"


def idtag_de(uid) -> str:
    # El UID normalizado ("01:02:03:04", 11 o 20 caracteres) entra en los 20
    # que permite OCPP 1.6 para un idTag.
    return normalizar_uid(uid) or IDTAG_LOCAL


def _cuerpo(frame):
    # Lo que se guarda en la bitacora: el payload, sin el tipo ni el id.
    #   CALL [2, id, accion, payload] -> payload
    #   CALLRESULT [3, id, payload]   -> payload
    #   CALLERROR [4, id, codigo, texto, detalles] -> {codigo, texto}
    if frame[0] == CALL:
        return frame[3] if len(frame) > 3 else {}
    if frame[0] == CALLRESULT:
        return frame[2] if len(frame) > 2 else {}
    return {"error": frame[2] if len(frame) > 2 else None,
            "texto": frame[3] if len(frame) > 3 else ""}


def limite_kw(perfil: dict) -> float:
    # Saca el limite en kW del primer periodo de un perfil de carga. OCPP lo
    # da en W o en A; en amperios se multiplica por 230 V y por las fases que
    # diga el periodo (1 si no lo dice, porque este cargador es monofasico).
    agenda = perfil["chargingSchedule"]
    periodos = sorted(agenda["chargingSchedulePeriod"], key=lambda p: p.get("startPeriod", 0))
    if not periodos:
        raise ValueError("chargingSchedulePeriod vacio")
    primero = periodos[0]
    limite = float(primero["limit"])
    unidad = str(agenda.get("chargingRateUnit", "W")).upper()
    if unidad == "W":
        return round(limite / 1000.0, 2)
    if unidad == "A":
        fases = int(primero.get("numberPhases") or 1)
        return round(limite * V_FASE * fases / 1000.0, 2)
    raise ValueError("chargingRateUnit desconocida: %s" % unidad)


class OcppGateway:
    def __init__(self, cfg, storage, cmds, notificar=None):
        self.cfg = cfg
        self.storage = storage
        self.cmds = cmds
        self.notificar = notificar or (lambda *_: None)
        self.dev = cfg.device_id
        self.url = cfg.url_ocpp()
        if cfg.ocpp_tls and not self.url.startswith("wss://"):
            raise ValueError("OCPP_TLS=1 exige una OCPP_URL wss://")
        self._ws = None
        self._pendientes: dict[str, tuple[str, asyncio.Future]] = {}
        self._turno = asyncio.Lock()       # OCPP 1.6: un solo CALL esperando a la vez
        self._entrada: asyncio.Queue = asyncio.Queue()
        self._cola: list[dict] = []        # mensajes por mandar, en orden
        self._hay_cola = asyncio.Event()
        # Transacciones por numero de sesion del nodo:
        #   {sesion: {"idtag", "tx_id", "meter_start", "ts", "cerrada"}}
        self.tx: dict[int, dict] = {}
        self._rechazadas: set[int] = set()
        self._autorizando: set[int] = set()
        self._remote_idtag = None          # idTag de un RemoteStart aceptado
        self._ocupado = False              # hay un RemoteStart/Stop en curso
        self.conectado = False
        self.aceptado = False
        self.intervalo_hb = cfg.ocpp_heartbeat_s
        self.estado_cp = None              # ultimo estado OCPP del conector
        self.ultima_tele = None
        self._ultimo_meter = 0.0
        self.reintentos = 0
        self.enviados = 0
        self.recibidos = 0
        self.ultimo_error = None

    # ------------------------------------------------------------ estado
    def sesion_abierta(self) -> int | None:
        for ses, info in self.tx.items():
            if not info["cerrada"]:
                return ses
        return None

    def estado(self) -> dict:
        ses = self.sesion_abierta()
        info = self.tx.get(ses) if ses is not None else None
        return {"activo": True, "url": self.url, "cp_id": self.cfg.ocpp_cp_id,
                "conectado": self.conectado, "aceptado": self.aceptado,
                "estado_conector": self.estado_cp, "reintentos": self.reintentos,
                "en_cola": len(self._cola), "enviados": self.enviados,
                "recibidos": self.recibidos, "ultimo_error": self.ultimo_error,
                "transaccion": None if info is None else {
                    "sesion": ses, "transaction_id": info["tx_id"], "idtag": info["idtag"]}}

    def _avisar(self):
        self.notificar("ocpp", self.estado())

    # ------------------------------------------------------------ entrada MQTT
    def recibir(self, canal: str, datos: dict) -> None:
        # Lo llama el backend por cada telemetria o evento nuevo (ya guardado
        # en SQLite). Solo encola: el trabajo lo hace _trabajar() en orden,
        # para que un StartTransaction nunca quede detras de su StopTransaction.
        self._entrada.put_nowait((canal, datos))

    async def _trabajar(self):
        while True:
            canal, d = await self._entrada.get()
            try:
                await self.procesar(canal, d)
            except Exception:  # noqa: BLE001
                log.exception("error traduciendo %s a OCPP", canal)

    async def procesar(self, canal: str, d: dict) -> None:
        if canal == "telemetry":
            await self._telemetria(d)
        elif canal == "events":
            tipo = d.get("type")
            datos = d.get("data") or {}
            if tipo == "state":
                self._estado(datos.get("to"))
            elif tipo == "rfid" and datos.get("ok"):
                await self._rfid(datos)
            elif tipo == "session_start":
                self._abrir(datos.get("session"), IDTAG_LOCAL)
            elif tipo == "session_end":
                self._cerrar(datos.get("session"), datos)

    async def _telemetria(self, d):
        self.ultima_tele = d
        self._estado(d.get("state"))
        ses = d.get("session")
        # Una sesion que nadie anuncio (start desde el panel, la CLI o
        # TalkBack, que no mandan session_start) se abre al verla en la
        # telemetria. Si vino de un RemoteStart se abre ya; si no, se espera
        # GRACIA_TELEMETRIA_S para no ganarle al evento rfid de esa misma
        # sesion, que es el que trae el idTag correcto.
        if ses and ses not in self.tx and ses not in self._rechazadas \
                and ses not in self._autorizando:
            if self._remote_idtag or (d.get("session_s") or 0) >= GRACIA_TELEMETRIA_S:
                self._abrir(ses, self._remote_idtag or IDTAG_LOCAL)
        info = self.tx.get(ses) if ses else None
        ahora = time.monotonic()
        if info and not info["cerrada"] and info["tx_id"] is not None and self.aceptado \
                and ahora - self._ultimo_meter >= self.cfg.ocpp_meter_s:
            self._ultimo_meter = ahora
            self._encolar({"accion": "MeterValues", "payload": self._medicion(info, d)},
                          descartable=True)

    def _medicion(self, info, d) -> dict:
        valores = [
            {"value": str(wh(d.get("total_kwh"))), "measurand": "Energy.Active.Import.Register",
             "unit": "Wh"},
            {"value": "%.0f" % (float(d.get("charge_kw") or 0) * 1000),
             "measurand": "Power.Active.Import", "unit": "W"},
        ]
        if d.get("temp_c") is not None:
            valores.append({"value": "%.1f" % float(d["temp_c"]), "measurand": "Temperature",
                            "unit": "Celsius"})
        return {"connectorId": CONECTOR, "transactionId": info["tx_id"],
                "meterValue": [{"timestamp": iso(d.get("ts")), "sampledValue": valores}]}

    def _estado(self, estado):
        nuevo = estado_ocpp(estado)
        if nuevo is None or nuevo == self.estado_cp:
            return
        self.estado_cp = nuevo
        # Si no hay conexion no se guarda: al reconectar se manda el estado de
        # ese momento, que es lo que le importa a la CSMS.
        if self.aceptado:
            self._encolar({"accion": "StatusNotification", "payload": self._status()},
                          descartable=True)
        self._avisar()

    def _status(self) -> dict:
        estado = self.estado_cp or "Available"
        return {"connectorId": CONECTOR, "status": estado,
                "errorCode": "OtherError" if estado == "Faulted" else "NoError",
                "timestamp": iso()}

    async def _rfid(self, datos):
        # El nodo ya abrio la sesion con su lista local. Aqui decide la CSMS:
        # Authorize y, si acepta, StartTransaction. Sin conexion se usa la
        # tabla idtags (autorizacion local, como hace un cargador real
        # cuando pierde la red).
        ses = datos.get("session")
        if not ses or ses in self.tx:
            return
        idtag = idtag_de(datos.get("uid"))
        self._autorizando.add(ses)
        try:
            estado = await self._autorizar(idtag)
        finally:
            self._autorizando.discard(ses)
        if estado == "Accepted":
            self._abrir(ses, idtag)
            return
        self._rechazadas.add(ses)
        info = {"uid": datos.get("uid"), "idtag": datos.get("idtag"), "ocpp": estado,
                "motivo": "la CSMS no autorizo la manilla"}
        self.storage.registrar_evento_backend(self.dev, "rfid_rechazado", info, "warning")
        self.notificar("evento", {"type": "rfid_rechazado", "level": "warning", "data": info})
        log.warning("Authorize %s -> %s: se detiene la sesion %s", idtag, estado, ses)
        await self._ordenar("stop", {})

    async def _autorizar(self, idtag) -> str:
        if self.aceptado:
            try:
                r = await self.llamar("Authorize", {"idTag": idtag})
                return (r.get("idTagInfo") or {}).get("status", "Invalid")
            except (OcppError, ConnectionError, asyncio.TimeoutError) as exc:
                log.warning("Authorize sin respuesta (%s): autorizacion local", exc)
        ok, nombre, _saldo = self.storage.autorizar_uid(idtag)
        if ok:
            return "Accepted"
        return "Invalid" if nombre is None else "Blocked"

    def _abrir(self, ses, idtag):
        if not ses or ses in self.tx or ses in self._rechazadas:
            return
        tele = self.ultima_tele or {}
        self.tx[ses] = {"idtag": idtag, "tx_id": None, "meter_start": wh(tele.get("total_kwh")),
                        "ts": time.time(), "cerrada": False}
        self._remote_idtag = None
        self._encolar({"accion": "StartTransaction", "sesion": ses})
        self._avisar()

    def _cerrar(self, ses, datos):
        info = self.tx.get(ses)
        if info is None or info["cerrada"]:
            return
        info["cerrada"] = True
        info["meter_stop"] = info["meter_start"] + wh(datos.get("kwh"))
        info["ts_fin"] = time.time()
        info["razon"] = motivo_stop(datos.get("motivo"))
        if info["tx_id"] is not None:
            self.storage.fijar_transaccion(self.dev, ses, info["tx_id"])
        self._encolar({"accion": "StopTransaction", "sesion": ses})
        self._avisar()

    # ------------------------------------------------------------ cola de salida
    def _encolar(self, item, descartable=False):
        # Start/StopTransaction se guardan aunque no haya conexion (la CSMS
        # los necesita para facturar). Status y MeterValues son "descartables":
        # solo se mandan si hay conexion en ese momento.
        if descartable and not self.aceptado:
            return
        if len(self._cola) >= MAX_COLA:
            perdido = self._cola.pop(0)
            log.warning("cola OCPP llena: se descarta %s", perdido["accion"])
        item.setdefault("intentos", 0)
        self._cola.append(item)
        self._hay_cola.set()

    def _payload(self, item) -> dict | None:
        if "payload" in item:
            return item["payload"]
        info = self.tx[item["sesion"]]
        if item["accion"] == "StartTransaction":
            return {"connectorId": CONECTOR, "idTag": info["idtag"],
                    "meterStart": info["meter_start"], "timestamp": iso(info["ts"])}
        if info["tx_id"] is None:
            return None    # la CSMS nunca dio transactionId: no hay que cerrar
        return {"transactionId": info["tx_id"], "idTag": info["idtag"],
                "meterStop": info["meter_stop"], "timestamp": iso(info["ts_fin"]),
                "reason": info["razon"]}

    async def _despachar(self):
        # Corre mientras hay conexion: manda la cola en orden, de a uno.
        while True:
            await self._hay_cola.wait()
            while self._cola:
                item = self._cola[0]
                payload = self._payload(item)
                if payload is None:
                    self._cola.pop(0)
                    continue
                try:
                    r = await self.llamar(item["accion"], payload)
                except (ConnectionError, asyncio.TimeoutError) as exc:
                    item["intentos"] += 1
                    if item["intentos"] >= 3:
                        log.warning("%s descartado tras 3 intentos (%s)", item["accion"], exc)
                        self._cola.pop(0)
                        continue
                    raise ConnectionError("sin respuesta de la CSMS") from exc
                except OcppError as exc:
                    log.warning("%s rechazado por la CSMS: %s", item["accion"], exc)
                    self._cola.pop(0)
                    continue
                self._cola.pop(0)
                if item["accion"] == "StartTransaction":
                    await self._inicio_confirmado(item["sesion"], r)
            self._hay_cola.clear()

    async def _inicio_confirmado(self, ses, r):
        info = self.tx[ses]
        info["tx_id"] = r.get("transactionId")
        estado = (r.get("idTagInfo") or {}).get("status", "Invalid")
        log.info("sesion %s -> transaccion OCPP %s (%s)", ses, info["tx_id"], estado)
        if info["cerrada"]:
            # La sesion ya termino mientras no habia conexion: se anota el id
            # ahora; el StopTransaction que sigue en la cola ya lo usa.
            self.storage.fijar_transaccion(self.dev, ses, info["tx_id"])
        elif estado != "Accepted":
            log.warning("StartTransaction %s -> %s: se detiene la sesion", ses, estado)
            await self._ordenar("stop", {})
        self._avisar()

    # ------------------------------------------------------------ comandos al nodo
    async def _ordenar(self, cmd, args) -> dict:
        # Unico camino hacia la Pico: el mismo CommandService del panel.
        return await self.cmds.enviar(cmd, args, origen="ocpp", device=self.dev)

    async def remote_start(self, p) -> dict:
        idtag = str(p["idTag"])[:20]
        if self._ocupado or self.sesion_abierta() is not None:
            return {"status": "Rejected"}
        ok, nombre, _saldo = self.storage.autorizar_uid(idtag)
        if nombre is not None and not ok:
            return {"status": "Rejected"}     # manilla nuestra, bloqueada o sin saldo
        self._ocupado = True
        self._remote_idtag = idtag
        try:
            res = await self._ordenar("start", {})
        finally:
            self._ocupado = False
        if not res.get("ok"):
            self._remote_idtag = None
            return {"status": "Rejected"}
        return {"status": "Accepted"}

    async def remote_stop(self, p) -> dict:
        tx_id = int(p["transactionId"])
        ses = self.sesion_abierta()
        if self._ocupado or ses is None or self.tx[ses]["tx_id"] != tx_id:
            return {"status": "Rejected"}
        self._ocupado = True
        try:
            res = await self._ordenar("stop", {})
        finally:
            self._ocupado = False
        return {"status": "Accepted" if res.get("ok") else "Rejected"}

    async def set_charging_profile(self, p) -> dict:
        kw = limite_kw(p["csChargingProfiles"])
        res = await self._ordenar("demand_response", {"limit_kw": kw})
        return {"status": "Accepted" if res.get("ok") else "Rejected"}

    async def clear_charging_profile(self, _p) -> dict:
        res = await self._ordenar("demand_response", {"limit_kw": None})
        return {"status": "Accepted" if res.get("ok") else "Unknown"}

    # ------------------------------------------------------------ protocolo
    async def llamar(self, accion, payload, timeout=None) -> dict:
        async with self._turno:
            ws = self._ws
            if ws is None or ws.closed:
                raise ConnectionError("sin conexion OCPP")
            mid = uuid.uuid4().hex
            fut = asyncio.get_running_loop().create_future()
            self._pendientes[mid] = (accion, fut)
            try:
                await self._mandar(ws, [CALL, mid, accion, payload], accion)
                return await asyncio.wait_for(fut, timeout or self.cfg.ocpp_timeout_s)
            finally:
                self._pendientes.pop(mid, None)

    async def _mandar(self, ws, frame, accion):
        await ws.send_str(json.dumps(frame))
        self.enviados += 1
        self.storage.registrar_ocpp(self.dev, "tx", frame[0], frame[1], accion, _cuerpo(frame))

    async def recibir_texto(self, ws, texto) -> None:
        try:
            frame = json.loads(texto)
            tipo, mid = int(frame[0]), str(frame[1])
        except (ValueError, TypeError, IndexError, KeyError):
            log.warning("mensaje OCPP mal formado: %.80s", texto)
            return
        self.recibidos += 1
        if tipo == CALL:
            accion = frame[2] if len(frame) > 2 else None
            self.storage.registrar_ocpp(self.dev, "rx", tipo, mid, accion, _cuerpo(frame))
            # Cada pedido de la CSMS se atiende en su propia tarea: puede tardar
            # hasta el timeout del ACK y no debe frenar la lectura del socket.
            asyncio.create_task(self._atender(ws, mid, accion, frame[3] if len(frame) > 3 else {}))
            return
        accion, fut = self._pendientes.get(mid, (None, None))
        self.storage.registrar_ocpp(self.dev, "rx", tipo, mid, accion, _cuerpo(frame))
        if fut is None or fut.done():
            return
        if tipo == CALLRESULT:
            fut.set_result(frame[2] if len(frame) > 2 else {})
        elif tipo == CALLERROR:
            fut.set_exception(OcppError(frame[2] if len(frame) > 2 else "GenericError",
                                        frame[3] if len(frame) > 3 else ""))

    async def _atender(self, ws, mid, accion, payload):
        manejadores = {
            "RemoteStartTransaction": self.remote_start,
            "RemoteStopTransaction": self.remote_stop,
            "SetChargingProfile": self.set_charging_profile,
            "ClearChargingProfile": self.clear_charging_profile,
        }
        fn = manejadores.get(accion)
        if fn is None:
            frame = [CALLERROR, mid, "NotImplemented", "accion no soportada: %s" % accion, {}]
        else:
            try:
                frame = [CALLRESULT, mid, await fn(payload or {})]
            except (KeyError, TypeError, ValueError) as exc:
                frame = [CALLERROR, mid, "FormationViolation", str(exc), {}]
        try:
            await self._mandar(ws, frame, accion)
        except (ConnectionError, RuntimeError, aiohttp.ClientError) as exc:
            log.warning("no se pudo responder %s: %s", accion, exc)

    # ------------------------------------------------------------ conexion
    def _cabeceras(self) -> dict:
        # Perfil de seguridad 1 de OCPP: Basic Auth con el id del cargador.
        if not self.cfg.ocpp_password:
            return {}
        token = base64.b64encode(("%s:%s" % (self.cfg.ocpp_cp_id,
                                             self.cfg.ocpp_password)).encode()).decode()
        return {"Authorization": "Basic " + token}

    def _ssl(self):
        # True = el valor por defecto de aiohttp (con ws:// no se usa).
        if not self.url.startswith("wss://"):
            return True
        return ssl.create_default_context(cafile=self.cfg.ocpp_ca_cert or None)

    async def _arrancar_sesion_ocpp(self):
        # BootNotification hasta que la CSMS acepte; despues el estado actual.
        while True:
            r = await self.llamar("BootNotification", {
                "chargePointVendor": "DS8-UTP", "chargePointModel": "EV SmartCharge Pico W",
                "chargePointSerialNumber": self.dev})
            intervalo = r.get("interval") or self.cfg.ocpp_heartbeat_s
            if r.get("status") == "Accepted":
                self.intervalo_hb = max(10, intervalo)
                break
            log.warning("BootNotification -> %s; reintento en %ss", r.get("status"), intervalo)
            await asyncio.sleep(max(5, intervalo))
        self.aceptado = True
        log.info("CSMS acepto el cargador %s (heartbeat %ss)", self.cfg.ocpp_cp_id,
                 self.intervalo_hb)
        self._cola.insert(0, {"accion": "StatusNotification", "payload": self._status(),
                              "intentos": 0})
        self._hay_cola.set()
        self._avisar()

    async def _latir(self):
        while True:
            await asyncio.sleep(self.intervalo_hb)
            await self.llamar("Heartbeat", {})

    async def _leer(self, ws):
        async for msg in ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                await self.recibir_texto(ws, msg.data)
            elif msg.type == aiohttp.WSMsgType.ERROR:
                break

    async def _sesion_ws(self, http):
        async with http.ws_connect(self.url, protocols=("ocpp1.6",), headers=self._cabeceras(),
                                   ssl=self._ssl(), autoping=True) as ws:
            if ws.protocol != "ocpp1.6":
                log.warning("la CSMS no confirmo el subprotocolo ocpp1.6 (%s)", ws.protocol)
            self._ws = ws
            self.conectado = True
            self.reintentos = 0
            self.ultimo_error = None
            log.info("conectado a la CSMS %s", self.url)
            self._avisar()
            lector = asyncio.create_task(self._leer(ws))
            trabajo = asyncio.create_task(self._tras_conectar())
            try:
                hecho, _ = await asyncio.wait({lector, trabajo},
                                              return_when=asyncio.FIRST_COMPLETED)
                for t in hecho:
                    if t.exception():
                        raise t.exception()
            finally:
                for t in (lector, trabajo):
                    t.cancel()

    async def _tras_conectar(self):
        await self._arrancar_sesion_ocpp()
        await asyncio.gather(self._despachar(), self._latir())

    async def _conectar(self):
        # Reconexion con espera creciente: 1, 2, 4 ... hasta 60 s.
        espera = 1
        async with aiohttp.ClientSession() as http:
            while True:
                try:
                    await self._sesion_ws(http)
                    espera = 1
                except asyncio.CancelledError:
                    raise
                except (aiohttp.ClientError, OSError, ConnectionError, asyncio.TimeoutError,
                        OcppError) as exc:
                    self.ultimo_error = str(exc) or exc.__class__.__name__
                    log.warning("OCPP sin conexion (%s); reintento en %ss", self.ultimo_error,
                                espera)
                finally:
                    self._caer()
                self.reintentos += 1
                await asyncio.sleep(espera)
                espera = min(espera * 2, 60)

    def _caer(self):
        self._ws = None
        self.conectado = False
        self.aceptado = False
        for _accion, fut in list(self._pendientes.values()):
            if not fut.done():
                fut.set_exception(ConnectionError("conexion OCPP cerrada"))
        self._pendientes.clear()
        # Lo descartable no tiene sentido despues de reconectar.
        self._cola = [i for i in self._cola if i["accion"] in ("StartTransaction",
                                                               "StopTransaction")]
        self._avisar()

    async def run(self):
        await asyncio.gather(self._conectar(), self._trabajar())
