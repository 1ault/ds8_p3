# ---------------------------------------------------------------------------
# Pruebas de las buenas practicas IoT: comandos firmados y TLS.
# ---------------------------------------------------------------------------
#
# El backend firma con backend.commands.firmar y la Pico verifica con
# firmware/commands.py. Aqui se cruzan los dos de verdad: si un lado cambia
# el formato, estas pruebas fallan.

import asyncio
import hashlib
import hmac
import json
import time
import types

import pytest

import commands as fw_commands
import config as cfg
import mqtt_client as mq
import utils
from backend.commands import firmar

CLAVE = "clave-de-prueba-0123456789abcdef"


class _AppFalsa:
    # Lo minimo de la App que usa CommandService para verificar y responder.
    def __init__(self, ahora_ms, synced=True):
        self.clock = types.SimpleNamespace(synced=synced, now=lambda: (ahora_ms, ""))
        self.cp = types.SimpleNamespace(state="AVAILABLE")
        self.lanzados = []
        self.eventos = []
        self.publicados = []
        self.tasks = types.SimpleNamespace(run=lambda coro, nombre: self._lanzar(coro))
        self.store = types.SimpleNamespace(log_event=lambda e: None)

    def _lanzar(self, coro):
        self.lanzados.append(coro)
        coro.close()

    def emit_event(self, tipo, datos=None, nivel="info"):
        self.eventos.append((tipo, datos, nivel))

    def publish(self, topic, payload, qos=0, retain=False, queue=True):
        self.publicados.append((topic, payload))

    def _stamp(self, payload):
        return dict(payload, ts_ms=0, iso="")


@pytest.fixture
def clave(monkeypatch):
    monkeypatch.setattr(cfg, "CMD_KEY", CLAVE)
    return CLAVE


def _servicio(ahora_ms=None, synced=True):
    ahora_ms = int(time.time() * 1000) if ahora_ms is None else ahora_ms
    app = _AppFalsa(ahora_ms, synced)
    return fw_commands.CommandService(app), app


def _llega(svc, msg):
    svc.on_mqtt_message(cfg.T_CMD, json.dumps(msg).encode(), 1, False)


def test_hmac_de_la_pico_igual_al_de_python():
    for k in (b"k", b"x" * 100, CLAVE.encode()):
        m = b'{"cmd":"ping"}'
        assert utils.hmac_sha256(k, m) == hmac.new(k, m, hashlib.sha256).hexdigest()
    assert utils.iguales("abc", "abc") and not utils.iguales("abc", "abd")
    assert not utils.iguales("abc", "ab")


def test_comando_firmado_por_el_backend_se_ejecuta(clave):
    svc, app = _servicio()
    _llega(svc, firmar(clave, "c1", cfg.DEVICE_ID, "ping", {}, "panel"))
    assert len(app.lanzados) == 1 and app.eventos == [] and svc.rechazados == 0


@pytest.mark.parametrize("cambio, motivo", [
    (lambda m: dict(m, sig="0" * 64), "firma invalida"),
    (lambda m: dict(m, body=m["body"].replace("ping", "stop")), "firma invalida"),
    (lambda m: {"id": "c1", "cmd": "stop"}, "comando sin firma"),
])
def test_comando_alterado_o_sin_firma_se_rechaza(clave, cambio, motivo):
    svc, app = _servicio()
    _llega(svc, cambio(firmar(clave, "c1", cfg.DEVICE_ID, "ping", {}, "panel")))
    assert app.lanzados == [] and svc.rechazados == 1
    assert app.eventos[0][0] == "cmd_rechazado" and app.eventos[0][1]["motivo"] == motivo


def test_comando_para_otro_nodo_o_con_otra_clave(clave):
    svc, app = _servicio()
    _llega(svc, firmar(clave, "c1", "ev99", "stop", {}, "panel"))
    _llega(svc, firmar("otra-clave", "c2", cfg.DEVICE_ID, "stop", {}, "panel"))
    assert app.lanzados == []
    assert [e[1]["motivo"] for e in app.eventos] == ["comando para otro nodo", "firma invalida"]
    # Se contesta con un ACK de rechazo para que el panel no espere el timeout.
    assert [p[1]["ok"] for p in app.publicados] == [False, False]


