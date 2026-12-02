# La nube: ThingSpeak

El enunciado pide una plataforma en la nube que haga dos cosas: mostrar los
datos en un dashboard en tiempo real y mandar comandos de vuelta al
dispositivo. Elegimos **ThingSpeak** porque es la que recomienda el curso,
tiene un plan gratuito suficiente y resuelve las dos cosas con un mismo
servicio:

- un **canal** de 8 campos, con sus gráficas, hace de dashboard;
- y la aplicación **TalkBack** funciona como una cola de órdenes que el
  backend revisa y le pasa al nodo por MQTT.

Algo que conviene saber desde el principio: la nube es un complemento. Si no
configuras ninguna clave, el sistema funciona exactamente igual en local, con
su panel y su base de datos. La nube se enciende sola en cuanto pones las
claves en el `.env`.

## Crear el canal

Entra a <https://thingspeak.com>, crea una cuenta gratuita y ve a
**Channels → New Channel**. El canal necesita estos 8 campos:

| Campo | Nombre | Unidad | De dónde sale |
|---|---|---|---|
| field1 | Solar | kW | `pv_kw` |
| field2 | Edificio | kW | `load_kw` |
| field3 | EV | kW | `charge_kw` |
| field4 | Red | kW | `grid_kw` |
| field5 | Temperatura | °C | `temp_c` |
| field6 | Energía sesión | kWh | `session_kwh` |
| field7 | Estado | código | `state_code` (0 a 4) |
| field8 | Límite red | kW | `grid_limit_kw` |

Cuando lo guardes, copia el **Channel ID** y la **Write API Key** (la de
lectura también, si la quieres) y ponlos en tu `.env`:

```ini
THINGSPEAK_CHANNEL=1234567
THINGSPEAK_WRITE_KEY=XXXXXXXXXXXXXXXX
THINGSPEAK_READ_KEY=YYYYYYYYYYYYYYYY
THINGSPEAK_INTERVAL_S=20
```

Al arrancar, el backend escribe `ThingSpeak ACTIVA` en la consola y empieza a
subir una lectura cada 20 segundos. El plan gratuito permite una cada 15; le
dejamos un margen para no chocar con el límite.

## Mandar órdenes con TalkBack

Dentro del canal, ve a **Apps → TalkBack → Add a TalkBack app**. Copia el
**TalkBack ID** y su **API Key** y agrégalos al `.env`:

```ini
THINGSPEAK_TALKBACK_ID=9876
THINGSPEAK_TALKBACK_KEY=ZZZZZZZZZZZZZZZZ
TALKBACK_INTERVAL_S=10
```

A partir de ahí, cualquier texto que escribas en la cola de TalkBack se
convierte en un comando para el cargador. El formato es el mismo de la CLI:
el nombre del comando y, si tiene argumento, dos puntos y el valor.

| Lo que escribes en TalkBack | Lo que pasa en el cargador |
|---|---|
| `start` | empieza la sesión |
| `stop` | termina la sesión |
| `estop` | parada de emergencia |
| `reset` | sale de una falla |
| `set_mode:eco` | pasa a cargar solo con el excedente solar |
| `set_limit:7.5` | cambia el límite de la red a 7,5 kW |
| `demand_response:3.0` | la distribuidora pide un tope de 3 kW |
| `demand_response:off` | se quita ese tope |
| `history:5` | el nodo manda sus últimas 5 lecturas |
| `mute:on` | silencia el buzzer |

El backend revisa TalkBack cada 10 segundos. Cuando encuentra una orden, la
trata exactamente igual que una del panel: la valida, la anota en la base de
datos, la publica por MQTT y espera la confirmación del nodo. La única
diferencia es que en la tabla de comandos aparece con origen `thingspeak`.

## Cuando algo falla

La nube nunca debería tumbar el resto del sistema, y para eso todas las
llamadas están protegidas. Esto es lo que pasa en cada caso:

| Situación | Qué hace el sistema |
|---|---|
| No hay claves | la nube queda inactiva y todo sigue en local |
| ThingSpeak responde `0` (rechazó el dato) | se cuenta como error y se guarda el motivo |
| La red tarda demasiado | se corta la espera sin bloquear el MQTT |
| Se agotó la cuota | se saltan envíos hasta el siguiente intervalo |
| TalkBack no tiene órdenes | no pasa nada |

En el panel, el bloque de la nube muestra cuántos envíos salieron bien,
cuántos fallaron y cuál fue el último error. Es lo mismo que devuelve
`/api/estado`.

## Cómo comprobar que funciona

Arranca el backend y abre <http://127.0.0.1:8765>. En el panel, la etiqueta
de **ThingSpeak** debería decir `activa`, y el contador de envíos debería ir
subiendo. Si abres el canal en ThingSpeak, verás los 8 campos actualizarse
cada 20 segundos.

Para probar el otro sentido, escribe `set_mode:eco` en TalkBack. En menos de
10 segundos el comando debería aparecer en la tabla de comandos del panel,
con origen `thingspeak`, y el nodo debería cambiar de modo. Si quieres verlo
en la base de datos:

```sql
SELECT * FROM comandos ORDER BY ts_envio DESC;
```

## Cuidar las claves

Las claves de ThingSpeak son como contraseñas: quien tenga la Write Key puede
escribir en tu canal y, con la de TalkBack, mandarle órdenes a tu cargador.
Por eso:

- el `.env` con las claves **nunca se sube a GitHub** (está en el
  `.gitignore`); lo que se versiona es la plantilla
  [`.env.example`](../.env.example);
- si alguna vez una clave terminó en un commit público, lo correcto es
  **regenerarla** en ThingSpeak (Write, Read y TalkBack) y actualizar el
  `.env`;
- tampoco conviene publicar capturas donde se vea la Write Key;
- y para algo más serio que una demo, el canal debería ser privado y TalkBack
  debería estar limitado a quien corresponda.
