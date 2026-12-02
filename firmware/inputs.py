# Entrada de los dos pulsadores: ISR minima y tarea que atiende los eventos.
#
# La ISR solo anota el nombre y despierta el ThreadSafeFlag. El trabajo real
# (FSM, relevo, beep) ocurre en la tarea de asyncio, fuera de la interrupcion.
#
# QUE HACE ESTE MODULO
# --------------------
# Vigila los dos pulsadores del panel y los convierte en ordenes del cargador:
#   * GP19, pulsador ROJO  -> parada de emergencia (estop): termina la sesion,
#     abre el rele y publica un evento de nivel "critical".
#   * GP18, pulsador VERDE -> iniciar o terminar la sesion; si el cargador esta
#     en FAULT, intenta restablecer la falla (fault reset).
#
# Recibe: la App ya ensamblada (`app`), de la que usa:
#   app.cp          la maquina de estados (FSM) del punto de carga,
#   app.relay       el contactor que entrega potencia al vehiculo,
#   app.control     para resincronizar los actuadores despues del estop,
#   app.reading     la ultima lectura de sensores (temperatura),
#   app.emit_event  para publicar y guardar eventos,
#   app.tasks       para lanzar los beeps como tareas de fondo.
# Devuelve: nada. Su efecto esta en los pines, en la FSM, en MQTT y en el buzzer.
# Quien lo usa: app.py hace `self.inputs = InputEvents(self)` y luego
#   `self.tasks.run(self.inputs.run(), "entradas")`.
# Si falla: TaskRunner registra el error y la tarea "entradas" muere; el nodo
#   sigue midiendo y protegiendose solo, pero los botones dejan de responder
#   hasta el proximo reinicio.
#
# POR QUE LA ISR ES MINIMA
# ------------------------
# Una ISR interrumpe lo que el chip este haciendo, incluso al driver del WiFi
# (el CYW43 tambien usa interrupciones). Si la ISR tarda, reserva memoria grande
# o imprime, se pierden eventos o se cuelga la red. Por eso la ISR solo hace
# cuatro cosas: mirar el reloj, descartar el rebote, apuntar el nombre en una
# lista y tocar la bandera. Todo el trabajo ocurre en run(), dentro de asyncio.
#
# ANALOGIA COTIDIANA
# ------------------
# Es el timbre de una casa: la ISR es el dedo que aprieta el timbre y deja una
# nota en el mostrador ("vino el rojo"); la tarea de asyncio es la persona que
# lee la nota y hace la gestion. El antirrebote es no atender dos timbrazos
# separados por menos de 250 ms, porque el contacto mecanico "rebota" al
# apretarlo y soltarlo.
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - Pulsador: interruptor momentaneo que solo cierra mientras se aprieta.
#   Analogia: un timbre. Ejemplo: el rojo en GP19 pide parada de emergencia.
# - Pin / GPIO: patita programable del chip, a 3.3 V. Ejemplo: GP18 y GP19.
# - Pull-up: resistencia interna que mantiene el pin en 1 (3.3 V) cuando nadie
#   lo toca. Analogia: puerta con resorte que queda cerrada. Al pulsar, el
#   boton une el pin a GND y el pin pasa a 0. Ejemplo: Pin.PULL_UP.
# - ISR (rutina de servicio de interrupcion): funcion que el chip ejecuta de
#   golpe cuando ocurre un evento de hardware. Analogia: timbre que interrumpe
#   lo que estabas haciendo. Ejemplo: _isr_estop y _isr_session.
# - IRQ / flanco: aviso de cambio en un pin. IRQ_FALLING = flanco de bajada,
#   la transicion 1 -> 0 que se produce al apretar el boton.
# - Antirrebote (debounce): ventana de tiempo durante la cual se ignoran los
#   pulsos repetidos de un contacto mecanico. Ejemplo: DEBOUNCE_MS = 250 ms:
#   dos pulsos separados por menos de 250 ms cuentan como uno solo.
# - tick / ms: "tick" es un pulso del reloj interno; aqui cuenta milisegundos.
#   Un parpadeo humano dura unos 300 ms.
# - ticks_ms(): reloj monotono de MicroPython en milisegundos. Vuelve a 0 al
#   desbordar (aproximadamente cada 24.8 dias).
# - ticks_diff(a, b): resta a - b teniendo en cuenta ese desborde. Ejemplo:
#   ticks_diff(3000, 2900) = 100 (ms).
# - ThreadSafeFlag: bandera que se puede activar desde una ISR y esperar desde
#   asyncio sin condiciones de carrera. Analogia: campanita en el mostrador.
#   Ejemplo: self.flag.set() en la ISR, await self.flag.wait() en run().
# - asyncio: sistema de tareas cooperativas del firmware. Analogia: un mozo que
#   atiende varias mesas; mientras una espera, atiende otra.
# - Corrutina: funcion `async def` que se puede pausar en un `await`.
# - await: "espera aqui sin bloquear el resto". Ejemplo: await flag.wait().
# - Callback: funcion que se entrega a otro para que la llame despues. Aqui el
#   callback de la IRQ es self._isr_estop; MicroPython la llama con el Pin.
# - Evento: mensaje de dominio que se publica y se guarda. Ejemplo: "estop",
#   "session_start", "session_denied", "fault_reset".
# - Cola FIFO: lista donde lo primero que entra es lo primero que sale.
#   Analogia: la fila del banco. Ejemplo: self.pending y pop(0).
# - FSM (maquina de estados finitos): modelo con estados y transiciones.
#   Ejemplo: el cargador pasa de CHARGING a FAULT al pulsar el rojo.
# - Sesion: periodo de carga con un numero de ID y energia acumulada.
#   Ejemplo: "sesion 3 iniciada" con 0.0 kWh al empezar.
# - Falla (fault): condicion que exige revision; se guarda en cp.fault_reason.
#   Ejemplo: "parada de emergencia" o "sobretemperatura".
# - Beep: pitido corto del buzzer. Ejemplo: BEEP_OK_HZ = 2000 Hz, 100 ms.
# - Rele / contactor: interruptor electrico mandado por GP2. 0 = abierto.

