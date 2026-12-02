# ---------------------------------------------------------------------------
# Pruebas de la billetera de la Pico: cobrar sin internet.
# ---------------------------------------------------------------------------
#
# QUE SE PRUEBA
# -------------
# 1. La lista firmada que arma el backend la acepta la Pico de verdad (se
#    cruzan backend/main.py y firmware/commands.py + billetera.py).
# 2. Una lista vieja, de otro nodo o con firma falsa no se aplica.
# 3. Autorizar sin lista, desconocida, bloqueada, sin saldo y con saldo.
# 4. El cobro offline queda pendiente y se descuenta del saldo disponible;
#    cuando el backend lo confirma ("cobrados"), el pendiente se borra.
# 5. La billetera sobrevive a un reinicio (se guarda en la flash).
# 6. El control corta la sesion cuando el costo alcanza el saldo.
# 7. El backend no cobra dos veces el mismo pago y migra la columna pago_id.
#
# COMO SE EJECUTA
# ---------------
#     .venv\Scripts\python -m pytest tests\test_billetera.py -v

import json
import sqlite3
import types

import pytest

import billetera
import commands as fw_commands
import config as cfg
import control
import microgrid
from backend.commands import firmar_cuerpo
from backend.main import Servicio
from backend.storage import Storage

CLAVE = "clave-de-prueba-0123456789abcdef"
DEV = cfg.DEVICE_ID


@pytest.fixture
def st(tmp_path):
    s = Storage(tmp_path / "b.db")
    yield s
    s.cerrar()


@pytest.fixture
def clave(monkeypatch):
    monkeypatch.setattr(cfg, "CMD_KEY", CLAVE)
    return CLAVE


def _lista(ts, manillas, cobrados=(), dev=DEV):
    return {"dev": dev, "ts_ms": ts, "manillas": manillas, "cobrados": list(cobrados)}


AZUL = ["01:02:03:04", "Manilla azul", 10.0, 1]


class _AppFalsa:
    # Lo que usa CommandService.on_lista: la billetera y emit_event.
    def __init__(self, base):
        self.billetera = billetera.Billetera(str(base))
        self.eventos = []

    def emit_event(self, tipo, datos=None, nivel="info"):
        self.eventos.append((tipo, datos, nivel))


def _publicar_desde_backend(st, tmp_path):
    # Usa el publicar_manillas real del backend con un puente que guarda lo
    # publicado, y devuelve (topico, mensaje, retain).
    publicado = []
    falso = types.SimpleNamespace(
        cfg=types.SimpleNamespace(cmd_key=CLAVE, device_id=DEV,
                                  topic=lambda c, d=None: "ds8/evcharge/%s/%s" % (d or DEV, c)),
        bridge=types.SimpleNamespace(conectado=True, publicar=lambda t, m, qos=1, retain=False:
                                     publicado.append((t, m, retain)) or True),
        storage=st, hub=types.SimpleNamespace(emitir=lambda *a: None),
        lista_publicada=None, lista_ts=0)
    falso.estado_billetera = lambda: {}
    assert Servicio.publicar_manillas(falso) is True
    # Sin cambios no se vuelve a publicar.
    assert Servicio.publicar_manillas(falso) is False
    return publicado[0]


def test_lista_del_backend_llega_firmada_y_la_pico_la_aplica(st, clave, tmp_path):
    topico, msg, retain = _publicar_desde_backend(st, tmp_path)
    assert topico.endswith("/idtags") and retain is True
    app = _AppFalsa(tmp_path)
    svc = fw_commands.CommandService(app)
    svc.on_mqtt_message(cfg.T_IDTAGS, json.dumps(msg).encode(), 1, True)
    assert app.eventos[-1][0] == "lista_aplicada"
    assert app.billetera.autorizar("01:02:03:04")[:3] == (True, "Manilla azul", 10.0)
    # La retenida llega otra vez al reconectar: se ignora sin avisar.
    svc.on_mqtt_message(cfg.T_IDTAGS, json.dumps(msg).encode(), 1, True)
    assert len(app.eventos) == 1


