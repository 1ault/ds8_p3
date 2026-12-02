# Cómo está pensado el sistema

**EV SmartCharge** simula un edificio con paneles solares que comparte su
conexión a la red eléctrica con un cargador de autos eléctricos de 7,4 kW.
El problema que resuelve es sencillo de contar: si el cargador toma toda la
potencia que puede, en las horas en que el edificio consume mucho se pasa del
límite contratado con la distribuidora. Así que alguien tiene que decidir,
segundo a segundo, cuánta potencia le toca al auto. Ese alguien es una
Raspberry Pi Pico W.

Este documento explica cómo se reparte el trabajo entre las piezas del
sistema y por qué se tomaron las decisiones que se tomaron.

![Arquitectura](img/arquitectura.png)

## La vista de pájaro

Son cuatro capas que se hablan en cadena. La Pico tiene **dos caminos** para
llegar al backend: uno local, dentro de la misma computadora, y otro por
internet. Es lo que llamamos el modo híbrido (lo explicamos más abajo).

```
┌──────────────────────────────┐  MQTT + TLS   ┌──────────────────────────┐
│ DISPOSITIVO                  │  (respaldo)   │ BROKER EN LA NUBE        │
│ Raspberry Pi Pico W          │──────────────►│ HiveMQ                   │
│ MicroPython + asyncio        │               │ broker.hivemq.com:8883   │
│ 4 sensores · 5 actuadores    │               └────────────▲─────────────┘
└──────────────┬───────────────┘                            │ copia
               │ MQTT + TLS (primero)                       │
┌──────────────▼────────────── tu computadora ──────────────┴─────────────┐
│ BROKER LOCAL :8884  ───►  BACKEND PYTHON (asyncio)                      │
│ (dentro del backend)      puente MQTT · comandos con ACK                │
│                           SQLite · API REST + panel SSE                 │
│                           cliente ThingSpeak ─────────► ThingSpeak      │
└──────────────────────────────────────┬──────────────────────────────────┘
                                       │ HTTP / SSE
                          ┌────────────▼─────────────┐
                          │ USUARIO                  │
                          │ panel web del operador   │
                          │ canal de ThingSpeak      │
                          │ TalkBack (nube → nodo)   │
                          └──────────────────────────┘
```

La **Pico W** lee los sensores, decide y actúa por su cuenta. Esto es
importante: si se cae Internet, el cargador sigue protegiéndose. Un E-STOP o
una sobretemperatura se atienden en el propio nodo, sin esperar a nadie.

El nodo publica lo que ve en un **broker MQTT**, que hace de buzón: el nodo
deja mensajes y quien esté suscrito los recoge. Primero prueba el broker que
trae el propio backend, en la misma computadora, y si no contesta usa el
broker público de HiveMQ.

Del otro lado está un **backend en Python** que guarda todo en SQLite, sirve
un panel web en vivo y sube los datos a ThingSpeak. Y arriba de todo está la
**persona**: un operador que mira el panel, o la distribuidora que manda
órdenes desde la nube.

### ¿Por qué no conectar la Pico directo a la nube?

Es una pregunta que suele salir, y la respuesta tiene tres partes.

Primero, **SQLite no cabe en la Pico**. El histórico de lecturas, los
eventos y la auditoría de comandos necesitan un lugar con disco de verdad.

Segundo, **los comandos merecen cuidado**. Antes de mandarle una orden al
cargador, el backend revisa que sea válida, la anota en la base de datos y
espera a que el nodo confirme que la ejecutó. Si la confirmación no llega,
queda registrada como `TIMEOUT`. Hacer eso directo desde ThingSpeak no es
posible.

Tercero, **el panel tiene que funcionar aunque la nube no**. El histórico y
la interfaz no dependen de ThingSpeak; la nube es un complemento.

## El nodo: la Pico W

### Qué tiene conectado

