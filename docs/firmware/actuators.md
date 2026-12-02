# Módulo `actuators.py` — relé, servo, LED, buzzer y LCD

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí, con analogía y un valor real del proyecto.
> Archivo comentado: [`firmware/actuators.py`](../../firmware/actuators.py)
> Guía de hardware: [`docs/circuito.md`](../circuito.md)
> Formatos `%`: [`docs/format_specifiers.md`](../format_specifiers.md)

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

El nodo mide y decide en otros archivos: `sensors.py` lee el LDR, el DHT22, el
potenciómetro y el sensor de distancia; `microgrid.py` decide el estado
(`AVAILABLE`, `CHARGING`, `FAULT`…) y la potencia; `control.py` llama a este
módulo una vez por segundo. `actuators.py` es la única capa que **toca el mundo
físico**: cierra el relé que entrega 230 V al vehículo, mueve el servo que traba
el conector, pinta el LED RGB, hace sonar el buzzer y escribe el LCD 16×2.

- **Qué recibe:** números de pin (`GP2`, `GP3`, `GP22`…), un bus I2C ya creado,
  un estado (`"CHARGING"`), una terna de color `(0, 0, 255)`, una frecuencia
  (`1800` Hz) y un diccionario `snap` con potencias.
- **Qué devuelve:** casi nada. `set()` de relé y servo devuelve `True` si hubo
  un cambio físico y `False` si ya estaban en esa posición; `Display.ok()`
  devuelve si hay pantalla. El resto son efectos: luz, sonido y texto.
- **Quién lo llama:** `app.py` los construye y lanza las tareas de fondo;
  `control.py` los mueve cada segundo; `main.py` escribe GP2 directo en el
  estado seguro, sin pasar por `Contactor`.
- **Qué pasa si falla:** el relé y el servo son salidas directas de la Pico y no
  reportan averías; el LCD es el único periférico que puede no estar. `Display`
  comprueba el bus al arrancar y, si no encuentra la pantalla, el nodo sigue
  operando sin ella. Nunca se deja de controlar la potencia por un LCD ausente.

## 2. Analogía cotidiana

Es el **tablero de mando de un garaje**: una palanca grande que da o corta la
corriente (el relé), una ficha que traba la puerta mientras el auto carga (el
servo), una luz de color que cualquiera entiende de un vistazo (el LED), un
timbre para confirmar o alarmar (el buzzer) y un cartel de dos renglones con los
números del momento (el LCD). La computadora que decide no toca la electricidad:
solo mueve las palancas de este tablero.

## 3. Glosario

| Término | Definición | Analogía | Ejemplo real |
|---|---|---|---|
| Actuador | Aparato que convierte una orden en algo físico | Mano que acciona una palanca | Relé de GP2 |
| GPIO / pin | Patita programable del chip, a 3.3 V | Tomacorriente | `GP3` mueve el servo |
| Relé | Interruptor electromecánico mandado por una bobina | Llave que abre el circuito | GP2 = 1 cierra el contacto |
| Contactor | Relé de potencia para corrientes grandes | Palanca de obra | 32 A a 230 V |
| PWM | Pulsos rápidos que simulan un voltaje intermedio | Abrir y cerrar la canilla | LED a 1 kHz |
| Frecuencia | Pulsos por segundo (Hz) | Golpes por segundo | Servo: 50 Hz |
| Periodo | Duración de un pulso completo | Una vuelta de manivela | 50 Hz → 20 ms |
| `duty_u16` | Ciclo de trabajo en 16 bits: 0..65535 | Porcentaje del tiempo encendido | 32768 = 50 % |
| Servo | Motor que se coloca en un ángulo | Timón que gira a una posición | SG90, 0..180° |
| Ancho de pulso | Duración de la parte alta del pulso | Cuánto se aprieta el botón | 1500 µs = 90° |
| LED RGB catodo común | Tres LED que comparten GND | Tres luces con un solo cable de retorno | `(0, 0, 255)` = azul |
| Buzzer piezo pasivo | Zumbador que suena con la frecuencia que recibe | Silbato sin tono propio | 1800 Hz = sirena |
| asyncio | Tareas cooperativas que se turnan en cada `await` | Mozo con varias mesas | `StatusLed.run()` |
| Corrutina | Función `async` que puede pausarse | Receta que se retoma | `await beep()` |
| `sleep_ms` | Pausa en milisegundos que cede el CPU | Contar hasta 250 | `LED_BLINK_MS = 250` |
| Estado / FSM | Situación de la máquina de estados | Semáforo | `CHARGING`, `FAULT` |
| LCD | Pantalla 16×2 por I2C | Pizarrón de dos renglones | dirección `0x27` |
| I2C | Bus de 2 cables con direcciones | Intercomunicador por departamento | SDA=GP4, SCL=GP5 |
| Formato `%` | Plantilla para armar texto con valores | Molde de letras | `"%5.1fkW" % 7.4` |
| Sondeo (*poll*) | Preguntar cada tanto si hay algo que hacer | Mirar el buzón cada 200 ms | `BUZZER_POLL_MS` |
| `OSError` | Error de sistema; en I2C = sin respuesta | Nadie contesta el teléfono | LCD desconectado |

