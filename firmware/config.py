# Configuracion central del nodo EV SmartCharge (Raspberry Pi Pico W).
#
# QUE ES ESTE ARCHIVO
# -------------------
# Es la lista unica de ajustes del nodo: a que pin va cada cosa, cada cuanto se
# mide, que limites electricos usa la microrred, como se llaman los topicos
# MQTT y con que credenciales se conecta. Ningun otro archivo del firmware
# tiene pines, tiempos ni topicos escritos a mano: todos leen de aca.
#
# Si cambias el buzzer de GP6 a otro pin, tocas una linea de este archivo y el
# diagrama; el resto del programa sigue igual.
#
# QUE ES const()
# ------------
# `const(valor)` le dice a MicroPython "esto no cambia, reemplazalo por el
# valor al compilar". Asi no se crea una variable global en RAM ni se busca el
# nombre cada vez. En la PC (CPython) el modulo `micropython` no existe, por eso
# el try/except de abajo: las pruebas corren igual con la funcion normal.
#
# Los valores enteros y las cadenas usan const(); los flotantes se dejan como
# constantes normales porque MicroPython los maneja mejor asi en este proyecto.
#
# ARQUITECTURA DEL FIRMWARE
# -------------------------
#   main.py       arranque: WiFi, App, estado seguro si falla algo
#   app.py        controlador de eventos: ISR, Timer, tareas, comandos y cola
#   microgrid.py  logica pura: balance de potencia, FSM y energia de sesion
#   sensors.py    hardware de entrada: DHT22, LDR, potenciometro y HC-SR04
#   actuators.py  hardware de salida: rele, servo, LED RGB, buzzer y LCD
#   lcd_i2c.py    driver del LCD sobre PCF8574
#   storage.py    flash: CSV, eventos, cola offline y estado atomico
#   clock.py      NTP / cabecera HTTP y marcas de tiempo enteras
#   net.py        WiFi con reintentos
#   mqtt_client.py cliente MQTT 3.1.1 propio sobre asyncio
#
# La logica (microgrid) no importa `machine`; por eso se prueba en CPython.
#
# ANALOGIA COTIDIANA
# ------------------
# Imagina una casa con una caja de fusibles rotulada: cada interruptor tiene su
# etiqueta ("heladera", "luces", "aire") y, si cambias una etiqueta, no hay que
# recablear la casa. config.py es esa caja rotulada: los demas modulos preguntan
# "cual es el pin del rele?" en lugar de tener el numero escrito a mano. Cambiar
# el pin del rele aqui es cambiar la etiqueta; nadie mas se entera.
#
# GLOSARIO DE ESTE ARCHIVO (cada termino, con ejemplo del proyecto)
# ----------------------------------------------------------------
# - Modulo: un archivo .py que agrupa cosas relacionadas. Ejemplo: config.py
#   agrupa los ajustes; mqtt_client.py agrupa el protocolo MQTT.
# - Import: la orden de "traer" un modulo para usarlo. Ejemplo:
#   `import config as cfg` trae este archivo y lo apoda cfg.
# - Variable: una caja con nombre donde se guarda un valor que puede cambiar.
#   Ejemplo: `self.tick` en control.py cuenta los ciclos y cambia cada segundo.
# - Constante: una caja con nombre cuyo valor NO debe cambiar mientras corre el
#   programa. Ejemplo: PIN_RELAY = 2 (el rele siempre esta en GP2).
# - const(): funcion de MicroPython que reemplaza el nombre por el valor al
#   compilar, para no gastar RAM en la Pico. Ejemplo: const(2) deja un 2 literal.
# - RAM: memoria de trabajo de la Pico (264 KB). Se llena con objetos; por eso
#   se evitan listas y cadenas de mas. Analogia: la mesada de la cocina.
# - Pin / GPIO: una patita del chip que se puede programar como entrada o
#   salida. "GP2" es la patita 2 de la Pico. Analogia: un tomacorriente.
# - Voltaje (V): "fuerza" electrica. La Pico usa 3.3 V en sus pines.
# - Corriente (A): cantidad de electrones que circulan. El cargador llega a 32 A.
# - Potencia (kW): energia por segundo; 1 kW = 1000 W. 7.4 kW = 32 A x 230 V.
# - ADC: convertidor analogico-digital; traduce un voltaje (0..3.3 V) a un
#   numero entero (0..65535). Analogia: una balanza que pesa voltajes.
# - PWM: pulsos rapidos que simulan un voltaje intermedio. Se usa para el servo,
#   el LED RGB y el buzzer. Analogia: abrir y cerrar la canilla muy rapido para
#   regular el caudal.
# - I2C: bus de 2 cables (SDA/SCL) para hablar con el LCD. Analogia: un
#   intercomunicador con direcciones de departamento.
# - Hexadecimal: base 16, se escribe 0x... Ejemplo: 0x27 = 39.
# - Byte: 8 bits; bit: 0 o 1. Nibble: 4 bits (medio byte).
# - Topico MQTT: "canal" o "casillero" con nombre donde se publican mensajes.
#   Ejemplo: ds8/evcharge/ev01/telemetry.
# - Broker MQTT: la oficina de correos que recibe y reparte los mensajes.
# - QoS: calidad de entrega MQTT (0 = a lo sumo una vez, 1 = al menos una vez).
# - NTP: protocolo para preguntar la hora exacta por Internet.
# - UTC: hora universal, sin zona horaria; Bogota esta en UTC-5.
# - Flash: memoria que conserva datos sin energia (como un cuaderno). Aqui
#   guarda /data/estado.json y el CSV.
# - CSV: archivo de texto con valores separados por comas (una fila por linea).
# - JSON: texto con llaves y valores, facil de leer por personas y programas.
# - FSM (maquina de estados finitos): modelo con estados (LIBRE, CARGANDO...) y
#   transiciones. Analogia: un semaforo que solo cambia de color por reglas.
# - ms: milisegundos (1/1000 s). kW: kilovatio. kWh: energia consumida.


# `micropython` es un modulo propio de la placa; en CPython no existe.
# El try permite correr las pruebas en la PC y el type: ignore silencia a
# Pylance, que analiza con CPython.
try:
    from micropython import const  # type: ignore
# Si el modulo no existe (CPython), se define una version de relleno que
# devuelve el mismo valor: asi las pruebas corren en la PC sin la placa.
except ImportError:
    # Version de escritorio de const(): no compila nada, solo devuelve el valor.
    # Ejemplo: const(1883) devuelve 1883; en la Pico el nombre ni siquiera se
    # guarda en RAM.
    def const(valor):
        return valor


