# Módulo `clock.py` — la hora del nodo, sin batería y sin sustos

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí y se ilustra con un valor real del proyecto.
> Archivo comentado: [`firmware/clock.py`](../../firmware/clock.py)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes](#5-constantes)
6. [Clase `Clock` y funciones](#6-clase-clock-y-funciones)
7. [Hardware y protocolos](#7-hardware-y-protocolos)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

Cada dato que el nodo guarda o publica necesita una fecha: la fila del CSV, la
telemetría MQTT, el evento `boot`, el ACK de un comando. Sin hora, la nube no
puede ordenar nada ni calcular cuánta energía se consumió en cada franja.

El problema es que la Raspberry Pi Pico W **no tiene pila**: al cortar la
corriente pierde la hora. Al arrancar, su reloj interno (RTC) marca
`2021-01-01 00:00:00`. `clock.py` hace tres cosas:

1. **Pone el reloj en hora** cuando hay Internet: primero por NTP
   (`pool.ntp.org` y `time.google.com`) y, si la red bloquea ese protocolo, por
   la cabecera `Date` de una página web (`www.google.com`), con precisión de
   1 segundo.
2. **Convierte la hora a dos formatos**: un entero de milisegundos desde 1970
   (`ts_ms`) y un texto ISO-8601 (`"2026-11-28T16:30:12.480Z"`).
3. **Protege la marca de tiempo**: la arma con una sola lectura, sobre una base
   anclada al RTC y al contador de ticks, para que dos registros seguidos no
   salgan con instantes mezclados.

- **Qué recibe:** nada por parámetro; lee el RTC del chip y `time.ticks_ms()`.
  `sync()` recibe un nombre de servidor NTP y `iso()` recibe milisegundos.
- **Qué devuelve:** `now()` devuelve la tupla `(ts_ms, iso)`; `sync()`,
  `sync_http()` y `sync_any()` devuelven `True`/`False`; `iso()` devuelve texto.
- **Quién lo llama:** `app.py` (en `_stamp()` y `_log_local()`, para cada JSON y
  cada fila del CSV), `app.run()` (sincroniza antes del evento `boot`) y
  `network_runner.py` (reintenta cada ciclo de red si `synced` es `False`).
- **Qué pasa si falla:** nunca se detiene el nodo. Si no hay red, `synced`
  queda en `False`, `last_error` guarda el motivo y `now()` sigue devolviendo
  una hora aproximada (la del RTC, que puede estar en 2021). Los registros
  siguen siendo ordenables porque cada uno lleva además el contador `seq`.

## 2. Analogía cotidiana

Es el **reloj de la cocina que se atrasa cuando se corta la luz**. Al volver la
corriente nadie sabe la hora exacta: entonces se llama por teléfono a la señal
horaria (NTP) y se pone el reloj al segundo. Pero ese reloj solo muestra horas,
minutos y segundos; para cronometrar la cocción se usa aparte el **cronómetro
del microondas** (`ticks_ms`), que se pone en marcha justo cuando el reloj de
pared marca un segundo redondo. A partir de ahí se cuenta con el cronómetro,
que no se atrasa ni se desborda de golpe, y se anota "qué hora fue" mirando los
dos: el reloj da la hora base y el cronómetro da los milisegundos.

## 3. Glosario

| Término | Definición | Analogía | Ejemplo del proyecto |
|---|---|---|---|
| Época (*epoch*) | Instante tomado como cero de un calendario | El cero de una cinta métrica | UNIX: 1970-01-01; Pico: 2000-01-01 |
| UNIX time | Segundos desde el 1/1/1970 00:00 UTC | El odómetro de un auto | `ts_ms = 1795883412480` |
| UTC | Hora universal, sin zona ni horario de verano | El meridiano de Greenwich | 16:30 UTC = 11:30 en Bogotá |
| GMT | Nombre histórico de la zona cero | Otro nombre para UTC | sufijo `GMT` en la cabecera HTTP |
| RTC | Reloj de tiempo real del chip | Reloj de pared con calendario | `machine.RTC().datetime(...)` |
| `_EPOCH_OFFSET` | Segundos entre 1970 y 2000 | Traductor entre dos calendarios | `946684800` |
| NTP | Protocolo para preguntar la hora por Internet | Llamar a la señal horaria | `ntptime.settime()` |
| UDP | Transporte de red sin conexión ni confirmación | Postales sueltas | NTP usa UDP/123 |
| Tick | Unidad mínima del contador del sistema (1 ms) | Cada "tic" de un metrónomo | `812345` ms desde el encendido |
| `ticks_ms()` | Milisegundos desde el encendido | Cronómetro del microondas | `time.ticks_ms()` |
| `ticks_diff()` | Resta ticks soportando el desborde | Contar vueltas al tablero | `ticks_diff(5, 2**30-3) = 8` |
| Desbordamiento (*wrap*) | Que un contador vuelva a 0 al llegar al máximo | Cuentakilómetros que vuelve a cero | cada `2**30` ms ≈ 12.4 días |
| Marca atómica | Valor armado con **una** referencia temporal | Sellar con una sola estampilla | `now()` lee una vez y arma `ts_ms` |
| ISO-8601 | Norma para escribir fechas como texto | Fecha con formato de formulario | `2026-11-28T16:30:12.480Z` |
| `float` de 32 bits | Decimal con ~7 dígitos útiles | Regla que solo marca centímetros | no alcanza para milisegundos UNIX |
| Cabecera HTTP `Date` | Línea de metadatos con la hora del servidor | El remito pegado al paquete | `Date: Sat, 28 Nov 2026 16:30:12 GMT` |
| `socket` | Conexión de red de bajo nivel (IP + puerto) | El tubo por el que se habla | socket TCP a `www.google.com:80` |
| DNS / `getaddrinfo` | Traduce un nombre a una dirección IP | La guía telefónica | `getaddrinfo(host, 80)` |
| Ancla (*rebase*) | Fijar la relación entre dos relojes | Clavar una estaca para medir | `_base_s` y `_base_ticks` |
| Respaldo (*fallback*) | Plan B cuando el plan A falla | Si no hay taxi, se toma el bus | NTP → cabecera HTTP |

## 4. Diagrama de flujo

```text
App.__init__()
        |
        v
Clock()  ................ synced=False, source="rtc", base_s=0
        |
        v
App.run()
        |
        +--> ¿WiFi conectado? --no--> sigue sin hora real
        |
        v
sync_any("pool.ntp.org")
        |
        +--> sync("pool.ntp.org") ---------- True --> source="ntp"
        |       |
        |       +-- ntptime.settime() escribe el RTC
        |       +-- _rebase(): espera el cambio de segundo
        |               y ancla base_s + base_ticks
        |
        +--> sync("time.google.com") ------- True --> source="ntp"
        |
        +--> sync_http("www.google.com") --- True --> source="http"
        |       |
        |       +-- HEAD / HTTP/1.0 --> cabecera "Date: ..."
        |       +-- machine.RTC().datetime((2026,11,28,0,16,30,12,0))
        |       +-- _rebase()
        |
        +--> todos fallan --> synced=False, last_error="..."
        |
        v
app._stamp() / app._log_local() / network_runner
        |
        v
now()
        |
        +--> dt = ticks_diff(ticks_ms(), base_ticks)   ... entero
        +--> ¿base_s == 0? --sí--> ancla de emergencia con el RTC y dt=0
        |
        v
ms = base_s * 1000 + dt  ................ 1795883412480
        |
        v
iso(ms)
        |
        +--> gmtime(ms//1000 - 946684800) ... tupla del RTC
        +--> "%04d-%02d-%02dT%02d:%02d:%02d.%03dZ"
        |
        v
"2026-11-28T16:30:12.480Z"
```

## 5. Constantes

| Constante | Valor | Unidad | Por qué ese valor | Si se cambia |
|---|---|---|---|---|
| `_EPOCH_OFFSET` | `946684800` (o `0` en un PC) | segundos | separa la época 2000 de MicroPython de la 1970 de UNIX: 30 años = 10 957 días = 946 684 800 s | todas las fechas se corren; con el valor equivocado los registros de 2026 aparecen en 1996 |

Conversión de la constante:

```text
946684800 = 0x386D4380 = 0011 1000 0110 1101 0100 0011 1000 0000
30 años * 365 días + 7 bisiestos (1972..1996) = 10957 días
10957 * 24 * 60 * 60 = 946684800 segundos
```

Por qué se calcula con un `if`: el mismo archivo corre en la Pico (época 2000)
y en la PC para las pruebas con CPython (época 1970). `time.gmtime(0)[0]`
devuelve el año del "instante cero": `2000` en MicroPython, `1970` en CPython.
Si el año es 2000 se aplica el desplazamiento; si no, queda `0`.

```python
_EPOCH_OFFSET = 946684800 if time.gmtime(0)[0] == 2000 else 0
```

La conversión se usa en los dos sentidos:

- `int(time.time()) + _EPOCH_OFFSET` → de la hora del chip a segundos UNIX.
- `ms // 1000 - _EPOCH_OFFSET` → de milisegundos UNIX a la época del chip,
  antes de llamar a `time.gmtime()`.

## 6. Clase `Clock` y funciones

### Tabla resumen

| Elemento | Para qué | Entradas | Salidas | Quién lo usa |
|---|---|---|---|---|
| `Clock` | Fuente única de hora | — | objeto | `App.__init__` |
| `__init__` | Arrancar sin sincronizar | — | — | `App` |
| `sync(host)` | Hora por NTP | host DNS (`"pool.ntp.org"`) | `True`/`False` | `sync_any` |
| `sync_http(host)` | Hora por cabecera HTTP | host (`"www.google.com"`) | `True`/`False` | `sync_any` |
| `sync_any(ntp_host)` | Probar NTP y luego HTTP | host NTP | `True`/`False` | `app.run`, `network_runner` |
| `_rebase()` | Anclar RTC ↔ ticks | — | — | `sync`, `sync_http` |
| `now()` | Marca atómica | — | `(int, str)` | `app._stamp`, `app._log_local` |
| `iso(ms)` | Formatear ISO-8601 | ms UNIX (int) | `str` | `now` |

### `Clock.__init__()`

- **Para qué existe:** dejar el objeto listo antes de tener red.
- **Entradas:** ninguna.
- **Salidas:** ninguna (constructor).
- **Efectos:** ningún acceso a hardware; solo una lectura de `ticks_ms()`.
- **Estado que crea:** `synced=False`, `_base_s=0` (sin ancla),
  `_base_ticks=<tick actual>`, `last_error=""`, `source="rtc"`.
- **Errores:** ninguno.
- **Quién lo usa:** `App.__init__`, con `self.clock = Clock()`.
- **Llamada real:** `self.clock = Clock()`.

### `sync(host=cfg.NTP_HOST)`

- **Para qué existe:** poner el RTC en hora UTC con precisión de milisegundos.
- **Entradas:** `host` (texto DNS; por defecto `"pool.ntp.org"`).
- **Salidas:** `True` si el RTC quedó en hora; `False` si no.
- **Efectos secundarios:** consulta UDP al puerto 123, escribe el RTC,
  `synced=True`, `_rebase()`.
- **Errores:** no propaga nada. Guarda el texto del fallo en `last_error`
  (por ejemplo `"timed out"` o `"[Errno 103] ECONNABORTED"`) y devuelve `False`.
- **Quién lo usa:** `sync_any()`; a través suyo, `app.run()` y `network_runner`.
- **Llamada real:** `self.sync("pool.ntp.org")` → `True` a los 0.3 s.
- **Detalle:** `import ntptime` va dentro de la función; si el firmware no
  incluyera ese módulo, el `ImportError` cae en el mismo `except` y el nodo
  sigue vivo (solo queda sin hora exacta).

### `sync_http(host=cfg.HTTP_TIME_HOST)`

- **Para qué existe:** conseguir la hora cuando NTP está bloqueado.
- **Entradas:** `host` (por defecto `"www.google.com"`).
- **Salidas:** `True` si leyó la cabecera `Date` y ajustó el RTC; `False` si no.
- **Precisión:** 1 segundo (la cabecera no trae fracciones).
- **Efectos secundarios:** abre un socket TCP al puerto 80, envía
  `HEAD / HTTP/1.0`, lee hasta 1024 bytes, escribe el RTC con
  `machine.RTC().datetime((a, mes, d, 0, hh, mm, ss, 0))`, `source="http"`,
  `_rebase()`.
- **Errores:** no propaga; deja `"http: <motivo>"` o `"sin cabecera Date"` en
  `last_error` y devuelve `False`. El `finally` cierra el socket si se creó.
- **Quién lo usa:** `sync_any()` como último recurso.
- **Llamada real:** `self.sync_http("www.google.com")` → `True`.
- **Cálculo de la fecha:** `p = ["Date:", "Sat,", "28", "Nov", "2026",
  "16:30:12", "GMT"]`; día `p[2]`, mes `meses.index(p[3]) + 1` (noviembre = 11),
  año `p[4]`, y `p[5].split(":")` da `[16, 30, 12]`.

### `sync_any(ntp_host=cfg.NTP_HOST)`

- **Para qué existe:** encapsular la estrategia completa con una sola llamada.
- **Entradas:** `ntp_host` (por defecto `"pool.ntp.org"`).
- **Salidas:** `True` si alguno de los tres intentos funcionó; `False` si todos
  fallaron.
- **Efectos:** prueba NTP con el host pedido y con `cfg.NTP_HOST_ALT`
  (`"time.google.com"`); si ambos fallan, llama a `sync_http()`. Deja `source`
  en `"ntp"` o `"http"`.
- **Errores:** no lanza; el último motivo queda en `last_error`.
- **Quién lo usa:** `app.run()` al arrancar y `network_runner.py` en cada ciclo.
- **Llamada real:** `self.clock.sync_any(cfg.NTP_HOST)`.

### `_rebase()`

- **Para qué existe:** amarrar el segundo exacto del RTC al contador de ticks.
- **Entradas:** ninguna.
- **Salidas:** ninguna.
- **Efectos:** `_base_s = int(time.time()) + _EPOCH_OFFSET` y
  `_base_ticks = time.ticks_ms()`.
- **Cómo:** toma `s = time.time()` y espera en un bucle vacío
  (`while time.time() == s: pass`) a que el RTC cambie de segundo. Así el ancla
  cae justo en un borde de segundo, sin fracciones que después se sumen dos
  veces.
- **Errores:** ninguno.
- **Quién lo usa:** `sync()` y `sync_http()`, siempre después de ajustar el RTC.
- **Llamada real:** tras `_rebase()`, `base_s=1795883412` y `base_ticks=500`;
  a los 480 ms, `now()` da `1795883412480`.

### `now()`

- **Para qué existe:** entregar la marca de tiempo del momento, ya en los dos
  formatos, sin que el llamador tenga que calcular nada.
- **Entradas:** ninguna.
- **Salidas:** tupla `(ms, iso)`. Ejemplo:
  `(1795883412480, "2026-11-28T16:30:12.480Z")`.
- **Efectos:** si no hay ancla (`_base_s == 0`) la crea en ese instante con el
  RTC y devuelve `dt = 0`; no toca la red.
- **Cálculo:** `dt = time.ticks_diff(time.ticks_ms(), self._base_ticks)` y
  `ms = self._base_s * 1000 + dt`. Todo entero: nada de `float`.
- **Errores:** no lanza.
- **Quién la usa:** `app._stamp()`, `app._log_local()` y `network_runner.py`.
- **Llamada real:** `ts, iso = self.clock.now()`.

### `iso(ms)`

- **Para qué existe:** convertir el entero en el texto que viaja por MQTT.
- **Entradas:** `ms` (int), milisegundos desde 1970 UTC.
- **Salidas:** `str` de 24 caracteres, siempre UTC y con milisegundos.
- **Formato:** `"%04d-%02d-%02dT%02d:%02d:%02d.%03dZ"`:
  - `%04d` año con 4 dígitos → `2026`;
  - `%02d` mes, día, hora, minuto y segundo con 2 dígitos → `11`, `28`, `16`,
    `30`, `12`;
  - `%03d` milisegundos con 3 dígitos → `480` (de `ms % 1000`);
  - `T` y `Z` son literales: `T` separa fecha y hora, `Z` significa UTC.
- **Efectos:** ninguno (función pura, marcada `@staticmethod`).
- **Errores:** no lanza.
- **Quién la usa:** `now()` y, a través suyo, todo el firmware que publica JSON.
- **Llamada real:** `Clock.iso(1795883412480)` →
  `"2026-11-28T16:30:12.480Z"`.

## 7. Hardware y protocolos

### El RTC de la Pico

| Dato | Valor | Detalle |
|---|---|---|
| Tipo | RTC interno del RP2040 | sin pila: se pierde al cortar la corriente |
| Hora al arrancar | `2021-01-01 00:00:00` | valor de fábrica del chip |
| Tupla de `datetime` | `(año, mes, día, día_semana, hora, min, seg, subseg)` | el día de semana se pone `0` |
| Zona | UTC | el firmware nunca usa hora local |

### NTP (primera opción)

| Dato | Valor |
|---|---|
| Transporte | UDP, puerto `123` |
| Servidor principal | `pool.ntp.org` (`cfg.NTP_HOST`) |
| Servidor alternativo | `time.google.com` (`cfg.NTP_HOST_ALT`) |
| Precisión típica | milisegundos |
| API de MicroPython | `ntptime.settime()` |
| Efecto | escribe el RTC del chip en UTC |

### HTTP `Date` (respaldo)

| Dato | Valor |
|---|---|
| Transporte | TCP, puerto `80` |
| Petición | `HEAD / HTTP/1.0\r\nHost: <host>\r\n\r\n` |
| Respuesta leída | hasta 1024 bytes |
| Línea buscada | la que empieza con `date:` (comparada en minúsculas) |
| Formato | `Date: Sat, 28 Nov 2026 16:30:12 GMT` |
| Precisión | 1 segundo |
| Timeout | `cfg.HTTP_TIME_TIMEOUT_S` = 8 s |

### Tiempos y desbordes

| Concepto | Valor | Consecuencia |
|---|---|---|
| `ticks_ms` período | `2**30` ms = 1 073 741 824 ms | se desborda cada ≈ 12.4 días |
| `ticks_diff` | resta con signo | sigue funcionando tras el desborde |
| `_rebase` | espera < 1 s | alinea el ancla al borde de segundo |
| Precisión de `sync_http` | 1 s | suficiente para logs, no para facturar |
| Precisión de `now` tras NTP | ~ms | limitada por el desborde y el reloj del chip |

## 8. Errores y casos límite

| Caso | Qué ocurre | Cómo se recupera |
|---|---|---|
| Sin WiFi al arrancar | `sync_any()` prueba todo y falla; `synced=False` | `network_runner` reintenta en el próximo ciclo |
| NTP bloqueado por la red | los dos hosts fallan con timeout | se usa la cabecera HTTP (`source="http"`) |
| HTTP sin cabecera `Date` | `last_error="sin cabecera Date"` | se reintenta más tarde; el nodo sigue |
| DNS inexistente | `getaddrinfo` lanza excepción | se captura, se cierra el socket y se devuelve `False` |
| Reloj nunca sincronizado | las marcas usan la hora del RTC (2021) | `seq` mantiene el orden; `synced=false` lo delata |
| Reinicio de la placa | el RTC vuelve a `2021-01-01` si no hay red | `network_runner` resincroniza cuando vuelve el WiFi |
| Reloj corregido hacia atrás | dos registros podrían repetir hora | `seq` (en flash) desempata; `ts_ms` puede retroceder |
| `ticks_ms` se desborda | el contador vuelve a 0 a los 12.4 días | `ticks_diff` lo compensa; `_rebase` renueva el ancla |
| `now()` antes de `sync` | crea un ancla de emergencia y devuelve `dt=0` | no rompe; el primer `ts_ms` es la hora del RTC |
| `ms` negativo en `iso()` | `gmtime` lo interpreta (fecha anterior a 1970) | no se usa en la práctica; no lanza |
| Sin módulo `ntptime` | `ImportError` capturado en `sync()` | se cae al respaldo HTTP |
| Socket HTTP a medias | el `finally` cierra `s` si existe | no queda conexión abierta |

## 9. Ejemplo narrado

Son las **11:29:55 del sábado 28 de noviembre de 2026** en Bogotá (16:29:55
UTC). Alguien pulsa *Play* en Wokwi.

1. `App.__init__` crea `Clock()`. El RTC interno todavía marca
   `2021-01-01 00:00:00`; `synced=False`, `source="rtc"`.
2. `main.py` conecta el WiFi en unos 2.3 s. Ya dentro de `App.run()`, con la red
   arriba, se llama `sync_any("pool.ntp.org")`.
3. `sync("pool.ntp.org")` responde en 0.28 s: el RTC pasa a
   `2026-11-28 16:29:58 UTC`. `_rebase()` espera a que cambie el segundo y
   ancla `_base_s = 1795883398`, `_base_ticks = 1200`.
4. `synced=True`, `source="ntp"`. `app.run()` imprime
   `[ev] reloj sincronizado (ntp): 2026-11-28T16:29:58.000Z`.
5. A las 16:30:12.480 UTC el controlador publica telemetría. `_stamp()` llama
   `now()`: `dt = ticks_diff(ticks_ms, 1200) = 14480` ms, entonces
   `ms = 1795883398 * 1000 + 14480 = 1795883412480`.
6. `iso(ms)` hace `gmtime(1795883412 - 946684800)` → tupla con año 2026, mes 11,
   día 28, hora 16, minuto 30, segundo 12; `ms % 1000 = 480`. Texto final:
   `2026-11-28T16:30:12.480Z`.
7. El JSON sale con `"synced": true` y `"iso": "2026-11-28T16:30:12.480Z"`. En
   Bogotá el panel lo muestra como 11:30:12.
8. Si a las 16:31 se cortara Internet, nada se rompe: `sync` ya está hecho y
   `now()` sigue contando con el cronómetro interno. Si la placa se reiniciara
   sin red, las marcas volverían a 2021 pero el campo `seq` seguiría subiendo,
   así que el orden de los registros se conserva.

## 10. Preguntas frecuentes

**¿Por qué no se usa `time.time()` directamente en cada registro?**
Porque en la Pico devuelve segundos enteros (sin milisegundos) y leerlo dos
veces seguidas puede dar instantes distintos. `now()` lee el RTC una sola vez
al anclar y después suma ticks: una única referencia temporal.

**¿Por qué `ts_ms` es entero y no un `float`?**
Los `float` de MicroPython son de 32 bits y tienen ~7 dígitos decimales; un
milisegundo UNIX tiene 13. Con `float` se perderían hasta 128 s. Un entero
`int` no pierde nada.

**¿Qué pasa si el nodo queda encendido más de 12 días?**
`ticks_ms` se desborda, pero `ticks_diff` calcula la diferencia correctamente.
Además cada sincronización llama a `_rebase()`, que renueva el ancla.

**¿La hora es local o UTC?**
Siempre UTC. La "Z" del texto y el sufijo "GMT" de la cabecera lo confirman.
La conversión a hora de Bogotá (UTC-5) la hace el panel o la nube.

**¿Y si el RTC se corrige hacia atrás?**
Puede pasar si se resincroniza después de un desfase. Por eso cada registro
lleva `seq`, un contador en flash que siempre crece; con él se ordena aunque
`ts_ms` retroceda.

**¿Para qué sirve `last_error`?**
Para diagnóstico: `network_runner.py` lo imprime cuando la sincronización falla
(`[ev] reloj sin sincronizar: http: timed out`). No se publica en la telemetría.

**¿Se puede cambiar la zona horaria del nodo?**
No hace falta: se guarda todo en UTC y se muestra en la zona del usuario. La
única zona "conocida" del proyecto es Bogotá (UTC-5) para leer los ejemplos.

**¿Por qué el respaldo usa `HEAD` y no `GET`?**
Porque solo interesan las cabeceras. `HEAD` no descarga el cuerpo HTML: menos
datos, menos tiempo y menos RAM en la Pico.