## 4. Diagrama de flujo

```text
control.py, una vez por segundo
        |
        +--> Contactor.set(True)
        |       |
        |       +--> ¿ya estaba cerrado? --sí--> False (no toca el pin)
        |       +--> no --> GP2 = 1 --> bobina --> 230 V al vehículo
        |
        +--> ConnectorLock.set(True)
        |       |
        |       +--> _deg(90)
        |               rango = 2500 - 500 = 2000 µs
        |               us    = 500 + int(90/180 * 2000) = 1500 µs
        |               duty  = int(1500/20000 * 65535) = 4915
        |               GP3 --> servo a 90° (trabado)
        |
        +--> StatusLed.show("CHARGING", parpadeo=False)
        |       |
        |       +--> COLORES["CHARGING"] = (0, 0, 255)
        |       +--> _apply: R=0*257, G=0*257, B=255*257=65535 --> azul
        |
        +--> Buzzer.beep(2000, 100, 1)
        |       |
        |       +--> 2000 Hz, duty 32768 (50 %) durante 100 ms
        |       +--> silencio 100 ms  (total 200 ms)
        |
        +--> Display.render(snap, 4.87, 3.42, pagina)
                |
                +--> ¿hay LCD? --no--> return (silencio)
                +--> página 0: "CARGANDO   7.4kW"
                |              "S3  3.25kWh NOR"
                +--> página 1: "PV 4.9 Ld 3.4"
                               "Red -1.4kW OK"
```

Tareas de fondo (`await …run()`), que no bloquean el control:

```text
StatusLed.run                          Buzzer.run
  |                                      |
  +-- ¿blink? --sí--> invierte _on       +-- ¿alarma y no mute? --sí--> 1800 Hz 300 ms
  |             no                       |                            --> 1200 Hz 300 ms
  +-- ¿_on apagado? --sí--> enciende     +-- no --> duty 0, espera 200 ms
  |
  +--> sleep_ms(250)
```

## 5. Constantes

### `COLORES`

Diccionario `estado → (R, G, B)` con cada canal en **0..255** (8 bits). Lo usa
`StatusLed.show()`; un estado que no esté en la tabla se pinta `(0, 0, 0)`.

| Estado | Valor | Unidad | Por qué ese color | Si se cambia |
|---|---|---|---|---|
| `AVAILABLE` | `(0, 255, 0)` | canales 0..255 | verde = libre, universal | el puesto parece ocupado |
| `CONNECTED` | `(0, 180, 255)` | canales 0..255 | cian = hay vehículo, sin carga | se confunde con `CHARGING` |
| `CHARGING` | `(0, 0, 255)` | canales 0..255 | azul = energía fluyendo | no se distingue la carga |
| `PAUSED` | `(255, 160, 0)` | canales 0..255 | ámbar = espera, no falla | se lee como falla o como libre |
| `FAULT` | `(255, 0, 0)` | canales 0..255 | rojo = peligro/falla | se pierde el aviso crítico |
| `BOOT` | `(255, 255, 255)` | canales 0..255 | blanco = arranque | no se ve el autodiagnóstico |
| `OFF` | `(0, 0, 0)` | canales 0..255 | negro = apagado | el LED queda encendido |

Conversión a PWM de 16 bits: `valor × 257`, porque `255 × 257 = 65535`.
Ejemplo: verde `(0, 255, 0)` → canales `0, 65535, 0`.

