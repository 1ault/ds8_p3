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

import time

from machine import ADC, Pin, time_pulse_us

import config as cfg
import microgrid


class SolarSensor:
    # LDR en divisor de tension. Mas luz -> mayor tension en AO.
    #
    #     El modulo de Wokwi (wokwi-photoresistor-sensor) entrega mas tension con
    #     menos luz, por eso se invierte la escala.

    def __init__(self, pin, pv_max_kw):
        self.adc = ADC(Pin(pin))
        self.pv_max_kw = pv_max_kw

    def read_kw(self):
        raw = self.adc.read_u16()
        return microgrid.adc_a_kw(cfg.ADC_MAX - raw, self.pv_max_kw), raw


class LoadSensor:
    # Potenciometro que simula el medidor de demanda del edificio.

    def __init__(self, pin, load_max_kw):
        self.adc = ADC(Pin(pin))
        self.load_max_kw = load_max_kw

    def read_kw(self):
        raw = self.adc.read_u16()
        return microgrid.adc_a_kw(raw, self.load_max_kw), raw


class ClimateSensor:
    # DHT22 con cache: el sensor no admite mas de una lectura cada 2 s.

    def __init__(self, pin, min_interval_s=2):
        import dht

        self.dev = dht.DHT22(Pin(pin))
        self.min_ms = int(min_interval_s * cfg.MS_PER_S)
        self._t = None
        self._h = None
        self._last = None
        self.errors = 0

    def read(self):
        ahora = time.ticks_ms()
        if self._last is None or time.ticks_diff(ahora, self._last) >= self.min_ms:
            self._last = ahora
            try:
                self.dev.measure()
                self._t = round(self.dev.temperature(), 1)
                self._h = round(self.dev.humidity(), 1)
            except OSError:
                self.errors += 1
        return self._t, self._h


class VehicleSensor:
    # HC-SR04: mide la distancia al vehiculo estacionado en la plaza.

    def __init__(self, trig, echo, umbral_cm):
        self.trig = Pin(trig, Pin.OUT, value=0)
        self.echo = Pin(echo, Pin.IN)
        self.umbral_cm = umbral_cm
        self.last_cm = None

    def distance_cm(self):
        self.trig.value(0)
        time.sleep_us(cfg.SONAR_SETTLE_US)
        self.trig.value(1)
        time.sleep_us(cfg.SONAR_TRIG_US)
        self.trig.value(0)
        dur = time_pulse_us(self.echo, 1, cfg.SONAR_TIMEOUT_US)
        if dur < 0:
            return None
        self.last_cm = round(dur / cfg.SONAR_CM_DIVISOR, 1)
        return self.last_cm

    def present(self, cm):
        return cm is not None and cm < self.umbral_cm
