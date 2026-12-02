# ---------------------------------------------------------------------------
# Pruebas del protocolo MQTT del firmware y del backend
# ---------------------------------------------------------------------------
#
# QUE SE PRUEBA
# -------------
# 1. Codificacion/decodificacion MQTT: longitud variable, CONNECT con Last
#    Will y PUBLISH QoS 1. Son funciones puras: no abren red.
# 2. SQLite: lecturas idempotentes, eventos de fin de sesion, estadisticas.
# 3. Nube: campos de ThingSpeak y parseo de comandos de TalkBack.
# 4. Comandos: envio, ACK, comando invalido y timeout.
#
# COMO SE EJECUTA
# ---------------
#     .venv\Scripts\python -m pytest tests\test_mqtt_y_backend.py -v
#
# No necesita broker ni Pico. SQLite usa una base temporal por prueba.
# Las pruebas async usan asyncio.run dentro del test; no hay pytest-asyncio.

import asyncio
import json
import time
import types

import pytest

import mqtt_client as mq
from backend.cloud import construir_campos
from backend.commands import CommandService, parsear_texto
from backend.storage import Storage


# ------------------------------------------------------------------ MQTT
def test_longitud_restante_variable():
    # MQTT codifica la longitud del paquete en 1..4 bytes.
    # 0 -> 0x00; 127 -> 0x7f; 128 -> 0x80 0x01; 16383 -> 0xff 0x7f.
    assert mq.longitud_restante(0) == b"\x00"
    assert mq.longitud_restante(127) == b"\x7f"
    assert mq.longitud_restante(128) == b"\x80\x01"
    assert mq.longitud_restante(16383) == b"\xff\x7f"


def test_connect_con_last_will():
    # El paquete CONNECT debe incluir protocolo MQTT, topico y mensaje del
    # Last Will. Los flags de will (bit 2) y retain (bit 5) deben estar en 1.
    p = mq.encode_connect("ev01", 30, "t/status", "offline")
    assert p[0] == 0x10
    assert b"MQTT" in p and b"t/status" in p and b"offline" in p
    flags = p[p.index(b"MQTT") + 5]
    assert flags & 0x04 and flags & 0x20


def test_publish_qos1_y_parseo():
    # PUBLISH QoS 1 lleva packet_id. Se codifica y se vuelve a parsear para
    # comprobar que topico, payload, QoS, retain e id coinciden.
    p = mq.encode_publish("a/b", b"hola", qos=1, packet_id=7)
    tipo, flags = p[0] >> 4, p[0] & 0x0F
    cuerpo = p[2:]
    assert tipo == mq.PUBLISH
    assert mq.parse_publish(flags, cuerpo) == ("a/b", b"hola", 1, False, 7)


# --------------------------------------------------------------- backend
def _tele(seq, **kw):
    # Telemetria minima valida para Storage. `seq` evita duplicados;
    # **kw permite cambiar ts/estado en cada prueba.
    t = {"device": "ev01", "seq": seq, "ts": 1_800_000_000 + seq,
         "iso": "x", "synced": True, "pv_kw": 4.0, "load_kw": 2.0,
         "charge_kw": 7.4, "grid_kw": 5.4, "temp_c": 30,
         "state": "CHARGING", "session": 1, "session_kwh": 0.5,
         "state_code": 2, "grid_limit_kw": 9.0, "fw": "1.0.0"}
    t.update(kw)
    return t


@pytest.fixture
def st(tmp_path):
    # Base SQLite aislada por prueba. tmp_path la borra al terminar.
    s = Storage(tmp_path / "t.db")
    yield s
    s.cerrar()


def test_lecturas_idempotentes_ante_reenvio(st):
    # El nodo puede reenviar la misma lectura al reconectar. La clave
    # (device, seq, ts) hace que el segundo INSERT se ignore.
    assert st.guardar_lectura(_tele(1)) is True
    assert st.guardar_lectura(_tele(1)) is False
    assert st.guardar_lectura(_tele(2)) is True
    assert len(st.ultimas_lecturas()) == 2


