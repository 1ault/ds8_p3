# ---------------------------------------------------------------------------
# Pruebas del gateway OCPP 1.6J y de la CSMS de demo.
# ---------------------------------------------------------------------------
#
# No hace falta ni la Pico ni el broker: los mensajes MQTT se le pasan al
# gateway a mano con procesar() / recibir(), y los comandos hacia el nodo los
# atrapa _CmdsFalso, que contesta como si la Pico hubiera mandado su ACK.
#
# Hay tres tipos de prueba:
#   * funciones sueltas (conversion de limites, estados y motivos);
#   * el gateway contra un socket falso que contesta al instante
#     (_CsmsFalsa), para revisar el orden de los mensajes y los rechazos;
#   * integracion de verdad: la CSMS de demo levantada en un puerto libre y
#     el gateway conectado por WebSocket, igual que en la demo.

import asyncio
import json
import sqlite3

import aiohttp
import pytest
from aiohttp import web

from backend.config import Config
from backend.ocpp_csms import CsmsDemo
from backend.ocpp_gateway import (IDTAG_LOCAL, OcppGateway, estado_ocpp, idtag_de, limite_kw,
                                  motivo_stop)
from backend.storage import Storage

AZUL = "01:02:03:04"
ROJA = "AA:BB:CC:DD"


def _cfg(url="ws://127.0.0.1:9/ocpp"):
    cfg = Config()
    cfg.device_id = "ev01"
    cfg.ocpp_cp_id = "ev01"
    cfg.ocpp_url = url
    cfg.ocpp_tls = False
    cfg.ocpp_password = ""
    cfg.ocpp_timeout_s = 2
    cfg.ocpp_heartbeat_s = 60
    cfg.ocpp_meter_s = 0
    return cfg


class _CmdsFalso:
    # Hace de CommandService: anota cada comando y responde con el ACK que
    # se le diga (ok=True por defecto).
    def __init__(self, ok=True):
        self.ok = ok
        self.enviados = []

    async def enviar(self, cmd, args=None, origen="panel", device=None):
        self.enviados.append((cmd, args, origen))
        return {"ok": self.ok, "estado": "OK" if self.ok else "RECHAZADO"}


class _CsmsFalsa:
    # Socket falso: cada CALL del gateway recibe al toque la respuesta que
    # arme `respuestas[accion](payload)`. Si la accion no esta, no contesta
    # (sirve para probar el timeout).
    closed = False

    def __init__(self, gw, respuestas):
        self.gw = gw
        self.respuestas = respuestas
        self.frames = []

    async def send_str(self, texto):
        frame = json.loads(texto)
        self.frames.append(frame)
        if frame[0] == 2 and frame[2] in self.respuestas:
            res = json.dumps([3, frame[1], self.respuestas[frame[2]](frame[3])])
            asyncio.get_running_loop().call_soon(
                lambda: asyncio.ensure_future(self.gw.recibir_texto(self, res)))

    def acciones(self):
        return [f[2] for f in self.frames if f[0] == 2]


def _respuestas():
    contador = {"tx": 100}

    def start(_p):
        contador["tx"] += 1
        return {"transactionId": contador["tx"], "idTagInfo": {"status": "Accepted"}}

    return {"Authorize": lambda p: {"idTagInfo": {"status": "Accepted" if p["idTag"] == AZUL
                                                  else "Blocked"}},
            "StartTransaction": start,
            "StopTransaction": lambda p: {},
            "StatusNotification": lambda p: {},
            "MeterValues": lambda p: {}}


@pytest.fixture
def st(tmp_path):
    s = Storage(tmp_path / "ocpp.db")
    yield s
    s.cerrar()


def _evento(tipo, datos, seq=1):
    return {"device": "ev01", "seq": seq, "ts": 1_700_000_000 + seq, "type": tipo, "data": datos}


def _conectar_falso(gw):
    ws = _CsmsFalsa(gw, _respuestas())
    gw._ws = ws
    gw.conectado = True
    gw.aceptado = True
    return ws


async def _esperar(cond, segundos=3.0):
    for _ in range(int(segundos / 0.02)):
        if cond():
            return True
        await asyncio.sleep(0.02)
    return cond()


