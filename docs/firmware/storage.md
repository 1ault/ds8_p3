# Módulo `storage.py` — el archivero de la flash

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí, con analogía y un valor real del proyecto.
> Archivo comentado: [`firmware/storage.py`](../../firmware/storage.py)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes](#5-constantes)
6. [Clase `LocalStore` y funciones](#6-clase-localstore-y-funciones)
7. [Hardware y protocolos](#7-hardware-y-protocolos)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

La nube no siempre está: el WiFi se cae, el broker no responde, alguien
desenchufa el router. Y la flash se puede llenar o quedar a medias si se corta
la luz justo cuando se escribe.

`storage.py` concentra **todo** el acceso a los archivos de la Pico para que
ningún otro módulo tenga que decidir dónde guardar, cuándo rotar ni cómo
escribir sin corromper. Maneja cuatro archivos en `/data`:

| Archivo | Contenido | Quién escribe | Quién lee |
|---|---|---|---|
| `lecturas.csv` | una fila por muestra (12 columnas) | `append_reading` | `last_readings` |
| `eventos.jsonl` | eventos y comandos, un JSON por línea | `log_event` | `last_events` |
| `pendientes.jsonl` | mensajes MQTT no entregados (store-and-forward) | `enqueue` | `take_queue` |
| `estado.json` | contadores persistentes (seq, kWh, sesión, ajustes) | `save_state` | `load_state` |

- **Qué recibe:** diccionarios ya armados por `app.py` (`r`, `registro`,
  `estado`) o pares tópico/payload (`enqueue`).
- **Qué devuelve:** `True`/`False` en las escrituras y listas/diccionarios en
  las lecturas.
- **Quién lo usa:** `app.py` (todo), `commands.py` (`last_readings`,
  `last_events`, `stats` para el comando `history`) y `network_runner.py`
  (`take_queue`, `enqueue`).
- **Qué pasa si falla:** cada método de escritura atrapa `OSError`, suma 1 a
  `self.errors` y devuelve `False`. El nodo sigue operando: la nube tiene la
  copia principal y la flash es solo respaldo.

## 2. Analogía cotidiana

Es el **archivero de una oficina**: un cuaderno de planilla (CSV) donde se
anota una línea cada 10 s, una carpeta de novedades (eventos), una bandeja de
"salida" con cartas que no se pudieron entregar (cola) y una ficha con los
totales que hay que conservar (estado). Cuando el cuaderno se llena, se archiva
el tomo viejo y se empieza uno nuevo (rotación). Y para no escribir la ficha a
medias si se corta la luz, primero se escribe en un borrador y después se
cambia la hoja de un solo movimiento (renombrado atómico).

## 3. Glosario

| Término | Definición | Analogía | Ejemplo del proyecto |
|---|---|---|---|
| Flash | Memoria que conserva datos sin energía | Cuaderno que no se borra | 2 MB en la Pico |
| LittleFS | Sistema de archivos de MicroPython, resistente a cortes | Archivero a prueba de apagones | `/data/estado.json` |
| Archivo / ruta | Nombre y ubicación | Cajón rotulado | `/data/lecturas.csv` |
| CSV | Valores separados por comas, una fila por línea | Planilla simple | 12 columnas |
| JSON | Texto con llaves y valores | Ficha con campos | `{"seq": 42}` |
| JSONL | Un JSON por línea | Carpeta de fichas | `eventos.jsonl` |
| Rotación | Archivar el viejo y empezar otro | Cambiar de tomo | `lecturas.1.csv` |
| Escritura atómica | Escribir en temporal y renombrar | Borrador y hoja final | `estado.json.tmp` |
| `os.rename` | Renombrar/mover un archivo | Cambiar la etiqueta del cajón | temporal → definitivo |
| `os.stat` | Datos de un archivo | Ficha del cajón | `[6]` = tamaño |
| `os.statvfs` | Datos del sistema de archivos | Cuánto espacio queda en el archivero | `st[0]*st[3]` |
| `os.mkdir` | Crear carpeta | Abrir un cajón nuevo | `/data` |
| `os.remove` | Borrar archivo | Tirar el tomo viejo | `lecturas.1.csv` |
| Cola FIFO | Primero en entrar, primero en salir | Fila del banco | `pendientes.jsonl` |
| Store-and-forward | Guardar sin red y reenviar al volver | Cajón de cartas pendientes | `enqueue`/`take_queue` |
| `OSError` | Error del sistema operativo | "No hay lugar" o "no existe" | flash llena |
| `ValueError` | Contenido inválido | Ficha ilegible | JSON roto |
| `%d` | Formato entero | Números sin decimales | `seq` |
| `%s` | Formato texto (acepta `None`) | Letras; `None` → `"None"` | `temp_c` |
| `%.2f` | Float con 2 decimales | Dos cifras después de la coma | `4.87` |
| `%.3f` | Float con 3 decimales | Tres cifras | `3.250` kWh |
| KiB | 1024 bytes | Un bloque de cuaderno | 24 KiB = 24 576 |

## 4. Diagrama de flujo

```text
App._log_local() cada 10 s
        |
        v
append_reading(r)
        |
        +--> ¿tamaño(lecturas.csv) > 24576? --sí--> borrar lecturas.1.csv
        |                                            renombrar lecturas.csv
        |                                            a lecturas.1.csv
        +--> ¿existe lecturas.csv? --no--> escribir CSV_HEADER
        |
        +--> escribir "12,1714560000,2026-05-01T08:00:00,4.87,...,3.250\n"
        +--> True
        |
        +-- OSError --> errors += 1 --> False


App._save_state()  (arranque, cada 10 s y tras cada comando)
        |
        v
save_state(estado)
        |
        +--> escribir estado.json.tmp con el JSON completo
        +--> os.rename(estado.json.tmp, estado.json)   [atómico]
        +--> True
        |
        +-- OSError --> errors += 1 --> False


App.publish() sin MQTT
        |
        v
enqueue(topic, payload)
        |
        +--> ¿queue_len() >= 200? --sí--> False (se descarta lo nuevo)
        +--> agregar {"t": topic, "p": payload} a pendientes.jsonl
        +--> True


network_runner.flush_queue()
        |
        v
take_queue()
        |
        +--> ¿existe pendientes.jsonl? --no--> []
        +--> renombrar a pendientes.jsonl.sending
        +--> leer líneas y convertirlas a dicts
        +--> borrar .sending
        +--> lista de mensajes (la cola queda vacía)


commands.py (comando history)
        |
        +--> last_readings(5)  -> últimas 5 filas del CSV (sin cabecera)
        +--> last_events(5)    -> últimos 5 eventos como dicts
        +--> stats()           -> bytes, cola, libre, errores
```

## 5. Constantes

`storage.py` no define constantes propias: todas vienen de `config.py` o son
argumentos con valor por defecto.

| Constante | Valor | Unidad | Por qué ese valor / rango | Si se cambia |
|---|---|---|---|---|
| `DATA_DIR` | `"/data"` | ruta | carpeta escribible de la flash | hay que crearla o el primer arranque la crea |
| `DATA_CSV` | `"lecturas.csv"` | — | nombre del CSV activo | el backend busca otro nombre |
| `DATA_CSV_OLD` | `"lecturas.1.csv"` | — | tomo rotado | idem |
| `DATA_EVENTS` | `"eventos.jsonl"` | — | eventos, un JSON por línea | idem |
| `DATA_QUEUE` | `"pendientes.jsonl"` | — | cola store-and-forward | idem |
| `DATA_STATE` | `"estado.json"` | — | contadores persistentes | se pierden los contadores |
| `LOG_MAX_BYTES` | `24 * 1024` = **24 576** | bytes | 24 KiB: rotación razonable sin llenar la flash | más chico: rota cada pocos minutos |
| `LOG_KEEP_LINES` | `100` | líneas | al recortar eventos se conservan las recientes | se pierde historia |
| `QUEUE_MAX_LINES` | `200` | líneas | tope de mensajes offline (rango 10..1000) | menos: se descarta telemetría |
| `CSV_HEADER` | 12 columnas + `\n` | — | nombres y unidades de cada columna | el CSV queda sin cabecera |
| `base` | `"/data"` | ruta | argumento del constructor | — |
| `n=10` | `10` | filas | valor por defecto de `last_readings`/`last_events` | devuelve más o menos historial |

**Las 12 columnas del CSV** (en el orden exacto del formato):

| # | Columna | Formato | Unidad | Ejemplo |
|---|---|---|---|---|
| 1 | `seq` | `%d` | contador | `12` |
| 2 | `ts_ms` | `%d` | ms desde 1970 | `1714560000` |
| 3 | `iso` | `%s` | fecha ISO-8601 | `2026-05-01T08:00:00` |
| 4 | `pv_kw` | `%.2f` | kW | `4.87` |
| 5 | `load_kw` | `%.2f` | kW | `3.42` |
| 6 | `charge_kw` | `%.2f` | kW | `1.45` |
| 7 | `grid_kw` | `%.2f` | kW (negativo = exporta) | `0.00` |
| 8 | `temp_c` | `%s` | °C (o `None`) | `28.5` |
| 9 | `hum_pct` | `%s` | % (o `None`) | `48.0` |
| 10 | `dist_cm` | `%s` | cm (o `None`) | `34.2` |
| 11 | `state` | `%s` | estado FSM | `CHARGING` |
| 12 | `session_kwh` | `%.3f` | kWh | `3.250` |

El formato completo del código es
`"%d,%d,%s,%.2f,%.2f,%.2f,%.2f,%s,%s,%s,%s,%.3f\n"` — contar los specifiers
confirma que son 12 columnas.

## 6. Clase `LocalStore` y funciones

### Tabla resumen

| Elemento | Para qué | Entradas | Salidas | Quién la usa |
|---|---|---|---|---|
| `_exists(path)` | saber si existe una ruta | ruta | `True`/`False` | `__init__`, `append_reading`, `take_queue` |
| `_size(path)` | tamaño en bytes | ruta | `int` (0 si no existe) | `append_reading`, `log_event`, `stats` |
| `LocalStore.__init__` | configurar rutas y crear `/data` | base, máx bytes, máx cola | — | `App.__init__` |
| `load_state()` | leer contadores | — | `dict` | `App.__init__` |
| `save_state(estado)` | guardar contadores (atómico) | `dict` | `bool` | `App._save_state` |
| `append_reading(r)` | agregar una fila al CSV | `dict` de 12 claves | `bool` | `App._log_local` |
| `last_readings(n)` | últimas filas del CSV | `n` | `list[str]` | `commands.history` |
| `log_event(registro)` | agregar evento JSONL | `dict` | `bool` | `App.emit_event`, `commands` |
| `last_events(n)` | últimos eventos | `n` | `list[dict]` | `commands.history` |
| `enqueue(topic, payload)` | guardar mensaje offline | tópico, payload | `bool` | `App.publish`, `flush_queue` |
| `queue_len()` | contar pendientes | — | `int` | `enqueue`, `app`, latido |
| `take_queue()` | extraer y vaciar la cola | — | `list[dict]` | `flush_queue` |
| `_tail(path, n, skip_header)` | últimas `n` líneas de un archivo | ruta, `n`, flag | `list[str]` | `last_readings`, `last_events`, `log_event` |
| `stats()` | resumen de uso de flash | — | `dict` | `commands.history` |

### `_exists(path)`

- **Para qué existe:** preguntar "¿existe este archivo?" sin que el programa
  falle cuando no existe (lo normal en el primer arranque).
- **Entradas:** `path` (`str`), ruta absoluta. Ejemplo: `"/data/estado.json"`.
- **Salidas:** `True` si existe, `False` si no.
- **Efectos:** consulta el sistema de archivos; no escribe.
- **Errores:** no lanza; `OSError` se convierte en `False`.
- **Quién la usa:** `__init__` (crear `/data`), `append_reading` (rotación) y
  `take_queue` (saber si hay pendientes).
- **Llamada real:** `_exists("/data")` → `True`.

### `_size(path)`

- **Para qué existe:** saber cuánto pesa un archivo para decidir si hay que
  rotarlo, sin abrirlo.
- **Entradas:** `path` (`str`). Ejemplo: `"/data/lecturas.csv"`.
- **Salidas:** `int` ≥ 0 en bytes; `0` si el archivo no existe. Ejemplo:
  `24580`.
- **Efectos:** consulta `os.stat`.
- **Errores:** no lanza; un archivo ausente "pesa" 0.
- **Quién la usa:** `append_reading`, `log_event` y `stats`.
- **Llamada real:** `_size("/data/eventos.jsonl")` → `2140`.
- **Detalle:** `os.stat(path)` devuelve una tupla; la posición `[6]` es
  `st_size`, el tamaño en bytes.

### `LocalStore.__init__(base, max_bytes, queue_max)`

- **Para qué existe:** guardar la configuración y dejar las cuatro rutas
  armadas una sola vez.
- **Entradas:**
  - `base`: carpeta de datos. Ejemplo: `"/data"`.
  - `max_bytes`: tope antes de rotar. Ejemplo: `24576`.
  - `queue_max`: tope de la cola. Ejemplo: `200`.
- **Salidas:** ninguna (constructor).
- **Efectos:** crea `/data` con `os.mkdir` si no existe; inicializa
  `self.errors = 0` y las rutas `f_csv`, `f_events`, `f_queue`, `f_state`.
- **Errores:** si `os.mkdir` falla (flash llena o ruta inválida), el `OSError`
  sube y `main.py` lo trata como fallo fatal.
- **Quién la usa:** `App.__init__`:
  `LocalStore(cfg.DATA_DIR, cfg.LOG_MAX_BYTES, cfg.QUEUE_MAX_LINES)`.
- **Llamada real:** `LocalStore("/data", 24576, 200)`.

### `load_state()`

- **Para qué existe:** recuperar los contadores que deben sobrevivir a un
  reinicio: número de secuencia, energía total, sesión, arranques y ajustes.
- **Entradas:** ninguna.
- **Salidas:** `dict`. Si el archivo es válido, su contenido; si no, el estado
  de fábrica `{"seq": 0, "total_kwh": 0.0, "session_id": 0, "boots": 0,
  "settings": {}}`.
- **Efectos:** lee flash; no modifica.
- **Errores:** no lanza. `OSError` (archivo ausente) y `ValueError` (JSON roto)
  devuelven el estado de fábrica.
- **Quién la usa:** `App.__init__` (`self.persist = self.store.load_state()`).
- **Llamada real:** `store.load_state()` →
  `{"seq": 42, "boots": 3, "total_kwh": 12.5, "session_id": 3, "settings": {}}`.

### `save_state(estado)`

- **Para qué existe:** guardar los contadores **sin riesgo de dejarlos a
  medias** si se corta la energía.
- **Entradas:** `estado` (`dict` serializable). Ejemplo:
  `{"seq": 42, "total_kwh": 3.25, "session_id": 3, "boots": 3, "settings": {}}`.
- **Salidas:** `True` si se guardó; `False` si falló.
- **Efectos:** escribe `estado.json.tmp`, lo cierra (flush) y lo renombra a
  `estado.json`. El renombrado es atómico en LittleFS.
- **Errores:** `OSError` → `self.errors += 1` y `False`.
- **Quién la usa:** `App._save_state()`, desde el arranque, cada `LOG_S` y tras
  cada comando.
- **Llamada real:** `store.save_state(app.persist)` → `True`.

### `append_reading(r)`

- **Para qué existe:** dejar una muestra en el CSV histórico, rotando el
  archivo cuando está lleno.
- **Entradas:** `r` (`dict`) con las 12 claves de la tabla de columnas.
  Ejemplo: `{"seq": 12, "ts_ms": 1714560000,
  "iso": "2026-05-01T08:00:00", "pv_kw": 4.87, "load_kw": 3.42,
  "charge_kw": 1.45, "grid_kw": 0.0, "temp_c": 28.5, "hum_pct": 48.0,
  "dist_cm": 34.2, "state": "CHARGING", "session_kwh": 3.25}`.
- **Salidas:** `True` si se escribió; `False` si falló.
- **Efectos:** puede borrar `lecturas.1.csv`, renombrar `lecturas.csv` a
  `lecturas.1.csv` y agregar una línea (con cabecera si el archivo es nuevo).
- **Errores:** `OSError` → `self.errors += 1` y `False`. Un `KeyError` en `r`
  no se atrapa: sería un error de programación.
- **Quién la usa:** `App._log_local()` cada `LOG_S` (10 s).
- **Llamada real:** `store.append_reading(fila)` → `True`.
- **Detalle fino:** `nuevo` se calcula **antes** de abrir el archivo; tras una
  rotación el archivo no existe, así que el nuevo recibe la cabecera.

### `last_readings(n)`

- **Para qué existe:** devolver historial local para el comando `history`, sin
  depender de la nube.
- **Entradas:** `n` (int), 10 por defecto. Ejemplo: `5`.
- **Salidas:** `list[str]` con las últimas `n` filas **sin cabecera**, de la más
  vieja a la más nueva; `[]` si no hay archivo.
- **Efectos:** solo lectura.
- **Errores:** no lanza (los `OSError` los absorbe `_tail`).
- **Quién la usa:** `commands.py`, comando `history`, campo `"readings"`.
- **Llamada real:** `store.last_readings(5)` → 5 líneas de texto.

### `log_event(registro)`

- **Para qué existe:** dejar constancia de eventos y comandos en la flash, con
  un JSON por línea, y recortar el archivo cuando crece.
- **Entradas:** `registro` (`dict`). Ejemplo:
  `{"type": "state", "level": "info", "data": {"to": "CHARGING"},
  "seq": 42, "ts_ms": 1714560000, "iso": "2026-05-01T08:00:00"}`.
- **Salidas:** `True` si se escribió; `False` si falló.
- **Efectos:** agrega una línea a `eventos.jsonl`; si supera `max_bytes`,
  conserva solo las últimas `LOG_KEEP_LINES` (100) líneas, reescribiendo el
  archivo.
- **Errores:** `OSError` → `self.errors += 1` y `False`.
- **Quién la usa:** `App.emit_event()` y `commands.py` (registro de comandos).
- **Llamada real:** `store.log_event(reg)` → `True`.

### `last_events(n)`

- **Para qué existe:** devolver los últimos eventos ya convertidos a `dict`,
  listos para publicar o mostrar.
- **Entradas:** `n` (int), 10 por defecto.
- **Salidas:** `list[dict]`, de más viejo a más nuevo; `[]` si no hay archivo.
- **Efectos:** solo lectura.
- **Errores:** puede lanzar `ValueError` si una línea no es JSON válido
  (archivo corrupto). No lo atrapa: el comando `history` corre dentro de una
  tarea y `TaskRunner` registra el fallo.
- **Quién la usa:** `commands.py`, comando `history`, campo `"events"`.
- **Llamada real:** `store.last_events(5)` → 5 dicts.

### `enqueue(topic, payload)`

- **Para qué existe:** guardar un mensaje MQTT que no se pudo entregar, para
  reenviarlo al reconectar (store-and-forward).
- **Entradas:** `topic` (`str`, tópico destino) y `payload` (`str`, JSON ya
  serializado). Ejemplo:
  `enqueue("ds8/evcharge/ev01/events", '{"type": "fault", "seq": 43}')`.
- **Salidas:** `True` si se guardó; `False` si la cola está llena o la flash
  falló.
- **Efectos:** agrega `{"t": topic, "p": payload}` a `pendientes.jsonl`.
- **Errores:** `OSError` → `self.errors += 1` y `False`.
- **Quién la usa:** `App.publish()` cuando no hay MQTT y
  `network_runner.flush_queue()` para devolver lo no enviado.
- **Llamada real:** `store.enqueue(cfg.T_EVENTS, datos)` → `True`.
- **Detalle fino:** al llegar a 200 líneas se descarta lo **nuevo**
  (`return False`), no lo viejo: es preferible perder telemetría reciente antes
  que llenar la flash.

### `queue_len()`

- **Para qué existe:** contar pendientes sin cargar el archivo entero en RAM.
- **Entradas:** ninguna.
- **Salidas:** `int` ≥ 0 (0 si no hay archivo). Ejemplo: `3`.
- **Efectos:** lee flash.
- **Errores:** no lanza; archivo ausente = cola vacía.
- **Quién la usa:** `enqueue` (tope), `app.py` (campo `queue` de la
  telemetría) y el latido de `network_runner`.
- **Llamada real:** `store.queue_len()` → `3`.

### `take_queue()`

- **Para qué existe:** sacar el lote completo de pendientes de una vez, en
  orden, dejando la cola vacía.
- **Entradas:** ninguna.
- **Salidas:** `list[dict]` `[{"t": ..., "p": ...}, ...]`; `[]` si no había
  nada o si falló.
- **Efectos:** renombra `pendientes.jsonl` a `pendientes.jsonl.sending`, lo lee
  y lo borra. Lo que llegue mientras tanto se escribe en un
  `pendientes.jsonl` nuevo.
- **Errores:** `OSError` o `ValueError` (línea con JSON roto) →
  `self.errors += 1` y `[]`. El lote se pierde, pero la cola no queda trabada
  reintentando el mismo mensaje inválido.
- **Quién la usa:** `network_runner.flush_queue()`.
- **Llamada real:** `store.take_queue()` → `[{"t": "...", "p": "..."}]`.

### `_tail(path, n, skip_header)`

- **Para qué existe:** leer las últimas `n` líneas de un archivo de texto sin
  repetir código en tres métodos.
- **Entradas:** `path` (`str`), `n` (`int`) y `skip_header` (`bool`): descarta
  la primera línea si empieza con `"seq,"`.
- **Salidas:** `list[str]` sin el `\n` final, de más vieja a más nueva; `[]` si
  el archivo no existe.
- **Efectos:** lee el archivo entero a RAM (es chico: como máximo 24 KiB).
- **Errores:** no lanza; `OSError` → `[]`.
- **Quién la usa:** `last_readings`, `last_events` y `log_event`.
- **Llamada real:** `self._tail(self.f_csv, 5, skip_header=True)`.

### `stats()`

- **Para qué existe:** dar un resumen del uso de la flash para diagnóstico y
  para el comando `history`.
- **Entradas:** ninguna.
- **Salidas:** `dict` con `csv_bytes`, `events_bytes`, `queue`, `free_bytes` y
  `errors`. Ejemplo: `{"csv_bytes": 8120, "events_bytes": 2140, "queue": 3,
  "free_bytes": 1536000, "errors": 0}`.
- **Efectos:** consulta `statvfs` y los tamaños; solo lectura.
- **Errores:** no lanza; si `statvfs` no existe (CPython en Windows) o falla,
  `free_bytes = -1`.
- **Quién la usa:** `commands.py`, comando `history`, campo `"storage"`.
- **Llamada real:** `store.stats()` → `{"queue": 3, "errors": 0, ...}`.
- **El cálculo:** `st[0]` es el tamaño de bloque (`f_bsize`) y `st[3]` son los
  bloques libres (`f_bavail`); multiplicarlos da bytes libres.

## 7. Hardware y protocolos

| Elemento | Detalle | En el proyecto |
|---|---|---|
| Memoria | Flash interna de la RP2040 (2 MB) | compartida con el firmware |
| Sistema de archivos | LittleFS (MicroPython) | `/data` |
| Resistencia a cortes | `os.rename` atómico; escritura con flush | `save_state`, `take_queue` |
| Desgaste | La flash se gasta por ciclos de borrado | por eso se escribe cada 10 s, no cada muestra |
| Bloque | 4096 bytes típicos | `statvfs()[0]` |
| Espacio libre | `f_bsize × f_bavail` | `free_bytes` |
| Tamaño de archivo | `os.stat(path)[6]` | `csv_bytes`, `events_bytes` |
| Formato de números | `%d`, `%s`, `%.2f`, `%.3f` | fila del CSV |
| Persistencia | `estado.json` sobrevive al reinicio | `boots`, `seq`, `total_kwh` |

**Por qué importa el renombrado atómico:** si se escribiera directamente sobre
`estado.json` y la luz se cortara a mitad, el archivo quedaría con un JSON
truncado. Al escribir en `.tmp` y renombrar, en el peor caso queda el `.tmp`
incompleto (que se ignora) y el `estado.json` anterior intacto.

**Cuánto dura el CSV:** una fila típica mide ~84 bytes. Con `LOG_MAX_BYTES` =
24 576 caben ~292 filas; a una cada 10 s son ~2 920 s ≈ **49 minutos** por
tomo. Solo se conserva un tomo viejo (`lecturas.1.csv`), así que el histórico
local máximo es de ~48 KiB.

## 8. Errores y casos límite

| Caso | Qué ocurre | Cómo se recupera |
|---|---|---|
| Flash llena | `OSError` en la escritura | `errors += 1`, `False`, el nodo sigue |
| Flash llena al crear `/data` | `OSError` en `os.mkdir` | fallo fatal: `main.py` reinicia |
| `estado.json` no existe | `OSError` en `load_state` | estado de fábrica (contadores en 0) |
| `estado.json` con JSON roto | `ValueError` en `load_state` | estado de fábrica; se reescribe al guardar |
| Corte de energía al guardar | queda `estado.json.tmp` a medias | el `estado.json` anterior sigue válido |
| CSV no existe | `_size` = 0, `nuevo` = `True` | se escribe la cabecera |
| CSV supera 24 KiB | se rota a `lecturas.1.csv` | el tomo anterior se borra |
| Ya existe `lecturas.1.csv` | se borra antes de renombrar | solo se conserva un tomo viejo |
| Cola con 200 líneas | `enqueue` devuelve `False` | el mensaje nuevo se descarta |
| Línea con JSON roto en la cola | `ValueError` en `take_queue` | se pierde el lote y se cuenta el error |
| `eventos.jsonl` supera 24 KiB | se recorta a las últimas 100 líneas | se reescribe el archivo |
| Evento con JSON roto | `ValueError` en `last_events` | el comando `history` falla y `TaskRunner` lo registra |
| Sensor desconectado (`temp_c = None`) | `%s` escribe `"None"` en el CSV | el nodo sigue y el dato se marca |
| `history` con `n` inválido | `num()` devuelve `None` | `commands.py` usa 5 por defecto |
| `statvfs` no disponible | `AttributeError` | `free_bytes = -1` |
| Reinicio en pleno `take_queue` | queda `pendientes.jsonl.sending` huérfano | no se reenvía, pero no se corrompe la cola |
| `r` sin una clave | `KeyError` no atrapado | error de programación, visible en el log |

## 9. Ejemplo narrado

Son las 08:00:00 de un día nublado. El nodo lleva 12 muestras guardadas.

1. `App._log_local()` arma la fila con `seq = 12`,
   `ts_ms = 1714560000`, `iso = "2026-05-01T08:00:00"`,
   `pv_kw = 4.87`, `load_kw = 3.42`, `charge_kw = 1.45`, `grid_kw = 0.00`,
   `temp_c = 28.5`, `hum_pct = 48.0`, `dist_cm = 34.2`,
   `state = "CHARGING"`, `session_kwh = 3.25`.
2. `append_reading(r)` mide `lecturas.csv`: 8 120 bytes. No supera 24 576, no
   rota. El archivo existe, así que no escribe cabecera.
3. Agrega la línea:
   `12,1714560000,2026-05-01T08:00:00,4.87,3.42,1.45,0.00,28.5,48.0,34.2,CHARGING,3.250`
   (84 bytes) y hace flush al cerrar. Devuelve `True`.
4. `_save_state()` serializa el estado completo, lo escribe en
   `estado.json.tmp` y lo renombra a `estado.json`. Aunque se corte la luz en
   ese instante, el `estado.json` anterior sigue entero.
5. A las 09:12 el router se cae. `App.publish()` ve `mqtt.conectado == False`
   y llama `enqueue` 18 veces: `pendientes.jsonl` queda con 18 líneas y
   `queue_len()` devuelve 18.
6. El CSV llega a 24 600 bytes: en el siguiente `append_reading` se borra el
   `lecturas.1.csv` viejo, el actual pasa a ser `lecturas.1.csv` y el nuevo
   `lecturas.csv` arranca con la cabecera.
7. A las 09:20 vuelve la red. `flush_queue()` llama `take_queue()`: el archivo
   se renombra a `.sending`, se leen los 18 dicts, se borra el temporal y los
   18 mensajes se publican con QoS 1 en orden.
8. Un alumno pide `history` con `{"n": 5}`. `commands.py` responde con 5 filas
   del CSV, 5 eventos y `stats()`:
   `{"csv_bytes": 24580, "events_bytes": 2140, "queue": 0,
   "free_bytes": 1536000, "errors": 0}`.

## 10. Preguntas frecuentes

**¿Por qué no guardar cada muestra y esperar a que la nube la pida?**
Porque la flash se gasta y se llena. Se guarda una cada 10 s (`LOG_S`); la
telemetría en vivo va por MQTT cada 5 s y no se persiste.

**¿Qué pasa si se llena la flash?**
Cada escritura devuelve `False` y suma 1 a `errors`; el nodo sigue midiendo y
controlando. El campo `errors` del comando `history` delata el problema.

**¿Por qué solo hay un archivo rotado y no diez?**
Porque la Pico tiene 2 MB compartidos con el firmware. Un tomo viejo alcanza
para diagnóstico; el histórico largo vive en la nube.

**¿Un corte de luz puede corromper el CSV?**
Como máximo se pierde la última línea a medio escribir. El CSV se abre en modo
append y no se reescribe, salvo la rotación (que es un renombrado atómico).

**¿Por qué `temp_c`, `hum_pct` y `dist_cm` usan `%s` y no `%.2f`?**
Porque pueden ser `None` cuando el sensor falla, y `%.2f` lanzaría un error de
tipo. `%s` acepta `None` y lo escribe como `"None"`, que el backend interpreta
como dato ausente.

**¿Qué diferencia hay entre `eventos.jsonl` y `pendientes.jsonl`?**
Los eventos son el registro local de lo que pasó. La cola son mensajes ya
serializados esperando salir por MQTT. Un evento genera ambas cosas: se guarda
y, si no hay red, también se encola.

**¿Se puede leer el CSV desde la PC?**
Sí: con el firmware detenido, por USB (MicroPython monta la flash) o con
`mpremote`. Es texto plano con cabecera.

**¿Por qué `take_queue` renombra en vez de leer y borrar?**
Porque entre leer y borrar puede llegar un mensaje nuevo. El renombrado separa
el lote de forma atómica y permite escribir la cola nueva sin mezclar.
