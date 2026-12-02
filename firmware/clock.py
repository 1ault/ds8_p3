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
#
# QUE HACE ESTE ARCHIVO
# ---------------------
# Convierte "que hora es" en los dos formatos que usa el resto del firmware:
#   1. `ts_ms`: entero de milisegundos desde 1970-01-01 00:00:00 UTC. Es el
#      que viaja en el CSV y en los JSON MQTT: se compara y se ordena con
#      aritmetica entera, sin ambiguedades de zona horaria.
#   2. `iso`: el mismo instante como texto ISO-8601 legible:
#      "2026-11-28T16:30:12.480Z". La "T" separa fecha y hora, el punto separa
#      los milisegundos y la "Z" final significa UTC (zona cero).
#
# Conviven DOS relojes:
#   * el RTC (Real Time Clock) del chip: un reloj de fecha y hora que se pone
#     en hora por NTP o por HTTP y sigue contando mientras la placa tiene
#     corriente; al arrancar sin sincronizar vale 2021-01-01.
#   * ticks_ms: un contador de milisegundos que arranca en 0 al encender y se
#     desborda (vuelve a 0) cada 2**30 ms, unos 12.4 dias.
# `_rebase()` los amarra: guarda el segundo EXACTO del RTC y el tick que habia
# en ese instante. A partir de ahi `now()` suma solo `ticks_diff`, que es
# aritmetica de enteros barata y correcta aunque ticks_ms se desborde.
#
# QUIEN LO USA
# ------------
#   app.py             crea `self.clock = Clock()`; `_stamp()` y `_log_local()`
#                      llaman `now()` y copian `synced` en cada JSON.
#   network_runner.py  si `clock.synced` es False, reintenta `sync_any()` cada
#                      ciclo de red y registra `source` y `last_error`.
#   app.py (run)       al arrancar: `sync_any(cfg.NTP_HOST)` antes del evento
#                      `boot`, para que la primera marca ya sea real.
#
# ANALOGIA COTIDIANA
# ------------------
# Es el reloj de la cocina que se atrasa cuando se corta la luz. Al volver la
# corriente nadie sabe la hora exacta; entonces se llama por telefono a la
# senal horaria (NTP) y se pone el reloj al segundo. Como el reloj de la cocina
# solo muestra minutos, para cronometrar la cocion se usa aparte el cronometro
# del microondas (ticks_ms): se pone en marcha justo cuando el reloj marca un
# segundo redondo y desde entonces se cuenta con el cronometro, que no se
# atrasa. `now()` es mirar el reloj de pared y el cronometro a la vez para
# anotar "que hora fue" con precision de milisegundos.
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - Epoca (epoch): instante que se toma como cero de un calendario. UNIX usa
#   1970-01-01 00:00:00 UTC; MicroPython en rp2 usa 2000-01-01 00:00:00.
#   Analogia: el "cero" de una cinta metrica. Ejemplo: ts_ms=1795978212480
#   cuenta desde 1970; el RTC de la Pico cuenta desde 2000.
# - UNIX time: segundos (o milisegundos) transcurridos desde la epoca UNIX.
#   Analogia: el odometro de un auto. Ejemplo: 1795978212480 ms = 2026-11-29.
# - UTC: hora universal coordinada, sin zona ni horario de verano. Analogia:
#   el meridiano de Greenwich como referencia de todos los relojes. Bogota esta
#   en UTC-5: las 11:30 de Bogota son las 16:30 UTC.
# - GMT: nombre historico de la zona cero; en la cabecera HTTP aparece como
#   sufijo ("... 16:30:12 GMT") y significa lo mismo que UTC.
# - NTP: Network Time Protocol, protocolo para preguntar la hora exacta por
#   Internet (UDP puerto 123). Analogia: llamar a la senal horaria. Ejemplo:
#   `ntptime.settime()` con host "pool.ntp.org".
# - UDP: transporte de red sin conexion ni confirmacion; cada paquete va por su
#   cuenta. Analogia: mandar postales sueltas. NTP lo usa por ser rapido.
# - RTC: reloj de tiempo real del chip; guarda ano, mes, dia y hora. Analogia:
#   el reloj de pared con calendario. Ejemplo: `machine.RTC().datetime(...)`.
# - tick: unidad minima del contador de tiempo del sistema (1 ms en la Pico).
#   Analogia: cada "tic" de un metronomo.
# - ticks_ms(): funcion de MicroPython que devuelve los milisegundos desde el
#   encendido (entero, se desborda). Ejemplo: 812345.
# - ticks_diff(a, b): resta dos ticks teniendo en cuenta el desbordamiento.
#   Analogia: contar vueltas al tablero. Ejemplo: si a=5 y b=2**30-3, da 8.
# - Desbordamiento (wrap): que un contador vuelva a 0 al llegar a su maximo.
#   Analogia: el cuentakilometros que vuelve a cero. En la Pico pasa cada
#   2**30 ms = 1073741824 ms = 12.4 dias.
# - Marca atomica: valor armado con UNA sola referencia temporal, sin mezclar
#   dos lecturas distintas del reloj. Analogia: sellar un documento con una
#   sola estampilla, no con dos. Ejemplo: `_stamp()` pide `now()` una vez.
# - float de 32 bits: numero decimal que guarda MicroPython; con ~7 digitos
#   utiles no alcanza para milisegundos UNIX (13 digitos). Analogia: una regla
#   que solo marca centimetros. Por eso ts_ms es int.
# - ISO-8601: norma para escribir fechas como 2026-11-28T16:30:12.480Z.
# - Cabecera HTTP: linea de metadatos que acompana una respuesta web. La
#   cabecera `Date` trae la hora del servidor. Analogia: el remito que viene
#   pegado al paquete. Ejemplo: "Date: Sat, 28 Nov 2026 16:30:12 GMT".
# - socket: conexion de red de bajo nivel (IP + puerto). Analogia: el tubo por
#   el que se habla. Ejemplo: socket a www.google.com:80.
# - DNS / getaddrinfo: traduce un nombre ("www.google.com") a una direccion IP.
#   Analogia: la guia telefonica. Ejemplo: getaddrinfo(host, 80)[0][-1].
# - Rebase / ancla: fijar la relacion entre dos relojes. Analogia: clavar una
#   estaca para medir desde ahi. Ejemplo: `_rebase()` guarda base_s y base_ticks.
# - Respaldo (fallback): plan B cuando el plan A falla. Ejemplo: si NTP no
#   responde, se pide la hora por la cabecera HTTP `Date`.

