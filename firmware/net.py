# Conexion WiFi con reintentos y consulta de estado.
#
# `Wokwi-GUEST` es la red virtual del simulador: no lleva contrasena y ofrece
# salida real a Internet, que es lo que permite llegar al broker MQTT.
#
# QUE HACE ESTE MODULO
# --------------------
# Envuelve la interfaz WiFi de la Pico W en una clase pequena (`Wifi`) con tres
# ideas: conectar una vez de forma bloqueante al arrancar, reconectar de forma
# asincrona cuando se cae, y contestar preguntas de estado (conectado, IP, RSSI).
#
# Recibe: SSID (nombre de la red), contrasena, un timeout en segundos y un
#   logger opcional (una funcion que recibe un texto).
# Devuelve: booleanos en las conexiones, textos en ip()/rssi() y un dict en
#   estado().
# Quien lo usa:
#   * main.py -> Wifi(...).conectar_bloqueante(30) antes de crear timers e IRQ;
#   * app.py  -> crea el objeto y lo guarda en app.wifi;
#   * network_runner.py -> app.wifi.conectado(), app.wifi.conectar() y app.wifi.ip().
# Si falla: nunca lanza hacia afuera; devuelve False, "" o None y el nodo sigue
#   funcionando en modo local (la parte electrica no depende de la nube).
#
# ANALOGIA COTIDIANA
# ------------------
# Es como entrar a un edificio con portero automatico: se marca el numero
# (SSID), se espera a que contesten (asociacion), el portero pide un cuarto
# (DHCP pide la IP) y, solo cuando la puerta se abre, se puede pasar (hay
# Internet). Si no contestan, no se queda uno parado para siempre: se cuenta
# hasta 30, se vuelve otro dia (reintento) y mientras tanto se avisa por el
# altavoz (el logger) y se muestra "Conectando WiFi" en el LCD.
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - WiFi: red inalambrica. Analogia: el aire por donde viajan los mensajes.
# - SSID: nombre publico de la red. Ejemplo: "Wokwi-GUEST" (sin contrasena).
# - WLAN: objeto del driver que representa la interfaz inalambrica.
# - STA_IF: modo "estacion", o sea la Pico como cliente que se conecta a un
#   router. El otro modo, AP_IF, seria la Pico como punto de acceso.
# - CYW43: chip de radio que trae la Pico W. Es el que hace la asociacion WiFi
#   y el que atiende el DHCP; por eso la red se conecta primero, en reposo.
# - DHCP: protocolo con el que el router asigna una IP libre al conectarse.
#   Analogia: el portero que te da el numero de habitacion. Ejemplo: 10.13.37.2.
# - IP: direccion del nodo dentro de la red. Ejemplo: 10.13.37.2.
# - ifconfig(): consulta del driver que devuelve (ip, mascara, gateway, dns).
# - RSSI: fuerza de la senal recibida, en dBm (negativo; mas cerca de 0 mejor).
#   Analogia: cuantas "rayitas" tiene el icono del WiFi. Ejemplo: -62 dBm.
# - Driver: software que habla con el hardware. Aqui, el modulo `network` de
#   MicroPython sobre el chip CYW43.
# - Estado (status): numero que resume en que paso va la conexion. Ejemplo:
#   CYW43_LINK_UP (3) = conectado; CYW43_LINK_NOIP (1) = enlace sin IP.
# - ISR: rutina de interrupcion, codigo que corre de golpe por un evento de
#   hardware. La conexion inicial es bloqueante justamente para hacerla antes
#   de instalar las ISR y los timers, cuando el sistema esta quieto.
# - IRQ: aviso de interrupcion que dispara una ISR. Ejemplo: el Timer de 1 s.
# - Evento: hecho del dominio que se atiende (boton, timer, mensaje MQTT).
# - Callback: funcion que otro llama mas tarde. Aqui el `log` es un callback:
#   main.py le pasa `lambda m: print("[ev] " + m)`.
# - asyncio: sistema de tareas cooperativas; un `await` cede el turno sin
#   bloquear el resto del firmware.
# - Corrutina: funcion `async def` que se puede pausar. Ejemplo: conectar().
# - Bloqueante: funcion que no devuelve hasta terminar y mientras tanto congela
#   el resto. Ejemplo: conectar_bloqueante() usa time.sleep().
# - Asincrona: funcion que espera cediendo el turno con await. Ejemplo:
#   conectar() usa await asyncio.sleep().
# - Timeout (limite_s): tiempo maximo de espera en segundos. Ejemplo: 30 s.
# - Sondeo / poll: preguntar cada tanto "ya conecto?". Ejemplo: cada 0.25 s.
# - Reintento: volver a intentar tras un fallo; el que llama decide la espera.
# - Excepcion: error que interrumpe el flujo normal; aqui se captura con
#   try/except para que un fallo del driver no tumbe el nodo.
# - hasattr / getattr: preguntar si un objeto tiene un metodo o atributo, sin
#   que falle si no existe. Sirven para convivir con versiones distintas del
#   driver (MicroPython cambia detalles entre releases).

