# Arquitectura del sistema

**EV SmartCharge** es un sistema IoT ciberfísico que simula una microrred con
paneles solares, la demanda de un edificio y un punto de carga de vehículo
eléctrico de 7,4 kW. Este documento describe las capas, los módulos y las
decisiones de diseño.

![Arquitectura](img/arquitectura.png)

---

## 1. Vista general

```
┌──────────────────────────────┐        ┌──────────────────────────┐
│ DISPOSITIVO                  │  MQTT  │ BROKER                   │
│ Raspberry Pi Pico W          │◄──────►│ HiveMQ                   │
│ MicroPython + asyncio        │        │ broker.hivemq.com:1883   │
│ 4 sensores · 5 actuadores    │        │ ds8/evcharge/ev01/#      │
└──────────────────────────────┘        └────────────┬─────────────┘
                                                     │
                                        ┌────────────▼─────────────┐
                                        │ BACKEND PYTHON (asyncio) │
                                        │ puente MQTT              │
                                        │ comandos con ACK         │
                                        │ SQLite (histórico)       │
                                        │ API REST + panel SSE     │
                                        │ cliente ThingSpeak       │
                                        └────────────┬─────────────┘
                                                     │ HTTP / SSE
                                        ┌────────────▼─────────────┐
                                        │ USUARIO                  │
                                        │ panel web del operador   │
                                        │ canal de ThingSpeak      │
                                        │ TalkBack (nube → nodo)   │
                                        └──────────────────────────┘
```

### Por qué hay un backend en medio

1. **SQLite no cabe en la Pico W.** El histórico, los eventos y la auditoría
   de comandos viven en el servidor.
2. **Los comandos necesitan validación y ACK.** El backend valida, registra
   antes de publicar y espera la confirmación; si no llega, queda `TIMEOUT`.
3. **El panel debe funcionar sin nube.** El histórico local y la interfaz no
   dependen de ThingSpeak; la nube es un extra.

---

## 2. Capa de dispositivo (Pico W + MicroPython)

### 2.1 Componentes

| Componente | Tipo | GPIO | Función |
|---|---|---|---|
| DHT22 | sensor digital | GP28 | temperatura y humedad del cargador |
| LDR (módulo) | sensor analógico | GP26 / ADC0 | irradiancia → generación solar (0–6 kW) |
| Potenciómetro | sensor analógico | GP27 / ADC1 | demanda del edificio (0–10 kW) |
| HC-SR04 | sensor ultrasónico | TRIG GP17 · ECHO GP16 | vehículo en la plaza (< 60 cm) |
| Pulsador rojo | entrada IRQ | GP19 | parada de emergencia (E-STOP) |
| Pulsador verde | entrada IRQ | GP18 | iniciar/detener sesión; reset de falla |
| Relé | actuador digital | GP2 | contactor del cargador |
| Servo SG90 | actuador PWM | GP3 | bloqueo del conector |
| LED RGB | actuador PWM | GP22 / GP21 / GP20 | estado del cargador |
| Buzzer | actuador PWM | GP6 | avisos y sirena de falla |
| LCD 16×2 I²C | salida I²C | SDA GP4 · SCL GP5 | potencias, estado y energía |

> El firmware controla un **relé** en GP2. El diseño de referencia y el
> informe lo incluyen; la variante actual de `firmware/diagram.json` lo omite y
> conecta GP2 directamente al LED de salida EV. Antes de entregar hay que
> unificar el diagrama (ver [`checklist.md`](checklist.md)).

### 2.2 Organización del firmware

Son 11 módulos con una responsabilidad cada uno:

| Módulo | Responsabilidad |
|---|---|
| `main.py` | conecta el Wi-Fi antes de los periféricos y arranca `asyncio` |
| `config.py` | pines, umbrales, tiempos, tópicos y versión |
| `app.py` | orquestador: ISR, Timer, tareas, publicación, comandos y cola |
| `microgrid.py` | lógica pura: balance de potencia, FSM y energía de la sesión |
| `sensors.py` | DHT22, LDR, potenciómetro y HC-SR04 con lecturas tolerantes a fallos |
| `actuators.py` | relé, servo, LED RGB, buzzer y LCD |
| `lcd_i2c.py` | driver mínimo del LCD sobre PCF8574 |
| `storage.py` | CSV/JSONL local, estado atómico y cola *store-and-forward* |
| `clock.py` | NTP/HTTP y marcas de tiempo enteras |
| `net.py` | Wi-Fi con reintentos y estado de la señal |
| `mqtt_client.py` | cliente MQTT 3.1.1 propio sobre `asyncio` |

La separación `microgrid.py` (lógica pura) ↔ `sensors.py`/`actuators.py`
(hardware) es lo que permite probar la FSM en CPython sin placas ni Wokwi.

### 2.3 Concurrencia y eventos

No hay `while True` bloqueantes en el control. El programa usa:

| Fuente | Mecanismo | Consumidor |
|---|---|---|
| Pulsador E-STOP | IRQ de hardware (flanco de bajada) | `_task_irq` |
| Pulsador SESIÓN | IRQ de hardware (flanco de bajada) | `_task_irq` |
| Muestreo de sensores | `machine.Timer` periódico de 1 Hz | `_task_control` |
| Comandos MQTT | callback del cliente MQTT | `_handle_command` |
| Caída de WiFi/MQTT | `asyncio.Event` del cliente | `_task_network` |

Las ISR solo anotan el evento y despiertan un `asyncio.ThreadSafeFlag`; el
trabajo real ocurre en tareas cooperativas. El antirrebote es de 250 ms.

Tareas principales:

| Tarea | Periodo | Qué hace |
|---|---|---|
| `_task_control` | 1 s (Timer) | lee sensores, avanza la FSM, aplica actuadores, pinta LCD |
| `_task_irq` | evento | atiende E-STOP y SESIÓN |
| `_task_network` | evento | Wi-Fi, NTP, MQTT, Last Will, vaciado de la cola |
| `_task_heartbeat` | 30 s | imprime estado, cola y memoria libre |
| `led.run` / `buzzer.run` | 250/200 ms | parpadeo y sirena bitonal |

La telemetría se publica cada 5 s y el registro local se escribe cada 10 s.

---

## 3. Máquina de estados del cargador

![Máquina de estados](img/fsm.png)

| Estado | Significado | Relé | Potencia |
|---|---|---|---|
| `AVAILABLE` | no hay vehículo en la plaza | abierto | 0 |
| `CONNECTED` | vehículo presente, sin sesión | abierto | 0 |
| `CHARGING` | sesión activa y presupuesto ≥ 1,4 kW | cerrado | `charge_kw` |
| `PAUSED` | sesión activa pero sin potencia suficiente | abierto | 0 |
| `FAULT` | E-STOP o sobretemperatura; requiere reset | abierto | 0 |

Eventos que emite la FSM: `state`, `session_start`, `session_end`, `fault`,
`grid_overload` y `grid_normal`. El E-STOP y el reset también se pueden
accionar por comando remoto, pero el botón físico tiene prioridad por IRQ.

---

## 4. Algoritmo de potencia

El presupuesto se calcula en `microgrid.power_budget()`:

```
eco:          disponible = pv_kw - load_kw
normal/fast:  disponible = grid_limit_kw + pv_kw - load_kw

kw = min(disponible, charger_max_kw)          # 7,4 kW
si hay demanda_response y mode != fast:
    kw = min(kw, dr_limit_kw)
si temp_c >= 40 °C:
    kw = min(kw, charger_max_kw / 2)
kw = max(0, kw)
```

- `grid_limit_kw = 9,0` por defecto; `charger_max_kw = 7,4`.
- `charger_min_kw = 1,4` (6 A): por debajo el estándar IEC 61851 no carga y
  la FSM pasa a `PAUSED`.
- `temp_derate_c = 40 °C` reduce al 50 %; `temp_fault_c = 55 °C` dispara
  `FAULT` y exige reset.
- La sobrecarga se detecta con `grid_kw = load_kw + charge_kw - pv_kw` y se
  publica `grid_overload`/`grid_normal` con histéresis de estado.

---

## 5. Tiempo y almacenamiento local

La Pico W no tiene RTC con batería. `clock.py` sincroniza por NTP y, si el
puerto 123 está bloqueado, por la cabecera HTTP `Date`. Cada registro lleva:

- `ts_ms`: milisegundos UNIX como **entero** (los `float` de 32 bits de la
  Pico pierden precisión);
- `iso`: texto ISO-8601 en UTC;
- `seq`: contador monótono persistido en flash;
- `synced`: indica si el reloj estaba sincronizado.

`storage.py` guarda:

| Archivo | Contenido |
|---|---|
| `/data/lecturas.csv` | una fila por muestra, con rotación a `lecturas.1.csv` |
| `/data/eventos.jsonl` | eventos y comandos ejecutados |
| `/data/pendientes.jsonl` | cola *store-and-forward* de mensajes MQTT |
| `/data/estado.json` | `seq`, energía total, sesión y arranques |

`estado.json` se escribe en un temporal y se renombra (atómico en LittleFS).
Si no hay broker, la telemetría se encola y se reenvía al reconectar.

---

## 6. MQTT

| Tópico | Sentido | QoS | Contenido |
|---|---|---|---|
| `ds8/evcharge/ev01/telemetry` | nodo → backend | 0 | potencias, temperatura, estado, energía, `seq`, `ts_ms` |
| `ds8/evcharge/ev01/events` | nodo → backend | 1 | estados, E-STOP, fallas, sobrecarga, fin de sesión |
| `ds8/evcharge/ev01/status` | nodo → backend | 1, retenido | `online` / `offline` (Last Will) |
| `ds8/evcharge/ev01/ack` | nodo → backend | 1 | resultado de cada comando (`id`, `ok`, `result`) |
| `ds8/evcharge/ev01/history` | nodo → backend | 1 | últimas lecturas de la flash |
| `ds8/evcharge/ev01/cmd` | backend → nodo | 1 | `{id, cmd, args, source}` |

