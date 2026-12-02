# ---------------------------------------------------------------------------
# Utilidades pequenas compartidas por los modulos del firmware.
# ---------------------------------------------------------------------------
#
# QUE ES ESTE ARCHIVO
# -------------------
# Reune cuatro ayudas que usan casi todos los modulos: imprimir con prefijo,
# fabricar un numero aleatorio de 32 bits, convertir texto a numero y preguntar
# cuanta RAM libre queda. Son funciones cortas porque en la Pico cada linea de
# mas ocupa flash y cada objeto ocupa RAM.
#
# ANALOGIA COTIDIANA
# ------------------
# Es la "caja de herramientas chica" del taller: un destornillador, una cinta
# metrica, un trapo y un tester. No construyen el mueble, pero estan siempre a
# mano y evitan que cada operario traiga los suyos.
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - Funcion: receta con nombre que recibe datos, hace algo y puede devolver un
#   valor. Analogia: "preparar cafe"; se escribe una vez y se usa muchas veces.
#   Ejemplo: log() imprime una linea con el prefijo [ev].
# - Parametro / argumento: dato que se pasa a la funcion. Ejemplo: el mensaje
#   "MQTT caido" que recibe log().
# - Prefijo: texto fijo que se pone delante de otro. Ejemplo: "[ev] " delante
#   de cada linea, para poder filtrar el monitor serie.
# - Entero (int): numero sin decimales. Analogia: contar sillas enteras.
#   Ejemplo: rand32() devuelve un entero entre 0 y 4294967295.
# - Bit: un 0 o un 1. Byte: 8 bits. 32 bits = 4 bytes.
# - Shift (<<): mover bits a la izquierda; cada corrimiento multiplica por 2.
#   Ejemplo: b[1] << 16 pasa el segundo byte a la posicion 16..23.
# - OR de bits (|): enciende un bit sin tocar los demas. Ejemplo:
#   0x12000000 | 0x00340000 junta dos bytes en un solo entero.
# - os.urandom(4): pide al sistema 4 bytes aleatorios "de verdad" (ruido del
#   hardware), no la secuencia predecible de random. Analogia: sacar cuatro
#   bolillas de un bolillero en vez de repetir una lista escrita.
# - float: numero con decimales. Analogia: 3.25 kWh. Ejemplo: num("3.25").
# - None: valor especial que significa "no hay nada". Analogia: casillero
#   vacio. Ejemplo: num("abc") devuelve None.
# - Excepcion: aviso de error que corta el flujo normal. Analogia: la alarma
#   que obliga a atender. Ejemplo: float("abc") lanza ValueError.
# - TypeError / ValueError: dos tipos de excepcion. TypeError = el dato es de
#   un tipo imposible (None); ValueError = el tipo esta bien pero el contenido
#   no sirve ("abc" no es numero).
# - try/except: "intenta esto; si falla, haz aquello". Evita que un dato malo
#   de la nube apague el nodo.
# - RAM: memoria de trabajo (264 KB en la Pico). Analogia: la mesada de la
#   cocina; si se llena, no se puede cocinar.
# - gc (garbage collector, recolector de basura): libera objetos que ya nadie
#   usa. gc.collect() lo obliga a trabajar ahora; gc.mem_free() informa cuanta
#   RAM queda libre, en bytes.
# - Latido (heartbeat): linea periodica de diagnostico que imprime
#   network_runner cada 30 s; usa mem_free() para mostrar la RAM.
# - %s: formato de texto; convierte el valor a cadena. Ejemplo:
#   "estado=%s" % "CHARGING" da "estado=CHARGING".
# - %d: formato de entero, sin decimales. Ejemplo: "mem=%d" % 41000 da
#   "mem=41000".
#
# QUIEN USA CADA FUNCION
# ----------------------
#   log()       -> main (lambda), app, network_runner, commands, mqtt_client,
#                  net, clock, inputs, control, sensors, actuators...
#   rand32()    -> app.py, para el client_id MQTT "ds8-ev01-00a1b2c3".
#   num()       -> commands.py, para validar los argumentos que llegan de la
#                  nube (por ejemplo el "kw" de set_limit).
#   mem_free()  -> network_runner (latido) y commands.py (comando ping).
#   hmac_sha256(), iguales() -> commands.py, para verificar la firma de cada
#                  comando que llega de la nube.