# ------------------------------------------------------------ funciones
@pytest.mark.parametrize("perfil,kw", [
    ({"chargingSchedule": {"chargingRateUnit": "W",
                           "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 3700}]}}, 3.7),
    ({"chargingSchedule": {"chargingRateUnit": "A",
                           "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 16}]}}, 3.68),
    ({"chargingSchedule": {"chargingRateUnit": "A", "chargingSchedulePeriod": [
        {"startPeriod": 600, "limit": 32}, {"startPeriod": 0, "limit": 10, "numberPhases": 3}]}},
     6.9),
])
def test_limite_de_un_perfil_de_carga(perfil, kw):
    assert limite_kw(perfil) == kw


def test_estados_motivos_e_idtag():
    assert estado_ocpp("CHARGING") == "Charging"
    assert estado_ocpp("PAUSED") == "SuspendedEVSE"
    assert estado_ocpp("raro") is None
    assert motivo_stop("parada de emergencia") == "EmergencyStop"
    assert motivo_stop("remoto") == "Remote"
    assert motivo_stop(None) == "Other"
    assert idtag_de("01-02-03-04") == AZUL
    assert idtag_de(None) == IDTAG_LOCAL


def test_tls_exige_wss(st):
    cfg = _cfg()
    cfg.ocpp_tls = True
    with pytest.raises(ValueError):
        OcppGateway(cfg, st, _CmdsFalso())


def test_migracion_agrega_transaction_id_sin_borrar(tmp_path):
    ruta = tmp_path / "vieja.db"
    db = sqlite3.connect(ruta)
    db.execute("""CREATE TABLE sesiones_carga (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  dispositivo TEXT NOT NULL, sesion INTEGER NOT NULL, ts_fin REAL NOT NULL,
                  energia_kwh REAL NOT NULL, duracion_s INTEGER NOT NULL, costo_usd REAL NOT NULL,
                  motivo TEXT, UNIQUE (dispositivo, sesion, ts_fin))""")
    db.execute("INSERT INTO sesiones_carga (dispositivo, sesion, ts_fin, energia_kwh, duracion_s, "
               "costo_usd) VALUES ('ev01', 7, 1.0, 0.5, 60, 0.1)")
    db.commit()
    db.close()
    s = Storage(ruta)
    try:
        columnas = {f["name"] for f in s.db.execute("PRAGMA table_info(sesiones_carga)")}
        assert {"uid", "ocpp_transaction_id"} <= columnas
        assert s.sesiones()[0]["sesion"] == 7
        assert s.migrar() == []
    finally:
        s.cerrar()


# ------------------------------------------------------------ gateway
def test_ids_unicos_y_timeout(st):
    async def run():
        gw = OcppGateway(_cfg(), st, _CmdsFalso())
        ws = _conectar_falso(gw)
        ws.respuestas["Heartbeat"] = lambda p: {"currentTime": "x"}
        for _ in range(5):
            await gw.llamar("Heartbeat", {})
        ids = [f[1] for f in ws.frames]
        assert len(set(ids)) == 5
        # Sin respuesta: TimeoutError y no queda nada pendiente.
        del ws.respuestas["Heartbeat"]
        with pytest.raises(asyncio.TimeoutError):
            await gw.llamar("Heartbeat", {}, timeout=0.1)
        assert gw._pendientes == {}

    asyncio.run(run())


def test_rfid_autoriza_abre_y_cierra_la_transaccion(st):
    async def run():
        cmds = _CmdsFalso()
        gw = OcppGateway(_cfg(), st, cmds)
        ws = _conectar_falso(gw)
        desp = asyncio.create_task(gw._despachar())
        await gw.procesar("telemetry", {"state": "CONNECTED", "session": None, "total_kwh": 2.5})
        await gw.procesar("events", _evento("rfid", {"ok": True, "uid": AZUL, "session": 1}))
        assert await _esperar(lambda: gw.tx[1]["tx_id"] == 101)
        await gw.procesar("telemetry", {"state": "CHARGING", "session": 1, "total_kwh": 2.6,
                                        "charge_kw": 7.4, "temp_c": 31})
        fin = _evento("session_end", {"session": 1, "kwh": 0.4, "duration_s": 60, "cost": 0.07,
                                      "motivo": "remoto", "uid": AZUL}, seq=2)
        st.guardar_evento(fin)
        await gw.procesar("events", fin)
        assert await _esperar(lambda: "StopTransaction" in ws.acciones())
        desp.cancel()

        acciones = ws.acciones()
        assert acciones.index("Authorize") < acciones.index("StartTransaction") \
            < acciones.index("MeterValues") < acciones.index("StopTransaction")
        start = next(f[3] for f in ws.frames if f[0] == 2 and f[2] == "StartTransaction")
        stop = next(f[3] for f in ws.frames if f[0] == 2 and f[2] == "StopTransaction")
        assert start["idTag"] == AZUL and start["meterStart"] == 2500
        assert stop == {"transactionId": 101, "idTag": AZUL, "meterStop": 2900,
                        "timestamp": stop["timestamp"], "reason": "Remote"}
        assert st.sesiones()[0]["ocpp_transaction_id"] == 101
        assert cmds.enviados == []

    asyncio.run(run())


def test_csms_rechaza_la_manilla_y_se_detiene(st):
    async def run():
        cmds = _CmdsFalso()
        gw = OcppGateway(_cfg(), st, cmds)
        ws = _conectar_falso(gw)
        desp = asyncio.create_task(gw._despachar())
        await gw.procesar("events", _evento("rfid", {"ok": True, "uid": ROJA, "session": 4}))
        # La telemetria de esa sesion no la reabre como LOCAL.
        await gw.procesar("telemetry", {"state": "CHARGING", "session": 4, "session_s": 30})
        await asyncio.sleep(0.05)
        desp.cancel()
        assert cmds.enviados == [("stop", {}, "ocpp")]
        assert "StartTransaction" not in ws.acciones()
        assert st.eventos(5)[0]["tipo"] == "rfid_rechazado"

    asyncio.run(run())


def test_sin_conexion_guarda_start_y_stop_en_orden(st):
    async def run():
        gw = OcppGateway(_cfg(), st, _CmdsFalso())
        # Sin conexion: la manilla se autoriza con la tabla idtags.
        await gw.procesar("telemetry", {"state": "CONNECTED", "session": None, "total_kwh": 1})
        await gw.procesar("events", _evento("rfid", {"ok": True, "uid": AZUL, "session": 2}))
        await gw.procesar("events", _evento("state", {"from": "CONNECTED", "to": "CHARGING"}))
        await gw.procesar("events", _evento("session_end", {"session": 2, "kwh": 0.2,
                                                            "motivo": "boton"}, seq=3))
        assert [i["accion"] for i in gw._cola] == ["StartTransaction", "StopTransaction"]
        ws = _conectar_falso(gw)
        desp = asyncio.create_task(gw._despachar())
        assert await _esperar(lambda: not gw._cola)
        desp.cancel()
        stop = next(f[3] for f in ws.frames if f[0] == 2 and f[2] == "StopTransaction")
        assert stop["transactionId"] == 101 and stop["meterStop"] == 1200
        assert stop["reason"] == "Local"

    asyncio.run(run())


def test_no_hay_doble_start_ni_stop_remoto(st):
    async def run():
        cmds = _CmdsFalso()
        gw = OcppGateway(_cfg(), st, cmds)
        _conectar_falso(gw)
        gw._abrir(5, IDTAG_LOCAL)
        gw.tx[5]["tx_id"] = 77
        assert await gw.remote_start({"idTag": AZUL}) == {"status": "Rejected"}
        assert await gw.remote_stop({"transactionId": 12}) == {"status": "Rejected"}
        assert cmds.enviados == []
        assert await gw.remote_stop({"transactionId": 77}) == {"status": "Accepted"}
        assert cmds.enviados == [("stop", {}, "ocpp")]

    asyncio.run(run())


def test_remote_start_respeta_el_veto_del_nodo_y_el_saldo(st):
    async def run():
        cmds = _CmdsFalso(ok=False)       # la Pico rechaza (sin auto, falla, ...)
        gw = OcppGateway(_cfg(), st, cmds)
        assert await gw.remote_start({"idTag": AZUL}) == {"status": "Rejected"}
        assert gw._remote_idtag is None
        # Manilla nuestra pero bloqueada: ni siquiera se le pregunta a la Pico.
        assert await gw.remote_start({"idTag": ROJA}) == {"status": "Rejected"}
        assert len(cmds.enviados) == 1
        cmds.ok = True
        assert await gw.remote_start({"idTag": AZUL}) == {"status": "Accepted"}
        # La sesion que abrio el start se anota con el idTag remoto, sin esperar.
        await gw.procesar("telemetry", {"state": "CHARGING", "session": 9, "session_s": 1})
        assert gw.tx[9]["idtag"] == AZUL

    asyncio.run(run())


def test_perfil_de_carga_va_por_demand_response(st):
    async def run():
        cmds = _CmdsFalso()
        gw = OcppGateway(_cfg(), st, cmds)
        perfil = {"connectorId": 1, "csChargingProfiles": {
            "chargingProfileId": 1, "stackLevel": 0, "chargingProfilePurpose": "TxDefaultProfile",
            "chargingProfileKind": "Absolute", "chargingSchedule": {
                "chargingRateUnit": "W", "chargingSchedulePeriod": [{"startPeriod": 0,
                                                                     "limit": 2000}]}}}
        assert await gw.set_charging_profile(perfil) == {"status": "Accepted"}
        assert await gw.clear_charging_profile({}) == {"status": "Accepted"}
        assert cmds.enviados == [("demand_response", {"limit_kw": 2.0}, "ocpp"),
                                 ("demand_response", {"limit_kw": None}, "ocpp")]

    asyncio.run(run())


# ------------------------------------------------------------ integracion
def test_integracion_gateway_y_csms_de_demo(st):
    async def run():
        cfg = _cfg()
        csms = CsmsDemo(cfg, st)
        app = web.Application()
        csms.registrar_rutas(app)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        puerto = site._server.sockets[0].getsockname()[1]
        cfg.ocpp_url = "ws://127.0.0.1:%d/ocpp" % puerto
        cmds = _CmdsFalso()
        gw = OcppGateway(cfg, st, cmds)
        tarea = asyncio.create_task(gw.run())
        try:
            assert await _esperar(lambda: gw.aceptado)
            gw.recibir("telemetry", {"state": "CONNECTED", "session": None, "total_kwh": 3})
            gw.recibir("events", _evento("rfid", {"ok": True, "uid": AZUL, "session": 1}))
            assert await _esperar(lambda: 1 in gw.tx and gw.tx[1]["tx_id"] is not None)
            tx = gw.tx[1]["tx_id"]

            # La CSMS pide terminar: el gateway manda `stop` por el unico camino.
            r = await csms.pedir("ev01", "RemoteStopTransaction", {"transactionId": tx})
            assert r == {"status": "Accepted"} and cmds.enviados[-1][0] == "stop"
            fin = _evento("session_end", {"session": 1, "kwh": 0.1, "motivo": "remoto",
                                          "uid": AZUL}, seq=5)
            st.guardar_evento(fin)
            gw.recibir("events", fin)
            assert await _esperar(lambda: st.sesiones()[0]["ocpp_transaction_id"] == tx)

            # La Red Card esta bloqueada en idtags: la CSMS la rechaza.
            gw.recibir("events", _evento("rfid", {"ok": True, "uid": ROJA, "session": 2}, seq=6))
            assert await _esperar(lambda: 2 in gw._rechazadas)

            # Si la CSMS corta la conexion, el gateway vuelve solo.
            await csms.conectados["ev01"].close()
            assert await _esperar(lambda: not gw.aceptado)
            assert await _esperar(lambda: gw.aceptado, 5)

            acciones = [m["accion"] for m in st.ocpp_mensajes(100)
                        if m["direccion"] == "tx" and m["tipo"] == 2]
            assert acciones.count("BootNotification") == 2
            for accion in ("Authorize", "StartTransaction", "StopTransaction",
                           "StatusNotification"):
                assert accion in acciones
        finally:
            tarea.cancel()
            await asyncio.gather(tarea, return_exceptions=True)
            await runner.cleanup()

    asyncio.run(run())


def test_csms_exige_clave_si_hay_ocpp_password(st):
    async def run():
        cfg = _cfg()
        cfg.ocpp_password = "clave-de-prueba"
        csms = CsmsDemo(cfg, st)
        app = web.Application()
        csms.registrar_rutas(app)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        puerto = site._server.sockets[0].getsockname()[1]
        try:
            async with aiohttp.ClientSession() as http:
                with pytest.raises(aiohttp.WSServerHandshakeError):
                    await http.ws_connect("ws://127.0.0.1:%d/ocpp/ev01" % puerto,
                                          protocols=("ocpp1.6",))
            cfg.ocpp_url = "ws://127.0.0.1:%d/ocpp" % puerto
            gw = OcppGateway(cfg, st, _CmdsFalso())
            tarea = asyncio.create_task(gw.run())
            assert await _esperar(lambda: gw.aceptado)
            tarea.cancel()
            await asyncio.gather(tarea, return_exceptions=True)
        finally:
            await runner.cleanup()

    asyncio.run(run())