import asyncio
import time

import config as cfg


# _network: trae el modulo `network` en el momento de usarlo, no al importar
# este archivo. En la PC (CPython) `network` no existe; con el import perezoso,
# `import net` funciona igual en las pruebas y solo falla si de verdad se llama
# a la red, cosa que en la PC no ocurre.
# Entradas: ninguna. Salidas: el modulo `network`. Efectos: ninguno.
def _network():
    import network

    return network


# CLASE Wifi
# ----------
# Existe para que el resto del firmware no tenga que hablar con el driver:
# guarda el SSID, la contrasena y el timeout, crea la interfaz una sola vez y
# ofrece operaciones simples (conectar, consultar, resumir estado).
# Entradas del constructor: `ssid` (texto, ej. "Wokwi-GUEST"), `password`
#   (texto, vacio en red abierta), `timeout_s` (segundos, ej. 20), `log`
#   (callback de una linea; si es None se usa uno que no hace nada).
# Salidas: no devuelve valores; se usa a traves de sus metodos.
# Efectos secundarios: activa la radio y se asocia a la red (consume corriente).
# Errores: ninguno al construir; los metodos capturan los fallos del driver.
# Quien la usa: main.py, app.py y network_runner.py.
class Wifi:
    # Constructor: guarda la configuracion y deja la interfaz sin crear. La
    # creacion real ocurre en _interfaz(), la primera vez que se necesita.
    def __init__(self, ssid, password="", timeout_s=20, log=None):
        # Nombre de la red a la que hay que asociarse. Se guarda tal cual para
        # poder mostrarlo en el LCD y en estado().
        self.ssid = ssid
        # Contrasena de esa red; cadena vacia = red abierta (Wokwi-GUEST).
        self.password = password
        # Limite por defecto (segundos) de conectar(). app.py pasa 45 s
        # (WIFI_TIMEOUT_S); conectar() permite pisarlo con `espera_max_s`.
        self.timeout_s = timeout_s
        # Logger: si no llega uno, se usa una funcion anonima que ignora el
        # mensaje. Asi los metodos pueden llamar self._log(...) sin comprobar
        # None en cada linea. En main.py el logger imprime "[ev] " + mensaje.
        self._log = log or (lambda mensaje: None)
        # Interfaz WLAN. Se crea perezosamente en _interfaz() y se reutiliza:
        # crear una WLAN por cada consulta gastaria RAM y reiniciaria el driver.
        self._wlan = None
        # Contador de intentos de conexion (los dos caminos lo incrementan).
        # Se publica en estado() como "intentos" para diagnostico.
        self.intentos = 0

    # _interfaz: devuelve la WLAN ya creada y, la primera vez, la crea en modo
    # estacion (STA_IF). Se separa del constructor para que construir un Wifi no
    # toque la radio: main.py decide cuando encenderla.
    # Entradas: ninguna. Salidas: objeto WLAN del driver.
    # Efectos: la primera llamada crea la interfaz (aun sin activarla).
    def _interfaz(self):
        # Si todavia no existe, se crea una sola vez y se guarda en self._wlan.
        if self._wlan is None:
            red = _network()
            # red.STA_IF = modo cliente (la Pico se conecta a un router), que
            # es el unico modo que usa este proyecto.
            self._wlan = red.WLAN(red.STA_IF)
        return self._wlan

    # conectado: responde si hay enlace con la red en este instante.
    # Entradas: ninguna. Salidas: True/False.
    # Efectos: consulta al driver; no cambia nada.
    # Errores: cualquier fallo del driver se traduce a False (nunca propaga).
    def conectado(self):
        # Se pregunta al driver por el enlace actual. bool() normaliza el
        # resultado por si el driver devuelve 1/0 en vez de True/False.
        try:
            return bool(self._interfaz().isconnected())
        # Si el driver no esta listo o lanzo un error (por ejemplo, la radio
        # aun no arranco), se informa "no conectado" en lugar de romper.
        except Exception:  # noqa: BLE001
            return False

    # ip: devuelve la direccion IP asignada por DHCP.
    # Entradas: ninguna. Salidas: texto ("10.13.37.2") o "" si no hay IP.
    # Efectos: consulta al driver.
    # Quien la usa: app.py para la telemetria, network_runner para el estado
    # retenido y conectar()/conectar_bloqueante() para el mensaje del log.
    def ip(self):
        # ifconfig() devuelve una tupla (ip, mascara, gateway, dns); la IP es
        # el primer elemento.
        try:
            datos = self._interfaz().ifconfig()
            # datos[0] = IP. Si aun no hay DHCP, el driver puede devolver
            # "0.0.0.0"; en ese caso se devuelve igual y el llamador decide.
            return datos[0]
        # Sin interfaz, sin IP o error del driver: cadena vacia, que es un
        # valor seguro para concatenar en un log o publicar en JSON.
        except Exception:  # noqa: BLE001
            return ""

    # rssi: devuelve la fuerza de la senal WiFi en dBm.
    # Entradas: ninguna. Salidas: entero negativo (ej. -62) o None si el driver
    #   no expone la medicion.
    # Efectos: consulta al driver. Errores: captura todo y devuelve None.
    # Nota: MicroPython no tiene una API unica; segun la version el valor sale
    # de wlan.status("rssi") o de wlan.config("rssi"), por eso se prueban las dos.
    def rssi(self):
        wlan = self._interfaz()
        # Primer intento: la forma nueva, wlan.status("rssi").
        try:
            # hasattr evita llamar a status("rssi") en versiones donde status()
            # no acepta argumentos; sin esta guarda, el driver lanzaria error.
            if hasattr(wlan, "status"):
                return wlan.status("rssi")
        # Si status("rssi") no existe o falla, se pasa al plan B mas abajo.
        except Exception:  # noqa: BLE001
            pass
        # Plan B: la forma vieja, wlan.config("rssi").
        try:
            return wlan.config("rssi")
        # Si tampoco existe, no hay dato: None es mas honesto que un 0 falso.
        except Exception:  # noqa: BLE001
            return None

    # conectar_bloqueante: conexion inicial SIN asyncio, pensada para el
    # arranque (main.py la llama antes de crear timers, IRQ y tareas).
    # Entradas: limite_s = segundos maximos de espera (por defecto 30 s, el
    #   WIFI_BLOCK_TIMEOUT_S de config.py).
    # Salidas: True si quedo conectado, False si se agoto el tiempo.
    # Efectos: activa la radio, lanza la asociacion, pide IP por DHCP, imprime
    #   por el logger y congela el programa mientras espera (time.sleep).
    # Errores: los del driver no se capturan; devuelve False si no conecta.
    # Por que bloqueante: el DHCP del CYW43 es sensible a la carga del arranque;
    #   conectarse primero, con el sistema en reposo, es lo mas fiable.
    # Quien la usa: main.py -> wifi_inicial().
    # Ejemplo real: Wifi("Wokwi-GUEST", "", 45, log).conectar_bloqueante(30).
    def conectar_bloqueante(self, limite_s=cfg.WIFI_BLOCK_TIMEOUT_S):
        # Conexion inicial sincrona (antes de iniciar timers e IRQ).
        wlan = self._interfaz()
        # Cada llamada cuenta como un intento, aunque falle: sirve de diagnostico.
        self.intentos += 1
        # active(True) enciende la radio del CYW43. Es idempotente: llamarla
        # de nuevo no rompe nada, solo confirma que esta encendida.
        wlan.active(True)
        # Si ya hay enlace (por ejemplo, tras un reinicio suave del interprete),
        # no hace falta volver a asociarse y se ahorra tiempo.
        if not wlan.isconnected():
            # connect() dispara la asociacion en segundo plano; no espera.
            wlan.connect(self.ssid, self.password)
        # Marca de tiempo de inicio para medir el timeout. time.time() en la
        # Pico cuenta segundos desde 1970 (o desde el RTC); aqui solo se usa
        # como resta, asi que no importa que este sin sincronizar.
        inicio = time.time()
        # Sondeo bloqueante: preguntar "ya conecto?" cada WIFI_CONNECT_POLL_S
        # (0.5 s) hasta que conecte o se agote limite_s. Se duerme con
        # time.sleep, que detiene el programa entero (no hay asyncio todavia).
        while not wlan.isconnected() and time.time() - inicio < limite_s:
            time.sleep(cfg.WIFI_CONNECT_POLL_S)
        # Si el bucle salio porque hay enlace, se informa la IP obtenida por DHCP.
        if wlan.isconnected():
            self._log("WiFi conectado: %s" % self.ip())
            return True
        # Si salio por timeout, se registra el estado numerico del driver para
        # poder distinguir "sin red" de "red con contrasena incorrecta".
        self._log("WiFi sin conexion inicial (estado=%s)" % wlan.status())
        return False

    # conectar: reconexion ASINCRONA, para usar cuando el nodo ya esta
    # corriendo (network_runner la llama desde su tarea de red).
    # Entradas: espera_max_s = limite en segundos; None usa self.timeout_s.
    # Salidas: True si conecto, False si se agoto el tiempo o el driver fallo.
    # Efectos: activa la radio, se asocia, pide IP y escribe en el log; cede el
    #   turno con await, asi que las demas tareas siguen funcionando.
    # Errores: captura las excepciones del driver y devuelve False.
    # Ejemplo real: ok = await wifi.conectar() -> True a los ~2.3 s.
    async def conectar(self, espera_max_s=None):
        # Activa la interfaz y espera la conexion. Devuelve True/False.
        # Si el llamador no fija un limite, se usa el del constructor (45 s).
        limite = espera_max_s if espera_max_s is not None else self.timeout_s
        wlan = self._interfaz()
        self.intentos += 1
        # Algunas versiones del driver exponen active como metodo y otras como
        # propiedad; getattr(..., None) permite detectarlo sin asumir cual es.
        try:
            # Si existe el atributo active, se enciende la radio antes de
            # intentar la asociacion.
            if getattr(wlan, "active", None) is not None:
                wlan.active(True)
        # Un fallo al activar no es fatal: puede que ya este activa o que el
        # driver no exponga el metodo; se intenta conectar igual.
        except Exception:  # noqa: BLE001
            pass

        # Si ya estaba conectado (reconexion tras una caida breve), se ahorra
        # la asociacion y se devuelve de inmediato.
        if self.conectado():
            return True

        # Lanzar la asociacion. connect() no espera: solo arranca el proceso.
        try:
            wlan.connect(self.ssid, self.password)
        # Si el driver rechaza el pedido (por ejemplo, radio apagada o SSID
        # invalido), se informa y se devuelve False sin seguir esperando.
        except Exception as exc:  # noqa: BLE001
            self._log("WiFi connect fallo: %s" % exc)
            return False

        # Reloj de inicio y ultimo estado conocido. `ultimo` evita repetir en el
        # log el mismo estado en cada vuelta del sondeo.
        inicio = time.time()
        ultimo = None
        # Bucle asincrono: se pregunta cada WIFI_STATUS_POLL_S (0.25 s) hasta
        # conectar o agotar el limite; entre pregunta y pregunta se cede el CPU.
        while time.time() - inicio < limite:
            # Si en esta vuelta ya hay enlace, se informa la IP y se termina.
            if self.conectado():
                self._log("WiFi conectado: %s" % self.ip())
                return True
            # Leer el estado del driver: es lo que permite saber si va por
            # "conectando", "sin IP" o "fallo de autenticacion".
            try:
                st = wlan.status()
            # Si status() no esta disponible o falla, se usa None y el bucle
            # sigue; el proximo sondeo lo volvera a intentar.
            except Exception:  # noqa: BLE001
                st = None
            # Solo se escribe en el log cuando el estado CAMBIA, para no llenar
            # la consola con la misma linea cuatro veces por segundo.
            if st != ultimo:
                self._log("WiFi estado=%s" % st)
                ultimo = st
            # Ceder el turno 0.25 s: el resto de tareas (control, MQTT, LCD)
            # sigue corriendo mientras el WiFi termina de asociarse.
            await asyncio.sleep(cfg.WIFI_STATUS_POLL_S)
        # Se agoto el limite sin enlace: se registra y se devuelve False para
        # que network_runner aplique su espera con retroceso (backoff).
        self._log("WiFi sin conexion tras %ds" % limite)
        return False

    # estado: resumen del WiFi en un dict, listo para publicar o mostrar.
    # Entradas: ninguna. Salidas: dict con las claves conectado, ssid, ip, rssi
    #   e intentos. Ejemplo: {"conectado": True, "ssid": "Wokwi-GUEST",
    #   "ip": "10.13.37.2", "rssi": -62, "intentos": 2}.
    # Efectos: consulta al driver (no cambia nada).
    # Errores: ninguno; cada consulta interna ya devuelve un valor seguro.
    # Nota: hoy el firmware no llama a estado(); queda como utilidad de
    # diagnostico para pruebas y para una futura pantalla de red.
    def estado(self):
        return {
            "conectado": self.conectado(),
            "ssid": self.ssid,
            "ip": self.ip(),
            "rssi": self.rssi(),
            "intentos": self.intentos,
        }
