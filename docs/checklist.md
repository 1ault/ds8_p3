# Checklist de entrega

Verificación punto por punto del enunciado del curso
(`proyecto-final_DS8.pdf`, material local que no se versiona). Leyenda:

- ✅ incluido y coherente con el repo.
- ⚠️ existe pero está desactualizado o incompleto.
- ⏳ requiere un paso del estudiante (cuenta, Teams, sustentación).

---

## 1. Requisitos funcionales

| Requisito | Estado | Dónde se cumple |
|---|---|---|
| Mínimo 3 sensores diferentes | ✅ **4** | DHT22, LDR, potenciómetro y HC-SR04 en `firmware/sensors.py` |
| Mínimo 3 actuadores diferentes | ✅ **5** | servo, LED RGB, buzzer, LCD y LED de salida; el relé del diseño de referencia falta en el diagrama actual (⚠️) |
| Código Python modular y documentado | ✅ | 11 módulos de firmware + 8 de backend, sin docstrings y con comentarios `#` |
| GPIO con librerías apropiadas | ✅ | `machine`, `dht`, `network`, `time_pulse_us` |
| Lectura de sensores en tiempo real | ✅ | Timer de 1 Hz, DHT con caché, HC-SR04 con timeout |
| Control de actuadores | ✅ | `app.py::_apply_actuators`, `actuators.py` |
| Cliente MQTT en el dispositivo | ✅ | MQTT 3.1.1 propio, QoS 0/1, LWT (`firmware/mqtt_client.py`) |
| Broker HiveMQ / Mosquitto / EMQX | ✅ | `broker.hivemq.com:1883` |
| Base de datos con timestamp | ✅ | SQLite WAL, 5 tablas, `ts_nodo` + `ts_recepcion` |
| Registrar eventos y comandos | ✅ | tablas `eventos` y `comandos` con ACK y latencia |
| Consultas de históricos | ✅ | 13 consultas + CLI + API |
| Plataforma en la nube | ✅ | ThingSpeak de 8 campos (`backend/cloud.py`) |
| Dashboard en tiempo real | ✅ | panel SSE en `127.0.0.1:8000` |
| Comandos desde la nube | ✅ | TalkBack → MQTT → ACK |
| Programación orientada a eventos | ✅ | ISR + Timer + asyncio; paho → asyncio en el backend |
| Persistencia de ajustes tras reinicio | ⚠️ | `set_mode`, `set_limit` y `demand_response` viven en RAM |

---

## 2. Entregables

| Entregable | Estado | Ubicación |
|---|---|---|
| Código fuente en GitHub | ✅ | <https://github.com/1ault/ds8_p3> |
| Código fuente en Teams | ⏳ | subir el ZIP de `entregables/` |
| README | ✅ | [`README.md`](../README.md) |
| `requirements.txt` | ✅ | [`requirements.txt`](../requirements.txt); solo aiohttp y paho-mqtt |
| Scripts SQL | ✅ | [`sql/schema.sql`](../sql/schema.sql), [`sql/consultas.sql`](../sql/consultas.sql) |
| Diagrama de arquitectura | ✅ | [`docs/img/arquitectura.png`](img/arquitectura.png) |
| Diagrama de flujo de datos | ✅ | [`docs/img/flujo_datos.png`](img/flujo_datos.png) |
| Diagrama del modelo de datos | ✅ | [`docs/img/modelo_datos.png`](img/modelo_datos.png) |
| Diagrama de la FSM | ✅ | [`docs/img/fsm.png`](img/fsm.png) |
| Capturas del circuito | ⚠️ | `docs/capturas/wokwi_*.png` son del layout full-board del 28/11 |
| ZIP del proyecto Wokwi | ⚠️ | `entregables/Wokwi_EV_SmartCharge_PicoW.zip` (28/11) |
| Documentación de arquitectura | ✅ | [`arquitectura.md`](arquitectura.md) |
| Documentación de flujo de datos | ✅ | [`flujo_datos.md`](flujo_datos.md) |
| Documentación de la nube | ✅ | [`plataforma_nube.md`](plataforma_nube.md) |
| Informe técnico | ⚠️ | [`docs/latex/informe.pdf`](latex/informe.pdf): full-board con relé |
| Sustentación oral | ⏳ | [`guia_demo.md`](guia_demo.md); faltan diapositivas y ensayo |

---

## 3. Criterios de evaluación

| Criterio | Peso | Cómo se demuestra |
|---|---|---|
| Funcionamiento completo | 30 % | cadena sensores → FSM → actuadores → MQTT → SQLite → panel → ThingSpeak |
| Calidad del código | 10 % | módulos de una responsabilidad, `config.py`, lógica pura, SQL parametrizado, 23 tests |
| Integración | 5 % | MQTT real, SQLite, ThingSpeak, panel SSE y Wokwi |
| Documentación | 5 % | README + este paquete + informe de 44 páginas |
| Sustentación | **50 %** | [`guia_demo.md`](guia_demo.md) + diapositivas/video |

---

## 4. Antes de entregar (orden recomendado)

1. **Unificar el circuito.** Agregar el relé al `diagram.json` actual (o
   volver al layout full-board) y cablear:
   `GP2 → IN`, `VCC → 5 V`, `GND → GND`, `COM → 3V3`, `NO → rEV:2`.
2. **Arreglar el validador.** `python scripts/validar_circuito.py` debe
   terminar sin `KeyError`; hoy asume `relay1`.
3. **Regenerar artefactos.** Capturas de Wokwi, ZIP de `entregables/` y
   `informe.pdf` con el mismo layout.
4. **Pruebas.** `.venv\Scripts\python -m pytest -q` → **23 passed**.
5. **Wokwi.** Arranque con WiFi, LCD en `0x27` y telemetría.
6. **Backend.** `python -m backend.main`, panel en <http://127.0.0.1:8000>,
   una lectura en SQLite y una consulta de históricos.
7. **ThingSpeak.** Completar `.env`, ver un envío y un comando de TalkBack.
   Rotar las claves si estuvieron expuestas.
8. **Sustentación.** Preparar 10–12 diapositivas, ensayar el guion y grabar
   un video de respaldo.
9. **Teams.** Subir código, ZIP de Wokwi, informe y capturas.
10. **Git.** `git status` limpio; confirmar que `.env` y `data/*.db` no están
    versionados; `git push`.

---

## 5. Evidencias que debe tomar el estudiante

| Evidencia | Dónde | Qué debe verse |
|---|---|---|
| Canal de ThingSpeak | thingspeak.com | 8 campos con gráficas |
| TalkBack | thingspeak.com | un comando en la cola |
| Panel en operación | `127.0.0.1:8000` | KPIs, gráfica y eventos |
| Monitor serie | Wokwi | WiFi, LCD, telemetría |
| SQLite | consola | `SELECT COUNT(*) FROM lecturas;` |
| GitHub | github.com | README renderizado y estructura |
| Sustentación | video/Teams | demo de 8–10 min |

---

## 6. Verificación rápida

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m backend.cli lecturas --n 5
.venv\Scripts\python -m backend.cli estadisticas --horas 24
```

| Comprobación | Resultado esperado |
|---|---|
| `pytest -q` | `23 passed` |
| Wokwi | `[ev] WiFi conectado`, `LCD listo en 0x27`, `tele ...` |
| Panel | `200 OK` y datos en vivo |
| SQLite | lecturas, eventos y comandos con filas |
