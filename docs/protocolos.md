# Los protocolos del proyecto

Un protocolo no es más que un acuerdo: «yo te mando esto, de esta forma, y tú
me contestas así». En este proyecto hay muchos acuerdos distintos, porque
las piezas son muy distintas entre sí. La Pico tiene que hablar con un LCD
que está a 10 cm, con un broker MQTT que está al otro lado del mundo y con
un lector de tarjetas que lee una manilla cada cuarto de segundo.

Esta página es el mapa. Por cada protocolo cuenta para qué lo usamos, cómo
funciona a grandes rasgos y en qué documento está la explicación completa.
Si solo quieres entender el sistema de punta a punta, lee primero
[flujo_datos.md](flujo_datos.md) y vuelve aquí cuando te cruces con un
nombre que no conoces.

## Un vistazo rápido

Se pueden ordenar por distancia, de lo más cercano a lo más lejano:

| Capa | Protocolo | Entre quiénes | Para qué |
|---|---|---|---|
| Dentro del circuito | I²C | Pico ↔ LCD | escribir en la pantalla |
| Dentro del circuito | SPI | Pico ↔ lector RFID | leer las manillas |
| Dentro del circuito | Un solo hilo (DHT22) | Pico ↔ sensor | temperatura y humedad |
| Dentro del circuito | PWM | Pico → servo, buzzer, LED RGB | mover, sonar, dar color |
| Red | Wi-Fi | Pico ↔ red `Wokwi-GUEST` | tener internet |
| Red | NTP (o HTTP `Date`) | Pico → servidor de hora | saber qué hora es |
| Mensajería | MQTT 3.1.1 | Pico ↔ broker ↔ backend | telemetría, eventos y comandos |
| Seguridad | TLS | sobre MQTT | cifrar y comprobar con quién hablas |
| Seguridad | HMAC-SHA256 | backend → Pico | firmar comandos y saldos |
| Panel | HTTP REST + SSE | backend ↔ navegador | el panel web en vivo |
| Nube | HTTPS (ThingSpeak) | backend ↔ ThingSpeak | dashboard y comandos desde la nube |
| Carga de vehículos | OCPP 1.6J sobre WebSocket | backend ↔ CSMS | hablar el idioma de los cargadores reales |

## Dentro del circuito

### I²C: el LCD

I²C es un bus de **dos cables**: SDA lleva los datos y SCL marca el ritmo.
Cada aparato del bus tiene una dirección y solo contesta cuando lo llaman
por ella. El LCD 16×2 tiene detrás una mochila PCF8574 en la dirección
`0x27`, conectada a GP4 (SDA) y GP5 (SCL) a 100 kHz.

Lo curioso es que la mochila solo tiene 8 salidas, así que cada letra viaja
partida en dos mitades de 4 bits (*nibbles*) y con un pulso en el pin EN para
que la pantalla la «trague». [lcd_i2c.md](lcd_i2c.md) lo cuenta paso a paso,
con el hexadecimal y los operadores de bits incluidos.

### SPI: el lector RFID

SPI es más rápido que I²C y usa **cuatro cables**: SCK (el reloj), MOSI (de
la Pico al lector), MISO (del lector a la Pico) y CS, que avisa «te hablo a
ti». El lector MFRC522 va en el bus SPI1 por hardware de la Pico, a 1 MHz,
en GP10 (SCK), GP11 (MOSI), GP8 (MISO) y GP13 (CS), más GP9 para reiniciarlo.

La Pico le pregunta cada 250 ms si hay una tarjeta cerca. Si la hay, lee su
UID, que es el número que identifica cada manilla. Por qué hubo que mover
pines para que SPI1 funcionara está en [circuito.md](circuito.md). Qué pasa
después con ese UID está en [ocpp_rfid.md](ocpp_rfid.md).

### Un solo hilo: el DHT22

