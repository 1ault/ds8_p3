# EV SmartCharge: microrred y cargador de vehículos eléctricos con Pico W

Proyecto final de **Desarrollo de Software VIII** (UTP), escenario 5: *Microred Eléctrica e Infraestructura de Carga para Vehículos Eléctricos (Smart EV Charging)*.

El proyecto simula, en Wokwi y sobre dos breadboards, un punto de carga de 7.4 kW que comparte la acometida de un edificio con paneles solares. Una **Raspberry Pi Pico W con MicroPython** hace lo siguiente:

- mide la generación solar, la demanda del edificio, la temperatura del cargador y la presencia del vehículo;
- decide cuánta potencia puede entregar sin sobrecargar la red;
- envía la telemetría por **MQTT (HiveMQ)** a un backend en Python, que la guarda en **SQLite** y la publica en **ThingSpeak**;
- recibe comandos desde la nube (TalkBack), desde el panel web o desde la CLI.

![Arquitectura](docs/img/arquitectura.png)

## Contenido del repositorio

| Carpeta | Qué contiene |
|---|---|
| `firmware/` | MicroPython para la Pico W: `main.py`, `app.py` (eventos: IRQ, Timer, asyncio), `microgrid.py` (lógica y FSM), `sensors.py`, `actuators.py`, `storage.py` (registro local), `clock.py`, `mqtt_client.py`, `net.py`, `lcd_i2c.py`, `config.py`, `diagram.json` (circuito de Wokwi) |
| `backend/` | Servicio asyncio: puente MQTT, SQLite, comandos con ACK, ThingSpeak (canal y TalkBack), API REST, panel web en vivo (SSE) y CLI de históricos |
| `sql/` | `schema.sql` (tablas, índices y vistas) y `consultas.sql` (13 consultas de históricos) |
| `tests/` | 22 pruebas con pytest (lógica de microrred, protocolo de comandos y almacenamiento) |
| `docs/` | Informe LaTeX (`docs/latex/informe.pdf`), diagramas TikZ, capturas y guías de instalación/circuito |
| `scripts/` | Generador y validador del circuito, demo automática en Wokwi, descarga del ZIP, figuras de históricos y compilación de la documentación |
| `entregables/` | Carpeta local para Teams (`.env`, ZIP de Wokwi, PDF); no se versiona salvo su `README.md` |

## Hardware (Wokwi + breadboard)

| Tipo | Componente | GPIO | Función en la microrred |
|---|---|---|---|
| Sensor | DHT22 | GP28 | Temperatura del cargador (reduce la potencia a 40 °C, falla a 55 °C) |
| Sensor | LDR (fotorresistencia) | GP26 / ADC0 | Irradiancia, convertida a generación solar (0 a 6 kW) |
| Sensor | Potenciómetro | GP27 / ADC1 | Demanda del edificio (0 a 10 kW) |
| Sensor | HC-SR04 | TRIG GP17, ECHO GP16 | Vehículo en la plaza (< 60 cm) |
| Entrada (IRQ) | Pulsador rojo | GP19 | Parada de emergencia (E-STOP) |
| Entrada (IRQ) | Pulsador verde | GP18 | Iniciar o detener la sesión; restablecer una falla |
| Actuador | Relé + LED | GP2 | Contactor del cargador |
| Actuador | Servo | GP3 | Bloqueo del conector |
| Actuador | LED RGB (PWM) | GP22 / GP21 / GP20 | Estado: verde, cian, azul, ámbar, rojo |
| Actuador | Buzzer (PWM) | GP6 | Avisos y sirena de falla |
| Actuador | LCD 16×2 I²C | SDA GP4, SCL GP5 | Potencias, estado y energía de la sesión |

![Circuito](docs/capturas/wokwi_00_circuito_breadboard.png)

El montaje está pensado para que se lea de un vistazo: **dos breadboards de
830 puntos**, solo la **Pico W insertada** (es la única que va girada 270°
para que sus 40 pines entren en los agujeros) y los **16 módulos fuera**, en
una sola fila, en su orientación por defecto y sin superponerse. Rojo = 3V3 o
5 V, negro = GND y un color por señal. El diagrama se genera con
[`scripts/generar_diagrama.py`](scripts/generar_diagrama.py) y se valida con
[`scripts/validar_circuito.py`](scripts/validar_circuito.py): pines, colores,
solapes y cables que no pasan sobre otro componente. Detalle de pines y
reglas en [`docs/circuito.md`](docs/circuito.md).

## Cómo ejecutarlo

La puesta en marcha completa (backend, Wokwi web, VS Code y ThingSpeak) está
en [`docs/instalacion.md`](docs/instalacion.md). Resumen:

### 1. Simulación en Wokwi

**Opción A, en el navegador (Firefox, Chrome…):**

