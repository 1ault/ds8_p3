# Integracion con ThingSpeak (MathWorks): canal de datos + TalkBack.
#
# * Canal (8 campos) -> dashboard de visualizacion en tiempo real.
#     field1 Generacion solar (kW)      field5 Temperatura cargador (C)
#     field2 Demanda edificio (kW)      field6 Energia sesion (kWh)
#     field3 Potencia EV (kW)           field7 Estado (0 libre .. 4 falla)
#     field4 Red: import/export (kW)    field8 Limite de red (kW)
# * TalkBack -> cola de comandos escritos en la nube; el backend la consulta
#   cada pocos segundos y reenvia cada comando al nodo por MQTT.
#
# El plan gratuito acepta una actualizacion cada 15 s: se respeta el intervalo
# configurado (20 s por defecto). Sin claves, la nube queda desactivada y el
# sistema funciona igual en local.

from __future__ import annotations

import logging
import time

import aiohttp

log = logging.getLogger("cloud")
BASE = "https://api.thingspeak.com"

CAMPOS = [("field1", "pv_kw"), ("field2", "load_kw"), ("field3", "charge_kw"),
          ("field4", "grid_kw"), ("field5", "temp_c"), ("field6", "session_kwh"),
          ("field7", "state_code"), ("field8", "grid_limit_kw")]


def construir_campos(t: dict) -> dict:
    return {f: t.get(k) for f, k in CAMPOS if t.get(k) is not None}


class ThingSpeak:
    def __init__(self, cfg, base: str = BASE):
        self.cfg = cfg
        self.base = base
        self._sesion: aiohttp.ClientSession | None = None
        self._ultimo = 0.0
        self._ultima_marca = None
        self.enviados = 0
        self.errores = 0
        self.ultimo_entry = None
        self.comandos = 0
        self.ultimo_error = ""

    @property
    def activa(self) -> bool:
        return bool(self.cfg.ts_channel and self.cfg.ts_write_key)

    @property
    def talkback(self) -> bool:
        return bool(self.cfg.ts_talkback_id and self.cfg.ts_talkback_key)

    def estado(self) -> dict:
        return {"activa": self.activa, "talkback": self.talkback, "canal": self.cfg.ts_channel,
                "enviados": self.enviados, "errores": self.errores,
                "ultimo_entry": self.ultimo_entry, "comandos": self.comandos,
                "error": self.ultimo_error}

    def _s(self) -> aiohttp.ClientSession:
        if self._sesion is None or self._sesion.closed:
            self._sesion = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10))
        return self._sesion

    async def cerrar(self):
        if self._sesion:
            await self._sesion.close()

    async def subir(self, t: dict) -> bool:
        if not self.activa or time.time() - self._ultimo < self.cfg.ts_interval_s:
            return False
        # Una lectura ya subida no se vuelve a mandar: si el nodo deja de
        # publicar (sin internet, reiniciando), ThingSpeak la rechaza con "0".
        marca = (t.get("seq"), t.get("ts_ms"))
        if marca == self._ultima_marca:
            return False
        datos ={"api_key": self.cfg.ts_write_key, **construir_campos(t)}
        if t.get("iso"):
            datos["created_at"] = t["iso"]
        try:
            async with self._s().post(self.base + "/update.json", data=datos) as r:
                cuerpo = await r.json(content_type=None)
            # Pase lo que pase se espera el intervalo antes del proximo
            # intento, para no chocar con el limite de 15 s de ThingSpeak.
            self._ultimo = time.time()
            if r.status == 200 and cuerpo and cuerpo != 0:
                self._ultima_marca = marca
                self.enviados += 1
                self.ultimo_entry = cuerpo.get("entry_id")
                return True
            self.errores += 1
            self.ultimo_error = "HTTP %s %s" % (r.status, str(cuerpo)[:80])
        except Exception as exc:  # noqa: BLE001
            self._ultimo = time.time()
            self.errores += 1
            self.ultimo_error = str(exc)
        log.warning("ThingSpeak: %s", self.ultimo_error)
        return False

    async def siguiente_comando(self) -> str | None:
        # Ejecuta (consume) el siguiente comando de la cola TalkBack.
        if not self.talkback:
            return None
        url = "%s/talkbacks/%s/commands/execute.json" % (self.base, self.cfg.ts_talkback_id)
        try:
            async with self._s().post(url, data={"api_key": self.cfg.ts_talkback_key}) as r:
                if r.status != 200:
                    self.ultimo_error = "TalkBack HTTP %s" % r.status
                    return None
                cuerpo = await r.json(content_type=None)
        except Exception as exc:  # noqa: BLE001
            self.ultimo_error = "TalkBack: %s" % exc
            return None
        if not cuerpo or not isinstance(cuerpo, dict) or not cuerpo.get("command_string"):
            return None
        self.comandos += 1
        return cuerpo["command_string"]