### `ConnectorLock.LOCK_DEG` y `ConnectorLock.UNLOCK_DEG`

| Constante | Valor | Unidad | Por qué | Si se cambia |
|---|---|---|---|---|
| `LOCK_DEG` | `90` | grados | centro del recorrido (1500 µs) | el brazo puede no trabar |
| `UNLOCK_DEG` | `0` | grados | tope de liberación (500 µs) | el conector queda siempre trabado |

Vienen de `cfg.SERVO_LOCK_DEG` y `cfg.SERVO_UNLOCK_DEG`. Si se intercambian, la
sesión arranca con el conector suelto y se traba al terminar.

### `Display.NOMBRES`

Traducción `estado → texto` para el LCD. Los valores deben caber en 9 columnas
porque se imprimen con `%-9s`.

| Estado | Texto | Largo |
|---|---|---|
| `AVAILABLE` | `LIBRE` | 5 |
| `CONNECTED` | `CONECTADO` | 9 |
| `CHARGING` | `CARGANDO` | 8 |
| `PAUSED` | `EN PAUSA` | 8 |
| `FAULT` | `FALLA` | 5 |

`BOOT` y `OFF` no están en la tabla: `render()` muestra el código en inglés
(`"%s"`), que también cabe en el LCD.

### Constantes de `config.py` que usa el módulo

| Constante | Valor | Unidad | Uso |
|---|---|---|---|
| `PIN_RELAY` | 2 (`GP2`) | pin | relé de potencia |
| `PIN_SERVO` | 3 (`GP3`) | pin | servo del conector |
| `PIN_RGB_R/G/B` | 22/21/20 | pin | canales del LED |
| `PIN_BUZZER` | 6 (`GP6`) | pin | buzzer |
| `LCD_ADDR` | `0x27` = 39 = `0010 0111` | dirección I2C | LCD |
| `SERVO_FREQ_HZ` | 50 | Hz | periodo de 20 ms |
| `SERVO_MIN_US` / `SERVO_MAX_US` | 500 / 2500 | µs | 0° / 180° |
| `SERVO_PERIOD_US` | 20000 | µs | 1/50 s |
| `ADC_MAX` | 65535 | cuentas | fondo de escala de `duty_u16` |
| `PWM_8BIT_SCALE` | 257 | factor | 0..255 → 0..65535 |
| `RGB_PWM_FREQ_HZ` | 1000 | Hz | LED sin parpadeo visible |
| `LED_BLINK_MS` | 250 | ms | medio periodo del parpadeo |
| `BUZZER_DUTY` | 32768 | cuentas | 50 % de ciclo |
| `BUZZER_FREQ` / `BUZZER_FREQ_ALT` | 1800 / 1200 | Hz | tonos de la sirena |
| `BUZZER_SIREN_MS` / `BUZZER_POLL_MS` | 300 / 200 | ms | tono / espera |
| `BEEP_OK_HZ` / `BEEP_OK_MS` | 2000 / 100 | Hz / ms | pitido por defecto |

## 6. Clases y funciones

### Tabla resumen

| Elemento | Para qué | Entradas | Salidas | Quién lo usa |
|---|---|---|---|---|
| `Contactor.__init__` | preparar el pin del relé | pin | — | `app.py` |
| `Contactor.set` | abrir/cerrar el contacto | bool | bool (cambio) | `control.py` |
| `ConnectorLock.__init__` | crear PWM y destrabar | pin | — | `app.py` |
| `ConnectorLock._deg` | ángulo → pulso | grados | — | `ConnectorLock.set` |
| `ConnectorLock.set` | trabar/destrabar | bool | bool (cambio) | `control.py` |
| `StatusLed.__init__` | crear los 3 PWM | r, g, b | — | `app.py` |
| `StatusLed._apply` | pintar una terna | rgb | — | `show`, `run` |
| `StatusLed.show` | elegir color por estado | estado, parpadeo | — | `control.py` |
| `StatusLed.run` | parpadear a 2 Hz | — | — | `app.py` (tarea) |
| `Buzzer.__init__` | crear PWM en silencio | pin | — | `app.py` |
| `Buzzer._tone` | tono o silencio | Hz | — | `beep`, `run` |
| `Buzzer.beep` | pitidos cortos | Hz, ms, veces | — | `control.py`, `app.py` |
| `Buzzer.run` | sirena bitonal | — | — | `app.py` (tarea) |
| `Display.__init__` | detectar el LCD | i2c, addr | — | `app.py` |
| `Display.ok` | ¿hay pantalla? | — | bool | `app.py`, `control.py` |
| `Display.text` | escribir 2 líneas | l1, l2 | — | `render` |
| `Display.render` | armar las 2 páginas | snap, pv, load, page | — | `control.py` |