import time

# config.py es el unico lugar con los hosts y timeouts: aqui no hay valores
# magicos. Se importa como `cfg` (alias corto) para escribir cfg.NTP_HOST.
import config as cfg

# MicroPython en rp2 usa la epoca 2000-01-01; UNIX usa 1970-01-01.
# 946684800 son los segundos entre ambas fechas (30 anos, con bisiestos).
# En CPython time.gmtime(0) ya es 1970, por eso el offset queda en 0.
#
# Cuenta exacta: del 1/1/1970 al 1/1/2000 hay 30 anos; los bisiestos 1972,
# 1976, 1980, 1984, 1988, 1992 y 1996 suman 7 dias extra:
#   30 * 365 + 7 = 10957 dias
#   10957 * 24 * 3600 = 946684800 segundos
# (2000 no es bisiesto: divisible por 100 y no por 400.)
#
# Por que se autodetecta: el mismo archivo corre en la Pico (epoca 2000) y en
# la PC con CPython para las pruebas (epoca 1970). `time.gmtime(0)` devuelve
# el 1/1/1970 en CPython y el 1/1/2000 en MicroPython; mirando el ano se elige
# el offset correcto sin preguntar por la plataforma.
#
# Uso: `int(time.time()) + _EPOCH_OFFSET` pasa la hora del dispositivo a
# segundos UNIX; `ms // 1000 - _EPOCH_OFFSET` hace el camino inverso antes de
# llamar a gmtime. Si se cambia el valor a mano, todas las fechas se corren
# 30 anos; si se deja en 0 en la Pico, los registros de 2026 aparecen en 1996.
_EPOCH_OFFSET = 946684800 if time.gmtime(0)[0] == 2000 else 0


