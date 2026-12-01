# OCPP + RFID de manillas: diseño y alcance

Documento de diseño. **Todavía no está implementado.** La entrega actual sigue
funcionando con MQTT propio; esto sería una rama/extra para la demo.

---

## 1. Qué se agrega al circuito y qué no

| Elemento | ¿Va en `diagram.json`? | Dónde |
|---|---|---|
| Relé/contactor | ✅ sí | cerca del LED de salida EV, `IN→GP2`, `COM→3V3`, `NO→rEV` |
| Lector RFID MFRC522 | ✅ sí | fuera de los breadboards, bus SPI1 |
| OCPP | ❌ no | es software: cliente en el firmware y CSMS en el backend |

El lector de Wokwi es [`board-mfrc522`](https://docs.wokwi.com/parts/board-mfrc522).
Simula tarjetas MIFARE de 13,56 MHz con UID fijo; una manilla real usa el mismo
tipo de chip. En el panel del lector se elige la tarjeta y se hace **Tap** o
**Hold**.

### Conexión propuesta (SPI1, deja libre SPI0)

| MFRC522 | Pico W |
|---|---|
| `3.3V` | `3V3` |
| `GND` | `GND` |
| `RST` | `GP12` |
| `SDA` (CS) | `GP9` |
| `SCK` | `GP10` |
| `MOSI` | `GP11` |
| `MISO` | `GP8` |
| `IRQ` | sin conectar |

### Tarjetas/manillas de prueba

| Preset | UID | Uso |
|---|---|---|
| Blue Card | `01:02:03:04` | manilla del usuario principal |
| Green Card | `11:22:33:44` | segundo usuario |
| Yellow Card | `55:66:77:88` | usuario con saldo bajo |
| Red Card | `AA:BB:CC:DD` | manilla bloqueada |
| NFC Tag | `04:11:22:33:44:55:66` | etiqueta NFC |

El atributo `uid` solo cambia la Blue Card; las demás tienen UID fijo.

---

## 2. ¿A qué página se conecta OCPP por WebSocket?

**A ninguna página web.** Se conecta a una **CSMS** (Central System Management
Server), que expone un endpoint WebSocket. Si la CSMS es nuestro backend:

```text
ws://127.0.0.1:8000/ocpp/ev01
```

El `ev01` es el `chargePointId`. El backend ya usa aiohttp en el puerto 8000;
se le agrega la ruta WebSocket `/ocpp/{charge_point_id}`.

### El problema de Wokwi web

Wokwi **web** corre en la nube y **no puede llegar a `127.0.0.1`**. Opciones:

| Opción | URL | Cuándo |
|---|---|---|
| **Wokwi VS Code + backend local** | `ws://host.docker.internal:8000/ocpp/ev01` o `ws://<IP-LAN>:8000/ocpp/ev01` | recomendada para la demo |
| **Túnel** (cloudflared/ngrok) | `wss://<subdominio>/ocpp/ev01` | Wokwi web; el firmware necesita TLS |
| **Backend desplegado** | `wss://<host>/ocpp/ev01` | si se publica el backend |
| **CSMS pública** | no hay una gratuita/estable para la clase | no recomendada |

Si se usa `wss://`, el cliente WebSocket del firmware necesita TLS; eso sube
RAM y complejidad. Para la demo local con VS Code no hace falta TLS.

---

## 3. Pago simulado con manilla

No hay pasarela de pago ni se guardan datos de tarjeta. Se simula un **saldo
prepago**:

```text
idtags(uid, nombre, saldo, activo)
transacciones(id, uid, inicio, fin, kwh, costo, estado)
```

Flujo:

1. La manilla se acerca al MFRC522; el firmware lee el UID.
2. Envía `Authorize` con `idTag = UID`.
3. La CSMS consulta `idtags`:
   - saldo > 0 y activo → `Accepted`;
   - sin saldo o bloqueada → `Blocked`.
4. Si acepta, `StartTransaction`; la FSM pasa a `CHARGING`.
5. Cada 5 s, `MeterValues` con la energía.
6. Al terminar, `StopTransaction`; costo = kWh × tarifa; se descuenta del saldo.
7. El panel muestra saldo y última transacción.

Recarga simulated para la demo:

```powershell
.venv\Scripts\python -m backend.cli recargar 01:02:03:04 10
```

Eso **no cobra dinero real**; solo demuestra la transacción completa.

---

## 4. Módulos que tendría OCPP 1.6J

| Módulo | Responsabilidad |
|---|---|
| `firmware/rfid.py` | driver MFRC522 por SPI; devuelve UID |
| `firmware/ocpp_client.py` | WebSocket + JSON-RPC; boot, heartbeat, authorize, start, meter, stop |
| `backend/ocpp_csms.py` | servidor WebSocket `/ocpp/{cp}`; registro de cargadores y transacciones |
| `backend/ocpp_store.py` | tablas `idtags` y `transacciones`; saldo y costo |
| `firmware/config.py` | `OCPP_URL`, `CHARGE_POINT_ID` |
| `backend/config.py` | `OCPP_PATH`, tarifa, saldo inicial |
| `firmware/app.py` | traduce la FSM a mensajes OCPP |

Mensajes mínimos:

```text
BootNotification -> Heartbeat -> Authorize -> StartTransaction
                 -> MeterValues -> StopTransaction
```

No se implementa OCPP 2.0.1 en esta fase: es más grande y no aporta a la demo.

---

## 5. Orden de implementación

1. **Diagrama variante** `diagram_ocpp_rfid.json`: relé + MFRC522, cables
   ordenados y componentes fuera de los breadboards. No tocar el `diagram.json`
   que ya funciona.
2. **Backend**: tablas `idtags`/`transacciones`, seed de manillas, WebSocket
   `/ocpp/ev01`, CLI de recarga.
3. **Firmware**: `rfid.py`; leer UID y autorizar por OCPP.
4. **Firmware**: `ocpp_client.py` con WebSocket y los 6 mensajes.
5. **Panel**: saldo, transacción y estado OCPP.
6. **Pruebas**: unitarias del CSMS y demo en Wokwi VS Code.

Estimación realista: **1–2 días** de trabajo; el cliente WebSocket del firmware
es la parte más delicada.

---

## 6. Decisión pendiente

Antes de escribir el cliente OCPP hay que elegir el endpoint:

- **A. Wokwi VS Code + backend local** (`ws://host.docker.internal:8000/ocpp/ev01`):
  recomendado para la entrega; sin TLS.
- **B. Wokwi web + túnel/backend público** (`wss://...`): más realista para
  enseñarlo desde el navegador, pero exige TLS en el firmware.

Sin esa decisión, el cliente no tiene a dónde conectarse. El resto del diseño
ya está definido.
