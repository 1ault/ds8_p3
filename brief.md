
















.venv\Scripts\python scripts\ver_tls.py


.\.venv\Scripts\python.exe -m backend.main --seed --puerto 8765



.\.venv\Scripts\python.exe -m backend.main --seed


0,18 USD por cada kWh
kWh kilovatio-hora

Ctrl+C y despues Ctrl+A

Ctrl+B





.venv\Scripts\python -c "import ssl,socket; c=ssl.create_default_context(); s=c.wrap_socket(socket.create_connection(('broker.hivemq.com',8883)),server_hostname='broker.hivemq.com'); x=s.getpeercert(); print(s.version(), s.cipher()[0]); print('firmado por:', dict(i[0] for i in x['issuer'])['organizationName']); print('vence:', x['notAfter'])"
TLSv1.2 ECDHE-RSA-AES128-GCM-SHA256
firmado por: Amazon
vence: Jan 31 23:59:59 2027 GMT



# resumen
.venv\Scripts\python -m pytest -q

# con el nombre de cada prueba
.venv\Scripts\python -m pytest -v



















Format specifiers
String Format


algunas preguntas seria bueno que me dieras. en el append brief.md.  



# BRIEF: QUÉ PRESENTAR (unos 9 minutos)

## Antes de empezar (5 min antes)

1. Backend: `.\.venv\Scripts\python.exe -m backend.main --puerto 8765`
2. Wokwi en VS Code: Play. Espera a ver `MQTT conectado con TLS (certificado verificado) a host.wokwi.internal:8884` (el broker local; si dice `broker.hivemq.com:8883`, se fue a HiveMQ y también sirve).
3. Panel abierto en `http://127.0.0.1:8765`, ya con sesión iniciada.
4. Una terminal lista con `.venv\Scripts\python -m pytest -q`.
5. Comprobado hoy: 94 pruebas OK, broker conectado, OCPP aceptado y billetera al día.

## En una frase

"Es un cargador de autos eléctricos inteligente: decide cuánta potencia dar
según el sol y la casa, cobra con manilla RFID (incluso sin internet) y se
controla y monitorea desde un panel web y la nube."

## El orden

| # | Muestras | Dices |
|---|---|---|
| 1 | Arquitectura | "Cuatro capas: la Pico W, el broker MQTT, el backend en Python con SQLite y el panel, y la nube (ThingSpeak). Es híbrido: la Pico habla primero con un broker local, dentro del backend, y HiveMQ queda de respaldo." |
| 2 | Circuito en Wokwi | "Sensores de sol, consumo, temperatura y distancia; relé, servo, LED, buzzer, LCD y lector RFID." |
| 3 | Monitor serie | "Se conecta al WiFi, sincroniza la hora, se conecta por TLS al broker y manda telemetría cada 5 segundos." |
| 4 | Panel | "Potencias en vivo, tarifa por kWh, costo de la sesión, gráfica y eventos." |
| 5 | **Blue Card** en el RFID | "La Pico revisa el saldo sola y empieza a cargar; el relé cierra." |
| 6 | **Red Card** | "Manilla bloqueada: se rechaza con un beep, sin preguntarle a nadie." |
| 7 | Modo **eco** y `demand_response` | "En eco solo usa el sobrante solar; la red le puede pedir que no pase de 2 kW." |
| 8 | DHT22 a 62 °C y luego **E-STOP** | "Por calor o emergencia el relé se abre al instante." |
| 9 | Botón SESIÓN | "Termina la sesión y la Pico cobra; el panel muestra el saldo nuevo." |
| 10 | `pytest -q` | "94 pruebas, sin necesitar la placa." |
| 11 | Cierre | Seguridad y "sin internet" (abajo). |

## Lo que tienes que destacar

- **Seguridad IoT:** todo el MQTT va cifrado con TLS (puerto 8883) y se
  valida el certificado del broker; los comandos van **firmados**
  (HMAC-SHA256), vencen a los 5 minutos y no se repiten; el panel tiene
  login; la Pico tiene **watchdog**.
- **Híbrido, local y nube:** el backend trae su propio broker MQTT (con
  TLS y una CA propia). La Pico se conecta ahí primero, así el panel sigue en
  vivo sin internet; el backend copia todo a HiveMQ y sube a ThingSpeak
  cuando hay red. En el panel arriba se ve «local ✓ · HiveMQ ✓».
- **Funciona sin internet:** carga, protege y **cobra** sola con una copia
  firmada de los saldos; guarda hasta 200 mensajes y los manda al volver.
  Probado en vivo.
- **Unix time:** la Pico lo calcula en `clock.py` (NTP, más un contador de ms);
  cada dato lleva `ts_ms` y en SQLite se guarda la hora del nodo y la de
  llegada.
