# Cómo cumple el proyecto lo que pide el enunciado

Este es el proyecto final de **Desarrollo de Software VIII** (UTP), escenario
5: *Microred Eléctrica e Infraestructura de Carga para Vehículos Eléctricos*.
Aquí recorremos el enunciado
([`proyecto-final_DS8.pdf`](proyecto-final_DS8.pdf)) requisito por requisito
y decimos, para cada uno, cómo lo resolvimos y dónde se puede comprobar.

Hoy las **94 pruebas pasan** y el firmware arranca en Wokwi: se conecta al
WiFi, enciende el LCD y manda telemetría.

## Los requisitos técnicos

| # | Lo que pide | Cómo lo cumplimos | Dónde verlo | Estado |
|---|---|---|---|---|
| 1 | **Al menos 3 sensores distintos** | Usamos cuatro: el DHT22 (temperatura y humedad), la LDR (luz), el potenciómetro (consumo del edificio) y el HC-SR04 (distancia al auto) | `firmware/sensors.py`; los pines en `firmware/config.py` | ✅ 4 |
| 2 | **Al menos 3 actuadores distintos** | Usamos cinco: el relé, el servo, el LED RGB, el buzzer y el LCD por I²C | `firmware/actuators.py` y `firmware/lcd_i2c.py` | ✅ 5 |
| 3 | **Código Python modular, por eventos y documentado** | 19 módulos de firmware y 12 de backend, explicados con comentarios `#` y con la lógica separada del hardware | `firmware/`, `backend/` y [`arquitectura.md`](arquitectura.md) | ✅ |
| 4 | **GPIO con las librerías adecuadas** | `machine` (Pin, PWM, ADC, I2C, Timer y `time_pulse_us`), `dht` y `network` | `firmware/sensors.py`, `actuators.py` y `net.py` | ✅ |
| 5 | **Lectura de sensores en tiempo real** | Un Timer de 1 Hz; el DHT guarda su última lectura 2 s y el HC-SR04 deja de esperar a los 30 ms. Si un sensor falla, los demás siguen | `firmware/control.py` y `firmware/sensors.py` | ✅ |
| 6 | **Control de actuadores** | La lógica decide el estado y el ciclo de control mueve el relé, el servo, el LED, el buzzer y el LCD | `firmware/microgrid.py` y `firmware/control.py` (`apply_actuators`) | ✅ |
| 7 | **Cliente MQTT en el dispositivo** (HiveMQ, Mosquitto o EMQX) | Escribimos un cliente MQTT 3.1.1 propio: conexión con *Last Will*, publicación con QoS 0 y 1, confirmaciones, keepalive, reconexión con esperas crecientes y TLS con el certificado validado. Los comandos llegan firmados | `firmware/mqtt_client.py` y `firmware/commands.py`, contra `broker.hivemq.com:8883` | ✅ |
| 8 | **Base de datos con lecturas, eventos, comandos e históricos** | SQLite en modo WAL con 7 tablas, 2 vistas, índices y 13 consultas listas | `sql/schema.sql`, `sql/consultas.sql`, `backend/storage.py` y `backend/cli.py` | ✅ |
| 9 | **Nube con dashboard y comandos hacia el dispositivo** | ThingSpeak: un canal de 8 campos que se actualiza cada 20 s, y TalkBack revisado cada 10 s | `backend/cloud.py` y [`plataforma_nube.md`](plataforma_nube.md) | ✅ (con tus claves) |
| 10 | **Programación modular y orientada a eventos** | En el nodo, interrupciones con `ThreadSafeFlag`, un Timer y tareas de asyncio; en el backend, una cola de paho hacia asyncio y SSE | `firmware/inputs.py`, `firmware/control.py` y `backend/main.py` | ✅ |

## Cómo se evalúa

| Criterio | Peso | Qué lo demuestra |
|---|---|---|
| Que el sistema funcione completo | 30 % | la cadena sensores → estados → actuadores → MQTT → SQLite → panel → ThingSpeak, y el arranque en Wokwi |
| Calidad del código | 10 % | módulos con un solo trabajo, ningún número suelto fuera de `config.py`, lógica que se prueba sin hardware, SQL parametrizado y 94 pruebas |
| Integración de todo | 5 % | los diagramas de arquitectura, flujo de datos y modelo de datos, y MQTT real |
| Documentación | 5 % | el README, la carpeta `docs/` y el informe |
| Sustentación | **50 %** | [`guia_demo.md`](guia_demo.md); faltan las diapositivas o el video |

## Lo que hay que entregar