| Componente | Qué tipo de pieza es | Pin | Qué representa |
|---|---|---|---|
| DHT22 | sensor digital | GP28 | la temperatura y humedad del cargador |
| Fotorresistencia (LDR) | sensor analógico | GP26 | la luz del sol, que se traduce en generación solar (0–6 kW) |
| Potenciómetro | sensor analógico | GP27 | lo que consume el edificio (0–10 kW) |
| HC-SR04 | sensor ultrasónico | GP17 / GP16 | si hay un auto en la plaza (a menos de 60 cm) |
| Pulsador rojo | entrada por interrupción | GP19 | la parada de emergencia (E-STOP) |
| Pulsador verde | entrada por interrupción | GP18 | empezar o terminar la sesión, y salir de una falla |
| Relé | salida digital | GP2 | el contactor que deja pasar la energía al auto |
| Servo | salida PWM | GP3 | el seguro que traba el conector |
| LED RGB | salida PWM | GP22 / GP21 / GP20 | el color del estado del cargador |
| Buzzer | salida PWM | GP6 | avisos y la sirena de falla |
| LCD 16×2 I²C | salida I²C | GP4 / GP5 | potencias, estado y energía de la sesión |
| Lector RFID MFRC522 | entrada SPI1 | GP8, GP9, GP10, GP11, GP13 | identificar la manilla que paga la sesión (`firmware/rfid.py`) |

El detalle del cableado, los colores y lo que cambiaría en un montaje físico
está en [`circuito.md`](circuito.md). El pago con tarjeta se explica en
[`ocpp_rfid.md`](ocpp_rfid.md).

### Cómo está organizado el firmware

El firmware está partido en 19 módulos pequeños, cada uno con una sola
responsabilidad:

| Módulo | De qué se encarga |
|---|---|
| `main.py` | conecta el Wi-Fi antes que nada y arranca el programa |
| `config.py` | reúne en un solo lugar pines, umbrales, tiempos y tópicos |
| `app.py` | arma todas las piezas, publica mensajes y guarda el estado |
| `microgrid.py` | la lógica pura: cuánta potencia hay, en qué estado está el cargador y cuánta energía lleva la sesión |
| `sensors.py` | lee los sensores y tolera que alguno falle |
| `actuators.py` | maneja relé, servo, LED, buzzer y LCD |
| `lcd_i2c.py` | habla con el LCD a través del chip PCF8574 |
| `storage.py` | guarda en la flash las lecturas, los eventos y lo que falta por enviar |
| `clock.py` | pone la hora (por NTP o, si no se puede, por HTTP) |
| `net.py` | conecta el Wi-Fi y reintenta si falla |
| `mqtt_client.py` | un cliente MQTT escrito para este proyecto |
| `inputs.py` | atiende los pulsadores y filtra los rebotes |
| `control.py` | el ciclo de cada segundo: sensores, decisión, actuadores y LCD |
| `commands.py` | recibe los comandos remotos y la lista de saldos, los valida y responde |
| `rfid.py` | lee el lector de manillas MFRC522 |
| `billetera.py` | guarda la copia local de los saldos y cobra aunque no haya internet |
| `network_runner.py` | mantiene viva la conexión y vacía la cola pendiente |
| `tasks.py` | lanza las tareas de fondo y registra si alguna falla |
| `utils.py` | pequeñas utilidades compartidas |

La separación más importante es la que hay entre `microgrid.py` y el resto.
Toda la lógica de decisión vive ahí, sin tocar ningún pin. Gracias a eso se
puede probar en una computadora normal, sin placa ni simulador. Los módulos
de hardware (`sensors.py`, `actuators.py`, `lcd_i2c.py`, `net.py`) solo
traducen entre esa lógica y el mundo físico. El recorrido módulo por módulo
está en [`firmware/README.md`](firmware/README.md).

### Programado por eventos

El enunciado pide programación orientada a eventos, y el firmware no tiene
ningún bucle que se quede esperando. Las cosas pasan porque algo las
dispara:

- Los **pulsadores** generan una interrupción de hardware al presionarse.
- Un **temporizador de hardware** despierta al ciclo de control una vez por
  segundo.
- Los **comandos MQTT** llegan cuando llegan, y el cliente avisa.
- Si se **cae la conexión**, un evento despierta a la tarea de red.

