# Entender el proyecto de punta a punta

Guía para alguien que abre el repositorio por primera vez: qué hace el
sistema, por dónde entra un dato, qué archivo tocar para cada cambio y qué
preguntas puede hacer el jurado.

---

## 1. La idea en una frase

Una **Pico W** mide el sol, la demanda del edificio, la temperatura del
cargador y si hay un vehículo; decide cuánta potencia puede entregar sin
superar el límite de red; mueve un relé, un servo, un LED RGB, un buzzer y un
LCD; y publica todo por **MQTT** a un **backend Python** que guarda en
**SQLite**, muestra un **panel web** y sincroniza con **ThingSpeak**.

## 2. Los tres actores

| Actor | Qué hace | Dónde vive |
|---|---|---|
| Nodo | lee sensores, ejecuta la FSM, mueve actuadores, publica MQTT | `firmware/` (MicroPython) |
| Broker | transporta telemetría, eventos, comandos y ACK | HiveMQ público |
| Backend | persiste, valida comandos, sirve el panel y la nube | `backend/` (Python/asyncio) |

## 3. Recorrido de una lectura

```
DHT22/LDR/POT/HC-SR04
        │
        ▼
sensors.py ──► microgrid.step() ──► actuators.py
        │                 │
        │                 └── eventos de estado / falla / sesión
        ▼
app.py _stamp() ──► mqtt_client.py ──► HiveMQ
                                      │
                                      ▼
                         backend/mqtt_bridge.py
                                      │
                    ┌─────────────────┼─────────────────┐
                    ▼                 ▼                 ▼
             storage.py         panel SSE         cloud.py
             (SQLite)           (navegador)      (ThingSpeak)
```

Cada lectura lleva `ts_ms` entero, `iso`, `seq` y `synced`; si no hay broker,
se guarda en `pendientes.jsonl` y se reenvía al reconectar.

## 4. Recorrido de un comando

```
panel / CLI / TalkBack
        │
        ▼
commands.py (lista blanca + auditoría)
        │
        ▼
MQTT ds8/evcharge/ev01/cmd
        │
        ▼
app.py execute() ──► microgrid / actuadores
        │
        ▼
MQTT .../ack (id, ok, result)
        │
        ▼
commands.py cierra el comando con latencia (o TIMEOUT a los 8 s)
```

## 5. La FSM en cinco estados

| Estado | Cuándo | Relé |
|---|---|---|
| `AVAILABLE` | no hay vehículo | abierto |
| `CONNECTED` | vehículo presente, sin sesión | abierto |
| `CHARGING` | sesión activa y presupuesto ≥ 1,4 kW | cerrado |
| `PAUSED` | sesión activa pero sin potencia suficiente | abierto |
| `FAULT` | E-STOP o temperatura ≥ 55 °C | abierto; requiere reset |

## 6. El algoritmo de potencia

```
normal/fast:  disponible = 9 kW (red) + solar − demanda
eco:          disponible = solar − demanda
              kw = min(disponible, 7,4 kW)
              si hay demand_response y no es fast: min(kw, dr)
              si temperatura ≥ 40 °C: min(kw, 3,7 kW)
```

Por debajo de **1,4 kW** (6 A) no se carga: la FSM pasa a `PAUSED`.

## 7. Qué archivo tocar

| Quiero cambiar… | Archivo |
|---|---|
| un pin, un tiempo o un límite | `firmware/config.py` |
| la lógica de potencia o la FSM | `firmware/microgrid.py` |
| la lectura de un sensor | `firmware/sensors.py` |
| un actuador | `firmware/actuators.py` |
| el bucle de eventos | `firmware/app.py` |
| un tópico o comando MQTT | `firmware/config.py`, `backend/commands.py` |
| una tabla o consulta SQL | `sql/schema.sql`, `sql/consultas.sql` |
| la API o el panel | `backend/main.py`, `backend/static/index.html` |
| la nube | `backend/cloud.py`, `.env` |
| el circuito | `firmware/diagram.json` |

## 8. Lo que hay que saber para la sustentación

- **¿Por qué un backend?** SQLite no cabe en la Pico; además valida comandos,
  audita, reintenta y desacopla ThingSpeak.
- **¿Cómo se confirma un comando?** QoS 1 + ACK con `id`; sin ACK en 8 s queda
  `TIMEOUT`.
- **¿Cómo se evita duplicar lecturas?** `UNIQUE (dispositivo, seq, ts_nodo)` +
  `INSERT OR IGNORE`.
- **¿Qué pasa sin WiFi?** Cola `pendientes.jsonl`, Last Will `offline` y
  reenvío al reconectar.
- **¿Qué pasa sin nube?** Todo funciona en local; el panel muestra la nube
  inactiva.
- **¿Por qué `const()` y sin docstrings?** Para no gastar RAM en la Pico; los
  comentarios `#` no llegan al bytecode.
- **¿Qué falta?** El relé en el diagrama actual, persistir ajustes, unificar
  PDF/ZIP/capturas y la sustentación (ver [`checklist.md`](checklist.md)).

## 9. Glosario

- **Presupuesto**: kW que puede tomar el cargador sin pasarse de red.
- **Derate**: reducción al 50 % por temperatura.
- **Sesión**: intervalo entre `start` y `stop` (o retirada del vehículo).
- **Cola offline**: mensajes guardados en flash sin MQTT.
- **ACK**: confirmación del nodo con el `id` y el resultado del comando.
- **SSE**: eventos del servidor al navegador para el panel en vivo.
