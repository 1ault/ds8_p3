# Cliente MQTT 3.1.1 minimo sobre asyncio streams.
#
# Implementa lo que el proyecto necesita: CONNECT con Last Will, SUBSCRIBE,
# PUBLISH en QoS 0 y QoS 1 con confirmacion (PUBACK), PINGREQ para el keepalive
# y reconexion con backoff exponencial. No depende de librerias externas, que en
# MicroPython no existen para MQTT.
#
# La primera mitad del modulo es el *codificador de paquetes* (funciones puras),
# lo que permite probarlo byte a byte sin red.
#
# BITS, HEX Y BYTES
# -----------------
# MQTT empaqueta todo en bytes. El primer byte de un paquete tiene:
#   * nibble alto (bits 7..4): tipo de paquete (CONNECT=1, PUBLISH=3, etc.);
#   * nibble bajo (bits 3..0): flags propios de ese tipo.
# Por eso se usa `TIPO << 4` para poner el tipo arriba y `| flags` para
# encender los bits de abajo sin pisar el tipo.
#
# `0x` es hexadecimal: 0x0F = 0000 1111, 0x7F = 0111 1111, 0x80 = 1000 0000.
# `&` es AND (mascara: conserva bits), `|` es OR (enciende bits),
# `<<` desplaza a la izquierda (multiplica por 2) y `>>` a la derecha.
# Ejemplo: `keepalive >> 8` da el byte alto y `keepalive & 0xFF` el byte bajo.
#
# QUE ES UN PAQUETE MQTT: TRES PARTES
# -----------------------------------
#   1) PRIMER BYTE: tipo en el nibble alto y flags en el nibble bajo.
#   2) LONGITUD RESTANTE: cuantos bytes mide el cuerpo. Se escribe en 1..4
#      bytes; cada byte aporta 7 bits y el bit 0x80 dice "viene otro byte".
#      El maximo expresable es 268435455 (0x0FFFFFFF) = 256 MB - 1.
#   3) CUERPO: los campos del paquete (cadenas con 2 bytes de largo, enteros
#      de 2 bytes big-endian, o el payload binario tal cual).
#
# TABLA DE TIPOS QUE USA ESTE ARCHIVO
# -----------------------------------
# Un "byte" son 8 bits (0..255); un "nibble" son 4 bits (0..15). El tipo vive
# en el nibble alto del primer byte, asi que su valor binario es el del nibble:
#
#   Paquete    valor  nibble      quien lo manda   para que
#   CONNECT      1    0001        nodo -> broker   presentarse (con Last Will)
#   CONNACK      2    0010        broker -> nodo   aceptado (0) o rechazado
#   PUBLISH      3    0011        ambos            llevar un mensaje
#   PUBACK       4    0100        ambos            "recibi tu PUBLISH QoS 1"
#   SUBSCRIBE    8    1000        nodo -> broker   "avisame de este topico"
#   SUBACK       9    1001        broker -> nodo   "suscripcion registrada"
#   PINGREQ     12    1100        nodo -> broker   "segui vivo?" (latido)
#   PINGRESP    13    1101        broker -> nodo   "si, segui vivo"
#   DISCONNECT  14    1110        nodo -> broker   "me voy ordenadamente"
#
# ANALOGIA COTIDIANA
# ------------------
# Este modulo es un cartero con una libreta de envios. Cada mensaje se escribe
# en un sobre con el formato exacto del correo (destinatario, peso, remitente),
# y en los envios certificados (QoS 1) el cartero no tacha la linea de la
# libreta hasta que le firman el recibo (PUBACK). Cada 15 segundos toca el
# timbre del broker (PINGREQ) para confirmar que la oficina sigue abierta; si
# nadie contesta tres veces seguidas, da la jornada por perdida, deja dicho
# "hoy no trabaje" (el Last Will ya lo sabe el broker) y vuelve a empezar con
# mas paciencia: 2 s, 4 s, 8 s... hasta 60 s entre intentos.
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - MQTT: protocolo de mensajeria "publicar/suscribir" sobre TCP. Analogia: un
#   tablero de anuncios por canales. Ejemplo: el nodo publica en
#   ds8/evcharge/ev01/telemetry cada 5 s.
# - Broker: el servidor que recibe y reparte los mensajes. Analogia: la
#   oficina de correos. Ejemplo: broker.hivemq.com en el puerto 1883.
# - Topico: el "canal" o direccion del mensaje, con barras. Analogia: la
#   direccion de un casillero. Ejemplo: ds8/evcharge/ev01/events.
# - QoS: calidad de entrega. 0 = "a lo sumo una vez" (se puede perder), 1 =
#   "al menos una vez" (se confirma con PUBACK y puede duplicarse).
# - ACK: acuse de recibo ("recibido"). Analogia: firmar el remito. Ejemplo:
#   PUBACK con packet_id 7 confirma el PUBLISH 7.
# - PUBACK / SUBACK: los dos ACK que espera este cliente, uno por mensaje
#   publicado en QoS 1 y otro por cada suscripcion.
# - Last Will ("testamento"): mensaje que el broker guarda al conectar y
#   publica SOLO si el nodo desaparece sin despedirse. Ejemplo: online=false
#   en ds8/evcharge/ev01/status cuando se corta la luz.
# - keepalive: latido periodico para demostrar que el otro extremo sigue vivo.
#   Analogia: el "toco y me voy" del portero. Ejemplo: 30 s.
# - PINGREQ / PINGRESP: el latido y su respuesta, paquetes vacios de 2 bytes.
# - backoff exponencial: esperar cada vez el doble antes de reintentar.
#   Analogia: insistir en una llamada: 2 s, 4 s, 8 s, 16 s... Ejemplo: los
#   reintentos de conectar_con_reintentos() con tope de 60 s.
# - byte / bit / nibble: 8 bits / un 0 o 1 / 4 bits (medio byte).
# - hexadecimal: base 16, se escribe 0x... Ejemplo: 0x80 = 128 = 1000 0000.
# - mascara: numero que sirve para conservar o borrar bits con &. Ejemplo:
#   b & 0x7F conserva los 7 bits bajos y borra el bit de continuacion.
# - shift (desplazamiento): mover bits a izquierda (<<) o derecha (>>).
#   Ejemplo: 30 >> 8 = 0 (byte alto) y 30 & 0xFF = 30 (byte bajo).
# - big-endian: los bytes "grandes" primero. Analogia: escribir primero las
#   centenas y despues las unidades. Ejemplo: 300 = 0x01 0x2C.
# - packet_id: numero de 1 a 65535 que etiqueta un mensaje QoS 1 para poder
#   emparejarlo con su ACK. Analogia: numero de guia del envio.
# - clean session: pedir al broker que olvide suscripciones viejas al
#   conectar. Aqui siempre se pide (bit 0x02 del byte de flags).
# - retain: el broker guarda el ultimo valor del topico y lo entrega a quien
#   se suscriba despues. Analogia: la ultima foto pegada en la puerta.
# - dup (duplicate): marca de "este PUBLISH es una repeticion".
# - UTF-8: codificacion de texto a bytes; 'A' = 0x41, 'a' = 0x61.
# - asyncio: sistema de tareas cooperativas de Python. Analogia: un mozo que
#   atiende varias mesas mientras la cocina trabaja.
# - corrutina: funcion `async def` que se puede pausar en un `await`.
# - await: "espera aqui sin bloquear el resto": cede el turno mientras llega
#   el dato de la red.
# - callback: funcion que se guarda para llamarla despues. Ejemplo:
#   self.on_message se llama con cada PUBLISH que llega.
# - asyncio.Event: bandera que se espera con await hasta que alguien la
#   enciende con .set(). Analogia: la luz de "mesa lista".
# - asyncio.Lock: candado para que dos corrutinas no escriban a la vez en el
#   socket. Analogia: un solo lapiz para dos personas.
# - asyncio.Task: corrutina lanzada en segundo plano por create_task.
# - timeout: tiempo maximo de espera antes de darse por vencido.
# - stream (StreamReader / StreamWriter): el par de objetos que dan acceso de
#   lectura y escritura a una conexion TCP ya abierta.
# - socket: conexion TCP cruda contra host:puerto.
# - TLS: TCP cifrado. El proyecto lo usa en el puerto 8883 y valida el
#   certificado del broker contra una CA fija (cfg.MQTT_CA) y contra el nombre
#   del host. Analogia: no basta con que el sobre venga cerrado; hay que
#   revisar que el sello sea del remitente que uno espera.
# - client_id: nombre con el que el nodo se presenta; debe ser unico en el
#   broker. Ejemplo: ds8-ev01-00a1b2c3.
# - conexion cerrada: el otro extremo corto el TCP; se detecta porque read()
#   devuelve bytes vacios.

