# Lectura de los sensores del punto de carga.
#
# | Sensor                | Magnitud de la microrred          | Interfaz      |
# |-----------------------|-----------------------------------|---------------|
# | Fotorresistencia LDR  | irradiancia -> generacion solar   | ADC0 (GP26)   |
# | Potenciometro         | demanda del edificio              | ADC1 (GP27)   |
# | DHT22                 | temperatura/humedad del cargador  | 1-Wire (GP28) |
# | HC-SR04               | vehiculo en la plaza (distancia)  | GP17 / GP16   |
#
# Cada lectura falla de forma aislada: si un sensor no responde se devuelve
# None para ese campo y el resto del sistema sigue funcionando.
#
# QUE HACE ESTE ARCHIVO
# ---------------------
# Traduce el mundo fisico (luz, perilla, temperatura, distancia) a numeros que
# entiende microgrid.py: kilovatios, grados Celsius, porcentaje de humedad y
# centimetros. No decide nada: solo mide.
#
# Las cuatro clases tienen la misma forma: un constructor que guarda el pin y
# los limites, y un metodo que devuelve la medida. Ninguna de ellas imprime,
# ninguna escribe pines de salida y ninguna se cae si el sensor falta: en el
# peor caso devuelven None.
#
# ANALOGIA COTIDIANA
# ------------------
# Es el "equipo de medicion" de una casa: un fotometro en el techo que mira
# cuanta luz hay, una perilla que simula cuanto consume el edificio, un
# termometro pegado al cargador y un sensor de estacionamiento que mide a que
# distancia esta el auto. Cada instrumento se lee por separado; si el
# termometro se rompe, los otros tres siguen midiendo y la casa sigue andando.
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - ADC: convertidor analogico-digital. Convierte un voltaje (0..3.3 V) en un
#   numero entero. Analogia: una balanza que "pesa" voltajes y devuelve
#   gramos enteros. En la Pico el ADC es de 12 bits y MicroPython lo escala a
#   16 bits: 0 V -> 0, 3.3 V -> 65535.
# - Voltaje (V): "fuerza" electrica. La Pico usa 3.3 V en sus pines; el ADC solo
#   puede medir entre 0 y 3.3 V (mas voltaje puede danar el pin).
# - Resolucion: cuanto cambia el numero por cada voltio. Aqui
#   3.3 V / 65536 = 0.00005 V (50 microvoltios) por unidad de ADC.
# - LDR (fotorresistencia): resistencia que baja cuando hay luz. Analogia: una
#   persiana que se abre sola con el sol. Ejemplo: a pleno sol ~1 kohm; a
#   oscuras ~100 kohm.
# - Divisor de tension: dos resistencias en serie que reparten el voltaje.
#   Analogia: dos personas repartiendose una torta en proporcion a su tamano.
#   La salida es V = 3.3 V x R_fija / (R_ldr + R_fija).
# - Potenciometro: resistencia variable con una perilla. Analogia: el volumen
#   de una radio. Aqui simula la demanda del edificio (0..10 kW).
# - DHT22: sensor digital de temperatura y humedad. Analogia: un termometro con
#   memoria que hay que dejar respirar 2 s entre lecturas.
# - Single-wire (1-Wire): protocolo de un solo cable de datos mas alimentacion.
#   El DHT22 usa una variante propia, no el 1-Wire estandar de Dallas.
# - Cache: guardar la ultima medida y reusarla un rato. Analogia: no volver a
#   preguntar la hora cada segundo; mirar el reloj que ya leiste.
# - ticks_ms / ticks_diff: reloj interno de MicroPython en milisegundos y su
#   resta segura contra el desborde (el contador vuelve a 0 cada ~12 dias).
# - HC-SR04: sensor de distancia por ultrasonido. Analogia: un murcielago que
#   grita y mide cuanto tarda el eco.
# - time_pulse_us: funcion que mide en microsegundos cuanto dura un pulso (1) en
#   un pin. Analogia: cronometro que arranca cuando la senal sube.
# - Pull-up: resistencia que mantiene un cable en 3.3 V cuando nadie lo maneja.
#   Analogia: una puerta con resorte que queda cerrada si no la abren. El DHT22
#   la necesita en su linea de datos (4.7 kohm a 10 kohm); el HC-SR04 no.
# - None: "no hay valor". Analogia: casillero vacio. Es la forma de decir "este
#   sensor no respondio" sin inventar un numero.
# - kW: kilovatio, unidad de potencia (1 kW = 1000 W). Ejemplo: 6.0 kW de sol.
# - cm: centimetros, unidad de distancia. Ejemplo: 34.2 cm hasta el paragolpes.
# - C: grados Celsius. Ejemplo: 28.5 C.
# - microsegundo (us): la millonaria parte de un segundo (1 us = 0.000001 s).

