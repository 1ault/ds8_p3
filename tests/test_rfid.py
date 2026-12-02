# ---------------------------------------------------------------------------
# Pruebas del RFID de manillas y del saldo prepago SIMULADO
# ---------------------------------------------------------------------------
#
# QUE SE PRUEBA
# -------------
# 1. Normalizacion del UID (firmware/rfid.py y backend/storage.py dan lo mismo).
# 2. Autorizacion en SQLite: conocida, desconocida, bloqueada y sin saldo.
# 3. Recarga y cobro: el saldo nunca baja de 0 y un session_end reenviado no
#    cobra dos veces.
# 4. Migracion: una base vieja sin uid/idtag/saldo_restante_usd gana esas
#    columnas sin perder filas.
# 5. Sesion con uid en sesiones_carga.
# 6. RfidService del firmware: antirrebote, manilla desconocida y una sola
#    sesion por presentacion. Autoriza con la billetera de la Pico, cargada
#    con la misma lista que arma el backend.
# 7. Backend: una manilla sin saldo genera "rfid_rechazado" y un `stop`.
#
# COMO SE EJECUTA
# ---------------
#     .venv\Scripts\python -m pytest tests\test_rfid.py -v
#
# No necesita lector, Pico ni broker: el driver MFRC522 no se instancia y la
# App del firmware se reemplaza por un objeto de prueba.

import asyncio
import sqlite3
import types

import pytest

import config as cfg
import control
import microgrid
import billetera
import rfid
from backend.main import Servicio
from backend.storage import Storage, normalizar_uid


@pytest.fixture
def st(tmp_path):
    # Base SQLite aislada por prueba, ya con las 4 manillas de demostracion.
    s = Storage(tmp_path / "t.db")
    yield s
    s.cerrar()


def _fin_sesion(seq, uid, costo, kwh=1.0, sesion=1):
    # Evento session_end tal como lo publica el nodo (con uid e idtag).
    return {"device": "ev01", "seq": seq, "ts": 1_800_000_000 + seq, "iso": "x",
            "type": "session_end", "level": "info",
            "data": {"session": sesion, "kwh": kwh, "duration_s": 600, "cost": costo,
                     "motivo": "usuario", "uid": uid, "idtag": "Manilla azul"}}


# ------------------------------------------------------------ normalizacion
@pytest.mark.parametrize("entrada, esperado", [
    ("01:02:03:04", "01:02:03:04"),
    ("aa-bb-cc-dd", "AA:BB:CC:DD"),
    ("01 02 03 04", "01:02:03:04"),
    ("01020304", "01:02:03:04"),
    ([0xC0, 0xFF, 0xEE, 0x99], "C0:FF:EE:99"),
    (bytes([4, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66]), "04:11:22:33:44:55:66"),
    ("0102", None),
    ("ZZ:02:03:04", None),
    ([1, 2, 3, 300], None),
    (None, None),
])
def test_normalizacion_uid(entrada, esperado):
    # El firmware y el backend deben coincidir: si no, el saldo se buscaria
    # con otro texto y la manilla pareceria desconocida.
    assert rfid.normalizar_uid(entrada) == esperado
    assert normalizar_uid(entrada) == esperado


# ------------------------------------------------------------- autorizacion
def test_autorizacion_conocida_desconocida_bloqueada(st):
    # Seed: azul 10 USD, roja bloqueada, y un UID que no existe.
    assert st.autorizar_uid("01:02:03:04") == (True, "Manilla azul", 10.0)
    assert st.autorizar_uid("01020304") == (True, "Manilla azul", 10.0)
    assert st.autorizar_uid("DE:AD:BE:EF") == (False, None, None)
    ok, nombre, _saldo = st.autorizar_uid("AA:BB:CC:DD")
    assert not ok and nombre == "Manilla roja"
    assert st.autorizar_uid("basura") == (False, None, None)


def test_bloquear_y_desbloquear(st):
    assert st.fijar_activo("11:22:33:44", False)
    assert st.autorizar_uid("11:22:33:44")[0] is False
    assert st.fijar_activo("11:22:33:44", True)
    assert st.autorizar_uid("11:22:33:44")[0] is True
    assert st.fijar_activo("DE:AD:BE:EF", False) is False


