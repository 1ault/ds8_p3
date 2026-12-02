# Ciclo de control: sensores, FSM, actuadores y LCD.
#
# Lo dispara el Timer de hardware cada SAMPLE_MS. El timer solo pone una bandera
# y esta tarea hace el trabajo pesado, para no bloquear la interrupcion.
#
# QUE HACE ESTE ARCHIVO
# ---------------------
# Una vez por segundo (SAMPLE_MS = 1000 ms) se repiten seis pasos, siempre en el
# mismo orden:
#   1. la tarea se despierta: el Timer de hardware llamo a on_timer();
#   2. _read_sensors() lee LDR, potenciometro, DHT22 y HC-SR04;
#   3. app.cp.step() (la FSM de microgrid.py) decide el estado y la potencia;
#   4. _handle_events() avisa de los eventos y lanza los beeps;
#   5. apply_actuators() mueve rele, servo, LED y buzzer;
#   6. se pinta el LCD y, cada 5 s / 10 s, se publica y se registra.
#
# Lo importante: NADA de eso ocurre dentro de la interrupcion. La ISR del timer
# solo pone una bandera (ThreadSafeFlag) y el trabajo pesado ocurre en asyncio.
# Si todo se hiciera en la ISR, el WiFi y los pulsadores se congelarian.
#
# POR QUE NO HAY FORMATOS % AQUI
# ------------------------------
# Este modulo no arma texto: entrega los numeros float tal cual (pv_kw, load_kw,
# temp_c...) y los formatos viven donde se imprime. app.py usa "%.2f" para las
# potencias y "%d" para el contador seq; actuators.Display usa "%5.1f" para el
# LCD. Si aqui se redondeara, se perderia precision en el CSV y en la nube.
#
# ANALOGIA COTIDIANA
# ------------------
# Es la ronda de un vigilante: cada segundo recorre los mismos pasos con una
# planilla en la mano. Mira los medidores (sensores), decide si abre o cierra la
# llave de paso (rele), anota la novedad en el libro (eventos) y actualiza el
# pizarron de la entrada (LCD). Si un medidor no responde, escribe "sin dato" y
# sigue la ronda: la ronda no se detiene por un solo medidor roto.
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - asyncio: sistema que permite varias tareas "a la vez" sin hilos, turnandose
#   cuando una espera. Analogia: un mozo que atiende varias mesas. Ejemplo: la
#   tarea de control espera la bandera mientras el LED parpadea.
# - corrutina: funcion marcada con `async def` que puede pausarse en un `await`.
#   Analogia: una receta que se puede dejar a medias y retomar despues. Ejemplo:
#   `async def run(self)` de esta clase.
# - await: "espera aqui sin bloquear el resto". Ejemplo: `await self.flag.wait()`.
# - Timer de hardware: contador del chip que llama solo cada cierto tiempo, sin
#   que el programa pregunte. Analogia: el despertador. Ejemplo: Timer a 1000 ms.
# - callback: funcion que otro codigo llama cuando pasa algo. Analogia: el
#   timbre: no lo aprietas tu, te llaman a ti. Ejemplo: on_timer es el callback
#   del Timer.
# - ISR (interrupcion): el chip deja lo que hacia y salta a una funcion corta.
#   Analogia: el telefono sonando en medio de la cena. Aqui la ISR solo pone la
#   bandera y vuelve.
# - ThreadSafeFlag: bandera de asyncio que se puede activar desde una ISR y
#   esperar desde una tarea. Analogia: el timbre de la puerta: alguien lo toca
#   (ISR) y tu lo escuchas (await). Ejemplo: `self.flag.set()` / `.wait()`.
# - flag / bandera: dato de 1 bit que dice "paso algo". Ejemplo: self.flag.
# - tick: un "pulso" del ciclo; aqui, cada vuelta del while. Analogia: cada
#   timbrazo de la ronda. Ejemplo: `self.tick % 5 == 0` publica telemetria.
# - FSM (maquina de estados finitos): modelo con estados (LIBRE, CARGANDO,
#   FALLA...) y reglas de cambio. Analogia: un semaforo. Ejemplo: `cp.state`.
# - evento: aviso de que algo cambio ("de CONNECTED a CHARGING"). Analogia: la
#   novedad anotada en el libro. Ejemplo: ("state", {"to": "CHARGING"}).
# - snapshot: foto del estado en un instante, ya resumida para mostrar.
#   Ejemplo: `snap = app.cp.snapshot()`.
# - telemetria: paquete periodico con las medidas, que se publica por MQTT.
# - MQTT: protocolo de mensajes por topicos (canales) para la nube.
# - flash: memoria que conserva datos sin energia. Analogia: el cuaderno.
# - LCD: pantalla 16x2 del nodo. Analogia: el pizarron de la entrada.
# - None: "no hay valor". Analogia: casillero vacio. Ejemplo: temp_c = None si
#   el DHT22 no responde.
# - modulo: archivo .py con codigo reutilizable. Ejemplo: microgrid.py.