# ---------------------------------------------------------------------------
# Identidad del dispositivo
# ---------------------------------------------------------------------------
# FIRMWARE_VERSION: version del programa que corre en la Pico. Texto con forma
#   "mayor.menor.parche" (versionado semantico). No tiene unidad. Rango: texto
#   corto (1..16 caracteres). Se elige "1.0.0" porque es la primera version
#   estable del nodo. Se publica en `fw` de la telemetria y en el evento `boot`.
#   Si se cambia, la nube y el panel muestran otra version; no rompe nada, pero
#   conviene que coincida con la version del backend. Ejemplo: "1.0.0".
# DEVICE_ID: nombre corto del nodo. Se usa para armar los topicos MQTT, asi que
#   NO puede llevar "/" ni espacios (romperia el topico). Rango razonable:
#   1..10 letras/numeros. "ev01" = "EV charger 01". Si se cambia, el nodo
#   publica en otros topicos y el backend deja de reconocerlo hasta reconfigurar.
# PROTOCOL_VERSION: numero entero que dice que "contrato" de mensajes usa el
#   nodo (campo `v` de cada JSON). Rango: 1..999. Se deja en 1 porque backend y
#   firmware hablan la misma version. Si se sube sin cambiar el backend, este
#   puede rechazar los mensajes; si se baja, pasa lo contrario.
FIRMWARE_VERSION = const("1.0.0")
DEVICE_ID = const("ev01")
PROTOCOL_VERSION = const(1)


# ---------------------------------------------------------------------------
# Red WiFi del simulador
# ---------------------------------------------------------------------------
# Wokwi-GUEST no lleva contrasena y da salida real a Internet. En una placa
# fisica se cambia por el WiFi real.
# WIFI_SSID: nombre (texto) de la red inalambrica. Rango: 1..32 caracteres
#   (limite del estandar WiFi). "Wokwi-GUEST" es la red virtual del simulador.
#   Si se cambia por una red inexistente, el nodo queda sin Internet: reintenta
#   y muestra "Conectando WiFi" en el LCD; la logica electrica sigue local.
# WIFI_PASSWORD: contrasena (texto) de esa red. Rango: 0..64 caracteres; vacia
#   significa red abierta. Wokwi-GUEST no usa contrasena. Si es incorrecta, el
#   chip CYW43 devuelve estado de error y se reintenta cada pocos segundos.
# WIFI_TIMEOUT_S: cuanto esperar (segundos) la conexion WiFi en total. Rango
#   5..120 s; 45 s cubre el arranque lento del simulador. Un valor muy bajo
#   provoca reconexiones constantes; uno muy alto demora el arranque.
# WIFI_CONNECT_POLL_S: cada cuanto preguntar "ya conecto?" en la conexion
#   inicial BLOQUEANTE (segundos, admite decimales). Rango 0.1..2.0 s; 0.5 s
#   es la mitad de un segundo. Mas chico = mas consultas y mas CPU.
# WIFI_STATUS_POLL_S: igual que el anterior, pero en la reconexion asincrona
#   (no bloquea el resto del programa). Rango 0.1..2.0 s; 0.25 s = 4 consultas
#   por segundo. Se elige bajo para detectar rapido la caida.
# WIFI_BLOCK_TIMEOUT_S: limite (segundos) de la conexion inicial bloqueante que
#   hace main.py antes de crear timers e interrupciones. Rango 10..60 s; 30 s
#   evita que un WiFi muerto congele el arranque para siempre.
WIFI_SSID = const("Wokwi-GUEST")
WIFI_PASSWORD = const("")
WIFI_TIMEOUT_S = const(45)
WIFI_CONNECT_POLL_S = const(0.5)   # espera entre intentos bloqueantes
WIFI_STATUS_POLL_S = const(0.25)   # espera entre consultas de estado
WIFI_BLOCK_TIMEOUT_S = const(30)   # conexion inicial bloqueante


