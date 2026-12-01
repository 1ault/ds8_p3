# Logica pura de la microrred y del punto de carga (sin hardware).
#
# Este modulo decide, a partir de las lecturas, cuanta potencia puede entregar
# el cargador y en que estado esta la sesion. No importa `machine`, por eso se
# prueba en CPython con pytest y se ejecuta igual en la Pico W.
#
# Balance de potencia (kW):
#
#     disponible = limite_red + generacion_solar - demanda_edificio
#
#     modo eco    -> solo excedente solar (generacion - demanda)
#     modo normal -> red + solar, respetando el limite contratado
#     modo fast   -> como normal, sin limitar por respuesta a la demanda
#
# Estados del cargador:
#
#     AVAILABLE  sin vehiculo en la plaza
#     CONNECTED  vehiculo presente, sin sesion
#     CHARGING   sesion activa entregando potencia (rele cerrado)
#     PAUSED     sesion activa pero sin potencia suficiente (>= 6 A)
#     FAULT      parada de emergencia o sobretemperatura (requiere reset)

import config as config

AVAILABLE = "AVAILABLE"
CONNECTED = "CONNECTED"
CHARGING = "CHARGING"
PAUSED = "PAUSED"
FAULT = "FAULT"

STATE_CODES = {AVAILABLE: 0, CONNECTED: 1, CHARGING: 2, PAUSED: 3, FAULT: 4}
MODES = ("eco", "normal", "fast")


def clamp(valor, minimo, maximo):
    # Limita `valor` al intervalo [minimo, maximo].
    if valor < minimo:
        return minimo
    if valor > maximo:
        return maximo
    return valor


def adc_a_kw(raw, maximo_kw):
    # Convierte una lectura ADC de 16 bits (0..ADC_MAX) a kW.
    return round(clamp(raw, 0, config.ADC_MAX) / config.ADC_MAX * maximo_kw, 2)


class Settings:
    # Parametros ajustables en caliente por comando.

    def __init__(self, cfg):
        self.mode = cfg.DEFAULT_MODE
        self.grid_limit_kw = cfg.GRID_LIMIT_KW
        self.charger_max_kw = cfg.CHARGER_MAX_KW
        self.charger_min_kw = cfg.CHARGER_MIN_KW
        self.temp_derate_c = cfg.TEMP_DERATE_C
        self.temp_fault_c = cfg.TEMP_FAULT_C
        self.vehicle_dist_cm = cfg.VEHICLE_DIST_CM
        self.tariff = cfg.TARIFF_PER_KWH
        self.dr_limit_kw = None      # respuesta a la demanda (None = sin limite)

    def as_dict(self):
        return {
            "mode": self.mode,
            "grid_limit_kw": self.grid_limit_kw,
            "charger_max_kw": self.charger_max_kw,
            "dr_limit_kw": self.dr_limit_kw,
            "temp_derate_c": self.temp_derate_c,
            "temp_fault_c": self.temp_fault_c,
        }


def power_budget(pv_kw, load_kw, temp_c, s):
    # Potencia que puede tomar el cargador ahora mismo y el motivo.
    #
    #     Devuelve (kw, motivo). `motivo` explica el factor que mas limito, para
    #     mostrarlo en el LCD y en la nube.
    if s.mode == "eco":
        disponible = pv_kw - load_kw
        motivo = "solar"
    else:
        disponible = s.grid_limit_kw + pv_kw - load_kw
        motivo = "grid"

    kw = min(disponible, s.charger_max_kw)
    if kw == s.charger_max_kw:
        motivo = "max"

    if s.dr_limit_kw is not None and s.mode != "fast" and kw > s.dr_limit_kw:
        kw = s.dr_limit_kw
        motivo = "dr"

    if temp_c is not None and temp_c >= s.temp_derate_c and kw > s.charger_max_kw / 2:
        kw = s.charger_max_kw / 2
        motivo = "temp"

    kw = round(max(0.0, kw), 2)
    return kw, motivo