def test_lista_falsa_vieja_o_ajena_no_se_aplica(clave, tmp_path):
    app = _AppFalsa(tmp_path)
    svc = fw_commands.CommandService(app)

    def llega(cuerpo, firma=CLAVE):
        svc.on_mqtt_message(cfg.T_IDTAGS, json.dumps(firmar_cuerpo(firma, cuerpo)).encode(), 1, True)

    llega(_lista(2000, [AZUL]))
    # Alguien sin la clave intenta subir el saldo.
    llega(_lista(3000, [["01:02:03:04", "Manilla azul", 999.0, 1]]), firma="otra-clave")
    # Una lista firmada pero vieja (reenviada) con mas saldo.
    llega(_lista(1000, [["01:02:03:04", "Manilla azul", 500.0, 1]]))
    # Firmada para otro cargador.
    llega(_lista(4000, [["01:02:03:04", "Manilla azul", 300.0, 1]], dev="ev99"))
    motivos = [e[1]["motivo"] for e in app.eventos if e[0] == "lista_rechazada"]
    assert motivos == ["firma invalida", "lista vieja", "lista para otro nodo"]
    assert app.billetera.disponible("01:02:03:04") == 10.0


def test_autorizar_sin_lista_desconocida_bloqueada_y_sin_saldo(tmp_path):
    b = billetera.Billetera(str(tmp_path))
    assert b.autorizar("01:02:03:04")[3] == "sin lista de saldos"
    b.aplicar(_lista(1, [AZUL, ["AA:BB:CC:DD", "Manilla roja", 5.0, 0],
                         ["55:66:77:88", "Manilla amarilla", 0.0, 1]]))
    assert b.autorizar("99:99:99:99")[3] == "desconocido"
    assert b.autorizar("AA:BB:CC:DD")[3] == "bloqueada"
    assert b.autorizar("55:66:77:88")[3] == "sin saldo"
    assert b.autorizar("01:02:03:04")[0] is True


def test_cobro_offline_pendiente_y_confirmado(tmp_path):
    b = billetera.Billetera(str(tmp_path))
    b.aplicar(_lista(1, [AZUL]))
    # Sin internet: dos cargas. Cada una queda pendiente y baja el saldo.
    pago1, resto1 = b.cobrar("01:02:03:04", 3.0)
    pago2, resto2 = b.cobrar("01:02:03:04", 4.0)
    assert (resto1, resto2) == (7.0, 3.0) and pago1 != pago2
    # Vuelve internet. El backend cobro solo la primera (la segunda todavia
    # no le llego): su lista trae 7.0 y el pago 1 como cobrado.
    b.aplicar(_lista(2, [["01:02:03:04", "Manilla azul", 7.0, 1]], [pago1]))
    assert b.disponible("01:02:03:04") == 3.0 and len(b.pendientes) == 1
    # Llega la segunda al backend: lista con 3.0 y los dos pagos cobrados.
    b.aplicar(_lista(3, [["01:02:03:04", "Manilla azul", 3.0, 1]], [pago1, pago2]))
    assert b.disponible("01:02:03:04") == 3.0 and b.pendientes == []


def test_recarga_durante_una_carga_offline(tmp_path):
    # Se cobro offline (pendiente) y mientras tanto alguien recargo 5 USD en
    # el panel. La lista nueva trae la recarga pero todavia no el cobro: la
    # Pico no pierde el pendiente.
    b = billetera.Billetera(str(tmp_path))
    b.aplicar(_lista(1, [AZUL]))
    b.cobrar("01:02:03:04", 2.0)
    b.aplicar(_lista(2, [["01:02:03:04", "Manilla azul", 15.0, 1]]))
    assert b.disponible("01:02:03:04") == 13.0


