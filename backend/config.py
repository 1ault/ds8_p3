# Configuracion del backend leida de variables de entorno / archivo .env.

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def _cargar_env(ruta: Path) -> None:
    # Lector minimo de .env (no pisa variables ya definidas).
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        os.environ.setdefault(clave.strip(), valor.strip())


def _env(nombre, defecto=""):
    return os.environ.get(nombre, defecto)


def _env_bool(nombre, defecto=False):
    valor = os.environ.get(nombre, "1" if defecto else "0")
    return valor.strip().lower() in ("1", "true", "yes", "si")


@dataclass
class Config:
    db_path: Path = field(default_factory=lambda: RAIZ / _env("DB_PATH", "data/evcharge.db"))
    mqtt_host: str = field(default_factory=lambda: _env("MQTT_HOST", "broker.hivemq.com"))
    mqtt_port: int = field(default_factory=lambda: int(_env("MQTT_PORT", "1883")))
    mqtt_user: str = field(default_factory=lambda: _env("MQTT_USER"))
    mqtt_password: str = field(default_factory=lambda: _env("MQTT_PASSWORD"))
    mqtt_tls: bool = field(default_factory=lambda: _env_bool("MQTT_TLS"))
    mqtt_ca_cert: str = field(default_factory=lambda: _env("MQTT_CA_CERT"))
    # Modo hibrido: broker MQTT local dentro del backend (ver broker_local.py).
    # La Pico lo prueba primero; si no responde, usa el de MQTT_HOST.
    #   LOCAL_BROKER       1 = encendido (por defecto)
    #   LOCAL_BROKER_HOST  donde escucha; 127.0.0.1 basta para Wokwi en VS Code
    #   LOCAL_BROKER_TLS   1 = con TLS y certificado propio (data/certs/)
    local_broker: bool = field(default_factory=lambda: _env_bool("LOCAL_BROKER", True))
    local_broker_host: str = field(default_factory=lambda: _env("LOCAL_BROKER_HOST", "127.0.0.1"))
    local_broker_port: int = field(default_factory=lambda: int(_env("LOCAL_BROKER_PORT", "8884")))
    local_broker_tls: bool = field(default_factory=lambda: _env_bool("LOCAL_BROKER_TLS", True))
    local_broker_user: str = field(default_factory=lambda: _env("LOCAL_BROKER_USER"))
    local_broker_password: str = field(default_factory=lambda: _env("LOCAL_BROKER_PASSWORD"))
    topic_prefix: str = field(default_factory=lambda: _env("TOPIC_PREFIX", "ds8/evcharge"))
    device_id: str = field(default_factory=lambda: _env("DEVICE_ID", "ev01"))
    # Clave para firmar los comandos (HMAC-SHA256); la misma que CMD_KEY en
    # firmware/secretos.py. Sin ella el backend no manda comandos.
    cmd_key: str = field(default_factory=lambda: _env("CMD_KEY"))
    ack_timeout_s: float = field(default_factory=lambda: float(_env("ACK_TIMEOUT_S", "8")))
    web_host: str = field(default_factory=lambda: _env("WEB_HOST", "127.0.0.1"))
    web_port: int = field(default_factory=lambda: int(_env("WEB_PORT", "8765")))
    panel_user: str = field(default_factory=lambda: _env("PANEL_USER", "admin"))
    panel_password: str = field(default_factory=lambda: _env("PANEL_PASSWORD"))
    # Secreto para firmar la cookie de sesion del panel. Vacio = uno al azar
    # en cada arranque (al reiniciar el backend hay que volver a entrar).
    panel_secret: str = field(default_factory=lambda: _env("PANEL_SECRET"))
    ts_channel: str = field(default_factory=lambda: _env("THINGSPEAK_CHANNEL"))
    ts_write_key: str = field(default_factory=lambda: _env("THINGSPEAK_WRITE_KEY"))
    ts_read_key: str = field(default_factory=lambda: _env("THINGSPEAK_READ_KEY"))
    ts_talkback_id: str = field(default_factory=lambda: _env("THINGSPEAK_TALKBACK_ID"))
    ts_talkback_key: str = field(default_factory=lambda: _env("THINGSPEAK_TALKBACK_KEY"))
    ts_interval_s: float = field(default_factory=lambda: float(_env("THINGSPEAK_INTERVAL_S", "20")))
    talkback_interval_s: float = field(default_factory=lambda: float(_env("TALKBACK_INTERVAL_S", "10")))
    # OCPP 1.6J (ver docs/ocpp_rfid.md). Apagado por defecto: sin OCPP_ENABLED=1
    # el backend se comporta exactamente como antes.
    #   OCPP_URL       base de la CSMS, sin el id del cargador; el gateway le
    #                  agrega "/<OCPP_CP_ID>". Vacio = la CSMS de demo de este
    #                  mismo backend (ws://127.0.0.1:<WEB_PORT>/ocpp).
    #   OCPP_TLS       1 = exige wss:// (con OCPP_CA_CERT si la CA es propia)
    #   OCPP_PASSWORD  clave Basic Auth del cargador (perfil de seguridad 1)
    #   OCPP_CSMS_DEMO 1 = este backend tambien hace de CSMS minima en /ocpp/<id>
    ocpp_enabled: bool = field(default_factory=lambda: _env_bool("OCPP_ENABLED"))
    ocpp_url: str = field(default_factory=lambda: _env("OCPP_URL"))
    ocpp_cp_id: str = field(default_factory=lambda: _env("OCPP_CP_ID") or _env("DEVICE_ID", "ev01"))
    ocpp_tls: bool = field(default_factory=lambda: _env_bool("OCPP_TLS"))
    ocpp_ca_cert: str = field(default_factory=lambda: _env("OCPP_CA_CERT"))
    ocpp_password: str = field(default_factory=lambda: _env("OCPP_PASSWORD"))
    ocpp_csms_demo: bool = field(default_factory=lambda: _env_bool("OCPP_CSMS_DEMO"))
    ocpp_heartbeat_s: float = field(default_factory=lambda: float(_env("OCPP_HEARTBEAT_S", "60")))
    ocpp_timeout_s: float = field(default_factory=lambda: float(_env("OCPP_TIMEOUT_S", "30")))
    ocpp_meter_s: float = field(default_factory=lambda: float(_env("OCPP_METER_S", "30")))

    def url_ocpp(self) -> str:
        # URL completa a la que se conecta el gateway: <base>/<cp_id>.
        base = self.ocpp_url or "ws://127.0.0.1:%d/ocpp" % self.web_port
        return base.rstrip("/") + "/" + self.ocpp_cp_id

    def topic(self, canal: str, device: str | None = None) -> str:
        return "%s/%s/%s" % (self.topic_prefix, device or self.device_id, canal)


def ruta_env() -> Path:
    # .env en la raiz o, si no existe, en entregables/ (copia que va a Teams).
    for ruta in (RAIZ / ".env", RAIZ / "entregables" / ".env"):
        if ruta.exists():
            return ruta
    return RAIZ / ".env"


def cargar() -> Config:
    _cargar_env(ruta_env())
    return Config()
