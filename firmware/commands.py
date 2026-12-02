# Comandos que llegan por MQTT: validacion, ejecucion y ACK.
#
# Este modulo no conoce los pines ni el LCD: pide cambios a la FSM y a los
# actuadores a traves de la App. Asi el protocolo se prueba/lee aparte.
#
# QUE HACE ESTE ARCHIVO
# ---------------------
# Es la "mesa de entradas" del nodo. La nube publica en el topico de comandos
# (cfg.T_CMD = "ds8/evcharge/ev01/cmd") un JSON como:
#
#     {"v": 2, "sig": "9f2c...",
#      "body": "{\"id\":\"c-42\",\"dev\":\"ev01\",\"cmd\":\"start\",
#               \"args\":{},\"source\":\"panel\",\"ts_ms\":1796159465000}"}
#
# El comando de verdad va dentro de `body`, como texto, y `sig` es su firma
# HMAC-SHA256 con la clave CMD_KEY que comparten el backend y la Pico. Los
# ejemplos de abajo muestran solo el contenido de `body`.
#
# y este modulo:
#   1. descarta los mensajes que no vengan de ese topico (on_mqtt_message);
#   2. convierte el texto JSON a un diccionario (json.loads);
#   3. revisa la firma, que sea para este nodo, que no este vencido y que no
#      sea repetido (verificar). Si algo falla, no se ejecuta: se avisa con el
#      evento "cmd_rechazado" y un ACK con ok=false;
#   4. lanza `handle()` como tarea de asyncio, para no bloquear el bucle de red
#      mientras se publica la respuesta;
#   5. ejecuta la accion pedida con `execute()` (10 comandos posibles);
#   6. arma un ACK con el mismo `id`, lo guarda en la flash y lo publica en
#      cfg.T_ACK con QoS 1.
#
# El comando NUNCA toca el hardware directo: llama a `app.cp` (la FSM de
# microgrid.ChargePoint), a `app.settings`, a `app.store` o a `app.buzzer`, y
# deja que control.py aplique los actuadores en el proximo ciclo de 1 s.
#
# COMANDOS SOPORTADOS (payload reales)
# -----------------------------------
#   ping             {"id":"c1","cmd":"ping"}
#   start            {"id":"c2","cmd":"start"}
#   stop             {"id":"c3","cmd":"stop"}
#   set_mode         {"id":"c4","cmd":"set_mode","args":{"mode":"eco"}}
#   set_limit        {"id":"c5","cmd":"set_limit","args":{"kw":7.5}}
#   demand_response  {"id":"c6","cmd":"demand_response","args":{"limit_kw":4.0}}
#   demand_response  {"id":"c7","cmd":"demand_response","args":{}}   (levanta)
#   reset            {"id":"c8","cmd":"reset"}
#   estop            {"id":"c9","cmd":"estop"}
#   mute             {"id":"c10","cmd":"mute","args":{"on":true}}
#   history          {"id":"c11","cmd":"history","args":{"n":10}}
#
# Un comando desconocido no rompe nada: devuelve ok=False y el texto
# "comando desconocido: <cmd>".
#
# ANALOGIA COTIDIANA
# ------------------
# Es la ventanilla de tramites de una oficina: el publico (la nube) deja un
# formulario escrito a mano (JSON) en la bandeja correcta. El empleado primero
# verifica que el papel sea legible; si no, lo rompe y sigue (JSON invalido).
# Si es legible, mira el numero de tramite (cmd), lo ejecuta y entrega un
# recibo con el mismo numero de expediente (id) que decia el formulario (ACK),
# guardando una copia en el archivo (flash) por si alguien reclama.
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - MQTT: protocolo de mensajeria publish/subscribe sobre TCP. Analogia: una
#   oficina de correos con casilleros; el broker es la oficina, los topicos son
#   los casilleros. Ejemplo: broker.hivemq.com:8883 (con TLS).
# - Broker: servidor MQTT que recibe y reparte los mensajes. Analogia: el
#   centro de clasificacion postal. Ejemplo: broker.hivemq.com.
# - Topico (topic): nombre/canal al que se publica o suscribe. Analogia: la
#   direccion del casillero. Ejemplo: cfg.T_CMD = ds8/evcharge/ev01/cmd.
# - Suscripcion: pedido de "avisame todo lo que llegue a este topico".
#   Analogia: poner el nombre en el casillero. Ejemplo: el nodo se suscribe
#   SOLO a cfg.T_CMD (app.py la registra en network_runner).
# - Payload: contenido (bytes) del mensaje MQTT. Analogia: la carta dentro del
#   sobre. Ejemplo: b'{"id":"c2","cmd":"start"}'.
# - JSON: texto con llaves y valores ("clave": valor) que se lee facil.
#   Analogia: una ficha con casilleros rotulados. Ejemplo:
#   {"cmd":"set_limit","args":{"kw":7.5}}.
# - json.loads: convierte texto JSON en un dict de Python. Lanza ValueError si
#   el texto esta roto. Analogia: abrir el sobre y leer la ficha.
# - QoS (Quality of Service): garantia de entrega MQTT. 0 = "a lo sumo una vez"
#   (puede perderse); 1 = "al menos una vez" (se reintenta hasta el PUBACK, por
#   eso puede llegar duplicado). Analogia: carta normal vs. con acuse de
#   recibo. Ejemplo: el ACK se publica con qos=1.
# - ACK: mensaje de confirmacion. En este proyecto es el JSON de respuesta en
#   cfg.T_ACK con el mismo `id`; en MQTT/QoS 1, el PUBACK es el paquete de
#   confirmacion del broker. Analogia: el recibo firmado del tramite.
# - id: identificador del comando que pone la nube; vuelve igual en el ACK
#   para que la nube sepa a que pedido corresponde. Ejemplo: "c-42".
# - Callback: funcion que un sistema llama cuando ocurre un evento. Analogia:
#   el timbre que suena cuando llega el correo. Ejemplo: app.mqtt.on_message =
#   self.commands.on_mqtt_message.
# - Corrutina: funcion `async def` que puede pausarse en un `await` sin
#   bloquear el resto. Analogia: receta que se puede dejar a medias. Ejemplo:
#   `async def handle(self, msg)`.
# - Tarea (task): corrutina agendada en el bucle de asyncio. Analogia: un
#   tramite que queda en la fila. Ejemplo: `app.tasks.run(self.handle(msg),
#   "comando")`.
# - asyncio: sistema de tareas cooperativas de MicroPython. Analogia: un mozo
#   que atiende varias mesas mientras la cocina trabaja. Aqui permite publicar
#   el ACK sin frenar la recepcion de mas comandos.
# - FSM (maquina de estados finitos): modelo con estados y transiciones.
#   Analogia: un semaforo. Ejemplo: app.cp.state = "CHARGING".
# - Validacion: comprobar que los datos tengan forma y rango antes de usarlos.
#   Analogia: el portero que revisa la entrada. Ejemplo: 1.0 <= kw <= 50.0.
# - Rango: intervalo de valores validos. Ejemplo: set_limit acepta 1..50 kW.
# - Idempotente: repetir la operacion no cambia el resultado. Analogia:
#   apretar dos veces el boton de "abrir" una puerta ya abierta. Ejemplo:
#   `start` dos veces devuelve "la sesion ya esta activa" y no crea otra.
# - Flash: memoria que conserva datos sin corriente. Analogia: un cuaderno.
#   Ejemplo: app.store.log_event guarda cada comando en /data/eventos.jsonl.
# - Store-and-forward: guardar y reenviar despues. Analogia: dejar el paquete
#   en la oficina hasta que haya transporte. Ejemplo: app.publish encola si no
#   hay broker.
# - `_stamp`: helper de app.py que agrega v, device, seq, ts_ms, iso y synced
#   a un JSON. Analogia: el sello de la oficina con fecha y numero.

