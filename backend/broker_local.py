# Broker MQTT local, dentro del propio backend.
#
# Para que el sistema funcione sin internet, la Pico y el backend necesitan un
# punto de encuentro en la misma computadora. En vez de instalar Mosquitto,
# el backend trae este broker minimo de MQTT 3.1.1, escrito con asyncio y sin
# librerias externas. Arranca junto con `python -m backend.main`.
#
# Hace solo lo que el proyecto usa:
#   * CONNECT / CONNACK, con usuario y clave opcionales;
#   * PUBLISH con QoS 0 y 1 (PUBACK), y mensajes retenidos;
#   * SUBSCRIBE / UNSUBSCRIBE con los comodines `+` y `#`;
#   * el "testamento" (Last Will) si un cliente desaparece;
#   * PINGREQ / PINGRESP y el corte por keepalive vencido;
#   * sesion persistente (clean_session=False): si el backend se desconecta,
#     sus mensajes QoS 1 se guardan en memoria y se entregan al volver.
# No hace QoS 2 ni reintentos de QoS 1: la conexion es local y la Pico ya
# tiene su propia cola para lo que no pudo enviar.
#
# Va con TLS (certificado propio, ver backend/certificados.py) y escucha solo
# en 127.0.0.1: desde la red solo se llega a traves del gateway de Wokwi.

from __future__ import annotations

import asyncio
import logging
import ssl
import struct
from collections import deque
from dataclasses import dataclass, field

log = logging.getLogger("broker")

CONNECT, CONNACK, PUBLISH, PUBACK = 1, 2, 3, 4
SUBSCRIBE, SUBACK, UNSUBSCRIBE, UNSUBACK = 8, 9, 10, 11
PINGREQ, PINGRESP, DISCONNECT = 12, 13, 14

MAX_PAQUETE = 256 * 1024        # nada del proyecto se acerca a esto
MAX_ENCOLADOS = 1000            # mensajes guardados por sesion desconectada


def coincide(filtro: str, topico: str) -> bool:
    # Regla de comodines de MQTT: `+` es un nivel cualquiera y `#` (al final)
    # es "este nivel y todos los de abajo".
    f, t = filtro.split("/"), topico.split("/")
    for i, parte in enumerate(f):
        if parte == "#":
            return True
        if i >= len(t):
            return False
        if parte != "+" and parte != t[i]:
            return False
    return len(f) == len(t)


def _cadena(datos: bytes, i: int) -> tuple[str, int]:
    n = struct.unpack_from("!H", datos, i)[0]
    return datos[i + 2:i + 2 + n].decode("utf-8"), i + 2 + n


def _bytes(datos: bytes, i: int) -> tuple[bytes, int]:
    n = struct.unpack_from("!H", datos, i)[0]
    return datos[i + 2:i + 2 + n], i + 2 + n


def _largo(n: int) -> bytes:
    # "Remaining length" de MQTT: 7 bits por byte, el bit alto dice "sigue".
    out = bytearray()
    while True:
        b = n % 128
        n //= 128
        out.append(b | 0x80 if n else b)
        if not n:
            return bytes(out)


def _paquete(tipo: int, flags: int, cuerpo: bytes) -> bytes:
    return bytes([(tipo << 4) | flags]) + _largo(len(cuerpo)) + cuerpo


def _publish(topico: str, payload: bytes, qos: int, retain: bool, pid: int = 0) -> bytes:
    t = topico.encode("utf-8")
    cuerpo = struct.pack("!H", len(t)) + t
    if qos:
        cuerpo += struct.pack("!H", pid)
    return _paquete(PUBLISH, (qos << 1) | (1 if retain else 0), cuerpo + payload)


@dataclass
class Sesion:
    client_id: str
    persistente: bool
    subs: dict = field(default_factory=dict)          # filtro -> qos
    encolados: deque = field(default_factory=lambda: deque(maxlen=MAX_ENCOLADOS))
    escritor: asyncio.StreamWriter | None = None
    pid: int = 0

    def siguiente_pid(self) -> int:
        self.pid = self.pid % 65535 + 1
        return self.pid


