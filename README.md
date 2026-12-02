# EV SmartCharge — microrred y carga de vehículos eléctricos con Pico W

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)](https://www.python.org/)
[![MicroPython](https://img.shields.io/badge/MicroPython-Pico%20W-2b2728)](https://micropython.org/)
[![Wokwi](https://img.shields.io/badge/Wokwi-simulaci%C3%B3n-orange)](https://wokwi.com/)
[![pruebas](https://img.shields.io/badge/pytest-94%20passed-brightgreen)](tests/)

**Proyecto final de Desarrollo de Software VIII (UTP)** — escenario 5:
*Microred Eléctrica e Infraestructura de Carga para Vehículos Eléctricos
(Smart EV Charging)*.

**Repositorio:** <https://github.com/1ault/ds8_p3>
**Simulación en Wokwi:** <https://wokwi.com/projects/481987577531457537>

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
                    ┌─(1º) MQTT+TLS ─► broker local :8884 ─┐
Pico W + MicroPython┤                  (dentro del backend) ├─► Backend Python (asyncio)
  4 sensores        └─(2º) MQTT+TLS ─► HiveMQ :8883 ◄─copia─┘     SQLite · API REST · SSE
  5 actuadores                                                   ThingSpeak · TalkBack
                                                                        │
                                                                 panel web / CLI
```

El backend está en medio por tres razones: SQLite no cabe en la Pico, los
comandos necesitan validación y ACK, y el panel debe funcionar si la nube
falla. El detalle está en [`docs/arquitectura.md`](docs/arquitectura.md).

**Modo híbrido, local y nube a la vez.** El backend trae su propio broker
MQTT. La Pico se conecta ahí primero, así el panel, los comandos y el cobro
funcionan aunque no haya internet. Si el backend está apagado, la Pico usa
HiveMQ. Cuando hay internet, el backend copia a HiveMQ lo que llega por el
broker local y sube la lectura a ThingSpeak. El paso a paso está en
[`docs/arquitectura.md`](docs/arquitectura.md#modo-híbrido-local-y-nube-a-la-vez).

---

## 3. Estructura del repositorio

```
ds8_p3/
├── firmware/                  # nodo MicroPython (19 módulos)
│   ├── main.py, config.py, app.py, microgrid.py
│   ├── sensors.py, actuators.py, lcd_i2c.py
│   ├── storage.py, clock.py, net.py, mqtt_client.py
│   ├── control.py, inputs.py, commands.py
│   ├── network_runner.py, tasks.py, utils.py
│   ├── rfid.py, billetera.py
│   ├── secretos.example.py    # copiar a secretos.py (no va a Git)
│   ├── diagram.json           # circuito de Wokwi
│   ├── README_WOKWI.md        # importar en Wokwi web
│   └── README_VSCODE.md       # extensión de VS Code
├── backend/                   # servidor Python (8 módulos + panel)
│   ├── main.py, config.py, mqtt_bridge.py, storage.py
│   ├── commands.py, cloud.py, cli.py
│   ├── broker_local.py, certificados.py   # modo híbrido
│   └── static/index.html
├── sql/                       # schema.sql + consultas.sql
├── tests/                     # 94 pruebas (pytest)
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
| `firmware/secretos.py` | ❌ no | la clave `CMD_KEY` que firma los comandos; se crea desde `firmware/secretos.example.py` |
| `entregables/*` | ❌ no, salvo su `README.md` | ZIP de Wokwi, `.env` y PDF para Teams |
| `.venv/` | ❌ no | entorno Python local |
| `.tmp/` | ❌ no | capturas, mediciones y respaldos temporales |
| `data/*.db` | ❌ no | SQLite generado en ejecución |
| `firmware/*.uf2` | ❌ no | firmware descargable de MicroPython |
| `docs/proyecto-final_DS8.pdf` | ✅ sí | enunciado del curso, dentro de `docs/` |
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

### 4.1 Circuito del repositorio

![Circuito actual](docs/capturas/wokwi_00_circuito_actual.png)

*Dos half breadboards, **20 partes y 62 conexiones**: los 16 módulos, el relé
(contactor) y el lector RFID MFRC522. Está en
[`firmware/diagram.json`](firmware/diagram.json) y en el proyecto
[ds8_p3 de Wokwi](https://wokwi.com/projects/481987577531457537).*

| Componente | Pines | GPIO |
|---|---|---|
| DHT22 | VCC · SDA · GND | 3V3 · **GP28** · GND |
| LDR (módulo) | VCC · AO · GND | 3V3 · **GP26** (ADC0) · GND |
| Potenciómetro | VCC · SIG · GND | 3V3 · **GP27** (ADC1) · GND |
| HC-SR04 | VCC · TRIG · ECHO · GND | 3V3 en Wokwi (5 V real) · **GP17** · **GP16** · GND |
| Pulsador E-STOP | terminal 1 · 2 | **GP19** · GND |
| Pulsador SESIÓN | terminal 1 · 2 | **GP18** · GND |
| Relé | VCC · GND · IN · COM · NO | VBUS · GND · **GP2** · 3V3 · LED EV |
| Servo SG90 | V+ · GND · PWM | 3V3 en Wokwi (5 V real) · GND · **GP3** |
| LED RGB | R · G · B · COM | **GP22** · **GP21** · **GP20** · GND (220 Ω) |
| Buzzer | + · − | **GP6** (PWM) · GND |
| LCD 16×2 I²C | VCC · GND · SDA · SCL | 3V3 · GND · **GP4** · **GP5** |
| RFID MFRC522 | 3.3V · RST · GND · MISO · MOSI · SCK · SDA | 3V3 · **GP9** · GND · **GP8** · **GP11** · **GP10** · **GP13** (SPI1) |

> **Estado del circuito.** El lector RFID está cableado por SPI1 y el
> firmware ya lo usa: una manilla con saldo inicia la sesión y la Pico
> cobra de un saldo prepago simulado, incluso sin internet
> ([`docs/ocpp_rfid.md`](docs/ocpp_rfid.md)). Las capturas de simulación
> `wokwi_01..10`, el ZIP y el informe son del layout anterior y se regeneran
> cuando el firmware quede cerrado. Ver [`docs/checklist.md`](docs/checklist.md).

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
| `.../cmd` | backend → nodo | 1 | `{v: 2, body, sig}`: el comando va en `body` y `sig` es su firma HMAC-SHA256 |
| `.../idtags` | backend → nodo | 1 retenido | la lista de manillas con su saldo, firmada igual que los comandos |

Comandos: `start`, `stop`, `reset`, `estop`, `ping`, `set_mode`,
`set_limit`, `demand_response`, `history`, `mute`.

Todo va por **TLS**: en el puerto 8883 con HiveMQ y en el 8884 con el
broker local, que usa una CA propia (ver
[`docs/seguridad.md`](docs/seguridad.md#el-broker-local-tls-con-una-ca-propia)).
Tanto la Pico como el backend validan el certificado del broker. La Pico solo obedece comandos firmados
con `CMD_KEY`, para este nodo, de menos de 5 minutos y que no haya ejecutado
antes. El detalle está en [`docs/seguridad.md`](docs/seguridad.md).

La Pico guarda una copia firmada de los saldos de las manillas, así que
autoriza y cobra aunque se caiga internet; al volver, el backend se pone al
día. Ver [`docs/arquitectura.md`](docs/arquitectura.md#cómo-se-cobra-sin-internet).

---

## 6. Puesta en marcha

### 6.1 Backend, SQLite y panel

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env        # completar claves de ThingSpeak (opcional)
copy firmware\secretos.example.py firmware\secretos.py
.venv\Scripts\python -c "import secrets; print(secrets.token_hex(32))"
# esa clave va como CMD_KEY en el .env y en firmware\secretos.py
.venv\Scripts\python -m backend.main
# la primera vez crea los certificados del broker local (data\certs\)
# y escribe su CA en firmware\secretos.py: sube el firmware despues
```

- Panel: <http://127.0.0.1:8000> (el puerto sale de `WEB_PORT` en el `.env`). Se entra por una
  página de login con `PANEL_USER` y `PANEL_PASSWORD`.
- Base: `data/evcharge.db` (se crea desde `sql/schema.sql`).
- El `.env` real vive en la raíz o en `entregables/.env`; **no se versiona**.

### 6.2 Nodo en Wokwi web

1. <https://wokwi.com/projects/new/micropython-pi-pico-w>.
2. Subir los 18 `.py` de `firmware/`, más `secretos.py`, y pegar `firmware/diagram.json`.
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
.venv\Scripts\python -m backend.cli pagos          # historial de pagos por manilla
.venv\Scripts\python -m backend.cli estadisticas --horas 24
.venv\Scripts\python -m backend.cli enviar "set_mode:eco"
sqlite3 data/evcharge.db < sql/consultas.sql
```

### 6.5 Proyectos en Wokwi

| Proyecto | Enlace | Estado |
|---|---|---|
| **ds8_p3 (principal)** | <https://wokwi.com/projects/481987577531457537> | circuito actual: 20 partes, 62 conexiones, relé y RFID; ejecuta |
| Copia de referencia anterior | <https://wokwi.com/projects/481987487162024961> | layout full-board de 19 partes/98 conexiones, con firmware |
| Solo circuito anterior | <https://wokwi.com/projects/481987387493791745> | full-board de 19 partes/98 conexiones, sin código |

El proyecto **ds8_p3** tiene el mismo `diagram.json` y los mismos archivos que el repositorio (su `secretos.py` trae la clave de ejemplo, porque el proyecto es público). Los
`.py` de Wokwi se vuelven a cargar cuando el firmware quede cerrado.

---

## 7. Pruebas

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

**94 pruebas**: lógica de microrred, encoders/decoders MQTT, SQLite,
comandos con ACK, parseo de TalkBack, campos de ThingSpeak, RFID, OCPP, el
login del panel y la seguridad IoT (firma de comandos, vencimiento,
repeticiones y TLS).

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
| [`docs/lcd_i2c.md`](docs/lcd_i2c.md) | LCD I²C: hexadecimal, bits, nibbles y pulso EN |
| [`docs/format_specifiers.md`](docs/format_specifiers.md) | `%s`, `%d`, `%.2f`, `%02X` y su uso en el firmware |
| [`docs/instalacion.md`](docs/instalacion.md) | puesta en marcha y problemas |
| [`docs/seguridad.md`](docs/seguridad.md) | auth del panel, TLS del backend, broker privado y alcance de OCPP/OTA |
| [`docs/ocpp_rfid.md`](docs/ocpp_rfid.md) | diseño de OCPP 1.6J, RFID MFRC522 y pago simulado |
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
- **Teams:** todo lo que pide el enunciado se junta en `entregables/`, una
  carpeta local que git ignora. `scripts\armar_entregables.py` la arma con la
  última versión del repositorio (código, informe, diagramas, capturas y SQL);
  el ZIP de Wokwi y el `.env` se agregan a mano. El paso a paso está en
  [`entregables/README.md`](entregables/README.md).
- **Cumplimiento:** 4 sensores, 5 actuadores, MQTT, SQLite, ThingSpeak,
  panel SSE, 94 tests y documentación. Matriz completa en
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
| **Broker público** | `broker.hivemq.com:8883` va cifrado y los comandos van firmados, pero cualquiera puede leer los tópicos o publicar telemetría falsa; no se usan datos reales | un broker privado con usuario y clave (`MQTT_USER`, `MQTT_PASSWORD`) |
| **Sin internet** | con el backend prendido, el panel sigue en vivo por el broker local; lo que pasó sin internet no se copia después a HiveMQ ni a ThingSpeak (el historial queda en SQLite). Con el backend apagado y sin internet, la Pico carga y cobra sola y guarda hasta 200 mensajes | para una Pico real, poner la IP de la computadora en el certificado del broker local; ver [`docs/arquitectura.md`](docs/arquitectura.md#modo-híbrido-local-y-nube-a-la-vez) |
| **Panel** | login con cookie firmada y `PANEL_PASSWORD`; los datos de MQTT se escapan antes de pintarse; no tiene HTTPS propio | un proxy con HTTPS si se expone fuera de `127.0.0.1` |
| **Validador del circuito** | `scripts/validar_circuito.py` es del layout full-board generado por script; el circuito actual se cableó a mano y el validador no aplica | revisión visual con `scripts/ver_circuito.py` |
| **Pago simulado** | el RFID cobra de un saldo prepago en SQLite, sin pasarela real; OCPP 1.6J es mínimo y por defecto habla con una CSMS de demo | ver [`docs/ocpp_rfid.md`](docs/ocpp_rfid.md) |
| **Capturas/ZIP viejos** | `wokwi_01..10`, el ZIP y el informe son del layout anterior | regenerarlos cuando el firmware quede cerrado |
| **Sin CI ni integración** | solo hay 94 pruebas, casi todas unitarias; no se prueba `app.py`, SSE ni TalkBack en CI | workflow de pytest y pruebas de integración |

Ninguna de estas limitaciones impide la demo local, pero sí deben declararse
en la sustentación. El detalle y el estado están en
[`docs/checklist.md`](docs/checklist.md) y
[`docs/cumplimiento_requisitos.md`](docs/cumplimiento_requisitos.md).

## Integrantes y grupo

- Grupo 1: 
- Integrantes:
  - Abdias Ruedas 8-1011-2210 
  - Jose Sanchez 8-1032-2111
  - Miguel Martinez 8-960-778
  - Whitney Ault 8-984-1977