def test_comando_vencido_o_del_futuro(clave):
    ahora = int(time.time() * 1000)
    svc, app = _servicio(ahora)
    limite = cfg.CMD_MAX_AGE_S * 1000
    _llega(svc, firmar(clave, "c1", cfg.DEVICE_ID, "stop", {}, "panel", ts_ms=ahora - limite - 1))
    _llega(svc, firmar(clave, "c2", cfg.DEVICE_ID, "stop", {}, "panel", ts_ms=ahora + limite + 1))
    _llega(svc, firmar(clave, "c3", cfg.DEVICE_ID, "stop", {}, "panel", ts_ms=ahora - limite + 1000))
    assert [e[1]["motivo"] for e in app.eventos] == ["comando vencido", "comando vencido"]
    assert len(app.lanzados) == 1


def test_sin_hora_no_se_juzga_la_edad(clave):
    # Con el reloj sin sincronizar la Pico no puede saber la edad: acepta,
    # pero el id repetido sigue protegiendo.
    svc, app = _servicio(ahora_ms=0, synced=False)
    _llega(svc, firmar(clave, "c1", cfg.DEVICE_ID, "ping", {}, "panel"))
    assert len(app.lanzados) == 1


def test_comando_repetido_no_se_ejecuta_dos_veces(clave):
    svc, app = _servicio()
    msg = firmar(clave, "c1", cfg.DEVICE_ID, "stop", {}, "panel")
    svc.execute = lambda cmd, args: (True, "ok")
    asyncio.run(svc.handle(json.loads(msg["body"])))  # se ejecuta y anota el id
    app.lanzados.clear()
    app.publicados.clear()
    _llega(svc, msg)
    # El repetido no se ejecuta ni se contesta (el original ya tuvo su ACK).
    assert app.lanzados == [] and app.publicados == [] and svc.rechazados == 1


def test_sin_clave_en_la_pico_no_obedece_a_nadie(monkeypatch):
    monkeypatch.setattr(cfg, "CMD_KEY", "")
    svc, app = _servicio()
    _llega(svc, firmar(CLAVE, "c1", cfg.DEVICE_ID, "stop", {}, "panel"))
    assert app.lanzados == [] and app.eventos[0][1]["motivo"] == "nodo sin CMD_KEY"


def test_backend_sin_clave_no_manda_comandos(tmp_path):
    from backend.commands import CommandService
    from backend.storage import Storage

    st = Storage(tmp_path / "c.db")
    try:
        cfg_b = types.SimpleNamespace(device_id="ev01", ack_timeout_s=0.1, cmd_key="",
                                      topic=lambda c, d=None: "x/%s" % c)
        puente = types.SimpleNamespace(publicar=lambda *a, **k: pytest.fail("no debia publicar"))
        res = asyncio.run(CommandService(cfg_b, st, puente).enviar("stop"))
        assert res["estado"] == "INVALIDO" and "CMD_KEY" in res["error"]
    finally:
        st.cerrar()


def test_tls_de_la_pico_exige_ca_y_valida():
    # Sin CA no se intenta ni abrir el socket.
    cli = mq.MqttClient("broker.ejemplo", 8883, tls=True, ca=None)
    with pytest.raises(ConnectionError):
        asyncio.run(cli.conectar())
    # La configuracion por defecto usa TLS en 8883 con la CA de Amazon.
    import binascii

    der = binascii.a2b_base64(cfg.MQTT_CA)
    assert cfg.MQTT_TLS and cfg.MQTT_PORT == 8883
    assert hashlib.sha256(der).hexdigest() == (
        "8ecde6884f3d87b1125ba31ac3fcb13d7016de7f57cc904fe1cb97c6ae98196e")