# Clock: unica fuente de hora del nodo.
#
# Mantiene tres datos de estado:
#   * `synced` (bool): True solo si el RTC fue puesto en hora por NTP o HTTP.
#   * `_base_s` (int): segundos UNIX del ancla; 0 = todavia sin ancla.
#   * `_base_ticks` (int): valor de ticks_ms en el instante del ancla.
# Ademas publica `last_error` (texto del ultimo fallo) y `source`
# ("rtc", "ntp" o "http"), que network_runner.py imprime en la consola.
#
# Se crea una sola vez en App.__init__ (`self.clock = Clock()`); no usa
# hardware propio: solo el RTC interno y el contador de ticks.
class Clock:
    # Constructor: deja el reloj en modo "sin sincronizar".
    #
    # Entradas: ninguna.
    # Salidas: el objeto (no devuelve nada util).
    # Efectos: NINGUNO sobre el hardware; solo toma una lectura de ticks_ms
    # para que el objeto sea usable desde el primer segundo.
    # Errores: no lanza.
    # Quien lo usa: app.py, al construir la App.
    # Ejemplo real: `self.clock = Clock()`.
    def __init__(self):
        # Aun no se pregunto la hora a nadie: `synced=False` hace que la
        # telemetria publique "synced": false y que network_runner reintente.
        self.synced = False
        # Segundos UNIX del ancla. 0 es "sin ancla todavia"; now() lo detecta.
        self._base_s = 0
        # Referencia de ticks al arrancar. No es el ancla definitiva: sirve
        # para calcular la primera marca si alguien llama now() antes del sync.
        self._base_ticks = time.ticks_ms()
        # Texto del ultimo error de sincronizacion ("" si nunca fallo). Se
        # muestra en consola desde network_runner; no va en la telemetria.
        self.last_error = ""
        # Origen de la hora: "rtc" = solo reloj interno (aproximado).
        self.source = "rtc"
        # ticks_ms de la ultima sincronizacion buena (None = nunca). Con esto
        # network_runner sabe cuando toca volver a pedir la hora.
        self.sync_ticks = None
        # Funcion que se llama antes de cada intento de sincronizacion, que
        # bloquea unos segundos. La App le pone "alimentar el watchdog" para
        # que una red lenta no reinicie la placa. Por defecto no hace nada.
        self.alimentar = lambda: None

    # needs_resync: dice si ya toca volver a pedir la hora.
    # Entradas: cada_s (segundos entre sincronizaciones, CLOCK_RESYNC_S).
    # Salidas: True si nunca se sincronizo o si paso mas de cada_s.
    # Ejemplo: tras 31 minutos con cada_s=1800 -> True.
    def needs_resync(self, cada_s):
        # Nunca sincronizado: toca ahora mismo.
        if not self.synced or self.sync_ticks is None:
            return True
        return time.ticks_diff(time.ticks_ms(), self.sync_ticks) > cada_s * 1000

    # sync: pone el RTC en hora preguntando a un servidor NTP.
    #
    # Entradas: `host` (texto DNS; por defecto cfg.NTP_HOST = "pool.ntp.org").
    # Salidas: True si el RTC quedo en hora; False si no.
    # Efectos secundarios: abre un socket UDP contra el puerto 123 del host,
    # escribe el RTC del chip, reancla la base (ticks_ms) y deja `synced=True`.
    # Errores: NO propaga; cualquier excepcion (sin red, timeout, DNS) se
    # guarda como texto en `last_error` y se devuelve False.
    # Quien lo usa: sync_any() y, a traves suyo, app.run() y network_runner.
    # Ejemplo real: `self.sync("pool.ntp.org")` -> True a los 0.3 s.
    def sync(self, host=cfg.NTP_HOST):
        # Sincroniza el RTC con NTP. Devuelve True si lo logra.
        # El import va DENTRO de la funcion: si el firmware no trae el modulo
        # ntptime, el error se captura abajo en vez de romper el arranque.
        try:
            import ntptime

            # ntptime usa un host global; se apunta al pedido antes de llamar.
            ntptime.host = host
            # settime() hace la consulta UDP/123 y escribe machine.RTC().
            ntptime.settime()
            # Si llego hasta aca, el RTC ya tiene la hora UTC del servidor.
            self.synced = True
            # Rearma el ancla RTC <-> ticks para que now() sea exacto.
            self._rebase()
            return True
        # Cualquier fallo de red (DNS, timeout, UDP bloqueado) cae aca: no se
        # propaga, se anota el motivo y se devuelve False para probar el
        # siguiente host o el respaldo HTTP.
        except Exception as exc:  # noqa: BLE001 - sin red / timeout
            self.last_error = str(exc)
            return False

    # sync_http: respaldo de hora usando la cabecera `Date` de un sitio web.
    #
    # Entradas: `host` (texto DNS; por defecto cfg.HTTP_TIME_HOST =
    # "www.google.com") y `port` (80; el backend local usa
    # cfg.HTTP_TIME_LOCAL_PORT).
    # Salidas: True si logro leer la cabecera y ajustar el RTC; False si no.
    # Efectos secundarios: conexion TCP al puerto 80, peticion HEAD, escritura
    # del RTC con `machine.RTC().datetime(...)`, `source="http"` y reancla.
    # Precision: 1 segundo (la cabecera no trae fracciones).
    # Errores: no propaga; deja el motivo en `last_error` ("http: ..." o
    # "sin cabecera Date") y devuelve False.
    # Quien lo usa: sync_any(), como plan B cuando NTP esta bloqueado.
    # Ejemplo real: `self.sync_http("www.google.com")` -> True.
    def sync_http(self, host=cfg.HTTP_TIME_HOST, port=80):
        # Respaldo: toma la hora de la cabecera HTTP `Date` (precision 1 s).
        #
        #         Se usa cuando la red bloquea UDP/123 (NTP). Ajusta el RTC en UTC.
        # El import va dentro de la funcion: socket solo se necesita aca y
        # asi no ocupa RAM cuando la sincronizacion fue por NTP.
        import socket

        # Los 12 nombres de mes que usa la cabecera HTTP (en ingles y con
        # mayuscula inicial). `meses.index(p[3])` los convierte a 1..12.
        meses = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep",
                 "Oct", "Nov", "Dec")
        # `s` se inicializa en None para que el finally sepa si hay socket
        # que cerrar aunque la conexion falle a mitad de camino.
        s = None
        # Todo el protocolo va en un try: la red es lo mas fragil del sistema y
        # un error aca solo debe significar "reloj sin sincronizar".
        try:
            # getaddrinfo resuelve el nombre DNS a (familia, tipo, proto,
            # canonname, sockaddr); [0][-1] toma la sockaddr (IP, puerto).
            addr = socket.getaddrinfo(host, port)[0][-1]
            # Socket TCP por defecto (SOCK_STREAM).
            s = socket.socket()
            # Limite de espera para no colgar el arranque si el sitio no
            # responde: cfg.HTTP_TIME_TIMEOUT_S = 8 s.
            s.settimeout(cfg.HTTP_TIME_TIMEOUT_S)
            # Conecta al servidor web (IP y puerto ya resueltos).
            s.connect(addr)
            # HEAD pide solo las cabeceras, sin el cuerpo HTML: menos datos y
            # menos tiempo. HTTP/1.0 cierra la conexion al terminar.
            s.send(b"HEAD / HTTP/1.0\r\nHost: " + host.encode() + b"\r\n\r\n")
            # Hasta 1024 bytes de respuesta; alcanza para las cabeceras.
            cab = s.recv(1024).decode()
            # Las cabeceras vienen separadas por CRLF (\r\n): se recorren una
            # por una buscando la que empieza con "date:".
            for linea in cab.split("\r\n"):
                # Se compara en minusculas para no depender de si el servidor
                # manda "Date:" o "date:".
                if linea.lower().startswith("date:"):
                    # Date: Sat, 28 Nov 2026 16:30:12 GMT
                    # p = ["Date:", "Sat,", "28", "Nov", "2026", "16:30:12", "GMT"]
                    p = linea.split()
                    # posiciones 2, 3 y 4: dia, mes (texto) y ano.
                    # meses.index(...) + 1 pasa "Nov" a 11 (enero = 1).
                    d, mes, a = int(p[2]), meses.index(p[3]) + 1, int(p[4])
                    # posicion 5: "hh:mm:ss" -> tres enteros por separado.
                    hh, mm, ss = [int(x) for x in p[5].split(":")]
                    import machine

                    # La tupla del RTC es (ano, mes, dia, dia_de_semana, hora,
                    # minuto, segundo, subsegundo). El dia de semana se pone 0
                    # porque el RTC lo recalcula; la hora ya es UTC (GMT).
                    machine.RTC().datetime((a, mes, d, 0, hh, mm, ss, 0))
                    # Desde aca la hora es confiable (con 1 s de precision).
                    self.synced = True
                    # Se anota el origen para el log de network_runner.
                    self.source = "http"
                    # Rearma el ancla RTC <-> ticks.
                    self._rebase()
                    return True
            # Si se leyo la respuesta pero no habia cabecera Date (servidor
            # raro o respuesta de error), se deja el motivo y se devuelve False.
            self.last_error = "sin cabecera Date"
        # Cualquier fallo de red o de formato cae aca. Se prefija "http: " para
        # distinguirlo de los errores de NTP en la consola.
        except Exception as exc:  # noqa: BLE001
            self.last_error = "http: %s" % exc
        # El finally se ejecuta siempre (haya exito o error): cierra el socket
        # si se llego a crear, para no dejar la conexion abierta.
        finally:
            # `s` es None si getaddrinfo fallo antes de crear el socket.
            if s:
                s.close()
        # Llegar aca significa que no se pudo sincronizar por HTTP.
        return False

    # sync_any: estrategia completa de sincronizacion, en orden de preferencia.
    #
    # Entradas: `ntp_host` (texto DNS; por defecto cfg.NTP_HOST).
    # Salidas: True si alguno de los metodos funciono; False si todos fallaron.
    # Efectos: prueba NTP contra dos servidores y, si ambos fallan, prueba la
    # cabecera HTTP. Sin internet, en modo hibrido, le pide la hora al
    # backend local. Deja `source` en "ntp", "http" o "local".
    # Errores: no lanza; los motivos quedan en `last_error`.
    # Quien lo usa: app.run() al arrancar y network_runner.py en cada ciclo.
    # Ejemplo real: `self.clock.sync_any(cfg.NTP_HOST)` -> True, source="ntp".
    def sync_any(self, ntp_host=cfg.NTP_HOST):
        # NTP primero (2 intentos); si falla, cabecera HTTP Date.
        # Se prueban el host pedido y el alternativo (cfg.NTP_HOST_ALT =
        # "time.google.com"): si el pool.ntp.org esta bloqueado, Google suele
        # responder. El orden importa: NTP da precision de milisegundos.
        for host in (ntp_host, cfg.NTP_HOST_ALT):
            # Cada intento puede bloquear; antes se alimenta al watchdog.
            self.alimentar()
            # Si este host responde, se anota el origen y se corta la busqueda.
            if self.sync(host):
                self.source = "ntp"
                return True
        # Ningun NTP respondio: la hora por HTTP (1 s).
        self.alimentar()
        # Google respondio: listo.
        if self.sync_http():
            return True
        # Sin broker local configurado no hay a quien mas preguntar.
        if not cfg.MQTT_CA_LOCAL:
            return False
        # Ultimo recurso, sin internet: la hora de la PC donde corre el
        # backend, que responde en la red local del simulador.
        self.alimentar()
        # El backend contesto con su cabecera Date.
        if self.sync_http(cfg.MQTT_LOCAL_HOST, cfg.HTTP_TIME_LOCAL_PORT):
            self.source = "local"
            return True
        return False

    # _rebase: amarra el RTC al contador de ticks.
    #
    # Entradas: ninguna. Usa `time.time()` (RTC) y `time.ticks_ms()`.
    # Salidas: ninguna.
    # Efectos: actualiza `_base_s` (segundos UNIX del ancla) y `_base_ticks`
    # (tick del ancla). A partir de aca now() no vuelve a leer el RTC.
    # Errores: no lanza.
    # Quien lo usa: sync() y sync_http() despues de ajustar el RTC.
    # Ejemplo real: tras `_rebase()`, si base_s=1795978212 y base_ticks=500,
    # a los 480 ms now() devuelve ts_ms = 1795978212000 + 480.
    def _rebase(self):
        # Ancla el comienzo exacto de un segundo del RTC a ticks_ms.
        #
        # Primero se toma el segundo actual del RTC (`s`). Mientras
        # time.time() siga devolviendo lo mismo, se espera girando: asi el
        # ancla cae justo cuando el RTC cambia de segundo, sin fracciones.
        s = time.time()
        # Bucle de espera activa (sin sleep): dura menos de 1 s y evita
        # depender del planificador de asyncio dentro de un sync bloqueante.
        while time.time() == s:
            pass
        # Ya cambio el segundo: se lee el RTC otra vez (entero) y se pasa a
        # segundos UNIX sumando el offset de epoca. Ese es el ancla.
        self._base_s = int(time.time()) + _EPOCH_OFFSET
        # El tick que corresponde a ese mismo instante del RTC.
        self._base_ticks = time.ticks_ms()
        # Se anota cuando fue esta sincronizacion (ver needs_resync).
        self.sync_ticks = self._base_ticks

    # now: devuelve la hora actual como (milisegundos UNIX, texto ISO-8601).
    #
    # Entradas: ninguna.
    # Salidas: tupla (int, str). Ejemplo: (1795978212480,
    # "2026-11-29T21:30:12.480Z").
    # Efectos: si todavia no hay ancla (`_base_s` en 0) la crea en ese momento
    # leyendo el RTC, y en ese primer llamado devuelve dt=0.
    # Errores: no lanza.
    # Quien la usa: app._stamp(), app._log_local(), network_runner y el propio
    # Clock (nadie mas arma marcas de tiempo).
    # Ejemplo real: `ts, iso = self.clock.now()`.
    def now(self):
        # Marca atomica: (unix_ms_entero, iso8601).
        # Milisegundos transcurridos desde el ancla. ticks_diff maneja el
        # desbordamiento de ticks_ms, por eso el contador puede dar la vuelta.
        dt = time.ticks_diff(time.ticks_ms(), self._base_ticks)
        # Si nadie sincronizo todavia (o _rebase no corrio), no hay ancla:
        # se toma la hora del RTC en este mismo instante para no devolver 1970.
        if not self._base_s:
            # Ancla de emergencia: segundos del RTC (aunque sea 2021) pasados
            # a UNIX, y tick actual.
            self._base_s = int(time.time()) + _EPOCH_OFFSET
            self._base_ticks = time.ticks_ms()
            # El primer instante vale exactamente el ancla, sin milisegundos
            # transcurridos: evita sumar tiempo que no se midio.
            dt = 0
        # Ahora si: segundos del ancla * 1000 + milisegundos desde el ancla.
        # Todo entero: no hay perdida de precision por float de 32 bits.
        ms = self._base_s * 1000 + dt
        # Se devuelve el entero y su representacion ISO, calculada del mismo
        # `ms` para que ambos valores describan el MISMO instante.
        return ms, self.iso(ms)

    # iso: convierte milisegundos UNIX en el texto ISO-8601 que viaja por MQTT.
    #
    # Entradas: `ms` (int), milisegundos desde 1970-01-01 UTC. Ejemplo:
    # 1795978212480.
    # Salidas: str de 24 caracteres, siempre UTC y con milisegundos:
    # "2026-11-29T21:30:12.480Z".
    # Efectos: ninguno (funcion pura; no toca el reloj ni la red).
    # Errores: no lanza; un ms negativo o absurdo lo interpreta gmtime.
    # Quien la usa: now() y, a traves suyo, todo el firmware que publica JSON.
    # Ejemplo real: Clock.iso(1795978212480) -> "2026-11-29T21:30:12.480Z".
    @staticmethod
    def iso(ms):
        # gmtime trabaja en la epoca del dispositivo: se pasa de milisegundos
        # UNIX a segundos y se resta el offset para volver a la epoca local
        # (2000 en la Pico, 1970 en CPython). El resultado es una tupla
        # (ano, mes, dia, hora, minuto, segundo, dia_semana, dia_ano).
        t = time.gmtime(ms // 1000 - _EPOCH_OFFSET)
        # ISO-8601 UTC:
        #   %04d ano (4 digitos), %02d mes/dia/hora/min/seg (2 digitos),
        #   %03d milisegundos (3 digitos); T y Z son literales.
        # Se usa % en vez de f-string porque MicroPython no tiene f-strings
        # en todas sus versiones y el formato % ocupa menos RAM.
        return "%04d-%02d-%02dT%02d:%02d:%02d.%03dZ" % (
            t[0], t[1], t[2], t[3], t[4], t[5], ms % 1000)
