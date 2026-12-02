# ---------------------------------------------------------------------------
# Tareas de fondo con seguimiento.
# ---------------------------------------------------------------------------
#
# QUE ES ESTE ARCHIVO
# -------------------
# En un nodo con asyncio casi todo el trabajo pasa "de fondo": el LED parpadea,
# el buzzer suena, la red reconecta, las entradas esperan un pulsador. Cada una
# de esas cosas es una corrutina que se lanza y sigue su vida.
#
# Antes cada `asyncio.create_task(...)` era fuego y olvido: si el beep o la
# publicacion fallaban, el error se perdia. TaskRunner envuelve la corrutina,
# registra la excepcion y guarda la tarea para poder cancelarla.
#
# ANALOGIA COTIDIANA
# ------------------
# Es el "pizarron de encargos" de una oficina. En vez de gritar una orden y
# olvidarse, se anota en el pizarron (la lista `_tareas`), se le pone nombre
# ("buzzer", "red") y, si algo sale mal, se deja constancia en el libro de
# novedades (el `log`). Al cerrar la oficina se borra el pizarron y se avisa a
# todos que paren (`cancelar()`).
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - asyncio: sistema que permite varias tareas "a la vez" sin hilos; se turnan
#   cuando una espera. Analogia: un mozo atendiendo varias mesas mientras la
#   comida se cocina. Ejemplo: la App lanza 5 tareas de fondo.
# - Corrutina: funcion que puede pausarse en un `await`; se declara con
#   `async def`. Analogia: una receta que se puede dejar a medias y retomar.
#   Ejemplo: app.buzzer.beep(...) es una corrutina.
# - Tarea (Task): corrutina ya puesta en marcha por el bucle de eventos.
#   Analogia: el encargo ya anotado y en ejecucion, no solo la receta.
#   Ejemplo: `tarea = asyncio.create_task(...)`.
# - create_task: pide al bucle de eventos que empiece a correr la corrutina ya.
#   Devuelve una Task, que es un objeto con estado (pendiente/terminada).
# - fire-and-forget ("disparar y olvidar"): lanzar una tarea y no esperar su
#   resultado. Es comodo pero peligroso: sin una referencia, la tarea puede
#   recolectarse y su error se pierde. TaskRunner lo arregla.
# - Referencia: variable que mantiene vivo un objeto. Si nadie apunta a la
#   Task, el recolector de basura puede borrarla. Analogia: si nadie tiene la
#   ficha del encargo, el encargo desaparece.
# - Excepcion: aviso de error que corta el flujo normal. Analogia: la alarma
#   que obliga a atender. Ejemplo: un beep que falla por un pin mal puesto.
# - CancelledError: excepcion especial que se lanza cuando alguien cancela la
#   tarea (por ejemplo, al apagar el nodo). NO es una falla: es una orden de
#   parada y hay que dejarla pasar.
# - cancel(): pide a la tarea que se detenga en su proximo `await`.
# - done(): True si la tarea ya termino (bien, mal o cancelada).
# - log: funcion de utils.py que imprime con el prefijo [ev]. Se pasa como
#   parametro (`TaskRunner(log)`), no se importa, para poder sustituirla en
#   las pruebas.
# - %s: formato de texto. Ejemplo: "tarea %s fallo: %s" % ("buzzer", exc) da
#   "tarea buzzer fallo: pin invalido".
# - RAM: memoria de trabajo (264 KB en la Pico). La lista `_tareas` debe quedar
#   corta: por eso se limpian las tareas terminadas en cada lanzamiento.

import asyncio