def test_evento_fin_de_sesion_crea_registro(st):
    # Un evento session_end debe crear/actualizar la tabla sesiones con
    # energia, duracion, costo y motivo.
    ev = {"device": "ev01", "seq": 9, "ts": 1_800_000_100, "iso": "x",
          "type": "session_end", "level": "info",
          "data": {"session": 1, "kwh": 2.5, "duration_s": 1200,
                   "cost": 0.45, "motivo": "usuario"}}
    assert st.guardar_evento(ev)
    s = st.sesiones()
    assert s[0]["energia_kwh"] == 2.5 and s[0]["motivo"] == "usuario"


def test_estadisticas(st):
    # Cinco lecturas de la ultima hora: muestras=5 y el estado dominante
    # (state_code=2) es CHARGING.
    now = time.time()
    for i in range(5):
        st.guardar_lectura(_tele(i, ts=now - i))
    e = st.estadisticas(1)
    assert e["muestras"] == 5 and e["por_estado"][0]["estado"] == "CHARGING"


def test_campos_thingspeak():
    # El mapeo a los 8 fields de ThingSpeak: field1=pv, field3=EV,
    # field7=state_code.
    c = construir_campos(_tele(1))
    assert c["field1"] == 4.0 and c["field3"] == 7.4 and c["field7"] == 2


def test_parseo_texto_talkback():
    # TalkBack manda texto: "start" o "cmd:arg". Debe convertirse en
    # (cmd, args) con tipos correctos (mute:off -> on=False).
    assert parsear_texto("start") == ("start", {})
    assert parsear_texto("set_mode:eco") == ("set_mode", {"mode": "eco"})
    assert parsear_texto("demand_response:2.5") == ("demand_response", {"limit_kw": "2.5"})
    assert parsear_texto("mute:off") == ("mute", {"on": False})


class _BridgeFalso:
    # Sustituto del MqttBridge: guarda los mensajes publicados sin abrir red.
    def __init__(self):
        self.enviados = []

    def publicar(self, topico, datos, qos=1):
        self.enviados.append((topico, datos))
        return True


def _svc(st, timeout=1.0):
    # CommandService con un config minimo y el bridge falso.
    cfg = types.SimpleNamespace(
        device_id="ev01", ack_timeout_s=timeout, cmd_key="clave-de-prueba",
        topic=lambda c, d=None: "ds8/evcharge/%s/%s" % (d or "ev01", c))
    return CommandService(cfg, st, _BridgeFalso())


def test_comando_con_ack(st):
    # Flujo feliz:
    # 1. enviar() publica en .../cmd y espera el ACK.
    # 2. El test simula el ACK con el id recibido.
    # 3. El comando queda OK y se guarda en SQLite.
    async def run():
        svc = _svc(st)
        tarea = asyncio.create_task(svc.enviar("set_mode", {"mode": "eco"}, "cli"))
        await asyncio.sleep(0.05)
        topico, firmado = svc.bridge.enviados[0]
        # El comando viaja firmado: el contenido real va dentro de "body".
        msg = json.loads(firmado["body"])
        assert topico.endswith("/cmd") and msg["args"] == {"mode": "eco"} and firmado["sig"]
        svc.recibir_ack({"id": msg["id"], "ok": True, "result": {"mode": "eco"}})
        return await tarea

    res = asyncio.run(run())
    assert res["estado"] == "OK" and st.comandos()[0]["estado"] == "OK"


def test_comando_invalido_y_timeout(st):
    # Dos comandos invalidos no se publican y quedan INVALIDO.
    # ping se publica, pero nadie responde: debe quedar TIMEOUT.
    async def run():
        svc = _svc(st, timeout=0.2)
        a = await svc.enviar("formatear", {})
        b = await svc.enviar("set_limit", {"kw": 500})
        c = await svc.enviar("ping", {})
        return a, b, c

    a, b, c = asyncio.run(run())
    assert a["estado"] == "INVALIDO" and b["estado"] == "INVALIDO"
    assert c["estado"] == "TIMEOUT" and st.comandos()[0]["estado"] == "TIMEOUT"