# `time` presta ticks_ms (reloj de milisegundos), ticks_diff (resta segura) y
# sleep_us (pausas de microsegundos que necesita el HC-SR04).
import time

# `machine` es el modulo de hardware de la Pico:
#   ADC           = lectura analogica (pines GP26, GP27, GP28);
#   Pin           = un pin digital de entrada o salida;
#   time_pulse_us = cronometro de pulsos, base del sensor de distancia.
from machine import ADC, Pin, time_pulse_us

# `config as cfg` aporta los numeros: ADC_MAX (65535), MS_PER_S (1000),
# SONAR_SETTLE_US (2), SONAR_TRIG_US (10), SONAR_TIMEOUT_US (30000) y
# SONAR_CM_DIVISOR (58.0). En este archivo no hay ningun numero magico suelto.
# `microgrid` aporta `adc_a_kw`, la unica conversion de ADC a kilovatios.
import config as cfg
import microgrid


# SolarSensor: mide la irradiancia solar con una LDR y la convierte a kW.
#
# Entradas del constructor: `pin` (GP26 = ADC0) y `pv_max_kw` (kW que entrega el
#   panel al 100 % de luz; por defecto 6.0).
# Salidas: `read_kw()` devuelve (kW, raw) con kW en 0.00..6.00 y raw 0..65535.
# Efectos secundarios: crea el objeto ADC y lee el pin; no escribe nada.
# Errores: no lanza; si el pin no fuera ADC, ADC(Pin) fallaria al construir.
# Quien la usa: control.py (`app.solar.read_kw()`) y app.py al armarla.
# Ejemplo real: SolarSensor(cfg.PIN_LDR, cfg.PV_MAX_KW).
class SolarSensor:
    # LDR en divisor de tension. Mas luz -> mayor tension en AO.
    #
    #     El modulo de Wokwi (wokwi-photoresistor-sensor) entrega mas tension con
    #     menos luz, por eso se invierte la escala.
    #
    # El divisor: 3.3 V --- LDR ---+--- R fija --- GND. El punto del medio (AO)
    # es el que se mide. Con mucha luz la LDR baja su resistencia y el punto
    # sube o baja segun como este armado el modulo; en el de Wokwi, la tension
    # de AO SUBE cuando hay MENOS luz (es al reves de lo intuitivo).
    #
    # Por eso read_kw() no usa `raw` directo sino `ADC_MAX - raw`:
    #   oscuridad total -> raw = 65535 -> 65535 - 65535 = 0     -> 0.00 kW
    #   luz plena       -> raw = 0     -> 65535 - 0     = 65535 -> 6.00 kW
    # Es una resta normal (no una mascara de bits); con ADC_MAX = 0xFFFF el
    # resultado coincide con "invertir" la escala de 16 bits.

    # __init__: guarda el pin como ADC y el techo de potencia.
    # Entradas: pin (GP26), pv_max_kw (kW, 0.5..50, ejemplo 6.0).
    # Salidas: ninguna. Efecto: el pin queda en modo analogico (sin pull-up).
    # Errores: ValueError si el pin no admite ADC.
    def __init__(self, pin, pv_max_kw):
        self.adc = ADC(Pin(pin))
        self.pv_max_kw = pv_max_kw

    # read_kw: una lectura del LDR.
    # Entradas: ninguna.
    # Salidas: (kW, raw). kW es float redondeado a 2 decimales por adc_a_kw;
    #   raw es el entero crudo de 16 bits (0..65535), util para diagnostico.
    # Efecto: conversion ADC del pin GP26 (unos pocos microsegundos).
    # Errores: no lanza; devuelve (0.0, raw) si el ADC lee al maximo.
    # Quien la usa: control._read_sensors.
    # Ejemplo real: raw = 32768 -> 65535 - 32768 = 32767 -> 32767/65535 x 6.0
    #   = 3.0 -> devuelve (3.0, 32768).
    def read_kw(self):
        # read_u16(): lectura del ADC escalada a 16 bits (0..65535).
        raw = self.adc.read_u16()
        # Se invierte la escala y se convierte a kW con la misma formula de
        # microgrid para el potenciometro: raw/ADC_MAX x potencia maxima.
        return microgrid.adc_a_kw(cfg.ADC_MAX - raw, self.pv_max_kw), raw