class BrokerLocal:
    def __init__(self, host="127.0.0.1", port=8884, contexto_tls: ssl.SSLContext | None = None,
                 usuario: str = "", clave: str = ""):
        self.host, self.port = host, port
        self.tls = contexto_tls
        self.usuario, self.clave = usuario, clave
        self.sesiones: dict[str, Sesion] = {}
        self.retenidos: dict[str, tuple[bytes, int]] = {}
        self.servidor: asyncio.base_events.Server | None = None
        self.mensajes = 0

    # ------------------------------------------------------------- arranque
    async def iniciar(self):
        self.servidor = await asyncio.start_server(self._atender, self.host, self.port,
                                                   ssl=self.tls)
        self.port = self.servidor.sockets[0].getsockname()[1]
        log.info("broker local en %s:%d (%s)", self.host, self.port,
                 "TLS" if self.tls else "sin cifrar")

    async def detener(self):
        if self.servidor:
            self.servidor.close()
            for s in self.sesiones.values():
                if s.escritor:
                    s.escritor.close()
            await self.servidor.wait_closed()

    def estado(self) -> dict:
        conectados = [s.client_id for s in self.sesiones.values() if s.escritor]
        return {"host": self.host, "puerto": self.port, "tls": bool(self.tls),
                "clientes": conectados, "mensajes": self.mensajes}

    # ------------------------------------------------------------- lectura
    @staticmethod
    async def _leer(lector: asyncio.StreamReader) -> tuple[int, int, bytes]:
        cab = (await lector.readexactly(1))[0]
        n, mult = 0, 1
        for _ in range(4):
            b = (await lector.readexactly(1))[0]
            n += (b & 0x7F) * mult
            if not b & 0x80:
                break
            mult *= 128
        else:
            raise ValueError("largo invalido")
        if n > MAX_PAQUETE:
            raise ValueError("paquete demasiado grande")
        return cab >> 4, cab & 0x0F, await lector.readexactly(n)

    async def _atender(self, lector: asyncio.StreamReader, escritor: asyncio.StreamWriter):
        sesion = None
        will = None
        limpio = False
        try:
            # El primer paquete tiene que ser CONNECT, y pronto.
            tipo, _f, datos = await asyncio.wait_for(self._leer(lector), 10)
            if tipo != CONNECT:
                return
            sesion, will, keepalive = self._connect(datos, escritor)
            if sesion is None:
                return
            espera = keepalive * 1.5 if keepalive else None
            while True:
                tipo, flags, datos = await asyncio.wait_for(self._leer(lector), espera)
                if tipo == PUBLISH:
                    await self._publish_entrante(sesion, flags, datos)
                elif tipo == SUBSCRIBE:
                    self._subscribe(sesion, datos)
                elif tipo == UNSUBSCRIBE:
                    self._unsubscribe(sesion, datos)
                elif tipo == PINGREQ:
                    escritor.write(_paquete(PINGRESP, 0, b""))
                elif tipo == DISCONNECT:
                    limpio = True
                    return
                # PUBACK del cliente: no se lleva la cuenta (sin reintentos).
                await escritor.drain()
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionError,
                ssl.SSLError, ValueError, struct.error, UnicodeDecodeError, OSError):
            pass
        finally:
            # Solo se suelta la sesion si sigue siendo de esta conexion (un
            # cliente con el mismo id pudo haber entrado y desplazado a este).
            if sesion and sesion.escritor is escritor:
                sesion.escritor = None
                if not sesion.persistente and self.sesiones.get(sesion.client_id) is sesion:
                    self.sesiones.pop(sesion.client_id, None)
                if will and not limpio:
                    self._distribuir(*will)
            escritor.close()

    # ------------------------------------------------------------- paquetes
    def _connect(self, datos: bytes, escritor):
        nombre, i = _cadena(datos, 0)
        nivel, flags = datos[i], datos[i + 1]
        keepalive = struct.unpack_from("!H", datos, i + 2)[0]
        i += 4
        if nombre != "MQTT" or nivel != 4:
            escritor.write(_paquete(CONNACK, 0, b"\x00\x01"))   # version no soportada
            return None, None, 0
        client_id, i = _cadena(datos, i)
        will = None
        if flags & 0x04:
            w_topico, i = _cadena(datos, i)
            w_msg, i = _bytes(datos, i)
            will = (w_topico, w_msg, min((flags >> 3) & 0x03, 1), bool(flags & 0x20))
        usuario = clave = ""
        if flags & 0x80:
            usuario, i = _cadena(datos, i)
        if flags & 0x40:
            clave_b, i = _bytes(datos, i)
            clave = clave_b.decode("utf-8", "replace")
        if self.clave and (usuario != self.usuario or clave != self.clave):
            escritor.write(_paquete(CONNACK, 0, b"\x00\x05"))   # no autorizado
            return None, None, 0
        persistente = not flags & 0x02
        if not client_id:
            client_id = "anon-%d" % id(escritor)
            persistente = False
        previa = self.sesiones.get(client_id)
        # Un cliente con el mismo id desplaza al anterior (regla de MQTT).
        if previa and previa.escritor:
            previa.escritor.close()
        if previa and persistente and previa.persistente:
            sesion, presente = previa, 1
        else:
            sesion, presente = Sesion(client_id, persistente), 0
        sesion.persistente = persistente
        sesion.escritor = escritor
        self.sesiones[client_id] = sesion
        escritor.write(_paquete(CONNACK, 0, bytes([presente, 0])))
        # Lo que se guardo mientras estaba desconectado.
        while sesion.encolados:
            escritor.write(_publish(*sesion.encolados.popleft(), sesion.siguiente_pid()))
        return sesion, will, keepalive

    async def _publish_entrante(self, sesion, flags, datos):
        qos = (flags >> 1) & 0x03
        retain = bool(flags & 0x01)
        topico, i = _cadena(datos, 0)
        if qos == 2 or "+" in topico or "#" in topico:
            raise ValueError("publish no soportado")
        if qos:
            pid = struct.unpack_from("!H", datos, i)[0]
            i += 2
            sesion.escritor.write(_paquete(PUBACK, 0, struct.pack("!H", pid)))
        self._distribuir(topico, datos[i:], qos, retain)

    def _distribuir(self, topico: str, payload: bytes, qos: int, retain: bool):
        self.mensajes += 1
        if retain:
            # Un retenido vacio borra el que habia (regla de MQTT).
            if payload:
                self.retenidos[topico] = (payload, qos)
            else:
                self.retenidos.pop(topico, None)
        for s in list(self.sesiones.values()):
            sub_qos = max((q for f, q in s.subs.items() if coincide(f, topico)), default=None)
            if sub_qos is None:
                continue
            q = min(qos, sub_qos)
            if s.escritor:
                s.escritor.write(_publish(topico, payload, q, False, s.siguiente_pid() if q else 0))
            elif s.persistente and q:
                s.encolados.append((topico, payload, q, False))

    def _subscribe(self, sesion, datos):
        pid = struct.unpack_from("!H", datos, 0)[0]
        i, concedidos, nuevos = 2, bytearray(), []
        while i < len(datos):
            filtro, i = _cadena(datos, i)
            q = min(datos[i] & 0x03, 1)
            i += 1
            sesion.subs[filtro] = q
            concedidos.append(q)
            nuevos.append((filtro, q))
        sesion.escritor.write(_paquete(SUBACK, 0, struct.pack("!H", pid) + bytes(concedidos)))
        # Al suscribirse, el cliente recibe los retenidos que le tocan.
        for topico, (payload, rq) in list(self.retenidos.items()):
            for filtro, q in nuevos:
                if coincide(filtro, topico):
                    qq = min(rq, q)
                    sesion.escritor.write(_publish(topico, payload, qq, True,
                                                   sesion.siguiente_pid() if qq else 0))
                    break

    def _unsubscribe(self, sesion, datos):
        pid = struct.unpack_from("!H", datos, 0)[0]
        i = 2
        while i < len(datos):
            filtro, i = _cadena(datos, i)
            sesion.subs.pop(filtro, None)
        sesion.escritor.write(_paquete(UNSUBACK, 0, struct.pack("!H", pid)))