# ---------------------------------------------------------------------------
# Broker MQTT
# ---------------------------------------------------------------------------
# Broker publico de HiveMQ, por TLS en el puerto 8883 y con el certificado
# validado. Para produccion falta un broker propio con usuario y clave.
# MQTT_HOST: nombre DNS (texto) de la oficina de correos de mensajes.
#   "broker.hivemq.com" es un broker publico de pruebas: cualquiera puede leer
#   lo que se publica alli, por eso no se envian datos personales.
# MQTT_PORT: puerto TCP del broker. 1883 = MQTT sin cifrar; 8883 = MQTT con
#   TLS. Rango 1..65535. Se usa 8883: el simulador de Wokwi tambien lo deja
#   salir a internet.
# MQTT_TLS: True = la conexion va cifrada y la Pico comprueba que habla con el
#   broker de verdad: el certificado tiene que estar firmado por MQTT_CA y su
#   nombre tiene que ser MQTT_HOST. Si algo no cuadra, no se conecta.
#   False = MQTT en claro (solo para depurar con un broker local).
# MQTT_CA: la autoridad raiz (CA) que firma el certificado del broker, en DER
#   y codificada en base64. Analogia: la firma del notario que la Pico sabe
#   reconocer. broker.hivemq.com usa "Amazon Root CA 1" (huella SHA-256
#   8ecde688...98196e, vence en 2038). Si se cambia de broker hay que cambiar
#   tambien esta CA. Se guarda en texto para no subir un archivo mas.
# Ojo: la validacion de fechas del certificado necesita la hora real; por eso
#   network_runner sincroniza el reloj ANTES de conectar MQTT.
# MQTT_USER / MQTT_PASSWORD: credenciales (texto). Vacias = sin autenticacion,
#   como el broker publico. Si el broker exige usuario y no se configura, el
#   CONNACK llega con codigo de error y la conexion se rechaza.
# MQTT_KEEPALIVE_S: cada cuantos segundos el nodo manda un "sigo vivo"
#   (PINGREQ) al broker. Rango 0..65535; 30 s es habitual y permite detectar
#   una caida en menos de un minuto. Si se pone 0 se desactiva el latido y una
#   conexion muerta puede tardar mucho en detectarse.
# MQTT_CONNECT_TIMEOUT_S: cuanto esperar el CONNACK (respuesta al saludo) en
#   segundos. Rango 1..60; 10 s tolera la latencia del simulador.
# MQTT_ACK_TIMEOUT_S: cuanto esperar el PUBACK/SUBACK (confirmacion de entrega
#   en QoS 1) en segundos, con decimales. Rango 1..30; 5.0 s.
# MQTT_RETRY_MIN_S: primera espera (segundos) al reintentar la conexion. Rango
#   1..30; 2 s. Luego la espera se duplica (backoff exponencial): 2, 4, 8...
# MQTT_RETRY_MAX_S: tope (segundos) de esa espera. Rango 10..300; 60 s evita
#   martillar el broker para siempre.
# MQTT_KEEPALIVE_FAIL: cuantos PINGREQ seguidos sin PINGRESP se toleran antes
#   de declarar la conexion caida. Rango 1..10; 3. Si se baja a 1, un pico de
#   latencia corta la sesion; si se sube, tarda en detectar una red muerta.
# MQTT_CONNECT_ATTEMPTS: intentos de conexion antes de pausar y volver a
#   empezar el ciclo. Rango 1..20; 5.
# MQTT_RETRY_PAUSE_S: pausa (segundos) cuando se agotan esos intentos. Rango
#   1..60; 5 s.
MQTT_HOST = const("broker.hivemq.com")
MQTT_PORT = const(8883)
MQTT_TLS = const(True)
MQTT_CA = (
    "MIIDQTCCAimgAwIBAgITBmyfz5m/jAo54vB4ikPmljZbyjANBgkqhkiG9w0BAQsFADA5MQsw"
    "CQYDVQQGEwJVUzEPMA0GA1UEChMGQW1hem9uMRkwFwYDVQQDExBBbWF6b24gUm9vdCBDQSAx"
    "MB4XDTE1MDUyNjAwMDAwMFoXDTM4MDExNzAwMDAwMFowOTELMAkGA1UEBhMCVVMxDzANBgNV"
    "BAoTBkFtYXpvbjEZMBcGA1UEAxMQQW1hem9uIFJvb3QgQ0EgMTCCASIwDQYJKoZIhvcNAQEB"
    "BQADggEPADCCAQoCggEBALJ4gHHKeNXjca9HgFB0fW7Y14h29Jlo91ghYPl0hAEvrAIthtOg"
    "Q3pOsqTQNroBvo3bSMgHFzZM9O6II8c+6zf1tRn4SWiw3te5djgdYZ6k/oI2peVKVuRF4fn9"
    "tBb6dNqcmzU5L/qwIFAGbHrQgLKm+a/sRxmPUDgH3KKHOVj4utWp+UhnMJbulHheb4mjUcAw"
    "hmahRWa6VOujw5H5SNz/0egwLX0tdHA114gk957EWW67c4cX8jJGKLhD+rcdqsq08p8kDi1L"
    "93FcXmn/6pUCyziKrlA4b9v7LWIbxcceVOF34GfID5yHI9Y/QCB/IIDEgEw+OyQmjgSubJrI"
    "qg0CAwEAAaNCMEAwDwYDVR0TAQH/BAUwAwEB/zAOBgNVHQ8BAf8EBAMCAYYwHQYDVR0OBBYE"
    "FIQYzIU07LwMlJQuCFmcx7IQTgoIMA0GCSqGSIb3DQEBCwUAA4IBAQCY8jdaQZChGsV2USgg"
    "NiMOruYou6r4lK5IpDB/G/wkjUu0yKGX9rbxenDIU5PMCCjjmCXPI6T53iHTfIUJrU6adTrC"
    "C2qJeHZERxhlbI1Bjjt/msv0tadQ1wUsN+gDS63pYaACbvXy8MWy7Vu33PqUXHeeE6V/Uq2V"
    "8viTO96LXFvKWlJbYK8U90vvo/ufQJVtMVT8QtPHRh8jrdkPSHCa2XV4cdFyQzR1bldZwgJc"
    "JmApzyMZFo6IQ6XU5MsI+yMRQ+hDKXJioaldXgjUkK642M4UwtBV8ob2xJNDd2ZhwLnoQdeX"
    "eGADbkpyrqXRfboQnoZsG4q5WTP468SQvvG5"
)
MQTT_USER = const("")
MQTT_PASSWORD = const("")
MQTT_KEEPALIVE_S = const(30)
MQTT_CONNECT_TIMEOUT_S = const(10)   # espera del CONNACK
MQTT_ACK_TIMEOUT_S = const(5.0)      # espera del PUBACK / SUBACK
MQTT_RETRY_MIN_S = const(2)          # primer backoff de reconexion
MQTT_RETRY_MAX_S = const(60)         # tope del backoff
MQTT_KEEPALIVE_FAIL = const(3)       # PINGREQ sin respuesta antes de cortar
MQTT_CONNECT_ATTEMPTS = const(5)     # intentos antes de esperar y reintentar
MQTT_RETRY_PAUSE_S = const(5)        # pausa cuando se agotan los intentos

# Modo hibrido: broker local primero, HiveMQ de respaldo
# El backend trae su propio broker MQTT (backend/broker_local.py). La Pico lo
# prueba PRIMERO; si no contesta (backend apagado), se va a HiveMQ. Asi el
# panel local funciona aunque no haya internet, y cuando hay, el backend copia
# todo a HiveMQ y sube la lectura a ThingSpeak.
# MQTT_LOCAL_HOST: nombre con el que la Pico llega a la computadora donde
#   corre el backend. "host.wokwi.internal" es el que da el simulador de Wokwi
#   en VS Code. En una Pico real seria la IP de la PC en la red local.
# MQTT_LOCAL_PORT: puerto del broker local, con TLS. Rango 1..65535; 8884
#   (8883 queda para el TLS "normal" y asi no choca con otro broker).
# MQTT_LOCAL_ATTEMPTS: intentos con el broker local antes de pasar a HiveMQ.
#   Rango 1..5; 2. Si el backend esta apagado, falla rapido (conexion
#   rechazada) y no hace perder tiempo.
# MQTT_CA_LOCAL: la CA propia que firma el certificado del broker local, en
#   base64 como MQTT_CA. Vive en secretos.py y la escribe el backend al
#   arrancar. Vacia = la Pico no prueba el broker local y va directo a HiveMQ.
MQTT_LOCAL_HOST = const("host.wokwi.internal")
MQTT_LOCAL_PORT = const(8884)
MQTT_LOCAL_ATTEMPTS = const(2)
# secretos.py trae la CA local: se usa.
try:
    from secretos import MQTT_CA_LOCAL  # type: ignore
# No la trae (secretos.py viejo o inexistente): sin broker local.
except ImportError:
    MQTT_CA_LOCAL = ""