- **Librerías:** en la Pico ninguna externa (MQTT, LCD, RFID y firma son
  nuestros); en el backend solo `aiohttp` y `paho-mqtt`.
- **OCPP 1.6J:** el backend traduce el cargador al protocolo estándar de la
  industria.

## Si preguntan "¿qué falta?"

"Un broker privado, pago real con pasarela, actualización remota firmada
(OTA) y la certificación eléctrica. Son proyectos en sí mismos; el prototipo
demuestra el control, el monitoreo, el cobro y la seguridad."

## Si algo falla en vivo

- Wokwi no conecta: Stop y Play otra vez.
- El panel dice "sin datos nuevos": espera 10 s o reinicia la simulación.
- Plan B: mostrar la tabla de pruebas en vivo de `docs/pruebas.md` (Bitácora).



# Para la presentación

## 1. Cómo funciona el open_connection (abrir la conexión)

Es la línea con la que la Pico se conecta al broker MQTT. Está en
`firmware/mqtt_client.py`, en `conectar()`:

```python
self._lector, self._escritor = await asyncio.open_connection(
    self.host, self.port, ssl=contexto, server_hostname=self.host)
```

Qué pasa, paso a paso:

1. **Abre un socket TCP** contra `broker.hivemq.com`, puerto **8883**.
2. **Hace el saludo TLS** (el cifrado). Antes se arma el `contexto`:
   - `CERT_REQUIRED`: el broker tiene que mostrar un certificado válido;
   - `load_verify_locations(cadata=...)`: la única CA en la que confiamos es
     *Amazon Root CA 1*, guardada dentro de `config.py` (`MQTT_CA`);
   - `server_hostname`: el certificado tiene que ser de `broker.hivemq.com`
     y no de otro sitio.
   Si algo falla, no se manda ni un byte de MQTT.
3. **Devuelve dos objetos**: un *lector* (para recibir) y un *escritor*
   (para mandar). Por ahí viajan después los paquetes MQTT.
4. Recién entonces la Pico manda el paquete **CONNECT** (con su id, el
   *keepalive* y el "testamento" que publica `offline` si se cae) y espera
   el **CONNACK** del broker.

Por qué `await`: mientras espera la red, la Pico **no se congela**. asyncio
le da el turno a las otras tareas (control de carga, botones, LCD). Es como
un mozo que atiende otras mesas mientras la cocina prepara.

Por qué un cliente MQTT propio: MicroPython no trae uno completo. El nuestro
hace lo necesario: conectar, suscribirse, publicar con QoS 0 y 1, mantener
viva la conexión y reconectar esperando cada vez más (2 s, 4 s... hasta 60 s).

Antes de abrir la conexión se hace `gc.collect()`: el saludo TLS pide de
golpe unos 40 KB seguidos de RAM, y la Pico solo tiene 264 KB.

El backend hace lo mismo con la librería `paho-mqtt` y `tls_set()`, que
valida con las CA de Windows.

> Si "open connector" se refiere a **OCPP** (Open Charge Point Protocol):
> es el protocolo estándar con el que un cargador habla con el sistema
> central del operador. Lo implementamos en el backend (OCPP 1.6J, por
> WebSocket); la Pico no lo habla directo. Ver `docs/ocpp_rfid.md`.


## 2. Dónde está el Unix time

**En la Pico: `firmware/clock.py`, clase `Clock`.**

- Al arrancar, la Pico no sabe la hora (cree que es 2021). La pide por
  **NTP**; si NTP no responde, la saca de la cabecera `Date` de una página
  HTTP.
- Guarda un **ancla**: los segundos Unix de ese momento (`_base_s`) y el
  contador interno de milisegundos de la placa (`_base_ticks`).
- Cada vez que hace falta la hora, `now()` calcula:

  ```
  unix_ms = _base_s * 1000 + (ticks_ms() - _base_ticks)
  ```

  y devuelve el número y el texto ISO, por ejemplo `1796164649491` y
  `"2026-12-01T22:37:29.491Z"`.
- **El detalle curioso:** MicroPython cuenta desde el **1/1/2000** y Unix
  desde el **1/1/1970**. La diferencia son **946 684 800 segundos** (30 años
  con 7 bisiestos). Está en `_EPOCH_OFFSET` y se detecta sola: en la PC
  (pruebas) vale 0 y en la Pico vale 946684800.
- Todo es **entero**: la Pico usa floats de 32 bits, que no alcanzan para
  13 dígitos de milisegundos sin perder precisión.
- Se resincroniza cada **30 minutos**, porque el TLS y el vencimiento de los
  comandos dependen de la hora.

**Dónde viaja:** `app._stamp()` le pone a cada mensaje `ts_ms` (Unix en ms),
`iso`, `seq` y `synced`.

**Dónde queda guardado:** en SQLite (`sql/schema.sql`) cada lectura tiene
dos horas:
- `ts_nodo`: la hora Unix que puso la Pico (cuándo pasó);
- `ts_recepcion`: la hora Unix del backend (cuándo llegó).