import json
import time

# config.py aporta los topicos y constantes (T_CMD, T_ACK, T_HISTORY,
# MS_PER_S, BEEP_OK_HZ...). microgrid aporta MODES ("eco", "normal", "fast").
import config as cfg
import microgrid
# log imprime en consola, mem_free() informa RAM libre y num() convierte a
# float devolviendo None si el texto no es numero.
from utils import hmac_sha256, iguales, log, mem_free, num


# abrir_firmado: revisa la firma de un mensaje {"v": 2, "body", "sig"} y
# devuelve su contenido. La usan los comandos y la lista de manillas.
#
# Entradas: msg (dict ya parseado).
# Salidas: (cuerpo, None) si la firma es valida, o (cuerpo_o_None, motivo).
#   `cuerpo` se devuelve aun con la firma mala, solo para poder contestar con
#   su id; quien llama no debe ejecutar nada de lo que diga.
# Ejemplo: abrir_firmado({"v":2,"body":"{...}","sig":"ab12..."}) ->
#   ({"id":"c1","cmd":"ping",...}, None).
def abrir_firmado(msg):
    clave = cfg.CMD_KEY
    # Sin clave no hay forma de saber quien manda: se rechaza todo.
    if not clave:
        return None, "nodo sin CMD_KEY"
    cuerpo_txt = msg.get("body")
    firma = msg.get("sig")
    # Formato viejo (v1) o mensaje armado a mano: no trae body ni sig.
    if not isinstance(cuerpo_txt, str) or not isinstance(firma, str):
        return None, "comando sin firma"
    # El cuerpo se lee antes de comparar firmas solo para tener el id.
    try:
        cuerpo = json.loads(cuerpo_txt)
    # body no es JSON: no hay id al que contestar.
    except ValueError:
        return None, "cuerpo invalido"
    # JSON valido pero no es un objeto (por ejemplo, una lista).
    if not isinstance(cuerpo, dict):
        return None, "cuerpo invalido"
    esperada = hmac_sha256(clave.encode(), cuerpo_txt.encode())
    # Si no coincide, alguien sin la clave lo invento o lo cambio.
    if not iguales(esperada, firma.lower()):
        return cuerpo, "firma invalida"
    return cuerpo, None


