# Lo que falta para entregar

Esta es la lista para revisar, punto por punto, lo que pide el enunciado
([`proyecto-final_DS8.pdf`](proyecto-final_DS8.pdf)) contra lo que hay en el
repositorio. Los símbolos significan esto:

- ✅ está y coincide con el repositorio;
- ⚠️ existe, pero está desactualizado o incompleto;
- ⏳ depende de algo que tienes que hacer tú (una cuenta, subir a Teams, la
  sustentación).

## Lo que pide el enunciado

| Requisito | Estado | Dónde está |
|---|---|---|
| Al menos 3 sensores distintos | ✅ **4** | DHT22, LDR, potenciómetro y HC-SR04, en `firmware/sensors.py` |
| Al menos 3 actuadores distintos | ✅ **5** | relé, servo, LED RGB, buzzer y LCD, todos en el diagrama |
| Código Python modular y comentado | ✅ | 17 módulos de firmware y 8 de backend, explicados con comentarios `#` |
| GPIO con las librerías adecuadas | ✅ | `machine`, `dht`, `network`, `time_pulse_us` |
| Lectura de sensores en tiempo real | ✅ | un Timer de 1 Hz, el DHT con caché y el HC-SR04 con límite de espera |
| Control de actuadores | ✅ | `firmware/control.py` (`apply_actuators`) y `firmware/actuators.py` |
| Cliente MQTT en el dispositivo | ✅ | uno propio, MQTT 3.1.1 con QoS 0 y 1 y *Last Will* (`firmware/mqtt_client.py`) |
| Broker HiveMQ, Mosquitto o EMQX | ✅ | `broker.hivemq.com:8883`, con TLS y el certificado validado |
| Base de datos con hora | ✅ | SQLite en modo WAL, 7 tablas, con `ts_nodo` y `ts_recepcion` |
| Registro de eventos y comandos | ✅ | las tablas `eventos` y `comandos`, con ACK y latencia |
| Consultas de históricos | ✅ | 13 consultas, la CLI y la API |
| Plataforma en la nube | ✅ | ThingSpeak con 8 campos (`backend/cloud.py`) |
| Dashboard en tiempo real | ✅ | el panel con SSE en `127.0.0.1:8000` |
| Comandos desde la nube | ✅ | TalkBack → MQTT → ACK |
| Programación por eventos | ✅ | interrupciones, Timer y asyncio en el nodo; paho → asyncio en el backend |
| Ajustes que sobreviven a un reinicio | ✅ | `set_mode`, `set_limit` y `demand_response` se guardan en `estado.json` |

## Lo que hay que entregar

| Entregable | Estado | Dónde está |
|---|---|---|
| Código en GitHub | ✅ | <https://github.com/1ault/ds8_p3> |
| Código en Teams | ⏳ | se sube el ZIP de `entregables/` |
| README | ✅ | [`README.md`](../README.md) |
| `requirements.txt` | ✅ | [`requirements.txt`](../requirements.txt), solo con aiohttp y paho-mqtt |
| Scripts SQL | ✅ | [`sql/schema.sql`](../sql/schema.sql) y [`sql/consultas.sql`](../sql/consultas.sql) |
| Diagrama de arquitectura | ✅ | [`img/arquitectura.png`](img/arquitectura.png) |
| Diagrama de flujo de datos | ✅ | [`img/flujo_datos.png`](img/flujo_datos.png) |
| Diagrama del modelo de datos | ✅ | [`img/modelo_datos.png`](img/modelo_datos.png) |
| Diagrama de estados | ✅ | [`img/fsm.png`](img/fsm.png) |
| Capturas del circuito | ⚠️ | `wokwi_00_circuito_actual.png` ya muestra el circuito de hoy; `wokwi_01` a `wokwi_10` son del montaje anterior |
| ZIP del proyecto Wokwi | ⚠️ | el de `entregables/` es del 28/11; se vuelve a bajar cuando el firmware quede cerrado |
| Documentación de arquitectura | ✅ | [`arquitectura.md`](arquitectura.md) |
| Documentación del flujo de datos | ✅ | [`flujo_datos.md`](flujo_datos.md) |
| Documentación de la nube | ✅ | [`plataforma_nube.md`](plataforma_nube.md) |
| Informe técnico | ⚠️ | [`latex/informe.pdf`](latex/informe.pdf): el circuito ya está al día, pero la parte de firmware hay que actualizarla y recompilar |
| Sustentación | ⏳ | [`guia_demo.md`](guia_demo.md); faltan las diapositivas y ensayar |

