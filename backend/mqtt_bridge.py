# Puente MQTT (paho-mqtt) -> asyncio.
#
# paho corre su propio hilo de red; cada mensaje recibido se pasa al bucle de
# asyncio con `call_soon_threadsafe`, de modo que toda la logica (SQLite,
# nube, SSE) ocurre en un solo hilo, sin bloqueos.
#
# Modo hibrido (ver docs/arquitectura.md): el backend se conecta a DOS
# brokers a la vez y los dos dejan sus mensajes en la misma cola.
#   * "local": el broker que trae el propio backend (broker_local.py). La
#     Pico se conecta aqui primero, asi todo funciona aunque no haya internet.
#   * "nube":  HiveMQ. La Pico lo usa si el local no responde, y el backend
#     le copia lo que llega por el local, para que la nube tambien lo vea.
# La copia vuelve por la suscripcion del puente de la nube; ese "eco" se
# descarta comparando el contenido con lo que se acaba de copiar.

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict

import paho.mqtt.client as mqtt

log = logging.getLogger("mqtt")

# Canales que publica la Pico: son los unicos que se copian a la nube. Los
# que publica el backend (cmd, idtags) ya van a los dos brokers directamente.
CANALES_NODO = ("telemetry", "events", "status", "ack", "history")


class Vistos:
    # Huellas (topico + contenido) de lo copiado a la nube en el ultimo
    # minuto. La usan los dos hilos de paho, por eso lleva un candado.

    def __init__(self, vida_s: float = 60.0):
        self.vida_s = vida_s
        self.huellas: OrderedDict[str, float] = OrderedDict()
        self.candado = threading.Lock()

    @staticmethod
    def huella(topico: str, payload: bytes) -> str:
        return hashlib.sha256(topico.encode() + b"\0" + payload).hexdigest()

    def anotar(self, topico: str, payload: bytes):
        with self.candado:
            self._limpiar()
            self.huellas[self.huella(topico, payload)] = time.monotonic()

    def es_eco(self, topico: str, payload: bytes) -> bool:
        # Cada copia se descarta UNA vez: si el mismo mensaje llega de nuevo
        # (por ejemplo un retenido al reconectar), ya no cuenta como eco.
        with self.candado:
            self._limpiar()
            return self.huellas.pop(self.huella(topico, payload), None) is not None

    def _limpiar(self):
        limite = time.monotonic() - self.vida_s
        while self.huellas and next(iter(self.huellas.values())) < limite:
            self.huellas.popitem(last=False)


