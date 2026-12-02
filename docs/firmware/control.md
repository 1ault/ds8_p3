# Módulo `control.py` — el latido del nodo, una vez por segundo

> Documento para leer **sin saber programar**. Cada término nuevo se define aquí
> y se ilustra con un valor real del proyecto.
> Archivo comentado: [`firmware/control.py`](../../firmware/control.py)
> Módulos vecinos: [`microgrid.py`](microgrid.md) (la FSM) y
> [`sensors.py`](sensors.md) (las medidas).

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes](#5-constantes)
6. [Clase `ControlLoop` y sus métodos](#6-clase-controlloop-y-sus-métodos)
7. [Hardware y protocolos](#7-hardware-y-protocolos)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

El nodo tiene que hacer **siempre lo mismo, en el mismo orden, una vez por
segundo**: medir, decidir, actuar y mostrar. Si esa ronda se hiciera de cualquier
manera —a mano, o con un temporizador que ejecute todo el trabajo— el WiFi se
congelaría y los pulsadores dejarían de responder.

`control.py` resuelve justo eso: convierte un **Timer de hardware** (que solo
sabe avisar "pasó otro segundo") en una **ronda de trabajo ordenada** dentro de
asyncio.

- **Qué recibe:** el objeto `App` de `app.py` ya armado. De ahí saca los cuatro
  sensores (`app.solar`, `app.load`, `app.climate`, `app.vehicle`), la FSM
  (`app.cp`), los actuadores (`app.relay`, `app.lock`, `app.led`, `app.buzzer`,
  `app.display`) y los servicios (`app.tasks`, `app.emit_event`,
  `app._publish_telemetry`, `app._log_local`).
- **Qué devuelve:** nada por `return`. Su efecto está en los pines, en el LCD, en
  la flash y en los mensajes MQTT.
- **Quién lo llama:** `app.py`. En `App.__init__` crea el objeto
  (`self.control = ControlLoop(self)`) y en `App.run` programa el Timer
  (`callback=self.control.on_timer`) y espera la corrutina
  (`await self.control.run()`).
- **Qué pasa si falla:** la FSM nunca deja el relé cerrado sin motivo, pero
  `control.py` **no captura errores**. Si una excepción no prevista sube, la
  tarea de control muere: el nodo deja de muestrear, el LCD se queda congelado y
  los actuadores mantienen la última posición. Para volver hace falta reiniciar
  (`main.py` lo hace ante un error fatal; aquí la tarea ya está dentro de
  asyncio, así que el `except` de `main.py` no la ve).

En números: a 1000 ms por vuelta, un día son **86 400 vueltas**, 17 280
publicaciones de telemetría (cada 5 s) y 8 640 filas de CSV (cada 10 s).

## 2. Analogía cotidiana

`control.py` es la **ronda de un vigilante** en un edificio. Cada segundo hace el
mismo recorrido con la planilla en la mano: mira los medidores (sensores), decide
si abre o cierra la llave de paso (relé), anota la novedad en el libro (eventos),
mueve las luces y la sirena (actuadores) y actualiza el pizarrón de la entrada
(LCD). Una vez por vuelta no hace falta que nadie lo despierte: el **reloj de
pared** (el Timer de hardware) lo llama; el vigilante solo escucha el timbre
(`ThreadSafeFlag`) y arranca la ronda.

Si un medidor está roto, el vigilante escribe "sin dato" en la planilla y sigue:
la ronda no se detiene por un instrumento. La planilla completa se archiva cada
10 s y el resumen se manda a la central cada 5 s.

## 3. Glosario

| Término | Definición | Analogía | Ejemplo del proyecto |
|---|---|---|---|
| `asyncio` | Reparte el tiempo entre varias tareas sin hilos | Mozo que atiende varias mesas | corre `run` junto al LED y el WiFi |
| Corrutina | Función `async def` que puede pausarse en un `await` | Receta que se deja a medias | `async def run(self)` |
| `await` | "Espera aquí sin bloquear el resto" | Esperar el microondas sin dejar de cocinar | `await self.flag.wait()` |
| Tarea | Corrutina ya lanzada y corriendo de fondo | Un mozo más en el salón | `app.tasks.run(..., "beep-inicio")` |
| Timer de hardware | Contador del chip que avisa solo cada tanto | Reloj de pared con alarma | `Timer(period=1000, mode=PERIODIC)` |
| ISR / interrupción | El chip salta a una función corta y vuelve | Teléfono sonando en la cena | `on_timer` |
| `callback` | Función que otro código llama cuando pasa algo | El timbre: no lo aprietas tú | `on_timer` es el callback del Timer |
| `ThreadSafeFlag` | Bandera de asyncio que se puede encender desde una ISR | Timbre de puerta entre dos cuartos | `self.flag.set()` / `.wait()` |
| Flag / bandera | Un dato que dice "pasó algo" | Luz piloto encendida | `self.flag` |
| `tick` | Número de vuelta del ciclo = segundo de operación | Cada timbrazo de la ronda | `self.tick = 37` |
| FSM | Máquina de estados finitos: estados y reglas de cambio | Semáforo | `microgrid.step()` devuelve el estado |
| Evento | Aviso de que algo cambió | Novedad anotada en el libro | `("state", {"to": "CHARGING"})` |
| `snapshot` | Foto resumida del estado en un instante | Polaroid del tablero | `app.cp.snapshot()` |
| Telemetría | Paquete periódico de medidas hacia la nube | Reporte diario a la central | cada 5 s, `pv_kw`, `charge_kw`… |
| MQTT | Mensajería por canales (tópicos) | Casillero con dirección | `ds8/evcharge/ev01/telemetry` |
| QoS | Calidad de entrega MQTT (0 = a lo sumo una vez) | Carta normal vs. con acuse | telemetría QoS 0, eventos QoS 1 |
| Flash | Memoria que conserva datos sin energía | Cuaderno | `lecturas.csv`, `estado.json` |
| CSV | Texto con valores separados por comas | Planilla de una sola hoja | una fila cada 10 s |
| LCD | Pantalla 16×2 del nodo | Pizarrón de la entrada | página 0 y página 1 |
| `None` | "No hay valor" | Casillero vacío | `temp_c = None` si falla el DHT22 |
| `%.2f` / `%d` | Formatos de texto: 2 decimales / entero | Regla de dibujo | `pv=4.87`, `seq=37` |

> **Ojo con los formatos:** `control.py` **no** arma texto. Entrega los `float`
> tal cual y los formatos viven donde se imprime: `"%.2f"` para las potencias y
> `"%d"` para `seq` están en `app._publish_telemetry`, y `"%5.1f"` está en
> `actuators.Display.render`. Si `control.py` redondeara, el CSV y la nube
> perderían precisión.

## 4. Diagrama de flujo

```text
app.py: Timer(period=1000 ms, mode=PERIODIC, callback=control.on_timer)
        |
        v  (cada 1000 ms, en contexto de interrupcion)
on_timer(_timer)
        |
        +--> self.flag.set()        ... solo enciende la bandera
        |
        v  (la tarea dormida se despierta)
await self.flag.wait()
        |
        v
self.tick += 1                     ... tick = 1, 2, 3, ... (segundos)
        |
        v
_read_sensors()
        +--> solar.read_kw()       ... (4.87 kW, 12345)
        +--> load.read_kw()        ... (3.42 kW, 22418)
        +--> climate.read()        ... (28.5 C, 61.0 %) o (None, None)
        +--> vehicle.distance_cm() ... 34.2 cm o None
        +--> vehicle.present(34.2) ... True (34.2 < 60.0)
        |
        v  r = {"pv_kw": 4.87, "load_kw": 3.42, ...}; app.reading = r
app.cp.step(4.87, 3.42, 28.5, True, 1.0)
        |
        +--> eventos = [("state", {"from": "CONNECTED", "to": "CHARGING"})]
        |
        v
_handle_events(eventos)
        |
        +--> emit_event("state", ...) ...... flash + MQTT QoS 1 + consola
        +--> tasks.run(buzzer.beep(2400, 80, 2), "beep-inicio")
        |
        v
apply_actuators()
        +--> relay.set(True)       ... GP2 = 1, contactor cerrado
        +--> lock.set(True)        ... servo a 90 grados (conector trabado)
        +--> led.show("CHARGING", parpadeo=True) ... azul a 2 Hz
        +--> buzzer.alarm = False
        |
        v
snap = app.cp.snapshot()           ... state, charge_kw=7.4, grid_kw=5.95...
        |
        v
display.render(snap, 4.87, 3.42, (tick // 4) % 2)
        |
        +--> pagina 0: "CARGANDO   7.4kW" / "S1  0.00kWh NOR"
        +--> pagina 1: "PV 4.9 Ld 3.4"    / "Red  5.9kW OK"
        |
        v
tick % 5 == 0 ?  --si--> _publish_telemetry(r, snap)   ("%.2f", QoS 0)
        |
        v
tick % 10 == 0 ? --si--> _log_local(r, snap)           (CSV + estado.json)
        |
        v
vuelve a await self.flag.wait()    ... espera el proximo segundo
```

## 5. Constantes

`control.py` **no declara constantes propias**: todas las que usa vienen de
`config.py` y se leen como `cfg.NOMBRE`. Ésta es la tabla de las que participan
en la ronda.

| Constante | Valor | Unidad | Por qué ese valor | Si se cambia |
|---|---|---|---|---|
| `SAMPLE_MS` | `1000` | ms | 1 muestra/s: el DHT22 tarda ~2 s por lectura y el HC-SR04, ~60 ms | más bajo satura el CPU; más alto hace lenta la reacción |
| `MS_PER_S` | `1000` | ms | milisegundos que tiene un segundo; convierte `SAMPLE_MS` a segundos | cambiaría el `dt_s` de la energía (kWh) |
| `LCD_PAGE_TICKS` | `4` | ticks (s) | 4 s por página: tiempo para leer el LCD 16×2 | más bajo: el texto parpadea y no se alcanza a leer |
| `TELEMETRY_S` | `5` | s | telemetría cada 5 s: suficiente para el panel y barata en RAM | más bajo: más tráfico y más cola; más alto: menos resolución |
| `LOG_S` | `10` | s | una fila de CSV cada 10 s: cuida la vida útil de la flash | más bajo: la flash se llena y rota antes |
| `BEEP_START_HZ` | `2400` | Hz | tono agudo de "empezó la carga" | un piezo puede no responder por encima de ~4 kHz |
| `BEEP_START_MS` | `80` | ms | pitido corto, dos veces | pitidos largos tapan la voz del siguiente evento |
| `BEEP_START_N` | `2` | veces | dos pitidos = "arrancó" | con 1 se confunde con la confirmación de comando |
| `BEEP_STOP_HZ` | `1500` | Hz | tono más grave de "terminó" | se pierde la diferencia con el de inicio |
| `BEEP_STOP_MS` | `150` | ms | un solo pitido, un poco más largo | suena igual que un rechazo si se acorta |

Cálculo de las cadencias (el `%` es el resto de la división):

```text
pagina del LCD : (tick // 4) % 2  -> 0,0,0,1,1,1,1,0...  cambia cada 4 s
telemetria     : tick % 5 == 0    -> en los ticks 5, 10, 15, 20...
registro CSV   : tick % 10 == 0   -> en los ticks 10, 20, 30, 40...
```

## 6. Clase `ControlLoop` y sus métodos

### Tabla resumen

| Método | Para qué | Devuelve | Quién lo usa |
|---|---|---|---|
| `ControlLoop.__init__` | Guardar la app y crear bandera y contador | — | `app.py` |
| `on_timer` | Callback del Timer: encender la bandera | — | Timer de hardware |
| `apply_actuators` | Traducir estado → relé, servo, LED, buzzer | — | `run` |
| `_read_sensors` | Leer los 4 sensores y armar el diccionario | `dict` de 9 claves | `run` |
| `_handle_events` | Publicar eventos y lanzar beeps | — | `run` |
| `run` | La ronda completa, para siempre | nunca retorna | `App.run` |

### `ControlLoop.__init__`

- **Para qué existe:** dejar el objeto listo antes de que llegue el primer tick.
- **Entradas:** `app`, el objeto `App` ya construido (con sensores, FSM y
  actuadores adentro).
- **Salidas:** ninguna (es el constructor).
- **Efectos:** crea `self.flag` (`asyncio.ThreadSafeFlag`) y pone `self.tick = 0`.
  No toca pines todavía.
- **Errores:** ninguno; solo asigna atributos.
- **Quién lo usa:** `app.py`, en `App.__init__`.
- **Llamada real:** `self.control = ControlLoop(self)`.

### `ControlLoop.on_timer`

- **Para qué existe:** ser el **callback** del Timer de hardware. Corre en
  contexto de interrupción, así que tiene que ser instantáneo.
- **Entradas:** `_timer`, el objeto `Timer` que MicroPython pasa solo. El guion
  bajo dice "no lo uso".
- **Salidas:** ninguna.
- **Efectos:** `self.flag.set()` — enciende la bandera que espera `run`. Es la
  única operación que se permite dentro de la ISR.
- **Errores:** ninguno; `set()` no lanza.
- **Quién lo usa:** el Timer de `app.py`.
- **Llamada real:** `self.timer.init(period=cfg.SAMPLE_MS, mode=Timer.PERIODIC,
  callback=self.control.on_timer)`.
- **Por qué no medir aquí:** leer el DHT22 bloquea ~2 ms y el HC-SR04 hasta
  30 ms; eso congelaría el WiFi y los pulsadores.

### `ControlLoop.apply_actuators`

- **Para qué existe:** pasar del "estado lógico" de la FSM al mundo físico.
- **Entradas:** ninguna directa; lee `app.cp.state` (`"CHARGING"`, `"FAULT"`…) y
  `app.cp.session_active` (`True`/`False`).
- **Salidas:** ninguna.
- **Efectos:**
  - `app.relay.set(estado == "CHARGING")` → GP2 en 1 solo al cargar.
  - `app.lock.set(app.cp.session_active)` → servo GP3 a 90° con sesión, a 0° sin
    sesión.
  - `app.led.show(estado, parpadeo=estado in ("CHARGING", "FAULT"))` → color del
    estado y parpadeo a 2 Hz (azul cargando, rojo en falla).
  - `app.buzzer.alarm = estado == "FAULT"` → la tarea `Buzzer.run` convierte esa
    bandera en la sirena bitonal (1800 / 1200 Hz).
- **Errores:** no captura; si un `Pin` falla, la excepción sube y corta la ronda.
- **Quién lo usa:** `run`, después de `_handle_events`.
- **Llamada real:** `self.apply_actuators()`.

### `ControlLoop._read_sensors`

- **Para qué existe:** juntar las cuatro medidas en un solo diccionario con
  nombres estables, para que la FSM, el LCD y la telemetría no sepan de pines.
- **Entradas:** ninguna; usa `app.solar`, `app.load`, `app.climate`,
  `app.vehicle`.
- **Salidas:** `dict` con 9 claves:

  | Clave | Tipo | Unidad / rango | Ejemplo |
  |---|---|---|---|
  | `pv_kw` | float | kW, 0.00..6.00 | `4.87` |
  | `load_kw` | float | kW, 0.00..10.00 | `3.42` |
  | `temp_c` | float o `None` | °C, -40..125 | `28.5` |
  | `hum_pct` | float o `None` | %, 0..100 | `61.0` |
  | `dist_cm` | float o `None` | cm, 2..500 | `34.2` |
  | `vehicle` | bool | — | `True` |
  | `ldr_raw` | int | ADC, 0..65535 | `12345` |
  | `pot_raw` | int | ADC, 0..65535 | `22418` |

- **Efectos:** un ADC por sensor analógico (microsegundos), una lectura del
  DHT22 como mucho cada 2 s y un disparo de ultrasonido (hasta 30 ms si no hay
  eco).
- **Errores:** no captura. Los fallos normales ya vienen como `None` desde
  `sensors.py`; una excepción no prevista tumbaría la ronda.
- **Quién lo usa:** `run`, una vez por segundo.
- **Llamada real:** `r = self._read_sensors()`.

### `ControlLoop._handle_events`

- **Para qué existe:** reaccionar a la lista que devolvió la FSM: publicar cada
  evento y, cuando corresponde, hacer sonar un aviso.
- **Entradas:** `eventos`, lista de tuplas `(tipo, datos)`; puede venir vacía.
- **Salidas:** ninguna.
- **Efectos:** `app.emit_event(...)` escribe en `eventos.jsonl`, publica por MQTT
  con QoS 1 e imprime en consola; además lanza tareas de beep.
- **Ramas y su motivo:**

  | Rama | Evento | Qué hace y por qué |
  |---|---|---|
  | `if tipo == "state"` | cambió la FSM | publica; si el destino es `CHARGING`, suena el aviso de inicio |
  | `if datos["to"] == "CHARGING"` | entró a cargar | `beep(2400 Hz, 80 ms, 2)` = "empezó la carga" |
  | `elif tipo == "session_end"` | fin de sesión | `beep(1500 Hz, 150 ms)` = "terminó" |
  | `elif tipo == "fault"` | falla térmica o parada | publica con nivel `"critical"` |
  | `elif tipo == "grid_overload"` | red por encima del límite | publica con nivel `"warning"` |
  | `else` | cualquier otro (`grid_normal`) | publica con nivel `"info"` |

- **Errores:** un evento `"state"` sin la clave `"to"` daría `KeyError`; la FSM
  siempre la incluye.
- **Quién lo usa:** `run`, justo después de `app.cp.step(...)`.
- **Llamada real:** `self._handle_events(eventos)`.

### `ControlLoop.run`

- **Para qué existe:** es la ronda. Espera la bandera y ejecuta los seis pasos.
- **Entradas:** ninguna (usa `self.app`).
- **Salidas:** no retorna nunca; solo termina si se cancela la tarea o si una
  excepción sube.
- **Efectos:** todo el ciclo (pines, LCD, flash, MQTT).
- **Errores:** no captura; una excepción deja el nodo sin muestreo hasta el
  próximo reinicio.
- **Quién lo usa:** `app.py`, al final de `App.run`.
- **Llamada real:** `await self.control.run()`.

Detalle de las dos líneas con cálculos:

```text
cfg.SAMPLE_MS / cfg.MS_PER_S = 1000 / 1000 = 1.0 s
    -> dt_s: tiempo que se integra para la energía (kWh) de la sesión

(self.tick // 4) % 2
    -> tick 1,2,3  = 0   pagina 0 (estado y potencia)
    -> tick 4..7   = 1   pagina 1 (balance de red)
    -> tick 8..11  = 0   vuelve a la pagina 0
```

## 7. Hardware y protocolos

| Recurso | Pin / canal | Modo | Para qué en este módulo |
|---|---|---|---|
| Relé (contactor) | GP2 | salida digital | `1` solo en `CHARGING`; `0` en todo lo demás |
| Servo del conector | GP3 | PWM 50 Hz | 90° = trabado con sesión; 0° = libre |
| LED RGB | GP22 / GP21 / GP20 | PWM 1 kHz | color del estado; parpadeo en `CHARGING` y `FAULT` |
| Buzzer piezo | GP6 | PWM | sirena si `alarm`, avisos puntuales por `beep()` |
| LCD 16×2 | I2C0: SDA GP4, SCL GP5, `0x27` | I2C 100 kHz | dos páginas que alternan cada 4 s |
| Timer | interno | periódico, 1000 ms | dispara `on_timer` |
| Flash | `/data` | — | `lecturas.csv` cada 10 s, `estado.json` |
| MQTT | `…/telemetry` QoS 0 | red | cada 5 s |
| MQTT | `…/events` QoS 1 | red | por cada evento (`state`, `fault`, `session_end`…) |

**Tiempos del sistema.** Todo cuelga de `tick`: 1 tick = 1 s. Si el Timer se
atrasa (por ejemplo, porque el DHT22 bloqueó 2 ms), no se pierde ningún tick: la
bandera queda encendida y la ronda se ejecuta en cuanto puede. Eso sí, dos
segundos pueden quedar más juntos de lo normal y la energía de la sesión se
calcula con `dt_s = 1.0` fijo, así que un atraso grande subestima un poco los kWh.

**Por qué el Timer y no `asyncio.sleep(1)`.** `asyncio.sleep` se desfasa con la
carga (cada espera arrastra milisegundos) y no tiene prioridad. El Timer de
hardware del RP2040 es un contador independiente: avisa igual aunque el WiFi
esté ocupado.

## 8. Errores y casos límite

| Caso | Qué se ve | Cómo se recupera |
|---|---|---|
| DHT22 desconectado | `temp_c=None`, `hum_pct=None`; `ClimateSensor.errors` sube | la FSM no derratea por temperatura; se reintenta cada 2 s |
| HC-SR04 sin eco (plaza vacía) | `dist_cm=None`, `vehicle=False` | estado `AVAILABLE`; se reintenta al segundo siguiente |
| LDR o potenciómetro al tope | `pv_kw=6.00`, `load_kw=10.00` | `adc_a_kw` recorta con `clamp`; no rompe nada |
| LCD no encontrado | `display.render` no hace nada | el nodo sigue; telemetría y control no se afectan |
| MQTT caído | `app.publish` encola en `pendientes.jsonl` | `network_runner` vacía la cola al reconectar |
| Flash llena | el CSV rota a `lecturas.1.csv` | rotación de un nivel en `storage.py` |
| Excepción en un sensor | la tarea de control muere | reinicio del nodo (`main.py` o el botón) |
| Timer atrasado | la ronda se ejecuta tarde, sin perder la bandera | se recupera sola; el kWh puede quedar algo corto |
| Dos eventos `state` seguidos | dos beeps | es correcto: cada transición avisa |
| `eventos` vacía | no pasa nada en `_handle_events` | es el caso normal: la FSM solo emite cuando hay novedad |

## 9. Ejemplo narrado

Son las 10:00:37. El nodo lleva 37 segundos encendido, así que `tick = 37`.

1. El Timer cumple sus 1000 ms y llama a `on_timer`. La ISR enciende la
   bandera; la tarea de `run` despierta y suma `tick = 37`.
2. `_read_sensors()` mide: LDR con `raw = 12345` → `65535 − 12345 = 53190` →
   `53190 / 65535 × 6.0 = 4.87 kW`; potenciómetro con `raw = 22418` →
   `22418 / 65535 × 10.0 = 3.42 kW`; DHT22 `28.5 °C` y `61.0 %`; HC-SR04 con un
   eco de `1984 µs` → `1984 / 58.0 = 34.2 cm` → `vehicle = True` (34.2 < 60).
3. `app.cp.step(4.87, 3.42, 28.5, True, 1.0)`. Modo `normal`:
   `disponible = 9.0 + 4.87 − 3.42 = 10.45 kW`; el tope del cargador manda:
   `7.40 kW`, motivo `"max"`. Devuelve un evento
   `("state", {"from": "CONNECTED", "to": "CHARGING"})`.
4. `_handle_events`: publica el evento (flash + MQTT QoS 1) y lanza
   `buzzer.beep(2400, 80, 2)`. Se oyen dos pitidos agudos.
5. `apply_actuators`: GP2 = 1 (contactor cerrado), servo a 90° (conector
   trabado), LED azul parpadeando, buzzer en silencio.
6. `snapshot()`: `charge_kw = 7.40`, `grid_kw = 3.42 + 7.40 − 4.87 = 5.95 kW`,
   `session_kwh = 0.002` (7.40 × 1 s / 3600), `state = "CHARGING"`.
7. LCD: `tick // 4 = 9`, `9 % 2 = 1` → página 1: `"PV 4.9 Ld 3.4"` y
   `"Red  5.9kW OK"`.
8. `37 % 5 = 2` → este segundo **no** se publica telemetría.
9. `37 % 10 = 7` → tampoco se escribe el CSV.
10. Vuelve a `await self.flag.wait()`. En el tick 40 sí se publica telemetría y,
    en el 40 también, se escribe la fila del CSV (40 es múltiplo de 5 y de 10).

A los 12 minutos de carga, el DHT22 marca `41.2 °C`: como supera los `40.0 °C`,
`power_budget` baja la potencia a `7.4 / 2 = 3.70 kW` y el motivo pasa a
`"temp"`. El LCD muestra `3.7 kW` y la telemetría lo publica; el relé sigue
cerrado porque el cargador sigue entregando. Si la temperatura llegara a
`55.0 °C`, la FSM dispararía el evento `fault`, el LED pasaría a rojo
parpadeante, la sirena sonaría y el relé se abriría en la misma ronda.

## 10. Preguntas frecuentes

**¿Por qué el Timer avisa con una bandera y no hace el trabajo él mismo?**
 Porque la ISR debe durar microsegundos. Leer un sensor o publicar por WiFi
 dentro de una interrupción congela el resto del sistema.

**¿Qué pasa si la ronda tarda más de un segundo?**
 La bandera queda encendida y la vuelta siguiente arranca enseguida; no se
 pierde ninguna vuelta. El costo es que la energía de la sesión se integra con
 `dt_s = 1.0` fijo y queda algo subestimada.

**¿Por qué se lee el DHT22 cada 2 s y no cada segundo?**
 El sensor no admite lecturas más seguidas; si se insiste, devuelve error.
 `ClimateSensor` cachea y `control.py` simplemente recibe el mismo valor dos
 veces.

**¿Dónde están los formatos `%.2f` y `%d`?**
 En `app.py`: `"tele seq=%d ... pv=%.2f"`. `control.py` no formatea texto, para
 no perder precisión en el CSV ni en la nube.

**¿Por qué el LCD cambia de página cada 4 s?**
 Porque no entran estado, potencia, sesión y balance en 16×2. Cuatro segundos es
 lo que tarda una persona en leer dos líneas.

**¿Qué ocurre si el buzzer está silenciado?**
 `Buzzer.muted` se revisa dentro de `_tone`; la tarea no suena aunque
 `apply_actuators` haya puesto `alarm=True`.

**¿Se puede llamar a `run` dos veces?**
 No: habría dos tareas esperando la misma bandera y el trabajo se duplicaría.
 `app.py` la arranca una sola vez, al final de `App.run`.

**¿Por qué `_read_sensors` guarda también `ldr_raw` y `pot_raw`?**
 Para diagnóstico: si un kW parece raro, el valor crudo de 16 bits dice si el
 problema está en el ADC o en la escala. La telemetría no los publica.
