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
    topic_prefix: str = field(default_factory=lambda: _env("TOPIC_PREFIX", "ds8/evcharge"))
    device_id: str = field(default_factory=lambda: _env("DEVICE_ID", "ev01"))
    ack_timeout_s: float = field(default_factory=lambda: float(_env("ACK_TIMEOUT_S", "8")))
    web_host: str = field(default_factory=lambda: _env("WEB_HOST", "127.0.0.1"))
    web_port: int = field(default_factory=lambda: int(_env("WEB_PORT", "8000")))
    panel_user: str = field(default_factory=lambda: _env("PANEL_USER", "admin"))
    panel_password: str = field(default_factory=lambda: _env("PANEL_PASSWORD"))
    ts_channel: str = field(default_factory=lambda: _env("THINGSPEAK_CHANNEL"))
    ts_write_key: str = field(default_factory=lambda: _env("THINGSPEAK_WRITE_KEY"))
    ts_read_key: str = field(default_factory=lambda: _env("THINGSPEAK_READ_KEY"))
    ts_talkback_id: str = field(default_factory=lambda: _env("THINGSPEAK_TALKBACK_ID"))
    ts_talkback_key: str = field(default_factory=lambda: _env("THINGSPEAK_TALKBACK_KEY"))
    ts_interval_s: float = field(default_factory=lambda: float(_env("THINGSPEAK_INTERVAL_S", "20")))
    talkback_interval_s: float = field(default_factory=lambda: float(_env("TALKBACK_INTERVAL_S", "10")))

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
