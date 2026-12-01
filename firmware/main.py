# Punto de entrada del nodo EV SmartCharge (Raspberry Pi Pico W + MicroPython).
#
# Wokwi ejecuta este archivo al pulsar Play. Arranca el controlador y, si algo
# revienta, deja los actuadores en estado seguro (rele abierto) y reinicia.
#
# ARQUITECTURA DEL FIRMWARE (equivalente a ds8_p2, adaptada a Pico W)
# -------------------------------------------------------------------
#   main.py       arranque y red de seguridad
#   config.py     UNICO punto de pines, tiempos, topicos y constantes (const)
#   app.py        controlador orientado a eventos (ISR + Timer + asyncio)
#   microgrid.py  logica pura: balance de potencia, FSM y energia de sesion
#   sensors.py    entrada: DHT22, LDR, potenciometro y HC-SR04
#   actuators.py  salida: rele, servo, LED RGB, buzzer y LCD
#   lcd_i2c.py    driver del LCD sobre PCF8574
#   storage.py    flash: CSV, eventos, cola offline y estado atomico
#   clock.py      NTP / cabecera HTTP y marcas de tiempo enteras
#   net.py        WiFi con reintentos
#   mqtt_client.py cliente MQTT 3.1.1 propio
#
# No hay `hal.py`/`bus.py` como en ds8_p2: en la Pico cada objeto y cada cola
# extra cuesta RAM. La separacion se mantiene por modulos (sensores/actuadores/
# red por un lado, logica pura por otro) y app.py hace de bus de eventos.

import asyncio
import gc
import time

import machine


def safe_state():
    # Abre el contactor y apaga el LED ante cualquier error fatal.
    import config as cfg

    machine.Pin(cfg.PIN_RELAY, machine.Pin.OUT, value=0)
    for p in (cfg.PIN_RGB_G, cfg.PIN_RGB_B):
        machine.Pin(p, machine.Pin.OUT, value=0)
    machine.Pin(cfg.PIN_RGB_R, machine.Pin.OUT, value=1)


def wifi_inicial():
    # Conecta el WiFi con el sistema en reposo, antes de crear perifericos.
    #
    #     En la Pico W el DHCP del CYW43 no completa si arranca en paralelo con el
    #     resto de la inicializacion; por eso se conecta primero y luego la tarea
    #     de red de la App solo vigila y reconecta.
    import config as cfg
    from net import Wifi

    return Wifi(cfg.WIFI_SSID, cfg.WIFI_PASSWORD, cfg.WIFI_TIMEOUT_S,
                lambda m: print("[ev] " + m)).conectar_bloqueante(cfg.WIFI_TIMEOUT_S)


def main():
    # Arranca el nodo una sola vez, cuando main.py es el programa principal.
    time.sleep(0.1)  # da tiempo a que el USB/serie este listo
    try:
        wifi_inicial()
        from app import App

        # Libera la memoria temporal que dejo la compilacion de los .py.
        gc.collect()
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


# ---------------------------------------------------------------------------
# Punto de entrada del programa
# ---------------------------------------------------------------------------
# ``__name__`` es un dunder: un nombre con doble guion bajo a cada lado
# ("double underscore" en ingles). Python lo crea en cada archivo y le asigna:
#   * "__main__" si el archivo se ejecuta directamente
#     (Wokwi al pulsar Play, o ``python main.py`` desde la consola);
#   * el nombre del modulo ("main") si otro archivo hace ``import main``.
#
# La comparacion ``__name__ == "__main__"`` se conoce como el bloque
# "if __name__ == '__main__'" (en la documentacion, "top-level code
# environment"). No es una funcion ni una palabra reservada: es un idiom.
# Sirve para que el nodo arranque solo cuando este archivo es el programa
# principal, y no cuando se importa desde las pruebas o el REPL.
if __name__ == "__main__":
    main()