def test_billetera_sobrevive_un_reinicio(tmp_path):
    b = billetera.Billetera(str(tmp_path))
    b.aplicar(_lista(5, [AZUL]))
    pago, _ = b.cobrar("01:02:03:04", 1.5)
    otra = billetera.Billetera(str(tmp_path))
    assert otra.ts == 5 and otra.pendientes[0][0] == pago
    assert otra.disponible("01:02:03:04") == 8.5
    # Un archivo roto no tumba el arranque: queda vacia.
    (tmp_path / cfg.DATA_WALLET).write_text("{roto")
    assert not billetera.Billetera(str(tmp_path)).tiene_lista()


def test_control_corta_cuando_se_acaba_el_saldo(tmp_path):
    settings = microgrid.Settings(cfg)
    app = types.SimpleNamespace(
        cp=microgrid.ChargePoint(settings), settings=settings, session_uid="01:02:03:04",
        billetera=billetera.Billetera(str(tmp_path)), eventos=[],
        buzzer=types.SimpleNamespace(beep=lambda *a: None),
        tasks=types.SimpleNamespace(run=lambda *a: None))
    app.emit_event = lambda tipo, datos=None, nivel="info": app.eventos.append((tipo, datos))
    app.billetera.aplicar(_lista(1, [["01:02:03:04", "Manilla azul", 0.02, 1]]))
    app.cp.step(4.0, 2.0, 25.0, True)
    assert app.cp.request_start()[0]
    lazo = control.ControlLoop.__new__(control.ControlLoop)
    lazo.app = app
    # Con poca energia todavia alcanza.
    app.cp.session_kwh = 0.05
    lazo.revisar_saldo()
    assert app.cp.session_active
    # 0.12 kWh x 0.18 USD = 0.0216 USD > 0.02 USD: se corta.
    app.cp.session_kwh = 0.12
    lazo.revisar_saldo()
    assert not app.cp.session_active
    assert app.eventos[-1][0] == "session_end" and app.eventos[-1][1]["motivo"] == "saldo agotado"


def test_backend_no_cobra_dos_veces_el_mismo_pago(st):
    def fin(seq, ts, pago):
        return {"device": DEV, "seq": seq, "ts": ts, "type": "session_end",
                "data": {"session": 1, "kwh": 1.0, "cost": 2.0, "motivo": "boton",
                         "uid": "01:02:03:04", "idtag": "Manilla azul", "pago": pago}}

    st.guardar_evento(fin(10, 100.0, "abcd1234"))
    # El mismo pago con otro seq y otra hora (por ejemplo, tras reiniciar la
    # Pico en el simulador): no se vuelve a cobrar.
    st.guardar_evento(fin(11, 200.0, "abcd1234"))
    assert st.autorizar_uid("01:02:03:04")[2] == 8.0
    assert st.lista_manillas(DEV)["cobrados"] == ["abcd1234"]


def test_migracion_agrega_pago_id(tmp_path):
    ruta = tmp_path / "vieja.db"
    db = sqlite3.connect(ruta)
    db.execute("""CREATE TABLE sesiones_carga (id INTEGER PRIMARY KEY AUTOINCREMENT,
        dispositivo TEXT NOT NULL, sesion INTEGER NOT NULL, ts_fin REAL NOT NULL,
        energia_kwh REAL NOT NULL, duracion_s INTEGER NOT NULL, costo_usd REAL NOT NULL,
        motivo TEXT, UNIQUE (dispositivo, sesion, ts_fin))""")
    db.execute("INSERT INTO sesiones_carga (dispositivo, sesion, ts_fin, energia_kwh, duracion_s,"
               " costo_usd) VALUES ('ev01', 1, 1.0, 0.5, 60, 0.09)")
    db.commit()
    db.close()
    s = Storage(ruta)
    try:
        columnas = {f["name"] for f in s.db.execute("PRAGMA table_info(sesiones_carga)")}
        assert "pago_id" in columnas and len(s.sesiones()) == 1
    finally:
        s.cerrar()