# ---------------------------------------------------------- recarga y cobro
def test_recarga_y_cobro(st):
    # Amarilla: 1 USD. Recarga de 4 -> 5. Cobro de 1.5 -> 3.5.
    assert st.recargar_saldo("55:66:77:88", 4) == 5.0
    assert st.cobrar_sesion("55:66:77:88", kwh=8.0, costo=1.5) == 3.5
    # Un cobro mayor que el saldo lo deja en 0, nunca negativo, y con 0 la
    # siguiente sesion se rechaza.
    assert st.cobrar_sesion("55:66:77:88", kwh=50.0, costo=9.0) == 0.0
    assert st.autorizar_uid("55:66:77:88") == (False, "Manilla amarilla", 0.0)
    # Desconocida: no hay nada que cobrar ni recargar.
    assert st.cobrar_sesion("DE:AD:BE:EF", 1.0, 0.18) is None
    assert st.recargar_saldo("DE:AD:BE:EF", 5) is None
    # Montos invalidos se rechazan.
    with pytest.raises(ValueError):
        st.recargar_saldo("55:66:77:88", 0)
    with pytest.raises(ValueError):
        st.recargar_saldo("55:66:77:88", -3)


def test_sesion_con_uid_se_cobra_una_sola_vez(st):
    # Una sesion de 10 kWh a 0.18 USD = 1.8 USD sobre la azul (10 USD).
    ev = _fin_sesion(seq=7, uid="01:02:03:04", costo=1.8, kwh=10.0)
    assert st.guardar_evento(ev) is True
    fila = st.sesiones()[0]
    assert fila["uid"] == "01:02:03:04"
    assert fila["idtag"] == "Manilla azul"
    assert fila["energia_kwh"] == 10.0 and fila["costo_usd"] == 1.8
    assert fila["saldo_restante_usd"] == pytest.approx(8.2)
    # El nodo reenvia el mismo evento desde su cola offline: no se duplica
    # la sesion ni se vuelve a cobrar.
    assert st.guardar_evento(ev) is False
    assert len(st.sesiones()) == 1
    assert st.autorizar_uid("01:02:03:04")[2] == pytest.approx(8.2)
    # La ultima transaccion es la que muestra el panel.
    assert st.ultima_transaccion()["saldo_restante_usd"] == pytest.approx(8.2)


def test_sesion_sin_uid_no_cobra(st):
    # Sesion abierta con el boton: uid None -> se guarda, nadie paga.
    ev = _fin_sesion(seq=8, uid=None, costo=2.0)
    ev["data"]["idtag"] = None
    assert st.guardar_evento(ev)
    fila = st.sesiones()[0]
    assert fila["uid"] is None and fila["saldo_restante_usd"] is None
    assert st.autorizar_uid("01:02:03:04")[2] == 10.0


def test_sesion_con_uid_desconocido_no_cobra(st):
    assert st.guardar_evento(_fin_sesion(seq=9, uid="DE:AD:BE:EF", costo=2.0))
    fila = st.sesiones()[0]
    assert fila["uid"] == "DE:AD:BE:EF" and fila["saldo_restante_usd"] is None


# --------------------------------------------------------------- migracion
def test_migracion_agrega_columnas_sin_perder_datos(tmp_path):
    # Base "vieja": sesiones_carga sin columnas del RFID y con una fila.
    ruta = tmp_path / "vieja.db"
    db = sqlite3.connect(str(ruta))
    db.execute("""CREATE TABLE sesiones_carga (
        id INTEGER PRIMARY KEY AUTOINCREMENT, dispositivo TEXT NOT NULL,
        sesion INTEGER NOT NULL, ts_fin REAL NOT NULL, energia_kwh REAL NOT NULL,
        duracion_s INTEGER NOT NULL, costo_usd REAL NOT NULL, motivo TEXT,
        UNIQUE (dispositivo, sesion, ts_fin))""")
    db.execute("INSERT INTO sesiones_carga (dispositivo, sesion, ts_fin, energia_kwh, "
               "duracion_s, costo_usd, motivo) VALUES ('ev01', 1, 1.0, 2.0, 60, 0.36, 'usuario')")
    db.commit()
    db.close()

    s = Storage(ruta)
    cols = {f["name"] for f in s.db.execute("PRAGMA table_info(sesiones_carga)")}
    assert {"uid", "idtag", "saldo_restante_usd"} <= cols
    assert s.sesiones()[0]["energia_kwh"] == 2.0
    # Correrla otra vez no agrega nada: es idempotente.
    assert s.migrar() == []
    # La tabla idtags existe y trae el seed.
    assert len(s.idtags()) == 4
    s.cerrar()


