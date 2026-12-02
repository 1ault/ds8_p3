# Orquestador del nodo: arma los modulos y arranca las tareas.
#
# Responsabilidades repartidas:
#   inputs.py          pulsadores, antirrebote y eventos de la ISR
#   control.py         Timer -> sensores -> FSM -> actuadores -> LCD
#   commands.py        comandos MQTT, validacion y ACK
#   network_runner.py  WiFi, reloj, MQTT, cola offline y latido
#   tasks.py           tareas de fondo con registro de errores
#   app.py             publicacion, telemetria, estado y ensamblaje
#
# Las ISR solo anotan el evento y despiertan una tarea; el trabajo real ocurre
# en asyncio, fuera de la interrupcion.
#
# ---------------------------------------------------------------------------
# QUE ES ESTE ARCHIVO
# -------------------
# app.py es el punto donde se juntan todas las piezas del nodo. No mide, no
# decide el estado de carga y no habla MQTT byte a byte: crea cada objeto en el
# orden correcto, les pasa las dependencias y conserva el estado compartido.
#
# Lo que SI hace:
#   * arma storage, clock, microgrid, sensores, actuadores, red, tareas,
#     comandos, control, entradas y el runner de red;
#   * publica en MQTT (con cola si no hay red) y arma la telemetria;
#   * emite eventos de dominio, guarda estado y escribe la fila del CSV;
#   * arranca las tareas de fondo y el Timer de muestreo.
#
# Lo que NO hace: tocar pines (eso es sensors/actuators), calcular la FSM
# (microgrid) ni interpretar comandos (commands.py).
#
# app.py es el "bus de eventos" del firmware: los modulos de servicio no se
# conocen entre si; le piden cosas a la App y la App los conecta. Por eso casi
# todos los objetos reciben `self` (la App) en su constructor.
#
# ORDEN DE ARRANQUE (importa)
# ---------------------------
#   1. flash y estado persistente (para saber seq, boots y total_kwh);
#   2. reloj (marca de tiempo base);
#   3. ajustes y ChargePoint (la FSM necesita los ajustes);
#   4. sensores y actuadores (hardware);
#   5. red (WiFi y MQTT);
#   6. servicios que apuntan a la App (commands, control, inputs, network);
#   7. estado compartido y Timer.
# Si se cambia ese orden, un objeto puede quedar con una referencia None.
#
# ANALOGIA COTIDIANA
# ------------------
# app.py es el mayordomo de una casa inteligente. No cocina, no abre la puerta
# ni paga las cuentas: conoce a todos los que trabajan en la casa, les dice
# cuando empezar, anota lo que pasa en un cuaderno y, si el telefono no tiene
# senal, guarda los recados en un cajon para mandarlos despues. Los demas
# modulos son los especialistas; la App es quien los coordina y habla con el
# mundo exterior.
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - Orquestador: objeto que crea y coordina a los demas. Analogia: el director
#   de una orquesta; no toca un instrumento, marca el ritmo. Ejemplo: App.
# - Modulo: archivo .py con codigo reutilizable. Analogia: una caja de
#   herramientas. Ejemplo: `import json` trae la caja de JSON.
# - Import: orden de traer un modulo. Ejemplo: `from machine import I2C`.
# - Clase: molde que agrupa datos y metodos. Analogia: el plano de una casa.
#   Ejemplo: App (una sola instancia por arranque).
# - Objeto: instancia concreta de una clase. Ejemplo: `App()` en main.py.
# - Metodo: funcion que vive dentro de una clase y usa `self`. Ejemplo:
#   publish(), que publica un diccionario.
# - self: "este objeto". Analogia: decir "mi cuaderno" dentro de la App.
# - Atributo: dato guardado en un objeto. Ejemplo: self.mqtt, self.reading.
# - GPIO / pin: patita programable del chip, a 3.3 V. Ejemplo: GP2 es el rele.
# - I2C: bus de 2 cables (SDA datos, SCL reloj) con direcciones. Analogia: un
#   intercomunicador por departamento. El LCD vive en la direccion 0x27.
# - PWM: pulsos rapidos que simulan un voltaje intermedio; mueven el servo, el
#   LED y el buzzer. Ejemplo: servo a 50 Hz y LED a 1 kHz.
# - ADC: traduce un voltaje (0..3.3 V) a un entero (0..65535); lo usan el LDR
#   y el potenciometro.
# - LCD: pantalla de 16 columnas x 2 filas; muestra estado, potencia de la
#   sesion y balance de red.
# - tick: numero de vuelta del ciclo de control; sube 1 por segundo. Ejemplo:
#   tick=10 -> tick % LOG_S == 0 -> toca fila del CSV.
#
# - asyncio: sistema de MicroPython que permite muchas tareas "a la vez" sin
#   hilos: cada una avanza hasta un `await` y devuelve el turno a las demas.
#   Analogia: un mozo que atiende varias mesas mientras la cocina trabaja.
# - Bucle de eventos (event loop): el director que reparte el turno entre las
#   tareas. Lo crea `asyncio.run(App().run())` en main.py.
# - Corrutina: funcion marcada `async def` que puede pausarse en un `await`.
#   Analogia: una receta que se puede dejar a medias y retomar. Ejemplo:
#   App.run() y _safe_publish().
# - await: "espera esto sin bloquear el resto". Analogia: esperar el microondas
#   mientras se pica la cebolla. Ejemplo: `await self.control.run()`.
# - Tarea (Task): corrutina ya agendada por el bucle de eventos. Analogia: una
#   orden de trabajo puesta en la pizarra. Ejemplo: la tarea "led".
# - create_task: funcion de asyncio que convierte una corrutina en tarea y la
#   empieza a ejecutar. La usa TaskRunner por dentro.
# - TaskRunner: envoltorio de tasks.py que lanza tareas, les pone nombre y
#   registra sus errores. Sin el, un fallo en un beep se perderia en silencio.
# - Callback: funcion que se entrega para que otro la llame despues. Analogia:
#   dejar el numero de telefono para que te avisen. Ejemplo: el Timer llama a
#   control.on_timer() cada SAMPLE_MS.
# - Timer: periferico de hardware que dispara un callback cada periodo fijo.
#   Aqui: Timer() periodico cada 1000 ms (SAMPLE_MS). Analogia: el reloj
#   despertador que suena cada segundo.
# - ISR (interrupcion): codigo que el chip ejecuta al instante cuando cambia un
#   pin, interrumpiendo lo demas. Analogia: el timbre de la puerta. Aqui solo
#   anota el evento y despierta una tarea (inputs.py).
# - Flag: bandera que avisa "hay algo pendiente". ThreadSafeFlag permite avisar
#   desde una ISR a una tarea. Analogia: la luz de "mensaje nuevo".
#
# - JSON: texto con llaves y valores, legible por personas y programas.
#   Analogia: una ficha con campos rotulados. Ejemplo de telemetria:
#   {"v": 1, "device": "ev01", "seq": 7, "pv_kw": 4.87, ...}.
# - json.dumps: convierte un dict de Python en texto JSON. Un dict no se puede
#   mandar por MQTT: hay que serializarlo primero.
# - MQTT: protocolo de mensajes "publica y suscribete" sobre TCP. Analogia: un
#   tablero de anuncios por temas: quien se suscribe a un topico recibe lo que
#   alli se publica.
# - Broker: servidor MQTT que recibe y reparte los mensajes. Analogia: la
#   oficina de correos. Ejemplo: broker.hivemq.com:1883.
# - Topico: canal con nombre donde se publica. Analogia: el casillero rotulado.
#   Ejemplo: ds8/evcharge/ev01/telemetry.
# - QoS (calidad de servicio): cuanto se esfuerza MQTT en entregar.
#     QoS 0 = "a lo sumo una vez": se manda y se olvida; si se pierde, la
#             siguiente muestra lo reemplaza. Se usa para telemetria.
#     QoS 1 = "al menos una vez": el receptor confirma con PUBACK y el emisor
#             espera esa confirmacion; si no llega, el mensaje va a la cola.
#             Puede duplicar. Se usa para eventos, ACK e historial.
# - ACK / PUBACK: confirmacion de que el mensaje llego. Analogia: el "recibido"
#   firmado. En QoS 1, sin PUBACK el mensaje se considera fallido.
# - retain: marca MQTT que pide al broker guardar el ultimo mensaje y
#   entregarlo a quien se suscriba despues. Analogia: el cartel fijo en la
#   puerta. Aqui se usa en T_STATUS.
# - Store-and-forward: "guardar y reenviar". Si no hay WiFi/MQTT, el mensaje se
#   escribe en la cola de la flash y se manda al reconectar. Analogia: anotar
#   el recado en un papel cuando no hay senal.
# - Cola (queue): lista FIFO de mensajes pendientes en /data/pendientes.jsonl.
#   La maneja storage.LocalStore (enqueue/take_queue) y tiene un tope de
#   QUEUE_MAX_LINES = 200: si se llena, se descarta lo nuevo.
# - Seq: numero de secuencia entero que sube de uno en uno y se guarda en
#   flash. Ordena los mensajes aunque el reloj se corrija. Ejemplo: seq=7.
# - Timestamp: marca de tiempo. `ts_ms` son milisegundos UNIX (entero, UTC) y
#   `iso` es el mismo instante en texto ISO-8601. Ejemplo:
#   1796130607000 y "2026-12-01T13:10:07.000Z".
# - Flash: memoria que conserva datos sin energia. Analogia: un cuaderno.
#   Aqui guarda /data/estado.json, el CSV y la cola.
# - Estado atomico: se escribe en un archivo temporal y se renombra; un corte
#   de luz no deja el archivo a medias. Lo hace storage.save_state().
# - Telemetria: foto periodica del nodo (potencias, clima, estado, sesion).
#   Aqui se publica cada TELEMETRY_S = 5 s en T_TELEMETRY con QoS 0.
# - Evento de dominio: algo que cambio y merece registrarse (boot, state,
#   session_end, fault, estop...). Va a flash y a T_EVENTS con QoS 1.
# - FSM (maquina de estados finitos): modelo con estados y transiciones.
#   Analogia: un semaforo. Estados aqui: AVAILABLE, CONNECTED, CHARGING,
#   PAUSED y FAULT.
# - Snapshot: resumen inmutable del estado de la FSM en un instante. Lo
#   devuelve cp.snapshot() y lo usan la telemetria, el LCD y el CSV.
# - NTP: protocolo para preguntar la hora exacta por Internet. Analogia: llamar
#   al servicio horario. Ejemplo: NTP_HOST = "pool.ntp.org".
# - UTC: hora universal, sin zona horaria; Bogota esta en UTC-5. Los `iso` del
#   nodo van en UTC para que la nube no dependa del pais.
# - RTC: reloj interno del chip; sin bateria arranca en 2021 hasta que NTP lo
#   corrige. `Clock.synced` dice si ya se corrigio.
# - CSV: archivo de texto con valores separados por comas, una fila por linea.
#   Analogia: una planilla simple. Ejemplo: /data/lecturas.csv.
# - kW / kWh: potencia (energia por segundo) y energia. 7.4 kW durante 1 h son
#   7.4 kWh; el nodo acumula total_kwh y session_kwh.
# - Byte: grupo de 8 bits (0..255); bit: un 0 o un 1. MQTT manda bytes, por eso
#   el dict se serializa a texto JSON antes de publicar.
# - None: "sin valor". Analogia: un casillero vacio. Ejemplo: temp_c = None si
#   el DHT22 no responde, o ip = None si no hay WiFi.
#
# FORMATOS DE TEXTO (%)
# ---------------------
# Las cadenas con % son plantillas: cada %X se reemplaza por un valor.
#   %s      -> texto (str) o cualquier cosa convertida a texto. Ej: "CHARGING".
#   %d      -> entero en base 10. Ej: seq=7.
#   %.2f    -> numero con 2 decimales. Ej: 4.87 (potencia solar en kW).
#   %02X    -> entero en hexadecimal, MAYUSCULAS, minimo 2 digitos rellenando
#              con 0. Ej: 0x27 = 39 decimal = 0010 0111 binario, se muestra
#              "27"; 0x0A se muestra "0A".
#   %08x    -> entero en hexadecimal, minusculas, minimo 8 digitos con relleno
#              de 0. Ej: 0x00A1B2C3 se muestra "00a1b2c3".
# Hexadecimal es base 16: 0x27 = 2*16 + 7 = 39; 0xA = 10; 0xF = 15.
# Un entero de 32 bits necesita 8 digitos hex (32 / 4 = 8): por eso %08x.
# El detalle de cada especificador esta en docs/format_specifiers.md.
#
# IMPORTACIONES Y QUE APORTA CADA UNA
# -----------------------------------
#   json              serializa dicts a texto JSON (json.dumps).
#   machine           acceso al chip: reset_cause() para el evento boot.
#   machine.I2C/Pin/Timer  bus del LCD, pines y timer de muestreo.
#   config            unico lugar de pines, tiempos, topicos y limites (cfg.*).
#   microgrid         Settings y ChargePoint: logica pura de la microrred.
#   actuators         Contactor, ConnectorLock, StatusLed, Buzzer y Display.
#   clock             Clock: hora NTP/HTTP y marcas ts_ms + ISO-8601.
#   commands          CommandService: interpreta los comandos que llegan por MQTT.
#   control           ControlLoop: el ciclo Timer -> sensores -> FSM -> actuadores.
#   inputs            InputEvents: pulsadores con antirrebote e ISR.
#   mqtt_client       MqttClient: cliente MQTT 3.1.1 propio sobre asyncio.
#   net               Wifi: conexion y reconexion de la red.
#   network_runner    NetworkRunner: WiFi + reloj + MQTT + cola + latido.
#   sensors           SolarSensor, LoadSensor, ClimateSensor y VehicleSensor.
#   storage           LocalStore: CSV, eventos, cola y estado atomico en flash.
#   tasks             TaskRunner: tareas de fondo con registro de errores.
#   utils             log() y rand32() (consola y numero aleatorio de 32 bits).