import asyncio
import gc

import config as cfg

# TIPOS DE PAQUETE (nibble alto del primer byte).
# Son los valores que despues se desplazan: CONNECT << 4 = 1 << 4 = 16 = 0x10.
#   CONNECT   = 1 = 0001 binario -> primer byte 0x10
#   CONNACK   = 2 = 0010 binario -> primer byte 0x20
#   PUBLISH   = 3 = 0011 binario -> primer byte 0x30 + flags de QoS/retain
#   PUBACK    = 4 = 0100 binario -> primer byte 0x40
#   SUBSCRIBE = 8 = 1000 binario -> primer byte 0x82 (el 0x02 es obligatorio)
#   SUBACK    = 9 = 1001 binario -> primer byte 0x90
#   PINGREQ   = 12 = 1100 binario -> primer byte 0xC0
#   PINGRESP  = 13 = 1101 binario -> primer byte 0xD0
#   DISCONNECT= 14 = 1110 binario -> primer byte 0xE0
# Si se cambia un numero, el primer byte cambia y el broker interpreta otro
# paquete (o cierra la conexion por protocolo invalido).
CONNECT = 1
CONNACK = 2
PUBLISH = 3
PUBACK = 4
SUBSCRIBE = 8
SUBACK = 9
PINGREQ = 12
PINGRESP = 13
DISCONNECT = 14

# _CANCELADO: la clase de excepcion con la que asyncio avisa "esta tarea se
# cancelo" (al cerrar la conexion o apagar el nodo). NO es un error: hay que
# dejarla pasar, porque si se traga, la tarea cancelada sigue viva.
#   - En CPython (pruebas en la PC) asyncio.CancelledError existe, asi que
#     _CANCELADO es esa clase y `except _CANCELADO:` la atrapa.
#   - En algunas versiones de MicroPython el nombre no existe; getattr
#     devuelve el valor por defecto (), o sea una TUPLA VACIA. `except ():`
#     no atrapa nada, y entonces la cancelacion cae en el `except Exception`
#     generico. Esa es la razon del getattr: el modulo funciona en ambos
#     entornos sin un try/except de importacion.
# Si se cambiara por `asyncio.CancelledError` a secas, el import fallaria en
# MicroPython y el nodo no arrancaria.
_CANCELADO = getattr(asyncio, "CancelledError", ())


# ---------------------------------------------------------------------------
# Codificacion (funciones puras)
# ---------------------------------------------------------------------------
# "Puras" = mismas entradas producen las mismas salidas y no tocan red ni
# memoria global. Por eso se pueden probar byte a byte sin broker.

# longitud_restante(n): traduce un tamano de cuerpo al campo "longitud
# restante" de MQTT (1 a 4 bytes).
#   Entrada: n = cantidad de bytes del cuerpo. Entero. Rango 0..268435455
#            (268435455 = 0x0FFFFFFF = 256 MB - 1, el maximo que permiten 4
#            bytes de 7 bits: 128^4 - 1).
#   Salida:  bytes de 1 a 4 posiciones, con el bit 0x80 puesto en todos menos
#            en el ultimo. Ejemplos: 0 -> b'\x00'; 19 -> b'\x13'; 127 ->
#            b'\x7f'; 128 -> b'\x80\x01'; 300 -> b'\xac\x02'.
#   Errores: ValueError si n < 0 o n > 268435455.
#   Efectos: ninguno (no usa red ni hardware).
#   La usan: _paquete (para todos los encode_*) y por lo tanto cada paquete
#            que sale del nodo.
#   Ejemplo real: un PUBLISH de 43 bytes de cuerpo -> longitud_restante(43) =
#            b'\x2b', un solo byte.
def longitud_restante(n):
    # Codifica la longitud restante en formato variable (1-4 bytes).
    # Cada byte guarda 7 bits; el bit 7 (0x80) avisa "viene otro byte".
    # n % 128 toma los 7 bits bajos; n //= 128 los quita para el siguiente.
    # 0x7F = 0111 1111 (mascara de 7 bits); 0x80 = 1000 0000 (continuacion).
    # Primero se valida el rango: un negativo no tiene representacion y mas de
    # 268435455 no entra en 4 bytes de 7 bits, asi que se avisa con ValueError
    # en vez de mandar un paquete que el broker rechazaria sin explicacion.
    if n < 0 or n > 268435455:
        raise ValueError("longitud fuera de rango MQTT")
    # bytearray (no bytes) porque se va rellenando byte a byte dentro del bucle.
    salida = bytearray()
    # No se sabe de antemano cuantos bytes costara: como maximo 4. Se sale con
    # return cuando ya no quedan bits por escribir.
    while True:
        # Los 7 bits bajos del numero son el pedazo que va en este byte.
        byte = n % 128
        # Se descartan esos 7 bits: lo que queda se escribe en el byte siguiente.
        n //= 128
        # Si todavia queda algo, se enciende el bit 7 para decir "sigue otro".
        if n > 0:
            byte = byte | 0x80
        salida.append(byte)
        # Ya no quedan bits: este es el ultimo byte y no lleva 0x80. Se
        # devuelve como bytes inmutables, que es lo que espera el socket.
        if n == 0:
            return bytes(salida)


# cadena(texto): escribe una "cadena MQTT" = 2 bytes de largo + los bytes UTF-8.
#   Entrada: texto = str (se codifica a UTF-8) o bytes/bytearray (se usa tal
#            cual). Largo 0..65535 bytes, que es lo que permite el prefijo de
#            2 bytes (65535 = 0xFFFF).
#   Salida:  bytes. Ejemplos: cadena("ev01") = b'\x00\x04ev01';
#            cadena("") = b'\x00\x00'; cadena("MQTT") = b'\x00\x04MQTT'.
#   Errores: ValueError si el resultado pasa de 65535 bytes (solo con textos
#            enormes; los topicos del proyecto miden 20-30 bytes).
#   Efectos: ninguno. La usan: encode_connect, encode_publish,
#            encode_subscribe y encode_connect otra vez para usuario/clave.
def cadena(texto):
    # Cadena MQTT: 2 bytes de longitud + UTF-8.
    # Si ya viene como texto se codifica; si viene como bytes se respeta, asi
    # la misma funcion sirve para client_id, topicos y credenciales.
    if isinstance(texto, str):
        datos = texto.encode("utf-8")
    # Ya son bytes (payload binario o cadena pre-codificada): no se re-codifica,
    # porque hacerlo corromperia datos que no son texto.
    else:
        datos = texto
    # Un largo de mas de 2 bytes no entra en el prefijo; el broker cortaria la
    # cadena y el paquete quedaria corrupto. Mejor fallar aca.
    if len(datos) > 65535:
        raise ValueError("cadena MQTT demasiado larga")
    # Dos bytes de longitud en big-endian: primero el byte alto (>> 8),
    # despues el bajo (& 0xFF). Ejemplo: 300 -> 0x01 0x2C.
    return bytes([len(datos) >> 8, len(datos) & 0xFF]) + datos


# _paquete(tipo, cuerpo): arma el sobre comun a todos los paquetes.
#   Entrada: tipo = primer byte ya completo (tipo << 4 | flags), por ejemplo
#            0x10 (CONNECT) o 0x32 (PUBLISH QoS 1); cuerpo = bytes del cuerpo.
#   Salida:  bytes del paquete completo = primer byte + longitud + cuerpo.
#   Errores: ValueError heredado de longitud_restante si el cuerpo es enorme.
#   Efectos: ninguno. La usan TODOS los encode_* y por eso es la unica que
#            decide el formato exterior (primer byte y longitud).
#   Ejemplo: _paquete(0xC0, b"") = b'\xc0\x00' (un PINGREQ de 2 bytes).
def _paquete(tipo, cuerpo):
    # `tipo` ya viene con el nibble alto y los flags en el bajo.
    # El paquete es: primer byte + longitud variable + cuerpo.
    return bytes([tipo]) + longitud_restante(len(cuerpo)) + cuerpo