# ---------------------------------------------------------------------------
# Seguridad de los comandos, watchdog y reloj
# ---------------------------------------------------------------------------
# El broker es publico: cualquiera que conozca el topico podria publicar un
# "stop". Por eso cada comando llega firmado y la Pico lo revisa antes de
# obedecer (commands.py).
#
# CMD_KEY: clave compartida con el backend (la misma que CMD_KEY en el .env).
#   Sirve para firmar con HMAC-SHA256. NO se escribe aqui: vive en
#   secretos.py, que no se sube a GitHub (ver secretos.example.py). Si falta,
#   queda "" y la Pico rechaza TODO comando remoto: es mejor un cargador que
#   no obedece a uno que obedece a cualquiera.
# CMD_MAX_AGE_S: antiguedad maxima de un comando, en segundos. Uno mas viejo
#   (o fechado en el futuro) se rechaza, asi no sirve grabar un comando y
#   reenviarlo despues. Rango 30..900; 300 s tolera el desfase del reloj del
#   simulador, que corre un poco mas lento que el real.
# CMD_IDS_RECORDADOS: cuantos ids de comando recientes recuerda la Pico para
#   no ejecutar dos veces el mismo (reenvio de QoS 1 o un ataque de repeticion).
#   Rango 8..100; 32.
# WDT_ENABLED: True = se arma el watchdog de hardware del RP2040.
# WDT_TIMEOUT_MS: si en ese tiempo nadie "alimenta" al watchdog, el chip se
#   reinicia solo. Analogia: el boton del hombre muerto de un tren. El maximo
#   del RP2040 es 8388 ms; se usa 8000. Lo alimenta la tarea "watchdog" solo
#   si el bucle de control dio una vuelta hace poco (WDT_STALL_MS), asi un
#   bucle de control colgado tambien reinicia la placa.
# WDT_STALL_MS: cuanto puede pasar sin vueltas del bucle de control antes de
#   dejar de alimentar al watchdog. Rango 2000..6000; 5000.
# CLOCK_RESYNC_S: cada cuanto se vuelve a pedir la hora a NTP, en segundos.
#   El cristal de la Pico (y mas el simulador) se desfasa con las horas, y la
#   hora importa para el TLS y para el vencimiento de los comandos. Rango
#   300..86400; 1800 s = media hora.
# secretos.py existe: se usa su clave.
try:
    from secretos import CMD_KEY  # type: ignore
# No existe (por ejemplo, recien clonado de GitHub): sin clave, la Pico
# rechaza todos los comandos remotos hasta que se cree secretos.py.
except ImportError:
    CMD_KEY = ""
CMD_MAX_AGE_S = const(300)
CMD_IDS_RECORDADOS = const(32)
WDT_ENABLED = const(True)
WDT_TIMEOUT_MS = const(8000)
WDT_STALL_MS = const(5000)
CLOCK_RESYNC_S = const(1800)


# ---------------------------------------------------------------------------
# Topicos: <prefijo>/<dispositivo>/<canal>
# ---------------------------------------------------------------------------
# Se arman concatenando en tiempo de ejecucion: no pueden ir dentro de const()
# porque sumar cadenas no es una constante para MicroPython.
#
# Un topico es como la direccion de un casillero: "pais/ciudad/persona/canal".
# Aqui: ds8 (proyecto) / evcharge (tipo de nodo) / ev01 (nodo) / canal.
# La nube se suscribe a los canales que le interesan y publica en T_CMD.
# Ejemplo real: ds8/evcharge/ev01/telemetry transporta el JSON de potencias.
#
# TOPIC_PREFIX: raiz comun (texto). Si se cambia, TODOS los topicos cambian y
#   el backend tiene que usar el mismo prefijo. Rango: texto sin "#", "+" ni
#   "/" al final (esos caracteres son comodines reservados de MQTT).
# T_TELEMETRY: nodo -> nube, QoS 0 (se pierde si no hay red; se reenvia la
#   siguiente muestra). Lleva potencias, temperatura, estado y sesion.
# T_EVENTS: nodo -> nube, QoS 1 (se guarda en la cola hasta confirmar). Lleva
#   eventos de dominio: boot, state, fault, session_end, command...
# T_STATUS: estado de conexion RETENIDO y ademas Last Will. "Retenido" = el
#   broker guarda el ultimo valor y lo entrega a quien se suscriba despues.
#   "Last Will" = mensaje que el broker publica solo si el nodo se cae.
# T_ACK: respuesta a cada comando, con el mismo `id` que traia el comando.
# T_HISTORY: respuesta a `history`: ultimas filas del CSV y eventos.
# T_CMD: nube -> nodo, QoS 1. Comandos firmados (ver commands.py).
# T_IDTAGS: nube -> nodo, QoS 1 y RETENIDO. La lista firmada de manillas y
#   saldos (ver billetera.py). Al ser retenida, la Pico la recibe apenas se
#   suscribe, aunque el backend la haya publicado hace horas.
#   El nodo se suscribe solo a T_CMD y a T_IDTAGS.
TOPIC_PREFIX = const("ds8/evcharge")
T_TELEMETRY = TOPIC_PREFIX + "/" + DEVICE_ID + "/telemetry"   # nodo -> nube, QoS 0
T_EVENTS = TOPIC_PREFIX + "/" + DEVICE_ID + "/events"         # nodo -> nube, QoS 1
T_STATUS = TOPIC_PREFIX + "/" + DEVICE_ID + "/status"         # retenido, Last Will
T_ACK = TOPIC_PREFIX + "/" + DEVICE_ID + "/ack"               # respuesta a comandos
T_HISTORY = TOPIC_PREFIX + "/" + DEVICE_ID + "/history"       # historial de flash
T_CMD = TOPIC_PREFIX + "/" + DEVICE_ID + "/cmd"               # nube -> nodo, QoS 1
T_IDTAGS = TOPIC_PREFIX + "/" + DEVICE_ID + "/idtags"         # nube -> nodo, retenido


# ---------------------------------------------------------------------------
# Reloj
# ---------------------------------------------------------------------------
# NTP es la primera opcion; si la red bloquea UDP/123 se usa la cabecera HTTP
# `Date` de un sitio conocido (precision de 1 s).
# NTP_HOST: servidor de hora principal (texto DNS). Rango: nombre valido.
#   "pool.ntp.org" es un conjunto de servidores publicos. Si falla, se prueba
#   NTP_HOST_ALT y despues la hora por HTTP.
# NTP_HOST_ALT: segundo servidor NTP. "time.google.com". Sirve cuando el
#   primero no responde en la red del simulador.
# HTTP_TIME_HOST: sitio al que se le pide la cabecera HTTP `Date` (texto).
#   "www.google.com". Se usa solo como respaldo; su hora tiene precision de 1 s.
# HTTP_TIME_TIMEOUT_S: cuanto esperar la respuesta HTTP (segundos). Rango
#   1..7; 5 s, menos que el watchdog de 8 s. Si se agota, el reloj sigue sin
#   sincronizar y las marcas usan la hora del RTC (que arranca en 2021).
# HTTP_TIME_LOCAL_PORT: puerto del panel del backend (WEB_PORT en el .env).
#   Si no hay internet, la Pico le pide la hora (cabecera `Date`) al backend
#   en MQTT_LOCAL_HOST:HTTP_TIME_LOCAL_PORT. La PC tiene la hora bien puesta,
#   asi que sirve igual, con precision de 1 s. Rango 1..65535; 8765.
NTP_HOST = const("pool.ntp.org")
NTP_HOST_ALT = const("time.google.com")
HTTP_TIME_HOST = const("www.google.com")
HTTP_TIME_TIMEOUT_S = const(5)
HTTP_TIME_LOCAL_PORT = const(8765)


