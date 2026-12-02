# Entender el proyecto de punta a punta

Si es la primera vez que abres este repositorio, empieza por aquí. La idea es
que en diez minutos sepas qué hace el sistema, por dónde viaja un dato, qué
archivo tocar cuando quieras cambiar algo y qué preguntas suele hacer el
jurado.

## La idea en pocas palabras

Una **Pico W** hace de cargador para un auto eléctrico. Mide cuánto sol hay,
cuánto consume el edificio, a qué temperatura está y si hay un auto
estacionado. Con eso decide cuánta potencia puede darle al auto sin pasarse
del límite de la red. Después mueve sus actuadores: el relé, el servo que
traba el conector, el LED RGB, el buzzer y la pantalla LCD. Y todo lo que
pasa lo cuenta por **MQTT** a un **backend en Python**, que lo guarda en
**SQLite**, lo muestra en un **panel web** y lo sube a **ThingSpeak**.

## Quién hace qué

Hay tres piezas, y cada una tiene un trabajo claro:

| Pieza | Qué hace | Dónde está |
|---|---|---|
| El nodo | lee los sensores, decide el estado, mueve los actuadores y publica | `firmware/` (MicroPython) |
| El broker | lleva y trae los mensajes: telemetría, eventos, comandos y confirmaciones | HiveMQ público |
| El backend | guarda todo, valida los comandos, sirve el panel y habla con la nube | `backend/` (Python con asyncio) |

## El viaje de una lectura

Así llega una lectura desde los sensores hasta tu pantalla:

```
DHT22 / LDR / potenciómetro / HC-SR04
        │
        ▼
sensors.py ──► microgrid.step() ──► actuators.py
        │                 │
        │                 └── eventos: cambio de estado, falla, sesión
        ▼
app.py _stamp() ──► mqtt_client.py ──► HiveMQ
                                      │
                                      ▼
                         backend/mqtt_bridge.py
                                      │
                    ┌─────────────────┼─────────────────┐
                    ▼                 ▼                 ▼
             storage.py          panel (SSE)        cloud.py
             (SQLite)           (navegador)       (ThingSpeak)
```

Cada mensaje sale "sellado": lleva la hora en milisegundos (`ts_ms`), la
misma hora en texto (`iso`), un número de secuencia (`seq`) y una marca de si
el reloj estaba sincronizado (`synced`). Si en ese momento no hay broker, el
mensaje se guarda en `pendientes.jsonl` dentro de la Pico y se reenvía cuando
vuelve la conexión.

## El viaje de un comando

En el otro sentido, una orden desde el panel hace este camino:

```
panel / CLI / TalkBack
        │
        ▼
backend/commands.py (lista de comandos permitidos + registro + firma HMAC)
        │
        ▼
MQTT ds8/evcharge/ev01/cmd
        │
        ▼
firmware/commands.py (revisa firma, destino, hora e id) ──► microrred / actuadores
        │
        ▼
MQTT .../ack (id, ok, resultado)
        │
        ▼
el backend cierra el comando con su latencia (o TIMEOUT a los 8 s)
```

Lo importante es que ninguna orden se pierde en silencio: o vuelve su
confirmación, o queda marcada como `TIMEOUT`.

## Los cinco estados del cargador

El cargador siempre está en uno de estos estados, y el relé solo se cierra en
uno de ellos:

| Estado | Cuándo | Relé |
|---|---|---|
| `AVAILABLE` | no hay auto | abierto |
| `CONNECTED` | hay auto, pero no hay sesión | abierto |
| `CHARGING` | hay sesión y al menos 1,4 kW disponibles | cerrado |
| `PAUSED` | hay sesión, pero no alcanza la potencia | abierto |
| `FAULT` | se pulsó el E-STOP o la temperatura llegó a 55 °C | abierto, hasta que alguien haga reset |

## Cómo decide cuánta potencia dar

La cuenta es sencilla:

```
modo normal o fast:  disponible = 9 kW de red + solar − consumo del edificio
modo eco:            disponible = solar − consumo del edificio

potencia = lo disponible, pero nunca más de 7,4 kW
si la distribuidora pidió un tope (y no es modo fast): tampoco más que ese tope
si la temperatura pasa de 40 °C: tampoco más de 3,7 kW
```