### `Contactor.__init__(pin)`

- **Para qué:** dejar el relé abierto al arrancar (estado seguro).
- **Entradas:** `pin` (`int`, 0..29; real `2`).
- **Salidas:** el objeto.
- **Efectos:** `Pin(2, Pin.OUT, value=0)` → 0 V en GP2 = sin potencia.
- **Errores:** `ValueError` si el pin no existe.
- **Llamada real:** `self.relay = Contactor(cfg.PIN_RELAY)`.

### `Contactor.set(cerrado)`

- **Para qué:** pedir cerrar o abrir el contacto de potencia.
- **Entradas:** `cerrado` (`bool`, se normaliza con `bool()`).
- **Salidas:** `True` si cambió; `False` si ya estaba.
- **Efectos:** GP2 a 1 (cierra) o 0 (abre); actualiza `self.closed`.
- **Errores:** ninguno.
- **Llamada real:** `self.relay.set(True)` al entrar en `CHARGING`.

### `ConnectorLock.__init__(pin)`

- **Para qué:** crear el PWM de 50 Hz y dejar el conector libre.
- **Entradas:** `pin` (`int`; real `3`).
- **Salidas:** el objeto.
- **Efectos:** `PWM(Pin(3))`, `freq(50)` y `set(False)` → pulso de 500 µs.
- **Errores:** `ValueError` si el pin no admite PWM.
- **Llamada real:** `self.lock = ConnectorLock(cfg.PIN_SERVO)`.

### `ConnectorLock._deg(grados)`

- **Para qué:** convertir un ángulo al ancho de pulso y luego a `duty_u16`.
- **Entradas:** `grados` (`int`/`float`, 0..180; real `90`).
- **Salidas:** ninguna.
- **Cálculo:** `us = 500 + int(grados/180 × 2000)`;
  `duty = int(us/20000 × 65535)`.
- **Errores:** no valida rango; fuera de 0..180 fuerza el servo.
- **Llamada real:** `self._deg(90)` → 1500 µs → 4915.

### `ConnectorLock.set(trabado)`

- **Para qué:** trabar o liberar el conector.
- **Entradas:** `trabado` (`bool`).
- **Salidas:** `True` si se movió; `False` si ya estaba.
- **Efectos:** mueve el servo a `LOCK_DEG` o `UNLOCK_DEG`.
- **Errores:** ninguno.
- **Llamada real:** `self.lock.set(True)` al iniciar sesión.

### `StatusLed.__init__(r, g, b)`

- **Para qué:** preparar los tres canales PWM del LED.
- **Entradas:** `r, g, b` (`int`; reales `22, 21, 20`).
- **Salidas:** el objeto.
- **Efectos:** tres PWM a 1000 Hz con `duty_u16(0)` (apagado).
- **Errores:** `ValueError` si un pin no existe.
- **Llamada real:** `StatusLed(22, 21, 20)`.

### `StatusLed._apply(rgb)`

- **Para qué:** escribir una terna de color en los tres canales.
- **Entradas:** `rgb` (tupla de 3 valores 0..255; real `(0, 0, 255)`).
- **Salidas:** ninguna.
- **Efectos:** `duty_u16(valor × 257)` en R, G y B.
- **Errores:** si faltan valores, `zip` corta y un canal queda igual.
- **Llamada real:** `self._apply((255, 0, 0))` → rojo.

### `StatusLed.show(estado, parpadeo=False)`

- **Para qué:** elegir el color de un estado y activar el parpadeo.
- **Entradas:** `estado` (`str`; real `"CHARGING"`), `parpadeo` (`bool`).
- **Salidas:** ninguna.
- **Efectos:** guarda `self.color`/`self.blink` y pinta el color.
- **Errores:** ninguno; estado desconocido → negro.
- **Llamada real:** `self.led.show("FAULT", True)`.