El cliente es propio (`mqtt_client.py`): CONNECT con Last Will, SUBSCRIBE,
PUBLISH QoS 0/1 con PUBACK, PINGREQ y reconexión con backoff. El backend usa
`paho-mqtt` y reenvía los mensajes al bucle de asyncio con
`call_soon_threadsafe`.

Comandos válidos: `start`, `stop`, `reset`, `estop`, `ping`, `set_mode`,
`set_limit`, `demand_response`, `history`, `mute`.

---

## 7. Backend

`backend/` es un servicio asyncio con estas piezas:

| Módulo | Responsabilidad |
|---|---|
| `main.py` | arranque, tareas de fondo, API REST y SSE |
| `config.py` | configuración desde `.env` |
| `mqtt_bridge.py` | paho en un hilo → cola asyncio |
| `storage.py` | DAO SQLite con consultas parametrizadas |
| `commands.py` | lista blanca, envío, ACK y timeout |
| `cloud.py` | ThingSpeak: canal y TalkBack |
| `cli.py` | consultas de históricos por terminal |
| `static/index.html` | panel en vivo (SSE + Chart.js) |

Tareas: `procesar_mqtt` (telemetría/eventos/ACK/estado), `subir_nube` (canal
cada 20 s) y `talkback` (cola de comandos cada 10 s). El panel se sirve en
`127.0.0.1:8000` y se actualiza por SSE.

---

## 8. Nube

ThingSpeak cumple dos funciones: **dashboard** de 8 campos y **TalkBack** para
comandos nube → nodo. El detalle está en
[`plataforma_nube.md`](plataforma_nube.md). Sin claves, el sistema funciona
igual en local y el panel muestra la nube como inactiva.

---

## 9. Gestión de RAM

La Pico W tiene 264 KB de RAM y el firmware se compila desde `.py` en cada
arranque, así que cada byte cuenta. Decisiones aplicadas:

| Medida | Efecto |
|---|---|
| **Cero `"""docstrings"""`** en firmware, backend, tests y scripts | el texto es comentario `#` y no llega al bytecode |
| **`const()` en todo `config.py`** (enteros, cadenas y flotantes) | no crea globales ni busca nombres en tiempo de ejecución |
| **`gc.collect()`** después de importar `App` | libera la memoria temporal de la compilación |
| **Sin `hal.py`/`bus.py` extra** | cada objeto/cola adicional cuesta RAM; la separación se hace por módulos |
| Constantes de hardware, storage y LCD en `config.py` | un solo punto, sin números mágicos repartidos |

Medición en Wokwi después del arranque:

```
[ev] latido estado=CONNECTED mqtt=True cola=0 irq=0 mem=146096
```

Quedan **~146 KB libres** (`gc.mem_free()`) con WiFi, MQTT, LCD, sensores y
tareas asíncronas activos.

> `ds8_p2` usa `hal.py` y `bus.py` para poder probar el hardware en CPython.
> Aquí se priorizó RAM: la misma separación existe en `sensors.py`,
> `actuators.py`, `net.py`, `lcd_i2c.py` (hardware), `microgrid.py` (lógica
> pura) y `app.py` (eventos). Si se necesita el HAL literal, se puede añadir,
> pero no es gratis en RAM.

---

## 10. Seguridad y limitaciones conocidas

- El broker es **público y sin TLS/credenciales** (`broker.hivemq.com:1883`).
  Cualquiera con el prefijo puede publicar; para producción usar TLS 8883 y
  credenciales.
- El panel escucha en `127.0.0.1` y tiene **Basic auth opcional** con
  `PANEL_PASSWORD`; sin esa clave queda abierto y no debe exponerse.
- El panel inserta datos de MQTT con `innerHTML`; un publicador malicioso
  podría inyectar HTML/JS. Es una deuda de seguridad conocida.
- Los ajustes `set_mode`, `set_limit` y `demand_response` viven en RAM: al
  reiniciar la Pico vuelven a `config.py`. Es una mejora pendiente.
- No hay OTA ni watchdog de hardware; el nodo reinicia con el botón o con el
  firmware.
- El relé ya está en el diagrama full-board de 19 partes/98 conexiones.

---

## 11. Decisiones de diseño

| Decisión | Por qué |
|---|---|
| Cliente MQTT propio en el nodo | MicroPython no trae MQTT; el cliente propio permite LWT, QoS 1 y backoff sin dependencias |
| Lógica de microrred pura | Se prueba en CPython (23 tests) sin `machine` ni Wokwi |
| SQLite en el backend | Histórico y auditoría fuera del microcontrolador |
| SSE en vez de WebSocket | Un solo sentido, reconexión nativa y menos dependencias |
| Backend como intermediario | Valida comandos, audita, reintenta y desacopla la nube |
| Timestamp entero en la Pico | Evita la pérdida de precisión de `float` de 32 bits |
| `INSERT OR IGNORE` con `UNIQUE` | Hace idempotente el reenvío de la cola offline |
