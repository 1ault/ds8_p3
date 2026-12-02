# Ponerlo en marcha

Esta guía te lleva desde cero hasta ver el cargador funcionando: el backend
con su base de datos y su panel, el nodo corriendo en Wokwi y, si quieres, la
nube de ThingSpeak. Las tres partes son independientes, así que puedes
probarlas por separado.

## Lo que necesitas

Python 3.11 o más nuevo y Git. Para el simulador, un navegador (Chrome o
Firefox van bien) si usas Wokwi en la web, o VS Code con la extensión
**Wokwi Simulator** si prefieres trabajar desde el editor. La cuenta de
ThingSpeak es opcional: sin ella todo funciona en local.

## El backend, la base de datos y el panel

El backend es el corazón del lado del servidor: recibe lo que manda el nodo,
lo guarda en SQLite y te muestra un panel en vivo. Para levantarlo, crea un
entorno virtual, instala las dependencias y prepara tu `.env` a partir de la
plantilla:

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env
copy firmware\secretos.example.py firmware\secretos.py
.venv\Scripts\python -m backend.main
```

En el `.env` puedes poner las claves de ThingSpeak o dejarlas vacías; sin
ellas la nube simplemente queda apagada.

Lo que sí necesitas es una clave para firmar los comandos. Genera una:

```powershell
.venv\Scripts\python -c "import secrets; print(secrets.token_hex(32))"
```

y pégala en dos lugares: como `CMD_KEY=` en el `.env` y como
`CMD_KEY = "..."` en `firmware/secretos.py`. Si no coinciden, la Pico
rechaza los comandos del panel con el motivo "firma invalida". El
`secretos.py` no se sube a GitHub. Por qué hace falta está en
[`seguridad.md`](seguridad.md).

El `.env.example` ya trae `MQTT_PORT=8883` y `MQTT_TLS=1`, así que el
backend se conecta al broker cifrado y validando su certificado.

El backend también levanta **su propio broker MQTT** en el puerto 8884
(el modo híbrido: la Pico se conecta ahí primero y así el panel funciona
aunque no haya internet; se explica en [`arquitectura.md`](arquitectura.md)).
No hay que instalar nada. La primera vez que arranca, verás en la terminal:

```
certificados del broker local creados en ...\data\certs
MQTT_CA_LOCAL al dia en firmware/secretos.py
broker local en 127.0.0.1:8884 (TLS)
[local] conectado a 127.0.0.1:8884
[nube] conectado a broker.hivemq.com:8883
```

Los certificados se crean con el `openssl` que viene con Git para Windows,
y la CA queda escrita en `firmware/secretos.py`. Por eso conviene copiar
`secretos.example.py` **antes** de arrancar el backend, como en los comandos
de arriba. Si quieres hacerlo a mano:

```powershell
.venv\Scripts\python -m backend.certificados
```

Si no quieres el broker local, pon `LOCAL_BROKER=0` en el `.env` y todo
vuelve a pasar solo por HiveMQ. El backend busca el `.env` primero
en la raíz del proyecto y, si no lo encuentra, en `entregables/.env`.

Con el backend corriendo, abre <http://127.0.0.1:8000> (o el puerto que
pusiste en `WEB_PORT`) y entra con `PANEL_USER` y `PANEL_PASSWORD` en la
pantalla de login. La
base de datos aparece sola en `data/evcharge.db` la primera vez, creada a
partir de `sql/schema.sql`.

Si prefieres la terminal al panel, la CLI te deja consultar el histórico y
mandar comandos:

```powershell
.venv\Scripts\python -m backend.cli lecturas --n 20
.venv\Scripts\python -m backend.cli eventos --nivel critical
.venv\Scripts\python -m backend.cli sesiones
.venv\Scripts\python -m backend.cli estadisticas --horas 24
.venv\Scripts\python -m backend.cli enviar "set_mode:eco"
```

## El nodo en Wokwi, desde el navegador

La forma más rápida es abrir directamente el proyecto
[ds8_p3](https://wokwi.com/projects/481987577531457537), que ya tiene el
circuito armado, y pulsar **Play**.

Ese proyecto es público, así que su `secretos.py` trae la clave de ejemplo
(`pon-aqui-la-clave`) y no la real. La Pico arranca, mide y publica igual,
pero rechaza los comandos firmados que manda tu backend, porque la firma no
coincide. Para probar los comandos, abre tu propia copia del proyecto y pon
ahí la misma `CMD_KEY` que tienes en el `.env`.

Si quieres armarlo tú desde cero, crea un proyecto nuevo de **MicroPython on
Raspberry Pi Pico W** en <https://wokwi.com>, sube los 19 archivos `.py` de
la carpeta `firmware/` (más tu `secretos.py`) y pega el contenido de `firmware/diagram.json` en la
pestaña del diagrama. Al darle Play, la Pico se conecta a la red
`Wokwi-GUEST`, pone su reloj en hora y empieza a publicar en
`ds8/evcharge/ev01/#`. Si el backend está corriendo, en unos segundos verás
los datos en el panel.

El paso a paso con capturas está en
[`firmware/README_WOKWI.md`](../firmware/README_WOKWI.md).

Desde el navegador, la Pico no llega a tu computadora, así que el broker
local no le sirve: lo prueba, no lo encuentra y se conecta a HiveMQ. Funciona
igual, pero necesita internet. Para el modo híbrido completo usa VS Code.