# ---------------------------------------------------------------------------
# Pines de la Pico W
# ---------------------------------------------------------------------------
# La Pico va insertada en el breadboard (columnas 22-41) y estos pines no
# cambian entre Wokwi y la placa fisica.
#
# Cada pin es una patita del chip. "GP" significa "general purpose" (uso
# general). En la Pico todos trabajan a 3.3 V; aplicar 5 V a una entrada la
# puede danar. El numero del pin es el que se pasa a machine.Pin(numero).
#
# Por que estos pines y no otros:
#   * GP26, GP27 y GP28 son los tres unicos pines con ADC (lectura analogica)
#     en la Pico W; el LDR y el potenciometro necesitan ADC.
#   * GP16/GP17 quedan juntos y libres para el sensor de distancia.
#   * GP18/GP19 tienen interrupciones y estan cerca de GND para los pulsadores.
#   * GP2, GP3, GP6, GP20..GP22 no se usan para nada critico del arranque y
#     admiten PWM, que necesitan servo, LED y buzzer.
#
# PIN_DHT = GP28: datos del DHT22 (temperatura/humedad). Es un pin digital
#   bidireccional (el sensor responde por el mismo cable), 3.3 V. Se eligio
#   porque el DHT22 necesita un pin normal y GP28 ya no se usa para ADC aqui.
#   Si se cambia, hay que mover el cable; el firmware no sabe de otro pin.
# PIN_LDR = GP26: entrada analogica ADC0 (0..3.3 V). El LDR forma un divisor
#   de tension: mas luz cambia el voltaje. Se usa ADC0 porque es el primero de
#   los tres ADC y deja ADC1/ADC2 para el potenciometro y el DHT.
# PIN_POT = GP27: entrada analogica ADC1 (0..3.3 V). El potenciometro simula
#   la demanda del edificio girando una perilla.
# PIN_TRIG = GP17: salida digital. La Pico manda un pulso de 10 us a 3.3 V
#   para que el HC-SR04 emita ultrasonido.
# PIN_ECHO = GP16: entrada digital. El HC-SR04 devuelve un pulso cuyo ancho es
#   el tiempo de vuelo del sonido. OJO: el modulo fisico suele entregar 5 V en
#   ECHO; en la placa real hace falta un divisor de tension (2 resistencias)
#   para no superar los 3.3 V. En Wokwi se conecta directo.
# PIN_BTN_ESTOP = GP19: entrada con resistencia pull-up interna. El pulsador
#   rojo conecta el pin a GND; al presionar, el pin pasa de 1 a 0 (flanco de
#   bajada) y dispara la interrupcion. "Pull-up" = resistencia interna que
#   mantiene el pin en 1 cuando nadie lo toca (analogia: puerta que queda
#   cerrada por un resorte).
# PIN_BTN_SESSION = GP18: igual que el anterior, pero pulsador verde de
#   iniciar/terminar sesion.
#
# PIN_RELAY = GP2: salida digital (0 = rele abierto/sin potencia, 1 = cerrado).
#   El modulo rele trae su propio transistor y diodo; la Pico solo entrega la
#   senal de 3.3 V. Es el pin que corta la potencia al vehiculo: por eso main.py
#   lo fuerza a 0 ante cualquier error fatal.
# PIN_SERVO = GP3: salida PWM a 50 Hz. El servo SG90 espera pulsos de 0.5 a
#   2.5 ms cada 20 ms; el ancho del pulso fija el angulo.
# PIN_RGB_R/G/B = GP22, GP21, GP20: tres salidas PWM de 1 kHz. El LED es de
#   catodo comun (el comun va a GND) y cada color lleva una resistencia de
#   220 ohmios para limitar la corriente. Mezclando los tres se obtiene el color.
# PIN_BUZZER = GP6: salida PWM. El buzzer es piezoelectrico (pasivo): suena
#   segun la frecuencia que se le manda, no tiene tono propio.
# PIN_I2C_SDA = GP4 y PIN_I2C_SCL = GP5: bus I2C0 a 100 kHz. SDA lleva datos y
#   SCL lleva el reloj; la mochila PCF8574 del LCD tiene sus propias pull-up.
# LCD_ADDR = 0x27: direccion I2C de 7 bits de la mochila.
#   0x27 = 2*16 + 7 = 39 decimal = 0010 0111 binario.
#   Se usa 0x27 porque es la direccion de fabrica de la mayoria de mochilas
#   PCF8574; la alternativa habitual es 0x3F. Si no coincide, `i2c.scan()` no
#   la encuentra y el LCD se declara ausente (el resto sigue funcionando).
#   Cambiarla sin cambiar el jumper A0/A1/A2 de la mochila hace que el LCD no
#   responda.
PIN_DHT = const(28)          # DHT22: temperatura del cargador
PIN_LDR = const(26)          # ADC0: fotorresistencia -> irradiancia solar
PIN_POT = const(27)          # ADC1: potenciometro -> demanda del edificio
PIN_TRIG = const(17)         # HC-SR04 TRIG
PIN_ECHO = const(16)         # HC-SR04 ECHO: presencia del vehiculo
PIN_BTN_ESTOP = const(19)    # pulsador rojo: parada de emergencia (IRQ)
PIN_BTN_SESSION = const(18)  # pulsador verde: iniciar/terminar sesion (IRQ)

PIN_RELAY = const(2)         # rele: contactor de potencia del cargador
PIN_SERVO = const(3)         # servo: bloqueo del conector
PIN_RGB_R = const(22)        # LED RGB (catodo comun) via 220 ohm
PIN_RGB_G = const(21)
PIN_RGB_B = const(20)
PIN_BUZZER = const(6)        # buzzer piezoelectrico (PWM)
PIN_I2C_SDA = const(4)       # LCD 16x2 I2C (PCF8574 @ 0x27)
PIN_I2C_SCL = const(5)
LCD_ADDR = const(0x27)       # 0x27 = 39 decimal; direccion I2C de 7 bits


# ---------------------------------------------------------------------------
# Lector RFID MFRC522 (manillas de pago prepago simulado)
# ---------------------------------------------------------------------------
# El lector va por el bus SPI1 por hardware de la Pico W. SPI1 solo acepta
# ciertos pines: SCK en GP10 o GP14, MOSI (TX) en GP11 o GP15 y MISO (RX) en
# GP8 o GP12. Se eligieron GP10/GP11/GP8 porque quedan juntos en el borde
# inferior de la Pico, al lado del lector, y no chocan con ningun otro pin.
#
# | MFRC522 | Pico W | Para que sirve                                      |
# |---------|--------|-----------------------------------------------------|
# | SDA     | GP13   | seleccion del chip (CS), activa en bajo             |
# | SCK     | GP10   | reloj del SPI1                                      |
# | MOSI    | GP11   | datos Pico -> lector (SPI1 TX)                      |
# | MISO    | GP8    | datos lector -> Pico (SPI1 RX)                      |
# | IRQ     | --     | sin conectar: se consulta por sondeo, no por IRQ    |
# | GND     | GND.3  | tierra                                              |
# | RST     | GP9    | reinicio del lector, activo en bajo                 |
# | 3.3V    | riel + | alimentacion de 3.3 V (el MFRC522 NO admite 5 V)    |
#
# El pin CS no lo maneja el periferico SPI: es un Pin comun que el driver baja
# y sube en cada transferencia. Por eso GP13 sirve aunque no sea el CSn de SPI1.
PIN_RFID_SCK = const(10)
PIN_RFID_MOSI = const(11)
PIN_RFID_MISO = const(8)
PIN_RFID_CS = const(13)
PIN_RFID_RST = const(9)
RFID_SPI_ID = const(1)            # bus SPI1 por hardware
RFID_SPI_BAUD = const(1000000)    # 1 MHz: el MFRC522 admite hasta 10 MHz

