# Seguridad

Lo primero es ser honestos: esto es un **prototipo académico**. No es un
cargador certificado ni un servicio que cobre dinero de verdad. Aun así, hay
cosas que sí se pueden proteger en esta entrega y otras que serían un
proyecto en sí mismas. Este documento separa unas de otras y explica cada
decisión.

## Cómo estamos hoy

| Tema | Cómo está | Qué decidimos |
|---|---|---|
| El panel web | protegido, si quieres | pide usuario y clave cuando defines `PANEL_PASSWORD` |
| El broker MQTT | público, pero cifrado | `broker.hivemq.com:8883`, con TLS de punta a punta |
| MQTT cifrado en el backend | listo | `MQTT_TLS=1` y `MQTT_PORT=8883`; valida el certificado con las CA del sistema |
| MQTT cifrado en la Pico | listo | TLS con el certificado y el nombre del broker validados (ver abajo) |
| El broker local (modo híbrido) | cifrado, solo en la computadora | TLS con una CA propia; escucha solo en `127.0.0.1` |
| Comandos remotos | firmados | HMAC-SHA256 con `CMD_KEY`, con vencimiento y sin repeticiones |
| Watchdog | armado | si el bucle de control se cuelga, la Pico se reinicia sola a los 8 s |
| Reloj | se resincroniza | NTP cada 30 minutos, porque el TLS y el vencimiento de comandos dependen de la hora |
| Las claves de ThingSpeak | hay que cuidarlas | si alguna apareció en un commit o una captura, se regenera |
| RFID y pago | funcionando, simulado | saldo prepago en SQLite y una copia firmada en la Pico para cobrar sin internet; nada de dinero ni tarjetas reales |
| Actualización remota firmada (OTA) | fuera de esta entrega | es un proyecto aparte |

## Ponerle clave al panel

Basta con agregar dos líneas al `.env`:

```dotenv
PANEL_USER=admin
PANEL_PASSWORD=una-clave-larga-y-unica
```

Al reiniciar el backend, el panel abre primero una **página de login**.
Al entrar, el servidor deja una cookie firmada que dura 8 horas, y el botón
**Salir** la borra. Todo lo demás (la página, la API, los archivos estáticos
y el flujo en vivo) exige esa cookie.

Antes usábamos la ventana de usuario y clave del propio navegador (Basic
Auth), pero algunos navegadores no la muestran y no había forma de cerrar la
sesión. La cookie es `httponly` (el JavaScript de la página no puede leerla)
y `samesite=Strict` (otra página no puede usarla para mandar comandos). Su
firma usa `PANEL_SECRET`; si lo dejas vacío, el backend inventa uno al
arrancar y, al reiniciarlo, hay que volver a entrar. Una clave equivocada
tarda medio segundo en responder, para frenar a quien pruebe claves.

Si no defines `PANEL_PASSWORD`, el panel queda abierto y el backend te lo
advierte en la consola. Eso solo es aceptable porque escucha en `127.0.0.1`,
es decir, solo desde tu propia computadora.

Para `curl` y los scripts se sigue aceptando usuario y clave en la cabecera.
Sin credenciales la API responde 401, y con ellas responde 200:

```powershell
curl.exe -i http://127.0.0.1:8765/api/estado
curl.exe -u admin:una-clave-larga-y-unica http://127.0.0.1:8765/api/estado
```

Un consejo: no cambies `WEB_HOST` a `0.0.0.0` para abrir el panel a la red
sin poner antes un proxy con HTTPS y autenticación delante.

## OCPP

El gateway OCPP habla con la CSMS por WebSocket. Con la CSMS de demo todo
queda dentro de tu computadora (`ws://127.0.0.1`). Para una CSMS real hay
dos protecciones, las del perfil de seguridad 1 y 2 de OCPP 1.6:

- `OCPP_PASSWORD`: el cargador se presenta con usuario (su id) y clave;
- `OCPP_TLS=1`: obliga a usar `wss://`, es decir, conexión cifrada. Si la
  CSMS usa un certificado propio, se indica en `OCPP_CA_CERT`.