Así, si un dato llega tarde (de la cola offline), igual queda en su lugar
del histórico. La clave única `(dispositivo, seq, ts_nodo)` evita guardarlo
dos veces.


## 4. ¿Funciona sin internet?

**Sí. Y con el modo híbrido, el panel también.**

El backend trae su propio broker MQTT (puerto 8884, con TLS). La Pico se
conecta ahí primero, así que, aunque se caiga internet, la Pico y el backend
siguen hablándose dentro de la misma computadora: panel en vivo, comandos y
cobro. Lo único que se pierde es la parte de internet: HiveMQ, ThingSpeak y
TalkBack. Cuando vuelve, el backend vuelve a copiar a HiveMQ y a subir a
ThingSpeak.

Cómo explicarlo: "Hay dos caminos. El corto es por la computadora, el largo
es por internet. La Pico prueba primero el corto; si el backend está
apagado, usa el largo. Y cuando hay internet, el backend manda una copia
por el largo, para que la nube vea lo mismo."

Si la Pico se queda **sin ningún broker** (backend apagado y sin internet):

**Sigue funcionando en la Pico:**
- el control de carga completo: sensores, estados, reparto solar, relé, LCD,
  LED, buzzer y botones;
- la parada de emergencia y el corte por temperatura;
- **el RFID y el cobro**: la Pico tiene su propia copia de los saldos;
- el registro en la flash y la hora (sigue contando desde la última
  sincronización).

**Se guarda para después:** telemetría, eventos y ACK van a una cola en la
flash (hasta 200 mensajes). Al volver, se mandan en orden y el backend no
duplica nada.

**Cómo se cobra sin internet:**
1. El backend manda a la Pico la lista de manillas con su saldo, **firmada**
   con una clave secreta y **retenida** en el broker.
2. La Pico la guarda en la flash. Una lista vieja o con firma falsa se
   descarta: nadie puede subirse el saldo.
3. Al pasar la manilla, la Pico decide sola. Si el gasto llega al saldo,
   corta con `saldo agotado`.
4. Al terminar, anota el cobro como pendiente con un número de pago.
5. Cuando vuelve internet, el backend cobra y la lista nueva trae ese pago
   como "cobrado". El número de pago evita cobrar dos veces.

Analogía: un kiosco de feria sin señal. El cajero tiene la libreta de
saldos, anota cada venta en una hoja aparte y, al volver a la oficina,
entrega la hoja.

**Lo probamos en vivo:** con la Pico apuntando a un broker que no existe, la
manilla amarilla (0,01 USD) cargó, se cortó por `saldo agotado` y al pasarla
otra vez se rechazó. La azul cobró 0,029 USD. Al volver la conexión, la Pico
reenvió 52 mensajes y el saldo quedó igual en los dos lados: 9,936 USD.

**Lo que no funciona sin ningún broker:** el panel deja de ver datos nuevos,
los comandos remotos no llegan, ThingSpeak no recibe nada y las recargas del
panel no le llegan a la Pico hasta que vuelve.

**Límites, dichos con honestidad:** si el corte llena la cola de 200
mensajes, el fin de alguna sesión puede perderse y el backend no lo cobra.
Y si la Pico nunca recibió la lista de saldos, no acepta manillas (el botón
de sesión sí funciona).

Si preguntan por qué no Mosquitto: "Escribimos un broker mínimo dentro del
backend (`backend/broker_local.py`), así no hay que instalar nada. Hace solo
lo que usamos: QoS 0 y 1, retenidos, testamento y TLS."


## 5. ¿Usamos librerías externas?

**En la Pico: ninguna.** Solo lo que ya trae MicroPython:

| Módulo | Para qué |
|---|---|
| `machine` | pines, ADC, PWM, I2C, SPI, Timer y watchdog |
| `network` | el Wi-Fi |
| `asyncio` | varias tareas a la vez sin hilos |
| `ssl`, `socket` | el TLS y la hora por HTTP |
| `ntptime` | la hora por NTP |
| `dht` | el sensor de temperatura DHT22 |
| `hashlib`, `binascii` | SHA-256 para la firma y la CA en base64 |
| `json`, `os`, `time`, `gc` | datos, archivos, tiempo y memoria |

Todo lo demás **lo escribimos nosotros**: el cliente MQTT (`mqtt_client.py`),
el driver del LCD (`lcd_i2c.py`), el driver del lector RFID MFRC522
(`rfid.py`), la firma HMAC-SHA256 (`utils.py`) y la billetera
(`billetera.py`). Razón: en la Pico cada librería ocupa RAM, y así
entendemos y controlamos cada parte.

**En el backend (PC): solo dos** (`requirements.txt`):