### `StatusLed.run()`

- **Para qué:** tarea de asyncio que hace parpadear el LED a 2 Hz.
- **Entradas:** ninguna.
- **Salidas:** no termina (bucle infinito).
- **Efectos:** alterna color/negro cada 250 ms; si se apaga el parpadeo,
  restaura el color sólido.
- **Errores:** ninguno.
- **Llamada real:** `app.tasks.run(app.led.run(), "led")`.

### `Buzzer.__init__(pin)`

- **Para qué:** crear el PWM del buzzer en silencio.
- **Entradas:** `pin` (`int`; real `6`).
- **Salidas:** el objeto.
- **Efectos:** `duty_u16(0)`; `alarm = False`; `muted = False`.
- **Errores:** `ValueError` si el pin no existe.
- **Llamada real:** `self.buzzer = Buzzer(cfg.PIN_BUZZER)`.

### `Buzzer._tone(freq)`

- **Para qué:** hacer sonar una frecuencia o callar.
- **Entradas:** `freq` (`int` Hz; `0` = silencio).
- **Salidas:** ninguna.
- **Efectos:** `freq(freq)` y `duty_u16(32768)`, o `duty_u16(0)`.
- **Errores:** ninguno; fuera de 20..20000 Hz no se oye.
- **Llamada real:** `self._tone(1800)`.

### `Buzzer.beep(freq=2000, ms=100, veces=1)`

- **Para qué:** hacer una secuencia corta de pitidos.
- **Entradas:** `freq`, `ms`, `veces` (por defecto de `config.py`).
- **Salidas:** ninguna (corrutina).
- **Efectos:** tono + pausa por cada pitido; dura `2 × ms × veces`.
- **Errores:** `veces = 0` no hace nada.
- **Llamada real:** `await self.buzzer.beep(2400, 80, 2)`.

### `Buzzer.run()`

- **Para qué:** tarea de asyncio con la sirena de falla.
- **Entradas:** ninguna.
- **Salidas:** no termina.
- **Efectos:** alterna 1800/1200 Hz cada 300 ms si `alarm`; si no, silencio
  cada 200 ms.
- **Errores:** ninguno.
- **Llamada real:** `app.tasks.run(app.buzzer.run(), "buzzer")`.

### `Display.__init__(i2c, addr)`

- **Para qué:** detectar el LCD y crear el driver si responde.
- **Entradas:** `i2c` (bus ya creado), `addr` (`0x27`).
- **Salidas:** el objeto.
- **Efectos:** `i2c.scan()`; si encuentra `addr`, importa `lcd_i2c` y crea
  `LcdI2C` (que limpia la pantalla).
- **Errores:** captura `OSError`; deja `self.lcd = None`.
- **Llamada real:** `Display(i2c, cfg.LCD_ADDR)`.

### `Display.ok()`

- **Para qué:** saber si hay pantalla.
- **Entradas:** ninguna.
- **Salidas:** `bool` (`True` si el LCD respondió al arrancar).
- **Errores:** ninguno.
- **Llamada real:** `if not self.display.ok(): …`.

### `Display.text(l1, l2="")`

- **Para qué:** escribir las dos filas del LCD.
- **Entradas:** `l1`, `l2` (`str`, 16 columnas máximo visible).
- **Salidas:** ninguna.
- **Efectos:** `lcd.line(0, l1)` y `lcd.line(1, l2)`; sin LCD no hace nada.
- **Errores:** no captura `OSError` si el LCD se cae en caliente.
- **Llamada real:** `self.display.text("LIBRE", "EV SmartCharge")`.

### `Display.render(snap, pv_kw, load_kw, page)`

- **Para qué:** armar la página 0 (estado/potencia) o la 1 (balance de red).
- **Entradas:** `snap` (dict con `state`, `charge_kw`, `fault`, `session`,
  `session_kwh`, `mode`, `grid_kw`, `overload`), `pv_kw`, `load_kw` (kW),
  `page` (0 o 1).
- **Salidas:** ninguna.
- **Efectos:** escribe dos líneas; sin LCD retorna de inmediato.
- **Errores:** `KeyError`/`TypeError` si `snap` viene incompleto.
- **Llamada real:** `self.display.render(snap, 4.87, 3.42, 0)`.

## 7. Hardware y protocolos