# RFID_POLL_MS: cada cuanto se pregunta si hay una manilla en el campo. 250 ms
#   es lo bastante rapido para que un "Tap" no se pierda y no ocupa el CPU
#   (cada consulta sin tarjeta tarda menos de 1 ms).
# RFID_DEBOUNCE_MS: mientras el mismo UID se siga viendo dentro de esta
#   ventana, se toma como la MISMA presentacion. Asi una manilla apoyada
#   ("Hold") no inicia dos sesiones ni genera eventos repetidos.
RFID_POLL_MS = const(250)
RFID_DEBOUNCE_MS = const(3000)

# Las manillas y su saldo ya NO se escriben aqui. Las manda el backend,
# firmadas, en el topico T_IDTAGS, y la Pico guarda su copia en la flash
# (billetera.py). Asi decide sola si una manilla puede cargar, aunque no haya
# internet. Las tarjetas que trae Wokwi en el panel del MFRC522 son:
#   Blue Card   01:02:03:04 -> Manilla azul
#   Green Card  11:22:33:44 -> Manilla verde
#   Yellow Card 55:66:77:88 -> Manilla amarilla (poco saldo)
#   Red Card    AA:BB:CC:DD -> Manilla roja (bloqueada en el backend)
# Un UID que no este en la lista se rechaza con el evento "rfid_denegado" y
# un beep grave. Sin lista (antes del primer contacto con el backend) no se
# autoriza ninguna manilla; el boton de sesion sigue funcionando.
#
# BILLETERA_MAX_PENDIENTES: cuantos cobros sin confirmar por el backend se
#   guardan. Rango 10..200; 50 alcanza para dias sin conexion en una plaza.
BILLETERA_MAX_PENDIENTES = const(50)


# ---------------------------------------------------------------------------
# Modelo de la microrred (valores por defecto, ajustables por comando)
# ---------------------------------------------------------------------------
# Estas constantes son los valores de fabrica. `set_limit` y `set_mode` pueden
# cambiarlas en caliente y se guardan en /data/estado.json.
#
# PV_MAX_KW: potencia pico de los paneles cuando el LDR marca el 100 % (kW).
#   Rango 0.5..50; 6.0 kW es una instalacion solar pequena. Si se sube, el
#   firmware cree que hay mas sol del real y el balance miente.
# LOAD_MAX_KW: demanda maxima del edificio cuando el potenciometro esta al tope
#   (kW). Rango 1..100; 10.0 kW. Si se cambia, cambia la escala del potenciometro.
# GRID_LIMIT_KW: potencia contratada con la red electrica (kW). Rango 1..50;
#   9.0 kW. Es el limite que el nodo intenta no superar. Si se baja, el cargador
#   entrega menos potencia; si se sube, puede hacer saltar el breaker real.
# CHARGER_MAX_KW: maxima potencia del cargador AC monofasico (kW). 7.4 kW =
#   32 A x 230 V. Rango 1.4..22; si se sube por encima del cableado, se recalienta.
# CHARGER_MIN_KW: minima potencia que el estandar IEC 61851 permite entregar
#   (kW). 1.4 kW = 6 A x 230 V. Por debajo de eso el vehiculo no carga: el nodo
#   pasa a PAUSED. Rango 0.5..3.0.
# TEMP_DERATE_C: temperatura (grados Celsius) a partir de la cual se reduce la
#   potencia al 50 %. Rango 30..60; 40 C. Si se baja, el cargador se protege
#   antes; si se sube, se arriesga el hardware.
# TEMP_FAULT_C: temperatura (C) que dispara FAULT y corta la carga. Rango
#   45..80; 55 C. Debe ser mayor que TEMP_DERATE_C.
# VEHICLE_DIST_CM: distancia (cm) por debajo de la cual se considera que hay un
#   vehiculo en la plaza. Rango 10..200; 60 cm. Si se baja, un auto chico puede
#   no detectarse; si se sube, detecta autos en la vereda de al lado.
# TARIFF_PER_KWH: precio de la energia (USD por kWh). Rango 0.01..2.00; 0.18.
#   Solo se usa para calcular el costo de la sesion; no afecta la potencia.
# DEFAULT_MODE: modo inicial de operacion. Valores validos: "eco", "normal" o
#   "fast". "normal" usa red + solar; "eco" solo excedente solar; "fast" ignora
#   el limite de respuesta a la demanda. Un texto distinto se ignora al cargar.
PV_MAX_KW = const(6.0)          # potencia pico de los paneles (LDR al 100 %)
LOAD_MAX_KW = const(10.0)       # demanda maxima del edificio (potenciometro)
GRID_LIMIT_KW = const(9.0)      # potencia contratada con la red
CHARGER_MAX_KW = const(7.4)     # cargador AC monofasico 32 A x 230 V
CHARGER_MIN_KW = const(1.4)     # 6 A: por debajo IEC 61851 no carga
TEMP_DERATE_C = const(40.0)     # desde aqui se limita al 50 %
TEMP_FAULT_C = const(55.0)      # desde aqui se corta la carga (falla termica)
VEHICLE_DIST_CM = const(60.0)   # vehiculo presente si el sensor mide menos
TARIFF_PER_KWH = const(0.18)    # USD por kWh (costo de la sesion)
DEFAULT_MODE = const("normal")   # eco | normal | fast


