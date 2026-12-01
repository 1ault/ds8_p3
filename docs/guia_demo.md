# Guía de demostración y sustentación

Guion para presentar el proyecto en **8–10 minutos** y lista de evidencias.
La sustentación vale el **50 %** de la nota, así que conviene ensayarla.

---

## 1. Preparación (5 minutos antes)

```powershell
cd C:\Users\Usuario\code\iot_sem
.venv\Scripts\activate
.venv\Scripts\python -m backend.main
```

Dejar abiertas:

- <http://127.0.0.1:8000> (panel).
- Wokwi con el proyecto cargado y **Play** pulsado.
- El canal de ThingSpeak y TalkBack (si hay claves).
- Una terminal para la CLI.

Verificar antes de entrar:

```powershell
.venv\Scripts\python -m pytest -q          # 23 passed
.venv\Scripts\python -m backend.cli lecturas --n 3
```

Plan B sin Internet: el panel y SQLite funcionan; mostrar el histórico ya
guardado y el video de respaldo. Si Wokwi-GUEST no entrega IP, detener y
volver a iniciar la simulación.

---

## 2. Guion de la demostración

| Tiempo | Qué mostrar | Qué decir |
|---|---|---|
| 0:00 | Diagrama de arquitectura | "Cuatro capas: Pico W, broker MQTT, backend Python y nube/panel" |
| 0:45 | Circuito en Wokwi | "Cuatro sensores, dos pulsadores y cinco actuadores sobre dos breadboards" |
| 1:30 | Monitor serie | "WiFi, NTP/HTTP, LCD en 0x27 y telemetría cada 5 s" |
| 2:15 | Panel | "KPIs, gráfica de la última hora y eventos por SSE" |
| 3:00 | Pulsar **SESIÓN** (o `start`) | "La FSM pasa a CHARGING y el relé cierra el contactor" |
| 3:45 | Cambiar a **eco** y demanda alta | "Solo usa excedente solar; si no alcanza, PAUSED" |
| 4:30 | `demand_response 2.0` | "La distribuidora limita el cargador a 2 kW" |
| 5:15 | DHT22 a 62 °C | "FAULT por sobretemperatura, sirena y relé abierto" |
| 5:45 | Reset + **E-STOP** | "La IRQ abre el relé en milisegundos" |
| 6:15 | `python -m backend.cli comandos` | "Cada comando con origen, estado y latencia" |
| 6:45 | ThingSpeak / TalkBack | "Los mismos datos en la nube y un comando de vuelta" |
| 7:30 | `pytest -q` | "23 pruebas de lógica, MQTT y SQLite" |
| 8:00 | Código | "FSM pura, cliente MQTT propio, cola offline, SQL parametrizado" |
| 8:30 | Cierre | "Limitaciones y trabajo futuro" |

### Comandos útiles

```powershell
# panel y CLI
.venv\Scripts\python -m backend.cli lecturas --n 10
.venv\Scripts\python -m backend.cli eventos --nivel critical
.venv\Scripts\python -m backend.cli sesiones
.venv\Scripts\python -m backend.cli estadisticas --horas 24
.venv\Scripts\python -m backend.cli enviar "set_mode:eco"

# SQL directo
sqlite3 data/evcharge.db < sql/consultas.sql
```

En TalkBack, escribir `set_limit:7.5` y mostrar cómo aparece el comando con
origen `thingspeak` en la tabla.

---

## 3. Preguntas frecuentes del jurado

| Pregunta | Respuesta corta |
|---|---|
| ¿Por qué una Pico W y no un ESP32? | El proyecto pidió Pico W; tiene WiFi, ADC, PWM e I²C suficientes y MicroPython con `asyncio` |
| ¿Por qué un backend en medio? | SQLite no cabe en la Pico; el backend valida comandos, audita, reintenta y desacopla la nube |
| ¿Cómo garantizan la entrega de comandos? | QoS 1 + ACK con `id`; sin ACK en 8 s queda `TIMEOUT` |
| ¿Qué pasa si se cae el WiFi? | Reintentos con backoff, Last Will `offline`, cola local y reenvío al volver |
| ¿Cómo evitan lecturas duplicadas? | `UNIQUE (dispositivo, seq, ts_nodo)` + `INSERT OR IGNORE` |
| ¿Por qué el timestamp es entero? | Los `float` de 32 bits de la Pico pierden precisión; se usa `ts_ms` entero |
| ¿Cómo se calcula la potencia? | `límite_red + solar − demanda`, con modo eco, derate por temperatura y mínimo de 1,4 kW |
| ¿Qué pasa si el vehículo se retira? | La FSM cierra la sesión y pasa a `AVAILABLE` |
| ¿Es seguro el broker público? | No para producción: es una demo; habría que usar TLS 8883 y credenciales |
| ¿Por qué SSE y no WebSocket? | Un solo sentido, reconexión nativa del navegador y menos dependencias |
| ¿Qué falta? | Relé en el diagrama actual, persistir ajustes, autenticación del panel y CI |
| ¿Cómo probaron sin hardware? | 23 tests en CPython + Wokwi + validador del circuito |

> Si preguntan por el relé: reconocer que la variante actual del
> `diagram.json` lo omite y que el diseño de referencia/informe sí lo incluye.
> Es mejor decirlo que defender una captura que no coincide.

---

## 4. Evidencias que hay que tener

| Evidencia | Dónde | Qué debe verse |
|---|---|---|
| Panel en operación | `127.0.0.1:8000` | KPIs, gráfica y eventos |
| Monitor serie | Wokwi | WiFi, LCD y telemetría |
| Circuito | Wokwi | dos breadboards y módulos |
| CLI | terminal | históricos, eventos y comandos |
| ThingSpeak | thingspeak.com | 8 campos con gráficas |
| TalkBack | thingspeak.com | un comando en la cola |
| SQLite | terminal | filas en `lecturas`, `eventos`, `comandos` |
| GitHub | github.com | README y estructura |
| Pruebas | terminal | `23 passed` |

Las capturas `wokwi_01..10`, el ZIP y el informe son del layout full-board del
28/11. El `diagram.json` actual es el half-board con relé; antes de entregar hay
que regenerar esos artefactos o volver al full-board (ver
[`checklist.md`](checklist.md)).

---

## 5. Cierre

Entregables mínimos: repositorio en GitHub, ZIP de Wokwi, informe, capturas
propias, canal de ThingSpeak y sustentación. La lista oficial está en
[`checklist.md`](checklist.md) y la matriz del enunciado en
[`cumplimiento_requisitos.md`](cumplimiento_requisitos.md).