La ruta `/ocpp/` de la CSMS de demo no usa la clave del panel sino la del
cargador, porque quien se conecta ahí es el cargador, no una persona.

## El broker: público, pero cifrado

Seguimos usando el **broker público de HiveMQ**, porque no pide cuenta y
funciona desde Wokwi. Pero ahora todo el tráfico va por **TLS en el puerto
8883**, tanto el de la Pico como el del backend:

```dotenv
MQTT_HOST=broker.hivemq.com
MQTT_PORT=8883
MQTT_TLS=1
```

Cifrar no alcanza por sí solo: también hay que comprobar que del otro lado
está el broker de verdad y no alguien haciéndose pasar por él. Por eso:

- **El backend** usa `tls_set()` de paho, que valida el certificado con las
  autoridades (CA) del sistema y revisa que el nombre sea el del broker. Si
  el broker usara una CA propia, se indica en `MQTT_CA_CERT`.
- **La Pico** no tiene un almacén de CA, así que lleva una sola: la raíz que
  firma el certificado de `broker.hivemq.com`, que es *Amazon Root CA 1*
  (huella SHA-256 `8ecde688…98196e`, vence en 2038). Está en `MQTT_CA`, en
  `firmware/config.py`. La conexión usa `CERT_REQUIRED` y el nombre del host,
  así que un certificado de otro sitio, aunque sea válido, se rechaza.
- **La hora importa.** Un certificado tiene fecha de inicio y de fin, y la
  Pico arranca creyendo que estamos en 2021. Por eso sincroniza el reloj
  antes de conectarse y lo vuelve a sincronizar cada 30 minutos.

Si se cambia de broker, hay que cambiar también `MQTT_CA` por la raíz que
firme el certificado del nuevo broker.

Para comprobarlo desde la computadora hay un script que hace el mismo saludo
que la Pico y muestra la versión de TLS, el cifrado, quién firmó el
certificado y cuándo vence:

```powershell
.venv\Scripts\python scripts\ver_tls.py
```

Si el certificado no fuera válido para ese nombre, el script responde
`RECHAZADO`, igual que haría la Pico.

Lo que el TLS **no** resuelve es que el broker sea público: cualquiera puede
conectarse a HiveMQ, suscribirse a nuestros tópicos o publicar en ellos.
Para eso están las dos secciones siguientes.

## El broker local: TLS con una CA propia

En el modo híbrido (ver [`arquitectura.md`](arquitectura.md)) la Pico se
conecta primero a un broker que trae el propio backend, en el puerto 8884.
Ese tramo también va **cifrado y con el certificado validado**, igual que
con HiveMQ. La diferencia es quién firma el certificado.

HiveMQ tiene un certificado firmado por Amazon, una autoridad pública en la
que todos confían. Para un broker en tu computadora no hay autoridad
pública que firme, así que creamos **una autoridad propia** (una CA) solo
para este proyecto:

1. `backend/certificados.py` crea la CA (`data/certs/ca.key` y `ca.crt`) y
   con ella firma el certificado del broker (`broker.key` y `broker.crt`).
   Usa el `openssl` que viene con Git para Windows. Lo hace solo, la
   primera vez que arranca el backend.
2. El certificado del broker vale para tres nombres: `localhost`,
   `127.0.0.1` y `host.wokwi.internal`, que es el nombre con el que la Pico
   de Wokwi llega a tu computadora.
3. La parte **pública** de la CA se copia en `firmware/secretos.py`, como
   `MQTT_CA_LOCAL`. La Pico la usa exactamente como usa la de Amazon:
   `CERT_REQUIRED` y el nombre del host. Un broker con un certificado de otra
   CA no pasa el saludo TLS (hay una prueba que lo comprueba).
4. Las claves **privadas** (`ca.key` y `broker.key`) se quedan en
   `data/certs/`, que está en el `.gitignore`. No se suben ni se copian a
   la Pico.