| Entregable | Estado | Dónde |
|---|---|---|
| Código en GitHub | ✅ | <https://github.com/1ault/ds8_p3>, rama `main` |
| Código en Teams | ⏳ lo subes tú | `entregables/` |
| `README.md` | ✅ | [`README.md`](../README.md) |
| `requirements.txt` | ✅ | [`requirements.txt`](../requirements.txt): aiohttp y paho-mqtt |
| Scripts SQL | ✅ | [`sql/schema.sql`](../sql/schema.sql) y [`sql/consultas.sql`](../sql/consultas.sql) |
| Diagrama de arquitectura | ✅ | [`img/arquitectura.png`](img/arquitectura.png), explicado en [`arquitectura.md`](arquitectura.md) |
| Diagrama de flujo de datos | ✅ | [`img/flujo_datos.png`](img/flujo_datos.png), explicado en [`flujo_datos.md`](flujo_datos.md) |
| Diagrama del modelo de datos | ✅ | [`img/modelo_datos.png`](img/modelo_datos.png), explicado en [`base_datos.md`](base_datos.md) |
| Diagrama de estados | ✅ | [`img/fsm.png`](img/fsm.png) |
| Capturas del circuito | ⚠️ a medias | `wokwi_00_circuito_actual.png` es el circuito de hoy; `wokwi_01` a `wokwi_10` son del montaje anterior |
| ZIP del proyecto Wokwi | ⚠️ viejo | el de `entregables/` es del 28/11; se vuelve a bajar al cerrar el firmware |
| Documentación de la arquitectura IoT | ✅ | [`arquitectura.md`](arquitectura.md) |
| Documentación del flujo de datos | ✅ | [`flujo_datos.md`](flujo_datos.md) |
| Documentación de la nube | ✅ | [`plataforma_nube.md`](plataforma_nube.md) |
| Informe técnico | ⚠️ | [`latex/informe.pdf`](latex/informe.pdf): falta poner al día la parte de firmware y recompilar |
| Sustentación | ⏳ | [`guia_demo.md`](guia_demo.md); faltan las diapositivas y ensayar |

## Lo que todavía falta, y cómo cerrarlo

### El circuito ya está

El `diagram.json` tiene **dos breadboards pequeñas, 20 piezas y 62
conexiones**. Incluye el relé `relay1`, que es el que maneja el firmware como
contactor, y el lector RFID `rfid1` (un MFRC522). Es exactamente el mismo
diagrama del proyecto
[ds8_p3](https://wokwi.com/projects/481987577531457537). El lector ya
funciona con el firmware y el saldo simulado; cómo encaja está en
[`ocpp_rfid.md`](ocpp_rfid.md).

### El informe, el ZIP y las capturas

Estos tres se quedaron atrás y conviene regenerarlos juntos, al final:

- el `informe.pdf` y el ZIP de Wokwi son del 28/11;
- el `diagram.json` y la captura `wokwi_00_circuito_actual.png` ya son del
  circuito de hoy (01/12).

Cuando el firmware quede cerrado, se suben los `.py` a ds8_p3 y se vuelven a
generar las capturas `wokwi_01` a `wokwi_10`, el ZIP y el informe.

### La sustentación, que es la mitad de la nota

El guion está en [`guia_demo.md`](guia_demo.md). Lo que falta:

- las diapositivas (unas 10 a 12);
- un video o al menos un ensayo con cronómetro;
- tus propias capturas de ThingSpeak y TalkBack;
- tener claro qué hacer si falla `Wokwi-GUEST` o el broker.

### Mejoras que quedarían bien

- Regenerar las claves de ThingSpeak si alguna vez quedaron expuestas.
- Correr las pruebas automáticamente en cada cambio (CI) y sumar pruebas de
  integración.
- Agregar TLS al cliente MQTT del firmware (ver [`seguridad.md`](seguridad.md)).

## Para comprobarlo tú mismo

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m backend.cli lecturas --n 5
.venv\Scripts\python -m backend.cli estadisticas --horas 24
```

Las pruebas deberían dar `94 passed`, y las dos consultas devuelven datos si
el backend ya estuvo corriendo con el nodo.

Un detalle: existe `scripts\validar_circuito.py`, pero se escribió para el
montaje anterior y no reconoce el diagrama de hoy. El circuito se revisa
abriéndolo en Wokwi o con `scripts\ver_circuito.py` (ver
[`circuito.md`](circuito.md)).

En el monitor serie de Wokwi deberías ver algo así:

```
[ev] WiFi conectado: 10.10.0.x
[ev] arranque firmware 1.0.0 (ev01)
[ev] LCD listo en 0x27
[ev] evento online
[ev] tele seq=3 CONNECTED pv=4.87 load=3.42 ... T=31.0 dist=35.5
```

## Palabras que se repiten

- **Sesión:** el tiempo entre un `start` y un `stop`, o hasta que se va el
  auto.
- **Presupuesto:** la potencia máxima que el cargador puede tomar sin pasarse
  del límite de la red.
- **Derate:** bajar la potencia a la mitad cuando la temperatura llega a
  40 °C.
- **Falla:** el estado `FAULT`, por E-STOP o por llegar a 55 °C; para salir
  hace falta un reset.
- **Cola offline:** los mensajes que la Pico guarda mientras no hay MQTT.
- **ACK:** la confirmación del nodo con el `id` del comando y su resultado.