# ---------------------------------------------------------------------------
# Tiempos del bucle de control
# ---------------------------------------------------------------------------
# Todos son "cada cuanto" o "cuanto dura". Los que terminan en _MS estan en
# milisegundos; los que terminan en _S, en segundos. Un ms es 1/1000 de segundo
# (un parpadeo dura unos 300 ms).
#
# SAMPLE_MS: periodo del Timer de hardware que muestrea los sensores (ms).
#   Rango 200..5000; 1000 = una muestra por segundo. Muy bajo satura el CPU y
#   el DHT22 no alcanza a responder; muy alto hace lenta la reaccion.
# TELEMETRY_S: cada cuantos segundos se publica la telemetria por MQTT.
#   Rango 1..300; 5 s. Si se baja, hay mas trafico y mas RAM en cola.
# LOG_S: cada cuantos segundos se escribe una fila en el CSV de la flash.
#   Rango 1..3600; 10 s. Si se baja, la flash se llena y rota antes.
# DHT_MIN_S: intervalo minimo entre lecturas del DHT22 (segundos). El sensor
#   necesita 2 s; leerlo antes devuelve error. Rango 2..60.
# DEBOUNCE_MS: antirrebote de los pulsadores (ms). Un pulsador mecanico rebota
#   varias veces en pocos ms; se ignoran los rebotes dentro de esta ventana.
#   Rango 50..1000; 250 ms. Muy bajo = un toque cuenta doble; muy alto = hay
#   que mantener apretado para que registre.
# HEARTBEAT_S: cada cuantos segundos se imprime el latido en la consola.
#   Rango 5..300; 30 s. Es solo diagnostico.
SAMPLE_MS = const(1000)      # Timer de hardware: muestreo de sensores
TELEMETRY_S = const(5)       # publicacion MQTT
LOG_S = const(10)            # escritura del registro local en flash
DHT_MIN_S = const(2)         # el DHT22 no admite lecturas mas seguidas
DEBOUNCE_MS = const(250)     # antirrebote de los pulsadores (IRQ)
HEARTBEAT_S = const(30)


# ---------------------------------------------------------------------------
# Constantes de hardware
# ---------------------------------------------------------------------------
# ADC_MAX: valor maximo que devuelve `read_u16()` del ADC: 65535 (16 bits).
#   Aunque el chip RP2040 tiene un ADC de 12 bits (0..4095), MicroPython escala
#   la lectura a 16 bits. Rango: 65535 fijo; si se cambia, todas las
#   conversiones a kW quedan mal.
# I2C_FREQ_HZ: velocidad del bus I2C del LCD en hercios. Rango 10000..400000;
#   100000 = 100 kHz (modo estandar). Mas rapido puede funcionar, pero el
#   PCF8574 y los cables largos del breadboard son mas propensos a errores.
# MS_PER_S: milisegundos que tiene un segundo. 1000 fijo; se usa para convertir
#   sin escribir el numero magico en cada modulo.
# PWM_8BIT_SCALE: factor para pasar un color de 8 bits (0..255) al rango PWM de
#   16 bits (0..65535). 255 * 257 = 65535, por eso 257. Si se cambia, el LED
#   pierde la escala y puede quedar siempre apagado o siempre al maximo.
# LCD_PAGE_TICKS: cada cuantos ciclos de 1 s cambia la pagina del LCD. Rango
#   1..10; 4 s. Si se baja, el texto cambia tan rapido que no se alcanza a leer.
# SONAR_TIMEOUT_US: tiempo maximo (microsegundos) esperando el eco del HC-SR04.
#   Rango 10000..60000; 30000 us = 30 ms. El sonido tarda ~58 us por cm de
#   ida y vuelta, asi que 30000 us equivalen a unos 5 m de alcance.
# SONAR_CM_DIVISOR: divisor para convertir microsegundos en centimetros. El
#   sonido recorre 343 m/s = 0.0343 cm/us; ida y vuelta son 2 recorridos, por
#   eso 1 cm tarda 2/0.0343 = 58.3 us. Rango 55..60; 58.0.
# SONAR_SETTLE_US: tiempo (us) que el TRIG debe estar en 0 antes del pulso,
#   para que el sensor quede "en reposo". Rango 1..10; 2 us.
# SONAR_TRIG_US: duracion (us) del pulso de disparo. El datasheet pide 10 us
#   como minimo; por eso 10. Un pulso mas corto puede no disparar la medicion.
# SERVO_FREQ_HZ: frecuencia del PWM del servo SG90. Debe ser 50 Hz (periodo de
#   20 ms); otros valores hacen que el servo vibre o pierda posicion.
# SERVO_MIN_US / SERVO_MAX_US: ancho de pulso (us) para 0 y 180 grados. El
#   SG90 acepta 500..2500 us; fuera de eso se fuerza el mecanismo y se calienta.
# SERVO_PERIOD_US: duracion de un periodo a 50 Hz: 1/50 s = 0.02 s = 20000 us.
# SERVO_LOCK_DEG / SERVO_UNLOCK_DEG: angulos (grados) que traban y liberan el
#   conector. 90 = trabado; 0 = libre. Si se intercambian, la sesion arranca
#   con el conector suelto.
# RGB_PWM_FREQ_HZ: frecuencia del PWM del LED RGB (Hz). 1000 Hz evita parpadeo
#   visible. Rango 100..5000.
# LED_BLINK_MS: medio periodo del parpadeo del LED (ms). 250 ms encendido y
#   250 ms apagado = 2 parpadeos por segundo.
# BUZZER_DUTY: ciclo de trabajo del buzzer sobre 65535. 32768 es el 50 %: la
#   onda cuadrada mas eficiente para un piezo. Si se baja mucho, casi no suena.
# BUZZER_FREQ: frecuencia (Hz) del tono alto de la sirena. 1800 Hz es agudo.
# BUZZER_FREQ_ALT: frecuencia (Hz) del tono bajo. 1200 Hz. Alternar los dos crea
#   el efecto de sirena.
# BUZZER_SIREN_MS: cuanto dura cada tono de la sirena (ms). 300 ms.
# BUZZER_POLL_MS: cada cuanto revisa el buzzer si debe sonar, cuando esta en
#   silencio (ms). 200 ms. Mas bajo = mas CPU; mas alto = arranque mas lento.
# LCD_BOOT_MS: espera (ms) tras encender el LCD antes de hablarle. El HD44780
#   necesita ~50 ms para estabilizar su alimentacion.
# LCD_CMD_MS: espera (ms) despues de clear (0x01) y home (0x02), que son los
#   comandos lentos del HD44780 (~2 ms).
# LCD_NIBBLE_MS: espera (ms) entre los tres 0x30 de la secuencia de inicio.
# LCD_RS / LCD_EN / LCD_BL: bits del PCF8574 (ver conversion abajo).
#   LCD_RS = 0x01 = 0000 0001 = 1  -> P0, selecciona comando (0) o dato (1).
#   LCD_EN = 0x04 = 0000 0100 = 4  -> P2, pulso que copia el dato.
#   LCD_BL = 0x08 = 0000 1000 = 8  -> P3, luz de fondo encendida.
#   El bit P1 (0x02 = 0000 0010) es RW y no se usa: siempre se escribe.
#   Si se cambia un valor, el LCD recibe la senal en otro pin y muestra basura.
# LCD_COLS / LCD_ROWS: tamano del LCD: 16 columnas x 2 filas. Si se cambia por
#   un LCD 20x4, hay que ajustar tambien las direcciones DDRAM de las filas.
ADC_MAX = const(65535)           # ADC de 16 bits de la Pico
I2C_FREQ_HZ = const(100000)      # bus I2C del LCD
MS_PER_S = const(1000)
PWM_8BIT_SCALE = const(257)      # 8 bits -> 16 bits: 255 * 257 = 65535
LCD_PAGE_TICKS = const(4)        # cada 4 s cambia la pagina del LCD
SONAR_TIMEOUT_US = const(30000)  # ~5 m de alcance maximo
SONAR_CM_DIVISOR = const(58.0)   # us -> cm del HC-SR04
SONAR_SETTLE_US = const(2)       # bajo previo del TRIG
SONAR_TRIG_US = const(10)        # pulso de disparo

