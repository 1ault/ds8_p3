# Módulo `inputs.py` — los dos pulsadores del panel

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí, con analogía y un valor real del proyecto.
> Archivo comentado: [`firmware/inputs.py`](../../firmware/inputs.py)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes que usa](#5-constantes-que-usa)
6. [Clase `InputEvents` y métodos](#6-clase-inputevents-y-métodos)
7. [Hardware y protocolos](#7-hardware-y-protocolos)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

El cargador tiene que obedecer a una persona aunque la nube esté caída. Para eso
tiene dos pulsadores físicos:

- **Rojo (GP19): parada de emergencia.** Corta la sesión, abre el relé y publica
  un evento de nivel `critical`. Es la orden más importante del sistema.
- **Verde (GP18): sesión.** Si no hay falla, inicia o termina la carga. Si el
  cargador está en `FAULT`, intenta restablecer la falla.

- **Qué recibe:** la App ya ensamblada (`app`), de la que usa `app.cp` (máquina
  de estados), `app.relay`, `app.control`, `app.reading`, `app.emit_event` y
  `app.tasks`.
- **Qué devuelve:** nada. Su efecto está en los pines, en la FSM, en MQTT y en
  el buzzer.
- **Quién lo llama:** `app.py` crea `InputEvents(self)` y arranca `run()` como
  tarea de fondo con el nombre `"entradas"`.
- **Qué pasa si falla:** `TaskRunner` registra el error y la tarea muere. El nodo
  sigue midiendo y protegiéndose solo (la sobretemperatura la vigila el ciclo de
  control), pero los botones dejan de responder hasta el próximo reinicio.

Este módulo existe porque una interrupción de hardware **no puede** hacer el
trabajo completo: si la ISR llamara a MQTT o escribiera la flash, el chip se
quedaría colgado y el WiFi (que también usa interrupciones) perdería paquetes.
La solución es la de siempre en sistemas embebidos: la ISR **anota** y una tarea
**atiende**.

## 2. Analogía cotidiana

Es el **timbre de una casa con portero**. El dedo que aprieta el timbre es la
ISR: no hace la gestión, solo deja una nota en el mostrador ("vino el rojo") y
toca la campanita. La persona del mostrador es la tarea de `asyncio`: lee la
nota cuando puede y hace la gestión de verdad (cerrar la sesión, abrir el relé,
avisar a la nube). El antirrebote es la regla de no atender dos timbrazos
separados por menos de 250 ms, porque el pulsador mecánico "rebota" al apoyarse
y soltarse.

## 3. Glosario

| Término | Definición | Analogía | Ejemplo del proyecto |
|---|---|---|---|
| Pulsador | Interruptor momentáneo que solo cierra al apretarlo | Timbre | Rojo en GP19, verde en GP18 |
| Pin / GPIO | Patita programable del chip, a 3.3 V | Tomacorriente | `Pin(cfg.PIN_BTN_ESTOP, ...)` |
| Pull-up | Resistencia interna que mantiene el pin en 1 cuando nadie lo toca | Puerta con resorte que queda cerrada | `Pin.PULL_UP` en los dos botones |
| Activo en bajo | El botón acerca el pin a 0 V al apretar | Interruptor que baja la palanca | 1 → 0 al presionar |
| ISR | Función que el chip ejecuta de golpe ante un evento de hardware | Timbre que interrumpe lo que hacías | `_isr_estop`, `_isr_session` |
| IRQ | Aviso de interrupción que dispara la ISR | El timbre sonando | `irq(trigger=..., handler=...)` |
| Flanco de bajada | Transición de 1 a 0 en un pin | Bajar la palanca | `Pin.IRQ_FALLING` |
| Callback | Función que se entrega a otro para que la llame después | Dejar el número para que te llamen | `handler=self._isr_estop` |
| Antirrebote | Ventana que ignora pulsos repetidos del contacto mecánico | No atender dos timbrazos seguidos | `DEBOUNCE_MS = 250` |
| Tick | Pulso del reloj interno; aquí cuenta milisegundos | Segundero del reloj | `time.ticks_ms()` |
| `ticks_diff` | Resta de ticks que entiende el desborde del contador | Restar horas aunque el reloj dé la vuelta | `ticks_diff(3000, 2900) = 100` |
| `ThreadSafeFlag` | Bandera segura entre una ISR y `asyncio` | Campanita en el mostrador | `self.flag.set()` / `wait()` |
| `asyncio` | Sistema de tareas cooperativas del firmware | Mozo que atiende varias mesas | `self.tasks.run(self.inputs.run(), ...)` |
| Corrutina | Función `async def` que se puede pausar en un `await` | Receta que se deja a medias | `async def run(self)` |
| `await` | "Espera aquí sin bloquear el resto" | Esperar el microondas cocinando otra cosa | `await self.flag.wait()` |
| Evento | Mensaje de dominio que se publica y se guarda | Aviso en el libro de novedades | `"estop"`, `"session_start"` |
| Cola FIFO | Lista donde lo primero que entra es lo primero que sale | Fila del banco | `self.pending` + `pop(0)` |
| FSM | Máquina de estados finitos: estados y transiciones | Semáforo que cambia por reglas | `CHARGING` → `FAULT` |
| Sesión | Período de carga con ID y energía acumulada | Turno de trabajo | Sesión 3, 3.25 kWh |
| Falla (`fault`) | Condición que exige revisión | Luz roja del tablero | `cp.fault_reason` |
| Beep | Pitido corto del buzzer | Timbre del microondas | 2000 Hz durante 100 ms |
| Relé / contactor | Interruptor eléctrico mandado por GP2 | Llave general | 0 = abierto, sin potencia |
| ms | Milisegundo, 1/1000 de segundo | Un parpadeo dura ~300 ms | `BEEP_OK_MS = 100` |

## 4. Diagrama de flujo

```text
Pulsador en reposo (1 por pull-up)
        |
        | se aprieta: 1 --> 0 (flanco de bajada)
        v
ISR _isr_estop / _isr_session --> _isr("estop" | "session")
        |
        v
ahora = ticks_ms()        ej. 151230
previo = last_ms[nombre]  ej. 151100
        |
   ticks_diff = 130 ms
        |
   +----+----+
   |         |
 < 250 ms  >= 250 ms
   |         |
rebote   last_ms[nombre] = ahora
return   pending.append(nombre)
         flag.set() ....... despierta a run()
                |
                v
        run(): await flag.wait()
                |
                v
        while pending:          FIFO
          nombre = pop(0)
          count += 1
                |
        +-------+--------+
        |                |
     "estop"         "session"
        |                |
        v                v
 cp.trip("parada...")  ¿cp.fault_reason?
 relay.set(False)        |
 emit_event("estop")     +-- sí --> reset_fault(temp_c)
 ¿resumen?               |            --> fault_reset / denied
   sí --> session_end    +-- no --> toggle_session()
                                      +-- cierra --> session_end
                                      +-- abre   --> session_start + beep OK
                                      +-- falla  --> session_denied + beep DENIED
```

## 5. Constantes que usa

`inputs.py` no define constantes propias: todas viven en `config.py`, que es el
único lugar con pines y tiempos. Estas son las que aparecen en el código:

| Constante | Valor | Unidad | Por qué ese valor | Si se cambia |
|---|---|---|---|---|
| `PIN_BTN_ESTOP` | `19` (GP19) | número de pin | Pin libre, con IRQ y cerca de GND en el breadboard | hay que mover el cable; el firmware no conoce otro pin |
| `PIN_BTN_SESSION` | `18` (GP18) | número de pin | Igual que el anterior, para el botón verde | igual: el pulsador deja de leerse |
| `DEBOUNCE_MS` | `250` | ms | Un contacto mecánico rebota 5–20 ms; 250 ms también absorbe el doble toque humano | muy bajo: un toque cuenta doble; muy alto: hay que esperar para pulsar otra vez |
| `BEEP_OK_HZ` | `2000` | Hz | Tono agudo y corto, audible y distinto del rechazo | el piezo puede no responder si se sube mucho |
| `BEEP_OK_MS` | `100` | ms | Suficiente para oírse sin molestar | más largo retrasa la sensación de respuesta |
| `BEEP_DENIED_HZ` | `600` | Hz | Grave, inconfundible con el OK | se confundiría con una confirmación |
| `BEEP_DENIED_MS` | `300` | ms | Más largo que el OK: "algo salió mal" | un rechazo demasiado corto pasa desapercibido |

Valores de la FSM que aparecen en las decisiones (definidos en `microgrid.py`):
`AVAILABLE` (no hay vehículo), `CONNECTED` (vehículo presente sin sesión),
`CHARGING` (cargando), `PAUSED` (sin presupuesto) y `FAULT` (falla).

## 6. Clase `InputEvents` y métodos

### Tabla resumen

| Elemento | Para qué | Entradas | Salidas | Quién lo usa |
|---|---|---|---|---|
| `InputEvents.__init__` | Crear pines, bandera y cola | `app` | — | `app.py` |
| `_isr(nombre)` | Filtrar rebote y encolar el evento | `"estop"` / `"session"` | — | Las dos ISR |
| `_isr_estop(_pin)` | Callback de la IRQ del botón rojo | Pin que disparó | — | Hardware (IRQ) |
| `_isr_session(_pin)` | Callback de la IRQ del botón verde | Pin que disparó | — | Hardware (IRQ) |
| `run()` | Atender la cola y ejecutar la orden | — | Nunca termina | `TaskRunner` |

### `InputEvents.__init__(app)`

- **Para qué existe:** dejar el objeto listo y enganchar las dos interrupciones.
- **Entradas:** `app`, la instancia de `App` (ver `app.py`).
- **Salidas:** el objeto recién creado.
- **Efectos secundarios:**
  - crea `self.flag` (`ThreadSafeFlag`), `self.pending = []`, `self.last_ms = {}`
    y `self.count = 0`;
  - configura **GP19** y **GP18** como entrada con `Pin.PULL_UP`;
  - instala dos ISR con `trigger=Pin.IRQ_FALLING`.
- **Errores:** `ValueError` si el pin no existe; en ese caso `App` no arranca y
  el `except` de `main.py` deja el relé abierto y reinicia.
- **Quién la usa:** `app.py`, al ensamblar el controlador.
- **Llamada real:** `InputEvents(app)`.

### `_isr(nombre)`

- **Para qué existe:** concentrar en un solo lugar el antirrebote y el encolado,
  para no duplicar la lógica en las dos ISR.
- **Entradas:** `nombre` (texto), `"estop"` o `"session"`.
- **Salidas:** ninguna.
- **Efectos:** puede escribir `self.last_ms[nombre]`, agregar a `self.pending` y
  activar `self.flag`. Nada más: no imprime, no reserva memoria grande, no
  espera.
- **Cálculo del rebote:**
  1. `ahora = time.ticks_ms()` → por ejemplo `151230`.
  2. `previo = self.last_ms.get(nombre, 0)` → `151100`.
  3. `ticks_diff(ahora, previo) = 130` ms.
  4. Como `130 < 250` (`DEBOUNCE_MS`), se descarta.
- **Por qué `ticks_diff` y no una resta normal:** el contador de milisegundos de
  MicroPython da la vuelta cada ~24.8 días; `ticks_diff` resta bien aunque haya
  pasado por cero.
- **Errores:** no lanza a propósito; un error dentro de una ISR puede colgar el
  chip.
- **Quién la usa:** `_isr_estop` y `_isr_session`.

### `_isr_estop(_pin)`

- **Para qué existe:** ser el callback de la IRQ del pulsador rojo.
- **Entradas:** el objeto `Pin` que disparó (MicroPython lo pasa solo). No se
  usa; de ahí el guion bajo.
- **Salidas:** ninguna. **Efectos:** delega en `_isr("estop")`.
- **Llamada real:** la hace el hardware, no el programa; equivale a
  `_isr_estop(btn_estop)`.

### `_isr_session(_pin)`

- **Para qué existe:** ser el callback de la IRQ del pulsador verde.
- **Entradas:** el `Pin` que disparó (ignorado).
- **Salidas:** ninguna. **Efectos:** delega en `_isr("session")`.
- **Llamada real:** la hace el hardware al apretar el botón verde.

### `run()`

- **Para qué existe:** atender los eventos **fuera** de la interrupción, donde sí
  se puede llamar a la FSM, al relé, a MQTT y al buzzer.
- **Entradas:** ninguna (usa `self.app`).
- **Salidas:** nunca devuelve; el `while True` es infinito.
- **Efectos por evento:**
  - `"estop"`:
    1. `app.cp.trip("parada de emergencia")` → `fault_reason` y `charge_kw = 0`;
       devuelve el resumen de la sesión o `None`.
    2. `app.relay.set(False)` → GP2 en 0, contactor abierto.
    3. `app.emit_event("estop", {"source": "boton"}, "critical")`.
    4. si había sesión, `app.emit_event("session_end", resumen)`.
    5. `app.control.apply_actuators()` resincroniza LED, servo, relé y alarma.
  - `"session"` con falla: `reset_fault(app.reading.get("temp_c"))` y emite
    `fault_reset` o `fault_reset_denied`.
  - `"session"` sin falla: `toggle_session()`; si cierra sesión emite
    `session_end`; si abre, `session_start` + beep de 2000 Hz/100 ms; si no
    puede, `session_denied` (nivel `warning`) + beep de 600 Hz/300 ms.
- **Errores:** no captura. Si algo lanza, `TaskRunner` lo registra como
  `"tarea entradas fallo: ..."` y la tarea muere; el resto del nodo sigue.
- **Quién la usa:** `app.py` → `self.tasks.run(self.inputs.run(), "entradas")`.
- **Llamada real:** `await self.flag.wait()` y, cuando hay eventos, el bucle de
  `run()` los vacía.

## 7. Hardware y protocolos

### Pines

| Pin | Nombre | Modo | Voltaje | Función |
|---|---|---|---|---|
| GP19 | `PIN_BTN_ESTOP` | Entrada con pull-up | 3.3 V | Pulsador rojo de parada de emergencia |
| GP18 | `PIN_BTN_SESSION` | Entrada con pull-up | 3.3 V | Pulsador verde de sesión |

### Cómo se lee un pulsador

1. En reposo el pin vale **1**: la resistencia interna de pull-up lo lleva a
   3.3 V.
2. Al apretar, el botón une el pin a **GND** y el pin pasa a **0**.
3. Ese cambio 1 → 0 es el **flanco de bajada** (`Pin.IRQ_FALLING`), y es lo que
   dispara la ISR.
4. Al soltar, el pin vuelve a 1. Ese flanco **no** se atiende: solo interesa el
   momento de apretar.

### Por qué `IRQ_FALLING` y no `IRQ_RISING`

Porque el botón está montado "activo en bajo". Si se cambiara a `IRQ_RISING`, el
evento se dispararía al **soltar**, y la parada de emergencia llegaría tarde.

### Tiempos

| Tiempo | Valor | Para qué |
|---|---|---|
| `DEBOUNCE_MS` | 250 ms | ventana durante la cual se ignoran pulsos repetidos |
| `BEEP_OK_MS` | 100 ms | duración del tono de confirmación |
| `BEEP_DENIED_MS` | 300 ms | duración del tono de rechazo |
| `SAMPLE_MS` | 1000 ms | el ciclo de control revisa la FSM una vez por segundo |

### Qué es una ISR y por qué es mínima

Una ISR interrumpe el programa en el punto exacto donde esté, incluso dentro del
driver del WiFi. Por eso:

- no puede imprimir (la consola puede tardar milisegundos);
- no puede reservar memoria grande (el recolector puede tardar y perder eventos);
- no puede esperar (`sleep`, `await`);
- debe terminar en microsegundos.

Lo único que hace `_isr()` son cuatro operaciones cortas: leer un reloj,
comparar, agregar un texto a una lista y llamar a `flag.set()`.

## 8. Errores y casos límite

| Caso | Qué ocurre | Cómo se recupera |
|---|---|---|
| Rebote del pulsador | dos flancos en pocos ms | el segundo se descarta si `ticks_diff < 250` |
| Pulsación doble intencional | dos eventos seguidos | si están a más de 250 ms, ambos se atienden |
| Mantener el botón apretado | un solo flanco de bajada | no hay repetición: hay que soltar y volver a apretar |
| Los dos botones a la vez | dos nombres en `pending` | `run()` los atiende en orden FIFO; el estop siempre gana por ser el primero en la práctica |
| Botón desconectado | el pull-up lo deja en 1 | no hay evento; el nodo no se entera |
| Botón pegado a GND | un flanco al arrancar, luego nada | el evento se atiende una vez; el resto del sistema sigue |
| Fallo térmico activo | `fault_reason` no vacío | el verde intenta `reset_fault`; si `temp_c >= 55 °C` se rechaza |
| `temp_c` es `None` (DHT22 caído) | `reset_fault(None)` | se permite el reset: no hay dato para prohibirlo |
| Verde sin vehículo | `request_start` devuelve `False` | evento `session_denied` + beep grave |
| Verde con sesión activa | `toggle_session` cierra | evento `session_end` + beep de OK |
| Tarea `entradas` muere | los botones dejan de responder | el nodo sigue; requiere reinicio para recuperar los botones |
| ISR dispara durante el arranque | la App aún no armó `run()` | `pending` guarda el evento y `flag` lo entrega cuando la tarea arranca |

## 9. Ejemplo narrado

El nodo está en `CHARGING`, sesión 3, con 3.25 kWh acumulados. Son las 09:14.

1. A las 09:14:32.100 el operario aprieta el botón rojo. El pin GP19 pasa de 1 a
   0 y se dispara `_isr_estop`.
2. `_isr("estop")` lee `ahora = 151230` ms y `previo = 0` (primera pulsación).
   `ticks_diff = 151230 >= 250`, así que apunta `last_ms["estop"] = 151230`,
   agrega `"estop"` a `pending` y toca la bandera.
3. `run()` estaba dormido en `flag.wait()`; despierta, saca `"estop"` con
   `pop(0)` e incrementa `count`.
4. `app.cp.trip("parada de emergencia")` termina la sesión y devuelve
   `{"session": 3, "kwh": 3.25, "duration_s": 1240, "cost": 0.585, "motivo":
   "parada de emergencia"}`.
5. `app.relay.set(False)` abre el contactor: GP2 pasa a 0 y el vehículo deja de
   cargar.
6. Se publican dos eventos: `estop` (nivel `critical`, con `source: "boton"`) y
   `session_end` (con el resumen). Ambos quedan en la flash y salen por MQTT con
   QoS 1.
7. `apply_actuators()` pone el LED en rojo parpadeante y la alarma del buzzer.
8. A las 09:14:32.180 (80 ms después) el contacto rebota y genera otro flanco.
   `ticks_diff = 80 < 250`, así que `_isr` lo descarta. **No** hay un segundo
   `estop`.
9. A las 09:15:10 el operario aprieta el verde. Como `fault_reason` sigue siendo
   `"parada de emergencia"`, `run()` llama `reset_fault(temp_c)`. Con
   `temp_c = 31.2`, menor que `TEMP_FAULT_C = 55`, devuelve
   `(True, "falla restablecida")` y se emite `fault_reset`; la FSM sale de
   `FAULT`.
10. A las 09:15:12, un segundo toque del verde. Ya no hay falla, así que
    `toggle_session()` intenta `request_start()`. Si no hay vehículo devuelve
    `(False, "no hay vehiculo en la plaza")`, se emite `session_denied` y suena
    el tono de 600 Hz durante 300 ms. Si lo hubiera, abriría la sesión 4,
    emitiría `session_start` y sonaría el OK de 2000 Hz/100 ms.

## 10. Preguntas frecuentes

**¿Por qué la ISR no llama directamente a `trip()`?**
Porque `trip()` toca la FSM y publica eventos, y eso puede tardar. Una ISR debe
durar microsegundos; si tarda, el chip pierde interrupciones (incluido el WiFi).

**¿Qué pasa si se aprietan los dos botones a la vez?**
Los dos nombres entran en `pending` y `run()` los atiende en orden de llegada.
En la práctica el estop se procesa igual y abre el relé; el verde encontrará la
FSM en `FAULT` y solo intentará el reset.

**¿Por qué 250 ms de antirrebote?**
Porque un contacto mecánico rebota 5–20 ms y una persona no pulsa dos veces
útiles en menos de un cuarto de segundo. Menos, un toque cuenta doble; más, hay
que esperar entre pulsaciones.

**¿El botón funciona si el WiFi está caído?**
Sí. Todo el camino es local: ISR → cola → FSM → relé. El evento se guarda en la
cola offline y se publica cuando vuelva el broker.

**¿Qué pasa si se mantiene apretado el botón rojo?**
Solo se atiende el primer flanco. Para volver a disparar hay que soltar y
apretar de nuevo. Si se quedó pegado a GND, el pin permanece en 0 y no genera
más eventos.

**¿Se puede resetear una falla con el botón si hace calor?**
No. `reset_fault` compara la temperatura con `TEMP_FAULT_C` (55 °C) y devuelve
`"temperatura aun alta"`; se emite `fault_reset_denied`.

**¿Por qué `count` no se reinicia con cada sesión?**
Porque es un contador de diagnóstico: el latido de red lo imprime como `irq=` y
sirve para saber si los botones están vivos desde el arranque.
