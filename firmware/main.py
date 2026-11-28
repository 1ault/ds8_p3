"""Punto de entrada del nodo EV SmartCharge (Raspberry Pi Pico W + MicroPython).

Wokwi ejecuta este archivo al pulsar Play. Arranca el controlador y, si algo
revienta, deja los actuadores en estado seguro (rele abierto) y reinicia.
"""

import asyncio
import time

import machine

time.sleep(0.1)  # da tiempo a que el USB/serie este listo


def safe_state():
    """Abre el contactor y apaga el LED ante cualquier error fatal."""
    import config as cfg

    machine.Pin(cfg.PIN_RELAY, machine.Pin.OUT, value=0)
    for p in (cfg.PIN_RGB_G, cfg.PIN_RGB_B):
        machine.Pin(p, machine.Pin.OUT, value=0)
    machine.Pin(cfg.PIN_RGB_R, machine.Pin.OUT, value=1)


def wifi_inicial():
    """Conecta el WiFi con el sistema en reposo, antes de crear perifericos.

    En la Pico W el DHCP del CYW43 no completa si arranca en paralelo con el
    resto de la inicializacion; por eso se conecta primero y luego la tarea
    de red de la App solo vigila y reconecta.
    """
    import config as cfg
    from net import Wifi

    return Wifi(cfg.WIFI_SSID, cfg.WIFI_PASSWORD, cfg.WIFI_TIMEOUT_S,
                lambda m: print("[ev] " + m)).conectar_bloqueante(cfg.WIFI_TIMEOUT_S)


try:
    wifi_inicial()
    from app import App

    asyncio.run(App().run())
except KeyboardInterrupt:
    safe_state()
    print("[ev] detenido por el usuario")
except Exception as exc:  # noqa: BLE001
    import sys

    safe_state()
    print("[ev] ERROR FATAL:", exc)
    sys.print_exception(exc)
    time.sleep(5)
    machine.reset()