### Pines

| Pin | Actuador | Modo | Señal | Por qué ese pin |
|---|---|---|---|---|
| `GP2` | módulo relé | salida digital | 0 V / 3.3 V | libre al arranque y no crítico |
| `GP3` | servo SG90 | PWM 50 Hz | 0.5..2.5 ms cada 20 ms | admite PWM |
| `GP22` | LED rojo | PWM 1 kHz | 0..3.3 V | lado del LED, lejos del I2C |
| `GP21` | LED verde | PWM 1 kHz | 0..3.3 V | ídem |
| `GP20` | LED azul | PWM 1 kHz | 0..3.3 V | ídem |
| `GP6` | buzzer piezo | PWM | 1200..2400 Hz | admite PWM y está libre |
| `GP4` | SDA del LCD | I2C0 | datos | par I2C estándar |
| `GP5` | SCL del LCD | I2C0 | reloj 100 kHz | par I2C estándar |

El relé y el servo se alimentan aparte (5 V el servo y la bobina del relé); la
Pico solo entrega la señal de 3.3 V. El LED es de **cátodo común**: el común va
a GND y cada color lleva una resistencia de 220 Ω. El buzzer es **pasivo**: hay
que darle frecuencia, no alcanza con encenderlo.

### PWM del servo

| Ángulo | Ancho de pulso | `duty_u16` | Posición |
|---|---|---|---|
| 0° | 500 µs | 1638 | conector libre |
| 90° | 1500 µs | 4915 | conector trabado |
| 180° | 2500 µs | 8191 | tope opuesto |

A 50 Hz el periodo es `1/50 = 0.02 s = 20 000 µs`; el pulso alto ocupa entre
2.5 % y 12.5 % del periodo. El servo compara ese ancho con su posición actual y
se mueve; si se manda un pulso fuera de 0.5..2.5 ms, fuerza el mecanismo.

### PWM del LED

`duty_u16` va de 0 (apagado) a 65535 (máximo). Un color de 8 bits se escala con
`× 257`: `255 × 257 = 65535`. A 1 kHz el ojo no ve el parpadeo; a 50 Hz sí.

### Buzzer

- Tono: `freq(2000)` más `duty_u16(32768)` (50 %), que es la onda cuadrada más
  eficiente para un piezo.
- Sirena: 1800 Hz y 1200 Hz alternados cada 300 ms.
- Silencio: `duty_u16(0)`; la frecuencia queda como estaba, pero sin pulsos no
  hay sonido.

### LCD por I2C

`Display` no habla el protocolo del HD44780: eso lo hace `lcd_i2c.py`. Aquí solo
se comprueba `0x27` con `i2c.scan()` y se delega `line(0, …)`/`line(1, …)`. La
dirección `0x27` = 39 = `0010 0111` en binario; la alternativa de fábrica es
`0x3F`.

## 8. Errores y casos límite

| Caso | Qué ocurre | Recuperación |
|---|---|---|
| LCD ausente | `i2c.scan()` no devuelve `0x27`; `lcd = None` | `ok()` da `False`; `render()` no hace nada |
| Dirección equivocada (`0x3F`) | no se detecta el LCD | cambiar `LCD_ADDR` en `config.py` |
| `i2c.scan()` falla | `OSError` capturado en `__init__` | el nodo sigue sin pantalla |
| LCD desconectado en caliente | `OSError` sube desde `text()`/`render()` | no se captura aquí: llega a `main.py`, que abre el relé y reinicia el nodo |
| `snap` incompleto | `KeyError` en `render()` | corregir el origen (`microgrid.snapshot()`) |
| `state` desconocido | LED negro; LCD muestra el código crudo (`"BOOT"`) | agregar el estado a `COLORES`/`NOMBRES` |
| `fault` de más de 16 caracteres | se recorta con `[:16]` | no hay error |
| `charge_kw` ≥ 1000 | la línea supera 16 y el LCD corta el final | revisar la escala de potencia |
| Servo con ángulo fuera de 0..180 | pulso fuera de 0.5..2.5 ms | no cambiar `LOCK_DEG`/`UNLOCK_DEG` sin medir |
| Buzzer silenciado en plena sirena | `run()` escribe `duty 0` en el `else` | el tono no queda pegado |
| `beep(veces=0)` | el `for` no se ejecuta: silencio | usar `veces ≥ 1` |
| Relé ya cerrado | `set(True)` devuelve `False` | no reescribe el pin (correcto) |
| Reinicio en carga | `contactor.__init__` deja GP2 en 0 | el vehículo queda sin potencia |