import asyncio
import time

from machine import Pin

import config as cfg


# CLASE InputEvents
# -----------------
# Existe para juntar en un solo objeto todo lo que necesita la entrada de
# botones: los dos pines, la bandera que despierta a asyncio, la lista de
# eventos pendientes, la memoria del antirrebote y el contador de pulsaciones.
# Entradas: `app`, la instancia de App ya armada (ver app.py).
# Salidas: ninguna; los efectos son pines, eventos y tareas de beep.
# Efectos secundarios: configura GP19 y GP18 como entrada con pull-up e instala
#   dos ISR. No escribe flash ni red por si misma.
# Errores: si el pin no existe, machine.Pin lanza ValueError y la App no
#   arranca; el except de main.py deja el rele abierto y reinicia la placa.
# Quien la usa: app.py, en el ensamblaje del controlador.
class InputEvents:
    # Constructor: deja el objeto listo y engancha las interrupciones.
    # No hace trabajo pesado: solo crea objetos y registra las ISR, para que el
    # arranque no se retrase.
    def __init__(self, app):
        # Referencia a la App: por aqui se llega a la FSM, al rele, al buzzer y
        # al publicador de eventos. Es el "cable" con el resto del firmware.
        self.app = app
        # ThreadSafeFlag: bandera segura entre la ISR y asyncio. La ISR la toca
        # con set(); la tarea se queda dormida en wait() hasta que eso pasa.
        # Solo tiene esas dos operaciones, justamente para ser segura en una ISR.
        self.flag = asyncio.ThreadSafeFlag()
        # Cola FIFO de nombres pendientes ("estop" o "session"). Se usa una
        # lista normal porque MicroPython no trae queue.Queue y, como maximo,
        # habra dos o tres elementos: el coste en RAM es minimo.
        self.pending = []
        # Memoria del antirrebote: dict nombre -> ultimo tick (ms) aceptado.
        # Ejemplo: {"estop": 151230, "session": 150980}. Se consulta con get()
        # para que el primer pulso (clave todavia ausente) valga siempre.
        self.last_ms = {}
        # Contador de eventos atendidos por run(); el latido de red lo imprime
        # como "irq=" para diagnostico. No se reinicia al cambiar de sesion.
        self.count = 0
        # Pulsador de parada de emergencia en GP19. Pin.IN = entrada digital;
        # Pin.PULL_UP activa la resistencia interna que lo mantiene en 1 y hace
        # que apretar el boton (que lo une a GND) produzca un 1 -> 0.
        self.btn_estop = Pin(cfg.PIN_BTN_ESTOP, Pin.IN, Pin.PULL_UP)
        # Pulsador de sesion en GP18, con el mismo montaje electrico y la misma
        # logica de pull-up.
        self.btn_session = Pin(cfg.PIN_BTN_SESSION, Pin.IN, Pin.PULL_UP)
        # IRQ_FALLING = avisar solo en el flanco de bajada (1 -> 0), que es el
        # momento de apretar. handler=self._isr_estop es el callback: la ISR se
        # ejecuta sola, sin que nadie la llame desde el programa.
        self.btn_estop.irq(trigger=Pin.IRQ_FALLING, handler=self._isr_estop)
        # Igual para el boton verde. Se separan las dos ISR para no tener que
        # averiguar dentro de la interrupcion cual pin disparo.
        self.btn_session.irq(trigger=Pin.IRQ_FALLING, handler=self._isr_session)

    # _isr: corazon del antirrebote. La llaman las dos ISR con el nombre ya
    # resuelto ("estop" o "session"), asi la logica se escribe una sola vez.
    # Entradas: nombre (str), por ejemplo "estop".
    # Salidas: ninguna.
    # Efectos: puede escribir self.last_ms, agregar a self.pending y activar
    #   self.flag. Nada mas: una ISR no debe imprimir, ni reservar memoria
    #   grande, ni esperar.
    # Errores: no lanza a proposito; un error aqui podria colgar el chip.
    def _isr(self, nombre):
        # Codigo de interrupcion: minimo, sin asignar memoria grande.
        ahora = time.ticks_ms()
        # Ultimo tick aceptado para este boton; 0 si es la primera vez, de modo
        # que el primer pulso siempre pasa el filtro.
        previo = self.last_ms.get(nombre, 0)
        # Si el pulso llego hace menos de DEBOUNCE_MS (250 ms), es el rebote
        # mecanico del contacto y se descarta. ticks_diff resta sin romperse
        # cuando el contador de ms da la vuelta.
        if time.ticks_diff(ahora, previo) < cfg.DEBOUNCE_MS:
            # Rebote: se sale sin anotar nada; el pulso "bueno" ya se atendio.
            return
        # Pulso valido: se memoriza el instante para medir el proximo rebote.
        self.last_ms[nombre] = ahora
        # Se encola el nombre. append al final y pop(0) al principio = FIFO:
        # los eventos se atienden en el mismo orden en que ocurrieron.
        self.pending.append(nombre)
        # Se toca la campanita: si run() esta esperando en flag.wait(), se
        # despierta en el proximo turno del bucle de eventos.
        self.flag.set()

    # Callback de la IRQ del pulsador rojo. MicroPython le pasa el objeto Pin
    # que disparo; aqui no se usa (`_pin`), por eso lleva guion bajo.
    # Solo traduce el pin a un nombre y delega en _isr.
    def _isr_estop(self, _pin):
        self._isr("estop")

    # Callback de la IRQ del pulsador verde. Misma idea: el trabajo pesado no
    # se hace aqui, se encola para run().
    def _isr_session(self, _pin):
        self._isr("session")

    # Tarea de asyncio que atiende los eventos fuera de la interrupcion.
    # Entradas: ninguna (usa self.app).
    # Salidas: no devuelve nunca; el bucle es infinito.
    # Efectos:
    #   * "estop": FSM a FAULT, rele abierto, evento critical y, si habia
    #     sesion, session_end con su resumen.
    #   * "session": si hay falla intenta reset_fault; si no, toggle_session()
    #     inicia o termina la sesion, con beep de OK o de rechazo.
    # Errores: no captura; TaskRunner registra la excepcion y la tarea muere.
    # Quien la usa: app.py -> self.tasks.run(self.inputs.run(), "entradas").
    # Ejemplo real: se pulsa el verde y suena un beep de 2000 Hz durante 100 ms.
    async def run(self):
        # Atajo local: `app` se busca una vez por vuelta y no en cada uso.
        app = self.app
        # Bucle eterno de la tarea: nunca termina por si sola.
        while True:
            # Duerme hasta que una ISR active la bandera; mientras tanto el
            # bucle de eventos atiende las demas tareas (red, control, LED).
            await self.flag.wait()
            # Drena la cola: puede haber mas de un evento acumulado si se
            # pulsaron los dos botones antes de que la tarea despertara.
            while self.pending:
                # pop(0) saca el evento mas viejo; pop() sacaria el mas nuevo y
                # se invertiria el orden de atencion.
                nombre = self.pending.pop(0)
                self.count += 1
                # Rama de parada de emergencia: prioridad absoluta, porque el
                # usuario espera corte inmediato de la potencia.
                if nombre == "estop":
                    # trip() termina la sesion activa (si la hay), deja
                    # fault_reason = "parada de emergencia" y charge_kw = 0.
                    # Devuelve el resumen de la sesion o None si no habia.
                    resumen = app.cp.trip("parada de emergencia")
                    # Se abre el rele: 0 = contactor abierto = el vehiculo deja
                    # de recibir potencia, aunque la FSM ya lo haya decidido.
                    app.relay.set(False)
                    # Evento de nivel "critical": va a la flash, a MQTT (QoS 1)
                    # y a la consola. "source": "boton" distingue esta parada de
                    # una orden remota o de una sobretemperatura.
                    app.emit_event("estop", {"source": "boton"}, "critical")
                    # Si habia sesion, trip devolvio su resumen (kWh, duracion,
                    # costo): se publica como fin de sesion.
                    if resumen:
                        app.emit_event("session_end", resumen)
                    # Se resincronizan LED, servo, rele y alarma del buzzer con
                    # el estado FAULT recien fijado por la FSM.
                    app.control.apply_actuators()
                # Rama del pulsador verde: inicia o termina la sesion, o
                # restablece una falla. Se usa elif para que un solo evento no
                # ejecute las dos ramas.
                elif nombre == "session":
                    # Si el cargador esta en FAULT, el boton verde no inicia
                    # nada: intenta el restablecimiento.
                    if app.cp.fault_reason:
                        # Se pasa la temperatura actual (puede ser None si el
                        # DHT22 fallo) para que reset_fault no autorice el
                        # reinicio mientras siga haciendo demasiado calor.
                        ok, msg = app.cp.reset_fault(app.reading.get("temp_c"))
                        # Un solo emit_event con nombre condicional: si ok es
                        # "fault_reset"; si no, "fault_reset_denied". El nivel
                        # queda en el valor por defecto "info".
                        app.emit_event("fault_reset" if ok else "fault_reset_denied",
                                       {"source": "boton", "msg": msg})
                    # Si NO hay falla, el boton verde alterna la sesion.
                    else:
                        # toggle_session() decide solo: si hay sesion activa la
                        # cierra y devuelve (True, resumen); si no, intenta
                        # abrirla y devuelve (True, "sesion N iniciada") o
                        # (False, motivo del rechazo).
                        ok, res = app.cp.toggle_session()
                        # Caso 1: se cerro una sesion. El segundo valor es un
                        # dict con session, kwh, duration_s y cost.
                        if ok and isinstance(res, dict):
                            app.emit_event("session_end", res)
                        # Caso 2: se abrio una sesion. El segundo valor es el
                        # texto de confirmacion, no un dict.
                        elif ok:
                            app.emit_event("session_start",
                                           {"source": "boton", "session": app.cp.session_id})
                            # Beep de confirmacion: 2000 Hz durante 100 ms, en
                            # su propia tarea para no frenar el bucle de botones.
                            app.tasks.run(app.buzzer.beep(
                                cfg.BEEP_OK_HZ, cfg.BEEP_OK_MS), "beep-sesion")
                        # Caso 3: no se pudo (sin vehiculo, ya activa, en falla).
                        # Se avisa con nivel "warning" y un tono grave y largo.
                        else:
                            app.emit_event("session_denied",
                                           {"source": "boton", "msg": res}, "warning")
                            # 600 Hz durante 300 ms: mas grave que el OK para
                            # que se distinga sin mirar la pantalla.
                            app.tasks.run(app.buzzer.beep(
                                cfg.BEEP_DENIED_HZ, cfg.BEEP_DENIED_MS), "beep-denegado")
