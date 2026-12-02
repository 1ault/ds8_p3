# El viaje de los datos

La mejor forma de entender un sistema IoT es seguir un dato. Aquí acompañamos
dos viajes: el de una lectura que sale del sensor y termina en el panel, y el
de una orden que sale del panel y termina moviendo un actuador. Al final
vemos qué pasa con la nube y qué garantías da el sistema.

![Flujo de datos](img/flujo_datos.png)

## De ida: del sensor al panel

Todo empieza cada segundo, cuando el temporizador de la Pico despierta al
ciclo de control. Ese ciclo **lee los sensores**: la fotorresistencia y el
potenciómetro en cada vuelta, el sensor ultrasónico midiendo el eco, y el
DHT22 cada 2 segundos (es lento, así que se guarda su último valor entre
lecturas). Todo eso está en `firmware/sensors.py`.

Con las lecturas en la mano, `firmware/microgrid.py` **hace las cuentas**:
cuánto genera el sol, cuánto consume el edificio, cuánto queda para el auto y
en qué estado debe estar el cargador. Luego el firmware **aplica la
decisión** sobre los actuadores: cierra o abre el relé, mueve el servo,
cambia el color del LED, hace sonar el buzzer si hace falta y actualiza el
LCD.

Cada 5 segundos, el nodo **empaqueta** la telemetría (potencias,
temperatura, estado, energía, número de secuencia y hora) y la publica en
`ds8/evcharge/ev01/telemetry` con QoS 0. El mensaje llega al broker, y como
el backend está suscrito a `ds8/evcharge/+/#`, lo recibe enseguida.

