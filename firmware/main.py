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
#
# ANALOGIA COTIDIANA
# ------------------
# main.py es el "boton de encendido" de un electrodomestico: no lava ni cocina,
# solo enciende el aparato, y si algo sale mal corta la corriente y lo reinicia.
# El trabajo real lo hacen app.py y sus modulos; main.py se ocupa de que el
# arranque sea ordenado y de que un error no deje el rele cerrado.
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - Modulo: archivo .py con codigo reutilizable. Analogia: una caja de
#   herramientas; `import asyncio` trae la caja de asyncio.
# - Import: orden de traer un modulo. Ejemplo: `import machine` trae el acceso
#   al hardware (pines, reset).
# - Funcion: receta con nombre que hace una tarea y puede devolver un valor.
#   Analogia: "preparar cafe"; se escribe una vez y se usa muchas veces.
#   Ejemplo: safe_state() deja el rele abierto.
# - Llamar: ejecutar una funcion escribiendo su nombre y parentesis.
# - Objeto: instancia concreta de una clase, con sus propios datos. Analogia:
#   la clase es el plano de una casa y el objeto es la casa construida.
# - Clase: molde que agrupa datos y funciones (metodos). Ejemplo: App en app.py.
# - Excepcion: aviso de error que interrumpe el flujo normal. Analogia: la
#   alarma que suena y obliga a atender. Ejemplo: WiFi que no conecta.
# - try/except: "intenta esto; si falla, haz aquello". Evita que un error
#   apague todo el programa.
# - asyncio: sistema que permite varias tareas "a la vez" sin hilos, turnandose
#   cuando una espera (por ejemplo, esperando datos del WiFi). Analogia: un
#   mozo que atiende varias mesas mientras las comidas se cocinan.
# - asyncio.run(...): arranca el "bucle de eventos" (event loop), el director
#   de orquesta que reparte el turno entre las tareas.
# - gc.collect(): pide al recolector de basura que libere memoria que ya nadie
#   usa. Analogia: pasar el recolector de basura por la casa.
# - machine.reset(): reinicia el chip por hardware, como apagar y encender.
# - Lambda: funcion corta sin nombre. `lambda m: print("[ev] " + m)` es una
#   funcion que recibe un mensaje y lo imprime con prefijo.


import asyncio
import gc
import time

import machine


def safe_state():
    # Red de seguridad: deja el hardware en el estado menos peligroso posible.
    # Se llama ante un error fatal o cuando el usuario detiene el programa.
    #
    # Por que se importa config aqui y no arriba: en una emergencia interesa
    # depender de lo minimo. Si el fallo ocurrio al importar otro modulo,
    # config.py todavia se puede cargar.
    import config as cfg

    # Rele en 0 = contactor abierto = el vehiculo deja de recibir potencia.
    # Es la accion mas importante, por eso va primero.
    machine.Pin(cfg.PIN_RELAY, machine.Pin.OUT, value=0)
    # LED RGB de catodo comun: cada pin en 1 enciende su color. Se apagan
    # verde y azul (0) y se deja rojo encendido (1) para indicar falla.
    for p in (cfg.PIN_RGB_G, cfg.PIN_RGB_B):
        machine.Pin(p, machine.Pin.OUT, value=0)
    machine.Pin(cfg.PIN_RGB_R, machine.Pin.OUT, value=1)


def wifi_inicial():
    # Conecta el WiFi con el sistema en reposo, antes de crear perifericos.
    #
    #     En la Pico W el DHCP del CYW43 no completa si arranca en paralelo con el
    #     resto de la inicializacion; por eso se conecta primero y luego la tarea
    #     de red de la App solo vigila y reconecta.
    #
    # Un "lambda" es una funcion anonima de una sola linea. Aqui convierte el
    # logger de net.py en una impresion por consola: recibe `m` y escribe
    # "[ev] " + m. Ejemplo: m = "WiFi conectado: 10.0.0.7".
    import config as cfg
    from net import Wifi

    # Devuelve True si conecto dentro de WIFI_TIMEOUT_S y False si no. main()
    # ignora el resultado a proposito: el nodo puede arrancar sin red y
    # reconectar despues; la parte electrica funciona igual.
    return Wifi(cfg.WIFI_SSID, cfg.WIFI_PASSWORD, cfg.WIFI_TIMEOUT_S,
                lambda m: print("[ev] " + m)).conectar_bloqueante(cfg.WIFI_TIMEOUT_S)


def desarmar_watchdog():
    # Apaga el watchdog cuando una persona detiene el programa con Ctrl-C.
    #
    # Por que: MicroPython no trae una funcion para apagar el watchdog, y sin
    # esto la placa se reiniciaria a los 8 s de quedar en la consola, justo
    # cuando mpremote esta copiando archivos. Se borra el bit ENABLE (bit 30)
    # del registro CTRL del watchdog del RP2040 (direccion 0x40058000). El
    # +0x3000 es el alias "borrar bits" del chip: escribe un 1 donde se quiere
    # poner un 0, sin tocar el resto del registro.
    # Errores: no lanza; en una placa o simulador sin ese registro no pasa nada.
    # Se escribe el registro directamente (no hay funcion de MicroPython).
    try:
        machine.mem32[0x40058000 + 0x3000] = 1 << 30
    # Placa o simulador sin ese registro: no hay watchdog que apagar.
    except Exception:  # noqa: BLE001
        pass


def main():
    # Arranca el nodo una sola vez, cuando main.py es el programa principal.
    # El comentario de abajo explica el pequeno retardo inicial.
    time.sleep(0.1)  # da tiempo a que el USB/serie este listo
    # Todo el arranque va dentro de try: cualquier fallo no previsto cae en el
    # except final, que deja el rele abierto y reinicia la placa.
    try:
        # 1) WiFi primero, con el sistema quieto (ver wifi_inicial).
        wifi_inicial()
        # 2) La App se importa aqui, dentro del try, para que un error de
        #    importacion tambien dispare el estado seguro.
        from app import App

        # 3) Libera la memoria temporal que dejo la compilacion de los .py.
        gc.collect()
        # 4) asyncio.run arranca el bucle de eventos y ejecuta App().run()
        #    hasta que esa corrutina termine o falle. Una corrutina es una
        #    funcion que puede "pausarse" en un await; se marca con async def.
        asyncio.run(App().run())
    # Ctrl-C en la consola (o el boton de detener de Wokwi) llega como
    # KeyboardInterrupt: no es una falla, es el usuario pidiendo parar.
    except KeyboardInterrupt:
        safe_state()
        desarmar_watchdog()
        print("[ev] detenido por el usuario")
    # Cualquier otra excepcion es una falla: se protege el hardware, se
    # imprime el error con su traza y se reinicia para volver a intentar.
    except Exception as exc:  # noqa: BLE001
        import sys

        safe_state()
        print("[ev] ERROR FATAL:", exc)
        # print_exception muestra archivo y linea donde ocurrio el error.
        sys.print_exception(exc)
        # Espera 5 s para que el monitor serie alcance a mostrar el mensaje
        # antes de que el reinicio borre la consola.
        time.sleep(5)
        # Reinicio por hardware: como apagar y encender la Pico.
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
