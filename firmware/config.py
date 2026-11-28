"""Configuracion central del nodo de carga EV (Raspberry Pi Pico W).

Todo lo que puede cambiar entre el simulador y una instalacion real vive
aqui: pines, umbrales electricos, tiempos y topicos MQTT. Ningun otro modulo
contiene numeros "magicos".
"""

FIRMWARE_VERSION = "1.0.0"
DEVICE_ID = "ev01"

# ---------------------------------------------------------------------------
# Red y broker
# ---------------------------------------------------------------------------
WIFI_SSID = "Wokwi-GUEST"      # red virtual de Wokwi con salida a Internet
WIFI_PASSWORD = ""
WIFI_TIMEOUT_S = 45

MQTT_HOST = "broker.hivemq.com"
MQTT_PORT = 1883
MQTT_USER = ""
MQTT_PASSWORD = ""
MQTT_KEEPALIVE_S = 30
TOPIC_PREFIX = "ds8/evcharge"

NTP_HOST = "pool.ntp.org"


def topic(canal):
    """Topico completo: ds8/evcharge/<device>/<canal>."""
    return "%s/%s/%s" % (TOPIC_PREFIX, DEVICE_ID, canal)


T_TELEMETRY = topic("telemetry")   # nodo -> nube, QoS 0, cada TELEMETRY_S
T_EVENTS = topic("events")         # nodo -> nube, QoS 1
T_STATUS = topic("status")         # nodo -> nube, retenido, Last Will
T_ACK = topic("ack")               # nodo -> nube, QoS 1
T_HISTORY = topic("history")       # nodo -> nube, respuesta a "history"
T_CMD = topic("cmd")               # nube -> nodo, QoS 1

# ---------------------------------------------------------------------------
# Pines (GPIO de la Pico W) -- la Pico va insertada en el breadboard (col. 22-41)
# ---------------------------------------------------------------------------
PIN_DHT = 28            # DHT22: temperatura del cargador
PIN_LDR = 26            # ADC0: fotorresistencia -> irradiancia solar
PIN_POT = 27            # ADC1: potenciometro -> demanda del edificio
PIN_TRIG = 17           # HC-SR04 TRIG
PIN_ECHO = 16           # HC-SR04 ECHO: presencia de vehiculo en la plaza
PIN_BTN_ESTOP = 19      # pulsador rojo: parada de emergencia (IRQ)
PIN_BTN_SESSION = 18    # pulsador verde: iniciar/terminar sesion (IRQ)

PIN_RELAY = 2           # modulo rele: contactor de potencia del cargador
PIN_SERVO = 3           # servo: bloqueo del conector
PIN_RGB_R = 22          # LED RGB (catodo comun) via 220 ohm
PIN_RGB_G = 21
PIN_RGB_B = 20
PIN_BUZZER = 6          # buzzer piezoelectrico (PWM)
PIN_I2C_SDA = 4         # LCD 16x2 I2C (PCF8574 @ 0x27)
PIN_I2C_SCL = 5
LCD_ADDR = 0x27

# ---------------------------------------------------------------------------
# Modelo de la microrred (valores por defecto, modificables por comando)
# ---------------------------------------------------------------------------
PV_MAX_KW = 6.0          # potencia pico de los paneles (LDR al 100 %)
LOAD_MAX_KW = 10.0       # demanda maxima del edificio (potenciometro)
GRID_LIMIT_KW = 9.0      # potencia contratada con la red
CHARGER_MAX_KW = 7.4     # cargador AC monofasico 32 A x 230 V
CHARGER_MIN_KW = 1.4     # 6 A: por debajo el estandar IEC 61851 no carga
TEMP_DERATE_C = 40.0     # desde aqui se limita al 50 %
TEMP_FAULT_C = 55.0      # desde aqui se corta la carga (falla termica)
VEHICLE_DIST_CM = 60.0   # vehiculo presente si el sensor mide menos
TARIFF_PER_KWH = 0.18    # USD por kWh (para el costo de la sesion)
DEFAULT_MODE = "normal"  # eco | normal | fast

# ---------------------------------------------------------------------------
# Tiempos
# ---------------------------------------------------------------------------
SAMPLE_MS = 1000         # Timer de hardware: muestreo de sensores
TELEMETRY_S = 5          # publicacion MQTT
LOG_S = 10               # escritura del registro local en flash
DHT_MIN_S = 2            # el DHT22 no admite lecturas mas seguidas
DEBOUNCE_MS = 250        # antirrebote de los pulsadores (IRQ)
HEARTBEAT_S = 30

# ---------------------------------------------------------------------------
# Almacenamiento local (flash)
# ---------------------------------------------------------------------------
DATA_DIR = "/data"
LOG_MAX_BYTES = 24 * 1024   # rotacion del CSV de lecturas
QUEUE_MAX_LINES = 200       # mensajes pendientes mientras no hay MQTT