¿Qué broker? Normalmente el **local**, el que trae el propio backend en tu
computadora (puerto 8884). Si el backend está apagado, la Pico usa
**HiveMQ**. El backend escucha los dos a la vez, y lo que llega por el local
lo copia a HiveMQ con el mismo tópico, para que la nube también lo vea. Esa
copia le vuelve al backend por su suscripción a HiveMQ, y él la reconoce y
la descarta. Es el modo híbrido, explicado en
[`arquitectura.md`](arquitectura.md#modo-híbrido-local-y-nube-a-la-vez).

En el backend, `paho-mqtt` recibe el mensaje en su propio hilo y
`mqtt_bridge.py` lo pasa con cuidado al bucle de `asyncio`. Ahí
`storage.py` lo **guarda en SQLite** con un `INSERT OR IGNORE`: si el mismo
mensaje llegara dos veces, la segunda se ignora. Por último, el backend
**avisa al panel** por SSE, y el navegador actualiza los indicadores, la
gráfica y la tabla de eventos sin recargar la página.

### La hora y el orden

Como la Pico no tiene reloj con batería, al arrancar pregunta la hora por
NTP o, si no puede, la toma de la cabecera `Date` de una petición HTTP. Cada
mensaje sale con la hora en milisegundos (`ts_ms`, un entero), la misma hora
en texto (`iso`), un contador que nunca retrocede (`seq`) y una marca que dice
si el reloj estaba sincronizado (`synced`).

El backend guarda dos horas por cada lectura: la que trae el nodo
(`ts_nodo`) y la de cuando llegó al servidor (`ts_recepcion`). Para no
duplicar nada usa la combinación de dispositivo, secuencia y hora del nodo.

### Cuando se cae la conexión

Si en el momento de publicar no hay conexión con el broker, o la
publicación falla, el mensaje no se pierde: va a parar a
`pendientes.jsonl`, una cola en la flash de la Pico.

```
nodo publica ──► ¿MQTT conectado? ──no──► pendientes.jsonl
                         │ sí
                         ▼
                 PUBLISH QoS 0/1 ──falla──► pendientes.jsonl
                         │ ok
                         ▼
                    backend/SQLite
```

Mientras el nodo está desconectado, el broker publica por él su *Last Will*:
el estado pasa a `offline` y el panel lo muestra. El nodo reintenta el Wi-Fi
y el MQTT esperando cada vez más (de 2 hasta 60 segundos). Cuando vuelve,
publica `online`, se suscribe otra vez a los comandos y vacía la cola en
orden. Si algún mensaje de la cola ya había llegado antes, el backend lo
descarta gracias a la clave única.

Durante el corte, la Pico **sigue cobrando** las manillas con su propia copia
de los saldos. Esa copia viaja en sentido contrario, del backend al nodo:

```
panel recarga / sesión cobrada ──► SQLite (idtags)
        ▼
  backend firma la lista ──► ds8/evcharge/ev01/idtags (QoS 1, retenida)
        ▼
  la Pico revisa firma y hora ──► /data/billetera.json
        ▼
  pasa una manilla ──► autoriza y cobra sin preguntar
        ▼
  session_end con "pago" ──► backend cobra ──► lista nueva con "cobrados"
```

Como la lista queda retenida en el broker, la Pico la recibe apenas se
conecta, aunque se haya publicado mientras estaba apagada. El detalle está
en [`arquitectura.md`](arquitectura.md#cómo-se-cobra-sin-internet).

## De vuelta: del panel al actuador

Ahora el camino contrario. El operador pulsa **Iniciar carga** en el panel, y
el navegador manda un `POST /api/comando` con el comando y sus argumentos.

Lo primero que hace el backend (`backend/commands.py`) es **revisar** que el
comando esté en la lista de permitidos y que sus argumentos tengan sentido.
Si pasa, lo **anota** en la tabla `comandos` con estado `ENVIADO` antes de
mandarlo; así queda constancia aunque algo falle después. Luego lo **firma**
con `CMD_KEY` (HMAC-SHA256), le pone el nodo destino y la hora, y lo publica
en `ds8/evcharge/ev01/cmd` con QoS 1. Lo publica en **los dos brokers**, el
local y HiveMQ, así le llega a la Pico esté conectada donde esté. La Pico
está en uno solo a la vez, y si por algún motivo le llegara dos veces, el
`id` repetido hace que no lo ejecute de nuevo.

El nodo lo recibe y confirma la entrega al broker. Antes de obedecer,
**revisa** la firma, que sea para él, que no tenga más de 5 minutos y que no
lo haya ejecutado ya. Si algo falla, no lo ejecuta: publica el evento
`cmd_rechazado` y contesta con `ok: false`. Si todo está bien, lo
**ejecuta**: el
comando pasa por la lógica de la microrred y termina en los actuadores. En
cuanto termina, el nodo **responde** en `ds8/evcharge/ev01/ack` con el mismo
`id`, si salió bien (`ok`) y el resultado.

Cuando la respuesta llega, el backend **cierra el comando** como `OK` o
`RECHAZADO` y guarda cuánto tardó. El panel recibe el aviso por SSE y
refresca la tabla de comandos.

Cada comando lleva un `id` de 12 caracteres hexadecimales que inventa el
backend. El nodo lo devuelve tal cual, y así el backend sabe a qué orden
corresponde cada respuesta. Si en **8 segundos** no llega nada, el comando
queda como `TIMEOUT` y el operador lo ve en la tabla.

### Qué comandos hay

| Comando | Qué recibe | Qué hace |
|---|---|---|
| `start`, `stop`, `reset`, `estop`, `ping` | nada | empezar o terminar la sesión, salir de una falla, parar de emergencia o comprobar que el nodo responde |
| `set_mode` | `mode=eco`, `normal` o `fast` | cambia la forma de calcular la potencia |
| `set_limit` | `kw` entre 1 y 50 | cambia el límite de la red |
| `demand_response` | `limit_kw` entre 0 y 50, o `null` | pone (o quita) un tope temporal pedido por la distribuidora |
| `history` | `n` entre 1 y 20 | pide al nodo sus últimas lecturas y eventos |
| `mute` | `on=true` o `false` | silencia el buzzer |

## La nube: ThingSpeak

Cada lectura que llega al backend puede subir también a ThingSpeak. Si no hay
claves configuradas, el sistema trabaja en modo local y el panel muestra la
nube como inactiva. Si las hay, el backend sube los 8 campos como mucho cada
20 segundos (el plan gratuito no permite más). Cuando el envío sale bien,
ThingSpeak devuelve un número de entrada; cuando falla, se cuenta el error y
se anota el motivo.

```
lectura ──► ¿claves? ──no──► modo local (nube inactiva)
               │ sí
               ▼
       ¿pasaron 20 s? ──no──► se omite
               │ sí
               ▼
   POST /update.json (8 campos) ──► entry_id ──► enviados++
               │ error
               ▼
         errores++ y se registra el motivo
```

En el otro sentido, cada 10 segundos el backend le pregunta a TalkBack si hay
una orden esperando. Si la hay (por ejemplo `set_mode:eco`), la convierte en
un comando normal con origen `thingspeak` y sigue exactamente el mismo camino
que una orden del panel: validación, MQTT, nodo, respuesta y SQLite.

```
POST TalkBack /commands/execute.json
        │ command_string
        ▼
  parsear_texto("set_mode:eco")
        ▼
  CommandService.enviar(..., origen="thingspeak")
        ▼
  MQTT cmd → nodo → ACK → SQLite
```

Si ThingSpeak no responde, no pasa nada grave: el backend sigue funcionando,
el panel muestra el estado de la nube con sus errores, y el bucle de MQTT
nunca se queda esperando a la nube.

## Lo que el sistema garantiza

| Lo que garantiza | Cómo lo consigue |
|---|---|
| No guardar dos veces la misma lectura | clave única por dispositivo, secuencia y hora, con `INSERT OR IGNORE` |
| No perder telemetría si se cae MQTT | la cola `pendientes.jsonl` y el reenvío al reconectar |
| Cobrar sin internet y no cobrar dos veces | la copia firmada de los saldos en la Pico y el número de pago (`pago_id`) en SQLite |
| Saber si un comando se ejecutó de verdad | la respuesta con el mismo `id` y el límite de 8 segundos |
| Un histórico en el que se pueda confiar | la hora del nodo y la del servidor, guardadas por separado |
| Un panel en vivo sin recargar | SSE con colas de hasta 200 mensajes por cliente |
| Hora correcta sin un reloj especial | NTP o HTTP, y milisegundos guardados como enteros |
