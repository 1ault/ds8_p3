# La demostración

La sustentación vale el **50 %** de la nota, así que merece tanto cuidado como
el código. Aquí hay un guion para contar el proyecto en 8 a 10 minutos, las
preguntas que suelen hacer y la lista de evidencias que conviene tener a
mano. Lo mejor que puedes hacer con esto es ensayarlo un par de veces en voz
alta.

## Cinco minutos antes

Levanta el backend:

```powershell
cd C:\Users\Usuario\code\iot_sem
.venv\Scripts\activate
.venv\Scripts\python -m backend.main
```

Y deja abiertas estas ventanas, para no andar buscándolas en vivo:

- el panel en <http://127.0.0.1:8000> (o el puerto de `WEB_PORT`), ya con la
  sesión iniciada;
- el proyecto [ds8_p3](https://wokwi.com/projects/481987577531457537) en
  Wokwi, ya con **Play** pulsado;
- el canal de ThingSpeak y TalkBack, si configuraste las claves;
- y una terminal libre para la CLI.

Antes de entrar, confirma que todo responde:

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m backend.cli lecturas --n 3
```

Deberías ver `94 passed` y tres lecturas recientes.

**Si algo falla en el momento:** sin Internet, el panel y SQLite siguen
funcionando, así que puedes mostrar el histórico ya guardado y el video de
respaldo. Si Wokwi se queda sin IP en `Wokwi-GUEST`, detén la simulación y
vuelve a darle Play; suele bastar.

## El guion

Esta es una forma de repartir el tiempo. No hace falta decir las frases tal
cual; son la idea de cada momento.

| Minuto | Qué muestras | Qué cuentas |
|---|---|---|
| 0:00 | el diagrama de arquitectura | "Son cuatro capas: la Pico W, el broker MQTT, el backend en Python y la nube con el panel." |
| 0:45 | el circuito en Wokwi | "Cuatro sensores, dos botones, cinco actuadores y un lector RFID, en dos breadboards pequeñas." |
| 1:30 | el monitor serie | "Se conecta al WiFi, pone el reloj en hora, encuentra el LCD en 0x27 y manda telemetría cada 5 segundos." |
| 2:15 | el panel | "Aquí están los indicadores, la gráfica de la última hora y los eventos en vivo." |
| 3:00 | pulsas **SESIÓN** (o mandas `start`) | "El cargador pasa a CHARGING y el relé cierra el circuito hacia el auto." |
| 3:45 | modo **eco** y subes el consumo | "En eco solo usa el sobrante solar; si no alcanza, se pausa." |
| 4:30 | `demand_response:2.0` | "La distribuidora le pide al cargador que no pase de 2 kW." |
| 5:15 | subes el DHT22 a 62 °C | "Demasiado calor: entra en falla, suena la sirena y el relé se abre." |
| 5:45 | reset y luego **E-STOP** | "La parada de emergencia abre el relé al instante, desde la interrupción." |
| 6:15 | `python -m backend.cli comandos` | "Cada comando queda registrado con su origen, su estado y cuánto tardó." |
| 6:45 | ThingSpeak y TalkBack | "Los mismos datos en la nube, y una orden que viaja de vuelta al cargador." |
| 7:30 | `pytest -q` | "Ochenta y siete pruebas de la lógica, de MQTT, de SQLite, del RFID, de OCPP, del login, de la seguridad de los comandos y del cobro sin internet." |
| 8:00 | el código | "La lógica no toca hardware, el cliente MQTT es nuestro, hay cola offline y el SQL va parametrizado." |
| 8:30 | el cierre | "Lo que falta y lo que haríamos después." |

Algunos comandos que vienen bien durante la demo:

```powershell
.venv\Scripts\python -m backend.cli lecturas --n 10
.venv\Scripts\python -m backend.cli eventos --nivel critical
.venv\Scripts\python -m backend.cli sesiones
.venv\Scripts\python -m backend.cli estadisticas --horas 24
.venv\Scripts\python -m backend.cli enviar "set_mode:eco"
.venv\Scripts\python -m backend.cli enviar "demand_response:2.0"
sqlite3 data/evcharge.db < sql/consultas.sql
```

Para lucir TalkBack, escribe `set_limit:7.5` en la cola y muestra cómo el
comando aparece en el panel con origen `thingspeak`.

## Lo que suele preguntar el jurado

| Pregunta | Una respuesta corta |
|---|---|
| ¿Por qué una Pico W y no un ESP32? | Es la placa del curso, y tiene WiFi, ADC, PWM e I²C de sobra, además de MicroPython con `asyncio`. |
| ¿Para qué un backend en medio? | SQLite no cabe en la Pico. El backend además valida y registra comandos, reintenta y separa la nube del resto. |
| ¿Cómo saben que un comando llegó? | Va con QoS 1 y el nodo responde con un ACK que trae el mismo `id`. Sin respuesta en 8 s, queda `TIMEOUT`. |
| ¿Qué pasa si se cae el WiFi? | Reintenta con esperas crecientes, el *Last Will* avisa que quedó `offline`, guarda en una cola local y reenvía al volver. |
| ¿Cómo evitan lecturas duplicadas? | Hay una restricción única sobre dispositivo, secuencia y hora, y se inserta con `INSERT OR IGNORE`. |
| ¿Por qué la hora va como entero? | Los números decimales de la Pico son de 32 bits y pierden precisión con milisegundos; por eso `ts_ms` es entero. |
| ¿Cómo calculan la potencia? | Límite de red más solar menos consumo, con modo eco, reducción por calor y un mínimo de 1,4 kW. |
| ¿Y si el auto se va? | La sesión se cierra sola y el cargador vuelve a `AVAILABLE`. |
| ¿Es seguro el broker público? | Va cifrado con TLS en el 8883 y los comandos van firmados, así que nadie puede mover el cargador. Pero cualquiera puede leer los tópicos, así que para producción haría falta un broker privado (ver [`seguridad.md`](seguridad.md)). |
| ¿Por qué SSE y no WebSocket? | Los datos van en un solo sentido, el navegador reconecta solo y no hace falta otra librería. |
| ¿Para qué está el lector RFID? | Para identificar al usuario y cobrar de un saldo prepago simulado. Ya funciona: la Blue Card inicia la sesión y la Red Card se rechaza (ver [`ocpp_rfid.md`](ocpp_rfid.md)). |
| ¿Y OCPP? | El backend hace de puente: la Pico sigue en MQTT y el backend habla OCPP 1.6J con la CSMS. Para la demo hay una CSMS mínima en el mismo backend (ver [`ocpp_rfid.md`](ocpp_rfid.md)). |
| ¿Y si alguien manda un `stop` al broker? | La Pico no lo ejecuta: cada comando va firmado con HMAC-SHA256 y vence a los 5 minutos. Todo el MQTT va por TLS con el certificado validado. |
| ¿Y si se cae internet? | La Pico sigue cargando y cobrando sola: tiene una copia firmada de los saldos, corta cuando se acaba y guarda hasta 200 mensajes para mandarlos al volver. El panel deja de verla hasta que vuelve, y entonces el backend registra los cobros sin repetir ninguno (ver [`arquitectura.md`](arquitectura.md#cómo-se-cobra-sin-internet)). |
| ¿Qué falta? | Un broker privado, CI y un pago real (hoy es simulado). |
| ¿Cómo lo probaron sin hardware? | Con 94 pruebas que corren en la computadora y con la simulación completa en Wokwi. |

Un consejo general: si te preguntan por algo que no está terminado, dilo
tal cual. Es mucho mejor reconocerlo y explicar cómo se haría que defender
algo que no coincide con lo que se ve en pantalla.

## Las evidencias

Conviene tener una captura o una ventana lista de cada una:

| Evidencia | Dónde | Qué tiene que verse |
|---|---|---|
| El panel funcionando | `127.0.0.1:8000` | los indicadores, la gráfica y los eventos |
| El monitor serie | Wokwi | WiFi, LCD y telemetría |
| El circuito | Wokwi | las dos breadboards, el relé y el RFID |
| La CLI | la terminal | históricos, eventos y comandos |
| ThingSpeak | thingspeak.com | los 8 campos con sus gráficas |
| TalkBack | thingspeak.com | un comando en la cola |
| SQLite | la terminal | filas en `lecturas`, `eventos` y `comandos` |
| GitHub | github.com | el README y la estructura del repositorio |
| Las pruebas | la terminal | `94 passed` |

Una advertencia: las capturas `wokwi_01` a `wokwi_10`, el ZIP de Wokwi y el
informe todavía muestran el montaje anterior. El circuito de hoy está en
[`capturas/wokwi_00_circuito_actual.png`](capturas/wokwi_00_circuito_actual.png),
y el resto se vuelve a generar cuando el firmware quede cerrado (los pasos
están en [`checklist.md`](checklist.md)).

## Lo que se entrega

Como mínimo: el repositorio en GitHub, el ZIP de Wokwi, el informe, las
capturas propias, el canal de ThingSpeak y la sustentación. La lista completa
está en [`checklist.md`](checklist.md), y cómo cumple el proyecto cada punto
del enunciado, en
[`cumplimiento_requisitos.md`](cumplimiento_requisitos.md).
