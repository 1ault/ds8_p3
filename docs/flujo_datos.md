# Flujo de datos

Este documento sigue un dato desde el sensor hasta el panel y el camino de
vuelta de un comando hasta su confirmación.

![Flujo de datos](img/flujo_datos.png)

---

## 1. Subida: del sensor al panel

| # | Paso | Dónde ocurre | Detalle |
|---|---|---|---|
| 1 | Lectura de sensores | `firmware/sensors.py` | DHT22 cada 2 s (caché), LDR y potenciómetro en cada ciclo de 1 s, HC-SR04 con `time_pulse_us` |
| 2 | Cálculo de potencia | `firmware/microgrid.py` | balance solar/red/edificio y FSM |
| 3 | Aplicación de actuadores | `firmware/app.py` | relé, servo, RGB, buzzer y LCD |
| 4 | Telemetría | `firmware/mqtt_client.py` | `ds8/evcharge/ev01/telemetry`, QoS 0, cada 5 s |
| 5 | Broker | HiveMQ | el backend está suscrito a `ds8/evcharge/+/#` |
| 6 | Recepción | `backend/mqtt_bridge.py` | paho en su hilo → `call_soon_threadsafe` → cola asyncio |
| 7 | Persistencia | `backend/storage.py` | `INSERT OR IGNORE` con `UNIQUE (dispositivo, seq, ts_nodo)` |
| 8 | Notificación | `backend/main.py` | `Hub.emitir("telemetria", ...)` a las colas SSE |
| 9 | Panel | `backend/static/index.html` | actualiza KPIs, gráfica y tabla de eventos |

### Timestamp y orden

El nodo no tiene RTC con batería: sincroniza por NTP o por la cabecera HTTP
`Date`. Cada mensaje lleva `ts_ms` (entero UNIX), `iso` (UTC), `seq`
(monótono persistido) y `synced`.

El backend guarda `ts_nodo` (marca del nodo) y `ts_recepcion` (marca del
servidor). La deduplicación usa `(dispositivo, seq, ts_nodo)`, así que un
reenvío de la cola offline no duplica la lectura.

### Si se cae el enlace

```
nodo publica ──► ¿MQTT conectado? ──no──► pendientes.jsonl
                         │ sí
                         ▼
                 PUBLISH QoS 0/1 ──falla──► pendientes.jsonl
                         │ ok
                         ▼
                    backend/SQLite
```

Al reconectar:

1. El broker publica el **Last Will** retenido: `status = offline`.
2. El nodo reintenta WiFi/MQTT con backoff (2 s → 60 s).
3. Al volver, publica `status = online`, se suscribe a `cmd` y vacía
   `pendientes.jsonl` en orden.
4. El backend descarta duplicados por la clave única.

---

## 2. Bajada: del panel al actuador

| # | Paso | Dónde ocurre | Detalle |
|---|---|---|---|
| 1 | El operador pulsa **Iniciar carga** | panel | `POST /api/comando` con `{cmd, args}` |
| 2 | Validación | `backend/commands.py` | lista blanca y validadores de argumentos |
| 3 | Auditoría previa | `backend/storage.py` | fila en `comandos` con estado `ENVIADO` |
| 4 | Publicación | `backend/mqtt_bridge.py` | `ds8/evcharge/ev01/cmd`, QoS 1 |
| 5 | Recepción | `firmware/mqtt_client.py` | PUBACK al broker; callback al `App` |
| 6 | Ejecución | `firmware/app.py` | `execute()` → `microgrid` → actuadores |
| 7 | ACK | `firmware/app.py` | `ds8/evcharge/ev01/ack`, QoS 1, con `id`, `ok`, `result` |
| 8 | Cierre | `backend/commands.py` | `OK`/`RECHAZADO`, latencia en ms |
| 9 | Panel | SSE `ack` | refresca la tabla de comandos |

Cada comando lleva un `id` de 12 caracteres hexadecimales generado en el
backend. El nodo lo devuelve intacto; el `CommandService` mantiene
`id → future` y resuelve la espera. Si no hay ACK en **8 s**, el comando queda
`TIMEOUT` y el operador lo ve en la tabla.

### Comandos y validación

| Comando | Argumentos | Efecto |
|---|---|---|
| `start` / `stop` / `reset` / `estop` / `ping` | — | sesión, falla o latido |
| `set_mode` | `mode=eco\|normal\|fast` | cambia el algoritmo de potencia |
| `set_limit` | `kw=1..50` | límite de red |
| `demand_response` | `limit_kw=0..50\|null` | límite temporal de la distribuidora |
| `history` | `n=1..20` | pide lecturas/eventos al nodo |
| `mute` | `on=true\|false` | silencia el buzzer |

---

## 3. Nube: ThingSpeak

```
lectura ──► ¿claves? ──no──► modo local (nube inactiva)
               │ sí
               ▼
       ¿pasaron 20 s? ──no──► se omite
               │ sí
               ▼
   POST /update.json (8 campos) ──► entry_id ──► enviados++
               │ error
               ▼
         errores++ y se registra el motivo
```

En sentido contrario, cada 10 s:

```
POST TalkBack /commands/execute.json
        │ command_string
        ▼
  parsear_texto("set_mode:eco")
        ▼
  CommandService.enviar(..., origen="thingspeak")
        ▼
  MQTT cmd → nodo → ACK → SQLite
```

Si ThingSpeak no responde, el backend sigue funcionando; el panel muestra
`nube` con el estado y los errores. La nube nunca bloquea el bucle de MQTT.

---

## 4. Resumen de garantías

| Garantía | Mecanismo |
|---|---|
| No duplicar lecturas | `UNIQUE (dispositivo, seq, ts_nodo)` + `INSERT OR IGNORE` |
| No perder telemetría si cae MQTT | cola `pendientes.jsonl` + reenvío al reconectar |
| Saber si un comando se ejecutó | ACK con `id` + timeout de 8 s |
| Histórico consistente | `ts_nodo` del nodo + `ts_recepcion` del servidor |
| Panel en vivo | SSE con colas acotadas (200 mensajes) |
| Nodo sin reloj caro | NTP/HTTP + enteros de milisegundos |