Las interrupciones hacen lo mínimo posible: anotan qué pasó y despiertan a
una tarea de `asyncio`, que es la que hace el trabajo de verdad. Así una
interrupción nunca se queda colgada a mitad de algo largo. El filtro contra
rebotes de los pulsadores es de 250 ms.

En paralelo corren varias tareas: el control (cada segundo), la atención de
los pulsadores, la conexión de red, un "latido" cada 30 s que imprime cómo
está el nodo y cuánta memoria le queda, y dos tareas pequeñas que hacen
parpadear el LED y sonar el buzzer. La telemetría sale cada 5 segundos y el
registro local se escribe cada 10.

## Los estados del cargador

![Máquina de estados](img/fsm.png)

El cargador siempre está en uno de cinco estados:

| Estado | Qué significa | Relé | Potencia |
|---|---|---|---|
| `AVAILABLE` | la plaza está vacía | abierto | 0 |
| `CONNECTED` | hay un auto, pero nadie inició la carga | abierto | 0 |
| `CHARGING` | está cargando con al menos 1,4 kW | cerrado | la calculada |
| `PAUSED` | la sesión sigue, pero no hay potencia suficiente | abierto | 0 |
| `FAULT` | hubo un E-STOP o se calentó demasiado | abierto | 0 |

Cada cambio de estado genera un evento (`state`, `session_start`,
`session_end`, `fault`, `grid_overload`, `grid_normal`) que viaja al backend.
De `FAULT` solo se sale con un reset explícito, ya sea con el botón verde o
por comando. El E-STOP también se puede activar a distancia, pero el botón
físico siempre tiene prioridad porque entra por interrupción.

## Cómo se decide cuánta potencia darle al auto

El cálculo está en `microgrid.power_budget()` y depende del modo de carga:

```
eco:          disponible = pv_kw - load_kw
normal/fast:  disponible = grid_limit_kw + pv_kw - load_kw

kw = min(disponible, charger_max_kw)          # 7,4 kW
si hay demand_response y el modo no es fast:
    kw = min(kw, dr_limit_kw)
si temp_c >= 40 °C:
    kw = min(kw, charger_max_kw / 2)
kw = max(0, kw)
```

Dicho en palabras: en modo **normal** el auto puede usar lo que deja libre el
edificio dentro del límite de la red (9 kW), más lo que aporte el sol, hasta
el máximo del cargador. En modo **eco** solo usa el excedente solar. En modo
**fast** ignora el tope que haya pedido la distribuidora.

Hay dos protecciones por temperatura: a partir de 40 °C la potencia se
reduce a la mitad, y a 55 °C el cargador entra en falla y pide un reset.

Y hay un mínimo: por debajo de 1,4 kW (6 A, lo que marca la norma IEC 61851)
no tiene sentido cargar, así que la sesión se pausa en lugar de cortarse.
Cuando vuelve a haber potencia, sigue sola.

Además, el nodo calcula cuánto se está tomando de la red
(`grid_kw = load_kw + charge_kw - pv_kw`). Si eso supera el límite, avisa con
un evento `grid_overload`, y cuando se normaliza, con `grid_normal`.

## La hora y lo que se guarda en el nodo

La Pico W no tiene un reloj con batería, así que al arrancar no sabe qué
hora es. `clock.py` la pregunta por NTP y, si ese puerto está bloqueado (pasa
en algunas redes), la saca de la cabecera `Date` de una petición HTTP.

Cada mensaje sale con cuatro datos de tiempo y orden:

- `ts_ms`: los milisegundos desde 1970 como número **entero**. No se usa
  decimal porque los números con decimales de la Pico son de 32 bits y
  perderían precisión.
- `iso`: la misma hora en texto legible (UTC).
- `seq`: un contador que nunca retrocede, guardado en la flash.
- `synced`: si el reloj estaba sincronizado o no.

En la flash de la Pico se guardan cuatro archivos:

| Archivo | Qué contiene |
|---|---|
| `/data/lecturas.csv` | una fila por muestra; cuando crece, rota a `lecturas.1.csv` |
| `/data/eventos.jsonl` | los eventos y los comandos ejecutados |
| `/data/pendientes.jsonl` | los mensajes que no se pudieron enviar |
| `/data/estado.json` | contadores, energía total, sesión, arranques y ajustes |