Los certificados valen **desde 2020 hasta 2045**. Lo de 2020 es a
propósito: la Pico arranca creyendo que es 2021, y así puede validar el
certificado del broker local aunque todavía no haya podido poner la hora
(por ejemplo, sin internet). Con HiveMQ eso no se puede elegir, por eso
allí la hora sí tiene que estar bien antes de conectar.

El broker local no pide usuario ni clave, porque solo escucha en
`127.0.0.1`: desde otra computadora no se llega. Si hiciera falta, el
`.env` acepta `LOCAL_BROKER_USER` y `LOCAL_BROKER_PASSWORD`. Los comandos y
la lista de saldos siguen firmados con `CMD_KEY`, vengan por el broker que
vengan.

Para ver el TLS del broker local se usa el mismo script de antes, pero
pasándole la CA propia (con el backend corriendo):

```powershell
.venv\Scripts\python scripts\ver_tls.py localhost 8884 data\certs\ca.crt
```

Sin ese tercer argumento responde `RECHAZADO`, y está bien que lo haga:
tu computadora no conoce nuestra CA. En el monitor serie de la Pico también
se ve: `MQTT conectado con TLS (certificado verificado) a
host.wokwi.internal:8884`.

Si quieres empezar de cero (por ejemplo, porque se filtró `ca.key`), borra
la carpeta `data/certs/`, vuelve a arrancar el backend y sube de nuevo el
firmware con el `secretos.py` actualizado.

## Comandos firmados

El riesgo más serio de un broker público es que alguien le mande un `stop`
o un `estop` al cargador. Ahora cada comando viaja firmado:

```json
{"v": 2,
 "body": "{\"id\":\"0ddf8b42199a\",\"dev\":\"ev01\",\"cmd\":\"ping\",\"args\":{},\"source\":\"panel\",\"ts_ms\":1796161429000}",
 "sig": "9f2c…"}
```

`sig` es la firma HMAC-SHA256 del texto de `body` con una clave que solo
conocen el backend y la Pico (`CMD_KEY`). Antes de obedecer, la Pico revisa
cuatro cosas:

1. **La firma.** Si alguien cambia una sola letra o no tiene la clave, no
   coincide.
2. **El destino** (`dev`). Un comando firmado para otro cargador no sirve.
3. **La hora** (`ts_ms`). Si tiene más de 5 minutos, o viene del futuro, se
   rechaza. Así no sirve grabar un comando y repetirlo más tarde.
4. **El id.** La Pico recuerda los últimos 32 comandos que ejecutó y no
   repite ninguno, aunque el broker lo entregue dos veces.

Si algo falla, la Pico no ejecuta nada, avisa con el evento `cmd_rechazado`
(que se ve en el panel) y contesta con un ACK de rechazo para que el panel
no se quede esperando.

La clave va en dos lugares:

- en el `.env` del backend, como `CMD_KEY`;
- en `firmware/secretos.py`, que **no se sube a GitHub**. Se crea copiando
  `firmware/secretos.example.py`.

Para generar una:

```powershell
.venv\Scripts\python -c "import secrets; print(secrets.token_hex(32))"
```

Si la Pico no tiene clave, rechaza todos los comandos remotos, y si el
backend no la tiene, no manda ninguno. Preferimos un cargador que no
obedece a uno que obedece a cualquiera.

Lo probamos en vivo: un `ping` firmado desde el panel respondió OK, y dos
`estop` publicados a mano en el broker (uno sin firma y otro con una firma
inventada) fueron rechazados sin que el cargador se detuviera.

## La lista de saldos, también firmada

