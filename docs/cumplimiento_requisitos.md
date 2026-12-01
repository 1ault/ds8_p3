# Cumplimiento de los requisitos

Proyecto final de **Desarrollo de Software VIII** (UTP), escenario 5:
*Microred Eléctrica e Infraestructura de Carga para Vehículos Eléctricos*.

Referencia: enunciado del curso (`proyecto-final_DS8.pdf`, material local que
no se versiona). Verificación actual: **22 pruebas en verde** y arranque del
firmware en Wokwi con WiFi, LCD y telemetría.

---

## 1. Requisitos técnicos obligatorios

| # | Requisito del PDF | Cómo se cumple | Evidencia | Estado |
|---|---|---|---|---|
| 1 | **Mínimo 3 sensores diferentes** | Cuatro: DHT22 (temperatura/humedad), LDR (luz), potenciómetro (demanda) y HC-SR04 (distancia) | `firmware/sensors.py`; pines en `firmware/config.py` | ✅ (4) |
| 2 | **Mínimo 3 actuadores diferentes** | Cinco: relé, servo, LED RGB, buzzer y LCD I²C | `firmware/actuators.py`, `firmware/lcd_i2c.py`; pines en `config.py` | ✅ (5 en firmware; el relé falta en el diagrama actual, ver §4) |
| 3 | **Código Python modular y orientado a eventos, documentado** | 11 módulos de firmware + 8 de backend, con docstrings y separación lógica/hardware | `firmware/`, `backend/`; [`arquitectura.md`](arquitectura.md) | ✅ |
| 4 | **GPIO con librerías apropiadas** | `machine` (Pin, PWM, ADC, I2C, Timer, `time_pulse_us`), `dht`, `network` | `firmware/sensors.py`, `actuators.py`, `net.py`, `app.py` | ✅ |
| 5 | **Lectura de sensores en tiempo real** | Timer de 1 Hz, DHT con caché de 2 s, HC-SR04 con timeout de 30 ms; cada lectura falla de forma aislada | `firmware/app.py::_task_control`; `sensors.py` | ✅ |
| 6 | **Control de actuadores** | La FSM emite eventos y `App` aplica relé, servo, RGB, buzzer y LCD | `microgrid.py`, `app.py::_apply_actuators` | ✅ |
| 7 | **Cliente MQTT en el dispositivo** (HiveMQ/Mosquitto/EMQX) | Cliente MQTT 3.1.1 propio: CONNECT con LWT, PUBLISH QoS 0/1, PUBACK, PINGREQ y backoff | `firmware/mqtt_client.py`; broker `broker.hivemq.com:1883` | ✅ |
| 8 | **Base de datos con lecturas, eventos, comandos e históricos** | SQLite WAL con 5 tablas, 2 vistas, índices y 13 consultas | `sql/schema.sql`, `sql/consultas.sql`, `backend/storage.py`, `backend/cli.py` | ✅ |
| 9 | **Plataforma en la nube** + dashboard + comandos nube → dispositivo | ThingSpeak: canal de 8 campos cada 20 s y TalkBack cada 10 s | `backend/cloud.py`; [`plataforma_nube.md`](plataforma_nube.md) | ✅ (requiere claves) |
| 10 | **Programación modular y orientada a eventos** | ISR + `ThreadSafeFlag` + Timer + tareas asyncio; en el backend, cola paho → asyncio y SSE | `firmware/app.py`; `backend/main.py` | ✅ |

---

## 2. Criterios de evaluación

| Criterio | Peso | Evidencia |
|---|---|---|
| Funcionamiento completo del sistema | 30 % | cadena sensores → FSM → actuadores → MQTT → SQLite → panel → ThingSpeak; arranque verificado en Wokwi |
| Calidad del código | 10 % | módulos de una responsabilidad, `config.py` sin números mágicos, lógica pura testeable, SQL parametrizado, 22 tests |
| Integración de todos los componentes | 5 % | `docs/img/arquitectura.png`, `docs/img/flujo_datos.png`, `docs/img/modelo_datos.png`, MQTT real |
| Documentación | 5 % | README, este paquete de `docs/`, informe de 44 páginas |
| Sustentación | **50 %** | [`guia_demo.md`](guia_demo.md); faltan diapositivas/video (ver §4) |

---

## 3. Entregables del PDF