# LoadSensor: mide la demanda del edificio con un potenciometro.
#
# Entradas del constructor: `pin` (GP27 = ADC1) y `load_max_kw` (kW con la
#   perilla al tope; por defecto 10.0).
# Salidas: `read_kw()` devuelve (kW, raw) con kW en 0.00..10.00, raw 0..65535.
# Efectos secundarios: crea el ADC del pin; no escribe nada.
# Errores: no lanza en lectura; si el pin no fuera ADC, falla al construir.
# Quien la usa: control.py (`app.load.read_kw()`) y app.py al armarla.
# Ejemplo real: LoadSensor(cfg.PIN_POT, cfg.LOAD_MAX_KW).
class LoadSensor:
    # Potenciometro que simula el medidor de demanda del edificio.
    #
    # A diferencia del LDR, aqui la escala es directa: al girar la perilla hacia
    # el maximo, el cursor sube hacia 3.3 V y el ADC se acerca a 65535. El
    # divisor ya esta dentro del propio potenciometro: es una resistencia con
    # un contacto movil que reparte los 3.3 V entre sus dos mitades.

    # __init__: guarda el pin como ADC y el techo de demanda.
    # Entradas: pin (GP27), load_max_kw (kW, 1..100, ejemplo 10.0).
    # Salidas: ninguna. Efecto: pin en modo analogico.
    # Errores: ValueError si el pin no admite ADC.
    def __init__(self, pin, load_max_kw):
        self.adc = ADC(Pin(pin))
        self.load_max_kw = load_max_kw

    # read_kw: una lectura del potenciometro.
    # Entradas: ninguna.
    # Salidas: (kW, raw): kW float 0.00..10.00 y raw entero 0..65535.
    # Efecto: conversion ADC del pin GP27.
    # Errores: no lanza.
    # Quien la usa: control._read_sensors.
    # Ejemplo real: perilla a la mitad -> raw = 32768 -> 32768/65535 x 10.0
    #   = 5.0 -> devuelve (5.0, 32768).
    def read_kw(self):
        # Sin inversion: mas tension en el cursor = mas demanda del edificio.
        raw = self.adc.read_u16()
        return microgrid.adc_a_kw(raw, self.load_max_kw), raw


