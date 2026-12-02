# El lector RFID, el pago y OCPP

Este documento cuenta cómo funcionan dos cosas del cargador: que el usuario
se identifique acercando una tarjeta o una manilla, y que la carga se
descuente de un saldo. También explica cómo el cargador habla **OCPP 1.6J**
con un sistema central, sin que la Pico tenga que saber nada de OCPP.

Lo primero: **el RFID y el saldo ya funcionan**. La manilla pasa por el
firmware, viaja por MQTT como un evento más y el backend cobra en SQLite:

```text
manilla -> MFRC522 -> firmware (rfid.py + control.py) -> evento MQTT -> backend -> SQLite
```

El RFID no necesita OCPP para funcionar, y el "pago" es un saldo prepago
simulado: se recarga con la CLI o el panel y se descuenta al terminar cada
sesión. No se mueve dinero real. OCPP es una capa opcional que va encima:
cuando está encendida, el backend le cuenta todo a una CSMS y es ella la que
decide si una manilla puede cargar.

## Qué hay en el circuito

| Pieza | ¿Está en `diagram.json`? | Dónde |
|---|---|---|
| El relé | ✅ sí | junto al LED de salida del auto; `IN` a GP2, `COM` al riel de 3V3 y `NO` hacia `rEV` |
| El lector RFID MFRC522 | ✅ sí | debajo de la breadboard derecha, por SPI1 (GP8, GP10, GP11) con CS en GP13 y RST en GP9 |
| OCPP | no es una pieza | es software del backend: `backend/ocpp_gateway.py` y `backend/ocpp_csms.py` |