Si lo que queda es menos de **1,4 kW** (unos 6 A), no vale la pena cargar y
el cargador pasa a `PAUSED`.

## Qué archivo tocar

El firmware está repartido en varios módulos pequeños, cada uno con un
trabajo. Esta tabla te dice dónde mirar según lo que quieras cambiar:

| Quiero cambiar… | Dónde |
|---|---|
| un pin, un tiempo o un límite | `firmware/config.py` |
| cómo se decide la potencia o los estados | `firmware/microgrid.py` |
| cómo se lee un sensor | `firmware/sensors.py` |
| cómo se mueve un actuador | `firmware/actuators.py` |
| el ciclo de medir, decidir y actuar | `firmware/control.py` |
| lo que hacen los botones | `firmware/inputs.py` |
| WiFi, reloj, MQTT y cola offline | `firmware/network_runner.py`, `firmware/net.py`, `firmware/clock.py` |
| un comando que recibe el nodo | `firmware/commands.py` y `backend/commands.py` |
| la firma de comandos, el TLS y el watchdog | `firmware/utils.py`, `firmware/mqtt_client.py`, `firmware/app.py` (ver [`seguridad.md`](seguridad.md)) |
| cómo se arma todo al arrancar | `firmware/app.py` |
| una tabla o consulta SQL | `sql/schema.sql`, `sql/consultas.sql` |
| la API o el panel | `backend/main.py`, `backend/static/index.html` |
| el login del panel | `backend/auth.py`, `backend/static/login.html` |
| OCPP | `backend/ocpp_gateway.py`, `backend/ocpp_csms.py` (ver [`ocpp_rfid.md`](ocpp_rfid.md)) |
| la nube | `backend/cloud.py` y el `.env` |
| el circuito | `firmware/diagram.json` (ver [`circuito.md`](circuito.md)) |

## Para la sustentación

Estas son las preguntas que más probablemente salgan, con una respuesta
corta para cada una:

- **¿Para qué un backend, si la Pico ya publica?** SQLite no cabe en la Pico.
  Además, el backend valida y registra los comandos, reintenta lo que falla y
  separa a ThingSpeak del resto, para que si la nube se cae no se caiga todo.
- **¿Cómo sabes que un comando llegó?** Se manda con QoS 1 y el nodo responde
  con un ACK que trae el mismo `id`. Si en 8 segundos no hay respuesta, queda
  como `TIMEOUT`.
- **¿Cómo evitas lecturas duplicadas?** La base tiene una restricción única
  sobre dispositivo, secuencia y hora del nodo, y se inserta con
  `INSERT OR IGNORE`. Reenviar la misma lectura no hace nada.
- **¿Qué pasa si se cae el WiFi?** El nodo guarda los mensajes en
  `pendientes.jsonl`, el broker avisa con el *Last Will* que quedó `offline`,
  y al reconectar se reenvía lo pendiente.
- **¿Y si se cae la nube?** Todo sigue funcionando en local; el panel
  simplemente muestra la nube como inactiva.
- **¿Por qué `const()` y nada de docstrings?** Para ahorrar RAM en la Pico.
  Los comentarios con `#` no llegan al bytecode; los docstrings sí.
- **¿Qué falta?** Regenerar el informe, las capturas y el ZIP de Wokwi con
  la versión final (que ya incluye el RFID y el saldo), y preparar la
  presentación. El detalle está en
  [`checklist.md`](checklist.md).

## Palabras que vas a ver mucho

- **Presupuesto:** los kW que el cargador puede tomar sin pasarse del límite
  de la red.
- **Derate:** bajar la potencia a la mitad cuando hace demasiado calor.
- **Sesión:** el tiempo entre un `start` y un `stop`, o hasta que se va el
  auto.
- **Cola offline:** los mensajes que la Pico guarda en su memoria mientras no
  hay MQTT.
- **ACK:** la confirmación que manda el nodo con el `id` del comando y su
  resultado.
- **SSE:** el mecanismo con el que el servidor le va mandando datos al
  navegador para que el panel se actualice solo.
