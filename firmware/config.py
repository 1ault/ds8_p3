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

# `micropython` es un modulo propio de la placa; en CPython no existe.
# El try permite correr las pruebas en la PC y el type: ignore silencia a
# Pylance, que analiza con CPython.
try:
    from micropython import const  # type: ignore
except ImportError:
    def const(valor):
        return valor


# ---------------------------------------------------------------------------
# Identidad del dispositivo
# ---------------------------------------------------------------------------
FIRMWARE_VERSION = const("1.0.0")
DEVICE_ID = const("ev01")
PROTOCOL_VERSION = const(1)


# ---------------------------------------------------------------------------
# Red WiFi del simulador
# ---------------------------------------------------------------------------
# Wokwi-GUEST no lleva contrasena y da salida real a Internet. En una placa
# fisica se cambia por el WiFi real.
WIFI_SSID = const("Wokwi-GUEST")
WIFI_PASSWORD = const("")
WIFI_TIMEOUT_S = const(45)
WIFI_CONNECT_POLL_S = const(0.5)   # espera entre intentos bloqueantes
WIFI_STATUS_POLL_S = const(0.25)   # espera entre consultas de estado
WIFI_BLOCK_TIMEOUT_S = const(30)   # conexion inicial bloqueante


# ---------------------------------------------------------------------------
# Broker MQTT
# ---------------------------------------------------------------------------
# Broker publico de HiveMQ. Para produccion: host propio, TLS 8883 y
# credenciales; el cliente actual no usa TLS.
MQTT_HOST = const("broker.hivemq.com")
MQTT_PORT = const(1883)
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


# ---------------------------------------------------------------------------
# Topicos: <prefijo>/<dispositivo>/<canal>
# ---------------------------------------------------------------------------
# Se arman concatenando en tiempo de ejecucion: no pueden ir dentro de const()
# porque sumar cadenas no es una constante para MicroPython.
TOPIC_PREFIX = const("ds8/evcharge")
T_TELEMETRY = TOPIC_PREFIX + "/" + DEVICE_ID + "/telemetry"   # nodo -> nube, QoS 0
T_EVENTS = TOPIC_PREFIX + "/" + DEVICE_ID + "/events"         # nodo -> nube, QoS 1
T_STATUS = TOPIC_PREFIX + "/" + DEVICE_ID + "/status"         # retenido, Last Will
T_ACK = TOPIC_PREFIX + "/" + DEVICE_ID + "/ack"               # respuesta a comandos
T_HISTORY = TOPIC_PREFIX + "/" + DEVICE_ID + "/history"       # historial de flash
T_CMD = TOPIC_PREFIX + "/" + DEVICE_ID + "/cmd"               # nube -> nodo, QoS 1


# ---------------------------------------------------------------------------
# Reloj
# ---------------------------------------------------------------------------
# NTP es la primera opcion; si la red bloquea UDP/123 se usa la cabecera HTTP
# `Date` de un sitio conocido (precision de 1 s).
NTP_HOST = const("pool.ntp.org")
NTP_HOST_ALT = const("time.google.com")
HTTP_TIME_HOST = const("www.google.com")
HTTP_TIME_TIMEOUT_S = const(8)


# ---------------------------------------------------------------------------
# Pines de la Pico W
# ---------------------------------------------------------------------------
# La Pico va insertada en el breadboard (columnas 22-41) y estos pines no
# cambian entre Wokwi y la placa fisica.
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
LCD_ADDR = const(0x27)


# ---------------------------------------------------------------------------
# Modelo de la microrred (valores por defecto, ajustables por comando)
# ---------------------------------------------------------------------------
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
SAMPLE_MS = const(1000)      # Timer de hardware: muestreo de sensores
TELEMETRY_S = const(5)       # publicacion MQTT
LOG_S = const(10)            # escritura del registro local en flash
DHT_MIN_S = const(2)         # el DHT22 no admite lecturas mas seguidas
DEBOUNCE_MS = const(250)     # antirrebote de los pulsadores (IRQ)
HEARTBEAT_S = const(30)


# ---------------------------------------------------------------------------
# Constantes de hardware
# ---------------------------------------------------------------------------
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
LCD_RS = const(0x01)             # P0 del PCF8574
LCD_EN = const(0x04)             # P2 del PCF8574
LCD_BL = const(0x08)             # P3: luz de fondo
LCD_COLS = const(16)
LCD_ROWS = const(2)

# Tonos cortos que usa el controlador (app.py)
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
DATA_DIR = const("/data")
LOG_MAX_BYTES = const(24 * 1024)   # rotacion del CSV de lecturas
QUEUE_MAX_LINES = const(200)       # mensajes pendientes sin MQTT
LOG_KEEP_LINES = const(100)       # lineas que se conservan al rotar eventos
DATA_CSV = const("lecturas.csv")
DATA_CSV_OLD = const("lecturas.1.csv")
DATA_EVENTS = const("eventos.jsonl")
DATA_QUEUE = const("pendientes.jsonl")
DATA_STATE = const("estado.json")
CSV_HEADER = const("seq,ts_ms,iso,pv_kw,load_kw,charge_kw,grid_kw,temp_c,hum_pct,dist_cm,state,session_kwh\n")