# ClimateSensor: temperatura y humedad del cargador con un DHT22.
#
# Entradas del constructor: `pin` (GP28) y `min_interval_s` (segundos minimos
#   entre lecturas reales; por defecto 2).
# Salidas: `read()` devuelve (temp_c, hum_pct) con un decimal, o (None, None)
#   mientras no haya una lectura buena.
# Efectos secundarios: crea el objeto DHT22 y, cada 2 s como mucho, dispara una
#   conversion del sensor (consume unos 1.5 mA durante ~2 ms).
# Errores: captura OSError dentro de read(); el contador `errors` sube y se
#   conserva la ultima medida buena.
# Quien la usa: control.py (`app.climate.read()`) y app.py al armarla.
# Ejemplo real: ClimateSensor(cfg.PIN_DHT, cfg.DHT_MIN_S).
class ClimateSensor:
    # DHT22 con cache: el sensor no admite mas de una lectura cada 2 s.
    #
    # El DHT22 es digital: no usa ADC. Su linea de datos es un solo cable
    # bidireccional que necesita una resistencia pull-up de 4.7 kohm a 10 kohm
    # hacia 3.3 V para que el nivel "en reposo" sea 1. El modulo de Wokwi ya la
    # trae; en una placa real hay que agregarla o el sensor lee basura.

    # __init__: crea el DHT22 y prepara la cache.
    # Entradas: pin (GP28), min_interval_s (2 s; rango 2..60).
    # Salidas: ninguna.
    # Efectos: importa `dht` (solo cuando se usa, para ahorrar RAM al arrancar),
    #   crea el objeto DHT22 y deja la cache vacia (_t, _h, _last en None).
    # Errores: ImportError si el firmware no trae el modulo dht; OSError no,
    #   porque el constructor no mide.
    def __init__(self, pin, min_interval_s=2):
        # Import perezoso: si nunca se usa el clima, el modulo no ocupa RAM.
        import dht

        self.dev = dht.DHT22(Pin(pin))
        # min_ms: el intervalo minimo pasado a milisegundos.
        # int(2 x 1000) = 2000 ms. Se guarda ya convertido para no multiplicar
        # en cada vuelta (la comparacion ocurre una vez por segundo).
        self.min_ms = int(min_interval_s * cfg.MS_PER_S)
        # Cache: ultima temperatura (C) y humedad (%), None = todavia sin dato.
        self._t = None
        self._h = None
        # _last: instante (ticks_ms) de la ultima lectura INTENTADA. None = el
        # sensor nunca se leyo desde el arranque.
        self._last = None
        # errors: cuantas lecturas fallaron. Es solo diagnostico; no corta nada.
        self.errors = 0

    # read: devuelve la temperatura y la humedad, usando cache si hace menos de
    # 2 s de la ultima lectura.
    # Entradas: ninguna.
    # Salidas: (temp_c, hum_pct) con un decimal cada uno; (None, None) antes de
    #   la primera lectura buena o si todas fallaron.
    # Efectos: cada 2 s como mucho, mide el sensor (bloquea ~2 ms) y actualiza
    #   la cache; en falla solo suma `errors`.
    # Errores: OSError del DHT22 (sensor desconectado, cable largo o checksum
    #   mal) se captura; no se propaga.
    # Quien la usa: control._read_sensors, una vez por segundo.
    # Ejemplo real: primera llamada -> mide y devuelve (28.5, 61.0); la llamada
    #   del segundo siguiente -> (28.5, 61.0) sin tocar el sensor.
    def read(self):
        # ticks_ms(): milisegundos desde el arranque. Es un contador que se
        # desborda (vuelve a 0) cada ~12 dias; por eso nunca se resta directo.
        ahora = time.ticks_ms()
        # Hay que medir si nunca se midio (None) o si pasaron al menos
        # min_ms = 2000 ms. ticks_diff(ahora, _last) hace la resta segura
        # aunque el contador haya dado la vuelta.
        if self._last is None or time.ticks_diff(ahora, self._last) >= self.min_ms:
            # Se anota el instante ANTES de medir: si la lectura falla, el
            # proximo intento espera otros 2 s en vez de reintentar en cada
            # vuelta del ciclo (1 s) y saturar el sensor.
            self._last = ahora
            # La conversion del DHT22 puede fallar por ruido o cable suelto;
            # el try evita que una falla del clima tumbe todo el ciclo.
            try:
                # measure() dispara la conversion; temperature() y humidity()
                # leen el resultado. round(x, 1) deja 28.46 -> 28.5.
                self.dev.measure()
                self._t = round(self.dev.temperature(), 1)
                self._h = round(self.dev.humidity(), 1)
            # OSError = el sensor no respondio o el checksum no cuadro. No se
            # borra la cache: se mantiene la ultima medida buena y solo sube
            # el contador de errores.
            except OSError:
                self.errors += 1
        # Con o sin medicion nueva, se devuelve lo que hay en cache.
        return self._t, self._h