| Entregable | Estado | Dónde |
|---|---|---|
| Código fuente en GitHub | ✅ | <https://github.com/1ault/ds8_p3> (rama `main`) |
| Código fuente en Teams | ⏳ lo sube el estudiante | `entregables/` |
| `README.md` | ✅ | [`README.md`](../README.md) |
| `requirements.txt` con lo aportado | ⚠️ | [`requirements.txt`](../requirements.txt); `python-dotenv` figura pero no se usa |
| Scripts SQL | ✅ | [`sql/schema.sql`](../sql/schema.sql), [`sql/consultas.sql`](../sql/consultas.sql) |
| Diagrama de arquitectura | ✅ | [`docs/img/arquitectura.png`](img/arquitectura.png) + [`arquitectura.md`](arquitectura.md) |
| Diagrama de flujo de datos | ✅ | [`docs/img/flujo_datos.png`](img/flujo_datos.png) + [`flujo_datos.md`](flujo_datos.md) |
| Diagrama del modelo de datos | ✅ | [`docs/img/modelo_datos.png`](img/modelo_datos.png) + [`base_datos.md`](base_datos.md) |
| Diagrama de la FSM | ✅ | [`docs/img/fsm.png`](img/fsm.png) |
| Capturas del circuito | ⚠️ desactualizadas | `docs/capturas/wokwi_*.png` son del layout full-board del 28/11 |
| ZIP del proyecto Wokwi | ⚠️ desactualizado | `entregables/Wokwi_EV_SmartCharge_PicoW.zip` (28/11) |
| Documentación de arquitectura IoT | ✅ | [`arquitectura.md`](arquitectura.md) |
| Documentación de flujo de datos | ✅ | [`flujo_datos.md`](flujo_datos.md) |
| Documentación de la plataforma Cloud | ✅ | [`plataforma_nube.md`](plataforma_nube.md) |
| Informe técnico | ⚠️ | [`docs/latex/informe.pdf`](latex/informe.pdf): 44 páginas, pero describe el layout full-board con relé |
| Sustentación oral | ⏳ | [`guia_demo.md`](guia_demo.md); faltan diapositivas y ensayo |

---

## 4. Brechas actuales y cómo cerrarlas

### 4.1 El circuito actual no tiene relé

`firmware/diagram.json` (commit `960c0f6`) tiene **18 partes y 51
conexiones**, usa dos **half breadboards** y **no incluye `relay1`**. La
conexión actual es `pico:GP2 → rEV → ledEV → GND`: GP2 enciende el LED
directamente. El firmware sigue creando `Contactor(PIN_RELAY)` y la FSM cree
que abre/cierra un relé.

**Cerrar:** agregar `wokwi-relay-module` y cablear:

```
GP2 → IN        VCC → 5 V        GND → GND
COM → 3V3       NO  → rEV:2      rEV:1 → ledEV:A     ledEV:C → GND
```

o volver al layout full-board del commit `b3b82d9`, que ya lo tiene.

### 4.2 El validador no corre con el diagrama actual

`python scripts/validar_circuito.py` lanza `KeyError: 'relay1'` porque asume
el layout de referencia. **Cerrar:** agregar el relé y adaptar el validador
para que ignore o exija partes según el layout.

### 4.3 Informe, ZIP y capturas desactualizados

- `informe.pdf`: 28/11 19:51, layout full-board.
- ZIP de Wokwi: 28/11 19:50.
- `diagram.json`: 29/11 02:22, half-board sin relé.

**Cerrar:** elegir un solo layout, regenerar capturas y ZIP, recompilar el
informe y actualizar los links de Wokwi.

### 4.4 Sustentación (50 %)

Hay guion en [`guia_demo.md`](guia_demo.md), pero faltan:

- diapositivas (10–12);
- video o ensayo cronometrado;
- capturas propias de ThingSpeak y TalkBack;
- plan B si falla Wokwi-GUEST o el broker.

### 4.5 Otras mejoras

- Persistir `set_mode`, `set_limit` y `demand_response` en flash.
- Quitar `python-dotenv` de `requirements.txt` o usarlo.
- Rotar las claves de ThingSpeak si estuvieron expuestas.
- Añadir CI (`pytest`) y pruebas de integración.
- Autenticación del panel si se expone fuera de `127.0.0.1`.

---

## 5. Verificación reproducible

```powershell
# pruebas de lógica, MQTT y SQLite
.venv\Scripts\python -m pytest -q
# esperado: 22 passed

# base de datos (si el backend ya corrió)
.venv\Scripts\python -m backend.cli lecturas --n 5
.venv\Scripts\python -m backend.cli estadisticas --horas 24

# circuito (hoy falla por el relé; corregir antes de usarlo como evidencia)
.venv\Scripts\python scripts\validar_circuito.py
```

En Wokwi debe verse:

```
[ev] WiFi conectado: 10.10.0.x
[ev] arranque firmware 1.0.0 (ev01)
[ev] LCD listo en 0x27
[ev] evento online
[ev] tele seq=3 CONNECTED pv=4.87 load=3.42 ... T=31.0 dist=35.5
```

---

## 6. Terminología

- **Sesión**: intervalo entre `start` y `stop` (o retirada del vehículo).
- **Presupuesto**: potencia máxima que el cargador puede tomar sin superar el
  límite de red.
- **Derate**: reducción al 50 % por temperatura ≥ 40 °C.
- **Falla**: estado `FAULT` por E-STOP o temperatura ≥ 55 °C; requiere reset.
- **Cola offline**: mensajes guardados en flash cuando no hay MQTT.
- **ACK**: confirmación del nodo con el `id` del comando y su resultado.
