# Puente MQTT (paho-mqtt) -> asyncio.
#
# paho corre su propio hilo de red; cada mensaje recibido se pasa al bucle de
# asyncio con `call_soon_threadsafe`, de modo que toda la logica (SQLite,
# nube, SSE) ocurre en un solo hilo, sin bloqueos.

from __future__ import annotations

import asyncio
import json
import logging
import time

import paho.mqtt.client as mqtt

log = logging.getLogger("mqtt")


class MqttBridge:
    def __init__(self, cfg, loop: asyncio.AbstractEventLoop):
        self.cfg = cfg
        self.loop = loop
        self.cola: asyncio.Queue = asyncio.Queue()
        self.conectado = False
        self.recibidos = 0
        self.cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                   client_id="ds8-evcharge-backend-%d" % int(time.time()))
        if cfg.mqtt_tls:
            if cfg.mqtt_ca_cert:
                self.cliente.tls_set(ca_certs=cfg.mqtt_ca_cert)
            else:
                self.cliente.tls_set()
        if cfg.mqtt_user:
            self.cliente.username_pw_set(cfg.mqtt_user, cfg.mqtt_password)
        self.cliente.on_connect = self._on_connect
        self.cliente.on_disconnect = self._on_disconnect
        self.cliente.on_message = self._on_message
        self.cliente.reconnect_delay_set(1, 30)

    def iniciar(self):
        self.cliente.connect_async(self.cfg.mqtt_host, self.cfg.mqtt_port, keepalive=30)
        self.cliente.loop_start()

    def detener(self):
        self.cliente.loop_stop()
        self.cliente.disconnect()

    # -- callbacks del hilo de paho ------------------------------------------
    def _on_connect(self, cliente, _u, _f, rc, _p=None):
        self.conectado = rc == 0
        filtro = "%s/+/#" % self.cfg.topic_prefix
        cliente.subscribe(filtro, qos=1)
        log.info("conectado a %s:%s, suscrito a %s", self.cfg.mqtt_host, self.cfg.mqtt_port, filtro)

    def _on_disconnect(self, *_a):
        self.conectado = False
        log.warning("desconectado del broker; paho reintenta solo")

    def _on_message(self, _c, _u, msg):
        partes = msg.topic.split("/")
        if len(partes) < 2:
            return
        canal, dev = partes[-1], partes[-2]
        try:
            datos = json.loads(msg.payload.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return
        self.recibidos += 1
        self.loop.call_soon_threadsafe(self.cola.put_nowait, (dev, canal, datos, msg.retain))

    # -- publicacion ---------------------------------------------------------
    def publicar(self, topico: str, datos: dict, qos: int = 1) -> bool:
        info = self.cliente.publish(topico, json.dumps(datos), qos=qos)
        return info.rc == mqtt.MQTT_ERR_SUCCESS