# CommandService: recibe, valida y ejecuta los comandos MQTT.
#
# Guarda una sola referencia, `self.app`, para llegar a todo el nodo:
#   app.cp        FSM del cargador (request_start, request_stop, trip...)
#   app.settings  ajustes editables (mode, grid_limit_kw, dr_limit_kw)
#   app.store     flash (log_event, last_readings, last_events, stats)
#   app.publish   publicacion MQTT con cola offline
#   app.tasks     lanzador de corrutinas
#   app.buzzer    aviso sonoro de confirmacion
#   app.relay / app.control  para la parada de emergencia inmediata
#
# Se crea una vez en App.__init__ (`self.commands = CommandService(self)`) y se
# engancha al cliente MQTT con `self.mqtt.on_message = self.commands...`.
class CommandService:
    # Constructor: solo guarda la App. Entradas: `app` (App ya construida).
    # Salidas: el objeto. Efectos: ninguno. Errores: ninguno.
    # Ejemplo real: `self.commands = CommandService(self)`.
    def __init__(self, app):
        # Referencia al nodo completo; no se copia nada para ahorrar RAM.
        self.app = app
        # Ids de los ultimos comandos aceptados (los mas nuevos al final).
        # Sirven para no ejecutar dos veces el mismo comando.
        self.vistos = []
        # Contador de comandos rechazados por seguridad (diagnostico).
        self.rechazados = 0

    # verificar: revisa que un comando venga de verdad del backend.
    #
    # Formato que llega por MQTT (version 2):
    #   {"v": 2, "body": "<JSON del comando como texto>", "sig": "<hex>"}
    # `body` lleva id, dev, cmd, args, source y ts_ms. La firma se calcula
    # sobre el texto EXACTO de body, asi no importa como cada lado ordene o
    # escriba el JSON.
    #
    # Se revisan cuatro cosas, en este orden:
    #   1. la firma HMAC-SHA256 con CMD_KEY (que nadie lo invento ni lo cambio);
    #   2. que sea para este nodo (`dev`), y no para otro con la misma clave;
    #   3. que no este vencido: |ahora - ts_ms| <= CMD_MAX_AGE_S (solo si el
    #      reloj esta en hora; sin hora no se puede juzgar la edad);
    #   4. que su id no se haya ejecutado ya (repeticion).
    # Entradas: msg (dict ya parseado).
    # Salidas: (cuerpo, None) si todo esta bien, o (cuerpo_o_None, motivo).
    #   `cuerpo` se devuelve aun en el rechazo para poder contestar con su id.
    # Efectos: ninguno (no anota el id; eso lo hace handle al aceptarlo).
    # Ejemplo: verificar({"v":2,"body":"{...}","sig":"ab12..."}) ->
    #   ({"id":"c1","cmd":"ping",...}, None).
    def verificar(self, msg):
        cuerpo, motivo = abrir_firmado(msg)
        # Sin firma valida no se sigue revisando.
        if motivo is not None:
            return cuerpo, motivo
        # 2. Destino: firmado, pero para otro cargador.
        if cuerpo.get("dev") != cfg.DEVICE_ID:
            return cuerpo, "comando para otro nodo"
        ts = cuerpo.get("ts_ms")
        # Sin hora entera no se puede juzgar su edad: se rechaza.
        if not isinstance(ts, int):
            return cuerpo, "comando sin hora"
        # 3. Edad: solo si la Pico tiene hora real; sin ella, se confia en el
        #    control de ids de abajo.
        if self.app.clock.synced:
            ahora, _iso = self.app.clock.now()
            # Mas viejo que CMD_MAX_AGE_S, o fechado en el futuro.
            if abs(ahora - ts) > cfg.CMD_MAX_AGE_S * cfg.MS_PER_S:
                return cuerpo, "comando vencido"
        # 4. Repeticion: este id ya se ejecuto.
        if cuerpo.get("id") in self.vistos:
            return cuerpo, "repetido"
        return cuerpo, None

    # on_mqtt_message: callback que el cliente MQTT invoca por cada mensaje.
    #
    # Entradas:
    #   topic (str): topico del mensaje, p. ej. "ds8/evcharge/ev01/cmd".
    #   payload (bytes): contenido, p. ej. b'{"id":"c1","cmd":"ping"}'.
    #   _qos (int): QoS con que llego (0 o 1); aqui no se usa.
    #   _retain (bool): si era un mensaje retenido; aqui no se usa.
    # Salidas: ninguna (el resultado se publica como ACK).
    # Efectos: si el topico y el JSON son validos, agenda `handle()` como tarea
    # "comando"; si no, imprime un aviso y descarta el mensaje.
    # Errores: no lanza; un JSON invalido se captura como ValueError.
    # Quien lo usa: mqtt_client.py a traves de app.mqtt.on_message.
    # Ejemplo real: on_mqtt_message("ds8/evcharge/ev01/cmd",
    #                               b'{"id":"c1","cmd":"ping"}', 1, False).
    def on_mqtt_message(self, topic, payload, _qos, _retain):
        # El nodo solo se suscribe a T_CMD, pero un cliente MQTT podria
        # entregar otros topicos (o un mensaje retenido viejo): se filtra.
        # La lista de manillas tiene su propio camino (ver on_lista).
        if topic == cfg.T_IDTAGS:
            self.on_lista(payload)
            return
        # Cualquier otro topico (o un retenido ajeno) se ignora.
        if topic != cfg.T_CMD:
            return
        # json.loads puede fallar si el payload viene truncado, vacio o no es
        # JSON (por ejemplo, texto plano de otra herramienta): ValueError.
        try:
            msg = json.loads(payload)
        # JSON roto: se avisa en consola y se descarta. No se responde ACK
        # porque no hay `id` confiable al cual contestar.
        except ValueError:
            log("comando con JSON invalido")
            return
        # `handle` es async: se agenda como tarea para que esta callback
        # vuelva enseguida y el bucle de red siga leyendo el socket. El nombre
        # "comando" aparece en los logs si la tarea falla (tasks.py).
        # Antes de obedecer se revisa la firma, el destino, la hora y el id.
        cuerpo, motivo = self.verificar(msg)
        # Todo en orden: se ejecuta como siempre.
        if motivo is None:
            self.app.tasks.run(self.handle(cuerpo), "comando")
            return
        self.rechazados += 1
        log("comando rechazado: %s" % motivo)
        # Un repetido no se contesta: el original ya tuvo su ACK y otro ACK
        # podria pisar ese resultado en el backend.
        # Repetido: ni evento ni ACK.
        if motivo == "repetido":
            return
        # El resto se anota como evento (para la nube y la flash) y, si se
        # sabe el id, se contesta con un ACK de rechazo para que el panel no
        # se quede esperando hasta el timeout.
        cid = cuerpo.get("id", "") if cuerpo else ""
        self.app.emit_event("cmd_rechazado", {"id": cid, "motivo": motivo},
                            "warning")
        # Con id se contesta; sin id no hay a quien.
        if cid:
            self.app.publish(cfg.T_ACK, self.app._stamp(
                {"id": cid, "cmd": str(cuerpo.get("cmd", "")), "ok": False,
                 "result": motivo, "state": self.app.cp.state,
                 "source": "seguridad"}), qos=1)

    # on_lista: recibe la lista firmada de manillas y saldos (T_IDTAGS).
    # Entradas: payload (bytes) con {"v": 2, "body", "sig"}.
    # Efectos: si la firma es valida y la lista es mas nueva, la aplica a la
    #   billetera y emite "lista_aplicada"; si no, emite "lista_rechazada".
    #   Una lista igual a la actual (la retenida, en cada reconexion) se
    #   ignora sin avisar.
    def on_lista(self, payload):
        app = self.app
        # JSON roto: no hay nada que aplicar.
        try:
            msg = json.loads(payload)
        # Mensaje truncado o que no es JSON.
        except ValueError:
            log("lista de manillas con JSON invalido")
            return
        cuerpo, motivo = abrir_firmado(msg)
        # Firma valida: la billetera decide si es mas nueva.
        if motivo is None:
            motivo = app.billetera.aplicar(cuerpo)
        # Aplicada: se avisa cuantas manillas y cobros pendientes quedaron.
        if motivo is None:
            app.emit_event("lista_aplicada", {
                "ts_ms": app.billetera.ts, "manillas": len(app.billetera.manillas),
                "pendientes": len(app.billetera.pendientes)})
        # Rechazada por algo que no sea "ya la tenia": se avisa.
        elif motivo != "sin cambios":
            app.emit_event("lista_rechazada", {"motivo": motivo}, "warning")

    # handle: ejecuta un comando ya parseado, deja rastro y publica el ACK.
    #
    # Entradas: `msg` (dict) con las claves id, cmd, args y source.
    # Salidas: ninguna; el resultado viaja en el ACK.
    # Efectos secundarios:
    #   * llama a execute() (que puede cambiar la FSM, los ajustes, el rele...);
    #   * escribe una linea JSON en /data/eventos.jsonl (store.log_event);
    #   * publica el ACK en cfg.T_ACK con QoS 1 (o lo encola si no hay broker);
    #   * imprime "comando <cmd> (<source>) -> OK|RECHAZADO <result>".
    # Errores: no captura nada; si algo falla, sube a TaskRunner, que lo
    # registra y mantiene viva la tarea de red.
    # Quien la usa: on_mqtt_message().
    # Ejemplo real: handle({"id": "c5", "cmd": "set_limit",
    #                       "args": {"kw": 7.5}, "source": "app"}).
    async def handle(self, msg):
        # Alias local para escribir `app.` en vez de `self.app.` muchas veces.
        app = self.app
        # `id` es el numero de pedido de la nube; si falta, queda "".
        cid = msg.get("id", "")
        # Se anota el id como ya visto (la lista no crece mas que
        # CMD_IDS_RECORDADOS: se olvida el mas viejo).
        # Un comando sin id no se puede recordar.
        if cid:
            self.vistos.append(cid)
            # Lista llena: se olvida el mas viejo.
            if len(self.vistos) > cfg.CMD_IDS_RECORDADOS:
                self.vistos.pop(0)
        # `cmd` se normaliza a texto en minusculas: "Start" y "START" llegan
        # como "start". No se recortan espacios: " start " no coincide.
        cmd = str(msg.get("cmd", "")).lower()
        # `args` debe ser un diccionario; si falta o es null, se usa {} para
        # que los args.get(...) de execute no fallen.
        args = msg.get("args") or {}
        # Origen del comando, para auditar: "mqtt", "app", "boton"...
        source = msg.get("source", "mqtt")
        # Ejecuta la accion. Devuelve (ok, result): ok bool y result texto,
        # numero o dict segun el comando.
        ok, result = self.execute(cmd, args)
        # ACK completo: se parte del payload y _stamp agrega v, device, seq,
        # ts_ms, iso y synced. `state` es el estado FSM al momento de responder.
        ack = app._stamp({"id": cid, "cmd": cmd, "ok": ok, "result": result,
                          "state": app.cp.state, "source": source})
        # Copia local del comando en la flash: permite auditar despues aunque
        # la nube haya perdido el mensaje. Usa la misma marca de tiempo del ACK.
        app.store.log_event({"type": "command", "id": cid, "cmd": cmd, "args": args,
                             "ok": ok, "source": source, "ts_ms": ack["ts_ms"],
                             "iso": ack["iso"]})
        # QoS 1: el broker debe confirmar con PUBACK; si no hay red, app.publish
        # guarda el ACK en la cola (queue=True por defecto).
        app.publish(cfg.T_ACK, ack, qos=1)
        # Linea de consola: comando, origen, veredicto y resultado. `%s` acepta
        # texto, numeros o dict sin convertir nada a mano.
        log("comando %s (%s) -> %s %s" % (cmd, source,
                                          "OK" if ok else "RECHAZADO", result))

    # execute: el "switch" de comandos. Funcion sincrona y sin await.
    #
    # Entradas:
    #   cmd (str): nombre ya en minusculas, p. ej. "set_limit".
    #   args (dict): argumentos del comando, p. ej. {"kw": 7.5}.
    # Salidas: tupla (ok: bool, result: str|dict|int). `ok=False` significa
    # rechazo y `result` explica el motivo.
    # Efectos: depende del comando (FSM, ajustes, flash, rele, buzzer, MQTT).
    # Errores: no lanza por datos invalidos: valida y devuelve (False, motivo).
    # Quien la usa: handle().
    # Ejemplo real: `self.execute("set_limit", {"kw": 7.5})` ->
    # (True, {"mode": "normal", "grid_limit_kw": 7.5, ...}).
    def execute(self, cmd, args):
        # Alias locales: `app` para el nodo, `s` para los ajustes editables.
        app = self.app
        s = app.settings
        # --- ping: prueba de vida. No toca nada. ---
        # Sirve para que la nube sepa si el nodo responde y cuanto lleva
        # encendido. Payload: {"id":"c1","cmd":"ping"}.
        # Respuesta: {"uptime_s": 3725, "free": 84256} (segundos desde el
        # arranque y bytes de RAM libre; -1 si gc no esta disponible).
        if cmd == "ping":
            return True, {"uptime_s": time.ticks_ms() // cfg.MS_PER_S,
                          "free": mem_free()}
        # --- start: pide iniciar la sesion de carga. ---
        # La FSM decide: rechaza si hay falla, si no hay vehiculo o si ya hay
        # sesion. Payload: {"id":"c2","cmd":"start"}.
        if cmd == "start":
            ok, msg = app.cp.request_start()
            # Solo si la FSM acepto se confirma con un pitido corto (2000 Hz,
            # 100 ms) en una tarea aparte para no retrasar el ACK.
            if ok:
                app.tasks.run(app.buzzer.beep(cfg.BEEP_OK_HZ, cfg.BEEP_OK_MS),
                              "beep-start")
            return ok, msg
        # --- stop: termina la sesion activa. ---
        # Devuelve el resumen (kwh, duracion, costo) y emite el evento
        # session_end para la nube. Payload: {"id":"c3","cmd":"stop"}.
        if cmd == "stop":
            ok, res = app.cp.request_stop("remoto")
            # Si habia sesion, se publica el cierre en T_EVENTS (QoS 1) con el
            # resumen y el motivo "remoto".
            if ok:
                app.emit_event("session_end", res)
            return ok, res
        # --- set_mode: cambia eco | normal | fast. ---
        # Payload: {"id":"c4","cmd":"set_mode","args":{"mode":"eco"}}.
        # Se normaliza a minusculas y se valida contra microgrid.MODES.
        if cmd == "set_mode":
            modo = str(args.get("mode", "")).lower()
            # Modo fuera de la lista: se rechaza sin tocar la FSM ni la flash.
            if modo not in microgrid.MODES:
                return False, "modo invalido (eco|normal|fast)"
            # Aceptado: se aplica, se persiste en estado.json y se devuelve el
            # estado completo de los ajustes.
            s.mode = modo
            app._save_state()
            return True, s.as_dict()
        # --- set_limit: limite de potencia contratada con la red. ---
        # Payload: {"id":"c5","cmd":"set_limit","args":{"kw":7.5}}.
        # num() convierte a float y devuelve None si "kw" falta o no es numero.
        if cmd == "set_limit":
            kw = num(args.get("kw"))
            # Rango 1..50 kW (igual que microgrid.Settings.from_dict): por
            # debajo de 1 kW el cargador no podria ni arrancar; por encima de
            # 50 kW se sale de cualquier instalacion monofasica real.
            if kw is None or not 1.0 <= kw <= 50.0:
                return False, "kw fuera de rango (1..50)"
            # Se guarda y persiste: sobrevive a un reinicio del nodo.
            s.grid_limit_kw = kw
            app._save_state()
            return True, s.as_dict()
        # --- demand_response: limite temporal pedido por la red electrica. ---
        # Payload con limite: {"id":"c6","cmd":"demand_response",
        #                       "args":{"limit_kw":4.0}}.
        # Payload sin limite: {"id":"c7","cmd":"demand_response","args":{}}.
        if cmd == "demand_response":
            kw = args.get("limit_kw")
            # Sin "limit_kw" (o con null) se levanta la restriccion: None
            # significa "sin limite de respuesta a la demanda".
            if kw is None:
                s.dr_limit_kw = None
            # Con un valor: se valida 0..50 kW (0 = no tomar nada de la red).
            else:
                kw = num(kw)
                # Valor no numerico o fuera de rango: no se cambia nada y se
                # explica el motivo.
                if kw is None or not 0.0 <= kw <= 50.0:
                    return False, "limit_kw fuera de rango (0..50)"
                s.dr_limit_kw = kw
            # Se persiste y se emite un evento nivel "warning" porque afecta
            # la potencia disponible de inmediato.
            app._save_state()
            app.emit_event("demand_response", {"limit_kw": s.dr_limit_kw}, "warning")
            return True, s.as_dict()
        # --- reset: limpia una falla (si la temperatura ya bajo). ---
        # Payload: {"id":"c8","cmd":"reset"}. Usa la ultima temperatura medida
        # (app.reading["temp_c"], puede ser None si el DHT22 fallo) para no
        # reactivar con el cargador caliente.
        if cmd == "reset":
            ok, msg = app.cp.reset_fault(app.reading.get("temp_c"))
            # Solo si la FSM acepto se emite fault_reset para la nube.
            if ok:
                app.emit_event("fault_reset", {"source": "remoto"})
            return ok, msg
        # --- estop: parada de emergencia remota. ---
        # Payload: {"id":"c9","cmd":"estop"}. Es el unico comando que actua
        # sobre el rele en el acto, sin esperar al ciclo de control de 1 s.
        if cmd == "estop":
            # trip() pasa la FSM a FAULT y cierra la sesion si estaba activa;
            # devuelve el resumen de esa sesion o None.
            res = app.cp.trip("parada remota")
            # Rele abierto YA: el vehiculo deja de recibir potencia.
            app.relay.set(False)
            # Refresca los demas actuadores (LED, servo, buzzer) al estado FAULT.
            app.control.apply_actuators()
            # Evento critico para que la nube y el panel se enteren al instante.
            app.emit_event("estop", {"source": "remoto"}, "critical")
            # Si habia una sesion, se cierra tambien con su resumen.
            if res:
                app.emit_event("session_end", res)
            # El ACK siempre es OK: la parada se ejecuto aunque no hubiera sesion.
            return True, "cargador detenido"
        # --- mute: silencia o reactiva el buzzer. ---
        # Payload: {"id":"c10","cmd":"mute","args":{"on":true}} (silenciar) o
        # {"id":"c11","cmd":"mute","args":{"on":false}} (reactivar).
        # Sin "on" se asume true (silenciar). No se persiste: un reinicio
        # vuelve a dejar el buzzer activo.
        if cmd == "mute":
            app.buzzer.muted = bool(args.get("on", True))
            return True, {"muted": app.buzzer.muted}
        # --- history: pide a la flash las ultimas filas y eventos. ---
        # Payload: {"id":"c12","cmd":"history","args":{"n":10}}; sin "n" usa 5.
        # La respuesta NO va en el ACK: se publica completa en cfg.T_HISTORY.
        if cmd == "history":
            # int(num(...) or 5): convierte a numero, y si falta o es 0 usa 5.
            # Luego se limita a 1..20 para no publicar un JSON gigante.
            n = int(num(args.get("n")) or 5)
            n = max(1, min(n, 20))
            # Tres consultas a la flash: lecturas del CSV, eventos y uso de
            # disco (bytes, cola y errores).
            datos = {"readings": app.store.last_readings(n),
                     "events": app.store.last_events(n),
                     "storage": app.store.stats()}
            # queue=False: el historial es una foto del momento; si no hay
            # broker no tiene sentido guardarlo para enviarlo horas despues.
            app.publish(cfg.T_HISTORY, app._stamp(datos), qos=1, queue=False)
            return True, {"sent": n}
        # Ningun `if` coincidio: comando desconocido. Se devuelve el nombre
        # recibido para que la nube detecte un error de tipeo o una version
        # de firmware distinta.
        return False, "comando desconocido: %s" % cmd
