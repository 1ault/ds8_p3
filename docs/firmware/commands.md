# Módulo `commands.py` — la ventanilla de comandos del nodo

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí y se ilustra con un mensaje real del proyecto.
> Archivo comentado: [`firmware/commands.py`](../../firmware/commands.py)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes y valores externos](#5-constantes-y-valores-externos)
6. [Clase `CommandService` y funciones](#6-clase-commandservice-y-funciones)
7. [Hardware y protocolos](#7-hardware-y-protocolos)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

El nodo sabe cargar un vehículo solo, pero el usuario y la nube necesitan
**darle órdenes en caliente**: arrancar, detener, cambiar el modo, limitar la
potencia, silenciar el buzzer, pedir el historial. Esas órdenes llegan por
MQTT como texto JSON y hay que **validarlas, ejecutarlas y confirmarlas** sin
romper el control eléctrico.

`commands.py` es exactamente eso:

- **Qué recibe:** un mensaje MQTT con el texto JSON del comando (bytes) y, ya
  parseado, un diccionario con `id`, `cmd`, `args` y `source`.
- **Qué devuelve:** un ACK JSON publicado en el tópico de respuestas, con el
  mismo `id`, un `ok` (`true`/`false`), el `result` y el estado de la FSM.
- **Quién lo llama:** `mqtt_client.py` invoca `on_mqtt_message` por cada
  mensaje recibido; `app.py` crea el servicio y lo engancha al cliente.
- **Qué pasa si falla:** el nodo sigue cargando. Un JSON inválido se descarta
  con un aviso en consola; un comando desconocido devuelve `ok=false`; un
  argumento fuera de rango se rechaza sin tocar la FSM ni la flash. La única
  acción que corta potencia es `estop`, y esa **siempre** se ejecuta.

La regla de oro del módulo: **no toca pines ni LCD**. Pide cambios a la FSM
(`app.cp`), a los ajustes (`app.settings`), a la flash (`app.store`) o al
buzzer (`app.buzzer`). El ciclo de control de `control.py` aplica el hardware
en el siguiente segundo.

## 2. Analogía cotidiana

Es la **ventanilla de trámites de una oficina**. El público (la nube) deja un
formulario escrito a mano (el JSON) en la bandeja correcta. El empleado primero
verifica que el papel sea legible; si está roto, lo rompe y sigue atendiendo
(JSON inválido). Si se entiende, mira el número de trámite (`cmd`), lo ejecuta
y entrega un **recibo con el mismo número de expediente (`id`) que decía el
formulario** (el ACK), guardando una copia en el archivo por si alguien
reclama después (la flash).

Hay diez trámites posibles. Si alguien inventa uno, la ventanilla responde
"trámite desconocido" y no pasa nada más.

## 3. Glosario

| Término | Definición | Analogía | Ejemplo del proyecto |
|---|---|---|---|
| MQTT | Protocolo de mensajería *publish/subscribe* sobre TCP | Oficina de correos con casilleros | `broker.hivemq.com:1883` |
| Broker | Servidor MQTT que recibe y reparte mensajes | Centro de clasificación postal | `broker.hivemq.com` |
| Tópico (*topic*) | Nombre del canal donde se publica o se escucha | Dirección del casillero | `ds8/evcharge/ev01/cmd` |
| Suscripción | Pedido de "avisame lo que llegue a este tópico" | Poner el nombre en el casillero | el nodo solo escucha `cfg.T_CMD` |
| *Payload* | Contenido (bytes) del mensaje | La carta dentro del sobre | `b'{"id":"c2","cmd":"start"}'` |
| JSON | Texto con llaves y valores, fácil de leer | Ficha con casilleros rotulados | `{"cmd":"set_limit","args":{"kw":7.5}}` |
| `json.loads` | Convierte texto JSON en un diccionario | Abrir el sobre y leer la ficha | `msg = json.loads(payload)` |
| QoS | Garantía de entrega MQTT (0 = a lo sumo una vez, 1 = al menos una vez) | Carta normal vs. con acuse | el ACK se publica con `qos=1` |
| ACK | Mensaje de confirmación de un comando | Recibo firmado del trámite | JSON en `cfg.T_ACK` |
| PUBACK | Paquete MQTT que confirma un mensaje QoS 1 | Firma del cartero | lo espera `mqtt_client` |
| `id` | Identificador del pedido que pone la nube | Número de expediente | `"c-42"` |
| *Callback* | Función que el sistema llama cuando ocurre un evento | El timbre cuando llega el correo | `on_mqtt_message` |
| Corrutina | Función `async` que puede pausarse en un `await` | Receta que se deja a medias | `async def handle` |
| Tarea (*task*) | Corrutina agendada en el bucle de asyncio | Trámite que queda en la fila | `tasks.run(self.handle(msg), "comando")` |
| `asyncio` | Sistema de tareas cooperativas de MicroPython | Mozo que atiende varias mesas | permite publicar sin frenar la red |
| FSM | Máquina de estados finitos (AVAILABLE, CHARGING...) | Semáforo con reglas | `app.cp.state == "CHARGING"` |
| Validación | Comprobar forma y rango antes de usar un dato | El portero que revisa la entrada | `1.0 <= kw <= 50.0` |
| Rango | Intervalo de valores aceptados | Regla de medir | `set_limit` acepta 1..50 kW |
| Idempotente | Repetirlo no cambia el resultado | Apretar "abrir" en una puerta abierta | `start` dos veces no crea dos sesiones |
| Flash | Memoria que conserva datos sin corriente | Cuaderno que no se borra | `/data/eventos.jsonl` |
| *Store-and-forward* | Guardar y reenviar cuando haya red | Paquete en la oficina hasta que haya transporte | `app.publish` encola sin broker |
| `_stamp` | Helper de `app.py` que agrega fecha y número de secuencia al JSON | Sello de la oficina | agrega `ts_ms`, `iso` y `synced` |

## 4. Diagrama de flujo

```text
Nube publica en ds8/evcharge/ev01/cmd (QoS 1)
        |
        v
mqtt_client --> on_mqtt_message(topic, payload, qos, retain)
        |
        +--> ¿topic == cfg.T_CMD? --no--> return (se ignora)
        |
        v
json.loads(payload)
        |
        +-- ValueError --> log("comando con JSON invalido") --> return
        |
        v
tasks.run(handle(msg), "comando")   ... vuelve enseguida al bucle de red
        |
        v
handle(msg)
        |
        +--> cid = msg["id"]; cmd = msg["cmd"].lower(); args = msg["args"] or {}
        +--> execute(cmd, args)
        |       |
        |       +-- ping -----------> (True, {"uptime_s": 3725, "free": 84256})
        |       +-- start ----------> app.cp.request_start()
        |       +-- stop -----------> app.cp.request_stop("remoto")
        |       +-- set_mode -------> validar eco|normal|fast
        |       +-- set_limit ------> validar 1..50 kW
        |       +-- demand_response > null = sin limite; 0..50 kW
        |       +-- reset ----------> app.cp.reset_fault(temp_c)
        |       +-- estop ----------> trip + relay.set(False) YA
        |       +-- mute -----------> buzzer.muted = bool(...)
        |       +-- history --------> flash (CSV + eventos) -> T_HISTORY
        |       +-- otro -----------> (False, "comando desconocido: ...")
        |
        v
ack = app._stamp({id, cmd, ok, result, state, source})
        |
        +--> app.store.log_event(...)   ... copia en la flash
        +--> app.publish(cfg.T_ACK, ack, qos=1)  ... o a la cola offline
        +--> log("comando ... -> OK|RECHAZADO ...")
```

## 5. Constantes y valores externos

`commands.py` **no define constantes propias**. Todos los valores vienen de
`config.py`, de `microgrid.py` o son literales de validación dentro de
`execute()`. Esta tabla los reúne:

| Nombre | Valor | Unidad | Por qué ese valor | Si se cambia |
|---|---|---|---|---|
| `cfg.T_CMD` | `ds8/evcharge/ev01/cmd` | tópico | único canal de entrada de comandos | el nodo escucharía otro canal y la nube no lo encontraría |
| `cfg.T_ACK` | `ds8/evcharge/ev01/ack` | tópico | respuesta a cada comando | la nube no recibiría confirmaciones |
| `cfg.T_HISTORY` | `ds8/evcharge/ev01/history` | tópico | respuesta del comando `history` | el historial iría a un canal que nadie lee |
| `cfg.MS_PER_S` | `1000` | ms/s | convierte ticks a segundos en `ping` | `uptime_s` saldría 1000 veces más chico o más grande |
| `cfg.BEEP_OK_HZ` | `2000` | Hz | tono agudo corto de confirmación | el pitido de `start` sonaría distinto |
| `cfg.BEEP_OK_MS` | `100` | ms | duración del pitido | pitidos más largos retrasan la tarea de audio |
| `microgrid.MODES` | `("eco", "normal", "fast")` | — | modos válidos de la FSM | `set_mode` rechazaría un modo nuevo |
| Rango de `set_limit` | `1.0 .. 50.0` | kW | mínimo útil y máximo monofásico razonable | límites absurdos: no se podría cargar o se mentiría el balance |
| Rango de `demand_response` | `0.0 .. 50.0` | kW | `0` = no tomar nada de la red | valores negativos no tienen sentido físico |
| Rango de `history` | `1 .. 20` | filas | evita publicar un JSON gigante | más filas = más RAM y más tiempo de flash |
| `n` por defecto en `history` | `5` | filas | respuesta rápida si no se pide cantidad | `n` ausente devolvería otra cantidad |

## 6. Clase `CommandService` y funciones

### Tabla resumen

| Elemento | Para qué | Entradas | Salidas | Quién lo usa |
|---|---|---|---|---|
| `CommandService` | Agrupa el protocolo de comandos | `app` | objeto | `App.__init__` |
| `__init__` | Guardar la referencia a la App | `app` | — | `App` |
| `on_mqtt_message` | Filtrar tópico y parsear JSON | tópico, payload, QoS, retain | — | `mqtt_client` (callback) |
| `handle` | Ejecutar, auditar y responder | `msg` (dict) | — | `on_mqtt_message` |
| `execute` | Despachar el comando | `cmd`, `args` | `(ok, result)` | `handle` |

### Comandos disponibles

| Comando | Payload real | Respuesta `result` | Efecto |
|---|---|---|---|
| `ping` | `{"id":"c1","cmd":"ping"}` | `{"uptime_s": 3725, "free": 84256}` | ninguno (solo diagnostica) |
| `start` | `{"id":"c2","cmd":"start"}` | `"sesion 3 iniciada"` | inicia sesión si hay vehículo; pitido 2000 Hz |
| `stop` | `{"id":"c3","cmd":"stop"}` | `{"session": 3, "kwh": 3.412, "duration_s": 1200, "cost": 0.614, "motivo": "remoto"}` | cierra sesión y emite `session_end` |
| `set_mode` | `{"id":"c4","cmd":"set_mode","args":{"mode":"eco"}}` | `{"mode": "eco", "grid_limit_kw": 9.0, ...}` | cambia la estrategia de potencia |
| `set_limit` | `{"id":"c5","cmd":"set_limit","args":{"kw":7.5}}` | `{"mode": "normal", "grid_limit_kw": 7.5, ...}` | fija el límite contratado |
| `demand_response` | `{"id":"c6","cmd":"demand_response","args":{"limit_kw":4.0}}` | `{"dr_limit_kw": 4.0, ...}` | limita la potencia por pedido de la red |
| `demand_response` | `{"id":"c7","cmd":"demand_response","args":{}}` | `{"dr_limit_kw": null, ...}` | levanta la limitación |
| `reset` | `{"id":"c8","cmd":"reset"}` | `"falla restablecida"` | limpia FAULT si la temperatura bajó |
| `estop` | `{"id":"c9","cmd":"estop"}` | `"cargador detenido"` | abre el relé al instante y emite `estop` crítico |
| `mute` | `{"id":"c10","cmd":"mute","args":{"on":true}}` | `{"muted": true}` | silencia la sirena |
| `mute` | `{"id":"c11","cmd":"mute","args":{"on":false}}` | `{"muted": false}` | reactiva el sonido |
| `history` | `{"id":"c12","cmd":"history","args":{"n":10}}` | `{"sent": 10}` | publica 10 lecturas y 10 eventos en `cfg.T_HISTORY` |

### `CommandService.__init__(app)`

- **Para qué existe:** guardar el acceso al resto del nodo.
- **Entradas:** `app` (la instancia de `App` ya construida).
- **Salidas:** ninguna (constructor).
- **Efectos:** solo `self.app = app`; no toca hardware.
- **Errores:** ninguno.
- **Quién lo usa:** `App.__init__`.
- **Llamada real:** `self.commands = CommandService(self)`.

### `on_mqtt_message(topic, payload, _qos, _retain)`

- **Para qué existe:** ser el callback del cliente MQTT: decidir si el mensaje
  es para este nodo y convertirlo en un diccionario.
- **Entradas:** `topic` (`"ds8/evcharge/ev01/cmd"`), `payload` (bytes con el
  JSON), `_qos` (0/1, no se usa) y `_retain` (no se usa).
- **Salidas:** ninguna.
- **Efectos:** si todo es válido, agenda `handle()` con `tasks.run(...,
  "comando")`; si no, imprime `[ev] comando con JSON invalido`.
- **Errores:** captura `ValueError` de `json.loads` (texto truncado, vacío o
  que no es JSON) y descarta el mensaje. No lanza.
- **Quién lo usa:** `mqtt_client.py` a través de `app.mqtt.on_message`.
- **Llamada real:** `on_mqtt_message("ds8/evcharge/ev01/cmd",
  b'{"id":"c1","cmd":"ping"}', 1, False)`.

### `handle(msg)`

- **Para qué existe:** ejecutar el comando y dejar tres rastros: flash, MQTT y
  consola.
- **Entradas:** `msg` (dict). Ejemplo: `{"id": "c5", "cmd": "set_limit",
  "args": {"kw": 7.5}, "source": "app"}`.
- **Salidas:** ninguna; el resultado viaja en el ACK.
- **Efectos secundarios:**
  1. `execute()` puede cambiar la FSM, los ajustes o el relé;
  2. `store.log_event()` escribe una línea en `/data/eventos.jsonl`;
  3. `app.publish(cfg.T_ACK, ack, qos=1)` publica o encola el ACK;
  4. imprime `[ev] comando <cmd> (<source>) -> OK|RECHAZADO <result>`.
- **Detalles:** `id` ausente → `""`; `cmd` se pasa a minúsculas; `args`
  ausente o `null` → `{}`; `source` ausente → `"mqtt"`.
- **Errores:** no captura; si algo falla, sube a `TaskRunner`, que registra el
  error y mantiene viva la tarea de red.
- **Quién la usa:** `on_mqtt_message()`.
- **Llamada real:** `await handle({"id": "c1", "cmd": "ping"})`.

### `execute(cmd, args)`

- **Para qué existe:** ser el "switch" que traduce el nombre del comando en una
  acción concreta, validando los argumentos.
- **Entradas:** `cmd` (str en minúsculas) y `args` (dict).
- **Salidas:** `(ok, result)`. `ok=True` aceptado; `ok=False` rechazado con el
  motivo en `result` (texto).
- **Efectos:** dependen de la rama (ver la tabla de comandos).
- **Errores:** por datos inválidos no lanza: devuelve `(False, motivo)`.
- **Quién la usa:** `handle()`. Es síncrona a propósito: no hay `await` en
  medio de una validación.
- **Llamada real:** `execute("set_limit", {"kw": 7.5})` →
  `(True, {"mode": "normal", "grid_limit_kw": 7.5, ...})`.

Rama por rama:

| Rama | Por qué se hace | Si el dato es inválido |
|---|---|---|
| `ping` | prueba de vida y de RAM | nunca falla |
| `start` | inicia sesión | la FSM responde `False` (sin vehículo, falla o sesión activa) |
| `stop` | cierra sesión con resumen | `False` si no hay sesión activa |
| `set_mode` | cambia eco/normal/fast | `"modo invalido (eco / normal / fast)"` |
| `set_limit` | fija el límite de red | `"kw fuera de rango (1..50)"` |
| `demand_response` | limita o levanta el límite DR | `"limit_kw fuera de rango (0..50)"` |
| `reset` | limpia FAULT | `False` si no hay falla o la temperatura sigue alta |
| `estop` | corta potencia ya | siempre `True` |
| `mute` | silencia la sirena | no falla; `bool()` de cualquier valor |
| `history` | lee la flash | recorta `n` a 1..20 en vez de fallar |
| otro | error de tipeo o versión distinta | `"comando desconocido: <cmd>"` |

## 7. Hardware y protocolos

### MQTT

| Dato | Valor | Detalle |
|---|---|---|
| Broker | `broker.hivemq.com` | público, sin TLS ni credenciales |
| Puerto | `1883` | MQTT sin cifrar |
| QoS de entrada | 1 | el broker reintenta hasta el PUBACK: puede duplicar |
| QoS de salida (ACK) | 1 | el nodo reintenta hasta que el broker confirme |
| Tópico de entrada | `ds8/evcharge/ev01/cmd` | único al que el nodo se suscribe |
| Tópico de ACK | `ds8/evcharge/ev01/ack` | uno por comando |
| Tópico de historial | `ds8/evcharge/ev01/history` | respuesta completa de `history` |
| Timeout de ACK | `cfg.MQTT_ACK_TIMEOUT_S` = 5.0 s | lo usa el cliente MQTT |

### Formato del ACK

```json
{
  "id": "c5",
  "cmd": "set_limit",
  "ok": true,
  "result": {"mode": "normal", "grid_limit_kw": 7.5},
  "state": "CHARGING",
  "source": "app",
  "v": 1,
  "device": "ev01",
  "seq": 184,
  "ts_ms": 1795883412480,
  "iso": "2026-11-28T16:30:12.480Z",
  "synced": true
}
```

Los seis últimos campos los agrega `app._stamp()`: versión de protocolo,
dispositivo, contador `seq`, marca de tiempo entera, texto ISO y si el reloj
estaba sincronizado.

### El comando `estop` y el hardware

`estop` es el único comando que actúa sobre pines en el acto:

| Paso | Llamada | Efecto |
|---|---|---|
| 1 | `app.cp.trip("parada remota")` | FSM a `FAULT`; cierra la sesión si había |
| 2 | `app.relay.set(False)` | `GP2 = 0` → contactor abierto, sin potencia |
| 3 | `app.control.apply_actuators()` | LED rojo, servo libre, sirena |
| 4 | `app.emit_event("estop", ..., "critical")` | evento crítico a la nube |
| 5 | `app.emit_event("session_end", res)` | solo si había sesión |

## 8. Errores y casos límite

| Caso | Qué ocurre | Cómo se recupera |
|---|---|---|
| JSON inválido o truncado | `ValueError` en `on_mqtt_message` | se descarta con aviso; no hay ACK porque falta `id` |
| Mensaje de otro tópico | el `if topic != cfg.T_CMD` retorna | se ignora en silencio |
| Comando desconocido | `execute` devuelve `ok=false` | el ACK informa `"comando desconocido: ..."` |
| `args` ausente o `null` | se usa `{}` | los comandos sin argumentos funcionan igual |
| `args` no es un objeto (p. ej. lista) | `args.get` fallaría | caso no previsto: la tarea registra el error y sigue |
| `set_limit` sin `kw` | `num(None)` → `None` | rechazo `"kw fuera de rango (1..50)"` |
| `kw` no numérico (`"siete"`) | `num()` → `None` | rechazo con el mismo mensaje |
| `demand_response` sin `limit_kw` | se interpreta como "levantar" | `dr_limit_kw = None` y evento `warning` |
| `set_mode` con mayúsculas | se pasa a minúsculas antes de validar | `"ECO"` se acepta como `"eco"` |
| Comando QoS 1 duplicado | se ejecuta dos veces | `start`/`stop`/`reset` responden `false` la segunda vez; `estop` y `mute` son idempotentes |
| Sin broker MQTT | `app.publish` encola el ACK | se envía cuando vuelva la red (salvo `history`) |
| Flash llena o con error | `log_event` devuelve `False` | el comando igual se ejecuta y el ACK sale |
| DHT22 caído (`temp_c = None`) | `reset` no puede comprobar la temperatura | la FSM permite el reset; conviene revisar el sensor |
| Reinicio del nodo | se pierden `mute` y el estado de la FSM; `mode`, `grid_limit_kw` y `dr_limit_kw` se restauran de `estado.json` | arranca leyendo sensores; la primera telemetría ya lleva `seq` nuevo |
| `reset` con temperatura alta | la FSM devuelve `False` | mensaje `"temperatura aun alta (57.0 C)"` |
| `reset` sin falla | la FSM devuelve `False` | mensaje `"no hay falla"` |
| `history` sin `n` | se usa `5` | se recorta a 1..20 |
| `history` con `n=1000` | `n = max(1, min(1000, 20)) = 20` | nunca publica más de 20 filas |

## 9. Ejemplo narrado

El vehículo está cargando a 7.4 kW en modo `normal`. En Bogotá son las 11:30
del 28 de noviembre de 2026; el operador de red quiere bajar el consumo y el
usuario, desde el panel, baja el **límite de red** a 6.5 kW.

1. El panel publica en `ds8/evcharge/ev01/cmd`:
   `{"id":"c-57","cmd":"set_limit","args":{"kw":6.5},"source":"app"}`.
2. `mqtt_client` entrega el mensaje a `on_mqtt_message`. El tópico coincide con
   `cfg.T_CMD` y `json.loads` produce el diccionario.
3. Se agenda `handle(msg)` como tarea `"comando"` y el bucle de red sigue
   leyendo el socket.
4. `handle` toma `cid="c-57"`, `cmd="set_limit"`, `args={"kw": 6.5}`,
   `source="app"` y llama a `execute`.
5. `execute` convierte `6.5` con `num()`, comprueba
   `1.0 <= 6.5 <= 50.0` y acepta. Guarda `s.grid_limit_kw = 6.5` y llama a
   `_save_state()`, que escribe `/data/estado.json`.
6. Devuelve `(True, {"mode": "normal", "grid_limit_kw": 6.5, "dr_limit_kw":
   None, ...})`.
7. `handle` arma el ACK con `_stamp`: `seq=185`,
   `ts_ms=1795883412480`, `iso="2026-11-28T16:30:12.480Z"`, `synced=true`.
8. Escribe la línea del comando en `/data/eventos.jsonl` y publica el ACK en
   `ds8/evcharge/ev01/ack` con QoS 1.
9. En el siguiente ciclo de control (≤ 1 s), `power_budget` calcula
   `disponible = 6.5 + 4.87 - 3.42 = 7.95 kW`. El cargador entrega
   `min(7.95, 7.4) = 7.4 kW` y la red solo aporta
   `3.42 + 7.4 - 4.87 = 5.95 kW`, por debajo del nuevo límite de 6.5 kW: el
   límite es de **red**, no de potencia de carga. El LCD sigue mostrando
   `CARGANDO`.
10. La consola imprime `[ev] comando set_limit (app) -> OK {'mode':
    'normal', 'grid_limit_kw': 6.5, ...}`. Si el usuario repite el mismo
    comando, el resultado es idéntico: es idempotente.

## 10. Preguntas frecuentes

**¿Por qué el comando se ejecuta en una tarea y no en el callback?**
Porque `handle()` publica el ACK y eso puede esperar al broker (hasta 5 s). Si
se hiciera dentro del callback, el cliente MQTT dejaría de leer el socket y se
perderían mensajes. `tasks.run` lo deja en la fila y vuelve en el acto.

**¿Qué pasa si la nube manda dos veces el mismo `start` por QoS 1?**
El primero inicia la sesión; el segundo recibe `ok=false` con
`"la sesion ya esta activa"`. No se crean dos sesiones ni se duplica energía.

**¿Por qué `estop` devuelve `ok=true` aunque no hubiera sesión?**
Porque la parada de emergencia sí se ejecutó: el relé quedó abierto y la FSM en
`FAULT`. El ACK confirma la acción, no que hubiera una carga en curso.

**¿Un comando puede dejar el nodo sin respuesta?**
Solo si el JSON es ilegible: en ese caso no hay `id` al que responder y se
descarta con un aviso en consola. Cualquier comando legible produce ACK, incluso
uno desconocido.

**¿El historial se guarda si no hay red?**
No: `history` publica con `queue=False`. Es una foto del momento; guardarla
para enviarla horas después no tendría sentido y llenaría la cola.

**¿Por qué `mute` no se guarda en la flash?**
Porque es un estado de conveniencia, no de seguridad. Tras un reinicio el
buzzer vuelve a sonar, que es lo deseable para no quedar sordo a una alarma.

**¿Qué valida exactamente `set_limit`?**
Que `num("kw")` devuelva un número y que esté entre `1.0` y `50.0` kW. No
considera el máximo del cargador (`7.4 kW`): si se pone `50`, el cargador
seguirá limitado por `charger_max_kw`.

**¿Se puede agregar un comando nuevo?**
Sí: una rama `if cmd == "nuevo"` en `execute()`, su validación y su entrada en
la tabla de este documento. El ACK y el registro en flash son automáticos.
