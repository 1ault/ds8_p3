# Módulo `mqtt_client.py` — codificador MQTT 3.1.1 y cliente asíncrono

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí, con analogía y un valor real del proyecto.
> Archivo comentado: [`firmware/mqtt_client.py`](../../firmware/mqtt_client.py)
> Vecinos: [`main.md`](main.md), [`lcd_i2c.md`](lcd_i2c.md)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes](#5-constantes)
6. [Clases y funciones](#6-clases-y-funciones)
7. [Hardware y protocolo](#7-hardware-y-protocolo)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

El nodo EV SmartCharge mide potencias y decide cuánta energía entregar al
vehículo. Todo eso ocurre en la Pico W, pero alguien tiene que enterarse desde
afuera: el panel del operador y la base de datos de la nube. Y al revés: el
operador tiene que poder mandar comandos (`start`, `stop`, `set_limit`) al nodo.

En MicroPython no existe un cliente MQTT instalable (no hay `pip`), así que el
proyecto lo escribe a mano. Este módulo hace dos trabajos bien separados:

1. **Traducir** entre ideas y bytes: "conectar con este nombre" → una lista de
   94 bytes; "llegaron estos bytes" → `("start", qos 1)`.
2. **Mantener viva la conversación**: abrir el socket, saludar, suscribirse,
   publicar, confirmar entregas, latir cada 15 s y reconectar con paciencia
   cuando la red falla.

- **Qué recibe:** el `host` y `port` del broker, un `client_id` único, el
  tópico del *Last Will*, y textos/JSON de los otros módulos.
- **Qué devuelve:** paquetes codificados (`bytes`) o datos ya interpretados
  (tópico, payload, QoS, `packet_id`); los métodos de red devuelven `True`/
  `False` según hubo confirmación.
- **Quién lo llama:** `app.py` construye un `MqttClient` y le engancha
  `on_message`; `network_runner.py` llama a `conectar_con_reintentos`, a
  `publicar` (telemetría, eventos, cola offline) y a `esperar_caida`.
- **Qué pasa si falla:** nada eléctrico se detiene. La telemetría y los eventos
  se guardan en la cola de flash (`storage.py`) y se reenvían al reconectar. Si
  el nodo desaparece sin despedirse, el broker publica el *Last Will*
  `{"device":"ev01","online":false}` en el tópico de estado y el panel marca el
  nodo como caído. El último recurso de seguridad es local: el relé y la FSM,
  no la red.

## 2. Analogía cotidiana

Es una oficina de correos con un cartero aplicado. El cartero tiene una libreta
donde cada envío lleva su número de guía; los envíos normales (QoS 0) los deja
en el buzón y se olvida, pero los **certificados** (QoS 1) no los tacha hasta
que le firman el recibo. Cada quince segundos toca el timbre del mostrador para
comprobar que la oficina sigue abierta; si toca tres veces y nadie contesta,
anota "se cayó la oficina", deja dicho que hoy no trabajó (el testamento que
había registrado al presentarse) y espera afuera: 2 s, 4 s, 8 s… hasta un
minuto entre intentos, para no volver loco al de la puerta.

## 3. Glosario

| Término | Definición | Analogía | Ejemplo real |
|---|---|---|---|
| MQTT | Protocolo de mensajes publicar/suscribir sobre TCP | Tablero de anuncios por canales | todo este módulo |
| Broker | Servidor que recibe y reparte los mensajes | Oficina de correos | `broker.hivemq.com:1883` |
| Tópico | Canal con nombre y barras | Dirección de un casillero | `ds8/evcharge/ev01/cmd` |
| Publicar / suscribir | Mandar / pedir que te avisen | Pegar un aviso / anotarse en la lista | nodo publica, panel se suscribe |
| QoS | Calidad de entrega: 0 = a lo sumo una vez, 1 = al menos una vez | Carta simple / certificada | telemetría 0, eventos 1 |
| ACK | Acuse de recibo | Firmar el remito | `PUBACK` con id 7 |
| `packet_id` | Número 1..65535 que etiqueta un envío QoS 1 | Número de guía | 7 |
| Last Will | Mensaje que el broker publica si el nodo se cae sin despedirse | "Si no vuelvo, avisá" | `online:false` |
| Retain | El broker guarda el último valor del tópico | Última foto pegada en la puerta | estado `online` |
| DUP | Marca de paquete repetido | Sello de "segunda entrega" | bit `0x08` |
| keepalive | Latido periódico para probar que el otro está vivo | Tocar el timbre | 30 s |
| PINGREQ / PINGRESP | El latido y su respuesta, 2 bytes cada uno | "¿hola?" / "hola" | `C0 00` / `D0 00` |
| Backoff exponencial | Esperar el doble en cada reintento | Insistir en una llamada | 2, 4, 8… 60 s |
| Byte | 8 bits (0..255) | Palabra de 8 letras | `0x5C` = 92 |
| Bit | Un 0 o un 1 | Interruptor | bit `0x80` de continuación |
| Nibble | 4 bits (medio byte) | Media palabra | tipo `3` de `0x32` |
| Big-endian | Bytes "grandes" primero | Centenas antes que unidades | 300 = `01 2C` |
| Máscara | Número para conservar/borrar bits con `&` | Plantilla con agujeros | `b & 0x7F` |
| Shift (desplazamiento) | Mover bits `<<` (×2) o `>>` (÷2) | Correr una fila de sillas | `30 >> 8` |
| UTF-8 | Cómo se escribe texto en bytes | Abecedario con tildes | `'d'` = `0x64` |
| asyncio | Tareas cooperativas en un solo hilo | Mozo atendiendo varias mesas | lectores y keepalive a la vez |
| Corrutina | Función `async def` que se pausa en un `await` | Receta que se puede dejar a medias | `publicar`, `conectar` |
| `await` | Esperar sin bloquear el resto | Dejar la olla y volver | esperar el CONNACK |
| Callback | Función guardada para llamarla después | Número anotado por si acaso | `on_message` |
| `asyncio.Event` | Bandera que se espera hasta que la encienden | Luz de "mesa lista" | espera del `PUBACK` |
| `asyncio.Lock` | Candado de un solo dueño | Un solo lápiz para dos personas | escritura del socket |
| Task | Corrutina lanzada en segundo plano | Empleado con su propia tarea | `_bucle_lectura` |
| Timeout | Tiempo máximo de espera | Arena de reloj | 10 s para el CONNACK |
| Stream | Par lector/escritor de una conexión TCP | Canilla de entrada y salida | `_lector`, `_escritor` |
| TLS | TCP cifrado | Sobre cerrado con lacre | opcional, `tls=True` |
| `client_id` | Nombre único del nodo ante el broker | Número de socio | `ds8-ev01-00a1b2c3` |
| clean session | Pedir al broker que olvide lo viejo | Empezar con hoja nueva | bit `0x02` |
| CONNACK | Respuesta del broker al saludo | "Adelante, pase" | código 0 = aceptado |

## 4. Diagrama de flujo

```text
conectar_con_reintentos(cliente, [(".../cmd", 1)], will_topic=".../status")
        |
        +-- intento 1..5 (o infinito) ------------------------------+
        |                                                          |
        v                                                          |
MqttClient.conectar(will_topic, will_msg)                           |
        |                                                          |
        +--> tls? --sí--> ssl.SSLContext + open_connection(ssl)     |
        |            --no--> asyncio.open_connection(host, 1883)    |
        |                                                          |
        +--> encode_connect(...) --> _enviar(saludo)   94 bytes     |
        |                                                          |
        +--> wait_for(leer_paquete, 10 s)                           |
        |       |                                                  |
        |       +-- timeout/error --> cerrar() --> raise            |
        |       +-- tipo != CONNACK --> cerrar() --> ConnectionError|
        |       +-- codigo != 0 --> cerrar() --> ConnectionError    |
        |                                                          |
        +--> conectado = True; _caida.clear()                      |
        +--> create_task(_bucle_lectura)                           |
        +--> keepalive > 0? ---> create_task(_bucle_keepalive)      |
        +--> on_conectado(); log("MQTT conectado ..."); return True |
                                                                   |
suscribir([(".../cmd", 1)]) --> id 9 --> _acks[("sub", 9)]         |
        |  encode_subscribe --> 82 1A 00 09 00 15 ... 01            |
        +--> esperar SUBACK 5 s --sí--> True                       |
                                --no--> log + False ---------------+

_bucle_lectura (tarea de fondo):
    while conectado:
        tipo, flags, cuerpo = leer_paquete()       <- bloquea esperando red
        PUBLISH  -> parse_publish -> +1 recibidos
                    qos==1 -> _enviar(encode_puback(id))
                    on_message(topico, payload, qos, retain)
        PUBACK   -> _acks[id].set()          despierta a publicar()
        SUBACK   -> _acks[("sub", id)].set() despierta a suscribir()
        PINGRESP -> ultimo_ping = 0
    finally: conectado=False; _caida.set()

_bucle_keepalive (tarea de fondo):
    intervalo = max(1.0, 30/2) = 15 s
    while conectado:
        sleep(15); if not conectado: return
        _enviar(C0 00); ultimo_ping += 1
        ultimo_ping > 3? --> log("keepalive sin respuesta"); caída
```

## 5. Constantes

Los nueve tipos de paquete son el **nibble alto** del primer byte. El primer
byte se arma con `TIPO << 4`; por eso el valor útil no es el número suelto sino
su posición:

```text
CONNECT    = 1  = 0001 = 0x1  --> 1 << 4 = 0x10 = 16   (CONNECT con flags 0)
CONNACK    = 2  = 0010 = 0x2  --> 2 << 4 = 0x20 = 32
PUBLISH    = 3  = 0011 = 0x3  --> 3 << 4 = 0x30 = 48   (+ QoS/retain/dup)
PUBACK     = 4  = 0100 = 0x4  --> 4 << 4 = 0x40 = 64
SUBSCRIBE  = 8  = 1000 = 0x8  --> 8 << 4 = 0x80 | 0x02 = 0x82 = 130
SUBACK     = 9  = 1001 = 0x9  --> 9 << 4 = 0x90 = 144
PINGREQ    = 12 = 1100 = 0xC  --> 12 << 4 = 0xC0 = 192
PINGRESP   = 13 = 1101 = 0xD  --> 13 << 4 = 0xD0 = 208
DISCONNECT = 14 = 1110 = 0xE  --> 14 << 4 = 0xE0 = 224
```

| Constante | Valor | Unidad | Por qué ese valor | Si se cambia |
|---|---|---|---|---|
| `CONNECT` | `1` = `0001` | tipo de paquete | primer paquete que exige MQTT 3.1.1 | el broker no reconoce el saludo y cierra |
| `CONNACK` | `2` = `0010` | tipo de paquete | única respuesta válida al CONNECT | `conectar` rechaza todo lo que llegue y nunca conecta |
| `PUBLISH` | `3` = `0011` | tipo de paquete | es el paquete que lleva datos | no se puede publicar ni recibir comandos |
| `PUBACK` | `4` = `0100` | tipo de paquete | confirma un PUBLISH QoS 1 | `publicar` esperaría siempre el ACK hasta vencer |
| `SUBSCRIBE` | `8` = `1000` | tipo de paquete | pide suscripción; exige flags `0010` | el broker corta por protocolo inválido |
| `SUBACK` | `9` = `1001` | tipo de paquete | confirma una suscripción | `suscribir` devolvería `False` y el nodo no recibiría comandos |
| `PINGREQ` | `12` = `1100` | tipo de paquete | latido del cliente | el keepalive no sirve: no se detecta la red muerta |
| `PINGRESP` | `13` = `1101` | tipo de paquete | respuesta del broker | `ultimo_ping` nunca vuelve a 0 y se declara caída falsa cada 45 s |
| `DISCONNECT` | `14` = `1110` | tipo de paquete | cierre ordenado (`E0 00`) | no se usa al cerrar; si se usara mal, el broker publicaría el testamento antes de tiempo |
| `_CANCELADO` | `CancelledError` o `()` | clase de excepción | ver más abajo | las cancelaciones se tratarían como error de red |

**`_CANCELADO` en detalle.** En CPython (pruebas de escritorio)
`asyncio.CancelledError` existe y `_CANCELADO` es esa clase; en algunas
versiones de MicroPython el nombre no existe y `getattr(..., ())` devuelve una
**tupla vacía**. Un `except ()` no atrapa nada, así que la cancelación cae en el
`except Exception` genérico. Esa es la razón del `getattr`: el módulo corre en
PC y en placa sin un `try/except` de importación.

Máscaras de bits usadas en el archivo (todas sobre un byte):

```text
0x02 = 2   = 0000 0010  -> clean session
0x04 = 4   = 0000 0100  -> hay Last Will
0x08 = 8   = 0000 1000  -> DUP en PUBLISH / QoS bit en CONNECT
0x20 = 32  = 0010 0000  -> will retain
0x40 = 64  = 0100 0000  -> hay contraseña
0x80 = 128 = 1000 0000  -> hay usuario / bit de continuación de longitud
0x7F = 127 = 0111 1111  -> los 7 bits útiles de cada byte de longitud
0x0F = 15  = 0000 1111  -> nibble de flags del primer byte
```

## 6. Clases y funciones

### Tabla resumen

| Elemento | Para qué | Entradas | Salidas | Quién lo usa |
|---|---|---|---|---|
| `longitud_restante(n)` | campo variable de 1..4 bytes | bytes del cuerpo | `bytes` | `_paquete` |
| `cadena(texto)` | cadena MQTT: 2 bytes + UTF-8 | `str` o `bytes` | `bytes` | `encode_*` |
| `_paquete(tipo, cuerpo)` | arma sobre + longitud + cuerpo | primer byte, cuerpo | `bytes` | todos los `encode_*` |
| `encode_connect(...)` | paquete CONNECT con Last Will | id, keepalive, will, credenciales | `bytes` (94 en el ejemplo) | `MqttClient.conectar` |
| `encode_publish(...)` | paquete PUBLISH | tópico, payload, QoS, retain, id | `bytes` | `publicar`, cola offline |
| `encode_subscribe(id, topicos)` | paquete SUBSCRIBE | id + lista (tópico, QoS) | `bytes` | `suscribir` |
| `encode_puback(id)` | acuse de un PUBLISH | `packet_id` | `bytes` | `_bucle_lectura` |
| `encode_pingreq()` | latido | — | `bytes` `C0 00` | `_bucle_keepalive` |
| `encode_disconnect()` | cierre ordenado | — | `bytes` `E0 00` | (reservado) |
| `_leer_longitud(lector)` | lee longitud variable | stream | `int` | `leer_paquete` |
| `_leer_cadena(cuerpo, pos)` | saca una cadena del cuerpo | bytes, posición | `(str, int)` | `parse_publish` |
| `leer_paquete(lector)` | lee un paquete completo | stream | `(tipo, flags, cuerpo)` | `conectar`, `_bucle_lectura` |
| `parse_publish(flags, cuerpo)` | interpreta un mensaje recibido | flags, cuerpo | `(tópico, payload, qos, retain, id)` | `_bucle_lectura` |
| `parse_connack(cuerpo)` | interpreta la respuesta al saludo | cuerpo | `(sesion, codigo)` | `conectar` |
| `MqttClient.__init__` | guarda configuración y estado | host, puerto, id, timeouts | objeto | `app.py` |
| `_siguiente_id()` | número de guía 1..65535 | — | `int` | `suscribir`, `publicar` |
| `_enviar(datos)` | escribe con candado | `bytes` | `int` | todos los envíos |
| `conectar(will_topic, will_msg)` | abre socket y saluda | tópico y payload del will | `True` | `conectar_con_reintentos` |
| `cerrar()` | corta todo y avisa | — | — | `conectar`, `network_runner` |
| `esperar_caida()` | duerme hasta que se caiga | — | — | `network_runner` |
| `suscribir(topicos)` | pide suscripción | lista (tópico, QoS) | `True`/`False` | `conectar_con_reintentos` |
| `publicar(topic, payload, qos, retain)` | manda y espera ACK | tópico, payload, QoS, retain | `True`/`False` | `app._safe_publish`, cola |
| `_bucle_lectura()` | atiende todo lo que llega | — | — | tarea de `conectar` |
| `_bucle_keepalive()` | late cada 15 s | — | — | tarea de `conectar` |
| `conectar_con_reintentos(...)` | conectar+suscribir con backoff | cliente, tópicos, límites | `True`/`False` | `network_runner` |

### Codificación

#### `longitud_restante(n)`

- **Para qué existe:** escribir cuántos bytes mide el cuerpo sin gastar 4 bytes
  cuando alcanza con uno.
- **Entradas:** `n`, entero 0..268435455 (268435455 = `0x0FFFFFFF` = 256 MB − 1).
- **Salidas:** `bytes` de 1 a 4 posiciones. `0`→`00`, `19`→`13`, `127`→`7F`,
  `128`→`80 01`, `300`→`AC 02`, `268435455`→`FF FF FF 7F`.
- **Cálculo:** cada byte aporta `n % 128` (sus 7 bits bajos) y, si al dividir
  entre 128 todavía queda algo, se enciende `0x80` para decir "sigue otro".
- **Errores:** `ValueError("longitud fuera de rango MQTT")` fuera de rango.
- **Quién la usa:** `_paquete`, o sea todos los `encode_*`.
- **Llamada real:** `longitud_restante(92)` → `b'\x5c'`.

#### `cadena(texto)`

- **Para qué existe:** todos los textos de MQTT (tópicos, `client_id`,
  credenciales) llevan delante su largo en 2 bytes.
- **Entradas:** `str` (se codifica UTF-8) o `bytes` (se usa tal cual).
- **Salidas:** `bytes`. `"ev01"`→`00 04 65 76 30 31`; `""`→`00 00`.
- **Errores:** `ValueError("cadena MQTT demasiado larga")` si supera 65535.
- **Quién la usa:** `encode_connect`, `encode_publish`, `encode_subscribe`.
- **Llamada real:** `cadena("MQTT")` → `b'\x00\x04MQTT'`.

#### `_paquete(tipo, cuerpo)`

- **Para qué existe:** el sobre común a los nueve paquetes.
- **Entradas:** `tipo` = primer byte ya completo (con flags), `cuerpo` = `bytes`.
- **Salidas:** `primer byte + longitud_restante(len(cuerpo)) + cuerpo`.
- **Errores:** los de `longitud_restante`.
- **Llamada real:** `_paquete(0xC0, b"")` → `C0 00` (PINGREQ).

#### `encode_connect(client_id, keepalive, will_topic, will_msg, will_qos, will_retain, usuario, clave, clean)`

- **Para qué existe:** presentarse ante el broker y registrar el *Last Will*.
- **Entradas:** `client_id` = `"ds8-ev01-00a1b2c3"`; `keepalive` = 30 s;
  `will_topic` = `"ds8/evcharge/ev01/status"`; `will_msg` = 35 bytes de JSON;
  `will_qos` = 1; `will_retain` = `True`; `usuario`/`clave` = `None`;
  `clean` = `True`.
- **Salidas:** 94 bytes que empiezan `10 5C` (ver §7.2).
- **Errores:** `ValueError` de `cadena` si un texto pasa de 65535 bytes.
- **Quién la usa:** `MqttClient.conectar`.
- **Llamada real:** la de `conectar`, con `will_qos=1, will_retain=True`.

#### `encode_publish(topic, payload, qos, retain, packet_id, dup)`

- **Para qué existe:** mandar un mensaje.
- **Entradas:** `topic` = `"ds8/evcharge/ev01/events"` (24 bytes); `payload` =
  `'{"type":"boot"}'` (15 bytes); `qos` = 1; `retain` = `False`;
  `packet_id` = 7; `dup` = `False`.
- **Salidas:** 45 bytes que empiezan `32 2B` (ver §7.3).
- **Errores:** `ValueError("QoS>0 requiere packet_id")` si falta el id;
  `ValueError` de `cadena`.
- **Quién la usa:** `publicar` y `network_runner` al vaciar la cola.
- **Llamada real:** `encode_publish(cfg.T_EVENTS, '{"type":"boot"}', 1, False, 7)`.

#### `encode_subscribe(packet_id, topicos)`

- **Para qué existe:** pedir uno o varios canales en un solo paquete.
- **Entradas:** `packet_id` = 9; `topicos` = `[("ds8/evcharge/ev01/cmd", 1)]`.
- **Salidas:** 28 bytes: `82 1A 00 09 00 15 …cmd 01`.
- **Errores:** `ValueError` de `cadena`.
- **Detalle:** el primer byte **debe** ser `0x82`: los bits bajos `0010` son
  obligatorios en MQTT 3.1.1; con otro valor el broker cierra la conexión.
- **Quién la usa:** `suscribir`.

#### `encode_puback(packet_id)`

- **Para qué existe:** confirmar que un PUBLISH QoS 1 llegó.
- **Entradas:** `packet_id` = 7. **Salidas:** 4 bytes `40 02 00 07`.
- **Quién la usa:** `_bucle_lectura`, antes de ejecutar el comando.

#### `encode_pingreq()` / `encode_disconnect()`

- **Para qué existen:** el latido (`C0 00`) y el cierre ordenado (`E0 00`).
- **Entradas:** ninguna. **Salidas:** 2 bytes, cuerpo vacío, longitud `00`.
- **Quién los usa:** `_bucle_keepalive` usa el ping; `encode_disconnect` queda
  reservado (el cierre actual solo corta el TCP, para que el broker publique el
  testamento cuando el nodo se cae de verdad).

### Decodificación

#### `_leer_longitud(lector)`

- **Para qué existe:** leer el campo variable del encabezado, byte a byte.
- **Entradas:** `lector` (stream ya conectado). **Salidas:** `int`.
- **Cálculo:** `valor += (b & 0x7F) * multiplicador`, con `multiplicador`
  1, 128, 16384, 2097152; se corta cuando el bit `0x80` está en 0.
- **Errores:** `ConnectionError("conexion cerrada al leer longitud")` si el
  socket devuelve vacío; `ValueError("longitud restante invalida")` si a los
  4 bytes sigue el bit de continuación.
- **Quién la usa:** `leer_paquete`.

#### `_leer_cadena(cuerpo, pos)`

- **Para qué existe:** sacar un texto (2 bytes de largo + UTF-8) de un cuerpo.
- **Entradas:** `cuerpo` (`bytes`), `pos` (índice). **Salidas:** `(texto, posición siguiente)`.
- **Errores:** `ValueError("cadena truncada")` si el largo miente o falta el
  prefijo. El `decode("utf-8", "replace")` evita que un byte raro lance.
- **Quién la usa:** `parse_publish`.
- **Llamada real:** `_leer_cadena(b'\x00\x04ev01', 0)` → `("ev01", 6)`.

#### `leer_paquete(lector)`

- **Para qué existe:** convertir el flujo TCP en paquetes completos.
- **Entradas:** `lector`. **Salidas:** `(tipo, flags, cuerpo)`.
- **Errores:** `ConnectionError("conexion cerrada")` si el primer byte no
  llega; `ConnectionError("conexion cerrada durante el paquete")` si se corta a
  mitad del cuerpo.
- **Detalle:** el cuerpo puede llegar en varios trozos WiFi; se acumula hasta
  completar exactamente la longitud declarada.
- **Quién la usa:** `conectar` (para el CONNACK) y `_bucle_lectura`.

#### `parse_publish(flags, cuerpo)`

- **Para qué existe:** separar tópico, `packet_id` y payload de un mensaje.
- **Entradas:** `flags` = nibble bajo (`0x02` = QoS 1), `cuerpo` (`bytes`).
- **Salidas:** `(topico, payload, qos, retain, packet_id)`, con
  `packet_id = None` en QoS 0.
- **Cálculo:** `qos = (flags >> 1) & 0x03`; `retain = bool(flags & 0x01)`;
  `packet_id = cuerpo[pos] << 8 | cuerpo[pos+1]`.
- **Errores:** `ValueError("PUBLISH sin identificador")` si dice QoS 1 y no
  trae los 2 bytes del id.
- **Quién la usa:** `_bucle_lectura`.

#### `parse_connack(cuerpo)`

- **Para qué existe:** saber si el broker aceptó la conexión.
- **Entradas:** cuerpo de 2 bytes. **Salidas:** `(sesion_presente, codigo)`;
  `0` = aceptado, `1..5` = rechazo por versión, id inválido, no autorizado…
- **Errores:** `ValueError("CONNACK invalido")` si mide menos de 2 bytes.
- **Quién la usa:** `conectar`.

### Clase `MqttClient`

#### `MqttClient.__init__(host, port, client_id, keepalive, tls, usuario, clave, log, timeout_ack_s)`

- **Para qué existe:** dejar el objeto listo sin tocar la red.
- **Entradas reales de `app.py`:** `host="broker.hivemq.com"`,
  `port=1883`, `client_id="ds8-ev01-00a1b2c3"`, `keepalive=30`,
  `timeout_ack_s=5.0`, `usuario=""`, `clave=""`, `log=log`.
- **Salidas:** el objeto. **Efectos:** crea `asyncio.Lock`, `asyncio.Event` y
  contadores; no abre sockets.
- **Errores:** ninguno.
- **Detalle:** `keepalive or cfg.MQTT_KEEPALIVE_S` hace que `0` se lea como
  "usa el valor de `config.py`"; para desactivar el latido hay que evitar que se
  cree el bucle, no pasar 0.

#### `_siguiente_id()`

- **Para qué existe:** dar número de guía a cada envío QoS 1.
- **Salidas:** 1..65535; al pasar de 65535 vuelve a 1 (nunca 0, que es
  inválido). **Efectos:** modifica `self._id`.
- **Quién la usa:** `suscribir` y `publicar`.

#### `_enviar(datos)`

- **Para qué existe:** escribir en el socket sin que dos corrutinas se
  entreveren.
- **Entradas:** paquete ya codificado. **Salidas:** cantidad de bytes.
- **Efectos:** `write` + `await drain()` dentro de `async with self._lock`.
- **Errores:** `ConnectionError("sin conexion MQTT")` si no hay `_escritor`;
  `OSError` si el TCP se cortó.

#### `conectar(will_topic, will_msg)`

- **Para qué existe:** abrir el socket, mandar CONNECT y validar el CONNACK.
- **Entradas:** `will_topic` (`cfg.T_STATUS`), `will_msg` (JSON con
  `online:false`). **Salidas:** `True`.
- **Efectos:** abre el TCP (o TLS), escribe en la red, lanza `_bucle_lectura` y
  `_bucle_keepalive`, pone `conectado = True`, limpia `_caida` y llama a
  `on_conectado`.
- **Errores:** `asyncio.TimeoutError` si no hay CONNACK en 10 s;
  `ConnectionError("se esperaba CONNACK y llego %d")`;
  `ConnectionError("CONNACK rechazado (codigo %d)")`. En todos los casos cierra
  antes de lanzar, para no dejar sockets colgados en cada reintento.

#### `cerrar()`

- **Para qué existe:** apagar la sesión y dejar el objeto listo para
  reconectar.
- **Efectos:** `conectado = False`, cancela las tareas, cierra el TCP con
  `close()`/`wait_closed()` (errores ignorados a propósito) y enciende `_caida`.
- **Errores:** ninguno; nunca propaga.

#### `esperar_caida()`

- **Para qué existe:** dormir sin gastar CPU hasta que la red se caiga.
- **Salidas:** vuelve cuando `_caida` está encendido.
- **Quién la usa:** `network_runner` para decidir cuándo reconectar.

#### `suscribir(topicos)`

- **Para qué existe:** quedar a la escucha del tópico de comandos.
- **Entradas:** `[("ds8/evcharge/ev01/cmd", 1)]`. **Salidas:** `True` si llegó
  el SUBACK; `False` si venció `timeout_ack_s` (5 s).
- **Efectos:** consume un `packet_id`, registra `_acks[("sub", id)]`, escribe y
  espera. El `finally` borra la entrada pase lo que pase.
- **Errores:** `ConnectionError` sin conexión.

#### `publicar(topic, payload, qos, retain)`

- **Para qué existe:** mandar telemetría (QoS 0) o eventos y comandos (QoS 1).
- **Salidas:** `True` si salió (y en QoS 1 si lo confirmaron); `False` si no
  llegó el PUBACK en 5 s → `app.py` lo guarda en la cola offline.
- **Efectos:** escribe, incrementa `publicados`, registra `_acks[id]` **antes**
  de enviar (el ACK puede llegar mientras se escribe) y limpia la entrada en el
  `finally`.
- **Errores:** `ConnectionError` sin conexión.

### Tareas internas y reintentos

#### `_bucle_lectura()`

- **Para qué existe:** atender todo lo que llega del broker mientras la sesión
  viva.
- **Comportamiento por tipo:** PUBLISH → `parse_publish`, `recibidos += 1`,
  PUBACK si el QoS es 1, `on_message(...)`; PUBACK → despierta `publicar`;
  SUBACK → despierta `suscribir` (clave `("sub", id)`); PINGRESP →
  `ultimo_ping = 0`.
- **Errores:** re-lanza `_CANCELADO`; cualquier otro se registra con
  `"lectura MQTT interrumpida: %s"`.
- **Siempre:** en el `finally` deja `conectado = False` y `_caida.set()`.

#### `_bucle_keepalive()`

- **Para qué existe:** demostrar que el nodo sigue vivo y detectar la red
  muerta.
- **Cálculo:** `intervalo = max(1.0, 30 / 2) = 15 s`; se late a la mitad del
  keepalive para tener margen antes de que el broker corte al doble.
- **Fallo:** si `ultimo_ping > cfg.MQTT_KEEPALIVE_FAIL` (3) → log
  `"keepalive sin respuesta"`, `conectado = False`, `_caida.set()`.
- **Errores:** re-lanza `_CANCELADO`; otro error se registra y enciende `_caida`.

#### `conectar_con_reintentos(cliente, topicos, will_topic, will_msg, minimo_s, maximo_s, log, intentos)`

- **Para qué existe:** encapsular "conectar y suscribir, y si falla, insistir
  cada vez más espaciado".
- **Entradas:** `topicos = [("ds8/evcharge/ev01/cmd", 1)]`;
  `will_topic = cfg.T_STATUS`; `will_msg = '{"device": "ev01", "online": false}'`;
  `minimo_s = 2`; `maximo_s = 60`; `intentos = 5` (None = infinito).
- **Salidas:** `True` si conectó y suscribió; `False` si se agotaron los
  intentos.
- **Efectos:** abre y cierra sockets, duerme 2, 4, 8, 16, 32, 60, 60… s y
  escribe en el log `"conexion MQTT fallida (%s); reintento en %ds"`.
- **Errores:** propaga la cancelación; todo lo demás se reintenta porque en
  MicroPython un fallo de socket puede llega como `OSError`, `ConnectionError`,
  `TimeoutError` o `ValueError`.
- **Llamada real:** la de `network_runner.py`, con `intentos=cfg.MQTT_CONNECT_ATTEMPTS`.

## 7. Hardware y protocolo

Este módulo no toca pines: solo la red WiFi del CYW43 (ya conectada por
`net.py`) y el broker. Lo que sí define, byte a byte, es el protocolo.

### 7.1 Tabla de paquetes del proyecto

| Paquete | Primer byte | Cuerpo mínimo | ¿Quién lo manda? | Uso en el proyecto |
|---|---|---|---|---|
| CONNECT | `0x10` | variable + payload | nodo | al arrancar y en cada reconexión |
| CONNACK | `0x20` | `00 00` | broker | acepta (0) o rechaza (1..5) |
| PUBLISH | `0x30` + flags | tópico + (id) + payload | ambos | telemetría, eventos, comandos, ACK |
| PUBACK | `0x40` | 2 bytes de id | ambos | confirma QoS 1 |
| SUBSCRIBE | `0x82` | id + (tópico + QoS)×n | nodo | solo `cfg.T_CMD` |
| SUBACK | `0x90` | 2 bytes de id | broker | cierra la espera de `suscribir` |
| PINGREQ | `0xC0` | vacío | nodo | cada 15 s |
| PINGRESP | `0xD0` | vacío | broker | reinicia `ultimo_ping` |
| DISCONNECT | `0xE0` | vacío | nodo | reservado |

### 7.2 CONNECT byte a byte (ejemplo real del proyecto)

`app.py` crea el cliente como `ds8-ev01-00a1b2c3`; `network_runner` llama a
`conectar(cfg.T_STATUS, '{"device": "ev01", "online": false}')`. Ese CONNECT
mide **94 bytes**:

```text
00: 10 5C 00 04 4D 51 54 54 04 2E 00 1E 00 11 64 73
16: 38 2D 65 76 30 31 2D 30 30 61 31 62 32 63 33 00
32: 18 64 73 38 2F 65 76 63 68 61 72 67 65 2F 65 76
48: 30 31 2F 73 74 61 74 75 73 00 23 7B 22 64 65 76
64: 69 63 65 22 3A 20 22 65 76 30 31 22 2C 20 22 6F
80: 6E 6C 69 6E 65 22 3A 20 66 61 6C 73 65 7D
```

| Bytes | Hex | Qué es | Cómo se calculó |
|---|---|---|---|
| 0 | `10` | primer byte | `CONNECT << 4` = `1 << 4` = `0x10` |
| 1 | `5C` | longitud restante | cuerpo = 10 + 82 = **92** = `0x5C` |
| 2-7 | `00 04 4D 51 54 54` | `cadena("MQTT")` | 2 bytes de largo (4) + `M Q T T` |
| 8 | `04` | nivel de protocolo | 4 = MQTT 3.1.1 |
| 9 | `2E` | flags del CONNECT | `0x02\|0x04\|0x08\|0x20` = `0010 1110` |
| 10-11 | `00 1E` | keepalive | 30 = `0x001E`, big-endian |
| 12-13 | `00 11` | largo del `client_id` | 17 caracteres |
| 14-30 | `64 73 38 2D …` | `ds8-ev01-00a1b2c3` | ASCII: `d`=64 `s`=73 `8`=38 `-`=2D … |
| 31-32 | `00 18` | largo del tópico del will | 24 = `0x18` |
| 33-56 | `64 73 38 2F …` | `ds8/evcharge/ev01/status` | `/` = `2F` |
| 57-58 | `00 23` | largo del mensaje del will | 35 = `0x23` |
| 59-93 | `7B 22 64 …` | `{"device": "ev01", "online": false}` | `{`=`7B` `"`=`22` espacio=`20` |

Desglose del byte de flags `0x2E` = `0010 1110`:

| Bit | Máscara | ¿Encendido? | Significa |
|---|---|---|---|
| 0 | `0x01` | no | reservado, debe ser 0 |
| 1 | `0x02` | **sí** | clean session |
| 2 | `0x04` | **sí** | hay Last Will |
| 3-4 | `0x08` | **sí** (`1 << 3`) | will QoS **1** |
| 5 | `0x20` | **sí** | will retain |
| 6 | `0x40` | no | sin contraseña (`clave=""` → `None`) |
| 7 | `0x80` | no | sin usuario (`usuario=""` → `None`) |

### 7.3 PUBLISH byte a byte (evento `boot` del proyecto)

`app.emit_event("boot")` publica en `cfg.T_EVENTS` con QoS 1. Con el payload
recortado a `{"type":"boot"}` (15 bytes) y `packet_id` 7, el paquete mide
**45 bytes**:

```text
00: 32 2B 00 18 64 73 38 2F 65 76 63 68 61 72 67 65
16: 2F 65 76 30 31 2F 65 76 65 6E 74 73 00 07 7B 22
32: 74 79 70 65 22 3A 22 62 6F 6F 74 22 7D
```

| Bytes | Hex | Qué es | Cómo se calculó |
|---|---|---|---|
| 0 | `32` | primer byte | `(3 << 4) \| (1 << 1)` = `0x30 \| 0x02` |
| 1 | `2B` | longitud restante | 2 + 24 + 2 + 15 = **43** = `0x2B` |
| 2-3 | `00 18` | largo del tópico | 24 = `0x18` |
| 4-27 | `64 73 38 2F …` | `ds8/evcharge/ev01/events` | ASCII, 24 bytes |
| 28-29 | `00 07` | `packet_id` | 7, big-endian |
| 30-44 | `7B 22 74 …` | `{"type":"boot"}` | `t`=`74` `y`=`79` `p`=`70` |

El broker responde con el acuse, 4 bytes:

```text
40 02 00 07      -> PUBACK (0x40), 2 bytes de cuerpo, id 7
```

Y cuando el nodo recibe un comando QoS 1, contesta igual pero con el id del
comando recibido, y antes de ejecutarlo.

### 7.4 SUBSCRIBE y latidos

```text
82 1A 00 09 00 15 64 73 38 2F ... 63 6D 64 01
 |  |  |     |     |                        |
 |  |  |     |     |                        +-- QoS pedido = 1
 |  |  |     |     +-- "ds8/evcharge/ev01/cmd" (21 bytes = 0x15)
 |  |  |     +-- largo del tópico
 |  |  +-- packet_id = 9
 |  +-- longitud restante = 26 = 0x1A
 +-- SUBSCRIBE << 4 | 0x02  (los 4 bits bajos 0010 son obligatorios)

C0 00   -> PINGREQ  (cada 15 s)
D0 00   -> PINGRESP (respuesta del broker)
E0 00   -> DISCONNECT (cierre ordenado, reservado)
```

### 7.5 Tiempos y QoS del proyecto

| Parámetro | Valor | Unidad | Por qué |
|---|---|---|---|
| `MQTT_KEEPALIVE_S` | 30 | s | el broker corta al doble; se late cada 15 s |
| `MQTT_CONNECT_TIMEOUT_S` | 10 | s | tolera la latencia del simulador |
| `MQTT_ACK_TIMEOUT_S` | 5.0 | s | un PUBACK/SUBACK normal tarda ms |
| `MQTT_KEEPALIVE_FAIL` | 3 | latidos | 45 s sin respuesta = red muerta |
| `MQTT_RETRY_MIN_S` | 2 | s | primer reintento |
| `MQTT_RETRY_MAX_S` | 60 | s | tope del backoff |
| `MQTT_CONNECT_ATTEMPTS` | 5 | intentos | después, pausa de 5 s y ciclo nuevo |

QoS por tópico: telemetría **0** (se pierde una muestra, no importa),
eventos/comandos/ACK **1** (se confirman; la cola offline cubre la caída).

## 8. Errores y casos límite

| Caso | Qué ocurre | Recuperación |
|---|---|---|
| WiFi caído / DNS falla | `open_connection` lanza `OSError` | `conectar_con_reintentos` duerme con backoff y reintenta |
| Broker caído | CONNECT sale, CONNACK no llega | `TimeoutError` a los 10 s → `cerrar()` → reintento |
| CONNACK con código 1..5 | `ConnectionError("CONNACK rechazado (codigo %d)")` | log + reintento; si persiste, revisar credenciales |
| Llega otro paquete en vez de CONNACK | `ConnectionError("se esperaba CONNACK y llego %d")` | `cerrar()` y reintento |
| PUBACK que no llega | `publicar` devuelve `False` a los 5 s | `app._safe_publish` guarda en la cola de `storage.py` |
| SUBACK que no llega | `suscribir` devuelve `False` | `conectar_con_reintentos` lo cuenta como intento fallido |
| Red muerta sin cerrar el TCP | el keepalive no recibe PINGRESP | a los 3 latidos: log + `_caida.set()` → reconexión |
| El broker cierra el socket | `read()` devuelve `b""` | `ConnectionError` → `finally` de `_bucle_lectura` marca la caída |
| Paquete cortado a mitad | `ConnectionError("...durante el paquete")` | idem: caída y reconexión |
| Longitud imposible (4 bytes + `0x80`) | `ValueError("longitud restante invalida")` | se descarta la sesión y se reconecta |
| Tópico truncado | `ValueError("cadena truncada")` | idem; no se interpreta basura |
| PUBLISH QoS 1 sin `packet_id` | `ValueError("PUBLISH sin identificador")` | idem |
| `publicar` sin conexión | `ConnectionError("sin conexion MQTT")` | `app` encola el mensaje en flash |
| `packet_id` se acaba (65536) | vuelve a 1 | ids viejos ya no están en `_acks`, no hay choque |
| Tarea cancelada | `_CANCELADO` se re-lanza | no se confunde con error de red |
| Nodo apagado sin despedirse | el broker publica el Last Will | el panel ve `online:false` |
| `desconectar` con `DISCONNECT` | no se usa | el testamento se publica cuando el nodo cae de verdad |
| Documento de otro módulo | no aplica | este módulo no toca pines ni flash |

## 9. Ejemplo narrado

Son las 10:00:00. El nodo arranca, `net.py` ya lo conectó al WiFi y
`network_runner` llama a `conectar_con_reintentos`.

1. `app.py` creó el cliente con `client_id = "ds8-ev01-00a1b2c3"`,
   `keepalive = 30`, `timeout_ack_s = 5.0`.
2. `conectar(cfg.T_STATUS, '{"device": "ev01", "online": false}')` abre el TCP
   a `broker.hivemq.com:1883` (sin TLS).
3. `encode_connect` arma el sobre: 94 bytes, `10 5C …`. El byte de flags es
   `0x2E` = `0010 1110`: sesión limpia + will QoS 1 + will retenido. El
   `client_id` ocupa `00 11` + 17 bytes; el will `00 23` + 35 bytes.
4. A los 180 ms llega `20 02 00 00`: tipo 2 (CONNACK), 2 bytes, `session
   present = 0`, código 0 = aceptado. `conectar` devuelve `True`.
5. `suscribir([("ds8/evcharge/ev01/cmd", 1)])` manda `82 1A 00 09 00 15 …01`
   y espera; a los 90 ms llega `90 03 00 09 01` → `SUBACK` con id 9 y código 1
   (QoS 1 aceptado). Devuelve `True`.
6. Arrancan las dos tareas: `_bucle_lectura` queda esperando red y
   `_bucle_keepalive` duerme 15 s.
7. A las 10:00:05, `app.py` publica telemetría QoS 0:
   `encode_publish("ds8/evcharge/ev01/telemetry", '{"pv_kw":4.8,…}', 0)`.
   Sin `packet_id`, sin espera: `publicados` pasa a 1 y nadie aguarda ACK.
8. A las 10:00:10, `emit_event("boot")` publica en `…/events` con QoS 1:
   `32 2B 00 18 … 00 07 7B 22 74 79 70 65 22 …`. `publicar` registra
   `_acks[7]` **antes** de enviar, y a los 120 ms `_bucle_lectura` lee
   `40 02 00 07`, hace `set()` sobre ese evento y `publicar` devuelve `True`
   tras borrar `_acks[7]`.
9. A las 10:00:17 llega un comando: el broker entrega un PUBLISH QoS 1 con
   tópico `ds8/evcharge/ev01/cmd`, `packet_id` 12 y payload
   `{"cmd":"set_limit","kw":5.5}`. `_bucle_lectura` incrementa `recibidos` a 1,
   responde `40 02 00 0C` (id 12) **antes** de ejecutar y luego llama a
   `on_message`, que es `CommandService.on_mqtt_message`.
10. Cada 15 s el keepalive manda `C0 00`; el broker responde `D0 00` y
    `ultimo_ping` vuelve a 0.
11. A las 10:03 el router se reinicia: los `C0 00` salen pero no vuelven.
    En el tercer latido sin respuesta (45 s) el log dice
    `keepalive sin respuesta`, `conectado = False` y `_caida.set()` despierta a
    `esperar_caida()`.
12. `network_runner` detecta la caída, la telemetría de esos segundos va a la
    cola de flash, y llama otra vez a `conectar_con_reintentos`: primer intento
    a los 2 s (falla), 4 s (falla), 8 s (conecta). El broker ya había publicado
    el testamento `{"device": "ev01", "online": false}` en `…/status` y ahora
    recibe `online:true`; la cola offline se vacía en orden con QoS 1.
13. Saldo de la caída: 45 s de detección + 14 s de reintentos = **59 s** sin
    telemetría en vivo, cero comandos perdidos (quedaron en la cola) y ni un
    solo efecto sobre el relé.

## 10. Preguntas frecuentes

**¿Por qué no se usa una librería MQTT?**
Porque MicroPython no tiene `pip` y el proyecto necesita muy poco: CONNECT,
SUBSCRIBE, PUBLISH 0/1, PING y backoff. 200 líneas propias pesan menos en RAM
que cualquier dependencia y se pueden probar byte a byte sin red.

**¿Por qué la primera mitad del archivo no usa `await`?**
Porque son funciones puras: reciben valores y devuelven `bytes`. Al no tocar
red, se pueden probar con valores conocidos (`longitud_restante(300)` →
`AC 02`) y son la base de todo lo demás.

**¿Qué pasa si se pierde un mensaje QoS 1?**
`publicar` devuelve `False` a los 5 s y `app._safe_publish` lo guarda en
`/data/pendientes.jsonl`. `network_runner.flush_queue` lo reenvía al
reconectar. Como QoS 1 es "al menos una vez", puede llegar duplicado; el campo
`seq` de cada JSON permite descartar repetidos.

**¿Por qué el keepalive late cada 15 s y no cada 30?**
Porque el broker corta la sesión al llegar a 1,5 veces el keepalive (45 s). Si
se latiera justo a los 30 s, cualquier pico de latencia haría cortar una
conexión sana.

**¿Por qué el CONNECT lleva un `will_msg` con `online:false`?**
Para que el panel note la caída aunque el nodo no alcance a despedirse: el
broker guarda ese mensaje al conectar y lo publica si el TCP se corta. Como el
tópico es *retained*, quien se suscriba después también ve el estado.

**¿Por qué `cerrar()` no manda `DISCONNECT`?**
Porque el cierre normal ocurre justo cuando el nodo se está apagando o
reconectando; el broker publicaría el testamento igual. `encode_disconnect`
existe y está probado, pero se deja para un cierre ordenado explícito.

**¿Por qué hay un `getattr` para `_CANCELADO`?**
Porque `asyncio.CancelledError` no existe en todas las versiones de
MicroPython. El `getattr(..., ())` devuelve una tupla vacía y `except ()` no
atrapa nada, así la cancelación sigue su camino sin romper el import.

**¿Qué pasa si el reloj del broker y el del nodo no coinciden?**
No importa: MQTT no usa horas. El `keepalive` se mide en diferencias relativas
y las marcas de tiempo (`ts_ms`) las pone `clock.py` en el JSON, no el
protocolo.
