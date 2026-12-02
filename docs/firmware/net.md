# Módulo `net.py` — conexión WiFi con reintentos y estado

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí, con analogía y un valor real del proyecto.
> Archivo comentado: [`firmware/net.py`](../../firmware/net.py)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes](#5-constantes)
6. [Clase `Wifi` y funciones](#6-clase-wifi-y-funciones)
7. [Hardware y protocolos](#7-hardware-y-protocolos)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

Sin WiFi no hay nube: la telemetría no sale, los comandos no llegan y la hora no
se sincroniza. Pero el cargador **debe** seguir funcionando aunque la red falle.
`net.py` traduce el chip WiFi a algo simple y seguro: conecta **una vez al
arrancar** (bloqueante, con el sistema en reposo), **reconecta sin bloquear**
cuando la red se cae y contesta preguntas sueltas (¿hay enlace?, ¿qué IP?,
¿qué señal?).

- **Qué recibe:** `ssid`, `password`, `timeout_s` (segundos) y un `log` opcional.
- **Qué devuelve:** `True`/`False` al conectar, texto en `ip()`, entero o `None`
  en `rssi()` y un `dict` en `estado()`.
- **Quién lo llama:** `main.py` (conexión inicial), `app.py` (crea `app.wifi`) y
  `network_runner.py` (`conectado`, `conectar`, `ip`).
- **Qué pasa si falla:** ningún método lanza hacia afuera; devuelve `False`, `""`
  o `None`. El nodo arranca en modo local y la tarea de red reintenta con espera
  creciente (backoff). `net.py` no sabe de MQTT: solo entrega el enlace.

## 2. Analogía cotidiana

Es como entrar a un edificio con **portero automático**: se marca el número
(SSID), se espera a que contesten (asociación) y el portero pide un cuarto libre
(DHCP pide la IP). Solo cuando la puerta se abre hay paso a Internet. Si nadie
contesta, uno no se queda parado para siempre: cuenta hasta 30, se va y vuelve
más tarde (reintento), avisando por el altavoz (el `log`) y mostrando "Conectando
WiFi" en el LCD. Esperar en la puerta es `conectar_bloqueante`; dejar el número y
seguir trabajando es `conectar`.

## 3. Glosario

| Término | Definición | Analogía | Ejemplo del proyecto |
|---|---|---|---|
| WiFi | Red inalámbrica de datos | El aire por donde viajan los mensajes | `Wokwi-GUEST` |
| SSID | Nombre público de la red | El número del portero | `"Wokwi-GUEST"` |
| Contraseña | Clave de la red (vacía = abierta) | El código del portero | `WIFI_PASSWORD = ""` |
| WLAN | Objeto del driver que representa la interfaz | El teléfono del portero | `self._wlan` |
| `STA_IF` | Modo "estación": la Pico se conecta a un router | Ser el visitante, no el edificio | `red.WLAN(red.STA_IF)` |
| `AP_IF` | Modo "punto de acceso": la Pico crea su red | Ser el edificio | no se usa |
| CYW43 | Chip de radio de la Pico W | Antena y portero juntos | hace la asociación y el DHCP |
| Asociación | La Pico y el router se reconocen | Marcar el número y que contesten | `wlan.connect(ssid, pass)` |
| DHCP | Protocolo que asigna una IP libre | El portero te da la habitación | IP `10.13.37.2` |
| IP | Dirección del nodo en la red | Número de habitación | `ifconfig()[0]` |
| `ifconfig()` | Devuelve `(ip, máscara, gateway, dns)` | "¿En qué cuarto estoy?" | `datos[0]` |
| RSSI | Fuerza de la señal en dBm (negativo) | Rayitas del icono WiFi | `-62` dBm |
| Driver | Software que habla con el hardware | Intérprete del portero | módulo `network` |
| `status()` | Número que dice en qué paso va la conexión | Estado del trámite | `3` = con IP |
| ISR | Rutina que corre de golpe ante un evento | Timbre que interrumpe | por eso se conecta antes de las IRQ |
| IRQ | Aviso que dispara una ISR | El timbre sonando | Timer de 1 s, botones |
| Callback | Función que otro llama más tarde | Dejar el número para que llamen | el `log` que pasa `main.py` |
| `lambda` | Función corta sin nombre | Nota adhesiva con una orden | `lambda m: print("[ev] " + m)` |
| `asyncio` | Tareas cooperativas que se turnan en un `await` | Mozo que atiende varias mesas | `await asyncio.sleep(0.25)` |
| Corrutina | Función `async def` que se puede pausar | Receta que se deja a medias | `conectar()` |
| Bloqueante | No devuelve hasta terminar; congela el resto | Esperar en la puerta | `conectar_bloqueante()` |
| Timeout | Tiempo máximo de espera, en segundos | Cuánto se espera al portero | `30` s, `45` s |
| Sondeo (poll) | Preguntar cada tanto "¿ya?" | Mirar el teléfono cada 0.5 s | `WIFI_CONNECT_POLL_S` |
| Reintento / backoff | Reintentar esperando cada vez más | Volver al rato, no cada segundo | 2, 4, 8… hasta 60 s |
| Excepción | Error que corta el flujo normal | Alarma que obliga a atender | `OSError` del driver |
| `try` / `except` | Intenta; si falla, haz esto otro | Red de seguridad | `conectado()` captura todo |
| `hasattr` / `getattr` | Preguntar si un objeto tiene algo, sin fallar | "¿Tiene este botón?" | `hasattr(wlan, "status")` |

## 4. Diagrama de flujo

```text
ARRANQUE (main.py, antes de Timer e IRQ)
        |
        v
Wifi(ssid, password, timeout_s, log) ....... no toca la radio
        |
        v
conectar_bloqueante(30)
   |-- _interfaz() --> WLAN(STA_IF) ........ se crea una sola vez
   |-- intentos += 1
   |-- active(True) ........................ enciende el CYW43
   |-- ¿isconnected()? --no--> connect(ssid, password)
   |
   +--> espera 0.5 s y repite hasta 30 s
           |-- conecto --> log("WiFi conectado: <ip>") --> True
           +-- no      --> log("... estado=<status>") --> False
        |
        v
La App arranca igual (modo local si no hubo red)

EN MARCHA (network_runner, cada vuelta)
        |
        v
¿wifi.conectado()? --no--> LCD "Conectando WiFi"
        |                        |
        |                        v
        |                await conectar()
        |                        |
        |             +----------+----------+
        |             |                     |
        |           True                  False
        |             |                     |
        |       listo para MQTT      sleep(espera); espera *= 2 (tope 60)
        +<------------------ reintenta

conectar(45 s):
   |-- active(True) si el driver lo permite
   |-- ¿conectado()? --si--> True
   |-- connect(ssid, password) --excepcion--> log + False
   +-- espera 0.25 s y repite hasta 45 s:
           ¿conectado()? --si--> log(ip) + True
           status() --> si cambio, log("WiFi estado=N")
```

## 5. Constantes

`net.py` no define constantes propias. Usa las de `config.py` y dos valores por
defecto en las firmas:

| Constante / valor | Valor | Unidad | Por qué ese valor | Si se cambia |
|---|---|---|---|---|
| `WIFI_SSID` | `"Wokwi-GUEST"` | texto | Red del simulador, sin contraseña y con salida real a Internet | red inexistente → sin nube, reintenta |
| `WIFI_PASSWORD` | `""` | texto | `Wokwi-GUEST` es abierta | incorrecta → estado negativo y reintento |
| `WIFI_TIMEOUT_S` | `45` | s | Cubre el arranque lento del simulador | muy bajo: reconexiones constantes |
| `WIFI_CONNECT_POLL_S` | `0.5` | s | Sondeo de la conexión bloqueante | más bajo: más CPU y consultas |
| `WIFI_STATUS_POLL_S` | `0.25` | s | Sondeo de la reconexión asíncrona | más bajo: detecta antes la caída |
| `WIFI_BLOCK_TIMEOUT_S` | `30` | s | Límite de la conexión inicial | evita congelar el arranque para siempre |
| `timeout_s` (constructor) | `20` | s | Valor por defecto de la firma | `app.py` pasa 45, no se usa |
| `limite_s` (por defecto) | `30` | s | Igual que `WIFI_BLOCK_TIMEOUT_S` | se puede pisar: `conectar_bloqueante(10)` |

No hay valores hexadecimales ni máscaras; los números que aparecen son los
**estados del driver** (sección 7).

## 6. Clase `Wifi` y funciones

| Elemento | Para qué | Entradas | Salidas | Quién lo usa |
|---|---|---|---|---|
| `_network()` | Importar `network` solo si hace falta | — | módulo `network` | `_interfaz()` |
| `Wifi.__init__` | Guardar configuración y logger | ssid, password, timeout, log | — | `main.py`, `app.py` |
| `_interfaz()` | Crear y reutilizar la WLAN | — | objeto WLAN | todos los métodos |
| `conectado()` | ¿Hay enlace ahora? | — | `True`/`False` | `app.py`, `network_runner` |
| `ip()` | ¿Qué IP tengo? | — | texto o `""` | `app.py`, `network_runner` |
| `rssi()` | ¿Qué señal hay? | — | dBm o `None` | `estado()` |
| `conectar_bloqueante()` | Conectar al arrancar, sin asyncio | límite en s | `True`/`False` | `main.py` |
| `conectar()` | Reconectar sin bloquear | límite o `None` | `True`/`False` | `network_runner` |
| `estado()` | Resumen para diagnóstico | — | `dict` | pruebas / pantalla futura |

### `_network()`

- **Para qué existe:** traer `network` al usarlo, no al importar `net.py`. En la
  PC (CPython) ese módulo no existe; con el import perezoso, `import net` funciona
  en las pruebas.
- **Entradas/salidas:** ninguna / el módulo `network`. **Efectos:** ninguno.
- **Errores:** `ImportError` si se llama en un entorno sin MicroPython.
- **Quién la usa / llamada:** `_interfaz()` / `red = _network()`.

### `Wifi.__init__(ssid, password="", timeout_s=20, log=None)`

- **Para qué existe:** guardar la configuración y dejar la radio **sin tocar**;
  construir un `Wifi` no enciende nada, `main.py` decide cuándo.
- **Entradas:** `ssid` (`"Wokwi-GUEST"`), `password` (`""`), `timeout_s` (`20`),
  `log` (callback o `None`).
- **Salidas:** el objeto. **Efectos:** crea `ssid`, `password`, `timeout_s`,
  `_log`, `_wlan = None` e `intentos = 0`.
- **Detalle:** `log or (lambda mensaje: None)` usa un logger mudo si no llega uno;
  así los métodos llaman `self._log(...)` sin preguntar si existe.
- **Quién la usa / llamada:**
  `Wifi("Wokwi-GUEST", "", 45, lambda m: print("[ev] " + m))`.

### `_interfaz()`

- **Para qué existe:** crear la WLAN una sola vez y reutilizarla; crear una por
  consulta gastaría RAM y reiniciaría el driver.
- **Entradas/salidas:** ninguna / el objeto WLAN.
- **Efectos:** la primera llamada ejecuta `_network()` y
  `red.WLAN(red.STA_IF)`; después devuelve `self._wlan`.
- **Errores:** los del driver al crear la interfaz (por ejemplo, sin memoria).
- **Quién la usa / llamada:** todos los métodos / `self._interfaz()`.

### `conectado()`

- **Para qué existe:** responder rápido si hay enlace, sin lanzar errores.
- **Entradas/salidas:** ninguna / `True` o `False`.
- **Efectos:** consulta `isconnected()`; no cambia nada.
- **Errores:** captura cualquier excepción y devuelve `False`.
- **Quién la usa:** `app.py` (telemetría y hora), `network_runner` (reconexión) y
  `conectar()`. **Llamada real:** `if app.wifi.conectado(): ...`.

### `ip()`

- **Para qué existe:** obtener la IP de DHCP para logs, telemetría y estado.
- **Entradas/salidas:** ninguna / texto (`"10.13.37.2"`) o `""`.
- **Efectos:** `ifconfig()` y toma `datos[0]`.
- **Errores:** captura todo y devuelve `""`.
- **Quién la usa / llamada:** `app.py`, `network_runner`, logs /
  `log("WiFi conectado: %s" % self.ip())`.

### `rssi()`

- **Para qué existe:** medir la calidad de la señal para diagnóstico.
- **Entradas/salidas:** ninguna / entero negativo (`-62`) o `None`.
- **Efectos:** consulta al driver. **Errores:** captura todo; `None` si no hay
  dato.
- **Por qué dos intentos:** según la versión de MicroPython el valor sale de
  `status("rssi")` o de `config("rssi")`. Se prueba la forma nueva (con
  `hasattr`) y después la vieja.
- **Quién la usa / llamada:** `estado()` / `wifi.rssi()` → `-62`.

### `conectar_bloqueante(limite_s=30)`

- **Para qué existe:** conexión inicial **antes** de timers, IRQ y tareas, con el
  sistema en reposo. El DHCP del CYW43 es sensible a la carga del arranque.
- **Entradas/salidas:** `limite_s` (30 s por defecto) / `True` o `False`.
- **Efectos:** `intentos += 1`, `active(True)`, `connect(...)` si hace falta,
  sondeo cada `WIFI_CONNECT_POLL_S` con `time.sleep` y log final. **Congela** el
  programa mientras espera.
- **Errores:** no captura los del driver; si algo lanza, sube a `main.py`.
- **Quién la usa / llamada:** `main.py` → `wifi_inicial()` /
  `conectar_bloqueante(30)`.

### `conectar(espera_max_s=None)`

- **Para qué existe:** reconectar en marcha sin congelar el resto del firmware.
- **Entradas/salidas:** `espera_max_s` o `None` para usar `self.timeout_s`
  (45 s) / `True` o `False`.
- **Efectos:** `intentos += 1`, `active(True)` si el driver lo permite,
  `connect(...)` si no estaba conectado, sondeo cada `WIFI_STATUS_POLL_S` con
  `await asyncio.sleep` y log del estado **solo cuando cambia**.
- **Errores:** captura las excepciones de `connect` y de `status`; no propaga.
- **Quién la usa / llamada:** `network_runner.run()` / `await wifi.conectar()`.

### `estado()`

- **Para qué existe:** juntar en un `dict` lo que un panel o una prueba querría
  saber de la red.
- **Entradas/salidas:** ninguna / `{"conectado": True, "ssid": "Wokwi-GUEST",
  "ip": "10.13.37.2", "rssi": -62, "intentos": 1}`.
- **Efectos:** consulta al driver; no cambia nada. **Errores:** ninguno.
- **Quién la usa:** hoy el firmware no la llama; es utilidad de diagnóstico.
- **Llamada real:** `wifi.estado()`.

## 7. Hardware y protocolos

| Elemento | Detalle |
|---|---|
| Chip | CYW43439 (familia CYW43), integrado en la Pico W |
| Banda | 2.4 GHz (no 5 GHz) |
| Interfaz de software | módulo `network` de MicroPython |
| Modo usado | `STA_IF` (cliente), nunca `AP_IF` |
| Seguridad | abierta o WPA/WPA2; `Wokwi-GUEST` es abierta |
| Consumo | la radio encendida es el periférico que más corriente pide |

### Los tres pasos de una conexión

1. **Asociación:** `wlan.connect(ssid, password)` solo *arranca* el proceso.
2. **Enlace:** `isconnected()` pasa a `True` cuando hay asociación.
3. **DHCP:** el router asigna IP, máscara, puerta de enlace y DNS; recién ahí
   `ifconfig()[0]` deja de ser `"0.0.0.0"`.

### Estados del driver (`status()`)

Los números exactos cambian entre versiones; el significado es estable:

| Valor | Significado | Qué hacer |
|---|---|---|
| `0` | inactivo / sin intento | revisar que `active(True)` se llamó |
| `1` | asociando o enlace sin IP | esperar: DHCP en curso |
| `2` | asociado | esperar la IP |
| `3` | conectado con IP | listo para MQTT |
| `-1` | fallo de conexión | reintentar |
| `-2` | red no encontrada | revisar SSID o alcance |
| `-3` | contraseña incorrecta | revisar `WIFI_PASSWORD` |

`net.py` no interpreta los números: solo los escribe en el log cuando cambian,
para no repetir la misma línea cuatro veces por segundo.

### RSSI en dBm

| Valor | Calidad | Interpretación |
|---|---|---|
| `-30` | excelente | al lado del router |
| `-50` | muy buena | uso normal |
| `-62` | buena | valor típico del simulador |
| `-75` | débil | pueden perderse paquetes |
| `-90` | límite | desconexiones frecuentes |

### Tiempos

| Espera | Valor | Constante |
|---|---|---|
| Sondeo bloqueante | 0.5 s | `WIFI_CONNECT_POLL_S` |
| Límite bloqueante | 30 s | `WIFI_BLOCK_TIMEOUT_S` |
| Sondeo asíncrono | 0.25 s | `WIFI_STATUS_POLL_S` |
| Límite asíncrono | 45 s | `WIFI_TIMEOUT_S` |
| Backoff de la tarea de red | 2, 4, 8… 60 s | `MQTT_RETRY_MIN_S` / `MQTT_RETRY_MAX_S` |

### Qué es una ISR y por qué importa aquí

Una ISR es código que corre de golpe cuando el hardware avisa (un botón, un
timer). Si la conexión inicial usara `await` entre las tareas, el DHCP competiría
con el Timer de 1 s, los botones y el LED. Por eso `conectar_bloqueante()` corre
**antes** de instalar todo eso: no hay ISR todavía y el chip está tranquilo.

## 8. Errores y casos límite

| Caso | Qué ocurre | Cómo se recupera |
|---|---|---|
| Red inexistente | `status()` negativo; devuelve `False` | `network_runner` reintenta con backoff |
| Contraseña incorrecta | estado negativo en el driver | se reintenta; el log muestra el estado |
| DHCP lento | `isconnected()` es `True` antes de la IP | `ip()` da `""`; la telemetría usa `None` |
| Radio apagada | `isconnected()` da `False` o lanza | `conectar()` llama `active(True)` antes |
| Driver viejo sin `status("rssi")` | `hasattr` lo detecta | se usa `config("rssi")` |
| Driver sin `active` | `getattr(..., None)` evita el error | se intenta conectar igual |
| WiFi se cae en marcha | `conectado()` pasa a `False` | `network_runner` llama `conectar()` |
| 45 s sin conectar | `conectar()` devuelve `False` | espera 2, 4, 8… hasta 60 s |
| `ifconfig()` falla | `ip()` devuelve `""` | la telemetría publica `"ip": None` |
| Sin módulo `network` (PC) | `_network()` lanzaría `ImportError` | solo se llama si se usa la radio |
| Reinicio en plena asociación | el driver queda a medias | el próximo arranque reactiva |
| Memoria baja | crear la WLAN puede fallar | el error sube a `main.py`, que reinicia |

## 9. Ejemplo narrado

**Arranque.** Se pulsa *Play* en Wokwi.

1. `main.py` llama `wifi_inicial()`, que construye
   `Wifi("Wokwi-GUEST", "", 45, lambda m: print("[ev] " + m))`.
2. `conectar_bloqueante(30)` crea la WLAN `STA_IF`, suma `intentos = 1`, enciende
   la radio y lanza `connect("Wokwi-GUEST", "")`.
3. A los 0.5 s y 1.0 s `isconnected()` todavía es `False` (DHCP en curso). A los
   **2.3 s** hay enlace y `ip()` devuelve `10.13.37.2`; se imprime
   `[ev] WiFi conectado: 10.13.37.2` y `wifi_inicial()` devuelve `True`.
4. `App` arranca, crea `app.wifi` y lanza `network_runner` y `mqtt_client`.

**Reconexión.** A las 10:42 el router se reinicia.

1. `conectado()` da `False`: el LCD muestra "Conectando WiFi".
2. `await conectar()` llama `connect(...)` y sondea cada 0.25 s. El primer
   `status()` es `1` (asociando) y se registra `[ev] WiFi estado=1`; los
   siguientes no cambian y no se repite el mensaje.
3. A los 1.4 s `status()` es `3` (con IP): se registra el cambio, `ip()` devuelve
   `10.13.37.2` y `conectar()` retorna `True`.
4. La tarea de red reconecta MQTT, publica el estado retenido y reenvía la cola
   offline.

**Señal.** `rssi()` prueba `status("rssi")`; si el driver no lo soporta, cae en
`config("rssi")` y devuelve `-62` dBm, que es "buena".

## 10. Preguntas frecuentes

**¿Por qué conectar de forma bloqueante al arrancar?**
Porque el DHCP del CYW43 falla si compite con timers, ISR y otras tareas. Con el
sistema en reposo, la conexión tarda ~2.3 s y es fiable.

**¿Por qué hay dos timeouts, 30 s y 45 s?**
30 s es el límite del arranque: no conviene congelar más la placa. 45 s es el de
la reconexión en marcha, donde el sistema sigue vivo.

**¿Qué pasa si el WiFi nunca conecta?**
El nodo arranca en modo local: mide, controla y carga igual. La telemetría se
guarda en la cola offline, el LCD muestra "Conectando WiFi" y la tarea de red
sigue reintentando con backoff.

**¿Por qué `conectado()` atrapa cualquier excepción?**
Porque una consulta de estado no debe tumbar el firmware. Si el driver falla, la
respuesta útil es "no conectado", no un error.

**¿Por qué `rssi()` puede devolver `None`?**
Porque no todas las versiones de MicroPython exponen `status("rssi")` ni
`config("rssi")`. `None` significa "no hay medición", distinto de `0`.

**¿El módulo distingue "sin red" de "contraseña mal"?**
No lo decide él: escribe el `status()` en el log y el operario interpreta el
número (`-2` = red no encontrada, `-3` = contraseña incorrecta).

**¿Por qué no usa `ssl` ni MQTT?**
Porque `net.py` solo entrega el enlace; el cifrado y el protocolo viven en
`mqtt_client.py`.