| Librería | Para qué |
|---|---|
| `aiohttp` | el servidor web del panel (API y datos en vivo) y las llamadas a ThingSpeak |
| `paho-mqtt` | conectarse al broker MQTT por TLS |

El resto es la biblioteca estándar de Python: `sqlite3` (la base de datos),
`hmac` y `hashlib` (firmas), `ssl`, `asyncio`, `json`. OCPP también lo
escribimos nosotros, sobre el WebSocket de aiohttp.

**Solo para desarrollo** (`requirements-dev.txt`; no hacen falta para correr
el sistema): `pytest` (las 94 pruebas), `mpremote` (subir el firmware),
`websockets`, `pymupdf` y `matplotlib` (scripts y gráficos del informe).

Frase corta para el jurado:
> "En la Pico no usamos ninguna librería externa: el cliente MQTT, los
> drivers del LCD y del RFID y la firma de los comandos los escribimos
> nosotros. El backend usa solo dos: aiohttp para el panel y paho-mqtt
> para el broker."





## 6. Cómo explicar OCPP (Open Charge Point Protocol)

**Qué es, en una frase:** el idioma estándar con el que los cargadores de
autos eléctricos hablan con el sistema central del operador, la **CSMS**
(*Charging Station Management System*). Lo usan los cargadores comerciales de
todo el mundo, así que un cargador que habla OCPP se puede conectar a
cualquier operador sin cambiar nada.

**Analogía:** es como el USB de los cargadores. No importa la marca del
cargador ni la del sistema central: si los dos hablan OCPP, se entienden.

**Qué hace la CSMS con OCPP:**
- da de alta el cargador (`BootNotification`);
- autoriza la tarjeta o manilla (`Authorize`);
- numera cada carga (`StartTransaction` / `StopTransaction`);
- recibe la energía medida cada 30 s (`MeterValues`);
- y desde lejos puede pedir que empiece, termine o baje de potencia
  (`RemoteStartTransaction`, `RemoteStopTransaction`, `SetChargingProfile`).

**Cómo viaja:** mensajes JSON por **WebSocket** (por eso "1.6**J**", de JSON).
Cada mensaje lleva un id único para casar pedido y respuesta.

**Cómo lo hicimos nosotros (lo importante):** la Pico **no** habla OCPP. El
**backend hace de traductor** (gateway):

```
Pico W --MQTT--> HiveMQ --MQTT--> backend (gateway OCPP) --WebSocket--> CSMS
```

- Lo que la Pico manda por MQTT se traduce a OCPP: pasa una manilla → 
  `Authorize` + `StartTransaction`; telemetría → `MeterValues`; fin de
  sesión → `StopTransaction`; cambio de estado → `StatusNotification`.
- Lo que pide la CSMS se traduce a comandos MQTT firmados:
  `RemoteStopTransaction` → `stop`; `SetChargingProfile` → `demand_response`.

**Por qué en el backend y no en la Pico:**
1. WebSocket + JSON + TLS juntos no entran cómodos en la RAM de la Pico.
2. Así no perdemos el panel, SQLite ni ThingSpeak.
3. Wokwi en la web corre en la nube y no llega a la computadora; la Pico solo
   habla con el broker, como siempre.

**La CSMS:** como no tenemos un operador real, el backend trae una **CSMS de
demo** (`backend/ocpp_csms.py`) en `ws://127.0.0.1:8765/ocpp/ev01`. Para usar
una real solo se cambia la dirección en el `.env` (`OCPP_URL`).

**Reglas de seguridad que conviene decir:**
- **La Pico conserva el veto:** si hay E-STOP, falla, calor o no hay auto,
  rechaza el `start` aunque lo pida la CSMS.
- Si la CSMS se cae, las transacciones esperan en cola y salen al volver.
- Con una CSMS real se usa clave (`OCPP_PASSWORD`) y `wss://` cifrado
  (`OCPP_TLS=1`): perfiles de seguridad 1 y 2 de OCPP.

**Cómo mostrarlo en vivo:**
- En el panel, la tarjeta de OCPP: conectado, aceptado y el estado del
  conector (`Preparing`, `Charging`…).
- Pasa la Blue Card y luego:
  `.venv\Scripts\python -m backend.cli ocpp`
  Se ven `Authorize`, `StartTransaction`, los `MeterValues` y, al terminar,
  `StopTransaction`.

**Frase para el jurado:**
> "OCPP es el estándar de la industria para que un cargador hable con su
> operador. Nuestra Pico habla MQTT y el backend lo traduce a OCPP 1.6J, así
> que este prototipo se podría conectar a una plataforma de carga real
> cambiando solo una dirección."

**Si preguntan qué no hace:** es un OCPP 1.6J mínimo; no implementa `Reset`,
`GetConfiguration` ni la lista local de tarjetas, y OCPP 2.0.1 queda fuera.