`estado.json` se escribe primero en un archivo temporal y después se renombra.
El renombrado es atómico, así que si la placa se apaga a mitad de camino
nunca queda un archivo a medias. Y si no hay broker, la telemetría se guarda
en la cola de pendientes y se reenvía cuando vuelve la conexión.

## Los mensajes MQTT

Todos los tópicos empiezan con `ds8/evcharge/ev01/`:

| Tópico | Quién habla | QoS | Qué lleva |
|---|---|---|---|
| `telemetry` | nodo → backend | 0 | potencias, temperatura, estado, energía, `seq` y `ts_ms` |
| `events` | nodo → backend | 1 | cambios de estado, E-STOP, fallas, sobrecargas y fin de sesión |
| `status` | nodo → backend | 1, retenido | `online` u `offline` (este último lo publica el broker si el nodo desaparece) |
| `ack` | nodo → backend | 1 | la respuesta a cada comando |
| `history` | nodo → backend | 1 | las últimas lecturas guardadas en la flash |
| `cmd` | backend → nodo | 1 | el comando firmado: `{v: 2, body, sig}`, y dentro de `body` van `id`, `dev`, `cmd`, `args`, `source` y `ts_ms` |
| `idtags` | backend → nodo | 1, retenido | la lista de manillas con su saldo, firmada igual que los comandos (ver «¿Y si se cae internet?») |

Los comandos que entiende el nodo son `start`, `stop`, `reset`, `estop`,
`ping`, `set_mode`, `set_limit`, `demand_response`, `history` y `mute`.

MicroPython no trae un cliente MQTT completo, así que el proyecto tiene el
suyo (`mqtt_client.py`). Hace lo necesario: se conecta dejando un "testamento"
(*Last Will*) para que el broker avise si el nodo se cae, se suscribe,
publica con QoS 0 y 1, mantiene viva la conexión y reconecta esperando cada
vez un poco más. Va por TLS en el puerto 8883 y valida el certificado del
broker. El backend, en cambio, usa `paho-mqtt`, también por TLS.

La telemetría lleva además la tarifa con la que la Pico cobra (`tariff`, en
USD por kWh). El panel la muestra en vivo junto con lo que va costando la
sesión.

## El backend

El backend es un servicio de Python con `asyncio`, repartido así:

| Módulo | De qué se encarga |
|---|---|
| `main.py` | arranca todo y sirve la API, el panel y el flujo de eventos en vivo |
| `config.py` | lee la configuración del `.env` |
| `mqtt_bridge.py` | se conecta a los dos brokers (local y HiveMQ), pasa los mensajes al bucle de `asyncio` y copia a HiveMQ lo que llega por el local |
| `broker_local.py` | un broker MQTT mínimo con TLS, para que todo funcione sin internet |
| `certificados.py` | crea la CA propia y el certificado del broker local |
| `storage.py` | todo lo que toca SQLite, siempre con consultas parametrizadas |
| `commands.py` | valida, envía y sigue cada comando hasta su confirmación |
| `cloud.py` | la conexión con ThingSpeak y TalkBack |
| `cli.py` | consultas de históricos desde la terminal |
| `auth.py` | el login del panel con una cookie firmada |
| `ocpp_gateway.py` | traduce MQTT a OCPP 1.6J y habla con la CSMS en nombre de la Pico |
| `ocpp_csms.py` | una CSMS mínima para la demo local, en `/ocpp/<id>` |
| `static/index.html` y `static/login.html` | el panel web y su página de entrada |

Por dentro corren tres tareas: una procesa lo que llega por MQTT, otra sube
datos a ThingSpeak cada 20 s y la tercera revisa cada 10 s si hay comandos
nuevos en TalkBack. Si OCPP está encendido, una cuarta tarea mantiene la
conexión con la CSMS (ver [`ocpp_rfid.md`](ocpp_rfid.md)). El panel se abre
en `http://127.0.0.1:<WEB_PORT>` (8765 por defecto), pide usuario y clave en
una página de login y después se actualiza solo, sin recargar la página.

