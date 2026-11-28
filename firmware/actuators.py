"""Actuadores del punto de carga.

| Actuador          | Funcion                                   | Interfaz        |
|-------------------|-------------------------------------------|-----------------|
| Modulo rele       | contactor de potencia hacia el vehiculo   | GP2             |
| Servo SG90        | bloqueo mecanico del conector             | GP3 (PWM 50Hz)  |
| LED RGB           | color de estado del cargador              | GP22/21/20 PWM  |
| Buzzer piezo      | avisos y alarma de falla                  | GP6 (PWM)       |
| LCD 16x2 I2C      | potencias, estado y energia de la sesion  | I2C0 GP4/GP5    |

Los patrones temporales (parpadeo, sirena) corren como tareas de asyncio
para no bloquear el ciclo de control.
"""

import asyncio

from machine import PWM, Pin

# Colores por estado (R, G, B) en 0..255
COLORES = {
    "AVAILABLE": (0, 255, 0),      # verde: libre
    "CONNECTED": (0, 180, 255),    # cian: vehiculo conectado
    "CHARGING": (0, 0, 255),       # azul: cargando
    "PAUSED": (255, 160, 0),       # ambar: sin potencia suficiente
    "FAULT": (255, 0, 0),          # rojo: falla
    "BOOT": (255, 255, 255),
    "OFF": (0, 0, 0),
}


class Contactor:
    """Rele que energiza la salida del cargador."""

    def __init__(self, pin):
        self.pin = Pin(pin, Pin.OUT, value=0)
        self.closed = False

    def set(self, cerrado):
        cerrado = bool(cerrado)
        if cerrado != self.closed:
            self.pin.value(1 if cerrado else 0)
            self.closed = cerrado
            return True
        return False


class ConnectorLock:
    """Servo que traba el conector mientras hay sesion (como un Tipo 2)."""

    LOCK_DEG = 90
    UNLOCK_DEG = 0

    def __init__(self, pin):
        self.pwm = PWM(Pin(pin))
        self.pwm.freq(50)
        self.locked = None
        self.set(False)

    def _deg(self, grados):
        # 0.5 ms .. 2.5 ms dentro de un periodo de 20 ms
        us = 500 + int(grados / 180 * 2000)
        self.pwm.duty_u16(int(us / 20000 * 65535))

    def set(self, trabado):
        trabado = bool(trabado)
        if trabado != self.locked:
            self._deg(self.LOCK_DEG if trabado else self.UNLOCK_DEG)
            self.locked = trabado
            return True
        return False


class StatusLed:
    """LED RGB de catodo comun con PWM por canal y parpadeo opcional."""

    def __init__(self, r, g, b):
        self.ch = []
        for p in (r, g, b):
            pwm = PWM(Pin(p))
            pwm.freq(1000)
            pwm.duty_u16(0)
            self.ch.append(pwm)
        self.color = (0, 0, 0)
        self.blink = False
        self._on = True

    def _apply(self, rgb):
        for pwm, v in zip(self.ch, rgb):
            pwm.duty_u16(int(v) * 257)

    def show(self, estado, parpadeo=False):
        self.color = COLORES.get(estado, (0, 0, 0))
        self.blink = parpadeo
        self._apply(self.color)

    async def run(self):
        """Tarea de parpadeo (2 Hz) cuando `blink` esta activo."""
        while True:
            if self.blink:
                self._on = not self._on
                self._apply(self.color if self._on else (0, 0, 0))
            elif not self._on:
                self._on = True
                self._apply(self.color)
            await asyncio.sleep_ms(250)


class Buzzer:
    """Buzzer pasivo: tonos cortos de aviso y sirena de falla."""

    def __init__(self, pin):
        self.pwm = PWM(Pin(pin))
        self.pwm.duty_u16(0)
        self.alarm = False
        self.muted = False

    def _tone(self, freq):
        if freq and not self.muted:
            self.pwm.freq(freq)
            self.pwm.duty_u16(32768)
        else:
            self.pwm.duty_u16(0)

    async def beep(self, freq=2000, ms=120, veces=1):
        for _ in range(veces):
            self._tone(freq)
            await asyncio.sleep_ms(ms)
            self._tone(0)
            await asyncio.sleep_ms(ms)

    async def run(self):
        """Sirena bitonal mientras `alarm` este activo."""
        while True:
            if self.alarm and not self.muted:
                self._tone(1800)
                await asyncio.sleep_ms(300)
                self._tone(1200)
                await asyncio.sleep_ms(300)
            else:
                await asyncio.sleep_ms(200)
            if not self.alarm:
                self._tone(0)


class Display:
    """Interfaz local en el LCD 16x2 (degrada sin pantalla)."""

    NOMBRES = {
        "AVAILABLE": "LIBRE",
        "CONNECTED": "CONECTADO",
        "CHARGING": "CARGANDO",
        "PAUSED": "EN PAUSA",
        "FAULT": "FALLA",
    }

    def __init__(self, i2c, addr):
        self.lcd = None
        try:
            if addr in i2c.scan():
                from lcd_i2c import LcdI2C

                self.lcd = LcdI2C(i2c, addr)
        except OSError:
            self.lcd = None

    def ok(self):
        return self.lcd is not None

    def text(self, l1, l2=""):
        if self.lcd:
            self.lcd.line(0, l1)
            self.lcd.line(1, l2)

    def render(self, snap, pv_kw, load_kw, page):
        """Dos paginas que se alternan: estado/potencia y balance de red."""
        if not self.lcd:
            return
        estado = self.NOMBRES.get(snap["state"], snap["state"])
        if page == 0:
            l1 = "%-9s%5.1fkW" % (estado, snap["charge_kw"])
            if snap["state"] == "FAULT":
                l2 = snap["fault"][:16]
            else:
                l2 = "S%d %5.2fkWh %s" % (snap["session"], snap["session_kwh"],
                                          snap["mode"][:3].upper())
        else:
            l1 = "PV%4.1f Ld%4.1f" % (pv_kw, load_kw)
            l2 = "Red%5.1fkW %s" % (snap["grid_kw"],
                                    "SOBRE" if snap["overload"] else "OK")
        self.text(l1, l2)
