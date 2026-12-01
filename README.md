# EV SmartCharge — microrred y carga de vehículos eléctricos con Pico W

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)](https://www.python.org/)
[![MicroPython](https://img.shields.io/badge/MicroPython-Pico%20W-2b2728)](https://micropython.org/)
[![Wokwi](https://img.shields.io/badge/Wokwi-simulaci%C3%B3n-orange)](https://wokwi.com/)
[![pruebas](https://img.shields.io/badge/pytest-23%20passed-brightgreen)](tests/)

**Proyecto final de Desarrollo de Software VIII (UTP)** — escenario 5:
*Microred Eléctrica e Infraestructura de Carga para Vehículos Eléctricos
(Smart EV Charging)*.

**Repositorio:** <https://github.com/1ault/ds8_p3>

El sistema simula en Wokwi un punto de carga de **7,4 kW** que comparte la
acometida de un edificio con paneles solares. Una **Raspberry Pi Pico W** mide
la generación solar, la demanda del edificio, la temperatura y la presencia
del vehículo; decide cuánta potencia entregar; publica por **MQTT** a un
**backend Python** que guarda en **SQLite**, publica en **ThingSpeak** y sirve
un **panel web en vivo**.

---

## 1. Qué hace

| # | Función | Dónde está |
|---|---|---|
| 1 | Lee **4 sensores** (DHT22, LDR, potenciómetro, HC-SR04) | `firmware/sensors.py` |
| 2 | Controla **5 actuadores** (relé, servo, LED RGB, buzzer, LCD) | `firmware/actuators.py`, `lcd_i2c.py` |
| 3 | FSM de carga: `AVAILABLE → CONNECTED → CHARGING → PAUSED → FAULT` | `firmware/microgrid.py` |
| 4 | Programa por eventos: IRQ + Timer + asyncio | `firmware/app.py` |
| 5 | Cliente **MQTT 3.1.1 propio** con QoS 0/1 y Last Will | `firmware/mqtt_client.py` |
| 6 | Guarda lecturas con timestamp y cola offline en flash | `firmware/storage.py`, `clock.py` |
| 7 | Backend asyncio: MQTT, SQLite, comandos con ACK, SSE | `backend/` |
| 8 | **13 consultas** SQL de históricos + CLI + API | `sql/`, `backend/cli.py` |
| 9 | **ThingSpeak**: canal de 8 campos y TalkBack | `backend/cloud.py` |
| 10 | Panel web en tiempo real y control remoto | `backend/static/index.html` |

---

## 2. Arquitectura

![Arquitectura](docs/img/arquitectura.png)

```
Pico W + MicroPython ──MQTT──► HiveMQ ──► Backend Python (asyncio)
  4 sensores / 5 actuadores                 SQLite · API REST · SSE
  asyncio + FSM                             ThingSpeak · TalkBack
                                                   │
                                            panel web / CLI
```

El backend está en medio por tres razones: SQLite no cabe en la Pico, los
comandos necesitan validación y ACK, y el panel debe funcionar si la nube
falla. El detalle está en [`docs/arquitectura.md`](docs/arquitectura.md).

---

## 3. Estructura del repositorio

```
ds8_p3/
├── firmware/                  # nodo MicroPython (11 módulos)
│   ├── main.py, config.py, app.py, microgrid.py
│   ├── sensors.py, actuators.py, lcd_i2c.py
│   ├── storage.py, clock.py, net.py, mqtt_client.py
│   ├── diagram.json           # circuito de Wokwi
│   ├── README_WOKWI.md        # importar en Wokwi web
│   └── README_VSCODE.md       # extensión de VS Code
├── backend/                   # servidor Python (8 módulos + panel)
│   ├── main.py, config.py, mqtt_bridge.py, storage.py
│   ├── commands.py, cloud.py, cli.py
│   └── static/index.html
├── sql/                       # schema.sql + consultas.sql
├── tests/                     # 23 pruebas (pytest)
├── scripts/                   # demo, circuito, capturas, informes
├── docs/                      # documentación, diagramas y capturas
├── entregables/               # .env, ZIP, PDF (local; solo README versionado)
├── requirements.txt
├── requirements-dev.txt
├── .env.example
├── .gitignore
└── README.md
```

### 3.1 Qué se versiona y qué no

| Ruta | ¿Va a Git? | Qué es |
|---|---|---|
| `.gitignore` | ✅ sí | reglas de exclusión; está en la raíz (829 bytes) |
| `.env.example` | ✅ sí | plantilla de configuración |
| `.env` | ❌ no | claves reales; vive en la raíz o en `entregables/.env` |
| `entregables/*` | ❌ no, salvo su `README.md` | ZIP de Wokwi, `.env` y PDF para Teams |
| `.venv/` | ❌ no | entorno Python local |
| `.tmp/` | ❌ no | capturas, mediciones y respaldos temporales |
| `data/*.db` | ❌ no | SQLite generado en ejecución |
| `firmware/*.uf2` | ❌ no | firmware descargable de MicroPython |
| `proyecto-final_DS8.pdf` | ❌ no | enunciado del curso |
| `*.log` | ❌ no | logs; los `chrome_*.log` eran diagnósticos de Chrome y se borraron |

> **No ves `.env`?** Es intencional: solo se versiona `.env.example`; el
> `.env` real está en `entregables/.env` y está ignorado. **No ves
> `.gitignore`?** Está en la raíz; en VS Code lo abres con `Ctrl+P` y
> escribes `.gitignore`; en el Explorador de Windows puede estar oculto si
> tienes desactivados los elementos ocultos.
>
> Los `chrome_*.log` eran logs temporales de cuando se diagnosticó el sandbox
> de Chrome para automatizar Wokwi; ya se eliminaron y `*.log` evita que
> vuelvan a Git.

---

## 4. Circuito

### 4.1 Variante actual del repositorio

![Circuito actual](docs/capturas/wokwi_00_circuito_actual.png)

*Dos half breadboards, 18 partes y 51 conexiones. Es la variante que está hoy
en [`firmware/diagram.json`](firmware/diagram.json); no incluye el relé y GP2
va directo al LED de salida EV.*

### 4.2 Diseño de referencia del informe

<details>
<summary>Ver la captura del diseño full-board con relé</summary>

<img src="docs/capturas/wokwi_00_circuito_breadboard.png" alt="Circuito de referencia">

<p><em>Dos breadboards de 830 puntos, 19 partes y 98 conexiones, con relé. Es
el diseño que describen el informe y las capturas antiguas.</em></p>

</details>

| Componente | Pines | GPIO |
|---|---|---|
| DHT22 | VCC · SDA · GND | 3V3 · **GP28** · GND |
| LDR (módulo) | VCC · AO · GND | 3V3 · **GP26** (ADC0) · GND |
| Potenciómetro | VCC · SIG · GND | 3V3 · **GP27** (ADC1) · GND |
| HC-SR04 | VCC · TRIG · ECHO · GND | 5 V · **GP17** · **GP16** · GND |
| Pulsador E-STOP | terminal 1 · 2 | **GP19** · GND |
| Pulsador SESIÓN | terminal 1 · 2 | **GP18** · GND |
| Relé | VCC · GND · IN · COM · NO | 5 V · GND · **GP2** · 3V3 · LED |
| Servo SG90 | V+ · GND · PWM | 5 V · GND · **GP3** |
| LED RGB | R · G · B · COM | **GP22** · **GP21** · **GP20** · GND (220 Ω) |
| Buzzer | + · − | **GP6** (PWM) · GND |
| LCD 16×2 I²C | VCC · GND · SDA · SCL | 3V3 · GND · **GP4** · **GP5** |

> **Estado del circuito (importante).** El `diagram.json` actual del repo es
> una variante de **dos half breadboards, 18 partes y 51 conexiones, sin
> relé**: GP2 va directo al LED de salida EV. El diseño de referencia del
> informe y de la captura usa **dos breadboards de 830 puntos, 19 partes y 98
> conexiones, con relé**. Antes de entregar hay que unificar el diagrama y
> regenerar capturas/ZIP/PDF. Ver [`docs/checklist.md`](docs/checklist.md).

Los pines, colores y notas de hardware real están en
[`docs/circuito.md`](docs/circuito.md).

---

## 5. MQTT

Prefijo `ds8/evcharge/ev01/`:

| Tópico | Sentido | QoS | Contenido |
|---|---|---|---|
| `.../telemetry` | nodo → backend | 0 | potencias, temperatura, estado, energía, `seq`, `ts_ms` |
| `.../events` | nodo → backend | 1 | estados, E-STOP, fallas, sobrecarga, fin de sesión |
| `.../status` | nodo → backend | 1 retenido | `online` / `offline` (Last Will) |
| `.../ack` | nodo → backend | 1 | `id`, `ok`, `result` |
| `.../history` | nodo → backend | 1 | últimas lecturas de la flash |
| `.../cmd` | backend → nodo | 1 | `{id, cmd, args, source}` |

Comandos: `start`, `stop`, `reset`, `estop`, `ping`, `set_mode`,
`set_limit`, `demand_response`, `history`, `mute`.

---

## 6. Puesta en marcha

### 6.1 Backend, SQLite y panel

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env        # completar claves de ThingSpeak (opcional)
.venv\Scripts\python -m backend.main
```

- Panel: <http://127.0.0.1:8000>.
- Base: `data/evcharge.db` (se crea desde `sql/schema.sql`).
- El `.env` real vive en la raíz o en `entregables/.env`; **no se versiona**.

### 6.2 Nodo en Wokwi web

1. <https://wokwi.com/projects/new/micropython-pi-pico-w>.
2. Subir los 11 `.py` de `firmware/` y pegar `firmware/diagram.json`.
3. **Play**: WiFi `Wokwi-GUEST`, NTP/HTTP y telemetría cada 5 s.

Detalle: [`firmware/README_WOKWI.md`](firmware/README_WOKWI.md).

### 6.3 Nodo en VS Code

1. Extensión **Wokwi Simulator** y licencia gratuita.
2. Descargar `RPI_PICO_W-20260406-v1.28.0.uf2` en `firmware/`.
3. Abrir `firmware/`, **Wokwi: Start Simulator** y ejecutar
   `subir_a_wokwi.bat`.

Detalle: [`firmware/README_VSCODE.md`](firmware/README_VSCODE.md).

### 6.4 CLI de históricos

```powershell
.venv\Scripts\python -m backend.cli lecturas --n 20
.venv\Scripts\python -m backend.cli eventos --nivel critical
.venv\Scripts\python -m backend.cli sesiones
.venv\Scripts\python -m backend.cli estadisticas --horas 24
.venv\Scripts\python -m backend.cli enviar "set_mode:eco"
sqlite3 data/evcharge.db < sql/consultas.sql
```

### 6.5 Proyectos en Wokwi

| Proyecto | Enlace | Estado |
|---|---|---|
| **Base del estudiante** | <https://wokwi.com/projects/481987577531457537> | 14 partes y 8 conexiones; sin relé y sin cableado completo |
| **Copia cableada de referencia** | <https://wokwi.com/projects/481987487162024961> | 19 partes, 98 conexiones, con relé y firmware; ejecuta |
| **Solo circuito de referencia** | <https://wokwi.com/projects/481987387493791745> | 19 partes/98 conexiones, sin código |

El diagrama **actual** del repo (dos half boards, 18 partes, 51 conexiones,
sin relé) todavía no tiene un proyecto guardado en Wokwi; se puede cargar
`firmware/diagram.json` en un proyecto nuevo. La diferencia entre los tres
enlaces es real: el proyecto base no está cableado y el de referencia usa el
layout full-board del informe.

---

## 7. Pruebas

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

**23 pruebas**: lógica de microrred, encoders/decoders MQTT, SQLite,
comandos con ACK, parseo de TalkBack y campos de ThingSpeak.

### RAM

- **Cero docstrings** en firmware, backend, tests y scripts: la explicación es
  comentario `#` y no llega al bytecode.
- **`const()` en todo `config.py`** (pines, tiempos, cadenas y flotantes).
- `gc.collect()` después de importar `App`.
- Sin capas `hal.py`/`bus.py` extra: la separación se mantiene por módulos.

Medido en Wokwi: `[ev] latido ... mem=146096` → **~146 KB libres** con WiFi,
MQTT, LCD, sensores y tareas activas. Detalle en
[`docs/arquitectura.md`](docs/arquitectura.md#9-gestión-de-ram).

---

## 8. Documentación

| Documento | Contenido |
|---|---|
| [`docs/README.md`](docs/README.md) | índice y orden de lectura de toda la documentación |
| [`docs/arquitectura.md`](docs/arquitectura.md) | capas, módulos, FSM, potencia, MQTT y decisiones |
| [`docs/flujo_datos.md`](docs/flujo_datos.md) | sensor → MQTT → SQLite → panel y comando → ACK |
| [`docs/base_datos.md`](docs/base_datos.md) | tablas, vistas, índices y consultas |
| [`docs/plataforma_nube.md`](docs/plataforma_nube.md) | ThingSpeak y TalkBack |
| [`docs/circuito.md`](docs/circuito.md) | pines, colores y hardware real |
| [`docs/instalacion.md`](docs/instalacion.md) | puesta en marcha y problemas |
| [`docs/seguridad.md`](docs/seguridad.md) | auth del panel, TLS del backend, broker privado y alcance de OCPP/OTA |
| [`docs/guia_demo.md`](docs/guia_demo.md) | guion de sustentación y preguntas |
| [`docs/entender_el_proyecto.md`](docs/entender_el_proyecto.md) | recorrido completo para alguien nuevo |
| [`docs/cumplimiento_requisitos.md`](docs/cumplimiento_requisitos.md) | requisito del PDF → evidencia |
| [`docs/checklist.md`](docs/checklist.md) | qué falta antes de entregar |
| [`docs/latex/informe.pdf`](docs/latex/informe.pdf) | informe técnico de 44 páginas |

El informe se regenera con:

```powershell
.venv\Scripts\python scripts\compilar_docs.py
```

---

## 9. Entregables y cumplimiento

- **GitHub:** <https://github.com/1ault/ds8_p3>.
- **Teams:** subir el ZIP de código, el ZIP de Wokwi y el informe desde
  `entregables/` (carpeta local, ignorada por git salvo su README).
- **Cumplimiento:** 4 sensores, 5 actuadores, MQTT, SQLite, ThingSpeak,
  panel SSE, 23 tests y documentación. Matriz completa en
  [`docs/cumplimiento_requisitos.md`](docs/cumplimiento_requisitos.md).

---

## 10. Capturas

### Arquitectura IoT

![Arquitectura](docs/img/arquitectura.png)

*Pico W → HiveMQ → backend asyncio → SQLite/SSE → panel y ThingSpeak.*

### Máquina de estados

![FSM](docs/img/fsm.png)

*`AVAILABLE → CONNECTED → CHARGING → PAUSED → FAULT`.*

### Flujo de datos

![Flujo de datos](docs/img/flujo_datos.png)

*Subida sensor → MQTT → SQLite → panel; bajada comando → ACK.*

### Modelo de datos

![Modelo de datos](docs/img/modelo_datos.png)

*Cinco tablas, índices y vistas (`v_ultima_lectura`, `v_energia_horaria`).*

### Panel web

![Panel web](docs/capturas/panel_01_cargando.png)

*KPIs, gráfica de potencias, eventos y control remoto por SSE.*

### CLI de históricos

![CLI](docs/capturas/cli_estadisticas.png)

*Consultas de históricos y estadísticas sin abrir el panel.*

### ThingSpeak

![ThingSpeak](docs/capturas/thingspeak_01_canal.png)

*Canal de 8 campos; TalkBack se configura aparte.*

---

## 11. Limitaciones conocidas

| Limitación | Qué significa | Cómo se cierra |
|---|---|---|
| **Falta el relé** | el `diagram.json` actual no tiene `relay1`: GP2 enciende el LED directo, pero el firmware espera un contactor | agregar `wokwi-relay-module` y cablear `IN→GP2`, `COM→3V3`, `NO→LED` |
| **Ajustes en RAM** | `set_mode`, `set_limit` y `demand_response` se pierden al reiniciar la Pico; vuelven a `config.py` | guardar esos valores en `estado.json` y recargarlos al arrancar |
| **Broker público** | es el recomendado para el curso (`broker.hivemq.com:1883`); no tiene auth/TLS, así que no se usan datos reales | si se quiere cerrar: broker privado + `MQTT_TLS=1` y fase 2 de TLS en `mqtt_client.py` |
| **Panel** | ya tiene Basic auth con `PANEL_PASSWORD`; sigue usando `innerHTML` con datos MQTT | pintar con `textContent` |
| **Capturas/ZIP viejos** | `wokwi_01..10` y el ZIP muestran/contienen el layout full-board anterior, no el diagrama actual | regenerar con el layout definitivo |
| **Sin CI ni integración** | solo hay 23 pruebas unitarias; no se prueba `app.py`, SSE ni TalkBack en CI | workflow de pytest y pruebas de integración |

Ninguna de estas limitaciones impide la demo local, pero sí deben declararse
en la sustentación. El detalle y el estado están en
[`docs/checklist.md`](docs/checklist.md) y
[`docs/cumplimiento_requisitos.md`](docs/cumplimiento_requisitos.md).
