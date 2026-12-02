# Módulo `sensors.py` — los cinco sentidos del punto de carga

> Documento para leer **sin saber programar**. Cada término nuevo se define aquí
> y se ilustra con un valor real del proyecto.
> Archivo comentado: [`firmware/sensors.py`](../../firmware/sensors.py)
> Guía de cableado: [`docs/circuito.md`](../circuito.md) ·
> Consumidor de las medidas: [`control.py`](control.md)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes y parámetros](#5-constantes-y-parámetros)
6. [Clases y funciones](#6-clases-y-funciones)
7. [Hardware y protocolos](#7-hardware-y-protocolos)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

La FSM de `microgrid.py` razona con **kilovatios, grados y centímetros**. El
mundo real, en cambio, entrega **voltajes, pulsos y protocolos**. `sensors.py` es
el traductor entre los dos.

Cada clase resuelve una medida:

| Clase | Mide | Entrega |
|---|---|---|
| `SolarSensor` | luz solar (LDR en GP26) | kW solares, 0.00..6.00 |
| `LoadSensor` | demanda del edificio (perilla en GP27) | kW de demanda, 0.00..10.00 |
| `ClimateSensor` | temperatura y humedad (DHT22 en GP28) | °C y %, o `None` |
| `VehicleSensor` | distancia al auto (HC-SR04 en GP17/GP16) | cm y "hay/no hay" |

- **Qué recibe:** números de pin y topes de escala en el constructor.
- **Qué devuelve:** una medida por llamada; `None` cuando el sensor no responde.
- **Quién lo llama:** `app.py` crea los cuatro objetos una vez; `control.py` los
  lee una vez por segundo dentro de `_read_sensors()`.
- **Qué pasa si falla:** **nada se cae**. Cada sensor falla de forma aislada y
  devuelve `None`; la FSM trata ese `None` como "sin dato" y el resto del nodo
  sigue funcionando. Es la diferencia entre un termómetro roto y una casa a
  oscuras.

## 2. Analogía cotidiana

`sensors.py` es el **equipo de medición de una casa**: un fotómetro en el techo
que mira cuánta luz hay, una perilla que simula cuánto consume el edificio, un
termómetro pegado al cargador y un sensor de estacionamiento que mide a qué
distancia está el auto. Cada instrumento se lee por separado y anota su número en
la misma planilla: si el termómetro se rompe, los otros tres siguen midiendo y la
casa sigue andando.

## 3. Glosario

| Término | Definición | Analogía | Ejemplo del proyecto |
|---|---|---|---|
| ADC | Convierte un voltaje (0..3.3 V) en un entero | Balanza que pesa voltajes | GP26, GP27 |
| Resolución | Cuánto voltaje vale una unidad de ADC | Graduación de la balanza | 3.3 V / 65536 = 50 µV |
| Voltaje (V) | "Fuerza" eléctrica | Presión del agua | 3.3 V máximo en un pin |
| LDR | Resistencia que baja con la luz | Persiana que se abre sola | ~1 kΩ al sol, ~100 kΩ a oscuras |
| Divisor de tensión | Dos resistencias que reparten el voltaje | Dos personas repartiéndose una torta | AO del módulo LDR |
| Potenciómetro | Resistencia variable con perilla | Volumen de una radio | simula 0..10 kW |
| DHT22 | Sensor digital de temperatura y humedad | Termómetro que hay que dejar respirar | 28.5 °C, 61.0 % |
| Single-wire | Protocolo de un solo cable de datos | Una sola cuerda para dos | línea de datos en GP28 |
| Pull-up | Resistencia que deja el cable en 3.3 V en reposo | Puerta con resorte que queda cerrada | 4.7 kΩ en el DHT22 |
| Caché | Guardar la última medida y reusarla | No volver a mirar el reloj cada segundo | DHT22 cada 2 s |
| `ticks_ms` | Reloj en milisegundos desde el arranque | Cronómetro de la cocina | `ticks_ms() = 37250` |
| `ticks_diff` | Resta segura entre dos `ticks_ms` | Restar horas sin liarse con la medianoche | 2000 ms transcurridos |
| Desborde | El contador vuelve a 0 | Cuentakilómetros que da la vuelta | ~12 días en la Pico |
| HC-SR04 | Sensor de distancia por ultrasonido | Murciélago que mide el eco | 34.2 cm |
| `time_pulse_us` | Cronometra cuánto dura un pulso en un pin | Cronómetro que arranca al subir la señal | 1984 µs |
| Timeout | Se acabó el tiempo de espera | Esperar el colectivo y rendirse | 30000 µs |
| `None` | "No hay valor" | Casillero vacío | `dist_cm = None` |
| kW | Potencia: 1 kW = 1000 W | Caudal de agua | 6.0 kW de sol |
| °C | Grados Celsius | — | 28.5 °C |
| cm | Centímetros | — | 34.2 cm |
| µs | Microsegundo (1 µs = 0.000001 s) | Parpadeo partido en un millón | 58 µs por cm |

## 4. Diagrama de flujo

```text
control._read_sensors()   (una vez por segundo)
        |
        +--> SolarSensor.read_kw()
        |       |
        |       +--> raw = adc.read_u16()  ........ 0..65535
        |       +--> 65535 - raw             ........ invierte (mas luz = mas kW)
        |       +--> adc_a_kw(...) x 6.0     ........ ej. 59577 -> 5.45 kW
        |       +--> return (5.45, 5958)
        |
        +--> LoadSensor.read_kw()
        |       |
        |       +--> raw = adc.read_u16()  ........ 0..65535
        |       +--> adc_a_kw(raw) x 10.0   ........ ej. 39321 -> 6.0 kW
        |       +--> return (6.0, 39321)
        |
        +--> ClimateSensor.read()
        |       |
        |       +--> ahora = ticks_ms()
        |       +--> ¿_last es None o pasaron >= 2000 ms?
        |       |        |
        |       |        +-- no --> devuelve la cache (_t, _h) y listo
        |       |        |
        |       |        +-- si --> _last = ahora
        |       |                  try:
        |       |                    measure(); temperature(); humidity()
        |       |                    _t = round(28.46, 1) = 28.5
        |       |                    _h = round(60.97, 1) = 61.0
        |       |                  except OSError:
        |       |                    errors += 1   (cache intacta)
        |       +--> return (28.5, 61.0)
        |
        +--> VehicleSensor.distance_cm()
        |       |
        |       +--> TRIG = 0 ; espera 2 us
        |       +--> TRIG = 1 ; espera 10 us ; TRIG = 0
        |       +--> dur = time_pulse_us(ECHO, 1, 30000)
        |       +--> ¿dur < 0?
        |       |        +-- si --> return None   (sin eco)
        |       |        +-- no --> last_cm = round(1984 / 58.0, 1) = 34.2
        |       +--> return 34.2
        |
        +--> present(34.2) --> 34.2 < 60.0 --> True (hay vehiculo)
        |
        v
r = {"pv_kw": 5.45, "load_kw": 6.0, "temp_c": 28.5,
     "hum_pct": 61.0, "dist_cm": 34.2, "vehicle": True,
     "ldr_raw": 5958, "pot_raw": 39321}
```

## 5. Constantes y parámetros

`sensors.py` **no declara constantes propias**: todos los números vienen de
`config.py` o son parámetros del constructor.

### Constantes de `config.py` que usa

| Constante | Valor | Unidad | Por qué ese valor | Si se cambia |
|---|---|---|---|---|
| `ADC_MAX` | `65535` = `0xFFFF` | cuentas | fondo de escala del ADC de 16 bits de MicroPython | todas las conversiones a kW quedan mal |
| `MS_PER_S` | `1000` | ms | milisegundos que tiene un segundo | el intervalo del DHT22 se calcula mal |
| `SONAR_SETTLE_US` | `2` | µs | TRIG en bajo para que el sensor se calme | un pulso fantasma al encender |
| `SONAR_TRIG_US` | `10` | µs | mínimo que pide el datasheet del HC-SR04 | menos de 10 µs: la medición no arranca |
| `SONAR_TIMEOUT_US` | `30000` | µs | 30 ms ≈ 5 m de alcance | menos: autos lejanos dan `None`; más: la ronda se bloquea |
| `SONAR_CM_DIVISOR` | `58.0` | µs/cm | 1 cm tarda 2 / 0.0343 cm/µs = 58.3 µs | los centímetros salen corridos en proporción |

### Parámetros de los constructores

| Parámetro | Clase | Unidad / rango | Ejemplo | Qué pasa si se cambia |
|---|---|---|---|---|
| `pin` | `SolarSensor` | pin ADC, GP26 | `26` | si no es ADC, falla al construir |
| `pv_max_kw` | `SolarSensor` | kW, 0.5..50 | `6.0` | cambia la escala: 65535 cuentas = ese valor |
| `pin` | `LoadSensor` | pin ADC, GP27 | `27` | idem |
| `load_max_kw` | `LoadSensor` | kW, 1..100 | `10.0` | la perilla al tope valdrá otro kW |
| `pin` | `ClimateSensor` | pin digital, GP28 | `28` | hay que mover el cable |
| `min_interval_s` | `ClimateSensor` | s, 2..60 | `2` | menos de 2 s: el DHT22 devuelve error |
| `trig` | `VehicleSensor` | pin de salida, GP17 | `17` | el sensor no dispara |
| `echo` | `VehicleSensor` | pin de entrada, GP16 | `16` | no se lee el eco |
| `umbral_cm` | `VehicleSensor` | cm, 10..200 | `60.0` | más bajo: un auto chico no se detecta; más alto: detecta el de la vereda |

## 6. Clases y funciones

### Tabla resumen

| Función | Para qué | Devuelve | Quién la usa |
|---|---|---|---|
| `SolarSensor.__init__` | Crear el ADC del LDR | — | `app.py` |
| `SolarSensor.read_kw` | Leer luz y convertir a kW | `(kW, raw)` | `control._read_sensors` |
| `LoadSensor.__init__` | Crear el ADC del potenciómetro | — | `app.py` |
| `LoadSensor.read_kw` | Leer la perilla y convertir a kW | `(kW, raw)` | `control._read_sensors` |
| `ClimateSensor.__init__` | Crear el DHT22 y la caché | — | `app.py` |
| `ClimateSensor.read` | Temperatura y humedad con caché de 2 s | `(temp_c, hum_pct)` | `control._read_sensors` |
| `VehicleSensor.__init__` | Configurar TRIG y ECHO | — | `app.py` |
| `VehicleSensor.distance_cm` | Disparar y medir el eco | `cm` o `None` | `control._read_sensors` |
| `VehicleSensor.present` | Decidir si hay vehículo | `True`/`False` | `control._read_sensors` |

### `SolarSensor.__init__`

- **Para qué existe:** dejar el pin GP26 en modo analógico y guardar el techo de
  potencia.
- **Entradas:** `pin` = `26`, `pv_max_kw` = `6.0` kW.
- **Salidas:** ninguna.
- **Efectos:** `ADC(Pin(26))`; el pin queda como entrada analógica, sin pull-up.
- **Errores:** `ValueError` si el pin no admite ADC.
- **Quién lo usa:** `App.__init__`.
- **Llamada real:** `SolarSensor(cfg.PIN_LDR, cfg.PV_MAX_KW)`.

### `SolarSensor.read_kw`

- **Para qué existe:** convertir la luz en kW **invirtiendo** la escala del
  módulo de Wokwi.
- **Entradas:** ninguna.
- **Salidas:** `(kW, raw)`: kW con 2 decimales entre 0.00 y 6.00; `raw` crudo.
- **Efectos:** una conversión ADC de GP26.
- **Errores:** no lanza.
- **Quién lo usa:** `control._read_sensors`.
- **Llamada real:** `pv_kw, pv_raw = app.solar.read_kw()`.
- **La inversión, con números:**

  ```text
  oscuridad : raw = 59578 -> 65535 - 59578 = 5957  -> 0.55 kW
  sol pleno : raw =  5958 -> 65535 -  5958 = 59577 -> 5.45 kW
  ```

### `LoadSensor.__init__`

- **Para qué existe:** dejar GP27 en modo analógico y guardar el techo de demanda.
- **Entradas:** `pin` = `27`, `load_max_kw` = `10.0` kW.
- **Salidas:** ninguna. **Efectos:** crea el ADC. **Errores:** `ValueError`.
- **Quién lo usa:** `App.__init__`.
- **Llamada real:** `LoadSensor(cfg.PIN_POT, cfg.LOAD_MAX_KW)`.

### `LoadSensor.read_kw`

- **Para qué existe:** leer la perilla que simula el medidor del edificio.
- **Entradas:** ninguna.
- **Salidas:** `(kW, raw)`; kW entre 0.00 y 10.00.
- **Efectos:** una conversión ADC de GP27. **Errores:** no lanza.
- **Quién lo usa:** `control._read_sensors`.
- **Llamada real:** `load_kw, load_raw = app.load.read_kw()`.
- **Escala directa:** `raw = 39321` → `39321 / 65535 × 10.0 = 6.00 kW`.

### `ClimateSensor.__init__`

- **Para qué existe:** crear el DHT22 y preparar la caché y los contadores.
- **Entradas:** `pin` = `28`, `min_interval_s` = `2`.
- **Salidas:** ninguna.
- **Efectos:** importa `dht` en ese momento (import perezoso, para no gastar RAM
  si nunca se usa), crea `dht.DHT22(Pin(28))`, deja `_t = _h = _last = None`,
  `errors = 0` y `min_ms = 2 × 1000 = 2000`.
- **Errores:** `ImportError` si el firmware no trae el módulo `dht`; el
  constructor no mide, así que no hay `OSError`.
- **Quién lo usa:** `App.__init__`.
- **Llamada real:** `ClimateSensor(cfg.PIN_DHT, cfg.DHT_MIN_S)`.

### `ClimateSensor.read`

- **Para qué existe:** dar temperatura y humedad **sin** violar el tiempo mínimo
  de 2 s que exige el DHT22.
- **Entradas:** ninguna.
- **Salidas:** `(temp_c, hum_pct)` con un decimal; `(None, None)` mientras no
  haya una lectura buena.
- **Efectos:** como mucho cada 2 s mide el sensor (bloquea ~2 ms) y actualiza la
  caché; si falla, solo suma `errors`.
- **Errores:** captura `OSError` (sensor ausente, cable largo, checksum mal) y no
  lo propaga.
- **Quién lo usa:** `control._read_sensors`.
- **Llamada real:** `temp, hum = app.climate.read()`.
- **Cómo funciona, paso a paso:**

  ```text
  1. ahora = time.ticks_ms()                      -> 37250
  2. ¿_last es None?  (primera vez)  -> SI        -> hay que medir
  3. ¿ticks_diff(37250, 35250) >= 2000? -> SI      -> hay que medir
     ¿ticks_diff(37250, 36250) >= 2000? -> NO      -> devuelve caché
  4. _last = ahora  (ANTES de medir: si falla, espera otros 2 s)
  5. try: measure(); _t = round(28.46, 1) = 28.5
          _h = round(60.97, 1) = 61.0
     except OSError: errors += 1   (la caché no se borra)
  6. return (28.5, 61.0)
  ```

### `VehicleSensor.__init__`

- **Para qué existe:** preparar el disparador y la escucha del HC-SR04.
- **Entradas:** `trig` = `17`, `echo` = `16`, `umbral_cm` = `60.0`.
- **Salidas:** ninguna.
- **Efectos:** GP17 como salida en 0 (el sensor no emite al arrancar) y GP16 como
  entrada.
- **Errores:** `ValueError` si el pin no existe.
- **Quién lo usa:** `App.__init__`.
- **Llamada real:** `VehicleSensor(cfg.PIN_TRIG, cfg.PIN_ECHO,
  cfg.VEHICLE_DIST_CM)`.

### `VehicleSensor.distance_cm`

- **Para qué existe:** medir la distancia al vehículo con ultrasonido.
- **Entradas:** ninguna.
- **Salidas:** `cm` (float, 1 decimal) o `None` si no hubo eco.
- **Efectos:** tres cambios en TRIG, hasta 30 ms de espera y una escritura en
  `last_cm` cuando la medición sale bien.
- **Errores:** no lanza; timeout y error de pulso se devuelven como `None`.
- **Quién lo usa:** `control._read_sensors`, una vez por segundo (el HC-SR04
  necesita ~60 ms entre disparos; 1 s sobra).
- **Llamada real:** `dist = app.vehicle.distance_cm()`.
- **La cuenta:** `dur = 1984 µs` → `1984 / 58.0 = 34.2 cm`.

### `VehicleSensor.present`

- **Para qué existe:** convertir una distancia en una decisión binaria que la
  FSM entiende.
- **Entradas:** `cm`, tal como lo devolvió `distance_cm()` (o `None`).
- **Salidas:** `True` si `cm < 60.0`, si no `False`; con `None`, `False`.
- **Efectos:** ninguno (comparación pura).
- **Errores:** no lanza: `cm is not None` evita el `TypeError` de comparar
  `None` con un número.
- **Quién lo usa:** `control._read_sensors`.
- **Llamada real:** `app.vehicle.present(dist)`.
- **Casos:** `present(34.2) = True`, `present(85.0) = False`,
  `present(60.0) = False` (el umbral es **estricto**), `present(None) = False`.

## 7. Hardware y protocolos

### ADC (GP26 y GP27)

- El RP2040 tiene un ADC de **12 bits**: 4096 escalones (0..4095) entre 0 V y
  3.3 V. MicroPython los reescala a **16 bits** en `read_u16()`, así que cada
  escalón real vale ~16 cuentas. Por eso el fondo de escala es `ADC_MAX = 65535`.
- La conversión a voltaje es `V = raw / 65535 × 3.3`:

  ```text
  raw = 0      -> 0.00 V
  raw = 32768  -> 1.65 V  (mitad de escala)
  raw = 65535  -> 3.30 V
  raw = 59577  -> 3.00 V
  ```

- **Nunca** se deben aplicar más de 3.3 V a un pin del ADC: se daña.

### Divisor de tensión del LDR

El módulo de Wokwi (`wokwi-photoresistor-sensor`) arma la LDR **contra GND** y
una resistencia fija contra 3.3 V. La salida AO es el punto del medio:

```text
3.3 V --- R fija (10 kΩ) ---+--- AO (GP26)
                             |
                          LDR (1 kΩ .. 100 kΩ)
                             |
                            GND

AO = 3.3 V × R_ldr / (R_ldr + R_fija)
```

| Situación | R de la LDR | Voltaje en AO | `raw` | `ADC_MAX - raw` | kW |
|---|---|---|---|---|---|
| Sol pleno | ~1 kΩ | 0.30 V | 5958 | 59577 | 5.45 |
| Nublado | ~10 kΩ | 1.65 V | 32768 | 32767 | 3.00 |
| Noche | ~100 kΩ | 3.00 V | 59578 | 5957 | 0.55 |

Por eso `read_kw` **invierte**: más luz da menos voltaje y hace falta dar vuelta
la escala para que "más sol" signifique "más kW".

### DHT22 (GP28), protocolo single-wire y pull-up

- El DHT22 no es analógico: habla por **un solo cable de datos** (más VCC y GND).
  La Pico manda un pulso de arranque, el sensor responde con 40 bits
  (humedad 16, temperatura 16 y un checksum de 8). No es el 1-Wire estándar de
  Dallas, aunque se le parezca.
- La línea de datos necesita una **resistencia pull-up** de 4.7 kΩ a 10 kΩ hacia
  3.3 V. En reposo el cable queda en 1; el sensor lo baja a 0 para marcar cada
  bit. Sin pull-up el cable "flota", lee basura y aparece `OSError`.
- Después de cada lectura hay que esperar **2 s** (`DHT_MIN_S`); el propio
  sensor lo pide. Por eso existe la caché: `control.py` lo consulta cada segundo,
  pero solo se mide cada dos.
- El DHT22 mide de **-40 a +125 °C** y de **0 a 100 %** de humedad, con 0.1 de
  resolución. Es lento (~2 s) y poco preciso con humedad alta, pero barato.

### HC-SR04 (TRIG GP17, ECHO GP16)

- TRIG recibe un pulso de **10 µs** a 3.3 V y el sensor emite 8 ciclos de
  ultrasonido a 40 kHz.
- ECHO se pone en 1 mientras espera el eco; el ancho de ese pulso es el tiempo de
  ida y vuelta.
- Conversión: el sonido viaja a 343 m/s = **0.0343 cm/µs**; como recorre dos
  veces la distancia (ida y vuelta), **1 cm = 2 / 0.0343 = 58.3 µs**. El código
  usa `58.0` como divisor (`SONAR_CM_DIVISOR`).
- Alcance típico: **2 cm a 400 cm**. Por debajo de 2 cm el eco se mezcla con el
  pulso; por encima de 4 m el eco llega demasiado débil.
- `time_pulse_us(ECHO, 1, 30000)` devuelve la duración en µs, o un número
  **negativo** si se agotaron los 30 ms (`-1` = timeout, `-2` = pulso inválido).
  El código trata cualquier negativo como "sin dato".
- **Aviso de hardware real:** si el HC-SR04 se alimenta a 5 V, su salida ECHO
  también es de 5 V y la Pico tolera 3.3 V. Hace falta un divisor de tensión
  (por ejemplo 1 kΩ + 2 kΩ) en ECHO. En Wokwi se conecta directo.
- ECHO es una salida push-pull del módulo: **no necesita pull-up**.

## 8. Errores y casos límite

| Caso | Qué devuelve | Qué hace el sistema | Cómo se recupera |
|---|---|---|---|
| LDR desconectada | `raw` al mínimo o al máximo | kW en 0.00 o en el tope | revisar el cable; `clamp` evita valores fuera de rango |
| Potenciómetro al tope | `(10.00, 65535)` | demanda máxima simulada | girar la perilla |
| DHT22 desconectado | `(None, None)` en la primera lectura | la FSM no derratea por temperatura | se reintenta cada 2 s; `errors` sube |
| DHT22 con checksum malo | se conserva la última medida buena | el nodo usa un valor viejo | `errors += 1`; se corrige solo al mejorar el cableado |
| DHT22 leído dos veces seguidas | devuelve la caché | no se toca el sensor | comportamiento normal |
| HC-SR04 sin eco | `None` | `present(None) = False` → `AVAILABLE` | se reintenta al segundo siguiente |
| Auto exactamente a 60.0 cm | `(60.0, ...)` | `present` da `False`: umbral estricto | acercar el auto |
| ECHO en 5 V (placa real) | lecturas erráticas o pines dañados | — | agregar divisor de tensión |
| `ticks_ms` da la vuelta | `ticks_diff` sigue dando bien | — | nada; está diseñado para eso |
| `None` en `temp_c` | la FSM ignora el derrateo | carga a potencia normal | es la decisión segura: sin dato no se limita |
| `None` en `dist_cm` | `vehicle = False` | estado `AVAILABLE`, sin carga | es la decisión segura: sin dato no se inventa un auto |

## 9. Ejemplo narrado

Es un mediodía despejado y el nodo lleva 37 s encendido.

1. **Sol.** El módulo LDR entrega `AO = 0.30 V` porque la LDR, con luz, bajó a
   ~1 kΩ. `read_u16()` devuelve `raw = 5958`. `read_kw()` calcula
   `65535 − 5958 = 59577` y `59577 / 65535 × 6.0 = 5.45 kW`. Devuelve
   `(5.45, 5958)`.
2. **Demanda.** La perilla está al 60 %: `raw = 39321`, así que
   `39321 / 65535 × 10.0 = 6.00 kW`. Devuelve `(6.00, 39321)`.
3. **Clima.** Pasaron 3 s desde la última lectura, así que el DHT22 mide de
   nuevo: `28.46 °C` y `60.97 %`, redondeados a `28.5` y `61.0`.
4. **Vehículo.** TRIG pulsa 10 µs, ECHO queda en alto `1984 µs` y
   `1984 / 58.0 = 34.2 cm`. `present(34.2)` compara con 60.0 y devuelve `True`.
5. **Resultado.** `control.py` arma
   `{"pv_kw": 5.45, "load_kw": 6.00, "temp_c": 28.5, "hum_pct": 61.0,
   "dist_cm": 34.2, "vehicle": True, "ldr_raw": 5958, "pot_raw": 39321}` y se lo
   pasa a la FSM.
6. **Un segundo después** `control.py` vuelve a pedir el clima. Pasó solo 1 s:
   `ticks_diff(38250, 37250) = 1000 < 2000`, así que `ClimateSensor.read()`
   devuelve la caché `(28.5, 61.0)` **sin** tocar el sensor.
7. **A la noche**, la LDR sube a ~100 kΩ, `AO = 3.0 V`, `raw = 59578` y
   `read_kw()` devuelve `(0.55, 59578)`: los paneles ya no aportan y la FSM
   recalcula el balance con la red.
8. Si en ese momento alguien desconecta el DHT22, `read()` captura el `OSError`,
   suma `errors = 1` y devuelve `(None, None)`; el nodo sigue cargando sin
   derrateo térmico y el LCD muestra `T=None`.

## 10. Preguntas frecuentes

**¿Por qué se invierte la escala del LDR y no la del potenciómetro?**
 Porque el módulo de Wokwi entrega **más** voltaje con **menos** luz; el
 potenciómetro, en cambio, sube el voltaje al girar hacia el máximo y su escala
 es directa.

**¿Por qué el divisor del sonar es 58 y no 58.3?**
 58.0 es una buena aproximación y deja los centímetros con error menor a 0.5 % en
 el rango útil; además es el valor documentado en `config.py`.

**¿Por qué no se lee el DHT22 en cada vuelta del ciclo?**
 Porque el sensor exige 2 s entre lecturas. Insistir devuelve `OSError` y gasta
 tiempo bloqueando el ciclo; la caché evita las dos cosas.

**¿Por qué el HC-SR04 devuelve `None` y no 0 cm cuando no hay eco?**
 Porque 0 cm significaría "hay algo pegado al sensor". `None` significa "no hay
 dato", y `present()` lo trata como plaza libre: es la decisión segura.

**¿Qué pasa si un sensor devuelve `None`?**
 El resto del sistema sigue. `temp_c=None` desactiva el derrateo térmico;
 `dist_cm=None` da `vehicle=False`. Nunca se inventa una medida.

**¿Por qué el ADC da 65535 si el chip es de 12 bits?**
 Porque MicroPython escala la lectura a 16 bits para que el mismo código funcione
 en placas con ADC de 16 bits. Cada escalón real del RP2040 vale ~16 cuentas.

**¿Hace falta pull-up en el HC-SR04?**
 No: ECHO es una salida push-pull del módulo. El pull-up es necesario en el
 DHT22, cuya línea de datos es bidireccional y queda "flotando" si nadie la
 sostiene.

**¿Se puede medir el clima antes de 2 s de arrancar?**
 Sí: la primera lectura siempre se hace (`_last is None`). El intervalo de 2 s
 corre entre lecturas, no desde el encendido.