1. Abre <https://wokwi.com/projects/new/micropython-pi-pico-w>.
2. Sube los `.py` de `firmware/` con *Upload file(s)…*.
3. Reemplaza `diagram.json` por `firmware/diagram.json`.
4. Pulsa ▶.

**Opción B, en VS Code:**

1. Instala la extensión *Wokwi Simulator*.
2. Descarga el firmware de MicroPython para Pico W, [`RPI_PICO_W-20260406-v1.28.0.uf2`](https://micropython.org/resources/firmware/RPI_PICO_W-20260406-v1.28.0.uf2), y guárdalo en `firmware/`. No está en el repositorio porque es un binario descargable.
3. Abre la carpeta `firmware/` y ejecuta *Wokwi: Start Simulator*.
4. Ejecuta `firmware/subir_a_wokwi.bat` para copiar los `.py` a la Pico simulada.

La Pico W se conecta a `Wokwi-GUEST`, sincroniza el reloj y publica en `ds8/evcharge/ev01/#`.

### 2. Backend, base de datos y panel

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env        # y completa las claves de ThingSpeak
.venv\Scripts\python -m backend.main
```

- El panel queda en <http://127.0.0.1:8000>.
- La base `data/evcharge.db` se crea sola a partir de `sql/schema.sql`.
- El `.env` con las claves **no se publica**. El backend lo busca en la raíz y, si no está, en `entregables/.env`.

### 3. Históricos desde la terminal

```powershell
.venv\Scripts\python -m backend.cli lecturas --n 20
.venv\Scripts\python -m backend.cli eventos --nivel critical
.venv\Scripts\python -m backend.cli sesiones
.venv\Scripts\python -m backend.cli estadisticas --horas 24
.venv\Scripts\python -m backend.cli enviar "set_mode:eco"
sqlite3 data/evcharge.db < sql/consultas.sql
```

### 4. Pruebas

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

## MQTT

| Tópico | Sentido | QoS | Contenido |
|---|---|---|---|
| `ds8/evcharge/ev01/telemetry` | nodo → backend | 0 | Cada 5 s: potencias, temperatura, estado, energía, `seq`, `ts_ms` |
| `ds8/evcharge/ev01/events` | nodo → backend | 1 | Cambios de estado, E-STOP, fallas, sobrecarga, fin de sesión |
| `ds8/evcharge/ev01/status` | nodo → backend | 1, retenido | `online` / `offline` (Last Will) |
| `ds8/evcharge/ev01/ack` | nodo → backend | 1 | Resultado de cada comando (`id`, `ok`, `result`) |
| `ds8/evcharge/ev01/history` | nodo → backend | 1 | Últimas lecturas guardadas en la flash del nodo |
| `ds8/evcharge/ev01/cmd` | backend → nodo | 1 | `{id, cmd, args, source}` |

**Comandos** (lista blanca validada en el backend y en el nodo). Se usa el mismo formato en el panel, la CLI y ThingSpeak TalkBack:

- `start`, `stop`, `reset`, `estop`, `ping`
- `set_mode:eco|normal|fast`
- `set_limit:<kW>`
- `demand_response:<kW>|off`
- `history:<n>`
- `mute:on|off`

## ThingSpeak

- **Canal**, con 8 campos:
  1. Solar kW
  2. Edificio kW
  3. EV kW
  4. Red kW
  5. Temp °C
  6. Energía de la sesión kWh
  7. Código de estado
  8. Límite de red kW
- **TalkBack:** el backend consulta `execute.json` cada 10 s y reenvía el comando al nodo por MQTT. El resultado queda auditado en la tabla `comandos`.

Los pasos para configurarlo están en el informe, sección *Configuración de la nube*.

## Entregables

La carpeta [`entregables/`](entregables/README.md) es local y está ignorada por
git (salvo su README). Allí van el `.env` con las claves reales de ThingSpeak,
el ZIP de Wokwi y la copia del informe para Teams. Nunca se commitea el `.env`;
la plantilla pública es [`.env.example`](.env.example).

## Documentación

- [`docs/instalacion.md`](docs/instalacion.md): backend, Wokwi web, VS Code y ThingSpeak.
- [`docs/circuito.md`](docs/circuito.md): disposición, pines, colores y notas de hardware real.
- [`firmware/README_WOKWI.md`](firmware/README_WOKWI.md): importar el nodo en Wokwi web.
- [`firmware/README_VSCODE.md`](firmware/README_VSCODE.md): extensión Wokwi y `subir_a_wokwi.bat`.
- [`entregables/README.md`](entregables/README.md): qué se entrega y cómo regenerarlo.

El informe completo está en [`docs/latex/informe.pdf`](docs/latex/informe.pdf). Incluye la arquitectura, el flujo de datos, la máquina de estados, el modelo de datos, la configuración de la nube, las pruebas y las capturas de la demo.

Para regenerarlo:

```powershell
.venv\Scripts\python scripts/compilar_docs.py
```