import gc


# log: imprime una linea con el prefijo comun "[ev] " para poder filtrar el
# monitor serie.
#
# Entradas: mensaje (str). Rango: cualquier texto; en la practica, menos de 100
#   caracteres para que no se corte en la consola. Ejemplo: "MQTT caido".
# Salidas: ninguna (None). El texto sale por la consola USB/serie.
# Efectos: escribe en stdout; no toca pines, flash ni red.
# Errores: no lanza por si misma. Si el argumento no es texto, " + " lanza
#   TypeError; por eso todos los que la llaman arman el texto con % o con
#   json.dumps antes.
# Quien la usa: casi todos los modulos. Ejemplo real: en app.py,
#   log("arranque firmware %s (%s)" % (cfg.FIRMWARE_VERSION, cfg.DEVICE_ID)).
# Llamada real: log("reloj sincronizado (ntp): 2026-05-01T08:00:03")
def log(mensaje):
    # Prefijo comun para filtrar el monitor serie: se busca "[ev]" en la
    # consola y quedan solo las lineas del firmware. La concatenacion con "+"
    # evita el coste de un formato % cuando el mensaje ya viene armado.
    print("[ev] " + mensaje)


# rand32: fabrica un entero de 32 bits "al azar" para el client_id MQTT.
#
# Entradas: ninguna.
# Salidas: int en 0..4294967295 (2^32 - 1). Ejemplo: 2694953667, que en hex es
#   0xA0A1B2C3 y en el proyecto se imprime como "ds8-ev01-a0a1b2c3".
# Efectos: importa os la primera vez (queda cacheado en el modulo); consume
#   entropia del sistema. No toca pines ni flash.
# Errores: no captura. Si el sistema no puede dar bytes aleatorios, la
#   excepcion sube y main.py la trata como fallo fatal (rele abierto y reset).
# Quien la usa: app.py, al construir el MqttClient:
#   client_id="ds8-%s-%08x" % (cfg.DEVICE_ID, rand32()).
#   Para que sirve: dos nodos con el mismo client_id se desconectan entre si
#   del broker; el sufijo aleatorio lo evita.
# Llamada real: rand32()
def rand32():
    # Entero de 32 bits para el client_id MQTT y evitar choques.
    #
    # El import va DENTRO de la funcion a proposito: os solo se necesita al
    # arrancar la red, y tenerlo aqui retrasa su carga hasta ese momento.
    import os

    # Cuatro bytes aleatorios (0..255 cada uno). Analogia: cuatro bolillas.
    b = os.urandom(4)
    # Se arma un solo entero con shifts y OR:
    #   b[0] << 24  -> ocupa los bits 24..31 (byte mas significativo)
    #   b[1] << 16  -> bits 16..23
    #   b[2] << 8   -> bits 8..15
    #   b[3]        -> bits 0..7
    # Al ser bytes de 0..255, cada shift no pisa al anterior: el OR los suma
    # sin acarreo. Resultado: 32 bits en 0..4294967295.
    return (b[0] << 24) | (b[1] << 16) | (b[2] << 8) | b[3]


# num: convierte un valor cualquiera a float, o devuelve None si no es numero.
#
# Entradas: valor (cualquier tipo). Casos tipicos: "3.25" (texto del comando),
#   6 (entero), 7.4 (float), None o "abc" (no numericos).
# Salidas: float o None. Ejemplos: num("3.25") -> 3.25; num(6) -> 6.0;
#   num(None) -> None; num("abc") -> None.
# Efectos: ninguno; es una funcion pura.
# Errores: no lanza nunca. Atrapa TypeError (tipo imposible, como None) y
#   ValueError (texto no numerico) y los convierte en None.
# Quien la usa: commands.py, para no confiar en lo que manda la nube. Ejemplo:
#   kw = num(args.get("kw")) y luego se comprueba "si kw es None, comando
#   invalido".
# Llamada real: num("3.25") -> 3.25
def num(valor):
    # Convierte a float; devuelve None si no es un numero valido.
    #
    # Se intenta la conversion. float() acepta enteros, textos numericos y
    # notacion cientifica ("1e3"); rechaza None, listas y textos como "abc".
    try:
        return float(valor)
    # Si la conversion falla, se devuelve None en vez de propagar el error:
    # asi el comando se rechaza con un mensaje claro y el nodo sigue vivo.
    except (TypeError, ValueError):
        return None