def test_seed_no_pisa_saldo_existente(tmp_path):
    # Reabrir la base (reiniciar el backend) no debe devolver el saldo inicial.
    ruta = tmp_path / "t.db"
    s = Storage(ruta)
    s.recargar_saldo("01:02:03:04", 5)
    s.cerrar()
    s = Storage(ruta)
    assert s.autorizar_uid("01:02:03:04")[2] == 15.0
    s.cerrar()


# ------------------------------------------------------- firmware: servicio
class _AppFalsa:
    # Lo minimo de la App que usa RfidService: la FSM real, un buzzer y un
    # TaskRunner que no ejecutan nada, y un emit_event que anota.
    def __init__(self, base):
        self.cp = microgrid.ChargePoint(microgrid.Settings(cfg))
        self.eventos = []
        self.session_uid = None
        self.session_idtag = None
        self.buzzer = types.SimpleNamespace(beep=lambda *a: None)
        self.tasks = types.SimpleNamespace(run=lambda *a: None)
        # Billetera con las 4 manillas de ejemplo, como si ya hubiera llegado
        # la lista firmada del backend (la roja viene bloqueada).
        self.billetera = billetera.Billetera(str(base))
        self.billetera.aplicar({"dev": cfg.DEVICE_ID, "ts_ms": 1, "cobrados": [], "manillas": [
            ["01:02:03:04", "Manilla azul", 10.0, 1], ["11:22:33:44", "Manilla verde", 5.0, 1],
            ["55:66:77:88", "Manilla amarilla", 1.0, 1], ["AA:BB:CC:DD", "Manilla roja", 0.0, 0]]})

    def emit_event(self, tipo, datos=None, nivel="info"):
        self.eventos.append((tipo, datos, nivel))


def _con_vehiculo(app):
    # Un paso de la FSM con auto presente: AVAILABLE -> CONNECTED.
    app.cp.step(4.0, 2.0, 25.0, True)


def test_rfid_servicio_inicia_una_sola_sesion(tmp_path):
    app = _AppFalsa(tmp_path)
    _con_vehiculo(app)
    srv = control.RfidService(app, None)
    assert srv.on_uid("01:02:03:04", ahora=1000) == "iniciado"
    assert app.cp.session_active and app.session_uid == "01:02:03:04"
    assert app.session_idtag == "Manilla azul"
    assert app.eventos[-1][0] == "rfid" and app.eventos[-1][1]["ok"] is True
    # La misma manilla apoyada ("Hold"): dentro de la ventana se ignora.
    assert srv.on_uid("01:02:03:04", ahora=1250) == "ignorado"
    assert srv.on_uid("01:02:03:04", ahora=4000) == "ignorado"
    assert app.cp.session_id == 1
    # Pasado el antirrebote, volver a pasarla no abre otra sesion.
    assert srv.on_uid("01:02:03:04", ahora=4000 + cfg.RFID_DEBOUNCE_MS) == "rechazado"
    assert app.cp.session_id == 1
    assert app.eventos[-1][1]["ok"] is False


def test_rfid_servicio_desconocida_no_carga(tmp_path):
    app = _AppFalsa(tmp_path)
    _con_vehiculo(app)
    srv = control.RfidService(app, None)
    # La Red Card esta bloqueada en la lista: se deniega sin tocar la FSM.
    assert srv.on_uid("AA:BB:CC:DD", ahora=0) == "denegado"
    assert not app.cp.session_active
    tipo, datos, nivel = app.eventos[-1]
    assert tipo == "rfid_denegado" and datos["uid"] == "AA:BB:CC:DD" and nivel == "warning"
    assert datos["motivo"] == "bloqueada"
    # Una tarjeta que no esta en la lista.
    assert srv.on_uid("99:99:99:99", ahora=0) == "denegado"
    assert app.eventos[-1][1]["motivo"] == "desconocido"


def test_rfid_servicio_sin_vehiculo_rechaza(tmp_path):
    app = _AppFalsa(tmp_path)
    srv = control.RfidService(app, None)
    assert srv.on_uid("11:22:33:44", ahora=0) == "rechazado"
    assert not app.cp.session_active and app.session_uid is None