En Wokwi el lector es el
[`board-mfrc522`](https://docs.wokwi.com/parts/board-mfrc522). Simula
tarjetas MIFARE de 13,56 MHz con un UID fijo, que es el mismo tipo de chip
que lleva una manilla real. Durante la simulación haces clic en el lector,
eliges una tarjeta y pulsas **Tap** (la acerca medio segundo) o activas
**Hold** (la deja apoyada).

### Cómo está conectado

| MFRC522 | Pico W | Para qué |
|---|---|---|
| `3.3V` | el riel de 3V3 de la breadboard derecha | alimentación (el MFRC522 no admite 5 V) |
| `RST` | `GP9` | reinicio, activo en bajo |
| `GND` | `GND.3` | tierra |
| `MISO` | `GP8` | datos del lector a la Pico (SPI1 RX) |
| `MOSI` | `GP11` | datos de la Pico al lector (SPI1 TX) |
| `SCK` | `GP10` | reloj de SPI1 |
| `SDA` (selección del chip) | `GP13` | la Pico lo baja en cada transferencia |
| `IRQ` | sin conectar | el firmware pregunta cada 250 ms en vez de esperar una interrupción |

El lector va por **SPI1**, el bus SPI por hardware de la Pico, a 1 MHz. Ese
bus solo acepta ciertos pines (SCK en GP10 o GP14, MOSI en GP11 o GP15, MISO
en GP8 o GP12), y por eso MISO sale de GP8 aunque su cable cruce los de GP9
y la tierra. En una primera versión probamos un bloque seguido de GP9 a GP13
con SPI por software para que los cables no se cruzaran, pero ahí MISO y SCK
caían en pines que SPI1 no acepta; preferimos el bus por hardware.

### Las tarjetas de prueba

Wokwi trae varias tarjetas listas. Les dimos un papel a cada una:

| Tarjeta | UID | En SQLite (`idtags`) | Qué hace la Pico |
|---|---|---|---|
| Blue Card | `01:02:03:04` | Manilla azul, 10,00 USD | carga |
| Green Card | `11:22:33:44` | Manilla verde, 5,00 USD | carga |
| Yellow Card | `55:66:77:88` | Manilla amarilla, 1,00 USD (poco saldo) | carga hasta que se acaba el saldo |
| Red Card | `AA:BB:CC:DD` | Manilla roja, bloqueada | rechaza (`bloqueada`) |
| NFC Tag | `04:11:22:33:44:55:66` | no existe | rechaza (`desconocido`) |
| Key Fob | `C0:FF:EE:99` | no existe | rechaza (`desconocido`) |

La tabla vive en el backend, pero la Pico tiene una copia: el backend se la
manda firmada por el tópico `idtags` cada vez que algo cambia.

Solo la Blue Card deja cambiar su UID (con el atributo `uid`); las demás
siempre tienen el mismo. El driver lee UID de 4 bytes y de 7 bytes (la
etiqueta NFC).

## Cómo funciona una carga pagada con manilla

1. El auto llega y el cargador pasa a `CONNECTED`.
2. El usuario acerca su manilla. `firmware/rfid.py` lee el UID y lo deja
   siempre en el mismo formato: `01:02:03:04`.
3. `RfidService` (en `firmware/control.py`) le pregunta a la billetera de
   la Pico (`firmware/billetera.py`), que tiene la copia de los saldos:
   - si la manilla no está, está bloqueada o no le queda saldo, publica
     `rfid_denegado` con el motivo, suena un beep grave y no pasa nada más;
   - si puede cargar, abre la sesión, publica el evento `rfid` con el UID,
     el nombre y el saldo, y suena un beep de confirmación. En el segundo
     siguiente el cargador pasa a `CHARGING`.
4. Mientras carga, si lo gastado llega al saldo, la Pico corta la sesión
   sola con el motivo `saldo agotado`. El backend, además, revisa la manilla
   en `idtags` al recibir el evento `rfid`, como segundo control: si no la
   aceptaría, registra `rfid_rechazado` y manda `stop`. Con OCPP encendido,
   este paso lo hace la CSMS con `Authorize` (más abajo está el detalle).
5. Al terminar la sesión (botón, comando, auto que se va, saldo agotado o
   falla), la Pico anota el cobro como pendiente y el `session_end` sale con
   `uid`, `idtag`, el número de pago (`pago`) y el saldo que le queda. El
   backend guarda la sesión en `sesiones_carga`, descuenta el costo del
   saldo y publica la lista nueva, con ese pago marcado como cobrado.
6. El panel muestra las manillas, su saldo y la última transacción.

Algunas decisiones que conviene conocer:

- **El nodo decide con su copia de los saldos.** Así autoriza y cobra
  aunque no haya internet; el detalle está en
  [`arquitectura.md`](arquitectura.md#cómo-se-cobra-sin-internet). Si la
  Pico nunca recibió la lista, no acepta ninguna manilla.
- **Una presentación es una sola sesión.** Si el mismo UID se sigue viendo
  durante 3 segundos (`RFID_DEBOUNCE_MS`), se toma como la misma
  presentación. Volver a pasarla con la sesión abierta no abre otra ni la
  cierra: la sesión se termina con el botón SESIÓN, el comando `stop` o
  retirando el auto.
- **Se cobra una sola vez.** El cobro va en la misma transacción que guarda
  el `session_end`, y ese evento es único en la base. Si el nodo lo reenvía
  desde su cola offline, choca con el `UNIQUE` y no se vuelve a cobrar. Y si
  llega con otro `seq` (por ejemplo, tras reiniciar el simulador), el número
  de pago (`pago_id`) ya está guardado y tampoco se cobra.
- **El saldo nunca queda negativo.** Si la sesión cuesta más de lo que
  queda, el saldo baja a 0 y la siguiente sesión se rechaza hasta recargar.
- **Las sesiones abiertas con el botón o por comando no se cobran.** Salen
  sin `uid` y nadie paga.

### Las tablas

```text
idtags(uid, nombre, saldo_usd, activo, creado_en)
sesiones_carga(..., uid, idtag, saldo_restante_usd, pago_id)
```

`idtags` trae las cuatro manillas de demostración. Se cargan con
`INSERT OR IGNORE`, así que reiniciar el backend no pisa un saldo recargado.
A una base creada antes del RFID, el backend le agrega las columnas
nuevas de `sesiones_carga` (`uid`, `idtag`, `saldo_restante_usd` y `pago_id`) al arrancar (revisa `PRAGMA table_info` y solo
hace `ALTER TABLE` si faltan). No se borra nada.

### Recargar, bloquear y consultar

Desde la terminal:

```powershell
.venv\Scripts\python -m backend.cli rfid listar
.venv\Scripts\python -m backend.cli rfid recargar 01:02:03:04 10
.venv\Scripts\python -m backend.cli rfid bloquear AA:BB:CC:DD
.venv\Scripts\python -m backend.cli rfid desbloquear AA:BB:CC:DD
.venv\Scripts\python -m backend.cli sesiones
.venv\Scripts\python -m backend.cli pagos
.venv\Scripts\python -m backend.cli pagos 01:02:03:04
```

`pagos` es el historial de pagos: cada carga pagada con manilla, con la
fecha, la energía, lo cobrado y el saldo que quedó, más el total que pagó
cada manilla. Con un UID muestra solo los de esa manilla. Los montos van
con 3 decimales, porque en la demo una carga cuesta centavos (0,029 USD).

En el panel está la misma información en la sección **Historial de pagos**,
con un selector para ver una sola manilla. Se actualiza sola cada vez que
termina una sesión pagada.

Desde la API (la misma que usa el panel):

| Ruta | Qué hace |
|---|---|
| `GET /api/idtags` | las manillas con su saldo y la última transacción |
| `GET /api/pagos` | el historial de pagos y el total por manilla; `?uid=01:02:03:04` filtra por manilla y `?n=` limita la cantidad |
| `POST /api/idtags/recargar` | recarga, con un cuerpo como `{"uid": "01:02:03:04", "monto": 5}` |

Nada de esto mueve dinero real; sirve para mostrar una transacción completa.

## OCPP 1.6J

OCPP es el protocolo con el que los cargadores de verdad hablan con su
sistema central, la **CSMS** (*Charging Station Management System*). La CSMS
es la que da de alta los cargadores, autoriza las tarjetas, numera cada carga
y puede pedir desde lejos que una carga empiece, termine o baje de potencia.

### Dónde vive: en el backend, no en la Pico

Había tres formas de hacerlo y elegimos la primera:

| Opción | Qué pasa |
|---|---|
| **A. Gateway en el backend** (la elegida) | la Pico sigue hablando solo MQTT y el backend traduce a OCPP |
| B. MQTT y OCPP a la vez en la Pico | WebSocket, JSON y TLS juntos no entran cómodos en la RAM de la Pico W |
| C. Solo OCPP | se pierden el panel, SQLite y ThingSpeak, y habría que rehacer todo |

La opción A tiene otra ventaja que pesa mucho en la demo: Wokwi en el
navegador corre en la nube y **no puede llegar a `127.0.0.1`**. Con el
gateway eso da igual, porque la Pico nunca le habla a la CSMS; solo habla con
HiveMQ, como siempre.

```text
Pico W --MQTT--> HiveMQ --MQTT--> backend (gateway OCPP) --WebSocket--> CSMS
```

### La CSMS de demo

Para mostrar OCPP sin depender de un servicio externo, el mismo backend trae
una CSMS muy básica en `backend/ocpp_csms.py`. Escucha en:

```text
ws://127.0.0.1:<WEB_PORT>/ocpp/ev01
```

`ev01` es el identificador del cargador (`OCPP_CP_ID`). El gateway se conecta
a ella igual que se conectaría a una de verdad, así que cambiar a una CSMS
real es solo cambiar la dirección en el `.env`.

La CSMS de demo autoriza con la misma tabla `idtags`: una manilla con saldo
es `Accepted`, una bloqueada o sin saldo es `Blocked` y una que no existe es
`Invalid`. Las sesiones sin manilla (el botón o el panel) van con el idTag
`LOCAL` y se aceptan sin cobrar, igual que antes.

### Cómo se traduce cada cosa

Lo que manda el cargador:

| Lo que llega por MQTT | Lo que sale por OCPP |
|---|---|
| el gateway se conecta | `BootNotification`, el estado del conector y un `Heartbeat` cada minuto |
| evento `state` | `StatusNotification` (`AVAILABLE` → `Available`, `CONNECTED` → `Preparing`, `CHARGING` → `Charging`, `PAUSED` → `SuspendedEVSE`, `FAULT` → `Faulted`) |
| evento `rfid` | `Authorize` y, si la CSMS acepta, `StartTransaction` |
| evento `session_start` (botón) | `StartTransaction` con idTag `LOCAL` |
| telemetría con una sesión que nadie anunció | `StartTransaction` (es un `start` del panel, la CLI o TalkBack) |
| telemetría durante la carga | `MeterValues` cada 30 s: energía, potencia y temperatura |
| evento `session_end` | `StopTransaction` |

Lo que pide la CSMS:

| Pedido OCPP | Comando MQTT |
|---|---|
| `RemoteStartTransaction` | `start` |
| `RemoteStopTransaction` | `stop` |
| `SetChargingProfile` | `demand_response:<kW>` (si viene en amperios, se multiplica por 230 V) |
| `ClearChargingProfile` | `demand_response:off` |

La respuesta a la CSMS (`Accepted` o `Rejected`) sale del ACK de la Pico. El
contador de energía de OCPP es el `total_kwh` que ya manda la Pico, pasado a
Wh, así que no hace falta calcular nada aparte.

### Las reglas que evitan líos

- **Un solo dueño de los comandos.** El gateway nunca publica en MQTT por su
  cuenta. Todo pasa por el mismo `CommandService` del panel, con origen
  `ocpp`, y queda registrado en la tabla `comandos` como cualquier otra
  orden.
- **Un solo lugar decide sobre la manilla.** Con OCPP encendido, el backend
  deja de revisar el saldo por su lado y manda la CSMS. Si no, podrían salir
  dos `stop` por la misma manilla.
- **Nada de dobles.** Un `RemoteStartTransaction` con una carga en curso se
  rechaza, y un `RemoteStopTransaction` con un número de transacción que no
  es el actual también.
- **La Pico conserva el veto.** Si hay E-STOP, falla, demasiado calor o no
  hay auto, la Pico rechaza el `start` en su ACK y la CSMS recibe `Rejected`.
  Ninguna orden remota puede saltarse eso.
- **Sin conexión no se pierde la carga.** Si la CSMS no responde, la manilla
  se autoriza con la tabla `idtags`, y los `StartTransaction` y
  `StopTransaction` esperan en una cola para salir en orden cuando vuelva la
  conexión. Los `MeterValues` y los cambios de estado viejos no se guardan,
  porque ya no le sirven a nadie.
- **Reconexión.** Si se cae el WebSocket, el gateway reintenta a 1, 2, 4… y
  hasta 60 segundos, y al volver repite el `BootNotification`.
- **Cada mensaje tiene su propio id.** Es un `uuid4` nuevo cada vez, y hay
  un solo pedido esperando respuesta a la vez, como pide OCPP 1.6.

### Lo que se guarda

```text
sesiones_carga(..., ocpp_transaction_id)
ocpp_mensajes(ts, dispositivo, direccion, tipo, mensaje_id, accion, payload)
```

`ocpp_transaction_id` es el número que dio la CSMS para esa sesión.
`ocpp_mensajes` es la bitácora de todo lo que va y viene: `tx` es lo que
mandó el cargador y `rx` lo que llegó de la CSMS. La columna nueva se agrega
sola a una base vieja, con la misma migración del RFID.

### Cómo se enciende

En el `.env`:

```text
OCPP_ENABLED=1        # enciende el gateway
OCPP_CSMS_DEMO=1      # el backend también hace de CSMS en /ocpp/<id>
OCPP_URL=             # vacío = la CSMS de demo; si no, ws:// o wss:// de la CSMS real
OCPP_CP_ID=ev01
OCPP_TLS=0            # 1 = exige wss://
OCPP_PASSWORD=        # clave Basic Auth del cargador (perfil de seguridad 1)
```

Con todo apagado (que es lo que trae `.env.example`), el backend funciona
exactamente como antes.

Para usar una CSMS real: `OCPP_URL=wss://csms.ejemplo.com/ocpp`,
`OCPP_TLS=1`, la clave en `OCPP_PASSWORD` y `OCPP_CSMS_DEMO=0`. El gateway le
agrega `/ev01` a la dirección.

### Cómo mirarlo

- El panel muestra, debajo de las manillas, si el gateway está conectado, el
  estado del conector y la transacción abierta.
- `GET /api/ocpp` devuelve lo mismo, más los últimos mensajes.
- `python -m backend.cli ocpp` muestra la bitácora en la terminal, y
  `python -m backend.cli sesiones` ya incluye `ocpp_transaction_id`.
- Para hacer de CSMS a mano, la API `POST /api/ocpp/remoto` le pide algo al
  cargador. Por ejemplo, para bajar la carga a 3,7 kW:

```json
{"accion": "SetChargingProfile",
 "payload": {"connectorId": 1, "csChargingProfiles": {
   "chargingProfileId": 1, "stackLevel": 0,
   "chargingProfilePurpose": "TxDefaultProfile", "chargingProfileKind": "Absolute",
   "chargingSchedule": {"chargingRateUnit": "W",
     "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 3700}]}}}}
```

Solo acepta los cuatro pedidos de la tabla de arriba.

### Lo que no hace

Es un OCPP 1.6J mínimo, pensado para la demo:

- No implementa `Reset`, `ChangeAvailability`, `GetConfiguration`,
  `TriggerMessage`, `UpdateFirmware` ni la lista local de tarjetas; a esos
  pedidos responde `NotImplemented`.
- De un perfil de carga solo usa el límite del primer periodo, no la agenda
  completa.
- El modo `fast` del firmware ignora `demand_response`, así que en ese modo
  un `SetChargingProfile` no baja la potencia.
- OCPP 2.0.1 queda fuera: es bastante más grande y no le suma nada a la
  demo.
- La CSMS de demo no es una CSMS de verdad: no factura, no guarda usuarios y
  numera las transacciones a partir de la más alta que haya en la base.

## Qué está hecho y qué no

1. ✅ **El diagrama.** El relé y el MFRC522 por SPI1, en `diagram.json` y en
   ds8_p3.
2. ✅ **El backend.** La tabla `idtags` con sus manillas de ejemplo, la
   migración de `sesiones_carga`, el cobro al terminar la sesión, la CLI
   `rfid`, el historial `pagos` y las API `/api/idtags` y `/api/pagos`.
3. ✅ **El firmware.** El driver `rfid.py`, `RfidService` en el ciclo de
   control y la billetera (`billetera.py`), que autoriza y cobra sin
   internet.
4. ✅ **El panel.** Las manillas, su saldo, la última transacción, el estado
   de OCPP y un formulario para recargar.
5. ✅ **OCPP 1.6J.** El gateway, la CSMS de demo, la bitácora y el número de
   transacción en cada sesión.
6. ✅ **Las pruebas.** `tests/test_rfid.py` y `tests/test_ocpp.py` (ver
   [`pruebas.md`](pruebas.md)).
7. **Pendiente:** probar en vivo, con Wokwi, una carga con manilla de punta a
   punta pasando por OCPP. Las pruebas automáticas ya cubren ese camino con
   la CSMS de demo de verdad, pero falta verlo con la Pico.