class TaskRunner:
    # Registro de tareas de fondo del nodo.
    #
    # Se crea UNA vez en App.__init__ (`self.tasks = TaskRunner(log)`) y desde
    # ahi todos los modulos lanzan trabajo con `app.tasks.run(...)`.
    #
    # Guarda dos cosas:
    #   * `_log`: la funcion que imprime avisos (utils.log en produccion);
    #   * `_tareas`: la lista de Tasks vivas, que da nombre y referencia a cada
    #     corrutina para (a) que no la borre el recolector y (b) poder
    #     cancelarlas al cerrar.
    #
    # Efectos: crear tareas; escribir en consola cuando una falla.
    # Errores: `run()` no lanza por un fallo de la corrutina (lo atrapa
    # `_envolver`); si la corrutina no es "awaitable", create_task lanza
    # TypeError.
    def __init__(self, log):
        # Entrada: log, funcion que recibe un str y lo imprime.
        #   Ejemplo: utils.log -> "[ev] tarea buzzer fallo: ...".
        # Salida: ninguna (constructor).
        # Efecto: deja la lista de tareas vacia y lista para usar.
        self._log = log
        self._tareas = []

    def run(self, corrutina, nombre):
        # Lanza una corrutina de fondo y la deja registrada.
        #
        # Entradas:
        #   corrutina: objeto "awaitable" ya creado (NO una funcion). Ejemplo:
        #     app.buzzer.beep(cfg.BEEP_OK_HZ, cfg.BEEP_OK_MS).
        #   nombre: etiqueta corta para los mensajes de error. Ejemplo:
        #     "buzzer", "red", "publicar", "comando".
        # Salida: la Task creada (se puede await o cancelar aparte).
        # Efectos: arranca la corrutina en el bucle de eventos y agrega la Task
        #   a `_tareas`.
        # Errores: no propaga los de la corrutina; los registra `_envolver`.
        # Quien la usa: app.py (led, buzzer, entradas, red, latido, publicar),
        #   commands.py (comando, beeps) e inputs.py (beeps).
        # Llamada real: app.tasks.run(app.network.heartbeat(), "latido")
        # Limpia referencias a tareas ya terminadas.
        #
        # Sin esta limpieza la lista creceria para siempre: cada publicacion
        # MQTT lanza una tarea y el nodo corre meses. La lista por comprension
        # conserva solo las que siguen pendientes (`done()` es False).
        self._tareas = [t for t in self._tareas if not t.done()]
        # Se envuelve SIEMPRE la corrutina en _envolver: asi el error queda
        # registrado con el nombre de la tarea en vez de perderse en el bucle.
        tarea = asyncio.create_task(self._envolver(corrutina, nombre))
        # La referencia en la lista es lo que impide que el recolector de
        # basura se lleve la tarea a medio camino.
        self._tareas.append(tarea)
        # Se devuelve la Task para quien quiera esperarla o cancelarla.
        return tarea

    async def _envolver(self, corrutina, nombre):
        # Ejecuta la corrutina y centraliza el manejo de sus errores.
        #
        # Entradas: corrutina (awaitable), nombre (str, para el log).
        # Salida: ninguna.
        # Efectos: si la corrutina falla, imprime una linea de error; si
        #   termina bien, no imprime nada.
        # Errores: re-lanza CancelledError (es una orden de parada, no una
        #   falla); cualquier otra excepcion se registra y se descarta.
        # Quien la usa: solo run(), a traves de create_task.
        # Llamada real: no se llama a mano; la programa run().
        # Se espera la corrutina real. A partir de aca corre el trabajo del
        # LED, del buzzer, de la red o de lo que se haya pedido.
        try:
            await corrutina
        # La cancelacion NO es una falla: alguien pidio parar (por ejemplo
        # TaskRunner.cancelar() al apagar). Se vuelve a lanzar para que el
        # bucle de eventos sepa que la tarea quedo cancelada de verdad.
        except asyncio.CancelledError:
            raise
        # Cualquier otro error se anota con el nombre de la tarea. Se usa
        # "except Exception" (no "except:" a secas) para no atrapar
        # KeyboardInterrupt ni SystemExit, que deben seguir su curso.
        except Exception as exc:  # noqa: BLE001
            self._log("tarea %s fallo: %s" % (nombre, exc))

    def cancelar(self):
        # Detiene todas las tareas registradas.
        #
        # Entradas: ninguna.
        # Salida: ninguna.
        # Efectos: pide cancel() a cada Task y vacia la lista. Las tareas se
        #   detienen en su proximo `await`; las que estan esperando un sleep
        #   despiertan con CancelledError.
        # Errores: no lanza; cancelar una tarea ya terminada es inocuo.
        # Quien la usa: app.py al cerrar el nodo (parada ordenada).
        # Llamada real: app.tasks.cancelar()
        # Se recorre la lista actual: no se modifica dentro del bucle (la lista
        # se reemplaza recien al final), asi que el for es seguro. Cada
        # cancel() es una peticion, no un corte inmediato: la tarea termina en
        # su siguiente punto de espera.
        for tarea in self._tareas:
            tarea.cancel()
        # Se suelta la lista: ya no hace falta conservar las referencias y asi
        # la RAM queda libre para el apagado.
        self._tareas = []