# ---------------------------------------------------- backend: revisar_rfid
def test_backend_rechaza_manilla_sin_saldo_y_manda_stop(st):
    # El nodo acepto la amarilla con su lista local, pero en SQLite ya no
    # tiene saldo: el backend registra rfid_rechazado y envia `stop`.
    st.cobrar_sesion("55:66:77:88", 0, 5.0)
    enviados = []

    async def enviar(cmd, args=None, origen="panel", device=None):
        enviados.append((cmd, origen, device))
        return {"ok": True}

    falso = types.SimpleNamespace(storage=st, hub=types.SimpleNamespace(emitir=lambda *a: None),
                                  cmds=types.SimpleNamespace(enviar=enviar))
    ev = {"type": "rfid", "data": {"uid": "55:66:77:88", "idtag": "Manilla amarilla",
                                   "ok": True, "session": 1}}

    async def correr():
        Servicio.revisar_rfid(falso, "ev01", ev)
        await asyncio.sleep(0)

    asyncio.run(correr())
    assert enviados == [("stop", "rfid", "ev01")]
    tipos = [e["tipo"] for e in st.eventos()]
    assert "rfid_rechazado" in tipos


def test_backend_acepta_manilla_con_saldo(st):
    enviados = []

    async def enviar(*a, **k):
        enviados.append(a)

    falso = types.SimpleNamespace(storage=st, hub=types.SimpleNamespace(emitir=lambda *a: None),
                                  cmds=types.SimpleNamespace(enviar=enviar))
    ev = {"type": "rfid", "data": {"uid": "01:02:03:04", "ok": True}}

    async def correr():
        Servicio.revisar_rfid(falso, "ev01", ev)
        await asyncio.sleep(0)

    asyncio.run(correr())
    assert enviados == []


# ------------------------------------------------------- historial de pagos
def test_historial_de_pagos_por_manilla(st, capsys):
    # Dos cargas de la azul y una de la verde, en ese orden.
    st.guardar_evento(_fin_sesion(seq=1, uid="01:02:03:04", costo=0.029, kwh=0.162, sesion=1))
    st.guardar_evento(_fin_sesion(seq=2, uid="01:02:03:04", costo=0.5, kwh=2.8, sesion=2))
    verde = _fin_sesion(seq=3, uid="11:22:33:44", costo=1.0, kwh=5.5, sesion=3)
    verde["data"]["idtag"] = "Manilla verde"
    st.guardar_evento(verde)
    # Una sesion con el boton (sin manilla) no es un pago.
    sin_manilla = _fin_sesion(seq=4, uid=None, costo=0.3, sesion=4)
    sin_manilla["data"].pop("uid")
    st.guardar_evento(sin_manilla)

    todos = st.pagos()
    assert [p["sesion"] for p in todos] == [3, 2, 1]  # lo mas nuevo arriba
    azul = st.pagos("01-02-03-04")  # el UID se normaliza
    assert [p["costo_usd"] for p in azul] == [0.5, 0.029]
    assert azul[-1]["saldo_restante_usd"] == pytest.approx(9.971)
    assert st.pagos("no-es-un-uid") == []

    resumen = {r["nombre"]: r for r in st.resumen_pagos()}
    assert resumen["Manilla azul"]["cargas"] == 2
    assert resumen["Manilla azul"]["total_usd"] == pytest.approx(0.529)
    assert resumen["Manilla verde"]["total_usd"] == pytest.approx(1.0)
    assert resumen["Manilla amarilla"]["cargas"] == 0

    # La CLI muestra los montos con 3 decimales.
    from backend.cli import _pagos
    assert _pagos(st, ["01:02:03:04"], 20) == 0
    salida = capsys.readouterr().out
    assert "0.029" in salida and "0.529" in salida


def test_api_de_pagos(st):
    from aiohttp import web
    import aiohttp

    from backend.config import Config
    from backend.main import crear_app

    st.guardar_evento(_fin_sesion(seq=1, uid="01:02:03:04", costo=0.029, kwh=0.162))

    async def run():
        cfg = Config()
        cfg.panel_password = ""
        srv = types.SimpleNamespace(cfg=cfg, storage=st, csms=None)
        runner = web.AppRunner(crear_app(srv))
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        base = "http://127.0.0.1:%d" % site._server.sockets[0].getsockname()[1]
        try:
            async with aiohttp.ClientSession() as http:
                async with http.get(base + "/api/pagos?uid=01:02:03:04") as r:
                    datos = await r.json()
                    assert r.status == 200
                    assert datos["pagos"][0]["costo_usd"] == 0.029
                    assert len(datos["resumen"]) == 4
                async with http.get(base + "/api/pagos?uid=11:22:33:44") as r:
                    assert (await r.json())["pagos"] == []
                async with http.get(base + "/api/pagos?n=abc") as r:
                    assert r.status == 400
        finally:
            await runner.cleanup()

    asyncio.run(run())