# encode_connect(...): arma el paquete de presentacion CONNECT (nivel 4 =
# MQTT 3.1.1). Es el primero que se manda y define identidad, credenciales y
# Last Will.
#   Entradas:
#     client_id  texto unico del nodo. Ejemplo: "ds8-ev01-00a1b2c3".
#     keepalive  segundos entre latidos (0..65535). Ejemplo: 30.
#     will_topic topico del Last Will, o None para no dejar testamento.
#                Ejemplo: "ds8/evcharge/ev01/status".
#     will_msg   carga del testamento (str o bytes). Ejemplo: "offline" o el
#                JSON '{"device": "ev01", "online": false}' (35 bytes).
#     will_qos   0, 1 o 2; se enmascara con 0x03 y se corre 3 bits.
#     will_retain True para que el broker conserve el ultimo testamento.
#     usuario / clave  credenciales o None/"" para no usarlas.
#     clean      True = pedir sesion limpia (olvidar suscripciones viejas).
#   Salida: bytes del CONNECT completo. Con el ejemplo real del proyecto:
#           94 bytes que empiezan con 0x10 0x5C.
#   Errores: ValueError de cadena() si algun texto pasa de 65535 bytes.
#   Efectos: ninguno (es pura). La usa MqttClient.conectar().
#   Ejemplo real: encode_connect("ds8-ev01-00a1b2c3", 30,
#                "ds8/evcharge/ev01/status", "offline") -> 66 bytes (0x10 0x40).
def encode_connect(client_id, keepalive=cfg.MQTT_KEEPALIVE_S, will_topic=None, will_msg=None,
                   will_qos=1, will_retain=True, usuario=None, clave=None,
                   clean=True):
    # Paquete CONNECT completo (protocolo MQTT 3.1.1, nivel 4).
    #
    # Flags de CONNECT (byte de flags):
    #   bit 1 (0x02) clean session
    #   bit 2 (0x04) will flag
    #   bits 3-4     will QoS (0..2), por eso qos << 3
    #   bit 5 (0x20) will retain
    #   bit 6 (0x40) password
    #   bit 7 (0x80) username
    # Conversion de cada mascara usada arriba:
    #   0x02 = 2 = 0000 0010  -> clean session
    #   0x04 = 4 = 0000 0100  -> hay Last Will
    #   0x20 = 32 = 0010 0000 -> el testamento se retiene
    #   0x40 = 64 = 0100 0000 -> hay contrasena
    #   0x80 = 128 = 1000 0000 -> hay usuario
    # Los flags son un solo byte: cada "si" enciende su bit sin apagar los
    # otros, y por eso se acumulan con |= y no con =.
    flags = 0
    # clean session casi siempre conviene: al reconectar no se arrastran
    # suscripciones viejas ni mensajes QoS 1 encolados de sesiones anteriores.
    if clean:
        flags |= 0x02
    # Solo se declara testamento si hay topico: el protocolo exige que will
    # flag, will topic y will message vayan juntos. El QoS se mete en los bits
    # 3..4 con (qos & 0x03) << 3: 1 << 3 = 8 = 0x08.
    if will_topic is not None:
        flags |= 0x04 | ((will_qos & 0x03) << 3)
        # Retener el testamento hace que el broker guarde "offline" y lo
        # entregue incluso a un cliente que se suscriba media hora despues.
        if will_retain:
            flags |= 0x20
    # Usuario y contrasena son opcionales e independientes: el broker publico
    # de HiveMQ no pide ninguno, por eso llegan como None y no se enciende
    # ningun bit. Si se configuran en config.py, se encienden 0x80 y 0x40.
    if usuario:
        flags |= 0x80
    # La contrasena solo se anuncia si hay usuario: MQTT 3.1.1 no admite
    # contrasena sin usuario, y el broker cerraria la conexion.
    if clave:
        flags |= 0x40

    # Encabezado variable = nombre del protocolo + nivel + flags + keepalive:
    #   cadena("MQTT") = 00 04 4D 51 54 54  (6 bytes)
    #   bytes([4, flags]): 4 = nivel 3.1.1, y el byte de flags calculado antes
    #   keepalive en 2 bytes big-endian: 30 -> 0x00 0x1E
    variable = cadena("MQTT") + bytes([4, flags]) + bytes(
        [keepalive >> 8, keepalive & 0xFF]
    )
    # El payload del CONNECT empieza siempre por el client_id: 2 bytes de largo
    # y el texto. Ejemplo: "ds8-ev01-00a1b2c3" (17) -> 00 11 + 17 bytes.
    payload = cadena(client_id)
    # Si hay testamento, el payload lleva su topico y su mensaje en ese orden.
    # El orden importa: el broker lee los campos en el orden en que los flags
    # los anunciaron, no por etiqueta.
    if will_topic is not None:
        payload += cadena(will_topic)
        # El mensaje del testamento no es una "cadena MQTT" con decode: es un
        # campo binario con 2 bytes de largo, por eso se codifica a UTF-8 a
        # mano y se agrega el largo igual que en cadena().
        if isinstance(will_msg, str):
            will_msg = will_msg.encode("utf-8")
        payload += bytes([len(will_msg) >> 8, len(will_msg) & 0xFF]) + will_msg
    # Usuario y contrasena van al final del payload, en ese orden, y solo si
    # sus bits quedaron encendidos mas arriba.
    if usuario:
        payload += cadena(usuario)
    # La contrasena tambien es una cadena MQTT (2 bytes de largo + UTF-8);
    # nunca se cifra a nivel MQTT: sin TLS viaja en claro.
    if clave:
        payload += cadena(clave)
    # Primer byte: CONNECT << 4 = 1 << 4 = 16 = 0x10. Los flags del CONNECT no
    # van en el primer byte (van dentro del encabezado variable), por eso no se
    # hace `| flags` aca.
    return _paquete(CONNECT << 4, variable + payload)


# encode_publish(...): arma un PUBLISH, el paquete que lleva datos.
#   Entradas:
#     topic     topico destino (str o bytes). Ejemplo:
#               "ds8/evcharge/ev01/events" (24 bytes).
#     payload   contenido: JSON ya serializado o bytes. Ejemplo:
#               '{"type":"boot"}' (15 bytes).
#     qos       0 (sin confirmacion) o 1 (con PUBACK). Rango 0..2; el proyecto
#               usa 0 para telemetria y 1 para eventos y comandos.
#     retain    True para que el broker conserve el ultimo valor del topico.
#     packet_id numero 1..65535, obligatorio si qos > 0.
#     dup       True si es una repeticion de un envio anterior.
#   Salida: bytes del PUBLISH. Ejemplo real: 45 bytes empezando 0x32 0x2B.
#   Errores: ValueError("QoS>0 requiere packet_id") si falta el id; ValueError
#            de cadena() si el topico es enorme.
#   Efectos: ninguno. La usan MqttClient.publicar() y network_runner al
#            vaciar la cola offline.
def encode_publish(topic, payload, qos=0, retain=False, packet_id=None,
                   dup=False):
    # Paquete PUBLISH. Para QoS > 0 exige identificador de paquete.
    # El payload casi siempre es un JSON ya convertido a texto: se codifica a
    # UTF-8 para contar bytes, no caracteres (un acento ocupa 2 bytes).
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    # Flags de PUBLISH:
    #   PUBLISH << 4     tipo 3 en el nibble alto
    #   (qos & 0x03) << 1  QoS en los bits 2..1
    #   bit 0 (0x01)     retain
    #   bit 3 (0x08)     DUP (paquete repetido)
    # Ejemplo: QoS 1 sin retain ni dup -> 0x30 | (1 << 1) = 0x30 | 0x02 = 0x32.
    # (qos & 0x03) recorta el QoS a 2 bits: el protocolo solo define 0, 1 y 2.
    tipo = (PUBLISH << 4) | ((qos & 0x03) << 1)
    # Retener: el broker guarda este payload como "ultimo valor" del topico.
    # Se usa en el estado online/offline, no en la telemetria.
    if retain:
        tipo |= 0x01
    # DUP: octavo bit del primer byte. Marca que este mensaje ya se habia
    # enviado (reenvio de QoS 1 tras una reconexion).
    if dup:
        tipo |= 0x08
    # El cuerpo empieza por el topico como cadena MQTT (2 bytes + texto).
    cuerpo = cadena(topic)
    # En QoS 1 y 2 el mensaje lleva numero de guia: 2 bytes big-endian DESPUES
    # del topico y ANTES del payload. Sin el, el broker no puede confirmar y el
    # PUBACK no vuelve.
    if qos > 0:
        # Sin packet_id el paquete es invalido: se avisa ahora y no se manda
        # nada, porque un PUBLISH QoS 1 sin id hace que el broker cierre.
        if packet_id is None:
            raise ValueError("QoS>0 requiere packet_id")
        cuerpo += bytes([packet_id >> 8, packet_id & 0xFF])
    # El payload va tal cual, sin prefijo de largo: el largo del paquete ya lo
    # dice la longitud restante y el topico+id ya se descontaron al leer.
    return _paquete(tipo, cuerpo + payload)