class MqttBridge:
    # Sin argumentos extra se conecta al broker de .env (MQTT_HOST...), que
    # es como lo usa la CLI. El modo hibrido pasa host, puerto y TLS propios.

    def __init__(self, cfg, loop: asyncio.AbstractEventLoop, *, nombre="nube", host=None,
                 port=None, tls=None, ca_cert=None, usuario=None, clave=None,
                 cola: asyncio.Queue | None = None, rol="backend", persistente=True):
        self.cfg = cfg
        self.loop = loop
        self.nombre = nombre
        self.host = host or cfg.mqtt_host
        self.port = port or cfg.mqtt_port
        self.cola: asyncio.Queue = cola if cola is not None else asyncio.Queue()
        self.conectado = False
        self.recibidos = 0
        # A donde copiar lo que publica la Pico (el puente de la nube) y la
        # lista compartida de copias para reconocer el eco.
        self.espejo: MqttBridge | None = None
        self.vistos: Vistos | None = None
        self.copiados = 0
        # Sesion PERSISTENTE (clean_session=False) con un client_id fijo: si
        # el backend se apaga, el broker le guarda los mensajes QoS 1 del nodo
        # (eventos, fin de sesion, ACK) y se los entrega al volver. Asi un
        # cobro hecho por la Pico no se pierde aunque la PC estuviera apagada.
        # El id sale del dispositivo y de un resumen de CMD_KEY, para que dos
        # copias del proyecto en el broker publico no se pisen la sesion.
        sufijo = hashlib.sha256((cfg.cmd_key or cfg.topic_prefix).encode()).hexdigest()[:8]
        self.cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                   client_id="ds8-%s-%s-%s" % (rol, cfg.device_id, sufijo),
                                   clean_session=not persistente)
        if cfg.mqtt_tls if tls is None else tls:
            ca = cfg.mqtt_ca_cert if ca_cert is None else ca_cert
            if ca:
                self.cliente.tls_set(ca_certs=ca)
            else:
                self.cliente.tls_set()
        usuario = cfg.mqtt_user if usuario is None else usuario
        if usuario:
            self.cliente.username_pw_set(usuario, cfg.mqtt_password if clave is None else clave)
        self.cliente.on_connect = self._on_connect
        self.cliente.on_disconnect = self._on_disconnect
        self.cliente.on_message = self._on_message
        self.cliente.reconnect_delay_set(1, 30)

    def iniciar(self):
        self.cliente.connect_async(self.host, self.port, keepalive=30)
        self.cliente.loop_start()

    def detener(self):
        self.cliente.loop_stop()
        self.cliente.disconnect()

    def estado(self) -> dict:
        return {"nombre": self.nombre, "host": self.host, "puerto": self.port,
                "conectado": self.conectado, "recibidos": self.recibidos,
                "copiados": self.copiados}

    # -- callbacks del hilo de paho ------------------------------------------
    def _on_connect(self, cliente, _u, _f, rc, _p=None):
        self.conectado = rc == 0
        filtro = "%s/+/#" % self.cfg.topic_prefix
        cliente.subscribe(filtro, qos=1)
        log.info("[%s] conectado a %s:%s, suscrito a %s", self.nombre, self.host, self.port, filtro)

    def _on_disconnect(self, *_a):
        self.conectado = False
        log.warning("[%s] desconectado del broker; paho reintenta solo", self.nombre)

    def _on_message(self, _c, _u, msg):
        partes = msg.topic.split("/")
        if len(partes) < 2:
            return
        canal, dev = partes[-1], partes[-2]
        if self.vistos and self.vistos.es_eco(msg.topic, msg.payload):
            return
        try:
            datos = json.loads(msg.payload.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return
        self.recibidos += 1
        self._copiar(msg, canal)
        self.loop.call_soon_threadsafe(self.cola.put_nowait, (dev, canal, datos, msg.retain))

    def _copiar(self, msg, canal):
        # Lo que la Pico mando al broker local se repite en la nube, tal cual
        # (mismo topico, QoS y retencion). Los retenidos viejos que el broker
        # entrega al reconectar no se copian: ya se copiaron cuando llegaron.
        espejo = self.espejo
        if espejo is None or canal not in CANALES_NODO or not espejo.conectado:
            return
        if msg.retain and canal != "status":
            return
        if espejo.vistos:
            espejo.vistos.anotar(msg.topic, msg.payload)
        info = espejo.cliente.publish(msg.topic, msg.payload, qos=min(msg.qos, 1),
                                      retain=msg.retain)
        if info.rc == mqtt.MQTT_ERR_SUCCESS:
            self.copiados += 1

    # -- publicacion ---------------------------------------------------------
    def publicar(self, topico: str, datos: dict, qos: int = 1, retain: bool = False) -> bool:
        info = self.cliente.publish(topico, json.dumps(datos), qos=qos, retain=retain)
        return info.rc == mqtt.MQTT_ERR_SUCCESS


class Puentes:
    # Junta varios MqttBridge para que el resto del backend los use como uno
    # solo: una cola, `conectado` si alguno lo esta y `publicar` en todos
    # (asi un comando le llega a la Pico este en el broker que este).

    def __init__(self, puentes: list[MqttBridge]):
        self.puentes = puentes
        self.cola = puentes[0].cola

    @property
    def conectado(self) -> bool:
        return any(p.conectado for p in self.puentes)

    @property
    def recibidos(self) -> int:
        return sum(p.recibidos for p in self.puentes)

    def iniciar(self):
        for p in self.puentes:
            p.iniciar()

    def detener(self):
        for p in self.puentes:
            p.detener()

    def publicar(self, topico: str, datos: dict, qos: int = 1, retain: bool = False) -> bool:
        # paho guarda en su cola lo que se publica sin conexion y lo manda al
        # reconectar; aun asi, solo cuenta como enviado si algun broker esta.
        enviado = False
        for p in self.puentes:
            if p.publicar(topico, datos, qos=qos, retain=retain) and p.conectado:
                enviado = True
        return enviado

    def estado(self) -> list[dict]:
        return [p.estado() for p in self.puentes]


def crear_puentes(cfg, loop, ca_local: str = "", rol="backend", persistente=True) -> Puentes:
    # Con LOCAL_BROKER=1: puente al broker local + puente a la nube, y el
    # local copia en la nube lo que publica la Pico. Si no, solo la nube.
    if not cfg.local_broker:
        return Puentes([MqttBridge(cfg, loop, rol=rol, persistente=persistente)])
    cola: asyncio.Queue = asyncio.Queue()
    local = MqttBridge(cfg, loop, nombre="local", host="127.0.0.1", port=cfg.local_broker_port,
                       tls=bool(ca_local), ca_cert=ca_local, usuario=cfg.local_broker_user,
                       clave=cfg.local_broker_password, cola=cola, rol=rol,
                       persistente=persistente)
    nube = MqttBridge(cfg, loop, cola=cola, rol=rol, persistente=persistente)
    if rol == "backend":
        nube.vistos = Vistos()
        local.espejo = nube
    return Puentes([local, nube])