## La nube

ThingSpeak cumple dos papeles: muestra un **dashboard** con 8 campos y, con
**TalkBack**, permite mandar órdenes desde la nube al nodo. Cómo se configura
está en [`plataforma_nube.md`](plataforma_nube.md). Si no hay claves, el
sistema funciona igual en local y el panel simplemente muestra la nube como
inactiva.

## Cuidar la memoria

La Pico W tiene 264 KB de RAM, y MicroPython compila los `.py` cada vez que
arranca, así que cada byte cuenta. Se tomaron algunas decisiones a propósito:

- **Nada de docstrings.** Las explicaciones van como comentarios con `#`, que
  no llegan a la memoria; los docstrings sí.
- **`const()` en todo `config.py`.** Así las constantes no ocupan espacio como
  variables globales.
- **Liberar memoria después de importar.** Un `gc.collect()` justo después de
  cargar la aplicación recupera lo que usó el compilador.
- **No agregar capas por agregar.** En `ds8_p2` usamos `hal.py` y `bus.py`
  para poder probar el hardware en la computadora. Aquí se priorizó la
  memoria: la misma separación existe, pero por módulos, sin objetos
  intermedios.

Con todo funcionando (Wi-Fi, MQTT, LCD, sensores y tareas), el latido del
nodo en Wokwi muestra cuánto queda libre:

```
[ev] latido estado=CONNECTED mqtt=True cola=0 irq=0 mem=146096
```

Unos **146 KB libres**, que es un margen cómodo.

## Lo que todavía no está resuelto

Vale la pena decirlo con claridad, sobre todo en la sustentación:

- El broker es **público**. El tráfico va cifrado con TLS y los comandos
  van firmados, así que nadie puede leer en el camino ni mover el cargador,
  pero cualquiera puede suscribirse a los tópicos o publicar telemetría
  falsa. Por eso no se mandan datos reales. Para producción haría falta un
  broker privado con usuario y clave.
- El panel escucha solo en `127.0.0.1` y tiene login si se define
  `PANEL_PASSWORD`. Sin ella queda abierto, así que no debe exponerse.
  Tampoco tiene HTTPS propio.
- El panel escapa todo lo que llega por MQTT antes de pintarlo, así que un
  mensaje del broker público no puede meter HTML en la página.
- No hay actualización remota del firmware (OTA). El *watchdog* de hardware
  sí está armado (ver [`seguridad.md`](seguridad.md)).
- El broker local no tiene usuario ni clave: solo escucha en `127.0.0.1`,
  así que nadie de afuera llega a él. Tampoco hace QoS 2 ni reenvía un
  mensaje QoS 1 que no se confirmó (la Pico ya tiene su propia cola).
- Si la Pico se pasó a HiveMQ porque el backend estaba apagado, se queda
  ahí hasta que esa conexión se corte. No es un problema (el backend la
  sigue viendo por HiveMQ), pero mientras tanto depende de internet.
- El pago con manilla es un saldo simulado, y OCPP 1.6J es mínimo: no
  implementa `Reset`, `GetConfiguration` ni la lista local de tarjetas.

Más detalle en [`seguridad.md`](seguridad.md).

## Modo híbrido: local y nube a la vez

Antes, la Pico y el backend solo se encontraban en HiveMQ, que está en
internet. Si se caía internet, cada uno seguía por su lado pero sin hablarse:
el panel se quedaba congelado aunque la Pico y el backend estuvieran en la
misma computadora. Era raro tener que salir a internet para hablar con
alguien que está al lado.

Ahora el backend trae **su propio broker MQTT** (`backend/broker_local.py`).
La Pico lo prueba primero y, si no contesta, se va a HiveMQ. Así tenemos las
dos cosas a la vez:

- **lo local**: el panel, SQLite, los comandos y el cobro funcionan con o
  sin internet;
- **lo virtual**: HiveMQ y ThingSpeak siguen recibiendo los datos cuando
  hay internet.

