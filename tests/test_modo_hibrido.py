# Pruebas del modo hibrido: broker local + HiveMQ.
#
# Se usa el cliente MQTT REAL del firmware (mqtt_client.py corre igual en
# CPython) contra el broker local del backend, con TLS y certificados creados
# en una carpeta temporal. Asi se prueba lo mismo que hace la Pico en Wokwi.
# Las pruebas con TLS se saltan si no hay openssl en la maquina.

import asyncio
import binascii
import json
import types

import pytest

import mqtt_client as mq
import network_runner
from backend import certificados
from backend.broker_local import BrokerLocal, coincide
from backend.mqtt_bridge import Vistos

hay_openssl = pytest.mark.skipif(certificados.buscar_openssl() is None,
                                 reason="falta openssl")


@pytest.fixture(scope="module")
def certs(tmp_path_factory):
    # Un juego de certificados para todo el archivo (generarlos tarda ~1 s).
    if certificados.buscar_openssl() is None:
        pytest.skip("falta openssl")
    carpeta = tmp_path_factory.mktemp("certs")
    certificados.generar(carpeta)
    return carpeta


def _cliente(port, carpeta, client_id, recibidos=None):
    # Cliente del firmware apuntando al broker local, con la CA propia.
    ca = binascii.a2b_base64(certificados.ca_base64(carpeta))
    cli = mq.MqttClient("localhost", port, client_id=client_id, tls=True, ca=ca)
    # Lo que llegue se guarda en la lista para revisarlo despues.
    if recibidos is not None:
        cli.on_message = lambda t, p, q, r: recibidos.append((t, json.loads(p), r))
    return cli


def test_comodines_de_mqtt():
    assert coincide("ds8/evcharge/+/#", "ds8/evcharge/ev01/telemetry")
    assert coincide("ds8/evcharge/ev01/cmd", "ds8/evcharge/ev01/cmd")
    assert coincide("ds8/#", "ds8")
    assert not coincide("ds8/evcharge/+/cmd", "ds8/evcharge/ev01/status")
    assert not coincide("ds8/evcharge/+", "ds8/evcharge/ev01/status")


@hay_openssl
def test_certificado_para_wokwi_y_desde_2020(certs):
    # El certificado del broker tiene que valer para host.wokwi.internal (el
    # nombre que usa la Pico) y desde 2020 (la Pico arranca creyendo que es
    # 2021, antes de poner la hora).
    import ssl

    info = ssl._ssl._test_decode_cert(str(certs / "broker.crt"))
    nombres = [v for _t, v in info["subjectAltName"]]
    assert "host.wokwi.internal" in nombres and "localhost" in nombres
    assert info["notBefore"].endswith("2020 GMT") and "2045" in info["notAfter"]


@hay_openssl
def test_pico_por_tls_al_broker_local(certs):
    # La "Pico" publica telemetria; el "backend" (suscrito con comodin) la
    # recibe. Ademas un retenido llega a quien se suscribe despues.
    async def run():
        broker = BrokerLocal("127.0.0.1", 0, certificados.contexto_servidor(certs))
        await broker.iniciar()
        recibidos = []
        backend = _cliente(broker.port, certs, "backend", recibidos)
        await backend.conectar()
        await backend.suscribir([("ds8/evcharge/+/#", 1)])
        pico = _cliente(broker.port, certs, "pico")
        await pico.conectar("ds8/evcharge/ev01/status", json.dumps({"online": False}))
        await pico.publicar("ds8/evcharge/ev01/telemetry", json.dumps({"seq": 7}), 1)
        await pico.publicar("ds8/evcharge/ev01/status", json.dumps({"online": True}), 1, True)
        await asyncio.sleep(0.2)
        tarde = []
        panel = _cliente(broker.port, certs, "panel", tarde)
        await panel.conectar()
        await panel.suscribir([("ds8/evcharge/ev01/status", 1)])
        await asyncio.sleep(0.2)
        for c in (backend, pico, panel):
            await c.cerrar()
        await broker.detener()
        return recibidos, tarde

    recibidos, tarde = asyncio.run(run())
    assert ("ds8/evcharge/ev01/telemetry", {"seq": 7}, False) in recibidos
    # Lo primero que recibe el panel es el retenido. (Despues puede llegar el
    # testamento, porque cerrar() de la Pico corta sin DISCONNECT.)
    assert tarde[0] == ("ds8/evcharge/ev01/status", {"online": True}, True)