El DHT22 usa un protocolo propio de **un solo cable** (GP28). La Pico tira
la línea abajo un momento para despertarlo, y el sensor responde con 40 bits
codificados en la *duración* de cada pulso: un pulso corto es un 0 y uno
largo es un 1. MicroPython ya trae el driver (`dht`), así que en el código
solo se ve `medir()` y leer el resultado. Lo único que hay que respetar es
no preguntarle más de una vez cada dos segundos.

El HC-SR04 se parece pero es aún más simple: la Pico manda un pulso de 10 µs
por TRIG y mide cuánto dura el pulso que vuelve por ECHO. Ese tiempo es el
viaje de ida y vuelta del sonido, y de ahí sale la distancia al vehículo.

### PWM: servo, buzzer y LED

PWM no es un protocolo de comunicación sino una forma de «dibujar» un valor
con una señal que se prende y se apaga muy rápido. Lo que importa es cuánto
tiempo está prendida en cada ciclo.

- El **servo** (GP3) espera 50 pulsos por segundo. El ancho del pulso, de
  0,5 a 2,5 ms, le dice a qué ángulo ponerse: bloqueado o libre.
- El **LED RGB** (GP22, GP21 y GP20) usa 1 kHz. Cuanto más ancho es el
  pulso, más brilla cada color.
- El **buzzer** (GP6) es pasivo: la frecuencia del PWM es la nota que suena.

Los pines y valores están en [circuito.md](circuito.md).

## Red y hora

### Wi-Fi

La Pico se conecta a `Wokwi-GUEST`, la red abierta que da el simulador. Si
falla, reintenta con espera creciente en vez de colgarse. Desde VS Code
puede llegar además a tu PC por el nombre `host.wokwi.internal`, y eso es lo
que permite el modo híbrido (más abajo).

### NTP, con HTTP de respaldo

Para que cada lectura tenga una hora fiable, la Pico pregunta la hora por
NTP a `pool.ntp.org` y, si no contesta, a `time.google.com`. Si los dos
fallan, hace una petición HTTP cualquiera y saca la hora de la cabecera
`Date` de la respuesta: es menos precisa pero casi nunca falla. En modo
local esa petición va al propio backend. Las marcas de tiempo se guardan en
milisegundos como enteros, para no perder precisión. Lo cuenta
[flujo_datos.md](flujo_datos.md), en «La hora y el orden».

## Mensajería: MQTT

MQTT es el corazón del proyecto. En vez de que la Pico y el backend se hablen
directamente, los dos se conectan a un **broker** que funciona como una
oficina de correos. Uno publica un mensaje en un **tópico** (una dirección,
como `ds8/evcharge/ev01/telemetry`) y el broker se lo entrega a todos los que
estén suscritos a ese tópico. Ninguno de los dos necesita saber dónde está
el otro.

La Pico usa un **cliente MQTT 3.1.1 propio**, escrito a mano en
`mqtt_client.py`. De MQTT aprovechamos cuatro ideas:

- **QoS 0 y QoS 1.** La telemetría va con QoS 0: se manda y ya, y si se
  pierde una lectura no pasa nada porque en 5 segundos llega otra. Eventos,
  comandos y ACK van con QoS 1: el broker confirma que recibió el mensaje y,
  si no, se reenvía.
- **Mensajes retenidos.** El broker guarda el último mensaje de `status` y
  de `idtags`. Quien se conecte tarde recibe enseguida si el nodo está en
  línea y la lista de saldos vigente.
- **Testamento (Last Will).** Al conectarse, la Pico deja dicho «si
  desaparezco, publica `offline` por mí». Si se corta la luz o la red, el
  broker lo publica solo y el panel se entera.
- **Keepalive.** Cada 30 segundos la Pico manda un «sigo vivo» (PINGREQ). Si
  tres seguidos quedan sin respuesta, da la conexión por muerta y reconecta.

La tabla con todos los tópicos, quién habla en cada uno y qué llevan está en
[arquitectura.md](arquitectura.md), en «Los mensajes MQTT». El viaje de un
dato y de un comando, en [flujo_datos.md](flujo_datos.md).

### Dos brokers: el modo híbrido