```
                      ┌──────────────── tu computadora ────────────────┐
 Pico W ── TLS ─────► │ broker local     ──►  backend  ──►  panel web   │
 (Wokwi)   :8884      │ 127.0.0.1:8884         │  SQLite                │
    │                 └────────────────────────┼────────────────────────┘
    │ si el local                              │ copia lo que llega
    │ no contesta                              ▼
    └────── TLS :8883 ──────────────────►  HiveMQ        ThingSpeak ◄── backend
                                       (broker en la nube)    (cada 20 s, por HTTPS)
```

### El proceso, paso a paso

1. **Arranca el backend** (`python -m backend.main`). Lo primero que hace es
   levantar el broker local en `127.0.0.1:8884`, con TLS. La primera vez
   crea los certificados en `data/certs/` (con el `openssl` que viene con
   Git para Windows) y escribe la CA en `firmware/secretos.py`, que es
   donde la Pico la va a buscar. No hay que instalar nada más: ni
   Mosquitto, ni Docker.
2. **El backend se conecta a los dos brokers** como cliente: al local y a
   HiveMQ. Los dos dejan lo que reciben en la misma cola, así que el resto
   del backend no se entera de por dónde llegó cada mensaje.
3. **La Pico prueba el broker local** en `host.wokwi.internal:8884`. Ese
   nombre lo da el simulador de Wokwi en VS Code y apunta a tu computadora.
   La Pico revisa el certificado con la CA propia, igual que revisa el de
   HiveMQ con la de Amazon. Hace dos intentos; si el backend está apagado,
   la conexión se rechaza enseguida y no se pierde tiempo.
4. **Si el local no contesta, la Pico usa HiveMQ**, como antes, con cinco
   intentos. Cuando una conexión se cae, vuelve a empezar por el local.
5. **Lo que llega al broker local se copia a HiveMQ**, con el mismo tópico.
   Así quien mire HiveMQ ve lo mismo que antes. La copia vuelve al backend
   por su suscripción a HiveMQ; el backend la reconoce (compara el contenido
   con lo que acaba de copiar) y la descarta, para no procesarla dos veces.
6. **Los comandos y la lista de manillas se publican en los dos brokers.**
   Así le llegan a la Pico esté donde esté.
7. **ThingSpeak no cambia**: el backend le sube la última lectura cada
   20 s, si hay internet.

La Pico avisa en su mensaje de `status` por qué broker está conectada, y el
panel lo muestra: arriba aparece «local ✓ · HiveMQ ✓» (verde si están los
dos, amarillo si queda uno) y el nodo dice «en línea (vía local)».

### Qué pasa en cada caso

| Situación | La Pico usa | Panel local | HiveMQ | ThingSpeak |
|---|---|---|---|---|
| Todo funcionando | el local | en vivo | recibe la copia | recibe la lectura |
| Sin internet, backend prendido | el local | **en vivo**, con comandos | no | no |
| Backend apagado, con internet | HiveMQ | apagado | recibe directo de la Pico | no (lo sube el backend) |
| Backend apagado y sin internet | ninguno | apagado | no | no |

En el último caso la Pico sigue cargando y cobrando sola y guarda lo que no
pudo mandar en su cola (lo explicamos en la sección siguiente).

Ojo con un detalle: lo que pasó mientras no había internet **no se copia
después** a HiveMQ ni a ThingSpeak. HiveMQ no guarda historial, y a
ThingSpeak solo se le sube la última lectura. El historial completo queda en
SQLite, que es el que manda.

### La hora sin internet

La Pico pide la hora a NTP y, si no puede, a la cabecera `Date` de Google.
Sin internet no hay ninguno de los dos, así que, como último recurso, se la
pide al backend (`host.wokwi.internal:8765`, el puerto del panel). La hora de
la computadora es buena, y con un segundo de precisión alcanza.

Y si todavía no tiene hora, el TLS con el broker local igual funciona: los
certificados valen desde 2020, y la Pico arranca creyendo que es 2021.

### Cómo se configura

Viene encendido. En el `.env`:

