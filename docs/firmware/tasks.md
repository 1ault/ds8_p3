# Módulo `tasks.py` — el pizarrón de encargos

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí, con analogía y un valor real del proyecto.
> Archivo comentado: [`firmware/tasks.py`](../../firmware/tasks.py)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes y valores fijos](#5-constantes-y-valores-fijos)
6. [Clase `TaskRunner` y métodos](#6-clase-taskrunner-y-métodos)
7. [Hardware y protocolos](#7-hardware-y-protocolos)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

El nodo hace varias cosas "a la vez": el LED parpadea, el buzzer suena, la red
reconecta, las entradas esperan un pulsador y cada 5 s se publica telemetría.
En asyncio eso se hace lanzando **corrutinas** con `asyncio.create_task(...)`.

El problema es que `create_task` es **fuego y olvido**: devuelve una `Task`, y
si nadie la guarda, ocurren dos cosas malas:

1. El recolector de basura puede eliminarla antes de que termine.
2. Si la corrutina falla, la excepción queda dentro de la tarea y **nadie la
   ve**: el beep no suena, la publicación no sale y el nodo sigue como si nada.

`TaskRunner` resuelve las dos: envuelve la corrutina en un método que captura
la excepción y la escribe en el log, y guarda la `Task` en una lista para
mantenerla viva y poder cancelarla al apagar.

- **Qué recibe:** una corrutina ya creada y un nombre (`"buzzer"`, `"red"`).
- **Qué devuelve:** el objeto `Task` (se puede esperar o cancelar aparte).
- **Quién lo usa:** `app.py` (LED, buzzer, entradas, red, latido, publicar),
  `commands.py` (cada comando y sus beeps) e `inputs.py` (beeps).
- **Qué pasa si falla una corrutina:** se imprime
  `[ev] tarea buzzer fallo: <motivo>` y el nodo continúa. No se reinicia.

## 2. Analogía cotidiana

Es el **pizarrón de encargos** de una oficina. En vez de gritar una orden y
olvidarse, se anota en el pizarrón (la lista `_tareas`), se le pone nombre
(`"buzzer"`, `"red"`) y, si algo sale mal, se deja constancia en el libro de
novedades (el `log`). Al cerrar la oficina se borra el pizarrón y se avisa a
todos que paren (`cancelar()`).

El detalle de la **referencia** es como la ficha del encargo: si nadie la
tiene, el encargo desaparece de la mesa. La lista `_tareas` es esa ficha.

## 3. Glosario

| Término | Definición | Analogía | Ejemplo del proyecto |
|---|---|---|---|
| `asyncio` | Tareas cooperativas sin hilos, se turnan en cada `await` | Mozo atendiendo varias mesas | 5 tareas de fondo |
| Corrutina | Función que puede pausarse (`async def`) | Receta que se deja a medias | `app.buzzer.beep(...)` |
| Tarea (`Task`) | Corrutina ya puesta en marcha | Encargo ya anotado | lo que devuelve `run()` |
| `create_task` | Pide al bucle de eventos arrancar la corrutina | Tocar el timbre para empezar | dentro de `run()` |
| Fuego y olvido | Lanzar sin guardar referencia ni mirar el resultado | Gritar una orden y irse | lo que había antes |
| Referencia | Variable que mantiene vivo un objeto | Ficha del encargo | `self._tareas` |
| Recolector de basura | Borra objetos que nadie referencia | Personal de limpieza | puede llevarse la `Task` |
| Excepción | Aviso de error que corta el flujo | Alarma que obliga a atender | pin del buzzer inválido |
| `CancelledError` | Excepción que avisa "te cancelaron" | Orden de alto el fuego | al apagar el nodo |
| `cancel()` | Pide a la tarea que se detenga en su próximo `await` | Avisar "terminá lo que estás haciendo" | `cancelar()` |
| `done()` | `True` si la tarea ya terminó | Casillero marcado "listo" | limpieza de la lista |
| `await` | Espera sin bloquear el resto | Esperar el microondas sin dejar de cocinar | `await corrutina` |
| `%s` | Formato de texto | Rellenar con letras | `"tarea %s fallo: %s"` |
| `log` | Función de `utils.py` con prefijo `[ev]` | Libro de novedades | `"tarea red fallo: ..."` |

## 4. Diagrama de flujo

```text
app.tasks.run(app.buzzer.beep(2000, 100), "buzzer")
        |
        v
TaskRunner.run(corrutina, "buzzer")
        |
        +--> _tareas = [t for t in _tareas if not t.done()]
        |        (borra del pizarrón los encargos ya terminados)
        |
        +--> tarea = asyncio.create_task(_envolver(corrutina, "buzzer"))
        |
        +--> _tareas.append(tarea)
        |
        +--> return tarea
                 |
                 v
        _envolver: await corrutina
                 |
        +--------+---------+---------------------+
        |                  |                     |
     termina bien      falla (Exception)     la cancelan
        |                  |                     |
   no imprime nada     log("tarea buzzer      raise CancelledError
                         fallo: ...")          (sigue subiendo)
        |                  |                     |
        +--------+---------+---------------------+
                 |
                 v
        run() del TaskRunner ya terminó: la Task queda done()
        y el próximo run() la borra del pizarrón


Apagado ordenado:
app.tasks.cancelar()
        |
        +--> for tarea in _tareas: tarea.cancel()
        +--> _tareas = []
                 |
                 v
        cada corrutina despierta con CancelledError en su await
        (_envolver lo re-lanza: la cancelación se respeta)
```

## 5. Constantes y valores fijos

`tasks.py` no define constantes de módulo. Sus "valores fijos" son nombres y
comportamientos:

| Valor fijo | Dónde | Por qué | Qué pasa si se cambia |
|---|---|---|---|
| `"tarea %s fallo: %s"` | `_envolver` | formato legible y filtrable en consola | los filtros de log dejan de encontrarlo |
| `self._tareas` | lista del constructor | da referencia y permite cancelar | sin lista vuelve el fuego y olvido |
| `.done()` | limpieza de `run` | descarta tareas terminadas | la lista crecería sin límite |
| `async def` | `_envolver` y las corrutinas | permite pausarse en `await` | una función normal bloquearía el bucle |

## 6. Clase `TaskRunner` y métodos

### Tabla resumen

| Elemento | Para qué | Entradas | Salidas | Quién lo usa |
|---|---|---|---|---|
| `__init__(log)` | guardar el logger y la lista | función `log` | — | `App.__init__` |
| `run(corrutina, nombre)` | lanzar y registrar una corrutina | corrutina, nombre | `Task` | `app`, `commands`, `inputs` |
| `_envolver(corrutina, nombre)` | capturar y registrar errores | corrutina, nombre | — | `run()` |
| `cancelar()` | detener todas las tareas | — | — | `App` al apagar |

### `__init__(log)`

- **Para qué existe:** dejar listo el registro de tareas antes de que cualquier
  módulo lance trabajo.
- **Entradas:** `log`, una función que recibe un texto y lo imprime. Ejemplo:
  `utils.log`. Se pasa como parámetro (en vez de importarla) para poder
  sustituirla en las pruebas.
- **Salidas:** ninguna (constructor).
- **Efectos secundarios:** crea la lista vacía `_tareas`. No lanza tareas.
- **Errores:** ninguno.
- **Quién lo usa:** `App.__init__`, con `self.tasks = TaskRunner(log)`.
- **Llamada real:** `TaskRunner(log)`.

### `run(corrutina, nombre)`

- **Para qué existe:** lanzar una corrutina de fondo **sin perder su error ni
  su referencia**.
- **Entradas:**
  - `corrutina`: objeto *awaitable* ya creado, **no** una función. Ejemplo:
    `app.buzzer.beep(cfg.BEEP_OK_HZ, cfg.BEEP_OK_MS)`.
  - `nombre`: etiqueta corta para el log. Ejemplos: `"buzzer"`, `"red"`,
    `"publicar"`, `"comando"`, `"latido"`.
- **Salidas:** la `Task` creada.
- **Efectos secundarios:** arranca la corrutina en el bucle de eventos, limpia
  la lista de tareas terminadas y agrega la nueva.
- **Errores:** no propaga los de la corrutina (los maneja `_envolver`). Si el
  argumento no es *awaitable*, `create_task` lanza `TypeError` y ese error sí
  sube.
- **Quién lo usa:** `app.py` (`led`, `buzzer`, `entradas`, `red`, `latido`,
  `publicar`), `commands.py` (`comando` y beeps) e `inputs.py` (beeps).
- **Llamada real:** `app.tasks.run(app.network.heartbeat(), "latido")`.

### `_envolver(corrutina, nombre)`

- **Para qué existe:** centralizar el manejo de errores de todas las tareas de
  fondo en un solo lugar.
- **Entradas:** la corrutina original y el nombre para el log.
- **Salidas:** ninguna.
- **Efectos secundarios:** si la corrutina falla, imprime
  `[ev] tarea <nombre> fallo: <excepción>`; si termina bien, no imprime nada.
- **Errores:**
  - `asyncio.CancelledError`: se **re-lanza**. Cancelar no es una falla: es una
    orden de parada y el bucle de eventos necesita saberlo.
  - Cualquier otra `Exception`: se registra y se descarta.
  - No atrapa `KeyboardInterrupt` ni `SystemExit` (por eso usa
    `except Exception` y no `except:`), que deben seguir su curso.
- **Quién lo usa:** solo `run()`, a través de `create_task`.
- **Llamada real:** no se llama a mano.

### `cancelar()`

- **Para qué existe:** apagar el nodo de forma ordenada, sin dejar tareas
  escribiendo en la flash o en el socket mientras se cierra.
- **Entradas:** ninguna.
- **Salidas:** ninguna.
- **Efectos secundarios:** llama `cancel()` a cada `Task` y vacía la lista. Las
  tareas se detienen en su próximo `await`; las que duermen despiertan con
  `CancelledError`.
- **Errores:** no lanza; cancelar una tarea ya terminada es inocuo.
- **Quién lo usa:** `App` al cerrar.
- **Llamada real:** `app.tasks.cancelar()`.

## 7. Hardware y protocolos

`tasks.py` no toca pines directamente, pero es el que hace posible que el
hardware funcione "en paralelo" con la red:

| Tarea típica | Nombre | Qué hardware o protocolo usa | Duración |
|---|---|---|---|
| `led.run()` | `"led"` | PWM de GP22/GP21/GP20 | infinita |
| `buzzer.run()` | `"buzzer"` | PWM de GP6 | infinita |
| `inputs.run()` | `"entradas"` | IRQ de GP18/GP19 | infinita |
| `network.run()` | `"red"` | WiFi, NTP, MQTT | infinita |
| `heartbeat()` | `"latido"` | consola y `gc` | infinita |
| `_safe_publish(...)` | `"publicar"` | socket MQTT | segundos |

El **bucle de eventos** de asyncio es el que reparte el tiempo: cada `await`
(por ejemplo, `await asyncio.sleep(0.25)`) es una oportunidad para que otra
tarea corra. Por eso una tarea lenta no debe hacer bucles largos sin `await`.

## 8. Errores y casos límite

| Caso | Qué ocurre | Cómo se recupera |
|---|---|---|
| La corrutina falla | `_envolver` imprime el error | la tarea termina; el nodo sigue |
| Cancelan la tarea | `CancelledError` se re-lanza | la tarea queda cancelada, sin log de error |
| `run()` recibe una función, no una corrutina | `TypeError` de `create_task` | error de programación: se ve en el log de la tarea que lo lanzó |
| Nadie guarda la `Task` | el recolector puede eliminarla | `_tareas` la mantiene viva |
| Se lanzan 1000 publicaciones | la lista crece hasta que terminan | `run()` limpia las `done()` en cada llamada |
| Tarea infinita (`led.run`) | nunca queda `done()` | ocupa un lugar fijo en la lista; es esperado |
| `cancelar()` dos veces | la segunda no hace nada | lista ya vacía |
| Excepción en el propio `log` | sube desde `_envolver` | la registra el bucle de eventos de asyncio |
| Tarea que bloquea sin `await` | congela a las demás | regla del proyecto: siempre `await` en los bucles |

## 9. Ejemplo narrado

El usuario inicia una sesión y el nodo confirma con un beep.

1. `commands.py` ejecuta
   `app.tasks.run(app.buzzer.beep(cfg.BEEP_OK_HZ, cfg.BEEP_OK_MS), "buzzer")`.
2. `run()` recorre `_tareas`: había 6 tareas (5 infinitas y una publicación ya
   terminada). La publicación se descarta y quedan 5.
3. `create_task(_envolver(corrutina, "buzzer"))` arranca el beep y devuelve la
   `Task`; se agrega a la lista: ahora hay 6.
4. A los 100 ms el beep de 2000 Hz termina. La `Task` queda `done()`.
5. En la siguiente llamada a `run()` (por ejemplo, una publicación), la lista
   se limpia y vuelve a 5.
6. Si el pin del buzzer estuviera mal configurado, `_envolver` imprimiría
   `[ev] tarea buzzer fallo: ...` y la lista quedaría igual de limpia. El nodo
   sigue cargando.

Apagado: `app.tasks.cancelar()` recorre las 5 tareas infinitas, llama
`cancel()` y vacía la lista. Cada `while True` despierta en su `await` con
`CancelledError`, `_envolver` lo re-lanza y la tarea termina sin escribir nada
más en la flash.

## 10. Preguntas frecuentes

**¿Por qué no usar `await` directo en vez de `create_task`?**
Porque `await` esperaría a que la tarea termine y el resto del nodo quedaría
congelado. `run()` lanza y devuelve el control.

**¿Qué diferencia hay entre `run()` y `asyncio.create_task()`?**
Que `run()` guarda la referencia, le pone nombre y captura el error. Es
`create_task` con cinturón y tiradores.

**¿Por qué `_tareas` no crece sin límite?**
Porque en cada `run()` se descartan las tareas con `done() == True`. Solo las
infinitas (5) permanecen.

**¿Qué pasa si una tarea tarda más que su período?**
No se solapan: cada `run()` crea una tarea nueva, pero la anterior sigue viva
si no terminó. Por eso las publicaciones son cortas y hay tiempo de espera.

**¿Por qué `CancelledError` no se registra como fallo?**
Porque cancelar es una orden normal al apagar, no un error. Registrarlo
llenaría el log de falsos positivos.

**¿Se puede usar `TaskRunner` fuera del nodo?**
Sí: solo necesita una función de log. Es fácil de probar con una lista que
acumule los mensajes en vez de imprimirlos.

**¿Quién cancela las tareas del cliente MQTT?**
`MqttClient.cerrar()`, con su propio `cancel()`. `TaskRunner` cancela las del
nodo (LED, red, latido...), no las internas del cliente.
