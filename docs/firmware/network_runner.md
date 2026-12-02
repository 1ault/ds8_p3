# Módulo `network_runner.py` — el cadete de las comunicaciones

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí, con analogía y un valor real del proyecto.
> Archivo comentado: [`firmware/network_runner.py`](../../firmware/network_runner.py)
> Cliente MQTT: [`docs/firmware/mqtt_client.md`](mqtt_client.md)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes](#5-constantes)
6. [Clase `NetworkRunner` y métodos](#6-clase-networkrunner-y-métodos)
7. [Hardware y protocolos](#7-hardware-y-protocolos)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

La Pico W tiene que estar en la nube **sin que la red mande en el control**. El
cargador debe seguir limitando potencia aunque el WiFi se caiga, el broker no
responda o el reloj no esté sincronizado.

`network_runner.py` es la tarea que se ocupa exclusivamente de la
comunicación, en un bucle infinito:

1. Si no hay WiFi, muestra `Conectando WiFi` en el LCD y lo intenta con esperas
   crecientes.
2. Si el reloj no está en hora, lo sincroniza por NTP (o por HTTP `Date`).
3. Conecta el broker MQTT con reintentos, se suscribe a los comandos y deja
   configurado el **Last Will**.
4. Publica `online=true` (retenido) y emite el evento `online`.
5. Reenvía los mensajes que quedaron en la cola offline (`flush_queue`).
6. Espera a que la conexión se caiga, la cierra y vuelve al paso 1.

Además, una segunda tarea (`heartbeat`) imprime un latido cada 30 s con estado,
MQTT, cola, interrupciones y RAM.

- **Qué recibe:** el objeto `App` completo (con `wifi`, `clock`, `mqtt`,
  `store`, `display`, `persist`, `cp`, `inputs`).
- **Qué devuelve:** nada; son bucles permanentes.
- **Quién lo usa:** `App.run()` lanza `run()` como tarea `"red"` y `heartbeat()`
  como tarea `"latido"`.
- **Qué pasa si falla:** nada se propaga. Cada fallo se convierte en espera y
  reintento; el control eléctrico vive en otra tarea y no se entera.

## 2. Analogía cotidiana

Es el **cadete de la oficina** que cada mañana intenta llegar al correo. Si el
portón está cerrado (WiFi caído), espera un poco y vuelve, cada vez con más
paciencia (backoff: 2 s, 4 s, 8 s...). Cuando logra entrar, entrega la carta
"estoy disponible" (status online), reparte las cartas que se habían acumulado
en el cajón (`flush_queue`) y se queda esperando a que cierren para recomenzar.
Mientras tanto, cada 30 s avisa por radio "sigo vivo" (`heartbeat`).

Si el cadete se va y no vuelve, el correo publica la nota que dejó escrita:
"si no vuelvo, estoy offline" (el **Last Will**).

## 3. Glosario

| Término | Definición | Analogía | Ejemplo del proyecto |
|---|---|---|---|
| `asyncio` | Tareas cooperativas; se turnan en cada `await` | Mozo con varias mesas | `run()` e `heartbeat()` |
| `await` | Espera sin bloquear el resto | Esperar el microondas cocinando | `await asyncio.sleep(2)` |
| WiFi | Red inalámbrica local | El portón de la oficina | `Wokwi-GUEST` |
| DHCP | El router asigna IP | Portero que da habitación | `10.13.37.2` |
| NTP | Hora exacta por Internet | Llamar al reloj atómico | `pool.ntp.org` |
| RTC | Reloj interno de la Pico | Reloj de pared sin pilas | arranca en 2021 |
| MQTT | Mensajería publica/suscribe sobre TCP | Oficina de correos con casilleros | `broker.hivemq.com:1883` |
| Broker | Servidor MQTT | La oficina de correos | HiveMQ público |
| Tópico | "Casillero" con nombre | `pais/ciudad/persona/canal` | `ds8/evcharge/ev01/status` |
| QoS | Calidad de entrega: 0 sin acuse, 1 con acuse | Carta simple o certificada | eventos y comandos en QoS 1 |
| PUBACK | Acuse del broker para QoS 1 | Recibo firmado | `publicar(..., 1, ...)` |
| PINGREQ / PINGRESP | Latido del protocolo y su respuesta | "¿seguís ahí?" / "sí" | cada 30 s |
| Retenido (`retain`) | El broker guarda el último mensaje del tópico | Cartel pegado en la puerta | status online/offline |
| Last Will | Mensaje que el broker publica si el nodo se cae | Nota "si no vuelvo..." | `{"online": false}` |
| Backoff | Esperar cada vez más entre intentos | Insistir con más calma | 2, 4, 8, 16, 32, 60 s |
| Store-and-forward | Guardar sin red y reenviar después | Cajón de cartas pendientes | `pendientes.jsonl` |
| Cola FIFO | Primero entra, primero sale | Fila del banco | `take_queue()` |
| IRQ | Interrupción del hardware | Timbre que interrumpe | pulsadores de GP18/GP19 |
| FSM | Máquina de estados del cargador | Semáforo con reglas | `app.cp.state` |
| Latido | Línea periódica de diagnóstico | "Sigo vivo" por radio | cada 30 s |
| `%s` | Formato de texto (acepta bool y `None`) | Rellenar con letras | `estado=%s` |
| `%d` | Formato de entero | Rellenar con números | `cola=%d` |

## 4. Diagrama de flujo

```text
run()  (tarea "red", para siempre)
   |
   v
espera = 2 s
   |
   +-----------------------------------------------------------+
   |  while True:                                              |
   |                                                           |
   |  ¿wifi.conectado()? --no--> display "Conectando WiFi"     |
   |        |                     +--> conectar()              |
   |        |                          |-- falla --> sleep(2,4,8,...60)
   |        |                          |              continue
   |        |                          +-- ok --> espera = 2 s
   |        sí                                               |
   |        v                                                |
   |  ¿clock.synced? --no--> sync_any(NTP) --ok--> log "reloj sincronizado"
   |        |                        +-- falla --> log "reloj sin sincronizar"
   |        v                                                |
   |  conectar_con_reintentos(5 intentos, backoff 2..60)     |
   |        |-- False --> sleep(5 s) --> continue            |
   |        v                                                |
   |  publicar(status, online=true, QoS 1, retain=True)      |
   |  emit_event("online", {ip, boots})                      |
   |  flush_queue()                                          |
   |  esperar_caida()   <-- se bloquea hasta perder MQTT     |
   |  log "MQTT caido; reconectando"                         |
   |  mqtt.cerrar()                                          |
   +-----------------------------------------------------------+
   |
   v
vuelve al while True (sin WiFi, sin reloj, reconecta)


flush_queue()
   |
   +--> pendientes = store.take_queue()   (renombra a .sending)
   +--> ¿lista vacía? --sí--> return (no imprime nada)
   +--> log "reenviando N mensajes..."
   +--> por cada item i:
           publicar(item["t"], item["p"], QoS 1)
             |-- ok ------> siguiente
             +-- falla ---> enqueue(item[i:]) y return


heartbeat()  (tarea "latido")
   |
   +--> while True:
           sleep(30 s)
           log "latido estado=%s mqtt=%s cola=%d irq=%d mem=%d"
```

## 5. Constantes

`network_runner.py` no define constantes propias: lee todas de `config.py`.
Esta tabla es la de los valores que gobiernan su comportamiento.

| Constante | Valor | Unidad | Por qué ese valor / rango | Si se cambia |
|---|---|---|---|---|
| `MQTT_RETRY_MIN_S` | `2` | s | primer backoff; ni agresivo ni lento | menos: martillea el broker |
| `MQTT_RETRY_MAX_S` | `60` | s | tope del backoff (rango 10..300) | más: esperas eternas entre intentos |
| `MQTT_RETRY_PAUSE_S` | `5` | s | pausa tras agotar los 5 intentos | más: más tiempo sin nube |
| `MQTT_CONNECT_ATTEMPTS` | `5` | intentos | antes de pausar y recomenzar | más: el ciclo tarda más en reiniciar |
| `HEARTBEAT_S` | `30` | s | latido de diagnóstico (rango 5..300) | más o menos ruido en consola |
| `NTP_HOST` | `"pool.ntp.org"` | — | servidores NTP públicos | el reloj no sincroniza |
| `WIFI_SSID` | `"Wokwi-GUEST"` | — | red del simulador | sin WiFi; solo queda lo local |
| `T_STATUS` | `"ds8/evcharge/ev01/status"` | — | estado retenido + Last Will | el panel no ve online/offline |
| `T_CMD` | `"ds8/evcharge/ev01/cmd"` | — | único tópico al que se suscribe | no llegan comandos |
| `DEVICE_ID` | `"ev01"` | — | nombre del nodo en cada JSON | la nube no reconoce el nodo |
| `FIRMWARE_VERSION` | `"1.0.0"` | — | versión que se anuncia | el panel muestra otra versión |

**La secuencia de backoff completa**, con los valores del proyecto:

```text
intento de WiFi fallido 1 -> duerme  2 s, espera = min(4, 60) =  4
intento de WiFi fallido 2 -> duerme  4 s, espera = min(8, 60) =  8
intento de WiFi fallido 3 -> duerme  8 s, espera = min(16,60) = 16
intento de WiFi fallido 4 -> duerme 16 s, espera = min(32,60) = 32
intento de WiFi fallido 5 -> duerme 32 s, espera = min(64,60) = 60
intento de WiFi fallido 6 -> duerme 60 s, espera = 60 (tope)
```

## 6. Clase `NetworkRunner` y métodos

### Tabla resumen

| Elemento | Para qué | Entradas | Salidas | Quién lo usa |
|---|---|---|---|---|
| `__init__(app)` | guardar la referencia al controlador | `app` | — | `App.__init__` |
| `run()` | conectar, anunciar, reenviar y vigilar | — | — (bucle infinito) | tarea `"red"` |
| `flush_queue()` | reenviar la cola offline | — | — | `run()` |
| `heartbeat()` | latido de diagnóstico | — | — (bucle infinito) | tarea `"latido"` |

### `__init__(app)`

- **Para qué existe:** dar al módulo acceso al estado compartido sin pasar diez
  parámetros.
- **Entradas:** `app`, el objeto `App` ya construido.
- **Salidas:** ninguna (constructor).
- **Efectos secundarios:** solo guarda la referencia; no toca red ni LCD.
- **Errores:** ninguno.
- **Quién lo usa:** `App.__init__` → `self.network = NetworkRunner(self)`.
- **Llamada real:** `NetworkRunner(app)`.

### `run()`

- **Para qué existe:** mantener la nube conectada toda la vida del nodo,
  reintentando sin bloquear el control eléctrico.
- **Entradas:** ninguna (lee `config` y `app`).
- **Salidas:** ninguna; en la práctica no termina.
- **Efectos secundarios:**
  - LCD: `"Conectando WiFi"` / SSID mientras no haya red.
  - Radio WiFi: asocia y pide IP por DHCP.
  - Reloj: NTP o HTTP `Date`.
  - MQTT: conecta, se suscribe a `T_CMD` (QoS 1), configura Last Will.
  - Flash: `flush_queue()` lee y borra la cola; `emit_event("online")` escribe
    en `eventos.jsonl`.
  - Consola: una línea por evento.
- **Errores:** no lanza. Los fallos se traducen en `sleep` + `continue`; si algo
  inesperado subiera, `TaskRunner` lo registra como `tarea red fallo: ...`.
- **Quién lo usa:** `app.tasks.run(app.network.run(), "red")`.
- **Llamada real:** `app.tasks.run(app.network.run(), "red")`.
- **Orden exacto:** WiFi → reloj → MQTT → status online → evento online →
  flush_queue → esperar caída → cerrar.

### `flush_queue()`

- **Para qué existe:** vaciar la cola de mensajes guardados mientras no había
  red, respetando el orden original.
- **Entradas:** ninguna (`app.store` y `app.mqtt`).
- **Salidas:** ninguna.
- **Efectos secundarios:** `take_queue()` renombra `pendientes.jsonl` a
  `.sending` y lo borra; cada mensaje se publica con QoS 1.
- **Errores:** el fallo de un mensaje no se propaga. Se devuelven a la cola el
  mensaje actual y todos los siguientes (`pendientes[i:]`) y se corta el
  reenvío. Los anteriores ya se entregaron y no se repiten.
- **Quién lo usa:** solo `run()`.
- **Llamada real:** `await self.flush_queue()`.
- **Detalle fino:** el `for i, item in enumerate(pendientes)` usa `i` como
  "desde dónde devolver". Si falla el primero (`i = 0`), se devuelve todo; si
  falla el tercero (`i = 2`), se devuelven el tercero y los que siguen.

### `heartbeat()`

- **Para qué existe:** dejar en la consola una foto periódica del nodo para
  diagnosticar sin conectar la nube.
- **Entradas:** ninguna. Lee `app.cp.state` (FSM), `app.mqtt.conectado`,
  `app.store.queue_len()`, `app.inputs.count` y `mem_free()`.
- **Salidas:** ninguna; bucle infinito.
- **Efectos secundarios:** escribe una línea cada 30 s; `mem_free()` ejecuta
  `gc.collect()` y libera RAM.
- **Errores:** no lanza por sí mismo; un fallo de formato lo registra
  `TaskRunner` como `tarea latido fallo`.
- **Quién lo usa:** `app.tasks.run(app.network.heartbeat(), "latido")`.
- **Llamada real:** `app.tasks.run(app.network.heartbeat(), "latido")`.
- **Ejemplo de línea:**
  `[ev] latido estado=CHARGING mqtt=True cola=0 irq=7 mem=41000`.
  `estado` es `%s`, `mqtt` es `%s` (imprime `True`/`False`), `cola`, `irq` y
  `mem` son `%d`.

## 7. Hardware y protocolos

| Elemento | Detalle | En el proyecto |
|---|---|---|
| Radio | CYW43439 (CYW43), 2.4 GHz | `Wifi` en `net.py` |
| Red | SSID `Wokwi-GUEST`, sin contraseña | simulador con salida a Internet |
| IP | DHCP | `10.13.37.2` en Wokwi |
| NTP | UDP puerto 123 | `pool.ntp.org`, alternativa `time.google.com` |
| Respaldo de hora | HTTP puerto 80, cabecera `Date` | `www.google.com`, precisión 1 s |
| MQTT | TCP 1883, MQTT 3.1.1, sin TLS | `broker.hivemq.com` |
| Suscripción | `T_CMD` con QoS 1 | el broker confirma la suscripción |
| Publicación | QoS 1 con PUBACK; status además `retain=True` | 5 s de timeout de acuse |
| Last Will | `T_STATUS` + `{"device":"ev01","online":false}`, QoS 1, retenido | lo publica el broker si el nodo desaparece |
| Keepalive | PINGREQ cada 30 s; si se acumulan más de 3 sin PINGRESP, se declara caído | `esperar_caida()` se desbloquea |
| Consola | USB serie, 115 200 baudios | `log()` de `utils.py` |

**Qué es el Last Will, con ejemplo:** al conectar, el nodo le dice al broker:
"si esta conexión se corta sin despedirse, publicá esto en
`ds8/evcharge/ev01/status`". El mensaje es
`{"device": "ev01", "online": false}`, con QoS 1 y retenido. Si alguien
desenchufa la Pico, el broker lo publica unos segundos después y el panel ve el
nodo offline. Si el nodo se desconecta bien (`cerrar()`), el broker descarta la
voluntad.

## 8. Errores y casos límite

| Caso | Qué ocurre | Cómo se recupera |
|---|---|---|
| WiFi caído | LCD `Conectando WiFi`; backoff 2→60 s | reintenta en cada vuelta |
| WiFi vuelve | `espera` se resetea a 2 s | sigue con reloj y MQTT |
| NTP bloqueado | prueba HTTP `Date` | si falla, sigue con RTC y avisa |
| Reloj sin sincronizar | `iso` con fecha de 2021 | no es fatal; se corrige al sincronizar |
| Broker caído | 5 intentos con backoff y `False` | `sleep(5)` y recomienza el ciclo |
| Broker cae en sesión | `esperar_caida()` se desbloquea | `cerrar()` y vuelve al inicio |
| Pico desenchufada | el broker publica el Last Will | el panel ve `online:false` |
| Cola llena (200) | `enqueue` devuelve `False`; se descarta lo nuevo | la telemetría vieja se pierde antes que la flash |
| JSON roto en la cola | `take_queue()` devuelve `[]` y suma 1 a `errors` | el lote se pierde, la cola no se traba |
| Falla un mensaje del flush | se reencolan ese y los siguientes | se reintenta en el próximo ciclo |
| LCD ausente | `display.text` no hace nada | el nodo sigue sin pantalla |
| Tarea cancelada al apagar | `CancelledError` sube | `TaskRunner` la respeta |
| Memoria baja | `mem_free()` lo muestra en el latido | señal para revisar la cola |

## 9. Ejemplo narrado

Son las 08:00:00 y el nodo arranca con el router todavía apagado.

1. `run()` entra con `espera = 2`. `app.wifi.conectado()` devuelve `False`:
   el LCD muestra `Conectando WiFi` / `Wokwi-GUEST`.
2. `await app.wifi.conectar()` espera hasta 45 s y devuelve `False`. Duerme
   **2 s**, `espera` pasa a 4 y repite.
3. Al cuarto intento el router ya está: duerme 16 s y esta vez conecta con IP
   `10.13.37.2`. `espera` vuelve a **2 s**.
4. `app.clock.synced` es `False`: `sync_any("pool.ntp.org")` responde y el log
   dice `[ev] reloj sincronizado (ntp): 2026-05-01T08:00:41`.
5. `conectar_con_reintentos` conecta al broker al primer intento y se suscribe
   a `ds8/evcharge/ev01/cmd` con QoS 1.
6. Publica en `.../status`, QoS 1 y retenido:
   `{"device":"ev01","online":true,"fw":"1.0.0","ip":"10.13.37.2","boots":3}`.
7. Emite el evento `online` con `{"ip":"10.13.37.2","boots":3}`: se guarda en
   flash y se publica en `.../events`.
8. `flush_queue()` encuentra **18** mensajes guardados de la sesión anterior y
   los publica en orden; el log dice
   `[ev] reenviando 18 mensajes guardados offline`.
9. Se queda en `esperar_caida()`. A las 09:12 el router se reinicia: el
   keepalive acumula más de 3 PINGREQ sin respuesta, `esperar_caida()` se
   desbloquea, imprime `[ev] MQTT caido; reconectando`, cierra y vuelve al
   paso 1.
10. Mientras tanto, cada 30 s: `[ev] latido estado=CHARGING mqtt=True cola=0
    irq=7 mem=41000`.

## 10. Preguntas frecuentes

**¿Por qué hay backoff en el WiFi y también en el MQTT?**
Porque son dos fallos distintos. El WiFi puede estar caído (no hay router) y el
broker puede estar caído con WiFi sano. Cada uno tiene su propia espera.

**¿Qué pasa si el WiFi conecta pero el broker nunca responde?**
`conectar_con_reintentos` hace 5 intentos (duerme 2+4+8+16+32 = 62 s), devuelve
`False`, el bucle duerme 5 s más y recomienza: vuelve a probar WiFi y reloj.

**¿El nodo deja de cargar si no hay red?**
No. `run()` es una tarea más; el control del cargador corre en `ControlLoop` y
sigue midiendo y limitando potencia. Solo se pierde la telemetría en vivo, que
queda en la cola.

**¿Por qué se publica `status` con `retain=True`?**
Para que un panel que se conecta tarde reciba el último estado sin esperar el
próximo mensaje. El broker guarda un solo mensaje por tópico.

**¿Qué diferencia hay entre el evento `online` y el status?**
El status es estado de conexión (retenido y con Last Will). El evento `online`
es un hecho de dominio que queda en la flash y se publica en `events` con QoS 1.

**¿Por qué el latido espera primero y luego imprime?**
Para que el primer latido salga a los 30 s, cuando ya hay datos útiles, y no en
el arranque con cola y estado vacíos.

**¿Qué pasa con la cola si el nodo se reinicia en pleno flush?**
`take_queue()` renombra el archivo antes de leerlo: si se corta la luz, el lote
queda en `pendientes.jsonl.sending` y no se pierde el archivo original. El
próximo arranque ve la cola vacía y el `.sending` huérfano (no se reenvía, pero
tampoco se corrompe nada).

**¿Por qué `irq` puede quedar en 0?**
Porque `app.inputs.count` cuenta pulsadores atendidos desde el arranque. Si
nadie tocó nada, es 0.