@hay_openssl
def test_testamento_si_la_pico_desaparece(certs):
    # Si la conexion de la Pico se corta sin DISCONNECT, el broker publica su
    # Last Will ("online": false).
    async def run():
        broker = BrokerLocal("127.0.0.1", 0, certificados.contexto_servidor(certs))
        await broker.iniciar()
        recibidos = []
        backend = _cliente(broker.port, certs, "backend", recibidos)
        await backend.conectar()
        await backend.suscribir([("ds8/evcharge/+/status", 1)])
        pico = _cliente(broker.port, certs, "pico")
        await pico.conectar("ds8/evcharge/ev01/status", json.dumps({"online": False}))
        pico._escritor.transport.abort()          # corte brusco, como un apagon
        await asyncio.sleep(0.3)
        await backend.cerrar()
        await broker.detener()
        return recibidos

    assert ("ds8/evcharge/ev01/status", {"online": False}, False) in asyncio.run(run())


@hay_openssl
def test_broker_con_otro_certificado_se_rechaza(certs, tmp_path):
    # Un broker con certificados de OTRA CA (un impostor) no pasa el saludo
    # TLS: la Pico solo confia en la CA propia que lleva en secretos.py.
    certificados.generar(tmp_path)

    async def run():
        impostor = BrokerLocal("127.0.0.1", 0, certificados.contexto_servidor(tmp_path))
        await impostor.iniciar()
        pico = _cliente(impostor.port, certs, "pico")
        try:
            with pytest.raises(Exception):
                await pico.conectar()
        finally:
            await impostor.detener()

    asyncio.run(run())


def test_eco_de_la_nube_se_descarta_una_vez():
    # Lo que el backend copio a HiveMQ vuelve por su suscripcion: esa vuelta
    # se descarta, pero solo una vez (un mensaje igual despues si cuenta).
    v = Vistos()
    v.anotar("ds8/evcharge/ev01/telemetry", b'{"seq": 1}')
    assert v.es_eco("ds8/evcharge/ev01/telemetry", b'{"seq": 1}')
    assert not v.es_eco("ds8/evcharge/ev01/telemetry", b'{"seq": 1}')
    assert not v.es_eco("ds8/evcharge/ev01/telemetry", b'{"seq": 2}')


def test_pico_usa_hivemq_si_el_local_no_contesta(monkeypatch):
    # Backend apagado: el broker local falla y la Pico pasa a HiveMQ. Con el
    # backend prendido se queda en el local, sin probar la nube.
    probados = []

    async def conectar_falso(cliente, *_a, intentos=None, **_k):
        probados.append((cliente.host, intentos))
        return cliente.host != "host.wokwi.internal" or local_vivo

    monkeypatch.setattr(network_runner, "conectar_con_reintentos", conectar_falso)
    mqtt = types.SimpleNamespace(host="", port=0, tls=True, ca=None)
    app = types.SimpleNamespace(mqtt=mqtt, broker="", brokers=[
        ("local", "host.wokwi.internal", 8884, True, b"ca-local", 2),
        ("nube", "broker.hivemq.com", 8883, True, b"ca-amazon", 5)])
    runner = network_runner.NetworkRunner.__new__(network_runner.NetworkRunner)
    runner.app = app

    local_vivo = False
    assert asyncio.run(runner.conectar_broker())
    assert app.broker == "nube" and mqtt.ca == b"ca-amazon" and mqtt.port == 8883
    assert probados == [("host.wokwi.internal", 2), ("broker.hivemq.com", 5)]

    probados.clear()
    local_vivo = True
    assert asyncio.run(runner.conectar_broker())
    assert app.broker == "local" and mqtt.ca == b"ca-local" and mqtt.port == 8884
    assert probados == [("host.wokwi.internal", 2)]