Hay dos brokers y la Pico prueba en orden:

1. El **broker local**, que vive dentro del backend
   (`host.wokwi.internal:8884`). Funciona sin internet.
2. **HiveMQ** (`broker.hivemq.com:8883`), el público, si el local no contesta.

El backend escucha en los dos y copia a HiveMQ lo que llega por el local,
así la nube sigue viendo los datos. Cómo se decide y qué pasa en cada caso
está en [arquitectura.md](arquitectura.md), en «Modo híbrido».

## Seguridad

### TLS

TLS es la capa que cifra la conexión y, sobre todo, **comprueba con quién
hablas**. Así nadie puede leer los mensajes por el camino ni hacerse pasar
por el broker.

- Con **HiveMQ** (puerto 8883), la Pico verifica el certificado del broker.
- Con el **broker local** (puerto 8884), el backend crea su propia autoridad
  certificadora (CA) y la Pico solo acepta certificados firmados por ella.

[seguridad.md](seguridad.md) explica las dos, y cómo probarlas con
`scripts/ver_tls.py`.

### HMAC-SHA256: comandos y saldos firmados

TLS protege el camino, pero el broker público lo puede usar cualquiera, así
que cualquiera podría publicar un comando en el tópico `cmd`. Para evitarlo,
el backend **firma** cada comando con HMAC-SHA256 y una clave que solo
conocen él y la Pico (`CMD_KEY`). La Pico recalcula la firma y, si no
coincide, descarta el comando. Además, cada comando lleva una marca de
tiempo y un id, para que nadie pueda grabar uno válido y repetirlo más
tarde. La lista de manillas con su saldo va firmada igual. Todo está en
[seguridad.md](seguridad.md), en «Comandos firmados».

## El panel web: HTTP REST y SSE

El panel (`http://127.0.0.1:8765`) usa dos formas de HTTP:

- **REST** para las acciones: el navegador pide el estado
  (`GET /api/estado`) o manda un comando (`POST /api/comando`).
- **SSE** (*Server-Sent Events*) para lo que pasa en vivo: el navegador abre
  `/api/eventos` y el backend le va empujando cada lectura y cada evento
  apenas llegan, sin que la página tenga que preguntar a cada rato.

Para entrar hay que iniciar sesión. El panel deja una cookie firmada, y los
scripts pueden usar Basic Auth. Está en [seguridad.md](seguridad.md), en
«Ponerle clave al panel».

## La nube: ThingSpeak por HTTPS

ThingSpeak no usa MQTT en este proyecto, sino peticiones **HTTPS** simples:

- **update**: cada 20 segundos el backend manda las 8 variables al canal, y
  ThingSpeak dibuja las gráficas.
- **TalkBack**: es una cola de órdenes en la nube. El operador deja ahí un
  comando (por ejemplo `set_limit:7.5`), el backend lo recoge, lo firma y se
  lo manda a la Pico por MQTT.

Cómo crear el canal y cuidar las claves está en
[plataforma_nube.md](plataforma_nube.md).

## OCPP 1.6J

OCPP es el idioma estándar que hablan los cargadores de autos eléctricos con
su central (la **CSMS**). La versión 1.6J manda mensajes JSON sobre un
**WebSocket**, una conexión que queda abierta en los dos sentidos.

La Pico no habla OCPP: lo hace el **backend en su nombre**. Traduce lo que
pasa en el nodo a mensajes OCPP. Al conectarse manda `BootNotification`,
`StatusNotification` y `Heartbeat`; cuando pasan una manilla manda
`Authorize`; y al empezar y terminar una carga manda `StartTransaction` y
`StopTransaction`. Si la CSMS pide arrancar o parar a distancia, el backend
lo convierte en un comando firmado para la Pico. Para la demo hay una CSMS
de prueba en `ws://127.0.0.1:8765/ocpp/ev01`.

Todo el detalle, con la tabla de cómo se traduce cada cosa y lo que no
hace, está en [ocpp_rfid.md](ocpp_rfid.md).