# encode_subscribe(packet_id, topicos): arma un SUBSCRIBE con uno o varios
# topicos y su QoS pedido.
#   Entradas: packet_id 1..65535; topicos = lista de tuplas
#             (topico, qos). Ejemplo: [("ds8/evcharge/ev01/cmd", 1)].
#   Salida: bytes (26 bytes para ese ejemplo, empiezan 0x82 0x1A).
#   Errores: ValueError de cadena() si un topico es enorme.
#   Efectos: ninguno. La usa MqttClient.suscribir().
#   Por que los 0x02 fijos del primer byte: MQTT 3.1.1 exige que los bits 0..3
#   del SUBSCRIBE sean exactamente 0010; con otros valores el broker cierra.
def encode_subscribe(packet_id, topicos):
    # SUSCRIBE con lista de (topico, qos).
    # Primero el packet_id: identifica esta suscripcion para emparejarla con
    # su SUBACK.
    cuerpo = bytes([packet_id >> 8, packet_id & 0xFF])
    # Cada topico se repite como (cadena MQTT + 1 byte de QoS). Un solo
    # SUBSCRIBE puede pedir varios canales y el broker contesta un SUBACK con
    # un codigo por cada uno.
    for topico, qos in topicos:
        cuerpo += cadena(topico) + bytes([qos & 0x03])
    # (SUBSCRIBE << 4) = 8 << 4 = 128 = 0x80; | 0x02 -> 0x82, el valor
    # obligatorio del primer byte.
    return _paquete((SUBSCRIBE << 4) | 0x02, cuerpo)


# encode_puback(packet_id): arma el acuse de un PUBLISH QoS 1 recibido.
#   Entrada: packet_id del PUBLISH que se confirma (1..65535).
#   Salida: bytes de 4 posiciones. Ejemplo: packet_id 7 -> 40 02 00 07.
#   Errores: ninguno.
#   Efectos: ninguno. La usa MqttClient._bucle_lectura() al recibir un
#            comando QoS 1: sin este ACK, el broker reenviaria el comando.
def encode_puback(packet_id):
    return _paquete(PUBACK << 4, bytes([packet_id >> 8, packet_id & 0xFF]))


# encode_pingreq(): arma el latido "segui vivo?".
#   Entradas: ninguna. Salida: los 2 bytes fijos C0 00 (cuerpo vacio, por eso
#   la longitud restante es 0x00).
#   Errores: ninguno. Efectos: ninguno.
#   La usa MqttClient._bucle_keepalive() cada keepalive/2 segundos.
def encode_pingreq():
    return _paquete(PINGREQ << 4, b"")


# encode_disconnect(): arma el cierre ordenado, tambien de 2 bytes (E0 00).
#   Entradas: ninguna. Salida: bytes E0 00.
#   Errores: ninguno. Efectos: ninguno.
#   Ojo: este cliente NO lo usa al cerrar (cerrar() solo corta el TCP). Si se
#   mandara un DISCONNECT, el broker publicaria el Last Will de inmediato en
#   lugar de esperar el timeout; se deja disponible para ese uso futuro.
def encode_disconnect():
    return _paquete(DISCONNECT << 4, b"")


# ---------------------------------------------------------------------------
# Decodificacion
# ---------------------------------------------------------------------------
# El camino inverso: leer bytes que llegan del broker y devolverlos como
# valores de Python. Todo lo de esta seccion es async porque espera red.

# _leer_longitud(lector): lee el campo variable de 1 a 4 bytes del encabezado.
#   Entrada: lector = StreamReader ya conectado (se lee 1 byte por vez).
#   Salida: entero con la cantidad de bytes del cuerpo. Ejemplo: bytes AC 02 ->
#           300.
#   Errores: ConnectionError si el socket devuelve vacio (conexion cerrada);
#            ValueError si aparecen 4 bytes y aun queda el bit 0x80 puesto (el
#            broker mando una longitud imposible).
#   Efectos: consume bytes del socket. La usan leer_paquete() y a traves de
#            ella toda la recepcion.
#   Por que multiplicador: el byte 0 aporta sus 7 bits tal cual (x1), el byte 1
#   vale 128 veces mas, el 2 vale 128^2 = 16384 y el 3 vale 128^3 = 2097152.
async def _leer_longitud(lector):
    # Peso del primer byte; se multiplica por 128 despues de cada byte leido.
    multiplicador = 1
    # Acumulador de la longitud: se van sumando los pedazos de 7 bits.
    valor = 0
    # El protocolo permite como maximo 4 bytes de longitud; si a los 4 sigue
    # el bit de continuacion, el paquete es invalido y no hay que seguir
    # esperando bytes que no existen.
    for _ in range(4):
        # Se lee exactamente 1 byte: la longitud no se puede leer de golpe
        # porque no se sabe de antemano cuantos bytes ocupa.
        byte = await lector.read(1)
        # read() vacio = el otro extremo cerro el TCP. Se avisa con
        # ConnectionError para que _bucle_lectura() marque la caida.
        if not byte:
            raise ConnectionError("conexion cerrada al leer longitud")
        b = byte[0]
        # Cada byte aporta 7 bits (b & 0x7F); el bit 0x80 dice si sigue otro.
        # multiplicador vale 1, 128, 128^2, 128^3.
        valor += (b & 0x7F) * multiplicador
        # Bit 7 en cero = este era el ultimo byte: la longitud esta completa.
        if not (b & 0x80):
            return valor
        # Sigue otro byte: su aporte pesa 128 veces mas que el anterior.
        multiplicador *= 128
    # Se leyeron 4 bytes y el bit de continuacion seguia encendido: el emisor
    # no respeta el maximo del protocolo.
    raise ValueError("longitud restante invalida")


# _leer_cadena(cuerpo, pos): saca una cadena (2 bytes de largo + UTF-8) de un
# cuerpo que ya esta en memoria.
#   Entradas: cuerpo = bytes completos del paquete; pos = indice donde empieza
#             la cadena (0 al principio del cuerpo).
#   Salida: tupla (texto, posicion_siguiente). Ejemplo: con
#           b'\x00\x04ev01...' y pos=0 -> ("ev01", 6): 2 de largo + 4 de texto.
#   Errores: ValueError("cadena truncada") si no alcanzan los bytes; el texto
#            se decodifica con "replace", asi que bytes raros no lanzan.
#   Efectos: ninguno (solo lee). La usan parse_publish() y, a traves de ella,
#            _bucle_lectura().
def _leer_cadena(cuerpo, pos):
    # Hacen falta al menos 2 bytes para el largo; si el paquete se corto, se
    # avisa antes de indexar fuera de rango.
    if pos + 2 > len(cuerpo):
        raise ValueError("cadena truncada")
    # Longitud de 2 bytes big-endian: byte alto << 8, OR byte bajo.
    # Ejemplo: 00 04 -> (0 << 8) | 4 = 4 bytes de texto a continuacion.
    largo = (cuerpo[pos] << 8) | cuerpo[pos + 1]
    inicio = pos + 2
    # El largo puede ser mentira (paquete corrupto): se verifica que el texto
    # quepa de verdad en el cuerpo antes de cortarlo.
    if inicio + largo > len(cuerpo):
        raise ValueError("cadena truncada")
    # "replace" cambia los bytes que no son UTF-8 valido por el caracter de
    # reemplazo en vez de lanzar; un topico raro no debe tumbar la recepcion.
    return cuerpo[inicio:inicio + largo].decode("utf-8", "replace"), inicio + largo


# leer_paquete(lector): lee UN paquete completo y lo separa en sus tres partes.
#   Entrada: lector = StreamReader conectado.
#   Salida: tupla (tipo, flags, cuerpo). Ejemplo: un PUBLISH QoS 1 llega como
#           (3, 2, b'\x00\x19ds8/...').
#   Errores: ConnectionError si el socket se cierra antes del primer byte o
#            en medio del cuerpo; ValueError de _leer_longitud.
#   Efectos: consume bytes del socket; puede quedar esperando (await) hasta que
#            llegue el paquete completo.
#   La usan: MqttClient.conectar (para el CONNACK) y _bucle_lectura (todo el
#            resto de la conversacion).
async def leer_paquete(lector):
    # Lee un paquete completo. Devuelve (tipo, flags, cuerpo).
    # Primero el primer byte: sin el no se sabe ni que paquete es.
    cabeza = await lector.read(1)
    # read() vacio = el broker cerro la conexion (timeout de keepalive, red
    # caida o DISCONNECT ajeno). Se propaga para que el bucle marque la caida.
    if not cabeza:
        raise ConnectionError("conexion cerrada")
    primero = cabeza[0]
    # Nibble alto = tipo (>> 4); nibble bajo = flags (& 0x0F).
    # Ejemplo: 0x32 >> 4 = 3 (PUBLISH); 0x32 & 0x0F = 2 (QoS 1).
    tipo = primero >> 4
    flags = primero & 0x0F
    # Cuanto mide el cuerpo; viene despues del primer byte.
    largo = await _leer_longitud(lector)
    # Se empieza con b"" (bytes vacios): bytes + bytes es barato y no muta
    # nada compartido, a diferencia de un bytearray que habria que reservar.
    cuerpo = b""
    # El cuerpo puede llegar partido en varios trozos TCP (sobre todo en WiFi):
    # se acumula hasta completar exactamente `largo` bytes.
    while len(cuerpo) < largo:
        # Se pide justo lo que falta: ni mas (se comeria el paquete siguiente)
        # ni menos (habria que volver a esperar).
        trozo = await lector.read(largo - len(cuerpo))
        # Un trozo vacio en medio del paquete significa conexion cortada: el
        # cuerpo quedaria incompleto y no se puede interpretar.
        if not trozo:
            raise ConnectionError("conexion cerrada durante el paquete")
        cuerpo += trozo
    return tipo, flags, cuerpo


