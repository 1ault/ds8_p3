# Módulo `app.py` — el orquestador del nodo

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí, con su analogía y un valor real del proyecto.
> Archivo comentado: [`firmware/app.py`](../../firmware/app.py)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes y ajustes que usa](#5-constantes-y-ajustes-que-usa)
6. [Clase `App` y métodos](#6-clase-app-y-métodos)
7. [Hardware y protocolos](#7-hardware-y-protocolos)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

El nodo EV SmartCharge tiene piezas que saben hacer una sola cosa: `sensors.py`
mide, `microgrid.py` decide, `actuators.py` acciona, `mqtt_client.py` habla con
Internet. Ninguna sabe **quién va primero ni cómo se conectan entre sí**.
`app.py` es el archivo que las ensambla y las coordina.

- **Qué recibe:** nada por parámetros. Todo lo saca de `config.py` (pines,
  tiempos, tópicos) y de `/data/estado.json` (contadores y ajustes guardados).
- **Qué devuelve:** nada. Su efecto es dejar el nodo armado y funcionando.
- **Quién lo llama:** `main.py`, con `asyncio.run(App().run())`. Es el punto de
  entrada de la lógica: `main.py` solo lo arranca.
- **Qué pasa si falla:** si falla el constructor (un pin, la flash), la
  excepción sube a `main.py`, que abre el relé y reinicia. Si falla una tarea de
  fondo, `TaskRunner` la registra y las demás siguen; si falla el lazo de
  control, termina la App y `main.py` aplica el estado seguro.

La App es el **bus de eventos** del firmware: los módulos de servicio
(`commands`, `control`, `inputs` y `network`) no se conocen entre sí; reciben la
App y colaboran a través de ella. Por eso `CommandService`, `ControlLoop`,
`InputEvents` y `NetworkRunner` reciben `self` (la App) en su constructor.

| Responsabilidad | Módulo que la hace | Papel de `app.py` |
|---|---|---|
| Leer sensores | `sensors.py` | crea los 4 sensores y les pasa pin y escala |
| Calcular la FSM | `microgrid.py` | crea `Settings` y `ChargePoint` |
| Mover relé, servo, LED, buzzer y LCD | `actuators.py` | crea los 5 actuadores y el bus I2C |
| Guardar en flash | `storage.py` | crea `LocalStore` y llama a sus métodos |
| Publicar por MQTT | `mqtt_client.py` | crea el cliente y publica con `publish()` |
| Interpretar comandos | `commands.py` | crea el servicio y lo engancha al cliente |
| Ciclo cada segundo | `control.py` | crea `ControlLoop` y su `Timer` |
| Pulsadores | `inputs.py` | crea `InputEvents` |
| WiFi, reloj y cola | `network_runner.py` | crea `NetworkRunner` y lanza sus tareas |
| Publicar, sellar y guardar | `app.py` | `_stamp`, `publish`, `emit_event`, `_save_state` |

## 2. Analogía cotidiana

`app.py` es el **mayordomo de una casa inteligente**. No cocina, no abre la
puerta ni paga las cuentas: conoce a todos los que trabajan en la casa, les dice
cuándo empezar y anota lo que pasa en un cuaderno. Cuando el teléfono no tiene
señal, guarda los recados en un cajón y los manda después. Los demás módulos son
los especialistas (el cocinero, el electricista, el cartero); el mayordomo es
quien los coordina y habla con el mundo exterior. Si un especialista se enferma,
el mayordomo anota la falla y sigue con los demás.

## 3. Glosario

| Término | Definición | Analogía | Ejemplo del proyecto |
|---|---|---|---|
| Orquestador | Objeto que crea y coordina a los demás | Director de orquesta | la clase `App` |
| GPIO / pin | Patita programable del chip (3.3 V) | Tomacorriente | GP2 = relé |
| I2C | Bus de 2 cables con direcciones | Intercomunicador por departamento | LCD en `0x27` |
| PWM | Pulsos rápidos que simulan voltaje medio | Abrir y cerrar la canilla rápido | servo a 50 Hz |
| ADC | Traduce 0..3.3 V a 0..65535 | Balanza que pesa voltajes | LDR en GP26 |
| LCD | Pantalla 16×2 | Pizarrón electrónico | `EV SmartCharge` |
| tick | Número de vuelta del ciclo de control | Número de vuelta de una ronda | `tick=10` |
| `asyncio` | Permite muchas tareas «a la vez» sin hilos | Mozo atendiendo varias mesas | `asyncio.run(App().run())` |
| Bucle de eventos | Reparte el turno entre las tareas | Director que da la entrada | lo crea `asyncio.run` |
| Corrutina | Función `async def` que se pausa en un `await` | Receta que se deja a medias | `_safe_publish()` |
| `await` | Espera sin bloquear el resto | Esperar el microondas | `await self.control.run()` |
| Tarea (Task) | Corrutina ya agendada | Orden puesta en la pizarra | la tarea `"led"` |
| `create_task` | Convierte una corrutina en tarea | Poner la orden en la pizarra | lo usa `TaskRunner` |
| `TaskRunner` | Lanza tareas y registra sus errores | Capataz que anota fallas | `self.tasks.run(...)` |
| Callback | Función que otro llamará después | Dejar el teléfono para que avisen | `control.on_timer` |
| `Timer` | Periférico que dispara cada periodo | Reloj despertador | 1000 ms (`SAMPLE_MS`) |
| ISR | Código que atiende una interrupción | Timbre de la puerta | pulsadores GP19/GP18 |
| Flag | Bandera de «hay algo pendiente» | Luz de «mensaje nuevo» | `asyncio.ThreadSafeFlag` |
| JSON | Texto con llaves y valores | Ficha con campos rotulados | `{"seq": 7, "pv_kw": 4.87}` |
| `json.dumps` | Dict → texto JSON | Embalar la ficha para enviarla | antes de publicar |
| MQTT | Protocolo de publicar y suscribirse | Tablero de anuncios por temas | `broker.hivemq.com:1883` |
| Broker | Servidor que reparte los mensajes | Oficina de correos | HiveMQ público |
| Tópico | Canal con nombre | Casillero rotulado | `ds8/evcharge/ev01/events` |
| QoS 0 | A lo sumo una vez; si se pierde, se olvida | Carta sin acuse | telemetría |
| QoS 1 | Al menos una vez; exige confirmación | Carta con acuse de recibo | eventos y ACK |
| `PUBACK` | Confirmación de un mensaje QoS 1 | «Recibido» firmado | `mqtt.publicar()` |
| `retain` | El broker guarda el último mensaje | Cartel fijo en la puerta | `T_STATUS` |
| Store-and-forward | Guardar y reenviar al reconectar | Recado anotado sin señal | `/data/pendientes.jsonl` |
| Cola | Lista FIFO de mensajes pendientes | Fila del banco | máximo 200 |
| `seq` | Contador que solo sube | Número de turno | `seq=7` |
| `ts_ms` | Milisegundos UNIX (entero, UTC) | Fecha y hora en números | `1796130607000` |
| ISO-8601 | Fecha y hora en texto | Fecha escrita a mano | `"2026-12-01T13:10:07.000Z"` |
| Flash | Memoria que conserva sin energía | Cuaderno | `/data/estado.json` |
| Estado atómico | Temporal + renombrar, nunca a medias | Guardar el borrador y firmar | `save_state()` |
| Telemetría | Foto periódica del nodo | Parte del soldado | cada 5 s (`TELEMETRY_S`) |
| Evento de dominio | Algo que cambió y merece registro | Nota en el cuaderno | `boot`, `state`, `fault` |
| FSM | Máquina de estados finitos | Semáforo | `CHARGING`, `FAULT` |
| Snapshot | Resumen del estado en un instante | Foto del tablero | `cp.snapshot()` |
| NTP | Protocolo para pedir la hora exacta | Llamar al servicio horario | `pool.ntp.org` |
| UTC | Hora universal sin zona horaria | Reloj del aeropuerto en «Zulú» | Bogotá = UTC−5 |
| RTC | Reloj interno del chip, sin batería | Reloj que se atrasa al apagar | arranca en 2021 |
| CSV | Valores separados por comas | Planilla simple | `/data/lecturas.csv` |
| kW / kWh | Potencia / energía | Velocidad / distancia recorrida | 7.4 kW × 1 h = 7.4 kWh |
| Byte / bit | 8 bits (0..255) / un 0 o un 1 | Palabra de 8 letras / interruptor | MQTT manda bytes |
| `None` | «Sin valor» | Casillero vacío | `temp_c = None` |
| `%s` | Formatea texto | Rellenar un formulario | `"tele seq=7 CHARGING"` |
| `%d` | Formatea un entero | Número sin decimales | `seq=7` |
| `%.2f` | Formatea con 2 decimales | Precio con centavos | `4.87` |
| `%02X` | Hexadecimal mayúscula, 2 dígitos | Código de color | `0x27` → `27` |
| `%08x` | Hexadecimal minúscula, 8 dígitos | Documento de 8 cifras | `00a1b2c3` |

## 4. Diagrama de flujo

```text
main.py: asyncio.run(App().run())
        |
        v
App.__init__()
        |
        +--> log("arranque firmware 1.0.0 (ev01)")
        +--> LocalStore(/data) .................. crea carpeta y archivos
        +--> load_state() ....................... seq=6, boots=1, total=41.8361
        +--> boots = 1 + 1 = 2
        +--> Clock() ............................ synced=False (RTC)
        +--> Settings.from_dict(...) ............ normal, 9.0 kW, 7.4 kW
        +--> ChargePoint(settings) .............. FSM en AVAILABLE
        +--> sensores (LDR, POT, DHT, HC-SR04)
        +--> actuadores (relé abierto, servo libre, LED, buzzer, LCD 0x27)
        +--> Wifi(...) + MqttClient(client_id="ds8-ev01-00a1b2c3")
        +--> TaskRunner + CommandService + ControlLoop + InputEvents
        +--> NetworkRunner + reading={} + last_telemetry={} + Timer()
        |
        v
App.run()
        |
        +--> ¿WiFi y sync_any(NTP)? --sí--> log("reloj sincronizado (ntp)...")
        |                                --no--> sigue sin hora exacta
        +--> emit_event("boot", {...}) .......... seq 6 -> 7, flash + QoS 1
        +--> timer.init(1000 ms, PERIODIC, control.on_timer)
        +--> tasks.run(led.run(), "led")
        +--> tasks.run(buzzer.run(), "buzzer")
        +--> tasks.run(inputs.run(), "entradas")
        +--> tasks.run(network.run(), "red")
        +--> tasks.run(network.heartbeat(), "latido")
        +--> await control.run() ................ bucle para siempre
                    |
                    +--> cada 1 s: sensores -> cp.step -> eventos -> actuadores
                    +--> cada 5 s: _publish_telemetry -> publish(T_TELEMETRY, 0)
                    +--> cada 10 s: _log_local -> CSV + _save_state()
```

La decisión central de `publish()`:

```text
publish(topic, payload, qos, retain, queue)
        |
        +--> datos = json.dumps(payload)  ....... dict -> texto
        |
        +--> ¿mqtt.conectado? --sí--> tasks.run(_safe_publish(...), "publicar")
        |                                |
        |                                +--> await mqtt.publicar(...)
        |                                +--> ¿ok? --sí--> listo
        |                                |          --no--> ¿queue? --> enqueue
        |                                +--> excepción --> log + enqueue si queue
        |
        +--no--> ¿queue? --sí--> store.enqueue(topic, datos)
                          --no--> se descarta (telemetría vieja)
```

## 5. Constantes y ajustes que usa

`app.py` **no declara constantes propias**: todo lo configurable vive en
`config.py` y aquí solo se consume con `cfg.*`. Estas son las que más pesan en
este módulo:

| Constante | Valor | Unidad | Por qué ese valor | Si se cambia |
|---|---|---|---|---|
| `FIRMWARE_VERSION` | `"1.0.0"` | texto | primera versión estable | la nube y el evento `boot` muestran otra versión |
| `DEVICE_ID` | `"ev01"` | texto | identifica el nodo en los tópicos | cambian todos los tópicos y el backend no lo reconoce |
| `DATA_DIR` | `"/data"` | ruta | carpeta de la flash | hay que crear la nueva carpeta |
| `LOG_MAX_BYTES` | `24576` | bytes | 24 KiB: rota el CSV antes de llenar la flash | el CSV rota antes o después |
| `QUEUE_MAX_LINES` | `200` | líneas | tope de mensajes sin conexión | si se llena, se descartan mensajes nuevos |
| `SAMPLE_MS` | `1000` | ms | una muestra por segundo | más bajo satura el CPU; más alto, reacción lenta |
| `TELEMETRY_S` | `5` | s | telemetría cada 5 s | más tráfico o menos resolución |
| `LOG_S` | `10` | s | una fila de CSV cada 10 s | la flash se gasta antes o se pierde detalle |
| `DHT_MIN_S` | `2` | s | el DHT22 no admite lecturas más seguidas | lecturas con error |
| `PV_MAX_KW` | `6.0` | kW | paneles de la maqueta | el balance solar miente |
| `LOAD_MAX_KW` | `10.0` | kW | demanda máxima del edificio | cambia la escala del potenciómetro |
| `VEHICLE_DIST_CM` | `60.0` | cm | umbral de presencia del vehículo | detecta de más o de menos |
| `I2C_FREQ_HZ` | `100000` | Hz | 100 kHz, modo estándar del PCF8574 | el LCD puede fallar |
| `LCD_ADDR` | `0x27` | dirección | dirección de fábrica de la mochila | el LCD no se encuentra |
| `WIFI_TIMEOUT_S` | `45` | s | margen del simulador | reconexiones o arranque lento |
| `MQTT_KEEPALIVE_S` | `30` | s | latido al broker | una caída tarda más o menos en detectarse |
| `MQTT_ACK_TIMEOUT_S` | `5.0` | s | espera del `PUBACK` | mensajes QoS 1 fallan antes o después |
| `NTP_HOST` | `"pool.ntp.org"` | texto | servidor de hora público | el reloj puede no sincronizar |

La única constante hexadecimal que toca este módulo es la dirección del LCD:
`0x27` = `39` decimal = `0010 0111` binario (bits 5, 2, 1 y 0 en 1).

Formatos que usa este módulo (el detalle está en
[`docs/format_specifiers.md`](../format_specifiers.md)):

| Formato | Se usa en | Ejemplo de entrada | Resultado |
|---|---|---|---|
| `%s` | logs y `client_id` | `"CHARGING"` | `CHARGING` |
| `%d` | `"tele seq=%d ..."` | `7` | `7` |
| `%.2f` | potencias del log | `4.87` | `4.87` |
| `%02X` | `"listo en 0x%02X"` | `39` (`0x27`) | `listo en 0x27` |
| `%08x` | `client_id` | `0x00A1B2C3` | `00a1b2c3` |

## 6. Clase `App` y métodos

### Tabla resumen

| Método | Para qué | Entradas | Salidas | Quién lo usa |
|---|---|---|---|---|
| `__init__` | armar el nodo completo | — | objeto `App` | `main.py` |
| `_stamp` | sellar un mensaje | `payload` (dict) | el mismo dict | `emit_event`, `_telemetry`, `commands.py` |
| `publish` | publicar o encolar | tópico, dict, QoS, retain, queue | — | `emit_event`, `_publish_telemetry`, `commands.py` |
| `_safe_publish` | publicar sin tumbar el nodo | tópico, JSON, QoS… | — | `publish` (como tarea) |
| `emit_event` | evento a flash + nube + consola | tipo, datos, nivel | — | `control`, `inputs`, `commands`, `run` |
| `_telemetry` | armar el dict de telemetría | `r` (sensores), `snap` | dict sellado | `_publish_telemetry` |
| `_publish_telemetry` | publicar y loguear telemetría | `r`, `snap` | — | `control.run()` |
| `_save_state` | guardar estado atómico | — | — | `_log_local`, `commands.py` |
| `_log_local` | fila del CSV + estado | `r`, `snap` | — | `control.run()` |
| `run` | arrancar tareas y control | — | no retorna | `main.py` |

### `__init__`

- **Para qué existe:** construir todas las piezas en el orden que exige el
  hardware y dejarlas enlazadas entre sí.
- **Entradas:** ninguna. Lee `config.py` y `/data/estado.json`.
- **Salidas:** el objeto `App` listo; imprime la línea de arranque y el estado
  del LCD.
- **Efectos secundarios:** crea `/data` si falta; configura GPIO, PWM e I2C;
  escribe en el LCD; enciende el LED «BOOT»; crea el cliente MQTT sin conectar.
- **Errores:** `OSError` si no puede crear la carpeta o un pin no existe. La
  excepción sube a `main.py`, que deja el relé abierto y reinicia.
- **Quién lo usa:** `main.py`, en `App()`.
- **Llamada real:** `App()`.

### `_stamp(payload)`

- **Para qué existe:** agregar a todo mensaje el mismo «sobre» de identidad y
  tiempo, para que flash y nube puedan ordenar los datos.
- **Entradas:** `payload`, un diccionario con los datos propios.
- **Salidas:** el mismo diccionario con `v`, `device`, `seq`, `ts_ms`, `iso` y
  `synced`.
- **Efectos:** suma 1 a `self.persist["seq"]` (en RAM; se guarda a flash en el
  próximo `_save_state`).
- **Errores:** ninguno; `clock.now()` siempre devuelve `(ts, iso)`.
- **Quién lo usa:** `emit_event`, `_telemetry` y `commands.py` (para el ACK).
- **Llamada real:** `_stamp({"type": "boot"})` devuelve el dict con `v=1`,
  `device="ev01"`, `seq=7`, `ts_ms` e `iso`.

### `publish(topic, payload, qos=0, retain=False, queue=True)`

- **Para qué existe:** ser el único camino de salida hacia MQTT, con respaldo
  en flash cuando no hay red.
- **Entradas:** `topic` (`"ds8/evcharge/ev01/telemetry"`), `payload` (dict),
  `qos` (0 o 1), `retain` (bool) y `queue` (si se guarda sin conexión).
- **Salidas:** ninguna; no informa si se publicó.
- **Efectos:** serializa con `json.dumps`; si hay broker lanza una tarea
  `_safe_publish`; si no, escribe en `/data/pendientes.jsonl`.
- **Errores:** no lanza; los fallos de red se manejan dentro de la tarea.
- **Quién lo usa:** `emit_event`, `_publish_telemetry` y `commands.py`.
- **Llamada real:** `publish(cfg.T_TELEMETRY, t, qos=0)`.

### `_safe_publish(topic, datos, qos, retain, queue)`

- **Para qué existe:** publicar en segundo plano y convertir un fallo de red en
  un mensaje encolado, sin tumbar la tarea ni el nodo.
- **Entradas:** `topic`, `datos` (texto JSON ya serializado), `qos`, `retain`,
  `queue`.
- **Salidas:** ninguna; la tarea se descarta al terminar.
- **Efectos:** usa el socket MQTT o escribe en la cola; loguea
  `"publicacion fallida (...); a la cola"`.
- **Errores:** captura `Exception` (red caída, timeout de `PUBACK`, `OSError`).
- **Quién lo usa:** `publish()` a través de `TaskRunner`.
- **Llamada real:** `await _safe_publish("ds8/evcharge/ev01/events", '{"type": "boot"}', 1, False, True)`.

### `emit_event(tipo, datos=None, nivel="info")`

- **Para qué existe:** registrar un evento de dominio en los tres destinos
  (flash, nube y consola) con una sola llamada.
- **Entradas:** `tipo` (`"boot"`, `"state"`, `"session_end"`, `"fault"`,
  `"estop"`…), `datos` (dict o `None`) y `nivel` (`"info"`, `"warning"`,
  `"critical"`).
- **Salidas:** ninguna.
- **Efectos:** sella con `_stamp`; escribe en `eventos.jsonl`; publica en
  `T_EVENTS` con QoS 1; imprime `"evento <tipo> <json>"`.
- **Errores:** no lanza; `log_event` y `publish` absorben sus fallos.
- **Quién lo usa:** `control.py`, `inputs.py`, `commands.py` y `run()`.
- **Llamada real:** `emit_event("state", {"from": "CONNECTED", "to": "CHARGING"})`.

### `_telemetry(r, snap)`

- **Para qué existe:** reunir en un solo diccionario lo que la nube necesita
  saber del nodo en este instante.
- **Entradas:** `r`, dict de `control._read_sensors()` (`pv_kw`, `load_kw`,
  `temp_c`, `hum_pct`, `dist_cm`, `vehicle`, `ldr_raw`, `pot_raw`); `snap`, dict
  de `cp.snapshot()`.
- **Salidas:** dict sellado, listo para `json.dumps`.
- **Efectos:** suma 1 al `seq`; no toca hardware ni red.
- **Errores:** `KeyError` si faltara una clave esperada (no ocurre desde
  `control.run()`).
- **Quién lo usa:** `_publish_telemetry()`.
- **Llamada real:** `_telemetry(r, snap)` devuelve, entre otras claves,
  `"pv_kw": 4.87`, `"load_kw": 3.42`, `"relay": true` e `"ip": "10.13.37.2"`.

### `_publish_telemetry(r, snap)`

- **Para qué existe:** publicar la telemetría y dejar su rastro en consola.
- **Entradas:** `r` y `snap`, igual que `_telemetry`.
- **Salidas:** ninguna.
- **Efectos:** actualiza `self.last_telemetry`, publica en `T_TELEMETRY` con
  QoS 0 y decide si encola: `queue = tick % LOG_S == 0` (cada 10 s; una de cada
  dos muestras).
- **Errores:** no lanza; `publish` absorbe.
- **Quién lo usa:** `control.run()` cuando `tick % TELEMETRY_S == 0`.
- **Llamada real:** `_publish_telemetry(r, snap)` en `tick=20` → encola si no
  hay red (`20 % 10 == 0`).

### `_save_state()`

- **Para qué existe:** conservar en flash lo que no debe perderse al reiniciar.
- **Entradas:** ninguna; lee `self.persist`, `self.cp` y `self.settings`.
- **Salidas:** ninguna.
- **Efectos:** escribe `/data/estado.json` de forma atómica; guarda `total_kwh`
  con 4 decimales, `session_id` y `settings` (`mode`, `grid_limit_kw`,
  `dr_limit_kw`).
- **Errores:** si la flash falla, `LocalStore` cuenta el error y devuelve
  `False`; el nodo sigue con el estado en RAM.
- **Quién lo usa:** `_log_local()` cada 10 s y `commands.py` tras `set_mode`,
  `set_limit` y `demand_response`.
- **Llamada real:** `_save_state()` → `"total_kwh": 41.8546`.

### `_log_local(r, snap)`

- **Para qué existe:** dejar la historia local en CSV aunque no haya Internet.
- **Entradas:** `r` (sensores) y `snap` (snapshot).
- **Salidas:** ninguna.
- **Efectos:** agrega una fila a `/data/lecturas.csv` y llama a `_save_state()`;
  si el CSV supera 24 KiB, `storage` lo rota a `lecturas.1.csv`.
- **Errores:** no lanza; `append_reading` devuelve `False` y suma a
  `store.errors`.
- **Quién lo usa:** `control.run()` cada `LOG_S = 10` s.
- **Llamada real:** `_log_local(r, snap)` agrega la fila `11,1796130013000,2026-12-01T13:00:13.000Z,4.87,3.42,7.40,5.95,31.5,48.0,42.0,CHARGING,0.019`.

### `run()`

- **Para qué existe:** arrancar el nodo entero y quedarse atendiendo el control.
- **Entradas:** ninguna.
- **Salidas:** no retorna; solo termina si el lazo de control falla o si el
  usuario detiene el programa.
- **Efectos:** sincroniza el reloj si hay WiFi; emite `boot`; inicializa el
  `Timer` de 1000 ms; lanza las tareas `led`, `buzzer`, `entradas`, `red` y
  `latido`; al final espera `control.run()`.
- **Errores:** si `sync_any` falla se sigue sin hora exacta; si una tarea de
  fondo falla, `TaskRunner` lo registra y las demás siguen.
- **Quién lo usa:** `main.py`, dentro de `asyncio.run()`.
- **Llamada real:** `asyncio.run(App().run())`.

## 7. Hardware y protocolos

### Pines que la App inicializa

| Pin | Periférico | Para qué | Detalle |
|---|---|---|---|
| GP4 / GP5 | I2C0 SDA / SCL | LCD 16×2 | 100 kHz, PCF8574 en `0x27` |
| GP2 | Relé | cortar la potencia al vehículo | arranca abierto (0) |
| GP3 | Servo | trabar el conector | PWM a 50 Hz |
| GP22 / GP21 / GP20 | LED RGB | estado del nodo | cátodo común, PWM 1 kHz |
| GP6 | Buzzer | tonos y sirena | piezo pasivo, PWM |
| GP26 / GP27 | ADC0 / ADC1 | LDR y potenciómetro | 0..65535 |
| GP28 / GP17 / GP16 | DHT22 / TRIG / ECHO | clima y distancia | 3.3 V; ECHO pide divisor |

### Tareas de asyncio que arranca `run()`

| Tarea | Corrutina | Qué hace | Frecuencia |
|---|---|---|---|
| `"led"` | `led.run()` | parpadea si el estado lo pide | cada 250 ms |
| `"buzzer"` | `buzzer.run()` | sirena bitonal en falla | cada 300 ms |
| `"entradas"` | `inputs.run()` | atiende pulsadores GP19/GP18 | al presionar |
| `"red"` | `network.run()` | WiFi, reloj, MQTT y cola | según reconexión |
| `"latido"` | `network.heartbeat()` | imprime diagnóstico | cada 30 s |
| `"control"` | `control.run()` | sensores → FSM → actuadores | cada 1000 ms |

La diferencia entre `tasks.run(...)` y `await self.control.run()` es deliberada:
las cinco primeras son tareas de fondo; el control se espera en primer plano
para que `run()` no termine (y el bucle de eventos siga vivo).

### MQTT

| Tópico | Dirección | QoS | Retain | Quién publica |
|---|---|---|---|---|
| `T_TELEMETRY` | nodo → nube | 0 | no | `_publish_telemetry` |
| `T_EVENTS` | nodo → nube | 1 | no | `emit_event` |
| `T_ACK` | nodo → nube | 1 | no | `commands.py` vía `publish` |
| `T_HISTORY` | nodo → nube | 1 | no | `commands.py` vía `publish` |
| `T_STATUS` | nodo → nube | 1 | sí | `network_runner` |
| `T_CMD` | nube → nodo | 1 | no | `network_runner` suscribe; `commands.py` maneja |

Sobre de un mensaje (siempre el mismo, gracias a `_stamp`; formateado para
leerlo):

```json
{
  "v": 1,
  "device": "ev01",
  "seq": 7,
  "ts_ms": 1796130003000,
  "iso": "2026-12-01T13:00:03.000Z",
  "synced": true,
  "type": "boot",
  "level": "info",
  "data": {"fw": "1.0.0", "boots": 2, "reset_cause": 1}
}
```

- **QoS 0 (telemetría):** se manda una vez y no se espera confirmación. Si se
  pierde, la muestra siguiente (5 s después) la reemplaza. Es barato y suficiente.
- **QoS 1 (eventos, ACK, historial):** `mqtt.publicar()` espera el `PUBACK`
  hasta `MQTT_ACK_TIMEOUT_S = 5.0` s. Si no llega, devuelve `False` y
  `_safe_publish` guarda el mensaje en la cola.
- **Store-and-forward:** al reconectar, `network_runner.flush_queue()` saca los
  pendientes de `/data/pendientes.jsonl` con `take_queue()` y los publica en
  orden. Si falla a mitad, reencola el resto.

## 8. Errores y casos límite

| Caso | Qué ocurre | Cómo se recupera |
|---|---|---|
| Sin WiFi al arrancar | `Wifi` no conecta; el nodo arranca igual | `network_runner` reintenta con backoff (2, 4, 8… s) |
| NTP y HTTP fallan | `synced = False`; `ts_ms` sale del RTC | se reintenta en `network.run()`; `seq` mantiene el orden |
| MQTT caído | `publish` no encuentra broker y encola | `flush_queue()` al reconectar |
| QoS 1 sin `PUBACK` | `publicar()` devuelve `False` a los 5 s | se encola el mensaje |
| Cola llena (> 200) | `enqueue()` devuelve `False` y no escribe | se descarta lo nuevo; la telemetría no se guarda |
| `estado.json` corrupto | `load_state()` devuelve el dict por defecto | arranca con `seq=0`, `total_kwh=0.0`, `boots=0` |
| Ajustes inválidos en flash | `Settings.from_dict` ignora el valor | vuelve al valor de fábrica (`9.0`, `7.4`, `normal`) |
| Flash falla al escribir | `save_state()` devuelve `False` y suma `errors` | el nodo sigue con el estado en RAM |
| Flash llena | el CSV rota a `lecturas.1.csv` y la cola se corta en 200 | se libera espacio; los mensajes nuevos se descartan |
| DHT22 desconectado | `temp_c = None` | el JSON lleva `null`; el log imprime `T=None`; la FSM no derratea |
| LCD ausente | `display.ok()` es `False` | log `"LCD no encontrado"`; el resto del nodo sigue |
| Tarea de fondo falla | `TaskRunner` captura la excepción y la loguea | las otras tareas siguen corriendo |
| `KeyboardInterrupt` | `asyncio.run` se interrumpe y `main.py` lo captura | abre el relé y no reinicia |
| Reinicio en bucle | cada arranque emite `boot` y sube `boots` (se guarda a los 10 s) | el contador en flash delata el bucle |
| Comando desconocido | `commands.py` responde `ok=False` | el ACK lo informa; nada se rompe |

## 9. Ejemplo narrado

Son las **13:00:00 UTC** (08:00 en Bogotá) del 1 de diciembre de 2026. En Wokwi
se pulsa *Play*. El reloj del nodo trabaja en UTC, por eso el `iso` de los
mensajes lleva esa hora.

1. `main.py` conecta el WiFi y obtiene `10.13.37.2`. Luego ejecuta
   `asyncio.run(App().run())`.
2. El constructor imprime `arranque firmware 1.0.0 (ev01)`. `LocalStore` abre
   `/data`; `load_state()` encuentra `seq=6`, `boots=1`, `total_kwh=41.8361` y
   `session_id=2`. El contador de arranques pasa a `2`.
3. `Settings.from_dict` restaura `mode="normal"` y `grid_limit_kw=9.0`. La FSM
   queda en `AVAILABLE`. El LCD responde en `0x27`: la consola muestra
   `LCD listo en 0x27` y la pantalla, `EV SmartCharge` / `fw 1.0.0`.
4. `run()` sincroniza el reloj por NTP (`synced=True`) y emite `boot` a las
   **13:00:03**. `_stamp` sube el contador a **`seq=7`** y arma
   `ts_ms=1796130003000`, `iso="2026-12-01T13:00:03.000Z"`.
   El evento se escribe en `eventos.jsonl` y se publica en `T_EVENTS` con QoS 1.
5. Arranca el `Timer` de 1000 ms y las cinco tareas de fondo.
6. A las **13:00:04** (`tick=1`) los sensores entregan `pv_kw=4.87` (sol),
   `load_kw=3.42` (edificio), `temp_c=31.5`, `hum_pct=48.0`, `dist_cm=42.0` y
   `vehicle=True`. Todavía no hay sesión: estado `CONNECTED`, `charge_kw=0.0` y
   `grid_kw = 3.42 − 4.87 = −1.45 kW` (exporta a la red).
7. A las **13:00:05** el pulsador verde inicia la sesión **3**. `inputs.py` emite
   `session_start` (`seq=8`); en el siguiente ciclo `control.py` emite `state`
   (`seq=9`) y la FSM pasa a `CHARGING` con `charge_kw=7.40`.
8. A las **13:00:08** (`tick=5`) `_publish_telemetry` arma el dict con
   `seq=10`, `state="CHARGING"`, `session=3`, `session_kwh=0.008`,
   `total_kwh=41.8443`, `relay=true`, `ip="10.13.37.2"` y `queue=0`. Como
   `5 % 10 != 0`, si no hubiera red **no** se guardaría: es telemetría.
9. El log de consola queda:
   `tele seq=10 CHARGING pv=4.87 load=3.42 ev=7.40 red=5.95 T=31.5 dist=42.0`.
10. A las **13:00:13** (`tick=10`) el control publica la telemetría número 2
    (`seq=11`) y enseguida `_log_local` agrega la fila
    `11,1796130013000,2026-12-01T13:00:13.000Z,4.87,3.42,7.40,5.95,31.5,48.0,42.0,CHARGING,0.019`
    y `_save_state` escribe `"total_kwh": 41.8546` con `tmp + rename`.
11. A las **13:00:53** (`tick=50`) la telemetría se guarda en la cola si MQTT
    está caído: `50 % 10 == 0`. Se guarda una de cada dos muestras, o sea cada
    10 s, no todas.
12. Si en ese momento se desconecta el cable del DHT22, `temp_c` pasa a `None`.
    El JSON publica `"temp_c": null` y el log imprime `T=None`; la FSM no
    derratea por temperatura y el nodo sigue cargando.

## 10. Preguntas frecuentes

**¿Por qué `app.py` no toca los pines directamente?**
Porque cada módulo tiene su responsabilidad: `sensors.py` lee, `actuators.py`
acciona y `microgrid.py` decide. La App solo los conecta. Así se puede probar la
lógica en la PC sin hardware.

**¿Por qué hay un `TaskRunner` en vez de `asyncio.create_task` directo?**
Porque `create_task` es «fuego y olvido»: si la tarea falla, el error se pierde.
`TaskRunner` envuelve la corrutina, la nombra y registra la excepción.

**¿Por qué la telemetría usa QoS 0 y los eventos QoS 1?**
La telemetría se reemplaza cada 5 s, así que perder una muestra no importa. Un
evento (por ejemplo `session_end`) sí importa: QoS 1 obliga al broker a
confirmar con `PUBACK` y, si no llega, se guarda en la cola.

**¿Qué pasa si el nodo arranca sin WiFi?**
Funciona igual: mide, decide, acciona y escribe el CSV. La telemetría y los
eventos se acumulan en `/data/pendientes.jsonl` y se envían cuando vuelve la red.

**¿Qué es `queue=self.control.tick % cfg.LOG_S == 0`?**
Una forma corta de guardar una de cada dos muestras cuando no hay red: se guarda
cuando el tick es múltiplo de 10 (`10`, `20`, `30`…), o sea cada 10 s. Con
`tick=20` da `True`; con `tick=25`, `False`. Evita llenar la cola de 200
mensajes con telemetría repetida.

**¿Por qué `_stamp` modifica el dict en lugar de crear uno nuevo?**
Porque el llamador ya armó el dict con los datos y solo falta el sobre. Se
devuelve el mismo objeto para poder escribirlo en flash y publicarlo sin copiar.

**¿Qué significa que el estado sea «atómico»?**
Que se escribe en `estado.json.tmp` y se renombra a `estado.json`. Si se corta la
luz en el medio, queda el archivo viejo completo o el nuevo completo, nunca uno
a medias.

**¿Se puede crear más de una `App`?**
No conviene: cada una crearía su propio `Timer`, su cliente MQTT y su cola,
peleando por la misma flash y los mismos pines. Por eso `main.py` crea una sola.