# VehicleSensor: detecta si hay un vehiculo en la plaza con un HC-SR04.
#
# Entradas del constructor: `trig` (GP17, salida), `echo` (GP16, entrada) y
#   `umbral_cm` (distancia por debajo de la cual hay vehiculo; 60.0 cm).
# Salidas: `distance_cm()` devuelve cm (float con 1 decimal) o None;
#   `present(cm)` devuelve True/False.
# Efectos secundarios: mueve TRIG y espera el eco (bloquea hasta 30 ms).
# Errores: no lanza; el timeout se traduce a None.
# Quien la usa: control.py (`app.vehicle.distance_cm()` y `.present(dist)`).
# Ejemplo real: VehicleSensor(cfg.PIN_TRIG, cfg.PIN_ECHO, cfg.VEHICLE_DIST_CM).
class VehicleSensor:
    # HC-SR04: mide la distancia al vehiculo estacionado en la plaza.
    #
    # Secuencia fisica de una medicion:
    #   1. TRIG en 0 durante SONAR_SETTLE_US = 2 us (sensor en reposo);
    #   2. TRIG en 1 durante SONAR_TRIG_US = 10 us: el sensor emite 8 pulsos
    #      de ultrasonido a 40 kHz;
    #   3. TRIG vuelve a 0 y ECHO se pone en 1 mientras espera el eco;
    #   4. el ancho del pulso de ECHO es el tiempo de ida y vuelta del sonido;
    #   5. duracion / 58.0 = centimetros.
    #
    # Por que 58: el sonido viaja a 343 m/s = 0.0343 cm/us; como recorre dos
    # veces la distancia (ida y vuelta), 1 cm tarda 2 / 0.0343 = 58.3 us.
    # Ejemplo: eco de 2000 us -> 2000 / 58 = 34.5 cm.
    #
    # El pin ECHO es una SALIDA del modulo (push-pull), asi que no necesita
    # pull-up. OJO en la placa real: el HC-SR04 alimentado a 5 V devuelve 5 V
    # en ECHO y la Pico tolera 3.3 V; hace falta un divisor de tension.

    # __init__: configura TRIG como salida en 0 y ECHO como entrada.
    # Entradas: trig (GP17), echo (GP16), umbral_cm (cm, 10..200, ejemplo 60.0).
    # Salidas: ninguna.
    # Efectos: deja TRIG en 0 (sensor en reposo, no emite) y ECHO en escucha.
    # Errores: ValueError si el pin no existe.
    def __init__(self, trig, echo, umbral_cm):
        # value=0 arranca el pin en bajo: un TRIG en alto al encender dispararia
        # una medicion fantasma.
        self.trig = Pin(trig, Pin.OUT, value=0)
        self.echo = Pin(echo, Pin.IN)
        # Umbral de presencia. 60 cm: menos que eso se considera "auto en la
        # plaza"; mas, plaza libre (o auto en la vereda de al lado).
        self.umbral_cm = umbral_cm
        # Ultima distancia valida. Si una medicion falla, este valor NO se
        # borra: distance_cm() devuelve None, pero last_cm conserva lo ultimo
        # bueno para diagnostico.
        self.last_cm = None

    # distance_cm: dispara una medicion y devuelve la distancia.
    # Entradas: ninguna.
    # Salidas: cm (float, 1 decimal) o None si no hubo eco en 30000 us.
    # Efectos: 3 cambios en TRIG, hasta 30 ms de espera y una escritura en
    #   self.last_cm cuando la medicion sale bien.
    # Errores: no lanza; el timeout o el error del pulso se devuelven como None.
    # Quien la usa: control._read_sensors, una vez por segundo (el HC-SR04
    #   necesita unos 60 ms entre disparos; 1 s sobra).
    # Ejemplo real: eco de 1984 us -> 1984 / 58.0 = 34.2 -> devuelve 34.2.
    def distance_cm(self):
        # 1) Reposo: TRIG en bajo al menos 2 us para que el sensor se calme.
        self.trig.value(0)
        time.sleep_us(cfg.SONAR_SETTLE_US)
        # 2) Pulso de disparo de 10 us: el datasheet pide minimo 10 us; uno
        # mas corto puede no arrancar la medicion.
        self.trig.value(1)
        time.sleep_us(cfg.SONAR_TRIG_US)
        self.trig.value(0)
        # 3) Cronometro: mide cuanto tiempo ECHO queda en 1 (nivel alto),
        # con un tope de 30000 us = 30 ms (unos 5 m de alcance). Devuelve la
        # duracion en microsegundos, o un numero negativo si se agota el
        # tiempo o la senal no es un pulso valido (-1 = timeout, -2 = error).
        dur = time_pulse_us(self.echo, 1, cfg.SONAR_TIMEOUT_US)
        # 4) Duracion negativa = no volvio el eco: plaza vacia, objeto fuera de
        # alcance o sensor desconectado. None (y no 0) para no confundir "sin
        # dato" con "pegado al sensor"; la FSM lo trata como "sin vehiculo".
        if dur < 0:
            return None
        # 5) Conversion a centimetros con 1 decimal (34.16 -> 34.2) y se
        # guarda como ultima distancia valida.
        self.last_cm = round(dur / cfg.SONAR_CM_DIVISOR, 1)
        return self.last_cm

    # present: decide si la distancia medida equivale a "hay vehiculo".
    # Entradas: cm (float o None, tal como lo devuelve distance_cm()).
    # Salidas: True si hay vehiculo, False si no o si no hubo dato.
    # Efectos: ninguno; es una comparacion pura.
    # Errores: no lanza; `cm is not None` protege la comparacion, porque en
    #   Python `None < 60.0` lanzaria TypeError.
    # Quien la usa: control._read_sensors (arma el campo "vehicle").
    # Ejemplo real: present(34.2) -> True; present(85.0) -> False;
    #   present(None) -> False (sin dato = sin vehiculo, decision segura).
    def present(self, cm):
        # Se exige que haya dato Y que la distancia sea menor al umbral.
        # Un None cae en la primera condicion y devuelve False, de modo que un
        # sensor roto nunca "inventa" un vehiculo ni bloquea la carga.
        return cm is not None and cm < self.umbral_cm