```
LOCAL_BROKER=1          # 0 = solo HiveMQ, como antes
LOCAL_BROKER_PORT=8884
LOCAL_BROKER_TLS=1
```

En la Pico, el broker local se usa solo si `MQTT_CA_LOCAL` tiene algo en
`secretos.py`. Si está vacía, la Pico va directo a HiveMQ. El host y el
puerto están en `config.py` (`MQTT_LOCAL_HOST`, `MQTT_LOCAL_PORT`). En una
Pico de verdad, `MQTT_LOCAL_HOST` sería la IP de la computadora en la red
de la casa, y habría que agregar esa IP al certificado.

Después de que el backend escriba la CA en `secretos.py` hay que volver a
subir el firmware, para que la Pico la tenga.

### Cómo lo probamos

- Siete pruebas en `tests/test_modo_hibrido.py` (ver
  [`pruebas.md`](pruebas.md)). Usan el cliente MQTT **del firmware** contra
  el broker local, con TLS de verdad: la Pico publica y el backend recibe,
  los retenidos llegan a quien se suscribe tarde, el testamento sale cuando
  la Pico desaparece, un broker con un certificado de otra CA se rechaza, el
  eco de la copia se descarta, y la Pico pasa a HiveMQ si el local no
  contesta.
- Con el backend corriendo, una «Pico» de prueba (el mismo cliente del
  firmware, desde la computadora) se conectó por TLS al broker local, y su
  mensaje apareció en HiveMQ gracias a la copia.
- En Wokwi, desde VS Code. Con el backend apagado, la Pico probó el local
  dos veces y se fue a HiveMQ. Con el backend prendido, se conectó al local
  (`MQTT conectado con TLS (certificado verificado) a
  host.wokwi.internal:8884`). Mientras tanto, un oyente en HiveMQ veía
  llegar su telemetría por la copia del backend, ThingSpeak recibía los
  datos sin errores y la billetera quedó al día.

## ¿Y si se cae internet?

Con el modo híbrido, si el backend está prendido, **el panel sigue en
vivo**: la Pico le habla por el broker local. Lo que se pierde es la parte
de internet: HiveMQ, ThingSpeak y TalkBack. Lo que sigue en esta sección
explica qué pasa cuando la Pico se queda **sin ningún broker** (por ejemplo,
backend apagado y sin internet), y cómo cobra en ese caso.

Lo que **sigue funcionando** en la Pico:

- el control de carga completo: sensores, la máquina de estados, el reparto
  solar, el relé, el LCD, el LED, el buzzer y los dos botones;
- la parada de emergencia y el corte por temperatura, que no dependen de la
  red;
- el lector RFID **y el cobro**: la Pico tiene su propia copia de las
  manillas y sus saldos (lo explicamos más abajo);
- el registro en la flash: las lecturas en un CSV y los eventos en un
  archivo, que se rotan para no llenarla;
- la hora, que sigue contando desde la última sincronización.

Lo que se **guarda para después**: la telemetría (una de cada dos muestras),
los eventos y los ACK van a una cola en la flash, de hasta 200 mensajes.
Cuando vuelve la conexión, la Pico los manda en orden y el backend los
guarda sin duplicar, porque cada uno trae su `seq` y su hora. 200 mensajes
alcanzan para una media hora de cortes; si el corte dura más, los mensajes
nuevos ya no entran en la cola.

Lo que **no funciona** mientras la Pico no tiene broker:

- el panel ve los últimos datos y muestra el aviso de "sin datos nuevos";
- los comandos del panel y de OCPP terminan en `TIMEOUT`, porque no llegan.
  Y si un comando quedara demorado en algún lado, al llegar más de 5
  minutos tarde la Pico lo rechazaría por vencido;
- ThingSpeak no recibe datos;
- las recargas y los bloqueos que hagas en el panel no le llegan a la Pico
  hasta que vuelve la conexión.

### Cómo se cobra sin internet

El saldo oficial de cada manilla vive en SQLite, en el backend. Pero si la
Pico tuviera que preguntarle al backend cada vez que pasa una manilla, sin
internet no podría cobrar. Por eso la Pico guarda **su propia copia**:

1. Cada vez que cambia un saldo, el backend publica la lista completa de
   manillas (uid, nombre, saldo y si está activa) en el tópico `idtags`. Va
   **firmada** con la misma clave que los comandos y **retenida** en el
   broker, así que la Pico la recibe apenas se conecta, aunque se haya
   publicado mientras estaba apagada.
2. La Pico revisa la firma y la hora de la lista. Si es más vieja que la que
   ya tiene, la descarta: así nadie puede reenviar una lista de antes, con
   más saldo. La guarda en la flash (`/data/billetera.json`).
3. Cuando pasa una manilla, la Pico decide sola, sin preguntar a nadie: si
   no la conoce, está bloqueada o no le queda saldo, no carga.
4. Durante la carga, si lo gastado llega al saldo, la Pico corta la sesión
   con el motivo `saldo agotado`.
5. Al terminar, anota el cobro como **pendiente**, con un número de pago al
   azar (`pago`), y lo descuenta de su copia. El `session_end` lleva ese
   número.
6. Cuando el `session_end` llega al backend (en el momento o al volver
   internet, desde la cola), el backend cobra y guarda el `pago`. Si le
   llegara dos veces, no cobra dos veces.
7. La siguiente lista trae ese `pago` en `cobrados`, y la Pico borra el
   pendiente, porque el descuento ya viene incluido en el saldo nuevo.

Es como un kiosco de feria sin señal: el cajero tiene la libreta con el
saldo de cada cliente, anota cada venta en una hoja aparte y, al volver a
la oficina, entrega la hoja. Con la libreta nueva tacha lo que ya quedó
registrado.

El backend también guarda los eventos si es él el que se cae: se conecta al
broker con una sesión persistente, así que el broker le guarda los eventos
con QoS 1 hasta que vuelve.

Lo probamos en Wokwi apuntando la Pico a un broker que no existe. Una
manilla con 0,01 USD empezó a cargar, la Pico la cortó por `saldo agotado`
y, al pasarla de nuevo, la rechazó por `sin saldo`. Otra manilla cargó y
cobró 0,029 USD sin red. Al volver la conexión, la Pico reenvió 52 mensajes
guardados, el backend cobró las dos sesiones y el saldo quedó igual en los
dos lados (9,936 USD).

Quedan dos límites, y conviene decirlos:

- si un corte dura tanto que la cola de 200 mensajes se llena, el
  `session_end` de alguna sesión puede perderse. La Pico sí lo descontó,
  pero el backend nunca lo cobra, y ese pendiente queda guardado en la Pico
  (hasta 50);
- si la Pico nunca recibió una lista (por ejemplo, la primera vez que
  arranca y sin internet), no autoriza ninguna manilla. El botón de sesión
  sigue funcionando.

Para no llegar a este caso está el modo híbrido de la sección anterior: con
el backend prendido, la Pico tiene broker aunque no haya internet.

## Las decisiones que tomamos y por qué

| Decisión | El motivo |
|---|---|
| Escribir nuestro propio cliente MQTT | MicroPython no trae uno con *Last Will*, QoS 1 y reconexión; el propio no agrega dependencias |
| Separar la lógica en `microgrid.py` | se puede probar en la computadora (94 pruebas) sin placa ni Wokwi |
| SQLite en el backend | el histórico y la auditoría necesitan un disco que la Pico no tiene |
| SSE en lugar de WebSocket para el panel | los datos van en un solo sentido, el navegador reconecta solo y no hace falta otra librería |
| Un backend en medio | valida y audita los comandos, reintenta y desacopla la nube |
| La hora como entero | los decimales de 32 bits de la Pico perderían precisión |
| `INSERT OR IGNORE` con clave única | si la cola offline reenvía un mensaje repetido, la base no lo duplica |
| Un broker local dentro del backend, además de HiveMQ | el panel funciona sin internet y la nube sigue recibiendo cuando hay; no hay que instalar Mosquitto |
| Escribir el broker local en vez de usar uno hecho | no agrega dependencias y hace solo lo que el proyecto usa (unas 300 líneas) |