class ChargePoint:
    # Maquina de estados del punto de carga.
    #
    #     `step()` recibe las lecturas y devuelve la lista de eventos generados
    #     (cambios de estado, inicio/fin de sesion, fallas). Los actuadores y la
    #     nube reaccionan a esos eventos; esta clase no conoce el hardware.

    def __init__(self, settings):
        self.s = settings
        self.state = AVAILABLE
        self.session_active = False
        self.session_id = 0
        self.session_kwh = 0.0
        self.session_s = 0
        self.total_kwh = 0.0
        self.charge_kw = 0.0
        self.limit_reason = ""
        self.fault_reason = ""
        self.grid_kw = 0.0           # importacion (+) / exportacion (-)
        self.overload = False
        self._last = None

    # -- ordenes externas (botones, comandos) -------------------------------
    def request_start(self):
        # Inicia sesion si hay vehiculo y no hay falla. Devuelve (ok, msg).
        if self.fault_reason:
            return False, "en falla: %s" % self.fault_reason
        if self.state == AVAILABLE:
            return False, "no hay vehiculo en la plaza"
        if self.session_active:
            return False, "la sesion ya esta activa"
        self.session_active = True
        self.session_id += 1
        self.session_kwh = 0.0
        self.session_s = 0
        return True, "sesion %d iniciada" % self.session_id

    def request_stop(self, motivo="usuario"):
        # Termina la sesion activa. Devuelve (ok, resumen).
        if not self.session_active:
            return False, "no hay sesion activa"
        self.session_active = False
        resumen = self.session_summary()
        resumen["motivo"] = motivo
        return True, resumen

    def toggle_session(self):
        if self.session_active:
            return self.request_stop("boton")
        return self.request_start()

    def trip(self, motivo):
        # Lleva el cargador a FAULT (parada de emergencia, sobretemperatura).
        resumen = None
        if self.session_active:
            _ok, resumen = self.request_stop(motivo)
        self.fault_reason = motivo
        self.charge_kw = 0.0
        return resumen

    def reset_fault(self, temp_c=None):
        if not self.fault_reason:
            return False, "no hay falla"
        if temp_c is not None and temp_c >= self.s.temp_fault_c:
            return False, "temperatura aun alta (%.1f C)" % temp_c
        self.fault_reason = ""
        return True, "falla restablecida"

    def session_summary(self):
        return {
            "session": self.session_id,
            "kwh": round(self.session_kwh, 3),
            "duration_s": self.session_s,
            "cost": round(self.session_kwh * self.s.tariff, 3),
        }

    # -- ciclo de control ---------------------------------------------------
    def step(self, pv_kw, load_kw, temp_c, vehicle, dt_s=1.0):
        # Un ciclo de control. Devuelve lista de (tipo, datos) de eventos.
        eventos = []
        s = self.s

        if temp_c is not None and temp_c >= s.temp_fault_c and not self.fault_reason:
            resumen = self.trip("sobretemperatura")
            eventos.append(("fault", {"reason": "sobretemperatura", "temp_c": temp_c}))
            if resumen:
                eventos.append(("session_end", resumen))

        if self.session_active and not vehicle:
            _ok, resumen = self.request_stop("vehiculo retirado")
            eventos.append(("session_end", resumen))

        budget, motivo = power_budget(pv_kw, load_kw, temp_c, s)

        if self.fault_reason:
            nuevo = FAULT
            self.charge_kw = 0.0
        elif not vehicle:
            nuevo = AVAILABLE
            self.charge_kw = 0.0
        elif not self.session_active:
            nuevo = CONNECTED
            self.charge_kw = 0.0
        elif budget >= s.charger_min_kw:
            nuevo = CHARGING
            self.charge_kw = budget
        else:
            nuevo = PAUSED
            self.charge_kw = 0.0

        self.limit_reason = motivo if nuevo == CHARGING else ""

        if self.session_active:
            self.session_s += int(dt_s)
            kwh = self.charge_kw * dt_s / 3600.0
            self.session_kwh += kwh
            self.total_kwh += kwh

        self.grid_kw = round(load_kw + self.charge_kw - pv_kw, 2)
        sobrecarga = self.grid_kw > s.grid_limit_kw
        if sobrecarga and not self.overload:
            eventos.append(("grid_overload", {"grid_kw": self.grid_kw,
                                              "limit_kw": s.grid_limit_kw}))
        elif self.overload and not sobrecarga:
            eventos.append(("grid_normal", {"grid_kw": self.grid_kw}))
        self.overload = sobrecarga

        if nuevo != self.state:
            eventos.append(("state", {"from": self.state, "to": nuevo,
                                      "charge_kw": self.charge_kw}))
            self.state = nuevo
        return eventos

    def snapshot(self):
        # Estado resumido para telemetria y pantalla.
        return {
            "state": self.state,
            "state_code": STATE_CODES[self.state],
            "charge_kw": self.charge_kw,
            "grid_kw": self.grid_kw,
            "limit_reason": self.limit_reason,
            "fault": self.fault_reason,
            "session": self.session_id if self.session_active else 0,
            "session_kwh": round(self.session_kwh, 3),
            "session_s": self.session_s,
            "total_kwh": round(self.total_kwh, 3),
            "mode": self.s.mode,
            "overload": self.overload,
        }