# `asyncio` presta el bucle de eventos, las tareas y la bandera segura.
import asyncio

# `time` da los ms del antirrebote del RFID.
import time

# `config as cfg` es el unico punto de tiempos y pines; aqui se leen SAMPLE_MS,
# MS_PER_S, LCD_PAGE_TICKS, TELEMETRY_S, LOG_S y los BEEP_*.
# `microgrid` aporta los nombres de estado (CHARGING, FAULT) y la FSM `cp`.
import config as cfg
import microgrid
from utils import log


# ControlLoop: el "ciclo" del nodo. Reune el Timer de hardware, las lecturas, la
# FSM de microgrid y los actuadores en un solo objeto, para que app.py lo
# arranque con una linea (`await self.control.run()`).
#
# Entradas: `app`, el objeto App de app.py ya armado (tiene .solar, .load,
#   .climate, .vehicle, .relay, .lock, .led, .buzzer, .display, .tasks, .cp).
# Salidas: ninguna; el efecto esta en los pines, el LCD, la flash y MQTT.
# Efectos secundarios: escribe pines (rele, servo, LED, buzzer), pinta el LCD,
#   publica telemetria y escribe una fila en el CSV cada 10 s.
# Errores: no captura nada. Si un sensor lanza una excepcion, `run` se cae y la
#   ronda se detiene (app.py deja de muestrear); el `except` de main.py no llega
#   a verla porque la tarea ya esta dentro de asyncio.
# Quien lo usa: app.py, en App.__init__ (`self.control = ControlLoop(self)`) y
#   en App.run (`self.timer.init(..., callback=self.control.on_timer)` y
#   `await self.control.run()`).
# Ejemplo real: `control = ControlLoop(app)` y luego `await control.run()`.
class ControlLoop:
    # __init__ guarda la app, crea la bandera y pone el contador a cero.
    # Entradas: app (objeto App). Salidas: ninguna.
    # Efectos: crea un ThreadSafeFlag (objeto de asyncio) y nada mas; todavia
    #   no toca pines hasta la primera vuelta de `run`.
    # Errores: ninguno; solo asigna atributos.
    def __init__(self, app):
        self.app = app
        # Bandera segura entre la ISR del Timer y la tarea de asyncio: la ISR
        # la enciende y `await self.flag.wait()` despierta a la tarea.
        self.flag = asyncio.ThreadSafeFlag()
        # tick: numero de muestras desde el arranque. A 1 muestra/s, tambien es
        # el "segundo" del nodo; sirve para las cadencias de 4, 5 y 10 s.
        self.tick = 0
        # ticks_ms de la ultima vuelta completa del bucle. La tarea del
        # watchdog (app.py) solo lo alimenta si esta marca es reciente.
        self.ultima_vuelta = _ticks_ms()

    # on_timer: callback del Timer de hardware. Se ejecuta en contexto de
    # interrupcion (ISR) cada SAMPLE_MS = 1000 ms.
    # Entradas: `_timer`, el objeto Timer que MicroPython pasa solo; el guion
    #   bajo indica que no se usa a proposito.
    # Salidas: ninguna. Efecto: enciende `self.flag` y vuelve enseguida.
    # Errores: ninguno; `set()` no lanza.
    # Quien lo usa: el Timer de app.py (`Timer(period=cfg.SAMPLE_MS,
    #   mode=Timer.PERIODIC, callback=self.control.on_timer)`).
    # Ejemplo real: a los 1000 ms de arrancar el Timer, la ISR pone la bandera
    #   y la tarea de `run` hace la primera lectura.
    def on_timer(self, _timer):
        # Dentro de la ISR solo se toca la bandera: es la unica operacion
        # corta y segura. Si aqui se leyera un sensor (que puede tardar
        # milisegundos), la interrupcion bloquearia el WiFi y los pulsadores.
        self.flag.set()

    # apply_actuators: traduce el estado de la FSM a los cuatro actuadores.
    # Entradas: ninguna directa; lee `app.cp.state` (texto) y
    #   `app.cp.session_active` (bool).
    # Salidas: ninguna. Efectos:
    #   - rele GP2: cerrado solo si el estado es CHARGING (entrega potencia);
    #   - servo GP3: trabado mientras hay sesion (conector inmovilizado);
    #   - LED RGB: color del estado y parpadeo en CHARGING/FAULT;
    #   - buzzer GP6: sirena encendida solo en FAULT.
    # Errores: ninguno propio; si un Pin falla, el error sube.
    # Quien lo usa: `run`, inmediatamente despues de _handle_events.
    # Ejemplo real: estado=CHARGING y session_active=True deja rele cerrado,
    #   servo a 90 grados, LED azul parpadeando y buzzer en silencio.
    def apply_actuators(self):
        app = self.app
        # `estado` es el texto de la FSM: "AVAILABLE", "CONNECTED", "CHARGING",
        # "PAUSED" o "FAULT". Se guarda en una variable para no leerlo 4 veces.
        estado = app.cp.state
        # El rele solo se cierra en CHARGING. `estado == microgrid.CHARGING`
        # da un bool (True/False) y Contactor.set lo convierte a 1/0 en GP2.
        # En PAUSED o FAULT el contacto queda abierto: el vehiculo no recibe
        # nada, que es el estado seguro.
        app.relay.set(estado == microgrid.CHARGING)
        # El servo del conector se traba mientras la sesion esta activa, igual
        # que el pestillo de un conector Tipo 2 real. Al terminar, vuelve a 0
        # grados y libera el cable.
        app.lock.set(app.cp.session_active)
        # Color por estado y parpadeo solo mientras carga o hay falla: el LED
        # parpadea a 2 Hz gracias a la tarea StatusLed.run de actuators.py.
        # `estado in (CHARGING, FAULT)` es una tupla: True si coincide con
        # cualquiera de los dos.
        app.led.show(estado, parpadeo=estado in (microgrid.CHARGING, microgrid.FAULT))
        # El buzzer no se toca directamente: esta linea solo levanta la
        # bandera `alarm` y la tarea Buzzer.run convierte esa bandera en la
        # sirena bitonal (1800 Hz / 1200 Hz). Asi el pitido no bloquea la ronda.
        app.buzzer.alarm = estado == microgrid.FAULT

    # _read_sensors: lee los cuatro sensores y arma un diccionario con las
    # medidas que necesitan la FSM, el LCD y la telemetria.
    # Entradas: ninguna; usa app.solar, app.load, app.climate y app.vehicle.
    # Salidas: dict con 9 claves:
    #   pv_kw (kW, 0.00..6.00), load_kw (kW, 0.00..10.00),
    #   temp_c (C, None si el DHT22 falla), hum_pct (%, None igual),
    #   dist_cm (cm, None si el HC-SR04 no responde), vehicle (bool),
    #   ldr_raw / pot_raw (0..65535, crudos, para diagnostico).
    # Efectos: dispara una conversion ADC (rapida) y una lectura del DHT22
    #   (hasta ~2 s con cache) y un pulso de ultrasonido.
    # Errores: no captura. Si `read_kw`, `read` o `distance_cm` lanzaran una
    #   excepcion no prevista, `run` se caeria; los sensores ya devuelven None
    #   en vez de lanzar en los casos normales de falla.
    # Quien lo usa: `run`, una vez por vuelta.
    # Ejemplo real: {"pv_kw": 4.87, "load_kw": 3.42, "temp_c": 28.5,
    #   "hum_pct": 61.0, "dist_cm": 34.2, "vehicle": True,
    #   "ldr_raw": 12345, "pot_raw": 22418}.
    def _read_sensors(self):
        app = self.app
        # read_kw() devuelve (kW, raw): el kW ya escalado para la FSM y el
        # crudo de 16 bits para poder mirar el ADC si algo no cuadra.
        pv_kw, pv_raw = app.solar.read_kw()
        load_kw, load_raw = app.load.read_kw()
        # El DHT22 devuelve (temperatura, humedad) o (None, None) si falla.
        # La cache de 2 s de ClimateSensor evita leerlo mas seguido.
        temp, hum = app.climate.read()
        # El HC-SR04 mide centimetros o devuelve None si el eco no vuelve.
        dist = app.vehicle.distance_cm()
        # `vehicle` no se decide aqui: present(dist) aplica el umbral de 60 cm
        # y ya trata el None como "no hay vehiculo".
        return {"pv_kw": pv_kw, "load_kw": load_kw, "temp_c": temp,
                "hum_pct": hum, "dist_cm": dist,
                "vehicle": app.vehicle.present(dist),
                "ldr_raw": pv_raw, "pot_raw": load_raw}

    # _handle_events: recorre la lista de eventos que devolvio la FSM y hace
    # dos cosas por cada uno: publicarlo (flash + MQTT + consola) y, si
    # corresponde, lanzar un aviso sonoro.
    # Entradas: `eventos`, lista de tuplas (tipo, datos) producida por
    #   `app.cp.step(...)`. Ejemplos: ("state", {"from": ..., "to": ...}),
    #   ("fault", {"reason": "sobretemperatura", "temp_c": 56.0}).
    # Salidas: ninguna.
    # Efectos secundarios: escribe en flash y publica por MQTT (via
    #   app.emit_event) y arranca tareas de beep en el TaskRunner.
    # Errores: si `datos` no tiene la clave "to" en un evento "state", salta
    #   KeyError; la FSM siempre la incluye, asi que en la practica no pasa.
    # Quien lo usa: `run`, justo despues de `app.cp.step(...)`.
    # Ejemplo real: _handle_events([("state", {"from": "CONNECTED",
    #   "to": "CHARGING", "charge_kw": 3.2})]).
    def _handle_events(self, eventos):
        app = self.app
        # Cada evento es una tupla de dos: (tipo, datos). `for` con desempaque
        # evita escribir eventos[i][0] y eventos[i][1].
        for tipo, datos in eventos:
            # Cambio de estado de la FSM: se publica tal cual y, si el destino
            # es CHARGING, se avisa con dos pitidos agudos.
            if tipo == "state":
                app.emit_event("state", datos)
                # Solo al ENTRAR a CHARGING suena el aviso de inicio: el nodo
                # acaba de cerrar el rele y empieza a entregar potencia.
                # BEEP_START_HZ = 2400 Hz, BEEP_START_MS = 80 ms por pitido,
                # BEEP_START_N = 2 pitidos. beep() es una corrutina: se lanza
                # como tarea con tasks.run y no bloquea la ronda.
                if datos["to"] == microgrid.CHARGING:
                    app.tasks.run(app.buzzer.beep(
                        cfg.BEEP_START_HZ, cfg.BEEP_START_MS, cfg.BEEP_START_N),
                        "beep-inicio")
            # Fin de sesion (parada del usuario, retiro del vehiculo o falla):
            # un unico tono mas grave confirma "sesion terminada".
            # BEEP_STOP_HZ = 1500 Hz y BEEP_STOP_MS = 150 ms; `veces` queda en
            # su valor por defecto, 1 pitido.
            elif tipo == "session_end":
                app.emit_event("session_end", datos)
                app.tasks.run(app.buzzer.beep(
                    cfg.BEEP_STOP_HZ, cfg.BEEP_STOP_MS), "beep-fin")
            # Falla termica o parada de emergencia: se publica con nivel
            # "critical" para que la nube la destaque sobre el resto.
            elif tipo == "fault":
                app.emit_event("fault", datos, "critical")
            # La red electrica supero el limite contratado: es solo un aviso
            # ("warning"), no corta la carga por si solo.
            elif tipo == "grid_overload":
                app.emit_event("grid_overload", datos, "warning")
            # Cualquier otro tipo (por ejemplo "grid_normal" cuando la red
            # vuelve a la normalidad) se publica sin nivel especial: "info".
            else:
                app.emit_event(tipo, datos)

    # run: la corrutina principal del ciclo. Espera la bandera del Timer y,
    # cuando llega, ejecuta la ronda completa.
    # Entradas: ninguna (usa self.app).
    # Salidas: no retorna nunca; el `while True` solo se corta si se cancela la
    #   tarea o si una excepcion sube.
    # Efectos secundarios: todo el ciclo (pines, LCD, flash, MQTT).
    # Errores: no captura. Una excepcion no prevista termina la tarea y el nodo
    #   se queda sin muestreo hasta el proximo reinicio.
    # Quien lo usa: app.py, al final de App.run (`await self.control.run()`).
    # Ejemplo real: la primera vuelta ocurre a los 1000 ms del arranque y
    #   publica telemetria recien en la vuelta 5 (tick = 5).
    # revisar_saldo: corta la sesion si la manilla que la paga se quedo sin
    # saldo. Se llama en cada vuelta del control (1 s).
    # Entradas: ninguna (lee app.session_uid, la FSM y la billetera).
    # Efectos: si el costo acumulado (kWh x tarifa) alcanza el saldo
    #   disponible, pide request_stop("saldo agotado"), emite session_end y
    #   suena el tono de fin. Funciona igual con o sin internet.
    # Ejemplo: saldo 0.02 USD, tarifa 0.18 -> corta al pasar 0.111 kWh.
    def revisar_saldo(self):
        app = self.app
        uid = app.session_uid
        # Sesion sin manilla (boton o comando) o sin sesion: no hay saldo.
        if uid is None or not app.cp.session_active:
            return
        saldo = app.billetera.disponible(uid)
        # Manilla que salio de la lista a mitad de sesion: se deja terminar.
        if saldo is None:
            return
        costo = app.cp.session_kwh * app.settings.tariff
        # Todavia alcanza.
        if costo < saldo:
            return
        ok, res = app.cp.request_stop("saldo agotado")
        # request_stop solo falla si la sesion ya habia terminado.
        if ok:
            app.emit_event("session_end", res)
            app.tasks.run(app.buzzer.beep(cfg.BEEP_STOP_HZ, cfg.BEEP_STOP_MS),
                          "beep-fin")

    async def run(self):
        app = self.app
        # Bucle infinito del nodo: cada vuelta es un segundo de operacion.
        while True:
            # Se duerme hasta que la ISR del Timer encienda la bandera. El
            # `await` libera el CPU para que corran LED, buzzer, entradas y red.
            await self.flag.wait()
            # tick cuenta las vueltas: 1, 2, 3... A 1 muestra/s es el segundo
            # de operacion y alimenta las cadencias de LCD, telemetria y log.
            self.tick += 1
            # Marca de vida para el watchdog: el bucle de control sigue girando.
            self.ultima_vuelta = _ticks_ms()
            # 1) Lectura de los cuatro sensores.
            r = self._read_sensors()
            # app.reading queda como "ultima lectura" compartida: otras tareas
            # (comandos, historial) pueden consultarla sin volver a medir.
            app.reading = r
            # 2) La FSM decide estado y potencia. dt_s = SAMPLE_MS/MS_PER_S =
            # 1000/1000 = 1.0 s: es el tiempo que se integra para la energia
            # (kWh) de la sesion. Devuelve la lista de eventos de esta vuelta.
            eventos = app.cp.step(r["pv_kw"], r["load_kw"], r["temp_c"],
                                  r["vehicle"], cfg.SAMPLE_MS / cfg.MS_PER_S)
            # 3) Se publican los eventos y se lanzan los beeps.
            self._handle_events(eventos)
            # 3b) Saldo: si la sesion la paga una manilla y el costo ya
            # alcanzo su saldo, se corta aqui mismo, sin esperar al backend.
            self.revisar_saldo()
            # 4) Se aplican los actuadores con el estado ya actualizado.
            self.apply_actuators()
            # 5) Foto del estado para el LCD y la telemetria.
            snap = app.cp.snapshot()
            # 6) LCD: la pagina cambia cada LCD_PAGE_TICKS = 4 s.
            # `self.tick // 4` vale 0 en los ticks 1..3, 1 en 4..7, 2 en 8..11
            # y el `% 2` lo reduce a 0/1: pizarron que alterna dos pantallas.
            # pagina 0 = estado y potencia; pagina 1 = balance de red.
            app.display.render(snap, r["pv_kw"], r["load_kw"],
                               (self.tick // cfg.LCD_PAGE_TICKS) % 2)
            # Telemetria cada TELEMETRY_S = 5 s: el resto de la division da 0
            # en los ticks 5, 10, 15... Se publica por MQTT (QoS 0) y por la
            # consola con formato "%.2f" para las potencias.
            if self.tick % cfg.TELEMETRY_S == 0:
                app._publish_telemetry(r, snap)
            # Registro local cada LOG_S = 10 s: una fila en lecturas.csv y el
            # estado persistente (contadores y ajustes) en estado.json. Se
            # escribe menos seguido que la telemetria para no desgastar la
            # flash, que tiene un numero limitado de escrituras.
            if self.tick % cfg.LOG_S == 0:
                app._log_local(r, snap)


# _ticks_diff: resta dos marcas de ms teniendo en cuenta el desborde del
# contador de MicroPython. En CPython (las pruebas) `time.ticks_diff` no
# existe y basta con una resta normal.
_ticks_diff = getattr(time, "ticks_diff", lambda a, b: a - b)
_ticks_ms = getattr(time, "ticks_ms", lambda: int(time.time() * 1000))


# RfidService: une el lector MFRC522 con la FSM del cargador.
#
# QUE HACE
# --------
# Cada RFID_POLL_MS = 250 ms pregunta al lector si hay una manilla. Si la hay:
#   1. antirrebote: si es el MISMO UID que se vio hace menos de
#      RFID_DEBOUNCE_MS = 3 s, se ignora (una manilla apoyada no cuenta dos
#      veces y no puede iniciar dos sesiones);
#   2. se le pregunta a la billetera (billetera.py): si no hay lista, si el
#      UID no esta, si esta bloqueada o si no tiene saldo -> evento
#      "rfid_denegado" (warning) con el motivo, beep grave y NO se toca la FSM;
#   3. si puede -> se pide `cp.request_start()`. Se emite el evento "rfid"
#      con uid, idtag (el nombre de la manilla), saldo, ok y el mensaje. Si la
#      sesion arranco, la App recuerda uid e idtag para el session_end.
#
# DECISIONES
# ----------
# - El saldo se mira AQUI, con la copia local de la billetera, para poder
#   cobrar sin internet. Durante la carga, ControlLoop.revisar_saldo corta la
#   sesion cuando el costo alcanza el saldo.
# - Pasar una manilla con la sesion ya activa NO la termina: request_start
#   responde "la sesion ya esta activa" y se informa con ok=False. Terminar
#   sigue siendo cosa del boton SESION, del comando stop o de retirar el auto.
# - La lectura no ocurre en una ISR: es una tarea de asyncio lanzada con el
#   TaskRunner, igual que el LED o el buzzer.
#
# Entradas: app (la App) y lector (objeto con read_uid(), o None si el lector
#   no se pudo crear; en ese caso `run` termina enseguida).
# Ejemplo real: presentar la Blue Card con el auto estacionado emite
#   rfid {"uid": "01:02:03:04", "idtag": "Manilla azul", "ok": true, ...}
#   y la FSM pasa de CONNECTED a CHARGING en la siguiente vuelta del control.
class RfidService:
    def __init__(self, app, lector):
        self.app = app
        self.lector = lector
        # Ultimo UID visto y cuando (ms). Sirven para el antirrebote.
        self.last_uid = None
        self.last_ms = 0
        # Contadores para diagnostico: lecturas validas y errores del lector.
        self.reads = 0
        self.errors = 0

    # on_uid: decide que hacer con un UID leido.
    # Entradas: uid normalizado ("01:02:03:04") y `ahora` en ms (opcional;
    #   las pruebas lo pasan para no depender del reloj).
    # Salidas: "ignorado", "denegado", "iniciado" o "rechazado" (para pruebas
    #   y el log).
    def on_uid(self, uid, ahora=None):
        app = self.app
        # Sin marca de tiempo explicita se usa el reloj del nodo.
        if ahora is None:
            ahora = _ticks_ms()
        # Antirrebote: mismo UID dentro de la ventana = misma presentacion.
        # Se renueva la marca para que una manilla apoyada siga ignorada.
        if uid == self.last_uid and _ticks_diff(ahora, self.last_ms) < cfg.RFID_DEBOUNCE_MS:
            self.last_ms = ahora
            return "ignorado"
        self.last_uid = uid
        self.last_ms = ahora
        self.reads += 1
        puede, idtag, saldo, motivo = app.billetera.autorizar(uid)
        # Sin lista, desconocida, bloqueada o sin saldo: se avisa y no se carga.
        if not puede:
            app.emit_event("rfid_denegado", {"uid": uid, "idtag": idtag,
                                             "saldo": saldo, "motivo": motivo},
                           "warning")
            app.tasks.run(app.buzzer.beep(cfg.BEEP_DENIED_HZ, cfg.BEEP_DENIED_MS),
                          "beep-rfid-denegado")
            return "denegado"
        ok, msg = app.cp.request_start()
        # Sesion nueva: la App guarda quien la abrio para el session_end.
        if ok:
            app.session_uid = uid
            app.session_idtag = idtag
            app.emit_event("rfid", {"uid": uid, "idtag": idtag, "ok": True,
                                    "saldo": saldo, "session": app.cp.session_id,
                                    "msg": msg})
            app.tasks.run(app.buzzer.beep(cfg.BEEP_OK_HZ, cfg.BEEP_OK_MS),
                          "beep-rfid")
            return "iniciado"
        # Manilla valida pero no se pudo iniciar (sin auto, en falla o ya
        # habia sesion): se informa con ok=False y un beep de rechazo.
        app.emit_event("rfid", {"uid": uid, "idtag": idtag, "ok": False,
                                "msg": msg}, "warning")
        app.tasks.run(app.buzzer.beep(cfg.BEEP_DENIED_HZ, cfg.BEEP_DENIED_MS),
                      "beep-rfid-rechazado")
        return "rechazado"

    # run: tarea de fondo que sondea el lector cada RFID_POLL_MS.
    # Un error del lector (cable suelto, ruido) se cuenta y se sigue: el
    # cargador no debe caerse porque el RFID falle.
    async def run(self):
        # Sin lector no hay nada que sondear.
        if self.lector is None:
            return
        # Sondeo infinito: una consulta cada RFID_POLL_MS.
        while True:
            uid = None
            # read_uid no deberia lanzar, pero un SPI con ruido podria.
            try:
                uid = self.lector.read_uid()
            # El error se cuenta y la tarea sigue viva.
            except Exception as exc:  # noqa: BLE001
                self.errors += 1
                # Solo se registra el primer error para no llenar la consola.
                if self.errors == 1:
                    log("rfid: error de lectura (%s)" % exc)
            # Hay manilla en el campo: se decide que hacer con ella.
            if uid:
                self.on_uid(uid)
            await asyncio.sleep(cfg.RFID_POLL_MS / cfg.MS_PER_S)