# parse_publish(flags, cuerpo): interpreta un PUBLISH ya leido.
#   Entradas: flags = nibble bajo del primer byte (QoS, retain y dup);
#             cuerpo = bytes del cuerpo tal como los devolvio leer_paquete.
#   Salida: tupla (topico, payload, qos, retain, packet_id). Ejemplo:
#           ("ds8/evcharge/ev01/cmd", b'{"cmd":"start"}', 1, False, 9).
#           packet_id es None en QoS 0 (el paquete no lo lleva).
#   Errores: ValueError("PUBLISH sin identificador") si el QoS dice 1 y el
#            cuerpo no alcanza para los 2 bytes del id; ValueError("cadena
#            truncada") de _leer_cadena.
#   Efectos: ninguno. La usa _bucle_lectura() antes de llamar al callback
#            on_message del proyecto.
def parse_publish(flags, cuerpo):
    # Interpreta un PUBLISH recibido: (topico, payload, qos, retain, id).
    # QoS ocupa los bits 2..1: se baja con >> 1 y se enmascara con 0x03.
    # Retain es el bit 0.
    # Ejemplo: flags 0x02 -> qos = (2 >> 1) & 3 = 1; retain = 2 & 1 = 0.
    qos = (flags >> 1) & 0x03
    retain = bool(flags & 0x01)
    # El primer campo del cuerpo es el topico; pos queda apuntando al byte
    # siguiente (donde empieza el packet_id o el payload).
    topico, pos = _leer_cadena(cuerpo, 0)
    # En QoS 0 no hay numero de guia: se deja None para que el llamador sepa
    # que no debe responder con PUBACK.
    packet_id = None
    # Solo QoS 1 y 2 llevan los 2 bytes del id, justo despues del topico.
    if qos > 0:
        # Si el paquete dice QoS 1 pero no trae los 2 bytes del id, esta
        # corrupto: no se puede confirmar y hay que descartarlo con error.
        if pos + 2 > len(cuerpo):
            raise ValueError("PUBLISH sin identificador")
        # packet_id tambien es big-endian: alto << 8 | bajo.
        # Ejemplo: 00 09 -> (0 << 8) | 9 = 9.
        packet_id = (cuerpo[pos] << 8) | cuerpo[pos + 1]
        pos += 2
    # Lo que queda del cuerpo ES el payload: no lleva prefijo de largo, se
    # deduce de la longitud restante del paquete.
    return topico, cuerpo[pos:], qos, retain, packet_id


# parse_connack(cuerpo): interpreta la respuesta al CONNECT.
#   Entrada: cuerpo del CONNACK (2 bytes: flags de sesion + codigo).
#   Salida: tupla (sesion_presente, codigo). Ejemplo: (False, 0) = sesion
#           nueva y conexion aceptada.
#   Errores: ValueError("CONNACK invalido") si el cuerpo mide menos de 2 bytes
#           (el broker contesto algo que no es un CONNACK).
#   Efectos: ninguno. La usa MqttClient.conectar() para decidir si sigue.
def parse_connack(cuerpo):
    # Un CONNACK siempre mide 2 bytes; cualquier otra cosa es un broker que no
    # habla MQTT o un paquete desincronizado.
    if len(cuerpo) < 2:
        raise ValueError("CONNACK invalido")
    # Byte 0: flags de sesion; el bit 0 indica "session present".
    # Byte 1: codigo de retorno (0 = aceptado).
    # & 0x01 = 1 = 0000 0001 aislal el bit de "ya habia sesion"; bool() lo
    # convierte a True/False. Aqui se pide clean session, asi que lo normal es
    # False; el dato se devuelve pero el llamador lo ignora con _sesion.
    return bool(cuerpo[0] & 0x01), cuerpo[1]


# ---------------------------------------------------------------------------
# Cliente
# ---------------------------------------------------------------------------
# Hasta aca todo fue convertir bytes. A partir de aca hay estado, red y tareas
# en segundo plano: es la parte "impura" del modulo.

