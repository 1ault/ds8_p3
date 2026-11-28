"""Pruebas del codificador MQTT del firmware y del backend (SQLite, comandos)."""
import asyncio
import time
import types

import pytest

import mqtt_client as mq
from backend.cloud import construir_campos
from backend.commands import CommandService, parsear_texto
from backend.storage import Storage


# ------------------------------------------------------------------ MQTT
def test_longitud_restante_variable():
    assert mq.longitud_restante(0) == b"\x00"
    assert mq.longitud_restante(127) == b"\x7f"
    assert mq.longitud_restante(128) == b"\x80\x01"
    assert mq.longitud_restante(16383) == b"\xff\x7f"


def test_connect_con_last_will():
    p = mq.encode_connect("ev01", 30, "t/status", "offline")
    assert p[0] == 0x10
    assert b"MQTT" in p and b"t/status" in p and b"offline" in p
    flags = p[p.index(b"MQTT") + 5]
    assert flags & 0x04 and flags & 0x20          # will + retain


def test_publish_qos1_y_parseo():
    p = mq.encode_publish("a/b", b"hola", qos=1, packet_id=7)
    tipo, flags = p[0] >> 4, p[0] & 0x0F
    cuerpo = p[2:]
    assert tipo == mq.PUBLISH
    assert mq.parse_publish(flags, cuerpo) == ("a/b", b"hola", 1, False, 7)


# --------------------------------------------------------------- backend
def _tele(seq, **kw):
    t = {"device": "ev01", "seq": seq, "ts": 1_800_000_000 + seq, "iso": "x", "synced": True,
         "pv_kw": 4.0, "load_kw": 2.0, "charge_kw": 7.4, "grid_kw": 5.4, "temp_c": 30,
         "state": "CHARGING", "session": 1, "session_kwh": 0.5, "state_code": 2,
         "grid_limit_kw": 9.0, "fw": "1.0.0"}
    t.update(kw)
    return t


@pytest.fixture
def st(tmp_path):
    s = Storage(tmp_path / "t.db")
    yield s
    s.cerrar()


def test_lecturas_idempotentes_ante_reenvio(st):
    assert st.guardar_lectura(_tele(1)) is True
    assert st.guardar_lectura(_tele(1)) is False      # mismo mensaje reenviado
    assert st.guardar_lectura(_tele(2)) is True
    assert len(st.ultimas_lecturas()) == 2


def test_evento_fin_de_sesion_crea_registro(st):
    ev = {"device": "ev01", "seq": 9, "ts": 1_800_000_100, "iso": "x", "type": "session_end",
          "level": "info", "data": {"session": 1, "kwh": 2.5, "duration_s": 1200, "cost": 0.45,
                                    "motivo": "usuario"}}
    assert st.guardar_evento(ev)
    s = st.sesiones()
    assert s[0]["energia_kwh"] == 2.5 and s[0]["motivo"] == "usuario"


def test_estadisticas(st):
    now = time.time()
    for i in range(5):
        st.guardar_lectura(_tele(i, ts=now - i))
    e = st.estadisticas(1)
    assert e["muestras"] == 5 and e["por_estado"][0]["estado"] == "CHARGING"


def test_campos_thingspeak():
    c = construir_campos(_tele(1))
    assert c["field1"] == 4.0 and c["field3"] == 7.4 and c["field7"] == 2


def test_parseo_texto_talkback():
    assert parsear_texto("start") == ("start", {})
    assert parsear_texto("set_mode:eco") == ("set_mode", {"mode": "eco"})
    assert parsear_texto("demand_response:2.5") == ("demand_response", {"limit_kw": "2.5"})
    assert parsear_texto("mute:off") == ("mute", {"on": False})


class _BridgeFalso:
    def __init__(self):
        self.enviados = []

    def publicar(self, topico, datos, qos=1):
        self.enviados.append((topico, datos))
        return True


def _svc(st, timeout=1.0):
    cfg = types.SimpleNamespace(device_id="ev01", ack_timeout_s=timeout,
                                topic=lambda c, d=None: "ds8/evcharge/%s/%s" % (d or "ev01", c))
    return CommandService(cfg, st, _BridgeFalso())


def test_comando_con_ack(st):
    async def run():
        svc = _svc(st)
        tarea = asyncio.create_task(svc.enviar("set_mode", {"mode": "eco"}, "cli"))
        await asyncio.sleep(0.05)
        topico, msg = svc.bridge.enviados[0]
        assert topico.endswith("/cmd") and msg["args"] == {"mode": "eco"}
        svc.recibir_ack({"id": msg["id"], "ok": True, "result": {"mode": "eco"}})
        return await tarea
    res = asyncio.run(run())
    assert res["estado"] == "OK" and st.comandos()[0]["estado"] == "OK"


def test_comando_invalido_y_timeout(st):
    async def run():
        svc = _svc(st, timeout=0.2)
        a = await svc.enviar("formatear", {})
        b = await svc.enviar("set_limit", {"kw": 500})
        c = await svc.enviar("ping", {})
        return a, b, c
    a, b, c = asyncio.run(run())
    assert a["estado"] == "INVALIDO" and b["estado"] == "INVALIDO"
    assert c["estado"] == "TIMEOUT" and st.comandos()[0]["estado"] == "TIMEOUT"
