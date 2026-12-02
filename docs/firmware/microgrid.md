# Módulo `microgrid.py` — el cerebro que reparte la energía

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí y se ilustra con un valor real del proyecto.
> Archivo comentado: [`firmware/microgrid.py`](../../firmware/microgrid.py)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes](#5-constantes)
6. [Clases y funciones](#6-clases-y-funciones)
7. [Hardware y protocolos](#7-hardware-y-protocolos)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

El nodo EV SmartCharge tiene tres fuentes de energía que compiten: el **sol**
(los paneles), la **red eléctrica** (con un límite contratado) y el **edificio**
(que consume). El cargador del auto es un cuarto consumidor, el más grande de
todos: hasta 7.4 kW.

`microgrid.py` responde una sola pregunta cada segundo:

> *"¿Cuánta potencia puedo entregarle al auto ahora mismo sin pasarme del
> límite de la red y sin dejar al edificio sin energía?"*

- **Qué recibe:** las lecturas ya convertidas a kW (`pv_kw`, `load_kw`), la
  temperatura (`temp_c`), si hay vehículo (`vehicle`) y cuánto duró el ciclo
  (`dt_s`). Además, un objeto `Settings` con los límites vigentes.
- **Qué devuelve:** una lista de **eventos** (cambios de estado, inicio y fin de
  sesión, fallas, sobrecargas) y, bajo pedido, un `snapshot` con el estado
  completo para el LCD y la nube.
- **Quién lo llama:** `control.py` en cada ciclo de control, `commands.py` para
  los comandos (`start`, `stop`, `reset`, `set_mode`, `set_limit`) y los tests
  de CPython.
- **Qué pasa si falla:** no hay riesgo eléctrico directo, porque este módulo no
  toca pines. Pero el nodo dejaría de decidir bien: o no carga, o carga de más.
  Como es lógica pura, un error se detecta en los tests antes de subirlo a la
  placa.

La regla central del balance es una resta:

```text
disponible = límite_red + generación_solar − demanda_edificio
```

En modo **eco** se quita el límite de red de la fórmula y solo se usa el
excedente solar (`solar − demanda`), porque el objetivo es no importar nada.

## 2. Analogía cotidiana

`microgrid.py` es el **guardián de energía** de un edificio con techo solar.
Cada segundo mira cuánta agua entra por la tubería del sol, cuánta se está
llevando el edificio y cuánto permite la empresa de agua (la red). Con eso
decide cuánto abrir la canilla del cargador: si sobra, la abre al máximo; si el
edificio se está quedando con todo, la cierra; y si la tubería se recalienta,
corta el paso y espera a que alguien rearme la llave. El guardián no mueve
válvulas: solo escribe en una libreta lo que hay que hacer, y otros módulos
(`control.py`, `actuators.py`) ejecutan las órdenes.

## 3. Glosario

| Término | Definición | Analogía | Ejemplo del proyecto |
|---|---|---|---|
| kW | Potencia: energía por segundo | Caudal de una canilla | Cargador a 7.4 kW |
| kWh | Energía acumulada en una hora | Litros que salieron | 3.7 kW × 1 h = 3.7 kWh |
| Demanda | Lo que consume el edificio | Lo que gastan las canillas abiertas | 3.42 kW |
| Generación solar (`pv_kw`) | Lo que entregan los paneles | La lluvia que entra | 4.87 kW |
| Excedente solar | Solar menos demanda | Agua que sobra | 4.87 − 3.42 = 1.45 kW |
| Límite de red | Potencia contratada | Ancho máximo de la tubería | 9.0 kW |
| Respuesta a la demanda (DR) | Orden de la nube de bajar el consumo | El municipio pide ahorrar agua | `dr_limit_kw = 2.0` |
| Derrateo (derate) | Reducir potencia por calor | Cerrar la canilla a la mitad | 7.4 → 3.7 kW a 41.2 °C |
| Umbral | Valor frontera que dispara una acción | La raya de "no pasar" | 40.0 °C derratea, 55.0 °C falla |
| FSM | Máquina de estados finitos: estados + reglas | Un semáforo | `AVAILABLE → CONNECTED → CHARGING` |
| Estado | Situación actual del cargador | Color del semáforo | `CHARGING` |
| Transición | Cambio de un estado a otro | Pasar de amarillo a verde | Evento `state` |
| Evento | Aviso `(tipo, datos)` que otros consumen | Una nota en el pizarrón | `("state", {...})` |
| Sesión | Período entre start y stop | Una ducha completa | sesión 1, 0.617 kWh |
| Snapshot | Foto resumida del estado | Una selfie del tablero | `{"state": "CHARGING", ...}` |
| Telemetría | Mensaje periódico con las potencias | El parte del clima | topico `.../telemetry` |
| ADC | Convierte voltaje en número entero | Balanza de voltajes | 53330 cuentas → 4.88 kW |
| `clamp` | Recorta un número a un rango | Abrazadera | `clamp(-3, 0, 10) → 0` |
| `round` | Deja 2 o 3 decimales | Redondear el vuelto | 3.6972 → 3.7 |
| `dict` | Pares clave → valor | Ficha con casilleros | `{"mode": "normal"}` |
| JSON | Texto con forma de `dict` | Ficha escrita en un papel | `{"mode": "eco"}` |
| `None` | "No hay valor" | Casillero vacío | `temp_c = None` |
| CPython | El Python de la PC, sin hardware | El simulador de vuelo | corre los `pytest` |
| `dt_s` | Segundos que duró el ciclo | El tiempo cronometrado | 1.0 s |
| `config` | Módulo con los valores de fábrica | La caja de fusibles rotulada | `GRID_LIMIT_KW = 9.0` |

## 4. Diagrama de flujo

Ciclo `step(pv_kw, load_kw, temp_c, vehicle, dt_s=1.0)`:

```text
step(...)
   |
   v
[1] ¿temp_c >= 55.0 y sin falla? --sí--> trip("sobretemperatura")
   |                                        + evento "fault"
   |                                        + "session_end" si había sesión
   | no
   v
[2] ¿sesión activa y ya no hay vehículo? --sí--> request_stop("vehiculo retirado")
   |                                              + evento "session_end"
   | no
   v
[3] power_budget(pv, load, temp, s)
   |      eco:     kw = pv − load
   |      normal:  kw = 9.0 + pv − load
   |      luego: min(kw, 7.4); si hay DR: min(kw, dr); si temp >= 40: máx 3.7
   |      y por último: max(0.0, kw), redondeado a 2 decimales
   v
[4] Elegir estado
   |      falla activa ...................... FAULT   (charge 0.0)
   |      sin vehículo ...................... AVAILABLE (charge 0.0)
   |      sin sesión ........................ CONNECTED (charge 0.0)
   |      budget >= 1.4 kW .................. CHARGING (charge = budget)
   |      budget <  1.4 kW .................. PAUSED  (charge 0.0)
   v
[5] Si la sesión está activa:
   |      session_s += int(dt_s)
   |      kWh = charge_kw × dt_s / 3600  → se suma a sesión y total
   v
[6] grid_kw = load + charge − pv
   |      ¿supera 9.0?  flanco de subida → evento "grid_overload"
   |      ¿ya no supera? flanco de bajada → evento "grid_normal"
   v
[7] ¿estado nuevo != estado anterior? --sí--> evento "state" y actualizar
   |
   v
devuelve la lista de eventos (puede venir vacía)
```

La FSM, vista como semáforo:

```text
                 auto detectado            start
   AVAILABLE ───────────────────> CONNECTED ─────────> CHARGING
        ^                             ^                 │   ^
        │                             │                 │   │ budget >= 1.4
        │ auto retirado               │ stop            │   │
        │                             │                 v   │
        └─────────────────────────────┴─────────────── PAUSED
                                                          │
   cualquier estado ── estop / 55 °C ──> FAULT ── reset_fault ──> AVAILABLE
```

## 5. Constantes

| Constante | Valor | Unidad | Rango y por qué | Qué pasa si se cambia |
|---|---|---|---|---|
| `AVAILABLE` | `"AVAILABLE"` | texto | Sin unidad; es el estado de reposo | Si se renombra, `STATE_CODES` pierde la clave y `snapshot()` lanza `KeyError` |
| `CONNECTED` | `"CONNECTED"` | texto | Vehículo presente sin sesión | La nube y el LCD muestran un estado desconocido |
| `CHARGING` | `"CHARGING"` | texto | Sesión entregando potencia | Es el único estado con `charge_kw > 0`; el LCD no diría "cargando" |
| `PAUSED` | `"PAUSED"` | texto | Sesión sin llegar a 1.4 kW | Se perdería la distinción entre "en espera" y "cargando" |
| `FAULT` | `"FAULT"` | texto | Falla que exige reset | El nodo podría reintentar cerrar el relé sobre un conector caliente |
| `STATE_CODES` | `{AVAILABLE:0, CONNECTED:1, CHARGING:2, PAUSED:3, FAULT:4}` | entero | 0..4, fijo | Cambiar el orden reinterpreta el CSV y el historial ya guardado |
| `MODES` | `("eco", "normal", "fast")` | texto | Lista blanca de modos | Si se agrega uno, `power_budget` lo trataría como "normal" salvo que se programe |

Detalle de `STATE_CODES`: la nube y el CSV guardan un entero, no texto. Este
diccionario traduce estado → número y es la única fuente de esa conversión.
No hay constantes hexadecimales en este módulo.

## 6. Clases y funciones

### Tabla resumen

| Nombre | Para qué | Devuelve | Quién la usa |
|---|---|---|---|
| `clamp()` | Recortar un número a un rango | Número recortado | `adc_a_kw` |
| `adc_a_kw()` | Convertir ADC 0..65535 a kW | Flotante en kW | `sensors.py` |
| `Settings` | Guardar los ajustes en caliente | — | `control.py`, `commands.py` |
| `Settings.__init__()` | Copiar los valores de `config` | — | `ChargePoint`, `from_dict` |
| `Settings.as_dict()` | Ajustes completos para la nube | `dict` de 6 claves | `commands.py` |
| `Settings.persist_dict()` | Ajustes que se guardan en flash | `dict` de 3 claves | `app.py` |
| `Settings.from_dict()` | Restaurar ajustes validando | `Settings` | `app.py` |
| `power_budget()` | Calcular kW disponibles y el motivo | `(kw, motivo)` | `ChargePoint.step` |
| `ChargePoint` | FSM del punto de carga | — | `control.py` |
| `ChargePoint.__init__()` | Crear el punto en reposo | — | `control.py`, tests |
| `ChargePoint.request_start()` | Iniciar sesión | `(ok, msg)` | `inputs.py`, `commands.py` |
| `ChargePoint.request_stop()` | Cerrar sesión | `(ok, resumen)` | `toggle_session`, `trip` |
| `ChargePoint.toggle_session()` | Alternar con un botón | `(ok, ...)` | `inputs.py` |
| `ChargePoint.trip()` | Parada de emergencia | Resumen o `None` | `inputs.py`, `step` |
| `ChargePoint.reset_fault()` | Rearmar la falla | `(ok, msg)` | `commands.py` |
| `ChargePoint.session_summary()` | Resumen con costo | `dict` | `request_stop` |
| `ChargePoint.step()` | Un ciclo completo de la FSM | Lista de eventos | `control.py` |
| `ChargePoint.snapshot()` | Foto del estado | `dict` de 12 claves | LCD, MQTT, CSV |

### `clamp(valor, minimo, maximo)`

- **Para qué existe:** asegurar que un número quede dentro de un rango, sin
  importar lo que mande el sensor. Es la "abrazadera" de los datos.
- **Entradas:** `valor` (número, cualquier unidad), `minimo` y `maximo` (misma
  unidad, `minimo <= maximo`). Ejemplo: `(12000, 0, 65535)`.
- **Salidas:** número dentro del rango, del mismo tipo. `clamp(-3, 0, 10)` → `0`.
- **Efectos:** ninguno; es una función pura.
- **Errores:** no lanza. Si los límites vienen invertidos, devuelve uno de ellos
  sin avisar.
- **Quién la usa:** `adc_a_kw` y los tests.
- **Llamada real:** `clamp(raw, 0, config.ADC_MAX)`.

### `adc_a_kw(raw, maximo_kw)`

- **Para qué existe:** traducir una cuenta del ADC (0..65535) a kW. Es una
  regla de tres: 65535 cuentas equivalen al 100 % de la escala.
- **Entradas:** `raw` (entero 0..65535), `maximo_kw` (flotante, kW de fondo de
  escala). Ejemplo: `(53330, 6.0)`.
- **Salidas:** flotante en kW con 2 decimales. Ejemplo: `4.88`.
- **Efectos:** ninguno; no toca el ADC, solo convierte.
- **Errores:** `TypeError` si `raw` o `maximo_kw` son `None`.
- **Fórmula:** `round(clamp(raw, 0, 65535) / 65535 × maximo_kw, 2)`.
- **Quién la usa:** `sensors.py` para el LDR (6.0 kW) y el potenciómetro
  (10.0 kW).
- **Llamada real:** `adc_a_kw(53330, config.PV_MAX_KW)` → `4.88`.

### `Settings`

- **Para qué existe:** reunir en un objeto los límites ajustables, para que un
  comando los cambie sin reiniciar y para guardarlos en flash.
- **Entradas:** el módulo `config` (o algo con los mismos atributos).
- **Salidas:** un objeto con 9 atributos (`mode`, `grid_limit_kw`,
  `charger_max_kw`, `charger_min_kw`, `temp_derate_c`, `temp_fault_c`,
  `vehicle_dist_cm`, `tariff`, `dr_limit_kw`).
- **Efectos:** solo RAM.
- **Errores:** `AttributeError` si a `cfg` le falta algún nombre.
- **Quién la usa:** `ChargePoint` y `commands.py`.

#### `Settings.__init__(cfg)`

Copia los valores de fábrica: `mode="normal"`, `grid_limit_kw=9.0`,
`charger_max_kw=7.4`, `charger_min_kw=1.4`, `temp_derate_c=40.0`,
`temp_fault_c=55.0`, `vehicle_dist_cm=60.0`, `tariff=0.18` y
`dr_limit_kw=None`. Ejemplo: `Settings(config).grid_limit_kw` → `9.0`.

#### `Settings.as_dict()`

Devuelve los 6 ajustes que interesan a la nube: `mode`, `grid_limit_kw`,
`charger_max_kw`, `dr_limit_kw`, `temp_derate_c` y `temp_fault_c`. No escribe
nada. Ejemplo de respuesta al comando `settings`:

```text
{"mode": "normal", "grid_limit_kw": 9.0, "charger_max_kw": 7.4,
 "dr_limit_kw": null, "temp_derate_c": 40.0, "temp_fault_c": 55.0}
```

#### `Settings.persist_dict()`

Devuelve solo lo que el usuario puede cambiar por comando: `mode`,
`grid_limit_kw` y `dr_limit_kw`. Es lo que `app.py` guarda en
`/data/estado.json`; los demás límites vienen de `config.py` y no se tocan.

#### `Settings.from_dict(cfg, datos)`

- **Para qué existe:** restaurar los ajustes guardados sin permitir valores que
  rompan la microrred.
- **Entradas:** `cfg` y `datos` (lo que devolvió leer el JSON, o cualquier cosa
  si el archivo estaba truncado).
- **Salidas:** un `Settings` válido, nunca `None`.
- **Efectos:** ninguno; el objeto no se guarda solo.
- **Validaciones:** si `datos` no es un `dict`, se devuelven los valores de
  fábrica. El modo se pasa a minúsculas y debe estar en `MODES`. El límite de
  red debe ser un número entre 1.0 y 50.0 kW. El `dr_limit_kw` acepta `None`
  (sin límite) o un número entre 0.0 y 50.0 kW. Todo lo inválido se ignora en
  silencio.
- **Errores:** no lanza nunca; un JSON raro no impide arrancar.
- **Quién la usa:** `app.py` al cargar `estado.json`.
- **Llamada real:** `Settings.from_dict(config, {"mode": "ECO", "grid_limit_kw": 120})`
  → modo `"eco"` y límite `9.0` (120 se descarta).

### `power_budget(pv_kw, load_kw, temp_c, s)`

- **Para qué existe:** aplicar la fórmula del balance y todos los topes en el
  orden correcto, y decir **por qué** quedó ese número.
- **Entradas:** `pv_kw` (0.0..6.0), `load_kw` (0.0..10.0), `temp_c` (float o
  `None`, °C) y `s` (`Settings`).
- **Salidas:** `(kw, motivo)` con `kw >= 0.0` y `motivo` uno de `"solar"`,
  `"grid"`, `"max"`, `"dr"`, `"temp"`.
- **Efectos:** ninguno; es pura.
- **Errores:** `TypeError` si `pv_kw` o `load_kw` son `None`.
- **Quién la usa:** `ChargePoint.step` y `control.py` para el LCD.
- **Llamada real:** `power_budget(4.87, 3.42, 41.2, s)` → `(3.7, "temp")`.

#### Orden de los topes

1. **Modo:** `eco` usa `pv − load`; `normal` y `fast` usan
   `9.0 + pv − load`.
2. **Cargador:** `min(disponible, 7.4)`; si el cargador fue el que limitó, el
   motivo pasa a `"max"`.
3. **Respuesta a la demanda:** si `dr_limit_kw` existe y el modo no es `fast`,
   se recorta al tope y el motivo pasa a `"dr"`.
4. **Temperatura:** si `temp_c >= 40.0` y se estaba por encima de 3.7 kW, se
   baja a `7.4 / 2 = 3.7` y el motivo pasa a `"temp"`.
5. **Piso:** `max(0.0, kw)` y redondeo a 2 decimales.

El motivo que sobrevive es el **último** que recortó, por eso se muestra
`"temp"` en el ejemplo: es el que realmente fijó la potencia final.

### `ChargePoint`

- **Para qué existe:** mantener la FSM y la energía de la sesión. No conoce
  relé, servo ni LCD: solo devuelve eventos que otros aplican.
- **Estado interno:** `state`, `session_active`, `session_id`, `session_kwh`,
  `session_s`, `total_kwh`, `charge_kw`, `limit_reason`, `fault_reason`,
  `grid_kw`, `overload` y `_last` (reservado).
- **Quién la usa:** `control.py` (una instancia por nodo), `commands.py` y los
  tests.

#### `ChargePoint.__init__(settings)`

Crea el punto en `AVAILABLE`, sin sesión, con todos los contadores en cero y
`fault_reason=""`. No abre ni cierra nada. Ejemplo:
`ChargePoint(Settings(config)).state` → `"AVAILABLE"`.

#### `ChargePoint.request_start()`

- **Entradas:** ninguna.
- **Salidas:** `(True, "sesion 1 iniciada")` o `(False, motivo)`.
- **Rechaza:** si hay falla (`"en falla: ..."`), si no hay vehículo
  (`"no hay vehiculo en la plaza"`) o si ya hay sesión
  (`"la sesion ya esta activa"`).
- **Efectos:** `session_active=True`, `session_id += 1`, energía y duración a
  cero. El relé se cierra en el siguiente `step`.
- **Quién la usa:** `inputs.py` y `commands.py`.

#### `ChargePoint.request_stop(motivo="usuario")`

- **Entradas:** `motivo` (texto: `"usuario"`, `"boton"`, `"vehiculo retirado"`,
  `"sobretemperatura"`...).
- **Salidas:** `(True, resumen)` o `(False, "no hay sesion activa")`.
- **Efectos:** `session_active=False`; el resumen incluye `motivo`.
- **Quién la usa:** `toggle_session`, `trip` y `step`.

#### `ChargePoint.toggle_session()`

Si hay sesión, llama a `request_stop("boton")`; si no, a `request_start()`.
Devuelve lo mismo que la operación elegida. Lo usa el pulsador verde de
`inputs.py`.

#### `ChargePoint.trip(motivo)`

Cierra la sesión si estaba activa, guarda `fault_reason`, pone
`charge_kw=0.0` y devuelve el resumen (o `None`). Lo usan el pulsador de
emergencia, el comando `stop` y el propio `step` al llegar a 55 °C.

#### `ChargePoint.reset_fault(temp_c=None)`

Rechaza el rearme si no hay falla (`"no hay falla"`) o si la temperatura sigue
en o por encima de 55.0 °C (`"temperatura aun alta (57.0 C)"`). Si todo está
bien, borra `fault_reason` y devuelve `(True, "falla restablecida")`.

#### `ChargePoint.session_summary()`

Devuelve `session`, `kwh` (3 decimales), `duration_s` y `cost` (USD, 3
decimales). Ejemplo: `{"session": 1, "kwh": 0.617, "duration_s": 600,
"cost": 0.111}`. El costo es `kWh × 0.18` y usa la tarifa vigente al momento
de cerrar.

#### `ChargePoint.step(pv_kw, load_kw, temp_c, vehicle, dt_s=1.0)`

- **Entradas:** las tres lecturas, `vehicle` (bool) y `dt_s` (segundos).
- **Salidas:** lista de `(tipo, datos)`. Tipos posibles: `"fault"`,
  `"session_end"`, `"grid_overload"`, `"grid_normal"`, `"state"`.
- **Efectos:** actualiza el estado, la potencia, la energía y la bandera de
  sobrecarga. No toca hardware.
- **Errores:** no lanza con números; propaga `TypeError` si `pv_kw` o
  `load_kw` son `None`.
- **Quién la usa:** `control.py` y los tests.
- **Llamada real:** `step(4.87, 3.42, 41.2, True, 1.0)`.

Orden interno: seguridad (55 °C) → vehículo retirado → presupuesto → estado →
energía → red y sobrecarga → evento de cambio de estado.

#### `ChargePoint.snapshot()`

Devuelve 12 claves: `state`, `state_code`, `charge_kw`, `grid_kw`,
`limit_reason`, `fault`, `session`, `session_kwh`, `session_s`, `total_kwh`,
`mode` y `overload`. Si no hay sesión activa, `session` vale `0`. Es lo que el
LCD muestra y lo que `app.py` publica por telemetría.

## 7. Hardware y protocolos

Este módulo **no toca hardware**: no importa `machine`, no abre relés ni mueve
servos. Esa es una decisión de diseño para poder probarlo en CPython.

Lo que sí define es el **contrato de eventos** con el resto del firmware:

| Evento | Cuándo se emite | Datos | Quién reacciona |
|---|---|---|---|
| `state` | Cambia el estado de la FSM | `from`, `to`, `charge_kw` | `control.py` → relé, LED, LCD, buzzer |
| `session_end` | Se cierra una sesión | `session`, `kwh`, `duration_s`, `cost`, `motivo` | `app.py` → MQTT `events` |
| `fault` | Se dispara una falla | `reason`, `temp_c` | `control.py` → relé abierto, LED rojo |
| `grid_overload` | La red pasa de 9.0 kW | `grid_kw`, `limit_kw` | `app.py` → aviso a la nube |
| `grid_normal` | La red vuelve por debajo de 9.0 kW | `grid_kw` | `app.py` → aviso a la nube |

Convenciones que el módulo respeta:

- **Potencia:** todo en kW, redondeado a 2 decimales; `grid_kw` positivo =
  importa de la red, negativo = exporta.
- **Energía:** kWh con 3 decimales; `dt_s` en segundos y la integración usa
  `/ 3600.0`.
- **Estados:** texto de `MODES`/constantes; el entero estable sale de
  `STATE_CODES` para el CSV y la nube.
- **Ajustes:** `dr_limit_kw = None` significa "sin orden de la nube"; `0.0`
  significaría "no cargar" y no es lo mismo.

No hay pines, ni I2C, ni MQTT, ni bytes en este archivo.

## 8. Errores y casos límite

| Caso | Qué ocurre | Cómo se recupera |
|---|---|---|
| `temp_c` es `None` (DHT22 desconectado) | No se derratea ni se dispara FAULT por temperatura | Se sigue cargando; el LCD muestra `T=None` |
| `pv_kw` o `load_kw` son `None` | `step` propaga `TypeError` | `control.py` normaliza las lecturas antes de llamar |
| Lectura ADC fuera de rango | `clamp` la recorta a 0..65535 | Valor de potencia válido, sin excepción |
| `estado.json` corrupto o truncado | `from_dict` ignora lo inválido y usa los valores de fábrica | El nodo arranca con modo `normal` y 9.0 kW |
| `mode` desconocido en el JSON | No está en `MODES`, se descarta | Queda el modo por defecto |
| `grid_limit_kw` fuera de 1..50 | Se descarta el valor | Queda 9.0 kW |
| `dr_limit_kw` con texto o lista | Se captura y se ignora | Queda `None` (sin límite) |
| Presupuesto negativo | `max(0.0, kw)` lo deja en 0 | Estado `PAUSED` o `CONNECTED` |
| Presupuesto entre 0 y 1.4 kW | No alcanza el mínimo IEC 61851 | `PAUSED`, sin cerrar el relé |
| Vehículo retirado con sesión activa | `step` cierra la sesión solo | Evento `session_end` con motivo |
| Temperatura llega a 55.0 °C | `trip("sobretemperatura")` | `FAULT`; exige `reset_fault` |
| Reset con temperatura alta | Se rechaza con el valor actual | Esperar a que baje de 55.0 °C |
| Red por encima de 9.0 kW | Se emite `grid_overload` una sola vez | `grid_normal` cuando baja |
| Doble `start` (botón repetido) | Se rechaza con "la sesion ya esta activa" | Ninguna acción; sigue la sesión 1 |
| Fallo de `snapshot` por estado inventado | `KeyError` en `STATE_CODES` | Solo posible si se asigna un estado a mano |

## 9. Ejemplo narrado

Son las 12:40 de un día con sol fuerte. El edificio consume `load_kw = 3.42 kW`
y los paneles entregan `pv_kw = 4.87 kW`. El límite contratado es
`grid_limit_kw = 9.0 kW`, el cargador es de `7.4 kW` y el auto ya está
enchufado (`vehicle = True`), pero la sesión todavía no empezó.

1. **Primer `step`:** `power_budget(4.87, 3.42, None, s)` con modo `normal`
   calcula `9.0 + 4.87 − 3.42 = 10.45 kW`. El tope del cargador lo baja a
   `7.4 kW` y el motivo pasa a `"max"`. Presupuesto: **7.4 kW**.
2. Como no hay sesión, el estado es `CONNECTED` y `charge_kw = 0.0`. El evento
   `state` avisa `CONNECTED`. `grid_kw = 3.42 + 0.0 − 4.87 = −1.45 kW`: el
   edificio exporta 1.45 kW de excedente solar.
3. El usuario pulsa start. `request_start()` devuelve `(True, "sesion 1
   iniciada")`. En el `step` siguiente el presupuesto sigue en 7.4 kW, que
   supera el mínimo de 1.4 kW, así que el estado pasa a `CHARGING` con
   `charge_kw = 7.4`.
4. Ahora `grid_kw = 3.42 + 7.4 − 4.87 = 5.95 kW`: se importan 5.95 kW de la
   red, por debajo de los 9.0 contratados. No hay sobrecarga.
5. A las 12:47 el DHT22 marca `temp_c = 41.2 °C`. Como 41.2 ≥ 40.0 y el
   presupuesto (7.4 kW) supera la mitad del cargador (3.7 kW), `power_budget`
   aplica el **derrateo**: `kw = 3.7` y `motivo = "temp"`. El evento `state`
   no cambia de nombre (sigue `CHARGING`), pero `charge_kw` baja de 7.4 a 3.7.
6. La red ahora ve `grid_kw = 3.42 + 3.7 − 4.87 = 2.25 kW`. Sigue sin
   sobrecarga y el `limit_reason` es `"temp"`, que es lo que muestra el LCD.
7. La sesión lleva 600 s a 3.7 kW: `kWh = 3.7 × 600 / 3600 = 0.6167`. El
   resumen devuelve `kwh = 0.617`, `duration_s = 600` y
   `cost = 0.617 × 0.18 = 0.111 USD`.
8. A las 13:05 el conector se calienta a `56.0 °C`. El `step` detecta
   `56.0 >= 55.0`, llama a `trip("sobretemperatura")` y emite dos eventos:
   `fault` y `session_end`. El estado pasa a `FAULT` y `charge_kw = 0.0`; el
   relé se abre en `control.py`.
9. El operador revisa, espera y llama a `reset_fault(48.0)`: como 48.0 < 55.0,
   devuelve `(True, "falla restablecida")`. El siguiente `step`, con el auto
   todavía enchufado y sin sesión, deja el estado en `CONNECTED` y emite el
   evento `state`. Todo listo para una sesión 2.

Un caso de sobrecarga distinto: si el edificio solo ya consume 9.8 kW y el sol
aporta 0.6 kW en modo eco, el presupuesto es `0.6 − 9.8 = −9.2` → 0.0, el
estado queda `PAUSED` y `grid_kw = 9.8 + 0.0 − 0.6 = 9.2 kW`, que supera los
9.0. Se emite `grid_overload` una vez, aunque el auto no esté cargando: el
aviso es sobre la red, no sobre el cargador.

## 10. Preguntas frecuentes

**¿Por qué este módulo no importa `machine`?**
 Porque así se puede probar entero en la PC con `pytest`, sin placa ni Wokwi.
 Toda la parte eléctrica (relé, servo, LCD) vive en otros módulos.

**¿Por qué el modo eco ignora el límite de red?**
 Porque su objetivo es consumir solo el excedente solar. Si se sumara la red,
 el auto estaría cargando con energía comprada, que es justo lo que el modo eco
 evita.

**¿Por qué PAUSED empieza en 1.4 kW y no en 0?**
 Porque el estándar IEC 61851 exige un mínimo de 6 A (1.4 kW a 230 V). Por
 debajo de eso el vehículo no acepta la carga; es mejor abrir el relé y esperar.

**¿Por qué el derrateo baja a la mitad y no a otro valor?**
 Es un compromiso simple y seguro: con 41.2 °C se entrega 3.7 kW en lugar de
 7.4 kW, lo que reduce el calor sin cortar la carga. El valor está en
 `TEMP_DERATE_C` y podría ajustarse, pero la política de "mitad" es fija.

**¿Por qué una falla requiere `reset_fault` y no se limpia sola?**
 Porque un corte por emergencia o sobretemperatura debe revisarse. Si el nodo
 reintentara solo, podría cerrar el relé sobre un conector caliente o un
 vehículo con problemas.

**¿Por qué `temp_c = None` no dispara nada?**
 Porque el DHT22 es un sensor que a veces no responde. Tratar `None` como 0 °C o
 como 100 °C sería peor: el nodo seguiría cargando y el operador vería `T=None`.

**¿Por qué `dr_limit_kw` no aplica en modo fast?**
 Porque `fast` existe justamente para cargar rápido cuando el usuario lo pide;
 respetar la orden de la nube lo haría más lento. El modo normal sí la respeta.

**¿Por qué la sesión se publica como 0 cuando está inactiva?**
 Para que la nube distinga "no hay sesión" de "sesión 1". Si se publicara el
 último `session_id`, un reinicio con sesión cerrada parecería una sesión viva.