# MqttClient: mantiene UNA sesion MQTT viva y ofrece las operaciones que usa el
# proyecto: conectar, suscribir, publicar, cerrar.
#   Atributos publicos:
#     conectado  bool, True mientras el socket y los bucles esten sanos.
#     on_message  callback(opciones) que se llama con cada PUBLISH recibido.
#                 Ejemplo: app.py lo apunta a CommandService.on_mqtt_message.
#     on_conectado  callback() sin argumentos que se dispara al terminar el
#                 CONNECT (aqui no se usa, queda para el panel).
#     ultimo_ping  contador de PINGREQ seguidos sin PINGRESP; el keepalive lo
#                 pone en 0 cuando llega la respuesta.
#     publicados / recibidos  contadores de mensajes, solo para diagnostico.
#   Efectos: abre un socket TCP, lanza 2 tareas asyncio y escribe en la red.
#   Errores: los metodos lanzan ConnectionError si no hay conexion.
class MqttClient:
    # Cliente MQTT asincrono con Last Will y QoS 1.

    # __init__: guarda la configuracion y crea el estado interno, pero NO
    # conecta nada (eso lo hace conectar()).
    #   Entradas: host texto ("broker.hivemq.com"); port 1..65535 (1883);
    #     client_id texto unico; keepalive segundos (30); tls bool (False en
    #     Wokwi); usuario y clave ("" = sin autenticacion); log = funcion de
    #     una linea que imprime el proyecto, o None; timeout_ack_s segundos de
    #     espera de PUBACK/SUBACK (5.0).
    #   Salida: el objeto, sin red todavia.
    #   Efectos: crea un asyncio.Lock y un asyncio.Event (objetos en RAM, sin
    #     tocar hardware). La llama app.py una vez al arrancar.
    def __init__(self, host, port=cfg.MQTT_PORT, client_id="evcharge",
                 keepalive=cfg.MQTT_KEEPALIVE_S,
                 tls=False, usuario="", clave="", log=None,
                 timeout_ack_s=cfg.MQTT_ACK_TIMEOUT_S, ca=None):
        self.host = host
        self.port = port
        self.client_id = client_id
        # `keepalive or cfg.MQTT_KEEPALIVE_S`: si llega 0 o None se usa el
        # valor de config.py. Ojo: 0 es un valor valido en MQTT (= sin latido);
        # este modulo lo trata como "usa el default", y por eso para desactivar
        # el keepalive hay que pasar un valor que no sea 0 y no crear el bucle.
        self.keepalive = keepalive or cfg.MQTT_KEEPALIVE_S
        self.tls = tls
        # ca: certificado raiz en DER (bytes) para validar al broker. Con TLS
        # y sin CA no se conecta: preferimos no conectar a conectar a ciegas.
        self.ca = ca
        self.usuario = usuario
        self.clave = clave
        self.timeout_ack_s = timeout_ack_s
        # Sin logger se usa una funcion vacia: asi cada llamada a self._log(...)
        # no necesita preguntar "hay logger?" en cada linea.
        self._log = log or (lambda mensaje: None)

        # Bandera de sesion sana. La ponen en True conectar() y en False los
        # bucles y cerrar().
        self.conectado = False
        # Callbacks: None hasta que app.py los asigne.
        self.on_message = None
        self.on_conectado = None

        # _lector/_escritor: extremos de la conexion TCP; None si no hay.
        self._lector = None
        self._escritor = None
        # _lock: candado que evita que dos corrutinas escriban a la vez en el
        # mismo stream (un write entreverado produciria un paquete corrupto).
        self._lock = asyncio.Lock()
        # _id: ultimo packet_id usado; arranca en 0 y el primero sera 1.
        self._id = 0
        # _acks: diccionario de esperas en curso. Clave = packet_id (QoS 1) o
        # ("sub", packet_id) (suscripcion); valor = asyncio.Event que se
        # enciende cuando llega el ACK correspondiente.
        self._acks = {}
        # _tareas: las dos corrutinas de fondo (lectura y keepalive), para
        # poder cancelarlas al cerrar.
        self._tareas = []
        # _caida: evento que se enciende cuando se pierde la conexion; sirve
        # para que network_runner sepa cuando reconectar.
        self._caida = asyncio.Event()
        # Contadores de diagnostico.
        self.ultimo_ping = 0
        self.publicados = 0
        self.recibidos = 0

    # -- utilidades --------------------------------------------------------
    # _siguiente_id(): entrega el proximo packet_id valido.
    #   Entradas: ninguna. Salida: entero 1..65535.
    #   Errores: ninguno. Efectos: modifica self._id (contador interno).
    #   Por que 1..65535: el campo tiene 2 bytes y el 0 esta reservado por el
    #   protocolo, asi que al pasar de 65535 se vuelve a 1 (se reutilizan ids).
    #   La usan suscribir() y publicar() (solo en QoS > 0).
    def _siguiente_id(self):
        self._id += 1
        # 65535 = 0xFFFF es el maximo de 2 bytes; con 65536 el campo no entra.
        # Se reinicia en 1 (nunca en 0, que es un id invalido) y se reciclan
        # numeros que ya no estan en _acks.
        if self._id > 65535:
            self._id = 1
        return self._id

    # _enviar(datos): escribe bytes en el socket con exclusion mutua.
    #   Entrada: datos = bytes de un paquete ya codificado.
    #   Salida: cantidad de bytes escritos (int).
    #   Errores: ConnectionError("sin conexion MQTT") si no hay escritor;
    #            OSError del sistema si el TCP se corto.
    #   Efectos: escribe en la red y hace await del drain (vacia el buffer).
    #   La usan conectar, suscribir, publicar y los dos bucles.
    async def _enviar(self, datos):
        # Sin escritor no hay a donde mandar: se avisa antes de tocar el lock,
        # asi el llamador recibe un error claro en vez de un AttributeError.
        if self._escritor is None:
            raise ConnectionError("sin conexion MQTT")
        # El candado se toma con `async with`: si otra corrutina esta
        # escribiendo, esta espera su turno en vez de entreverar bytes.
        async with self._lock:
            self._escritor.write(datos)
            # drain() espera a que el buffer de salida se vacie hacia la red;
            # sin el, en MicroPython la memoria del buffer crece sin control.
            await self._escritor.drain()
        return len(datos)

    # -- ciclo de vida -----------------------------------------------------
    # conectar(will_topic, will_msg): abre el socket, manda CONNECT y espera
    # el CONNACK.
    #   Entradas: will_topic topico del Last Will o None; will_msg su payload
    #     (por defecto "offline"; network_runner manda un JSON con
    #     online=false).
    #   Salida: True si el broker acepto. Nunca devuelve False: si algo falla,
    #     lanza.
    #   Errores: OSError de red, asyncio.TimeoutError si no llega el CONNACK
    #     en cfg.MQTT_CONNECT_TIMEOUT_S (10 s), ConnectionError si llega otro
    #     paquete o si el CONNACK trae codigo distinto de 0.
    #   Efectos: abre el socket, escribe en la red, lanza las tareas de lectura
    #     y keepalive, deja self.conectado = True y dispara on_conectado.
    #   La usa conectar_con_reintentos() y, a traves de ella, network_runner.
    async def conectar(self, will_topic=None, will_msg=None):
        # Abre el socket, envia CONNECT y espera el CONNACK.
        # Dos caminos segun TLS: el proyecto usa TLS (8883) con el certificado
        # validado; el camino en claro (1883) queda para depurar.
        if self.tls:
            # El import va dentro de la rama para no cargar ssl en la Pico
            # cuando no se usa TLS: en MicroPython cada modulo ocupa RAM.
            import ssl as _ssl

            # TLS sin CA seria cifrar sin saber con quien se habla: no se conecta.
            if not self.ca:
                raise ConnectionError("TLS sin CA: no se puede validar al broker")
            # El saludo TLS pide de golpe unos 40 KB contiguos de RAM. Tras un
            # rato de uso la memoria queda en pedacitos y el saludo puede
            # fallar por falta de memoria (ENOMEM) aunque sobre en total; se
            # junta antes de pedirla.
            gc.collect()
            contexto = _ssl.SSLContext(_ssl.PROTOCOL_TLS_CLIENT)
            # CERT_REQUIRED: el broker tiene que presentar un certificado
            # firmado por nuestra CA; si no, el saludo TLS falla y no se
            # manda ni un byte de MQTT.
            contexto.verify_mode = _ssl.CERT_REQUIRED
            contexto.load_verify_locations(cadata=self.ca)
            # server_hostname hace dos cosas: le dice al broker que
            # certificado queremos (SNI) y obliga a que el certificado sea
            # para ese nombre. Un servidor con un certificado valido pero de
            # otro sitio tambien se rechaza.
            self._lector, self._escritor = await asyncio.open_connection(
                self.host, self.port, ssl=contexto, server_hostname=self.host
            )
        # Camino en claro: TCP plano. open_connection devuelve el par
        # (lector, escritor) listo para usar.
        else:
            self._lector, self._escritor = await asyncio.open_connection(
                self.host, self.port
            )

        # El saludo. El QoS y el retain del testamento van fijos en 1 y True:
        # el proyecto quiere que el "offline" se entregue si o si y quede
        # guardado en el topico de estado.
        # `self.usuario or None`: config.py guarda "" cuando no hay
        # credenciales, y encode_connect espera None para no encender el bit.
        saludo = encode_connect(
            self.client_id, self.keepalive, will_topic, will_msg,
            will_qos=1, will_retain=True,
            usuario=self.usuario or None, clave=self.clave or None,
        )
        await self._enviar(saludo)

        # El broker tiene que contestar con CONNACK; si no lo hace en 10 s, el
        # host esta mal, el puerto esta filtrado o el broker esta caido.
        # wait_for envuelve la lectura y le pone plazo.
        try:
            tipo, _flags, cuerpo = await asyncio.wait_for(
                leer_paquete(self._lector), cfg.MQTT_CONNECT_TIMEOUT_S
            )
        # Cualquier fallo al esperar el CONNACK deja el socket abierto: se
        # cierra antes de re-lanzar para no filtrar conexiones en cada
        # reintento (cada 2, 4, 8... segundos).
        except Exception:
            await self.cerrar()
            raise

        # Si el primer paquete no es CONNACK, algo habla otro protocolo (o el
        # broker mando otra cosa): no se puede seguir.
        if tipo != CONNACK:
            await self.cerrar()
            raise ConnectionError("se esperaba CONNACK y llego %d" % tipo)
        # Codigo 0 = aceptado. Los codigos 1..5 son rechazos (version de
        # protocolo, client_id invalido, no autorizado...).
        _sesion, codigo = parse_connack(cuerpo)
        # Cualquier codigo distinto de 0 es un rechazo explicito del broker:
        # reintentar en el acto no sirve, pero se informa para que el log diga
        # el motivo y network_runner decida.
        if codigo != 0:
            await self.cerrar()
            raise ConnectionError("CONNACK rechazado (codigo %d)" % codigo)

        # A partir de aca la sesion esta viva.
        self.conectado = True
        # Se apaga la bandera de caida que hubiera quedado encendida de la
        # conexion anterior; si no, esperar_caida() volveria de inmediato.
        self._caida.clear()
        # Tarea de fondo que lee todo lo que llega (PUBLISH, PUBACK, SUBACK,
        # PINGRESP).
        self._tareas = [asyncio.create_task(self._bucle_lectura())]
        # Con keepalive > 0 se agrega la tarea del latido. Si es 0, no se crea:
        # sin latido, una conexion muerta tarda mucho en detectarse.
        if self.keepalive:
            self._tareas.append(asyncio.create_task(self._bucle_keepalive()))
        # Aviso opcional al resto del programa (aqui no se usa).
        if self.on_conectado:
            self.on_conectado()
        # El mensaje dice si el canal va cifrado: con TLS, llegar hasta aqui
        # ya prueba que el certificado del broker se valido (si no, el saludo
        # TLS habria fallado antes del CONNECT).
        modo = "con TLS (certificado verificado)" if self.tls else "SIN cifrar"
        self._log("MQTT conectado %s a %s:%d" % (modo, self.host, self.port))
        return True

    # cerrar(): apaga la sesion y deja el objeto listo para reconectar.
    #   Entradas: ninguna. Salida: ninguna.
    #   Errores: no propaga nada; los fallos al cerrar el socket se ignoran.
    #   Efectos: cancela las tareas de fondo, cierra el TCP, pone
    #     self.conectado = False y enciende _caida (despierta a quien espere).
    #   La usan conectar() ante un error y network_runner al reconectar.
    async def cerrar(self):
        # Cierra la conexion y detiene las tareas internas.
        self.conectado = False
        # Cancelar primero las tareas: si se cerrara el socket antes, la tarea
        # de lectura se despertaria con un error confuso en vez de una
        # cancelacion limpia.
        for tarea in self._tareas:
            tarea.cancel()
        self._tareas = []
        # Se guardan las referencias y se limpian los atributos ANTES de
        # cerrar: asi cualquier corrutina que llame a _enviar mientras tanto
        # recibe "sin conexion" en vez de escribir en un socket cerrado.
        escritor = self._escritor
        self._escritor = None
        self._lector = None
        # Puede no haber conexion (cerrar() dos veces, o error antes de
        # abrir): en ese caso no hay nada que cerrar.
        if escritor is not None:
            # close() solo marca el cierre; el error de red, si lo hay, no
            # interesa en este punto y no debe tapar el error original.
            try:
                escritor.close()
            # Un fallo al marcar el cierre no cambia nada: el socket ya se va a
            # descartar, asi que se ignora a proposito (no hay nada que hacer).
            except Exception:  # noqa: BLE001
                pass
            # wait_closed() espera el cierre efectivo del TCP para liberar el
            # socket de verdad antes de reintentar. Si el otro extremo ya
            # corto, puede fallar: se ignora por el mismo motivo.
            try:
                await escritor.wait_closed()
            # El otro extremo pudo cortar antes (RST): el socket igual queda
            # liberado, por eso no se propaga el error.
            except Exception:  # noqa: BLE001
                pass
        # Se avisa la caida: quien este en esperar_caida() se despierta y
        # network_runner vuelve a intentar conectar.
        self._caida.set()

    # esperar_caida(): se queda esperando hasta que la sesion se pierda.
    #   Entradas: ninguna. Salida: ninguna (vuelve cuando _caida esta puesto).
    #   Errores: ninguno. Efectos: bloquea la corrutina (sin gastar CPU) hasta
    #     que cerrar() o un bucle enciendan el evento.
    #   La usa network_runner para dormir hasta la proxima reconexion.
    async def esperar_caida(self):
        # Se bloquea hasta que la conexion se pierda.
        await self._caida.wait()

    # -- operaciones -------------------------------------------------------
    # suscribir(topicos): pide al broker una o varias suscripciones y espera
    # el SUBACK.
    #   Entradas: topicos = lista de (topico, qos). Ejemplo:
    #     [("ds8/evcharge/ev01/cmd", 1)].
    #   Salida: True si llego el SUBACK; False si vencio el plazo.
    #   Errores: ConnectionError si no hay conexion.
    #   Efectos: consume un packet_id, escribe en la red, espera hasta
    #     timeout_ack_s (5 s) y limpia su entrada de _acks.
    #   La usa conectar_con_reintentos() justo despues del CONNECT.
    async def suscribir(self, topicos):
        # Suscribirse sin conexion no tiene sentido: el broker no esta.
        if not self.conectado:
            raise ConnectionError("sin conexion MQTT")
        # Un packet_id nuevo identifica esta suscripcion frente a su SUBACK.
        packet_id = self._siguiente_id()
        # Evento que se encendera cuando _bucle_lectura vea el SUBACK con este
        # mismo packet_id.
        evento = asyncio.Event()
        # La clave ("sub", id) distingue los SUBACK de los PUBACK, que usan el
        # id solo: los dos espacios de numeros son independientes.
        self._acks[("sub", packet_id)] = evento
        await self._enviar(encode_subscribe(packet_id, topicos))
        # Se espera el SUBACK con plazo: si el broker no contesta, no se debe
        # dejar la corrutina colgada para siempre.
        try:
            await asyncio.wait_for(evento.wait(), self.timeout_ack_s)
        # Plazo vencido: se registra y se devuelve False (no se lanza) porque
        # una suscripcion lenta no debe abortar todo el arranque de la red.
        except asyncio.TimeoutError:
            self._log("sin SUBACK para %s" % str(topicos))
            return False
        # Pase lo que pase, la entrada de _acks se borra: si quedara, el
        # diccionario creceria sin limite y un SUBACK tardio despertaria un
        # evento que ya nadie espera.
        finally:
            self._acks.pop(("sub", packet_id), None)
        return True

    # publicar(topic, payload, qos, retain): manda un mensaje y, en QoS 1,
    # espera el PUBACK.
    #   Entradas: topic texto; payload str o bytes (app.py ya manda el JSON
    #     serializado); qos 0 o 1; retain bool.
    #   Salida: True si salio (y en QoS 1 si lo confirmaron); False si vencio
    #     el plazo del PUBACK.
    #   Errores: ConnectionError si no hay conexion.
    #   Efectos: escribe en la red, incrementa self.publicados, consume un
    #     packet_id en QoS 1 y espera hasta timeout_ack_s.
    #   La usan app._safe_publish, network_runner (cola offline) y el heartbeat.
    async def publicar(self, topic, payload, qos=0, retain=False):
        # Publica y, en QoS 1, espera el PUBACK.
        # Sin conexion se avisa con excepcion: el llamador (app) decide
        # guardar en la cola offline.
        if not self.conectado:
            raise ConnectionError("sin conexion MQTT")
        # QoS 0 no lleva id (nadie va a confirmar); QoS 1 si lo necesita.
        packet_id = self._siguiente_id() if qos > 0 else None
        evento = None
        # En QoS 1 se registra la espera ANTES de enviar: el PUBACK puede
        # llegar mientras la corrutina todavia esta en el await del envio.
        if qos > 0:
            evento = asyncio.Event()
            self._acks[packet_id] = evento
        await self._enviar(encode_publish(topic, payload, qos, retain, packet_id))
        # Contador de diagnostico: cuenta intentos, no confirmaciones.
        self.publicados += 1
        # Solo QoS 1 espera recibo; en QoS 0 se considera entregado al salir
        # del socket (si se pierde, la proxima muestra lo reemplaza).
        if qos > 0:
            # Plazo para el PUBACK. Si vence se devuelve False y app.py guarda
            # el mensaje en la cola offline para reenviarlo al reconectar.
            try:
                await asyncio.wait_for(evento.wait(), self.timeout_ack_s)
            # Sin confirmacion: se registra y se informa False. No se reintenta
            # aca para no duplicar el mensaje en el broker (QoS 1 ya admite
            # duplicados, pero la cola offline los controla mejor).
            except asyncio.TimeoutError:
                self._log("sin PUBACK para %s" % topic)
                return False
            # Siempre se limpia la entrada, haya ACK o no, para que _acks no
            # crezca ni despierten eventos huerfanos.
            finally:
                self._acks.pop(packet_id, None)
        return True

    # -- tareas internas ---------------------------------------------------
    # _bucle_lectura(): corre en segundo plano y atiende TODO lo que llega del
    # broker mientras la conexion este viva.
    #   Entradas: ninguna (usa self._lector y self._acks).
    #   Salida: ninguna; termina cuando la conexion se cae o se cancela.
    #   Errores: no propaga nada (los atrapa y los registra) salvo la
    #     cancelacion, que se re-lanza.
    #   Efectos: lee el socket, responde PUBACK de los PUBLISH QoS 1, despierta
    #     las esperas de _acks, llama a self.on_message y, al terminar, marca
    #     self.conectado = False y enciende _caida.
    #   La lanza conectar() con create_task.
    async def _bucle_lectura(self):
        # Todo el bucle va en try: cualquier corte de red debe terminar en el
        # finally, que avisa la caida.
        try:
            # Mientras la sesion este sana se sigue leyendo. Si cerrar() pone
            # conectado en False, la condicion falla y el bucle sale solo.
            while self.conectado:
                tipo, flags, cuerpo = await leer_paquete(self._lector)
                # El caso mas frecuente: un mensaje del broker (los comandos
                # que llegan a ds8/evcharge/ev01/cmd).
                if tipo == PUBLISH:
                    topico, payload, qos, retain, packet_id = parse_publish(
                        flags, cuerpo
                    )
                    self.recibidos += 1
                    # En QoS 1 el broker espera el PUBACK; si no se manda, lo
                    # reenviaria una y otra vez (y el comando se ejecutaria dos
                    # veces). Se confirma ANTES de ejecutar el comando, que es
                    # lo que pide el protocolo: el ACK es de recepcion.
                    if qos == 1 and packet_id is not None:
                        await self._enviar(encode_puback(packet_id))
                    # El callback del proyecto (CommandService) procesa el
                    # comando. Se llama al final para que un comando lento no
                    # retrase el ACK.
                    if self.on_message:
                        self.on_message(topico, payload, qos, retain)
                # Confirmacion de un PUBLISH nuestro: se despierta la espera
                # de publicar() con ese packet_id.
                elif tipo == PUBACK:
                    packet_id = (cuerpo[0] << 8) | cuerpo[1]
                    evento = self._acks.get(packet_id)
                    # Puede no haber evento: el PUBACK llego despues del
                    # timeout y publicar() ya borro su entrada. Se ignora.
                    if evento is not None:
                        evento.set()
                # Confirmacion de una suscripcion: se busca con la clave
                # ("sub", id) para no confundirla con un PUBACK del mismo id.
                elif tipo == SUBACK:
                    packet_id = (cuerpo[0] << 8) | cuerpo[1]
                    evento = self._acks.get(("sub", packet_id))
                    # Igual que arriba: si ya vencio el plazo, no hay a quien
                    # avisar.
                    if evento is not None:
                        evento.set()
                # Respuesta al latido: se reinicia el contador de PINGREQ sin
                # respuesta, que es lo que evita declarar la caida.
                elif tipo == PINGRESP:
                    self.ultimo_ping = 0
        # La cancelacion (cerrar(), apagon) NO es un error de red: se re-lanza
        # para que asyncio sepa que la tarea termino por cancelacion.
        except _CANCELADO:
            raise
        # Cualquier otro fallo (socket cerrado, timeout, paquete corrupto) se
        # registra y se sigue: la caida se comunica por el finally.
        except Exception as exc:  # noqa: BLE001
            self._log("lectura MQTT interrumpida: %s" % exc)
        # Pase lo que pase, la sesion queda marcada como caida para que
        # network_runner reconecte.
        finally:
            self.conectado = False
            self._caida.set()

    # _bucle_keepalive(): manda PINGREQ cada keepalive/2 segundos y vigila que
    # el broker conteste con PINGRESP.
    #   Entradas: ninguna (usa self.keepalive y self.ultimo_ping).
    #   Salida: ninguna; termina al cancelarse, al caer la conexion o al
    #     superar cfg.MQTT_KEEPALIVE_FAIL (3) latidos sin respuesta.
    #   Errores: no propaga (los registra); la cancelacion se re-lanza.
    #   Efectos: escribe en la red, incrementa ultimo_ping y puede marcar la
    #     sesion como caida (_caida.set()).
    #   La lanza conectar() con create_task si keepalive > 0.
    async def _bucle_keepalive(self):
        # Se late a la MITAD del keepalive: asi hay margen para que la
        # respuesta llegue antes de que el broker (que corta al doble del
        # keepalive) nos considere muertos. Con 30 s, se late cada 15 s.
        # max(1.0, ...) evita un intervalo 0 que giraria el bucle sin dormir.
        intervalo = max(1.0, self.keepalive / 2.0)
        # El try cubre todo el bucle: un error de red no debe dejar la tarea
        # sin avisar de la caida.
        try:
            # Mientras la sesion este viva se sigue latiendo.
            while self.conectado:
                # Dormir es lo que hace que este bucle no consuma CPU.
                await asyncio.sleep(intervalo)
                # El sleep pudo durar mas que la conexion: si cerrar() actuo
                # mientras dormiamos, se sale sin intentar escribir.
                if not self.conectado:
                    return
                await self._enviar(encode_pingreq())
                # Un PINGREQ mas pendiente de respuesta. El contador lo pone a
                # 0 la tarea de lectura cuando llega el PINGRESP.
                self.ultimo_ping += 1
                # Umbral de fallo: 3 latidos seguidos sin respuesta significa
                # que el broker no nos escucha (red muerta, no solo lenta). Se
                # declara la caida en vez de esperar el timeout del broker.
                if self.ultimo_ping > cfg.MQTT_KEEPALIVE_FAIL:
                    self._log("keepalive sin respuesta")
                    self.conectado = False
                    # Se avisa para que network_runner reconecte.
                    self._caida.set()
                    return
        # Cancelacion (cierre normal o apagon): se re-lanza, no es un error.
        except _CANCELADO:
            raise
        # Cualquier otro fallo del socket se registra y se avisa la caida para
        # que la reconexion ocurra.
        except Exception as exc:  # noqa: BLE001
            self._log("keepalive interrumpido: %s" % exc)
            self._caida.set()