## 9. Ejemplo narrado

El nodo está en `CHARGING`, con `charge_kw = 7.4`, sesión `3`, `3.25 kWh`,
modo `normal`, y una lectura solar de `pv_kw = 4.87`, `load_kw = 3.42`,
`grid_kw = -1.4` (exporta 1.4 kW), sin sobrecarga.

1. `control.py` llama `relay.set(True)`. Como `closed` era `False`, escribe
   `GP2 = 1`, guarda `closed = True` y devuelve `True`. En los ciclos siguientes
   devolverá `False` y no tocará el pin.
2. `lock.set(True)`: `_deg(90)` calcula `us = 500 + int(90/180 × 2000) =
   1500 µs` y `duty = int(1500/20000 × 65535) = 4915`. El servo va a 90° y
   traba el conector.
3. `led.show("CHARGING")`: `COLORES["CHARGING"] = (0, 0, 255)`; `_apply` escribe
   `0 × 257 = 0` en R, `0` en G y `255 × 257 = 65535` en B. LED azul a 1 kHz.
4. `buzzer.beep(2000, 100, 1)`: 2000 Hz con `duty 32768` durante 100 ms, luego
   silencio 100 ms. El ciclo de control sigue corriendo durante los `await`.
5. `display.render(snap, 4.87, 3.42, 0)` arma:
   - `"%-9s%5.1fkW" % ("CARGANDO", 7.4)` → `"CARGANDO   7.4kW"` (16 caracteres).
   - `"S%d %5.2fkWh %s" % (3, 3.25, "NOR")` → `"S3  3.25kWh NOR"` (15; el LCD
     completa con un espacio).
6. Cuatro segundos después, `page = 1`:
   - `"PV%4.1f Ld%4.1f" % (4.87, 3.42)` → `"PV 4.9 Ld 3.4"`.
   - `"Red%5.1fkW %s" % (-1.4, "OK")` → `"Red -1.4kW OK"`.
7. Si la temperatura llega al umbral, el estado pasa a `FAULT`: `led.show`
   pinta `(255, 0, 0)` → `65535, 0, 0` (rojo), `buzzer.alarm = True` arranca la
   sirena y `render` reemplaza la segunda línea por `fault[:16]`, por ejemplo
   `"TEMP 56.2C"`. El relé se abre con `set(False)`.

## 10. Preguntas frecuentes

**¿Por qué no hay docstrings?**
Porque el proyecto documenta con comentarios `#` para no gastar RAM en cadenas
que MicroPython guardaría en el objeto. El verificador exige cero docstrings.

**¿Por qué el servo usa `ADC_MAX` (65535) si no lee nada?**
Porque `duty_u16` y el ADC comparten el mismo fondo de escala de 16 bits. Se
reutiliza la constante para no escribir el número mágico.

**¿Por qué el LED no se invierte si es de cátodo común?**
Porque el común va a GND: un `duty` alto enciende el color. Si fuera de ánodo
común habría que invertir (`65535 - duty`).

**¿Por qué el buzzer necesita `freq()`?**
Es piezoeléctrico pasivo: no tiene oscilador propio. Sin frecuencia solo se
calienta; con la frecuencia correcta vibra y suena.

**¿Qué pasa si no hay LCD?**
`Display.__init__` deja `self.lcd = None`; `render()` retorna sin hacer nada.
El control, la telemetría y el relé no se ven afectados.

**¿Por qué `locked` empieza en `None`?**
Para que la primera llamada a `set()` siempre mueva el servo y lo deje en una
posición conocida, aunque el estado guardado no coincida con la realidad.

**¿Por qué `set()` devuelve un booleano?**
Para que `control.py` sepa si hubo un cambio físico y pueda emitir un evento
(`relay`, `lock`) sin repetirlo en cada ciclo.

**¿Se puede usar otro pin?**
Sí, cambiando `config.py`. Servo, LED y buzzer necesitan pines con PWM; el relé,
cualquier GPIO libre. El LCD necesita el par I2C0 (GP4/GP5) o I2C1.