Para cobrar sin internet, la Pico guarda una copia de las manillas y sus
saldos (la explicación completa está en
[`arquitectura.md`](arquitectura.md#cómo-se-cobra-sin-internet)). Esa
lista llega por el tópico `idtags` del broker público, así que tiene las
mismas protecciones que un comando:

- va **firmada** con `CMD_KEY`. Quien no tenga la clave no puede subirse el
  saldo publicando una lista inventada;
- trae su **hora**, y la Pico solo acepta una lista más nueva que la que ya
  tiene. Una lista vieja reenviada (con el saldo de antes) se descarta con
  el evento `lista_rechazada`;
- trae el **destino** (`dev`): una lista de otro cargador no sirve.

El broker la guarda **retenida**, así que cualquiera puede leer los nombres
y saldos de las manillas de demo. Para datos reales, eso es otra razón para
usar un broker privado.

Cada cobro lleva un número de pago al azar. El backend lo guarda y no cobra
dos veces el mismo, aunque el `session_end` le llegue repetido. Y el
backend se conecta al broker con una sesión persistente (un `client_id`
fijo y `clean_session=False`): si el backend se cae un rato, el broker le
guarda los eventos y no se pierde ningún cobro.

Esto protege lo que **entra** a la Pico. Lo que **sale** (telemetría y
eventos) todavía no va firmado: alguien podría publicar lecturas falsas en
el tópico. El panel las mostraría, pero no podrían mover el cargador.

## El watchdog

El RP2040 tiene un *watchdog* de hardware: una cuenta regresiva que, si
llega a cero, reinicia el chip. La Pico la renueva cada segundo, pero solo
si el bucle de control dio una vuelta en los últimos 5 segundos. Si el
control se cuelga (un sensor que no responde, un error que traba la FSM), a
los 8 segundos la placa se reinicia sola, con el relé abierto. Al volver,
el evento `boot` trae `reset_cause`, así que el reinicio se ve en el panel.

El watchdog se arma después del WiFi y del primer NTP, que bloquean más de
8 segundos. Las sincronizaciones posteriores le avisan antes de cada intento
para que una red lenta no reinicie la placa. Y si una persona detiene el
programa con Ctrl-C, `main.py` lo apaga, para que `mpremote` pueda copiar
archivos sin que la placa se reinicie a mitad de camino.

## Lo que queda fuera, y por qué

Hay temas que suenan a "un extra" pero en realidad son proyectos enteros:

- **OCPP 2.0.1.** Implementamos un OCPP 1.6J mínimo en el backend (ver
  [`ocpp_rfid.md`](ocpp_rfid.md)); la versión 2.0.1 es otro protocolo.
- **Un broker privado.** El público de HiveMQ va cifrado, pero cualquiera
  puede leer los tópicos. Un Mosquitto o un HiveMQ Cloud con usuario y clave
  lo cerraría; el backend y la Pico ya aceptan `MQTT_USER` y `MQTT_PASSWORD`.
- **Pago real.** El lector RFID ya funciona, pero cobra de un saldo prepago
  **simulado**. Cobrar dinero de verdad implica un proveedor de pagos
  y cumplir PCI-DSS, y eso está fuera de un prototipo.
- **Actualización remota firmada (OTA).** Necesita un cargador de arranque,
  firmas, verificación y manejo de claves; en MicroPython no es algo que se
  instale con un comando.
- **Certificación eléctrica.** Un cargador real exige protección diferencial,
  contactor, aislamiento, la señal de control piloto y ensayos de seguridad.
  Aquí todo es simulación.

Si el jurado pregunta, una respuesta corta que resume todo esto:

> "El prototipo demuestra control, monitoreo y gestión de energía. Del lado
> de la seguridad, todo el MQTT va cifrado con el certificado validado, los
> comandos van firmados y vencen, el panel tiene login y la Pico tiene
> watchdog. El broker privado, el pago real y la actualización remota
> firmada quedan como trabajo futuro."

## Antes de entregar

Vale la pena repasar esto una última vez:

- que `PANEL_PASSWORD` esté definido y no sea `admin`;
- que `WEB_HOST` siga en `127.0.0.1`;
- que `MQTT_TLS=1` y `MQTT_PORT=8883` estén en el `.env`;
- que `CMD_KEY` sea la misma en el `.env` y en `firmware/secretos.py`, y que
  `secretos.py` no esté en Git;
- que las claves de ThingSpeak estén regeneradas si estuvieron expuestas, y
  que no aparezcan en capturas ni commits;
- que el `.env` y `data/*.db` no estén en Git;
- y no mostrar la Write Key durante la sustentación.