# mem_free: informa cuanta RAM libre queda, en bytes.
#
# Entradas: ninguna.
# Salidas: int >= 0 con los bytes libres (ejemplo: 41000), o -1 si no se puede
#   saber.
# Efectos: ejecuta gc.collect(), que recorre la memoria y libera objetos sin
#   referencias; eso consume unos milisegundos y puede fragmentar la RAM.
# Errores: no lanza. Cualquier fallo (en CPython gc no tiene mem_free) se
#   traduce a -1, y -1 se imprime tal cual en el latido.
# Quien la usa: network_runner.heartbeat() en la linea del latido
#   ("mem=%d") y commands.py en la respuesta al comando ping ("free").
# Llamada real: mem_free() -> 41000
def mem_free():
    # RAM libre aproximada; -1 si gc no esta disponible.
    #
    # Primero se obliga al recolector a liberar lo que ya nadie usa: sin
    # collect(), mem_free() puede mentir con basura todavia no recogida.
    try:
        gc.collect()
        return gc.mem_free()
    # En CPython (las pruebas en la PC) gc.mem_free() no existe y lanza
    # AttributeError; se devuelve -1 para que el latido no se caiga por un
    # dato de diagnostico.
    except Exception:  # noqa: BLE001
        return -1


# hmac_sha256: firma un mensaje con una clave compartida (HMAC-SHA256).
#
# Que es: HMAC mezcla la clave con el mensaje y pasa todo por SHA-256 dos
#   veces. Quien no tiene la clave no puede fabricar una firma valida, y si
#   alguien cambia una sola letra del mensaje la firma ya no coincide.
#   Analogia: un sello de lacre que solo tienen la nube y la Pico.
# Por que a mano: MicroPython trae hashlib.sha256 pero no el modulo hmac. Esta
#   es la receta del RFC 2104, la misma que usa el `hmac` de CPython, asi que
#   la firma del backend y la de la Pico salen identicas.
# Entradas: clave (bytes) y mensaje (bytes). Ejemplo: b"k3y", b'{"cmd":"ping"}'.
# Salidas: texto hexadecimal de 64 caracteres.
# Efectos: ninguno (solo calcula). Errores: TypeError si no llegan bytes.
# Quien la usa: commands.py para verificar cada comando que llega por MQTT.
def hmac_sha256(clave, mensaje):
    import binascii
    import hashlib

    # SHA-256 trabaja en bloques de 64 bytes: una clave mas larga se resume
    # primero y una mas corta se rellena con ceros hasta 64.
    # Clave larga: se reemplaza por su resumen de 32 bytes (regla del RFC).
    if len(clave) > 64:
        clave = hashlib.sha256(clave).digest()
    clave = clave + b"\x00" * (64 - len(clave))
    # ipad (0x36) y opad (0x5c) son las dos mascaras fijas del estandar.
    interno = hashlib.sha256(bytes(b ^ 0x36 for b in clave))
    interno.update(mensaje)
    externo = hashlib.sha256(bytes(b ^ 0x5C for b in clave))
    externo.update(interno.digest())
    return binascii.hexlify(externo.digest()).decode()


# iguales: compara dos textos sin cortar en la primera diferencia.
#
# Por que: si la comparacion terminara en el primer caracter distinto, un
#   atacante podria medir cuanto tarda la respuesta y adivinar la firma
#   caracter por caracter. Aqui siempre se recorre todo.
# Entradas: a y b (str). Salidas: True si son identicos.
# Quien la usa: commands.py al comparar la firma recibida con la calculada.
def iguales(a, b):
    # Largos distintos ya no pueden ser iguales; el largo no es secreto.
    if len(a) != len(b):
        return False
    r = 0
    # Se acumulan las diferencias de TODOS los caracteres con OR: basta una
    # para que r deje de ser 0, pero el bucle nunca corta antes.
    for x, y in zip(a, b):
        r |= ord(x) ^ ord(y)
    return r == 0
