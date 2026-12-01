# Reloj del nodo: sincronizacion NTP y marcas de tiempo atomicas.
#
# La Pico W no tiene bateria de RTC: al arrancar el reloj vale 2021-01-01.
# Tras conectarse al WiFi se sincroniza por NTP (UTC). Cada registro lleva:
#
#   * `ts_ms` milisegundos UNIX (UTC) como ENTERO, derivados de UNA sola
#            lectura de ticks_ms sobre una base anclada al RTC (por eso
#            "atomicas": no se mezclan dos instantes distintos al armar la marca).
#            Se usa entero porque los float de la Pico son de 32 bits: un
#            timestamp UNIX en float pierde hasta 128 s de precision.
#   * `seq`  contador monotono persistido en flash: ordena los registros aun
#            si el reloj se corrige hacia atras tras una resincronizacion.
#   * `sync` indica si la marca proviene de un reloj sincronizado.

import time

import config as cfg

# MicroPython en rp2 usa la epoca 2000-01-01; UNIX usa 1970-01-01.
_EPOCH_OFFSET = 946684800 if time.gmtime(0)[0] == 2000 else 0


class Clock:
    def __init__(self):
        self.synced = False
        self._base_s = 0
        self._base_ticks = time.ticks_ms()
        self.last_error = ""
        self.source = "rtc"

    def sync(self, host=cfg.NTP_HOST):
        # Sincroniza el RTC con NTP. Devuelve True si lo logra.
        try:
            import ntptime

            ntptime.host = host
            ntptime.settime()
            self.synced = True
            self._rebase()
            return True
        except Exception as exc:  # noqa: BLE001 - sin red / timeout
            self.last_error = str(exc)
            return False

    def sync_http(self, host=cfg.HTTP_TIME_HOST):
        # Respaldo: toma la hora de la cabecera HTTP `Date` (precision 1 s).
        #
        #         Se usa cuando la red bloquea UDP/123 (NTP). Ajusta el RTC en UTC.
        import socket

        meses = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep",
                 "Oct", "Nov", "Dec")
        s = None
        try:
            addr = socket.getaddrinfo(host, 80)[0][-1]
            s = socket.socket()
            s.settimeout(cfg.HTTP_TIME_TIMEOUT_S)
            s.connect(addr)
            s.send(b"HEAD / HTTP/1.0\r\nHost: " + host.encode() + b"\r\n\r\n")
            cab = s.recv(1024).decode()
            for linea in cab.split("\r\n"):
                if linea.lower().startswith("date:"):
                    # Date: Sat, 28 Nov 2026 16:30:12 GMT
                    p = linea.split()
                    d, mes, a = int(p[2]), meses.index(p[3]) + 1, int(p[4])
                    hh, mm, ss = [int(x) for x in p[5].split(":")]
                    import machine

                    machine.RTC().datetime((a, mes, d, 0, hh, mm, ss, 0))
                    self.synced = True
                    self.source = "http"
                    self._rebase()
                    return True
            self.last_error = "sin cabecera Date"
        except Exception as exc:  # noqa: BLE001
            self.last_error = "http: %s" % exc
        finally:
            if s:
                s.close()
        return False

    def sync_any(self, ntp_host=cfg.NTP_HOST):
        # NTP primero (2 intentos); si falla, cabecera HTTP Date.
        for host in (ntp_host, cfg.NTP_HOST_ALT):
            if self.sync(host):
                self.source = "ntp"
                return True
        return self.sync_http()

    def _rebase(self):
        # Ancla el comienzo exacto de un segundo del RTC a ticks_ms.
        s = time.time()
        while time.time() == s:
            pass
        self._base_s = int(time.time()) + _EPOCH_OFFSET
        self._base_ticks = time.ticks_ms()

    def now(self):
        # Marca atomica: (unix_ms_entero, iso8601).
        dt = time.ticks_diff(time.ticks_ms(), self._base_ticks)
        if not self._base_s:
            self._base_s = int(time.time()) + _EPOCH_OFFSET
            self._base_ticks = time.ticks_ms()
            dt = 0
        ms = self._base_s * 1000 + dt
        return ms, self.iso(ms)

    @staticmethod
    def iso(ms):
        t = time.gmtime(ms // 1000 - _EPOCH_OFFSET)
        return "%04d-%02d-%02dT%02d:%02d:%02d.%03dZ" % (
            t[0], t[1], t[2], t[3], t[4], t[5], ms % 1000)