SERVO_FREQ_HZ = const(50)        # SG90: 50 Hz
SERVO_MIN_US = const(500)        # pulso para 0 grados
SERVO_MAX_US = const(2500)       # pulso para 180 grados
SERVO_PERIOD_US = const(20000)   # 1/50 Hz
SERVO_LOCK_DEG = const(90)       # conector trabado
SERVO_UNLOCK_DEG = const(0)      # conector libre

RGB_PWM_FREQ_HZ = const(1000)
LED_BLINK_MS = const(250)        # parpadeo del LED RGB

BUZZER_DUTY = const(32768)       # 50 % de ciclo
BUZZER_FREQ = const(1800)        # sirena: tono alto
BUZZER_FREQ_ALT = const(1200)    # sirena: tono bajo
BUZZER_SIREN_MS = const(300)     # duracion de cada tono
BUZZER_POLL_MS = const(200)      # espera cuando no suena
LCD_BOOT_MS = const(50)          # espera de arranque del HD44780
LCD_CMD_MS = const(2)            # espera de los comandos clear/home
LCD_NIBBLE_MS = const(5)         # espera de la secuencia de inicio
LCD_RS = const(0x01)             # P0: 0000 0001, 0=comando 1=dato
LCD_EN = const(0x04)             # P2: 0000 0100, pulso de enable
LCD_BL = const(0x08)             # P3: 0000 1000, 1=luz de fondo
# P1 (RW) no se usa: el LCD es solo escritura, RW queda en 0.
LCD_COLS = const(16)
LCD_ROWS = const(2)

# ---------------------------------------------------------------------------
# Tonos cortos que usa el controlador (app.py)
# ---------------------------------------------------------------------------
# Un "beep" es un tono de frecuencia y duracion fijas. Se usan para avisar sin
# mirar la pantalla: arranque (2 pitidos agudos), fin de sesion (1 grave),
# operacion aceptada (1 medio) y operacion rechazada (1 grave y largo).
#
# BEEP_START_HZ / BEEP_START_MS / BEEP_START_N: frecuencia (Hz), duracion de
#   cada pitido (ms) y cantidad de pitidos al empezar a cargar. 2400 Hz, 80 ms,
#   2 veces. Si se sube la frecuencia, el piezo puede no responder.
# BEEP_STOP_HZ / BEEP_STOP_MS: tono de fin de sesion. 1500 Hz, 150 ms.
# BEEP_OK_HZ / BEEP_OK_MS: confirmacion corta. 2000 Hz, 100 ms.
# BEEP_DENIED_HZ / BEEP_DENIED_MS: rechazo. 600 Hz, 300 ms (mas grave y largo,
#   para que se distinga de una confirmacion).
BEEP_START_HZ = const(2400)
BEEP_START_MS = const(80)
BEEP_START_N = const(2)
BEEP_STOP_HZ = const(1500)
BEEP_STOP_MS = const(150)
BEEP_OK_HZ = const(2000)
BEEP_OK_MS = const(100)
BEEP_DENIED_HZ = const(600)
BEEP_DENIED_MS = const(300)


# ---------------------------------------------------------------------------
# Almacenamiento local (flash)
# ---------------------------------------------------------------------------
# La flash de la Pico es como un cuaderno: conserva lo escrito aunque se corte
# la luz, pero se desgasta si se escribe demasiado. Por eso se escribe cada
# 10 s (LOG_S) y no en cada muestra.
#
# DATA_DIR: carpeta donde viven los archivos ("/data"). Rango: una ruta
#   absoluta que se pueda crear. Si se cambia, hay que crear la carpeta o el
#   primer arranque la crea solo.
# LOG_MAX_BYTES: tamano maximo del CSV antes de rotarlo (bytes). 24 * 1024 =
#   24576 bytes = 24 KiB. Rango 4..200 KiB. Al superarlo, lecturas.csv pasa a
#   lecturas.1.csv y se empieza uno nuevo (rotacion de un solo nivel).
# QUEUE_MAX_LINES: maximo de mensajes guardados sin conexion MQTT. Rango
#   10..1000; 200. Si se llena, los mensajes nuevos se descartan: es preferible
#   perder telemetria vieja antes que quedarse sin flash.
# LOG_KEEP_LINES: cuantas lineas del archivo de eventos se conservan al
#   recortarlo. Rango 20..1000; 100. Se conservan las mas recientes.
# DATA_CSV / DATA_CSV_OLD: nombres del CSV actual y del rotado.
# DATA_EVENTS: un JSON por linea (JSONL) con eventos y comandos.
# DATA_QUEUE: cola store-and-forward (mensajes pendientes de enviar).
# DATA_WALLET: la billetera de manillas (saldos y cobros pendientes); se
#   escribe en un temporal y se renombra, igual que DATA_STATE.
# DATA_STATE: contadores persistentes; se escribe en un temporal y se renombra
#   para que un corte no lo deje a medias.
# CSV_HEADER: cabecera del CSV con el nombre y la unidad de cada columna:
#   seq (contador), ts_ms (ms UNIX), iso (fecha ISO-8601), pv_kw (kW solares),
#   load_kw (kW demanda), charge_kw (kW al vehiculo), grid_kw (kW de red,
#   negativo = exporta), temp_c (grados C), hum_pct (% humedad), dist_cm (cm),
#   state (estado FSM) y session_kwh (kWh de la sesion). El \n final es el
#   salto de linea que separa la cabecera de la primera fila.
DATA_DIR = const("/data")
LOG_MAX_BYTES = const(24 * 1024)   # rotacion del CSV de lecturas
QUEUE_MAX_LINES = const(200)       # mensajes pendientes sin MQTT
LOG_KEEP_LINES = const(100)       # lineas que se conservan al rotar eventos
DATA_CSV = const("lecturas.csv")
DATA_CSV_OLD = const("lecturas.1.csv")
DATA_EVENTS = const("eventos.jsonl")
DATA_QUEUE = const("pendientes.jsonl")
DATA_STATE = const("estado.json")
DATA_WALLET = const("billetera.json")
CSV_HEADER = const("seq,ts_ms,iso,pv_kw,load_kw,charge_kw,grid_kw,temp_c,hum_pct,dist_cm,state,session_kwh\n")
