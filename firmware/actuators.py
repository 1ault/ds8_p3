# Actuadores del punto de carga.
#
# | Actuador          | Funcion                                   | Interfaz        |
# |-------------------|-------------------------------------------|-----------------|
# | Modulo rele       | contactor de potencia hacia el vehiculo   | GP2             |
# | Servo SG90        | bloqueo mecanico del conector             | GP3 (PWM 50Hz)  |
# | LED RGB           | color de estado del cargador              | GP22/21/20 PWM  |
# | Buzzer piezo      | avisos y alarma de falla                  | GP6 (PWM)       |
# | LCD 16x2 I2C      | potencias, estado y energia de la sesion  | I2C0 GP4/GP5    |
#
# Los patrones temporales (parpadeo, sirena) corren como tareas de asyncio
# para no bloquear el ciclo de control.
#
# QUE ES ESTE ARCHIVO
# -------------------
# Es la capa de SALIDA del nodo. Los sensores dicen que pasa (sensors.py), la
# logica decide que hacer (microgrid.py y control.py) y este archivo lo lleva al
# mundo fisico: cierra el rele que entrega potencia, traba el conector, pinta el
# LED, hace sonar el buzzer y escribe el LCD.
#
# Cada clase envuelve UN actuador y guarda su ultimo estado para no repetir
# ordenes: si el rele ya esta cerrado, no se vuelve a escribir el pin. Eso
# reduce ruido electrico, desgaste mecanico y trafico por el bus.
#
# Ninguna clase se cae si el periferico no esta: el rele y el servo son salidas
# simples de la Pico; el LCD es el unico que puede faltar y se detecta al
# arrancar (i2c.scan()). Si falta, Display sigue existiendo pero no hace nada.
#
# ANALOGIA COTIDIANA
# ------------------
# Piensa en el tablero de mando de un garage: una palanca grande que da o corta
# la corriente (rele), una ficha que traba la puerta (servo), una luz de color
# que dice si hay lugar, un timbre para avisar y un cartel con dos renglones
# (LCD). Este archivo es el manojo de cables que conecta ese tablero con la
# computadora que decide, sin que la computadora toque la electricidad.
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - Actuador: aparato que CONVIERTE una orden en algo fisico (mover, sonar,
#   iluminar, cortar). Ejemplo: el rele que cierra el circuito del vehiculo.
# - GPIO / pin: patita programable del chip. "GP2" es el pin 2, que aqui mueve
#   el rele; en la Pico todos trabajan a 3.3 V. Analogia: un tomacorriente.
# - Rele: interruptor electromecanico mandado por una bobina. La Pico entrega
#   3.3 V de senal y el modulo rele cierra los 230 V del cargador.
# - Contactor: rele de potencia preparado para corrientes grandes. En el
#   proyecto es el mismo modulo de GP2; "cerrado" = pasa potencia.
# - PWM (Pulse Width Modulation): tren de pulsos que se enciende y apaga muy
#   rapido. Variando el % de tiempo encendido se simula un voltaje intermedio.
#   Analogia: abrir y cerrar la canilla muchas veces por segundo para regular
#   el caudal. Aqui se usa en servo, LED y buzzer.
# - Frecuencia: cuantos pulsos por segundo (Hz). El servo usa 50 Hz; el LED,
#   1000 Hz; la sirena, 1800/1200 Hz.
# - Periodo: tiempo de un pulso completo. A 50 Hz el periodo es 1/50 = 0.02 s
#   = 20 ms = 20000 us.
# - duty_u16: "duty" (ciclo de trabajo) medido con 16 bits, de 0 a 65535.
#   0 = siempre apagado; 65535 = siempre encendido; 32768 = 50 %.
# - Servo: motor que se coloca en un angulo (0..180 grados) segun el ancho de
#   pulso. El SG90 espera pulsos de 0.5 a 2.5 ms cada 20 ms.
# - Ancho de pulso (us): cuanto dura la parte encendida del pulso. En el servo,
#   500 us = 0 grados, 1500 us = 90 grados y 2500 us = 180 grados.
# - LED RGB de catodo comun: un LED con tres colores que comparten GND. Cada
#   canal (R, G, B) se prende con PWM de 0 a 255. Mezclados dan cualquier color.
# - Buzzer piezo pasivo: zumbador que NO tiene tono propio; suena con la
#   frecuencia que se le manda. Por eso Buzzer cambia freq() antes de sonar.
# - asyncio: sistema de tareas cooperativas. Cada `await` deja correr a las
#   demas tareas. Analogia: un mozo que atiende varias mesas mientras cocinan.
# - Tarea / corrutina: funcion `async` que puede pausarse en los `await`.
#   Ejemplo: StatusLed.run() parpadea sin frenar el control de potencia.
# - sleep_ms: pausa en milisegundos (1 ms = 1/1000 s) que NO bloquea el resto:
#   mientras espera, asyncio atiende otras tareas.
# - Estado / FSM: situacion de la maquina de estados: AVAILABLE, CONNECTED,
#   CHARGING, PAUSED, FAULT, BOOT u OFF. Define color del LED y texto del LCD.
# - LCD: pantalla de cristal liquido de 16 columnas x 2 filas, por bus I2C.
# - I2C: bus de 2 cables (SDA=GP4, SCL=GP5) con direcciones; el LCD vive en
#   0x27 = 39. Analogia: un intercomunicador con numero de departamento.
# - Formato %: manera de armar texto con valores. %s = texto, %d = entero,
#   %5.1f = decimal con ancho 5 y 1 decimal, %-9s = texto a la izquierda.
# - Sondeo (poll): preguntar cada tanto "hay algo que hacer?" sin quedarse
#   esperando. Buzzer.run() sondea cada BUZZER_POLL_MS = 200 ms.
# - OSError: error del sistema operativo; en I2C significa "no hubo respuesta"
#   (sin ACK) o "timeout". Display lo captura para seguir sin pantalla.
#
# COMO SE CONVIERTE UN ANGULO EN UN PULSO (servo)
# -----------------------------------------------
# El SG90 no entiende "90 grados": entiende CUANTO DURA el pulso alto.
#   rango_us = SERVO_MAX_US - SERVO_MIN_US = 2500 - 500 = 2000 us
#   us = SERVO_MIN_US + int(grados / 180 * rango_us)
#   - 0 grados   -> 500 + int(0)       = 500 us   -> libre
#   - 90 grados  -> 500 + int(1000)    = 1500 us  -> trabado
#   - 180 grados -> 500 + int(2000)    = 2500 us
# Luego ese ancho se lleva a la escala de duty_u16:
#   duty = int(us / SERVO_PERIOD_US * ADC_MAX)
#        = int(us / 20000 * 65535)
#   - 500 us  -> int(0.025 * 65535)  = 1638
#   - 1500 us -> int(0.075 * 65535)  = 4915
#   - 2500 us -> int(0.125 * 65535)  = 8191
# Por que se usa ADC_MAX (65535) y no 100: duty_u16 espera un entero de 16
# bits; 65535 es el fondo de escala. Es el mismo numero que el ADC, pero aqui
# no se lee nada: solo se reutiliza el maximo de 16 bits de config.py.
#
# COMO SE ESCALA UN COLOR DE 8 BITS A PWM DE 16 BITS
# -------------------------------------------------
# COLORES guarda cada canal en 0..255 (8 bits). duty_u16 espera 0..65535.
#   PWM_8BIT_SCALE = 257 = 65535 / 255
#   duty = int(valor) * 257
#   - 0   -> 0       (canal apagado)
#   - 180 -> 46260   (70.6 % encendido)
#   - 255 -> 65535   (canal a fondo)
# Multiplicar por 257 conserva la proporcion exacta y evita dividir.
#
# FORMATOS % QUE USA EL LCD
# -------------------------
#   %-9s   texto alineado a la IZQUIERDA, ancho minimo 9. Ej: "CARGANDO ".
#   %5.1f  decimal, ancho 5, 1 decimal. Ej: "  7.4" (dos espacios y 7.4).
#   %5.2f  decimal, ancho 5, 2 decimales. Ej: " 3.25".
#   %4.1f  decimal, ancho 4, 1 decimal. Ej: " 4.9".
#   %s     texto tal cual. Ej: "NOR" o "OK".
#   %d     entero. Ej: "S3".
# Si el numero no cabe en el ancho, Python lo muestra completo: el recorte a
# 16 columnas lo hace despues lcd_i2c.line().

import asyncio

from machine import PWM, Pin

import config as cfg

# COLORES: diccionario estado -> (R, G, B) con cada canal en 0..255 (8 bits).
# Se usa en StatusLed.show() para elegir el color; un estado desconocido cae en
# (0, 0, 0) = apagado, que es el valor seguro.
#   "AVAILABLE": (0, 255, 0)   -> verde puro: puesto libre, listo para cargar.
#   "CONNECTED": (0, 180, 255) -> cian: hay vehiculo, todavia no carga.
#   "CHARGING":  (0, 0, 255)   -> azul puro: sesion entregando potencia.
#   "PAUSED":    (255, 160, 0) -> ambar: hay sol/red insuficiente, en espera.
#   "FAULT":     (255, 0, 0)   -> rojo puro: falla; el rele esta abierto.
#   "BOOT":      (255, 255, 255) -> blanco: arranque y autodiagnostico.
#   "OFF":       (0, 0, 0)     -> negro: LED apagado (fin de sesion).
# Rango valido de cada canal: 0..255. Si se cambia un valor, solo cambia el
# color que ve el usuario; la logica electrica no se entera.
COLORES = {
    "AVAILABLE": (0, 255, 0),      # verde: libre
    "CONNECTED": (0, 180, 255),    # cian: vehiculo conectado
    "CHARGING": (0, 0, 255),       # azul: cargando
    "PAUSED": (255, 160, 0),       # ambar: sin potencia suficiente
    "FAULT": (255, 0, 0),          # rojo: falla
    "BOOT": (255, 255, 255),
    "OFF": (0, 0, 0),
}


# ---------------------------------------------------------------------------
# Contactor: el rele que da o corta la potencia del vehiculo
# ---------------------------------------------------------------------------
# Para que existe: abstraer el pin GP2 en una orden de negocio ("cerrar" o
# "abrir" el contactor) y recordar el estado para no repetir la escritura.
# Entradas: pin (int, numero de GPIO; en el proyecto cfg.PIN_RELAY = 2).
# Salidas: el objeto; set() devuelve True si hubo cambio y False si no.
# Efectos secundarios: escribe 3.3 V (1) o 0 V (0) en GP2; mueve el contactor.
# Errores: ValueError si el pin no existe; el rele no reporta averias.
# Quien lo usa: app.py lo crea; control.py (ControlLoop.apply_actuators) lo
# mueve en cada ciclo de 1 s. main.py escribe GP2 directo en el estado seguro.
# Ejemplo de llamada: ct = Contactor(cfg.PIN_RELAY); ct.set(True)
class Contactor:
    # Rele que energiza la salida del cargador.
    #
    # Atributos:
    #   pin:    objeto machine.Pin ya configurado como salida.
    #   closed: bool con el ultimo estado ORDENADO (no se lee del hardware).

    # __init__: deja el rele ABIERTO (value=0) y guarda el pin.
    # Entrada: pin (int, 0..29; ejemplo 2).
    # Salida: ninguna (constructor).
    # Efecto: configura GP2 como salida en 0 V = sin potencia al vehiculo.
    # Error: ValueError si el numero de pin no existe en la Pico.
    # Quien lo usa: app.py al construir la App.
    # Ejemplo: Contactor(cfg.PIN_RELAY) deja el contacto abierto al arrancar.
    def __init__(self, pin):
        self.pin = Pin(pin, Pin.OUT, value=0)
        self.closed = False

    # set: pide abrir (False) o cerrar (True) el contactor.
    # Entrada: cerrado (bool, o 0/1; se normaliza con bool()).
    # Salida: True si el estado cambio y se escribio el pin; False si ya estaba.
    # Efecto: pone GP2 en 1 (cierra, pasa potencia) o en 0 (abre, corta).
    # Error: ninguno.
    # Quien lo usa: control.py al entrar/salir de CHARGING.
    # Ejemplo: ct.set(True) -> True la primera vez, False mientras siga cerrado.
    def set(self, cerrado):
        cerrado = bool(cerrado)
        # Solo se toca el pin si el estado pedido es distinto del recordado.
        # Asi no se reescribe el rele en cada ciclo de 1 s: menos ruido
        # electrico, menos desgaste y menos eventos falsos.
        if cerrado != self.closed:
            # 1 = bobina energizada = contactor cerrado; 0 = abierto.
            self.pin.value(1 if cerrado else 0)
            self.closed = cerrado
            # True avisa al llamador que hubo un cambio fisico real.
            return True
        return False


# ---------------------------------------------------------------------------
# ConnectorLock: el servo que traba el conector (como un Tipo 2)
# ---------------------------------------------------------------------------
# Para que existe: impedir que alguien desconecte el cable mientras circula
# corriente. Es una traba mecanica, no electrica.
# Entradas: pin (int; cfg.PIN_SERVO = 3).
# Salidas: el objeto; set() devuelve True si cambio de posicion.
# Efectos secundarios: genera PWM de 50 Hz en GP3 y mueve el servo.
# Errores: si el servo no esta conectado no hay error; solo no se mueve.
# Quien lo usa: app.py lo crea; control.py lo mueve al iniciar y terminar.
# Ejemplo: cerrojo = ConnectorLock(cfg.PIN_SERVO); cerrojo.set(True)
class ConnectorLock:
    # Servo que traba el conector mientras hay sesion (como un Tipo 2).

    # LOCK_DEG: angulo (grados) que TRABA el conector. 90 grados = centro del
    # recorrido, con el pulso en 1500 us. Rango 0..180. Si se cambia, el brazo
    # queda en otra posicion y podria no trabar: ajustar mirando el mecanismo.
    # UNLOCK_DEG: angulo (grados) que LIBERA el conector. 0 grados = pulso de
    # 500 us. Si se intercambian LOCK_DEG y UNLOCK_DEG, la sesion arranca con el
    # conector suelto y se traba al terminar: al reves de lo deseado.
    LOCK_DEG = cfg.SERVO_LOCK_DEG
    UNLOCK_DEG = cfg.SERVO_UNLOCK_DEG

    # __init__: crea el PWM, fija 50 Hz y arranca DESTRABADO.
    # Entrada: pin (int; ejemplo 3).
    # Salida: ninguna (constructor).
    # Efecto: escribe un pulso de 500 us en GP3 (posicion 0 grados).
    # Error: ValueError si el pin no admite PWM (en la Pico todos los GP lo
    # hacen) o si el numero no existe.
    # Ejemplo: ConnectorLock(cfg.PIN_SERVO) deja el conector libre al arrancar.
    def __init__(self, pin):
        self.pwm = PWM(Pin(pin))
        self.pwm.freq(cfg.SERVO_FREQ_HZ)
        self.locked = None
        self.set(False)

    # _deg: lleva un angulo (0..180) al ancho de pulso y al duty_u16 del PWM.
    # Entrada: grados (int o float; 0 = libre, 90 = trabado, 180 = el otro tope).
    # Salida: ninguna.
    # Efecto: cambia el ancho de pulso en GP3; el servo se mueve.
    # Error: no valida el rango. Un valor fuera de 0..180 produce pulsos fuera
    # de 0.5..2.5 ms y puede forzar el mecanismo del servo.
    # Ejemplo: _deg(90) -> us = 1500 -> duty_u16(4915).
    def _deg(self, grados):
        # 0.5 ms .. 2.5 ms dentro de un periodo de 20 ms
        rango = cfg.SERVO_MAX_US - cfg.SERVO_MIN_US
        us = cfg.SERVO_MIN_US + int(grados / 180 * rango)
        self.pwm.duty_u16(int(us / cfg.SERVO_PERIOD_US * cfg.ADC_MAX))

    # set: pide trabar (True) o liberar (False) el conector.
    # Entrada: trabado (bool o 0/1; se normaliza con bool()).
    # Salida: True si hubo movimiento; False si ya estaba en esa posicion.
    # Efecto: mueve el servo a LOCK_DEG o UNLOCK_DEG.
    # Error: ninguno.
    # Quien lo usa: control.py al abrir/cerrar sesion.
    # Ejemplo: cerrojo.set(True) -> mueve a 90 grados (1500 us).
    def set(self, trabado):
        trabado = bool(trabado)
        # Solo se mueve el servo si la posicion pedida es distinta de la
        # actual. Al arrancar locked es None, asi que la primera llamada
        # siempre mueve (deja el conector en una posicion conocida). Evita
        # vibraciones y consumo si se repite la misma orden cada segundo.
        if trabado != self.locked:
            self._deg(self.LOCK_DEG if trabado else self.UNLOCK_DEG)
            self.locked = trabado
            return True
        return False


# ---------------------------------------------------------------------------
# StatusLed: el LED RGB que muestra el estado
# ---------------------------------------------------------------------------
# Para que existe: dar una senal visual inmediata del estado del nodo, sin
# depender de la nube ni del LCD. Un vistazo alcanza para saber si carga.
# Entradas: r, g, b (ints con los numeros de GPIO; 22, 21 y 20).
# Salidas: el objeto; show() no devuelve nada.
# Efectos secundarios: PWM de 1 kHz en tres pines; parpadeo como tarea async.
# Errores: ValueError si un pin no existe.
# Quien lo usa: app.py lo crea y lanza run(); control.py lo actualiza cada
# ciclo con show().
# Ejemplo: led = StatusLed(cfg.PIN_RGB_R, cfg.PIN_RGB_G, cfg.PIN_RGB_B)
class StatusLed:
    # LED RGB de catodo comun con PWM por canal y parpadeo opcional.
    #
    # "Catodo comun" = los tres colores comparten GND; por eso un duty MAYOR
    # significa MAS luz (no esta invertido).
    # Atributos:
    #   ch:    lista con los 3 objetos PWM en orden R, G, B.
    #   color: tupla (R, G, B) 0..255 que se esta mostrando.
    #   blink: bool; True = parpadear.
    #   _on:   bool; estado del pulso mientras parpadea.

    # __init__: prepara los tres canales en 0 (apagado).
    # Entradas: r, g, b (ints; ejemplo 22, 21, 20).
    # Salida: ninguna (constructor).
    # Efecto: 3 PWM a 1000 Hz con duty 0; deja el LED apagado.
    # Error: ValueError si algun pin no existe o no admite PWM.
    # Ejemplo: StatusLed(22, 21, 20) crea el LED del proyecto apagado.
    def __init__(self, r, g, b):
        self.ch = []
        # Un canal por color: se repite la misma configuracion para R, G y B.
        # El orden importa: luego zip(self.ch, rgb) empareja R con R, etc.
        for p in (r, g, b):
            pwm = PWM(Pin(p))
            pwm.freq(cfg.RGB_PWM_FREQ_HZ)
            pwm.duty_u16(0)
            self.ch.append(pwm)
        self.color = (0, 0, 0)
        self.blink = False
        self._on = True

    # _apply: escribe una terna (R, G, B) en los tres canales PWM.
    # Entrada: rgb (tupla de 3 valores 0..255; ejemplo (0, 0, 255)).
    # Salida: ninguna.
    # Efecto: cambia el brillo de cada color; se ve el color mezclado.
    # Error: si rgb no tiene 3 valores, zip corta y algun canal queda igual.
    # Ejemplo: _apply((255, 160, 0)) pinta ambar.
    def _apply(self, rgb):
        # zip recorre los 3 PWM y los 3 valores a la vez, en orden R, G, B.
        # Multiplicar por PWM_8BIT_SCALE (257) pasa 0..255 a 0..65535.
        for pwm, v in zip(self.ch, rgb):
            pwm.duty_u16(int(v) * cfg.PWM_8BIT_SCALE)

    # show: elige el color de un estado y (opcionalmente) activa el parpadeo.
    # Entrada: estado (str; ejemplo "CHARGING"); parpadeo (bool, False por
    # defecto).
    # Salida: ninguna.
    # Efecto: escribe los tres canales y guarda color/blink para run().
    # Error: ninguno; un estado desconocido se pinta APAGADO.
    # Quien lo usa: control.py, una vez por ciclo.
    # Ejemplo: led.show("FAULT", True) -> rojo parpadeando.
    def show(self, estado, parpadeo=False):
        self.color = COLORES.get(estado, (0, 0, 0))
        self.blink = parpadeo
        self._apply(self.color)

    # run: tarea de asyncio que hace parpadear el LED a 2 Hz.
    # Entrada: ninguna.
    # Salida: no termina nunca (bucle infinito); se cancela al apagar.
    # Efecto: alterna encendido/apagado cada cfg.LED_BLINK_MS = 250 ms.
    # Error: ninguno.
    # Quien lo usa: app.py lo arranca como tarea junto con el control.
    # Ejemplo: await led.run() mantiene el parpadeo sin bloquear el resto.
    async def run(self):
        # Bucle eterno de la tarea: en cada vuelta revisa si hay que parpadear.
        # 250 ms encendido + 250 ms apagado = 500 ms por ciclo = 2 Hz.
        while True:
            # Si el estado actual pide parpadeo, se invierte _on y se pinta el
            # color o negro. El LED "respira" sin que el control se detenga.
            if self.blink:
                self._on = not self._on
                self._apply(self.color if self._on else (0, 0, 0))
            # Si ya no hay parpadeo pero el LED quedo apagado a mitad de un
            # parpadeo, se vuelve a encender con el color solido. Sin esta
            # rama, el LED podria quedar negro hasta el proximo show().
            elif not self._on:
                self._on = True
                self._apply(self.color)
            # Cede el turno a las demas tareas 250 ms; no es una espera activa.
            await asyncio.sleep_ms(cfg.LED_BLINK_MS)


# ---------------------------------------------------------------------------
# Buzzer: avisos cortos y sirena de falla
# ---------------------------------------------------------------------------
# Para que existe: avisar sin que el usuario mire el LED o el LCD: un pitido
# confirma, dos pitidos saludan y la sirena avisa de una falla.
# Entradas: pin (int; cfg.PIN_BUZZER = 6).
# Salidas: el objeto; beep() no devuelve nada.
# Efectos secundarios: PWM en GP6; sonido.
# Errores: ValueError si el pin no existe.
# Quien lo usa: app.py lo crea y lanza run(); control.py pide beeps y levanta
# la bandera de alarma.
# Ejemplo: bz = Buzzer(cfg.PIN_BUZZER); await bz.beep()
class Buzzer:
    # Buzzer pasivo: tonos cortos de aviso y sirena de falla.
    #
    # Atributos:
    #   alarm: bool; True = la sirena debe sonar.
    #   muted: bool; True = silencio total, aunque alarm sea True.

    # __init__: crea el PWM y lo deja en silencio (duty 0).
    # Entrada: pin (int; ejemplo 6).
    # Salida: ninguna (constructor).
    # Efecto: GP6 sin pulsos; el buzzer no suena.
    # Error: ValueError si el pin no existe.
    # Ejemplo: Buzzer(cfg.PIN_BUZZER)
    def __init__(self, pin):
        self.pwm = PWM(Pin(pin))
        self.pwm.duty_u16(0)
        self.alarm = False
        self.muted = False

    # _tone: hace sonar una frecuencia o apaga el buzzer.
    # Entrada: freq (Hz; 0 = silencio; ejemplo 2000).
    # Salida: ninguna.
    # Efecto: fija freq() y duty 50 % (BUZZER_DUTY = 32768), o duty 0.
    # Error: frecuencias fuera del rango audible (20..20000 Hz) no se oyen.
    # Ejemplo: _tone(1800) -> tono agudo de sirena.
    def _tone(self, freq):
        # Suena solo si freq es distinto de 0 Y no esta silenciado. El orden
        # importa: si muted es True, ni siquiera se cambia la frecuencia.
        if freq and not self.muted:
            self.pwm.freq(freq)
            self.pwm.duty_u16(cfg.BUZZER_DUTY)
        # freq = 0 (o muted) deja el canal en 0: silencio absoluto.
        else:
            self.pwm.duty_u16(0)

    # beep: hace "veces" pitidos de freq y ms cada uno.
    # Entradas: freq (Hz, 2000), ms (duracion de cada tono, 100), veces
    # (cantidad, 1). Los tres tienen valores por defecto de config.py.
    # Salida: ninguna (corrutina; hay que esperarla con await).
    # Efecto: suena y calla alternadamente; dura 2*ms*veces en total.
    # Error: ninguno.
    # Quien lo usa: control.py (confirmacion / rechazo) y app.py (arranque).
    # Ejemplo: await bz.beep(2400, 80, 2) -> dos pitidos de 80 ms.
    async def beep(self, freq=cfg.BEEP_OK_HZ, ms=cfg.BEEP_OK_MS, veces=1):
        # Un ciclo por pitido: tono, pausa, silencio, pausa. La pausa final
        # separa un pitido del siguiente para que se distingan.
        for _ in range(veces):
            self._tone(freq)
            await asyncio.sleep_ms(ms)
            self._tone(0)
            await asyncio.sleep_ms(ms)

    # run: tarea de asyncio con la sirena bitonal de falla.
    # Entrada: ninguna.
    # Salida: no termina nunca (bucle infinito).
    # Efecto: alterna 1800 Hz y 1200 Hz cada 300 ms mientras alarm y no muted.
    # Error: ninguno.
    # Quien lo usa: app.py lo arranca como tarea al iniciar el nodo.
    # Ejemplo: bz.alarm = True -> la sirena empieza en <= 200 ms.
    async def run(self):
        # Sirena bitonal mientras `alarm` este activo. El else apaga el PWM:
        # si se silencia en plena alarma, el tono anterior no debe quedar.
        while True:
            # Solo suena si hay alarma Y no esta silenciado. Se usan dos tonos
            # alternados (1800 y 1200 Hz) para que se reconozca como alarma.
            if self.alarm and not self.muted:
                self._tone(cfg.BUZZER_FREQ)
                await asyncio.sleep_ms(cfg.BUZZER_SIREN_MS)
                self._tone(cfg.BUZZER_FREQ_ALT)
                await asyncio.sleep_ms(cfg.BUZZER_SIREN_MS)
            # Sin alarma (o silenciado) se apaga el PWM y se sondea cada
            # 200 ms. El _tone(0) es imprescindible: si se silencio a mitad
            # de un tono, sin esta linea el buzzer seguiria sonando.
            else:
                self._tone(0)
                await asyncio.sleep_ms(cfg.BUZZER_POLL_MS)


# ---------------------------------------------------------------------------
# Display: las dos lineas del LCD
# ---------------------------------------------------------------------------
# Para que existe: mostrar estado y potencias en el propio nodo, sin nube.
# Entradas: i2c (bus ya creado; ejemplo I2C0 a 100 kHz) y addr (0x27 = 39).
# Salidas: el objeto; render() no devuelve nada.
# Efectos secundarios: escrituras I2C al LCD (si existe).
# Errores: no propaga errores; si el LCD falta o falla, queda inutilizable
# pero el nodo sigue.
# Quien lo usa: control.py en cada ciclo (paginas 0 y 1) y app.py al arrancar.
# Ejemplo: dsp = Display(i2c, cfg.LCD_ADDR); dsp.render(snap, 4.87, 3.42, 0)
class Display:
    # Interfaz local en el LCD 16x2 (degrada sin pantalla).

    # NOMBRES: traduccion estado de la FSM -> texto corto en espanol para el
    # LCD. Claves iguales a las de COLORES; los valores deben caber en 9
    # columnas (los usa %-9s). Si falta un estado, render() muestra el codigo
    # crudo en ingles (ejemplo "OFF"). Si se cambia un texto, solo cambia lo
    # que se lee en pantalla; no afecta la logica.
    NOMBRES = {
        "AVAILABLE": "LIBRE",
        "CONNECTED": "CONECTADO",
        "CHARGING": "CARGANDO",
        "PAUSED": "EN PAUSA",
        "FAULT": "FALLA",
    }

    # __init__: busca el LCD en el bus y crea el driver si responde.
    # Entradas: i2c (bus I2C ya inicializado en app.py), addr (direccion de 7
    # bits; 0x27 = 39).
    # Salida: ninguna (constructor).
    # Efecto: hace i2c.scan() (una consulta a todas las direcciones) y, si
    # encuentra addr, importa lcd_i2c y crea LcdI2C, que limpia la pantalla.
    # Error: captura OSError del bus (sin pull-up, cable flojo, timeout). Crea
    # el objeto con self.lcd = None: el resto del nodo funciona sin pantalla.
    # Ejemplo: Display(i2c, cfg.LCD_ADDR)
    def __init__(self, i2c, addr):
        self.lcd = None
        # Se intenta detectar la pantalla; un bus roto no debe tumbar el nodo.
        try:
            # scan() devuelve la lista de direcciones que respondieron. Si
            # 0x27 no esta, no se intenta crear el driver (evita errores).
            if addr in i2c.scan():
                # Import local: si no hay LCD, no se gasta RAM en el driver.
                from lcd_i2c import LcdI2C

                self.lcd = LcdI2C(i2c, addr)
        # Cualquier fallo de I2C (sin ACK, timeout, cables) se traga: el nodo
        # sigue sin pantalla y nadie mas se entera.
        except OSError:
            self.lcd = None

    # ok: dice si hay pantalla utilizable.
    # Entrada: ninguna.
    # Salida: bool (True si el LCD respondio al arrancar).
    # Efecto: ninguno.
    # Error: ninguno.
    # Ejemplo: if not dsp.ok(): print("sin LCD")
    def ok(self):
        return self.lcd is not None

    # text: escribe las dos lineas del LCD.
    # Entradas: l1 (str, fila 0), l2 (str, fila 1; vacia por defecto).
    # Salida: ninguna.
    # Efecto: llama a lcd.line(0, l1) y lcd.line(1, l2). lcd_i2c rellena o
    # recorta a 16 columnas y no reescribe si el texto no cambio.
    # Error: ninguno visible; si el LCD se desconecto en caliente, lcd_i2c
    # lanza OSError y aqui NO se captura (ver Errores en el .md).
    # Quien lo usa: render().
    # Ejemplo: dsp.text("LIBRE", "EV SmartCharge")
    def text(self, l1, l2=""):
        # Si no hay pantalla, la llamada es un no-op silencioso.
        if self.lcd:
            self.lcd.line(0, l1)
            self.lcd.line(1, l2)

    # render: arma y muestra una de las dos paginas del LCD.
    # Entradas:
    #   snap: dict con el estado (state, charge_kw, fault, session,
    #         session_kwh, mode, grid_kw, overload).
    #   pv_kw (kW solares), load_kw (kW de la casa): float.
    #   page: 0 = estado/potencia; cualquier otro valor = balance de red.
    # Salida: ninguna.
    # Efecto: escribe dos lineas; no hace nada si no hay LCD.
    # Error: KeyError si a snap le falta una clave; TypeError si un valor no
    # se puede formatear. No se capturan: los datos vienen de microgrid.py.
    # Quien lo usa: control.py cada 1 s.
    # Ejemplo: render(snap, 4.87, 3.42, 0) con snap["state"]="CHARGING".
    def render(self, snap, pv_kw, load_kw, page):
        # Dos paginas que se alternan: estado/potencia y balance de red.
        # Si no hay LCD, se sale antes de formatear: no se gasta CPU en texto
        # que nadie va a ver.
        if not self.lcd:
            return
        # Traduce el estado a espanol; si no esta en NOMBRES, deja el original.
        estado = self.NOMBRES.get(snap["state"], snap["state"])
        # Pagina 0: estado + potencia de carga en la fila 0; sesion en la 1.
        if page == 0:
            # %-9s: texto alineado a la izquierda, ancho minimo 9.
            # %5.1f: float ancho 5, 1 decimal. Ej: "CARGANDO   7.4kW".
            l1 = "%-9s%5.1fkW" % (estado, snap["charge_kw"])
            # En falla interesa el motivo, no la sesion: se muestra fault
            # recortado a 16 caracteres (el LCD tiene 16 columnas).
            if snap["state"] == "FAULT":
                l2 = snap["fault"][:16]
            # En cualquier otro estado se muestra numero de sesion, energia
            # acumulada y modo (3 letras en mayusculas: ECO/NOR/FAS).
            else:
                # %d: entero; %5.2f: float ancho 5, 2 decimales; %s: modo.
                l2 = "S%d %5.2fkWh %s" % (snap["session"], snap["session_kwh"],
                                          snap["mode"][:3].upper())
        # Pagina 1: PV y carga en la fila 0; red y aviso de sobrecarga en la 1.
        else:
            # %4.1f: float ancho 4, 1 decimal (PV y carga).
            l1 = "PV%4.1f Ld%4.1f" % (pv_kw, load_kw)
            # %5.1f: float ancho 5, 1 decimal; %s: SOBRE u OK.
            l2 = "Red%5.1fkW %s" % (snap["grid_kw"],
                                    "SOBRE" if snap["overload"] else "OK")
        # text() escribe las dos lineas de una vez.
        self.text(l1, l2)