# asyncio: la tarea del watchdog duerme con asyncio.sleep_ms.
import asyncio
# binascii: pasa la CA del broker de base64 (texto) a bytes DER.
import binascii
# json: convierte dict -> texto JSON antes de publicar.
import json
# time: ticks_ms/ticks_diff para saber si el bucle de control sigue vivo.
import time

# machine: reloj del chip (reset_cause) y perifericos (I2C, Pin, Timer).
import machine
from machine import I2C, Pin, Timer

import config as cfg
import microgrid
from actuators import Buzzer, ConnectorLock, Contactor, Display, StatusLed
from billetera import Billetera
from clock import Clock
from commands import CommandService
from control import ControlLoop, RfidService
from inputs import InputEvents
from mqtt_client import MqttClient
from net import Wifi
from network_runner import NetworkRunner
import rfid
from sensors import ClimateSensor, LoadSensor, SolarSensor, VehicleSensor
from storage import LocalStore
from tasks import TaskRunner
from utils import log, rand32


class App:
    # App es la raiz del firmware: un solo objeto que vive todo el arranque.
    #
    # Para que existe: reunir las dependencias que necesitan los demas modulos
    # (store, clock, settings, cp, sensores, actuadores, wifi, mqtt, tasks) y
    # ofrecer las operaciones transversales: publicar, emitir eventos, armar
    # telemetria, guardar estado y escribir el CSV.
    #
    # Se crea una sola vez en main.py con `App()` y se arranca con
    # `asyncio.run(App().run())`. Dos Apps serian dos Timers, dos clientes MQTT
    # y dos procesos escribiendo la misma flash.
    #
    # El constructor ya tiene efectos: crea /data si falta, configura pines y
    # PWM, escanea el bus I2C, escribe en el LCD y enciende el LED de arranque.

    # __init__: arma el nodo completo, en el orden que exige el hardware.
    #
    # Entradas: ninguna; todo sale de config.py y del estado en flash.
    # Salidas: ninguna; deja los atributos listos y devuelve el objeto App.
    # Efectos: imprime "arranque firmware 1.0.0 (ev01)", crea /data, inicializa
    #   pines, PWM, I2C, LCD, LED y crea el cliente MQTT (todavia sin conectar).
    # Errores: puede lanzar OSError si la flash no se puede crear o si un pin
    #   no existe; main.py lo captura, deja el rele abierto y reinicia.
    # Quien la usa: main.py (`App()`); las pruebas la construyen con mocks.
    def __init__(self):
        # Primer mensaje del nodo: version y nombre. %s = texto; el orden de la
        # tupla es (FIRMWARE_VERSION, DEVICE_ID) -> "arranque firmware 1.0.0
        # (ev01)".
        log("arranque firmware %s (%s)" % (cfg.FIRMWARE_VERSION, cfg.DEVICE_ID))

        # -- almacenamiento y estado persistente --
        # LocalStore abre (o crea) /data y prepara los cuatro archivos: CSV de
        # lecturas, eventos, cola de pendientes y estado.json. DATA_DIR "/data",
        # LOG_MAX_BYTES 24576 (24 KiB) y QUEUE_MAX_LINES 200 salen de config.
        self.store = LocalStore(cfg.DATA_DIR, cfg.LOG_MAX_BYTES, cfg.QUEUE_MAX_LINES)
        # load_state() devuelve el dict guardado o uno por defecto si el archivo
        # falta o esta corrupto (JSON invalido). Nunca lanza.
        self.persist = self.store.load_state()
        # Billetera: la copia local de las manillas y sus saldos, para cobrar
        # aunque no haya internet (ver billetera.py). Se lee de la flash.
        self.billetera = Billetera(cfg.DATA_DIR, log)
        # `boots` cuenta arranques: se lee, se suma 1 y se guardara en flash en
        # el proximo _save_state() (a los 10 s o al cambiar un ajuste). Un
        # numero que sube sin parar delata un bucle de reinicios.
        # get("boots", 0) devuelve 0 cuando la clave no existe (primer arranque).
        self.persist["boots"] = self.persist.get("boots", 0) + 1
        # Clock arranca con la hora del RTC (2021 si nunca se sincronizo); tras
        # el WiFi se corrige por NTP o por la cabecera HTTP Date.
        self.clock = Clock()
        # Watchdog de hardware: None hasta que run() lo arma (ver _vigilar).
        self.wdt = None

        # -- logica de la microrred --
        # Settings.from_dict valida los ajustes guardados (mode, grid_limit_kw,
        # dr_limit_kw). Si el JSON trae basura, cae en los valores de fabrica:
        # GRID_LIMIT_KW = 9.0, CHARGER_MAX_KW = 7.4, DEFAULT_MODE = "normal".
        self.settings = microgrid.Settings.from_dict(cfg, self.persist.get("settings"))
        # ChargePoint es la FSM pura: no toca hardware ni red, solo calcula.
        self.cp = microgrid.ChargePoint(self.settings)
        # Contadores persistentes: energia total (kWh) y numero de sesion. Se
        # restauran de flash para no perder la cuenta al reiniciar; los default
        # 0.0 y 0 cubren el primer arranque.
        self.cp.total_kwh = self.persist.get("total_kwh", 0.0)
        self.cp.session_id = self.persist.get("session_id", 0)

        # -- sensores --
        # Cada sensor recibe su pin y su escala maxima:
        #   solar   LDR en GP26 (ADC0) escalado a PV_MAX_KW = 6.0 kW.
        #   load    potenciometro en GP27 (ADC1) escalado a LOAD_MAX_KW = 10.0 kW.
        #   climate DHT22 en GP28, con DHT_MIN_S = 2 s entre lecturas.
        #   vehicle HC-SR04 con TRIG en GP17 y ECHO en GP16; se considera
        #           "vehiculo presente" por debajo de VEHICLE_DIST_CM = 60.0 cm.
        # Crear el sensor no mide: la primera lectura ocurre en control.run().
        self.solar = SolarSensor(cfg.PIN_LDR, cfg.PV_MAX_KW)
        self.load = LoadSensor(cfg.PIN_POT, cfg.LOAD_MAX_KW)
        self.climate = ClimateSensor(cfg.PIN_DHT, cfg.DHT_MIN_S)
        self.vehicle = VehicleSensor(cfg.PIN_TRIG, cfg.PIN_ECHO, cfg.VEHICLE_DIST_CM)

        # -- actuadores --
        # Contactor: rele en GP2; arranca abierto (value=0) por seguridad.
        # ConnectorLock: servo en GP3 a 50 Hz; al crearse queda libre (0 grados).
        # StatusLed: RGB de catodo comun en GP22 (rojo), GP21 (verde), GP20 (azul).
        # Buzzer: piezo pasivo en GP6; no suena hasta que se le pide un tono.
        self.relay = Contactor(cfg.PIN_RELAY)
        self.lock = ConnectorLock(cfg.PIN_SERVO)
        self.led = StatusLed(cfg.PIN_RGB_R, cfg.PIN_RGB_G, cfg.PIN_RGB_B)
        self.buzzer = Buzzer(cfg.PIN_BUZZER)
        # I2C0 del LCD: SDA=GP4, SCL=GP5 y 100 kHz (I2C_FREQ_HZ). La mochila
        # PCF8574 responde en la direccion 0x27 (LCD_ADDR).
        # Display comprueba con i2c.scan() que el LCD exista; si no esta, deja
        # lcd=None y el nodo sigue funcionando sin pantalla.
        i2c = I2C(0, sda=Pin(cfg.PIN_I2C_SDA), scl=Pin(cfg.PIN_I2C_SCL),
                  freq=cfg.I2C_FREQ_HZ)
        self.display = Display(i2c, cfg.LCD_ADDR)
        # Formato: %s = texto; 0x%02X = hexadecimal MAYUSCULA con 2 digitos
        # y relleno de 0. Ejemplo: 0x27.
        # Condicional en una linea (`A if condicion else B`): si display.ok()
        # es True el mensaje interior es "listo en 0x27"; si no, "no
        # encontrado". El %s exterior recibe ese texto ya armado.
        log("LCD %s" % ("listo en 0x%02X" % cfg.LCD_ADDR
                        if self.display.ok() else "no encontrado"))
        # Primer color del LED ("BOOT", el que define actuators.COLORES) y
        # cartel de bienvenida: el LCD es lo primero que ve quien no tiene
        # consola. "fw " + "1.0.0" = "fw 1.0.0".
        self.led.show("BOOT")
        self.display.text("EV SmartCharge", "fw " + cfg.FIRMWARE_VERSION)

        # -- red --
        # Wifi guarda SSID, clave y timeout (45 s) y expone conectar(),
        # conectado() e ip(). Aqui todavia NO se conecta: main.py ya lo intento
        # antes de crear la App y, si hace falta, network_runner reconecta con
        # backoff.
        self.wifi = Wifi(cfg.WIFI_SSID, cfg.WIFI_PASSWORD, cfg.WIFI_TIMEOUT_S, log)
        # client_id: %s = device (ev01); %08x = 8 digitos hex minuscula,
        # rellenos con 0. Ejemplo: ds8-ev01-00a1b2c3.
        # rand32() aporta un entero seudoaleatorio de 32 bits para que dos nodos
        # con el mismo DEVICE_ID no choquen en el broker.
        # keepalive 30 s (PINGREQ), timeout de ACK 5.0 s y credenciales vacias
        # para el broker publico de pruebas.
        # TLS: la CA va en config.py como texto base64; aqui se pasa a bytes
        # (DER) una sola vez, que es lo que pide el modulo ssl.
        self.mqtt = MqttClient(cfg.MQTT_HOST, cfg.MQTT_PORT,
                               client_id="ds8-%s-%08x" % (cfg.DEVICE_ID, rand32()),
                               keepalive=cfg.MQTT_KEEPALIVE_S,
                               timeout_ack_s=cfg.MQTT_ACK_TIMEOUT_S,
                               tls=cfg.MQTT_TLS,
                               ca=binascii.a2b_base64(cfg.MQTT_CA) if cfg.MQTT_TLS else None,
                               usuario=cfg.MQTT_USER, clave=cfg.MQTT_PASSWORD, log=log)
        # Modo hibrido: brokers en orden de preferencia, como tuplas
        # (nombre, host, puerto, tls, CA en DER, intentos). network_runner
        # los prueba de arriba abajo y usa el primero que conteste.
        self.brokers = []
        # Hay CA del broker local en secretos.py: el backend local va primero.
        if cfg.MQTT_CA_LOCAL:
            self.brokers.append(("local", cfg.MQTT_LOCAL_HOST, cfg.MQTT_LOCAL_PORT, True,
                                 binascii.a2b_base64(cfg.MQTT_CA_LOCAL),
                                 cfg.MQTT_LOCAL_ATTEMPTS))
        # HiveMQ siempre queda como respaldo (o como unico broker).
        self.brokers.append(("nube", cfg.MQTT_HOST, cfg.MQTT_PORT, cfg.MQTT_TLS,
                             self.mqtt.ca, cfg.MQTT_CONNECT_ATTEMPTS))
        # Nombre del broker en uso ("local" o "nube"); va en el status.
        self.broker = ""

        # -- tareas y servicios --
        # TaskRunner lanza corrutinas de fondo y loguea sus fallos.
        self.tasks = TaskRunner(log)
        # CommandService se engancha al cliente: cada PUBLISH que llegue a
        # T_CMD llamara a commands.on_mqtt_message(topico, payload, qos, retain).
        self.commands = CommandService(self)
        self.mqtt.on_message = self.commands.on_mqtt_message
        # ControlLoop lee sensores y mueve la FSM cuando el Timer lo despierta.
        self.control = ControlLoop(self)
        # InputEvents instala las ISR de los pulsadores GP19 (emergencia) y
        # GP18 (sesion).
        self.inputs = InputEvents(self)
        # NetworkRunner conecta WiFi/MQTT, sincroniza el reloj y reenvia la cola.
        self.network = NetworkRunner(self)
        # RFID: lector MFRC522 por SPI1 (GP10/GP11/GP8, CS GP13, RST GP9). Si el
        # lector no se puede crear (pines invalidos, placa sin lector), el nodo
        # sigue funcionando sin RFID: `lector` queda en None y la tarea termina.
        try:
            lector = rfid.crear(cfg)
            log("RFID listo (version 0x%02X)" % lector.version())
        # Cualquier fallo al crear el lector deja el nodo sin RFID, no caido.
        except Exception as exc:  # noqa: BLE001
            lector = None
            log("RFID no disponible: %s" % exc)
        self.rfid = RfidService(self, lector)
        # session_uid / session_idtag: manilla que abrio la sesion en curso.
        # Las escribe RfidService al iniciar y emit_event las agrega (y borra)
        # en el evento session_end. Si la sesion la abrio el boton o un
        # comando, quedan en None y el backend no cobra a nadie.
        self.session_uid = None
        self.session_idtag = None

        # -- estado compartido y timer de muestreo --
        # reading: ultima lectura de sensores; la escribe control.run() y la
        # leen commands.py (temp_c) e inputs.py (reset de falla). Empieza vacio.
        self.reading = {}
        # last_telemetry: ultimo dict publicado; sirve para diagnostico local.
        self.last_telemetry = {}
        # Timer(): periferico de hardware, todavia sin arrancar. Se inicializa
        # en run() con period=SAMPLE_MS (1000 ms) y mode=PERIODIC.
        self.timer = Timer()

    # ---------------------------------------------------------- publicacion
    # _stamp: sella un payload con el "sobre" comun de todo mensaje del nodo.
    #
    # Entradas: payload (dict) con los datos propios del mensaje; se modifica
    #   en el lugar y se devuelve.
    # Salidas: el mismo dict con v, device, seq, ts_ms, iso y synced agregados.
    # Efectos: sube self.persist["seq"] en RAM (se persiste en el proximo
    #   _save_state()).
    # Errores: ninguno; clock.now() siempre devuelve una tupla (ts, iso).
    # Quien la usa: emit_event, _telemetry y commands.py (para el ACK).
    # Ejemplo: _stamp({"type": "boot"}) agrega v=1, device="ev01", seq=7,
    #   ts_ms=1796130003000, iso="2026-12-01T13:00:03.000Z", synced=True.
    def _stamp(self, payload):
        # seq: contador que solo sube. Persistido en estado.json, ordena los
        # mensajes aunque el reloj se corrija hacia atras tras un NTP.
        self.persist["seq"] = self.persist.get("seq", 0) + 1
        # now() devuelve DOS valores: ts en ms UNIX (entero) e iso en texto.
        ts, iso = self.clock.now()
        # Campos del sobre. v=1 es la version de protocolo (igual que
        # cfg.PROTOCOL_VERSION); device identifica el nodo; synced dice si el
        # reloj vino de NTP/HTTP o sigue en la hora del RTC.
        payload["v"] = 1
        payload["device"] = cfg.DEVICE_ID
        payload["seq"] = self.persist["seq"]
        payload["ts_ms"] = ts
        payload["iso"] = iso
        payload["synced"] = self.clock.synced
        return payload

    # publish: punto unico de salida hacia MQTT, con respaldo en flash.
    #
    # Entradas: topic (str, ej. "ds8/evcharge/ev01/telemetry"); payload (dict)
    #   que se serializa con json.dumps; qos (0 telemetria, 1 eventos/ACK);
    #   retain (False normal, True estado); queue (True guarda si no se puede).
    # Salidas: ninguna (no informa si se publico).
    # Efectos: lanza una tarea _safe_publish o escribe en la cola de flash.
    # Errores: no lanza; los fallos de red se manejan dentro de la tarea.
    # Quien la usa: emit_event, _publish_telemetry y commands.py.
    # Ejemplo: publish(cfg.T_TELEMETRY, t, qos=0).
    def publish(self, topic, payload, qos=0, retain=False, queue=True):
        # Publica si hay broker; si no, guarda en la cola local.
        # json.dumps: dict -> texto JSON de una linea. MQTT transporta bytes,
        # no objetos de Python.
        datos = json.dumps(payload)
        # Si el cliente esta conectado se publica en segundo plano (no se
        # bloquea el Timer). Si no hay broker y queue=True, el mensaje va a
        # /data/pendientes.jsonl para reenviarlo al reconectar.
        if self.mqtt.conectado:
            self.tasks.run(self._safe_publish(topic, datos, qos, retain, queue),
                           "publicar")
        # Sin conexion: store-and-forward. queue=False significa "esto es
        # telemetria vieja, no vale la pena guardarla".
        elif queue:
            self.store.enqueue(topic, datos)

    # _safe_publish: corrutina que publica y, si falla, guarda en la cola.
    #
    # Entradas: topic, datos (texto JSON ya serializado), qos, retain y queue.
    # Salidas: ninguna (la tarea se descarta al terminar).
    # Efectos: escribe en el socket MQTT o en la flash; loguea el fallo.
    # Errores: captura Exception (red caida, timeout de PUBACK, OSError) para
    #   que un fallo de publicacion no tumbe la tarea ni el nodo.
    # Quien la usa: publish() a traves de TaskRunner.
    # Ejemplo: await _safe_publish(T_EVENTS, '{"type":"boot"}', 1, False, True).
    async def _safe_publish(self, topic, datos, qos, retain, queue):
        # Se intenta publicar. publicar() lanza ConnectionError si no hay socket
        # y devuelve False si QoS>0 y no llega el PUBACK dentro de
        # MQTT_ACK_TIMEOUT_S (5 s).
        try:
            ok = await self.mqtt.publicar(topic, datos, qos, retain)
            # False = QoS 1 sin confirmacion: se guarda para reintentar. En
            # QoS 0 publicar() siempre devuelve True.
            if not ok and queue:
                self.store.enqueue(topic, datos)
        # Cualquier fallo de red se registra y, si el mensaje era recuperable,
        # va a la cola. `# noqa: BLE001` solo silencia al linter.
        except Exception as exc:  # noqa: BLE001
            log("publicacion fallida (%s); a la cola" % exc)
            # Mismo criterio: la telemetria (queue=False) se descarta; eventos
            # y ACK se guardan para el proximo flush_queue().
            if queue:
                self.store.enqueue(topic, datos)

    # emit_event: registra un evento de dominio en los tres destinos.
    #
    # Entradas: tipo (str, ej. "boot", "state", "session_end"); datos (dict o
    #   None, ej. {"fw": "1.0.0"}); nivel ("info", "warning" o "critical").
    # Salidas: ninguna.
    # Efectos: 1) sella con _stamp; 2) escribe una linea en eventos.jsonl;
    #   3) publica en T_EVENTS con QoS 1 (se guarda si no hay red);
    #   4) imprime "evento <tipo> <json>" en consola.
    # Errores: no lanza; log_event y publish ya absorben sus fallos.
    # Quien la usa: control.py (state, session_end, fault...), inputs.py,
    #   commands.py y run() al arrancar.
    # Ejemplo: emit_event("state", {"from": "CONNECTED", "to": "CHARGING"}).
    def emit_event(self, tipo, datos=None, nivel="info"):
        # Todos los caminos que cierran una sesion (FSM, boton, stop, estop)
        # pasan por aqui con "session_end". Es el unico punto donde se agrega
        # quien pago (uid e idtag) y se olvida la manilla para la proxima.
        if tipo == "session_end" and isinstance(datos, dict):
            datos["uid"] = self.session_uid
            datos["idtag"] = self.session_idtag
            # Si la pago una manilla, la Pico la cobra en su billetera y manda
            # el id del pago y el saldo que le queda. El backend usa ese id
            # para no cobrar dos veces y para confirmarle el cobro.
            if self.session_uid:
                pago, restante = self.billetera.cobrar(self.session_uid,
                                                       datos.get("cost", 0) or 0)
                datos["pago"] = pago
                datos["saldo_restante"] = restante
            self.session_uid = None
            self.session_idtag = None
        # Evento de dominio: flash + MQTT (QoS 1) + consola.
        # Se sella ANTES de guardar para que flash y nube lleven el mismo seq.
        reg = self._stamp({"type": tipo, "level": nivel, "data": datos or {}})
        # "datos or {}": si datos es None se manda un dict vacio, porque la nube
        # espera un objeto JSON y `null` romperia el contrato.
        self.store.log_event(reg)
        # QoS 1: el evento no se pierde aunque el broker tarde; si no hay
        # conexion, publish lo deja en la cola (queue=True por defecto).
        self.publish(cfg.T_EVENTS, reg, qos=1)
        # Eco por consola para depurar en Wokwi sin panel.
        log("evento %s %s" % (tipo, json.dumps(datos or {})))

    # ------------------------------------------------------------ telemetria
    # _telemetry: arma el diccionario de telemetria (no lo publica).
    #
    # Entradas: r (dict de sensores de control._read_sensors: pv_kw, load_kw,
    #   temp_c, hum_pct, dist_cm, vehicle, ldr_raw, pot_raw); snap (dict de
    #   cp.snapshot(): state, charge_kw, grid_kw, session...).
    # Salidas: dict sellado con _stamp, listo para json.dumps.
    # Efectos: sube seq; no toca hardware ni red.
    # Errores: KeyError si r o snap no traen las claves esperadas (no ocurre
    #   cuando lo llama control.run()).
    # Quien la usa: _publish_telemetry().
    # Ejemplo: _telemetry(r, snap) -> {"pv_kw": 4.87, ..., "seq": 10, ...}.
    def _telemetry(self, r, snap):
        # Se arma un dict nuevo (t) para no alterar r/snap y para publicar solo
        # lo que interesa. Primero las 6 claves de sensores.
        t = {}
        # Cada vuelta copia una clave de la lectura; el for evita seis
        # asignaciones repetidas y mantiene el mismo orden.
        for k in ("pv_kw", "load_kw", "temp_c", "hum_pct", "dist_cm", "vehicle"):
            t[k] = r[k]
        # Ahora las 12 claves del snapshot de la FSM (estado, potencias, sesion,
        # energia total, modo, sobrecarga y falla).
        for k in ("state", "state_code", "charge_kw", "grid_kw", "limit_reason",
                  "session", "session_kwh", "session_s", "total_kwh", "mode",
                  "overload", "fault"):
            t[k] = snap[k]
        # Hardware y red: rele (True = cerrado), conector trabado, limites y
        # version. bool(self.lock.locked) convierte None/True/False a booleano,
        # porque locked vale None antes del primer set() y el JSON debe llevar
        # true/false siempre.
        t["relay"] = self.relay.closed
        t["locked"] = bool(self.lock.locked)
        t["grid_limit_kw"] = self.settings.grid_limit_kw
        t["dr_limit_kw"] = self.settings.dr_limit_kw
        # Tarifa vigente (USD por kWh): la misma con la que se calcula el costo
        # de la sesion. El panel la muestra en vivo junto al costo acumulado.
        t["tariff"] = self.settings.tariff
        # Version (ms) de la lista de manillas que tiene la Pico y cuantos
        # cobros esperan confirmacion. El panel compara la version con la
        # ultima que publico el backend para saber si esta al dia.
        t["wallet_ts"] = self.billetera.ts
        t["wallet_pend"] = len(self.billetera.pendientes)
        # Condicional en linea: si hay WiFi se manda la IP (ej. "10.13.37.2");
        # si no, None. Un None en JSON es "null" y el panel lo muestra vacio.
        t["ip"] = self.wifi.ip() if self.wifi.conectado() else None
        # queue: cuantos mensajes esperan en la cola de flash; si crece sin
        # bajar, hay un problema de red.
        t["queue"] = self.store.queue_len()
        t["fw"] = cfg.FIRMWARE_VERSION
        return self._stamp(t)

    # _publish_telemetry: arma, recuerda y publica la telemetria; ademas la
    # imprime en consola con formato fijo.
    #
    # Entradas: r y snap (los mismos de _telemetry).
    # Salidas: ninguna.
    # Efectos: actualiza self.last_telemetry, sube seq y publica en T_TELEMETRY.
    #   `queue=self.control.tick % cfg.LOG_S == 0` decide si se guarda cuando
    #   no hay red: se guarda cuando tick es multiplo de 10, o sea una de cada
    #   dos muestras de telemetria (cada 10 s), para no llenar la cola con
    #   datos repetidos.
    # Errores: no lanza; publish absorbe.
    # Quien la usa: control.run() cuando tick % TELEMETRY_S == 0 (cada 5 s).
    # Ejemplo: _publish_telemetry(r, snap) con tick=20 guarda en cola (20%10=0).
    def _publish_telemetry(self, r, snap):
        # Primero se arma y se recuerda; luego se publica.
        t = self._telemetry(r, snap)
        self.last_telemetry = t
        # QoS 0: si se pierde, la siguiente muestra en 5 s la reemplaza.
        self.publish(cfg.T_TELEMETRY, t, qos=0,
                     queue=self.control.tick % cfg.LOG_S == 0)
        # Specifiers de este log:
        #   seq=%d       entero
        #   %s           texto (estado)
        #   pv=%.2f ...  float con 2 decimales
        #   T=%s dist=%s texto o None (si el sensor fallo)
        # Ejemplo real: "tele seq=10 CHARGING pv=4.87 load=3.42 ev=7.40
        # red=5.95 T=31.5 dist=42.0".
        log("tele seq=%d %s pv=%.2f load=%.2f ev=%.2f red=%.2f T=%s dist=%s" % (
            t["seq"], t["state"], t["pv_kw"], t["load_kw"], t["charge_kw"],
            t["grid_kw"], t["temp_c"], t["dist_cm"]))

    # _save_state: vuelca a flash el estado que debe sobrevivir a un reinicio.
    #
    # Entradas: ninguna (lee self.persist, self.cp y self.settings).
    # Salidas: ninguna (no devuelve el bool de save_state).
    # Efectos: escribe /data/estado.json de forma atomica (tmp + rename).
    #   Guarda total_kwh redondeado a 4 decimales, el id de sesion y solo los
    #   ajustes que el usuario puede cambiar (mode, grid_limit_kw, dr_limit_kw).
    # Errores: si la flash falla, LocalStore cuenta el error y devuelve False;
    #   el nodo sigue con el estado en RAM.
    # Quien la usa: _log_local() cada LOG_S y commands.py tras set_mode,
    #   set_limit y demand_response.
    # Ejemplo: total_kwh = 41.8546 -> "total_kwh": 41.8546.
    def _save_state(self):
        # Estado atomico: contadores, sesion y ajustes elegidos por comando.
        # round(x, 4): 4 decimales = 0.1 Wh de resolucion, suficiente para el
        # total y evita guardar 3.4567000000000003 por el error de los float.
        self.persist["total_kwh"] = round(self.cp.total_kwh, 4)
        # session_id permite seguir numerando sesiones tras reiniciar.
        self.persist["session_id"] = self.cp.session_id
        # persist_dict() devuelve SOLO mode, grid_limit_kw y dr_limit_kw: los
        # valores de fabrica se releen de config.py, no se duplican en flash.
        self.persist["settings"] = self.settings.persist_dict()
        # save_state escribe estado.json.tmp y lo renombra: o queda el archivo
        # viejo completo o el nuevo completo, nunca uno a medias.
        self.store.save_state(self.persist)

    # _log_local: agrega una fila al CSV de flash y guarda el estado.
    #
    # Entradas: r (sensores) y snap (snapshot de la FSM).
    # Salidas: ninguna.
    # Efectos: abre /data/lecturas.csv en modo append, escribe 12 columnas
    #   (seq, ts_ms, iso, 4 potencias, clima, distancia, estado y kWh) y llama
    #   _save_state(). Si el CSV supera 24 KiB, storage lo rota a lecturas.1.csv.
    # Errores: no lanza; append_reading devuelve False y suma a store.errors.
    # Quien la usa: control.run() cada LOG_S = 10 s.
    # Ejemplo de fila: 11,1796130013000,2026-12-01T13:00:13.000Z,4.87,...
    def _log_local(self, r, snap):
        # Marca de tiempo propia: la fila y su ISO deben ser del mismo instante;
        # por eso se pide una sola vez y se reutiliza.
        ts, iso = self.clock.now()
        # Las claves coinciden con CSV_HEADER de config. temp/hum/dist pueden
        # ser None; storage los escribe como "None" (%s) sin romper la fila.
        fila = {"seq": self.persist.get("seq", 0), "ts_ms": ts, "iso": iso,
                "pv_kw": r["pv_kw"], "load_kw": r["load_kw"],
                "charge_kw": snap["charge_kw"], "grid_kw": snap["grid_kw"],
                "temp_c": r["temp_c"], "hum_pct": r["hum_pct"],
                "dist_cm": r["dist_cm"], "state": snap["state"],
                "session_kwh": snap["session_kwh"]}
        # append: una linea por muestra; el header se escribe solo al crear el
        # archivo (storage lo comprueba antes de abrir).
        self.store.append_reading(fila)
        # Persistir contadores en la misma pasada: si hay corte, la energia
        # total no retrocede mas de un ciclo (10 s).
        self._save_state()

    # ------------------------------------------------------------- arranque
    # run: arranca el nodo y se queda atendiendo el control para siempre.
    #
    # Entradas: ninguna.
    # Salidas: no retorna; solo termina si el bucle de control falla o si el
    #   usuario detiene el programa (KeyboardInterrupt en main.py).
    # Efectos: sincroniza el reloj si hay WiFi, emite el evento boot, inicializa
    #   el Timer de 1000 ms y lanza 5 tareas de fondo (led, buzzer, entradas,
    #   red y latido); al final corre el bucle de control en primer plano.
    # Errores: si sync_any falla se sigue sin hora exacta; si una tarea falla,
    #   TaskRunner lo registra y las demas siguen.
    # Quien la usa: main.py, dentro de asyncio.run().
    # Ejemplo: asyncio.run(App().run()).
    # alimentar: avisa al watchdog que el nodo sigue vivo.
    # Entradas: ninguna. Salidas: ninguna.
    # Efectos: reinicia la cuenta regresiva de WDT_TIMEOUT_MS (8 s).
    # Quien la usa: _vigilar() cada segundo y Clock antes de cada intento de
    #   sincronizacion (que bloquea).
    def alimentar(self):
        # Sin watchdog armado (arranque o placa sin WDT) no hay nada que hacer.
        if self.wdt is not None:
            self.wdt.feed()

    # _vigilar: tarea que alimenta al watchdog, pero solo si el bucle de
    # control dio una vuelta hace menos de WDT_STALL_MS (5 s).
    # Por que asi: si solo se alimentara "cada segundo", un bucle de control
    #   trabado (sensores colgados, FSM que no avanza) no se notaria mientras
    #   el resto de las tareas siga girando. Asi, si el control se cuelga, se
    #   deja de alimentar y a los 8 s el chip se reinicia solo; al volver, el
    #   evento "boot" trae reset_cause para que la nube lo vea.
    # Entradas: ninguna. Salidas: no termina nunca.
    async def _vigilar(self):
        # Bucle infinito: el watchdog se vigila toda la vida del nodo.
        while True:
            quieto = time.ticks_diff(time.ticks_ms(), self.control.ultima_vuelta)
            # Control vivo: se alimenta. Si lleva 5 s quieto, no se alimenta
            # y a los 8 s el chip se reinicia solo.
            if quieto < cfg.WDT_STALL_MS:
                self.wdt.feed()
            await asyncio.sleep_ms(1000)

    async def run(self):
        # Si ya hay WiFi, se intenta NTP y luego HTTP (sync_any). Es el unico
        # momento en que la App sincroniza; network_runner lo reintenta despues.
        if self.wifi.conectado() and self.clock.sync_any(cfg.NTP_HOST):
            # Fuente ("ntp" o "http") y hora ISO para dejar rastro en consola.
            log("reloj sincronizado (%s): %s" % (self.clock.source, self.clock.now()[1]))
        # Evento de dominio "boot" con version, numero de arranque y causa del
        # reset: machine.reset_cause() distingue apagado, watchdog, error...
        # Asi la nube ve un reinicio en bucle aunque no haya consola.
        self.emit_event("boot", {"fw": cfg.FIRMWARE_VERSION,
                                 "boots": self.persist["boots"],
                                 "reset_cause": machine.reset_cause()})
        # Timer de hardware PERIODIC: cada SAMPLE_MS (1000 ms) llama a
        # control.on_timer, que solo levanta un flag. El trabajo pesado lo hace
        # la tarea de control, fuera de la interrupcion.
        self.timer.init(period=cfg.SAMPLE_MS, mode=Timer.PERIODIC,
                        callback=self.control.on_timer)
        # Watchdog: se arma recien aqui, despues del WiFi inicial y del primer
        # NTP, que bloquean mas de 8 s. Una vez armado ya no se puede apagar
        # (salvo main.py al detener el programa a mano).
        # Se puede apagar en config.py (por ejemplo, para depurar en el REPL).
        if cfg.WDT_ENABLED:
            # machine.WDT puede no existir en otra placa: no es motivo para
            # no arrancar.
            try:
                self.wdt = machine.WDT(timeout=cfg.WDT_TIMEOUT_MS)
                self.clock.alimentar = self.alimentar
                self.tasks.run(self._vigilar(), "watchdog")
                log("watchdog armado (%d ms)" % cfg.WDT_TIMEOUT_MS)
            # Sin watchdog el nodo funciona igual; solo se avisa.
            except Exception as exc:  # noqa: BLE001 - placa sin watchdog
                log("watchdog no disponible: %s" % exc)
        # Tareas de fondo: cada una queda registrada por TaskRunner. El LED
        # parpadea, el buzzer hace la sirena, las entradas atienden pulsadores,
        # la red conecta MQTT y el latido imprime diagnostico cada 30 s.
        self.tasks.run(self.led.run(), "led")
        self.tasks.run(self.buzzer.run(), "buzzer")
        self.tasks.run(self.inputs.run(), "entradas")
        self.tasks.run(self.network.run(), "red")
        self.tasks.run(self.network.heartbeat(), "latido")
        # Sondeo del lector RFID cada RFID_POLL_MS, fuera de cualquier ISR.
        self.tasks.run(self.rfid.run(), "rfid")
        # El bucle de control se espera en primer plano: es el que mantiene
        # vivo el bucle de eventos. Si termina, termina la App.
        await self.control.run()