En Wokwi hay además dos proyectos de un diseño anterior que guardamos como
referencia: una
[copia con el montaje en dos breadboards grandes](https://wokwi.com/projects/481987487162024961)
y otra con
[solo ese circuito](https://wokwi.com/projects/481987387493791745). El que
vale hoy es ds8_p3.

## El nodo en Wokwi, desde VS Code

La extensión de VS Code es útil cuando quieres cambiar el firmware y
probarlo rápido. Instala **Wokwi Simulator** y pide su licencia gratuita.
Después descarga el firmware de MicroPython
`RPI_PICO_W-20260406-v1.28.0.uf2` en la carpeta `firmware/` (no está en el
repositorio porque es un binario grande). Abre esa carpeta en VS Code, inicia
el simulador con **Wokwi: Start Simulator** y ejecuta `subir_a_wokwi.bat`
para copiar los módulos a la Pico simulada. El `.bat` copia también
`secretos.py` y avisa si falta. Al terminar hace un *soft-reset*: el reset
completo cortaba el puerto serie del simulador y la placa quedaba muda.

Desde VS Code la Pico sí llega a tu computadora, con el nombre
`host.wokwi.internal`. Si el backend está corriendo, en el monitor serie
verás `usando el broker local (host.wokwi.internal:8884)`; si no, después de
dos intentos dice `broker local no disponible` y se conecta a HiveMQ.
Arranca el backend **antes** de subir el firmware, para que `secretos.py` ya
tenga la CA del broker local.

Los detalles, y qué hacer si la copia falla, están en
[`firmware/README_VSCODE.md`](../firmware/README_VSCODE.md).

## Las pruebas

Para correr las pruebas instala también las dependencias de desarrollo:

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

Deberías ver `94 passed`. Qué prueba cada una se explica en
[`pruebas.md`](pruebas.md).

## Los entregables

Todo lo que se sube a Teams se junta en la carpeta `entregables/`, que vive
solo en tu computadora. Hay un script que la arma con la última versión de
todo; el ZIP de Wokwi y el `.env` se agregan a mano. La explicación completa
está en [`../entregables/README.md`](../entregables/README.md).

## Cuando algo no funciona

Estos son los tropiezos más comunes y cómo salir de ellos:

- **Wokwi se queda en "Conectando WiFi".** A veces `Wokwi-GUEST` no entrega
  una IP. Detén la simulación y vuelve a iniciarla; el firmware reintenta
  solo, pero un reinicio suele ser más rápido.
- **La simulación va muy lenta** (el indicador de velocidad muestra un
  porcentaje muy bajo y el reloj casi no avanza). Suele ser algo del lado de
  Wokwi, no del circuito. Espera un rato y vuelve a intentarlo.
- **El nodo no aparece en el panel.** Puede que el broker esté caído o que el
  tópico no coincida. Compara `firmware/config.py` con tu `.env`.
- **ThingSpeak no recibe nada.** Revisa que las claves del `.env` no estén
  vacías y que `THINGSPEAK_INTERVAL_S` no sea menor que 15.
- **El panel no abre.** Probablemente otro programa ya usa el puerto 8000.
  Cambia `WEB_PORT` en el `.env` por uno libre (por ejemplo 8765) y abre
  el panel en ese puerto.
- **Los comandos del panel vuelven como `RECHAZADO` con "firma invalida".**
  La `CMD_KEY` del `.env` y la de `firmware/secretos.py` no son iguales, o
  subiste el firmware sin `secretos.py`. Si dice "comando vencido", el reloj
  de la Pico está muy atrasado: reinicia la simulación para que vuelva a
  pedir la hora.
- **La Pico no se conecta al broker (`MQTT conectado` nunca aparece).**
  Con TLS, la Pico necesita la hora real para aceptar el certificado.
  Revisa que el monitor serie diga `reloj sincronizado`. Si cambiaste de
  broker, cambia también `MQTT_CA` en `firmware/config.py`.
- **Toda manilla se rechaza con "sin lista de saldos".** La Pico nunca
  recibió la lista firmada: revisa que el backend esté corriendo y
  conectado, y que la `CMD_KEY` sea la misma en los dos lados. Si en el
  panel aparece `lista_rechazada` con "firma invalida", es la clave.
- **`conexion MQTT fallida (OSError ...)` en bucle después de mucho rato.**
  El saludo TLS necesita un bloque grande de memoria libre. La Pico limpia
  la memoria antes de cada intento; si aun así no conecta, reinicia la
  simulación.
- **La Pico siempre dice `broker local no disponible`.** Revisa que el
  backend esté corriendo y que en su terminal diga `broker local en
  127.0.0.1:8884 (TLS)`. Si dice que no pudo abrirlo, otro programa usa el
  8884: cambia `LOCAL_BROKER_PORT` en el `.env` y `MQTT_LOCAL_PORT` en
  `firmware/config.py`. Si borraste `data/certs/`, la CA cambió: sube de
  nuevo el firmware con el `secretos.py` nuevo.
- **El backend dice `broker local SIN TLS`.** No encontró `openssl`.
  Instala Git para Windows (lo trae) o pon `LOCAL_BROKER_TLS=0`; en ese caso
  la Pico no usa el broker local y va directo a HiveMQ.
- **`subir_a_wokwi.bat` falla con un mensaje de *raw repl*.** Haz clic en la
  pestaña de Wokwi, pulsa `Ctrl+C` y luego `Ctrl+A`, y vuelve a ejecutarlo.