# conectar_con_reintentos(cliente, topicos, ...): el "encargado de turno" de
# la conexion: intenta conectar y suscribir, y si falla espera cada vez mas.
#   Entradas:
#     cliente    un MqttClient ya construido.
#     topicos    lista de (topico, qos) a suscribir; [] o None = solo conectar.
#                Ejemplo: [(cfg.T_CMD, 1)].
#     will_topic topico del Last Will (cfg.T_STATUS) o None.
#     will_msg   payload del testamento ("offline" por defecto; el proyecto
#                manda {"device": "ev01", "online": false}).
#     minimo_s   primera espera en segundos (2). maximo_s tope de la espera
#                (60).
#     log        funcion de una linea para informar, o None.
#     intentos   cuantos intentos hacer; None = infinitos.
#   Salida: True si conecto (y suscribio); False si se agotaron los intentos.
#   Errores: propaga la cancelacion; cualquier otro error de un intento se
#     registra y se reintenta.
#   Efectos: abre y cierra sockets, duerme (hasta 60 s por vuelta) y escribe
#     en el log. Lo llama network_runner.run().
#   Ejemplo real: conectar_con_reintentos(app.mqtt, [(cfg.T_CMD, 1)],
#     will_topic=cfg.T_STATUS, will_msg='{"device":"ev01","online":false}',
#     intentos=cfg.MQTT_CONNECT_ATTEMPTS) -> True tras 1 o 2 vueltas.
async def conectar_con_reintentos(cliente, topicos, will_topic=None,
                                  will_msg="offline",
                                  minimo_s=cfg.MQTT_RETRY_MIN_S,
                                  maximo_s=cfg.MQTT_RETRY_MAX_S,
                                  log=None, intentos=None):
    # Conecta y suscribe con backoff exponencial.
    # Sin logger se usa uno vacio para no preguntar en cada vuelta.
    log = log or (lambda mensaje: None)
    # Primera espera: 2 s. Despues se duplica hasta el tope de 60 s.
    espera = minimo_s
    # Cuantos intentos se llevan hechos (empieza en 0 y se incrementa antes de
    # cada intento, asi el log y el limite cuentan desde 1).
    cuenta = 0
    # Con intentos=None la condicion es siempre verdadera (reintenta para
    # siempre); con un numero, se corta al alcanzarlo.
    while intentos is None or cuenta < intentos:
        cuenta += 1
        # Un intento completo: conectar y, si sale bien, suscribir. Cualquier
        # fallo cae en el except y se reprograma la espera.
        try:
            await cliente.conectar(will_topic, will_msg)
            # Suscribir es parte del "estar listo": sin la suscripcion al
            # topico de comandos el nodo queda sordo, asi que si falla cuenta
            # como intento fallido.
            if topicos:
                await cliente.suscribir(topicos)
            return True
        # Cancelacion (apagon ordenado): no es un fallo de red y no se
        # reintenta; se propaga hacia arriba.
        except _CANCELADO:
            raise
        # Fallo de red o rechazo del broker: se informa con el motivo y se
        # duerme `espera` segundos antes de volver a probar. Se atrapa Exception
        # completo porque los errores de socket en MicroPython no siempre son
        # OSError: puede ser OSError, ConnectionError, TimeoutError o ValueError
        # de un CONNACK invalido.
        except Exception as exc:  # noqa: BLE001
            log("conexion MQTT fallida (%s %s); reintento en %ds"
                % (type(exc).__name__, exc, espera))
            await asyncio.sleep(espera)
            # Backoff exponencial: 2, 4, 8, 16, 32, 60, 60... El min() evita
            # pasarse del tope y martillar al broker cada hora.
            espera = min(maximo_s, espera * 2)
    # Se agotaron los intentos: se informa False para que network_runner haga
    # su pausa larga (MQTT_RETRY_PAUSE_S) y empiece el ciclo de nuevo.
    return False