## Cómo se evalúa

| Criterio | Peso | Cómo lo demostramos |
|---|---|---|
| Que funcione completo | 30 % | la cadena entera: sensores → estados → actuadores → MQTT → SQLite → panel → ThingSpeak |
| Calidad del código | 10 % | módulos con un solo trabajo, todo configurable en `config.py`, lógica sin hardware, SQL parametrizado y 94 pruebas |
| Integración | 5 % | MQTT real, SQLite, ThingSpeak, el panel en vivo y Wokwi |
| Documentación | 5 % | el README, estos documentos y el informe |
| Sustentación | **50 %** | [`guia_demo.md`](guia_demo.md), más las diapositivas o un video |

## En qué orden cerrar

Este orden evita rehacer cosas: primero se termina lo que cambia el código y
al final se regeneran las capturas, el ZIP y el informe.

1. ✅ **El circuito.** 20 piezas y 62 conexiones, con el relé y el RFID. El
   diagrama del repositorio y el de
   [ds8_p3](https://wokwi.com/projects/481987577531457537) son idénticos.
2. ✅ **El firmware.** El pago con RFID funciona, también sin internet (ver
   [`ocpp_rfid.md`](ocpp_rfid.md)). Ojo: al proyecto web ds8_p3 todavía le
   faltan `billetera.py` y `secretos.py`. `billetera.py` hay que subirlo;
   `secretos.py` lleva la clave, así que en el proyecto web solo conviene
   ponerlo si es privado. Sin él, la Pico rechaza los comandos y la lista
   de saldos, y no autoriza ninguna manilla.
3. **Regenerar lo que depende del firmware.** Las capturas `wokwi_01` a
   `wokwi_10`, el ZIP de Wokwi y el `informe.pdf`.
4. **Las pruebas.** `.venv\Scripts\python -m pytest -q` tiene que dar
   **94 passed**.
5. **Wokwi.** Que arranque, se conecte al WiFi, encuentre el LCD en `0x27` y
   mande telemetría.
6. **El backend.** `python -m backend.main`, el panel en
   <http://127.0.0.1:8000>, al menos una lectura en SQLite y una consulta de
   históricos.
7. **ThingSpeak.** Completar el `.env` y ver salir un envío y entrar un
   comando de TalkBack. Si alguna clave quedó expuesta, regenerarla.
8. **La sustentación.** Unas 10 a 12 diapositivas, ensayar el guion y grabar
   un video por si falla algo en vivo.
9. **Teams.** Subir el código, el ZIP de Wokwi, el informe y las capturas. El
   script `scripts\armar_entregables.py` junta todo en `entregables/` (ver
   [`../entregables/README.md`](../entregables/README.md)).
10. **Git.** Revisar con `git status` que el `.env` y `data/*.db` no estén
    versionados antes de subir.

## Las evidencias que tienes que tomar tú

Estas no las puede generar ningún script, porque dependen de tus cuentas o
de la demo en vivo:

| Evidencia | Dónde | Qué tiene que verse |
|---|---|---|
| El canal de ThingSpeak | thingspeak.com | los 8 campos con sus gráficas |
| TalkBack | thingspeak.com | un comando en la cola |
| El panel funcionando | `127.0.0.1:8000` | los indicadores, la gráfica y los eventos |
| El monitor serie | Wokwi | WiFi, LCD y telemetría |
| SQLite | la terminal | `SELECT COUNT(*) FROM lecturas;` con filas |
| GitHub | github.com | el README y la estructura |
| La sustentación | video o Teams | la demo de 8 a 10 minutos |

## Una revisión rápida

Si solo tienes un minuto, corre esto:

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m backend.cli lecturas --n 5
.venv\Scripts\python -m backend.cli estadisticas --horas 24
```

| Qué | Qué deberías ver |
|---|---|
| `pytest -q` | `94 passed` |
| Wokwi | `[ev] WiFi conectado`, `LCD listo en 0x27` y líneas `tele ...` |
| El panel | que abra y que los datos se muevan |
| SQLite | filas en lecturas, eventos y comandos |
