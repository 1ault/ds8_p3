# ---------------------------------------------------------------------------
# Red: WiFi, reloj, MQTT, cola offline y latido.
# ---------------------------------------------------------------------------
#
# La App crea este modulo una vez y arranca `run()` y `heartbeat()` como tareas
# de fondo. Todo lo que falla se reintenta con backoff.
#
# QUE ES ESTE ARCHIVO
# -------------------
# Es el "supervisor de comunicaciones" del nodo. Su trabajo es que la nube
# reciba los datos aunque la red sea pesima: conecta el WiFi, sincroniza el
# reloj, conecta el broker MQTT, avisa "estoy online", reenvia lo que quedo
# pendiente y, si el broker se cae, vuelve a empezar sin bloquear el control
# electrico (que vive en otras tareas de asyncio).
#
# ANALOGIA COTIDIANA
# ------------------
# Es el cadete de una oficina que cada manana intenta llegar al correo. Si el
# porton esta cerrado (WiFi caido), espera un poco y lo intenta otra vez, cada
# vez con mas paciencia (backoff: 2 s, 4 s, 8 s...). Cuando logra entrar,
# entrega la carta de "estoy disponible" (status online), despues reparte las
# cartas que se habian acumulado en el cajon (flush_queue) y se queda esperando
# a que cierren para volver a empezar. Mientras tanto, cada 30 s avisa por
# radio "sigo vivo" (heartbeat).
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - asyncio: sistema de tareas cooperativas sin hilos; una tarea espera con
#   await y el resto sigue. Analogia: un mozo atendiendo varias mesas.
#   Ejemplo: run() espera 2 s sin congelar el control del cargador.
# - await: "espera aqui sin bloquear el resto". Ejemplo: await
#   asyncio.sleep(2) pausa esta tarea 2 s y deja correr las demas.
# - WiFi: red inalambrica local. Aqui la del simulador, "Wokwi-GUEST".
# - CYW43: chip de radio de la Pico W. Su DHCP puede tardar; por eso hay
#   reintentos y esperas.
# - DHCP: protocolo con el que el router entrega la IP. Analogia: el portero
#   que asigna numero de habitacion.
# - NTP: protocolo para preguntar la hora exacta por Internet. Analogia:
#   llamar al reloj atomico. Ejemplo: pool.ntp.org.
# - RTC: reloj interno de la Pico; si no hay NTP arranca en 2021 y las marcas
#   de tiempo quedan viejas.
# - MQTT: protocolo de mensajes "publica/suscribe" sobre TCP. Analogia: una
#   oficina de correos con casilleros por tema. Broker: la oficina.
# - Broker: servidor MQTT. Aqui broker.hivemq.com:1883.
# - Topico: "casillero" con nombre. Ejemplo: ds8/evcharge/ev01/status.
# - QoS (calidad de servicio): 0 = a lo sumo una vez (se puede perder), 1 = al
#   menos una vez (se confirma con PUBACK). Analogia: carta simple o con acuse
#   de recibo.
# - PUBACK: confirmacion del broker de que recibio un PUBLISH con QoS 1.
# - Retenido (retain): el broker guarda el ultimo mensaje del topico y lo
#   entrega a quien se suscriba despues. Analogia: el ultimo cartel pegado en
#   la puerta. Se usa en status para que el panel sepa el estado al entrar.
# - Last Will ("ultima voluntad"): mensaje que el broker guarda al conectar y
#   publica SOLO si el nodo se cae sin despedirse. Analogia: la nota "si no
#   vuelvo, avisen que estoy offline". Aqui publica online=false.
# - Backoff exponencial: esperar cada vez mas entre intentos (2, 4, 8... 60 s
#   como tope). Evita martillar al broker. Analogia: insistir con mas calma.
# - Store-and-forward ("guardar y reenviar"): si no hay red, el mensaje se
#   guarda en flash (pendientes.jsonl) y se manda al reconectar. Es lo que hace
#   flush_queue().
# - Cola: lista ordenada de mensajes esperando turno. Primero entra, primero
#   sale (FIFO). Analogia: la fila del banco.
# - Latido (heartbeat): linea periodica de diagnostico. Ejemplo: cada 30 s,
#   "latido estado=CHARGING mqtt=True cola=3 irq=7 mem=41000".
# - IRQ (interrupcion): aviso del hardware que corta el flujo normal. Aqui se
#   cuentan los pulsadores atendidos (`app.inputs.count`).
# - FSM: maquina de estados del cargador (LIBRE, CARGANDO, FALLA...).
#   `app.cp.state` es el nombre del estado actual.
# - %s: formato de texto. Ejemplo: "estado=%s" % "CHARGING".
# - %d: formato de entero. Ejemplo: "cola=%d" % 3.
# - None: "no hay valor". Ejemplo: mem_free() devuelve -1 si no puede medir.
#
# CONSTANTES DE config.py QUE USA (valores de fabrica)
# ----------------------------------------------------
#   MQTT_RETRY_MIN_S = 2        primer backoff (s)
#   MQTT_RETRY_MAX_S = 60       tope del backoff (s)
#   MQTT_RETRY_PAUSE_S = 5      pausa cuando se agotan los intentos (s)
#   MQTT_CONNECT_ATTEMPTS = 5   intentos por ciclo
#   HEARTBEAT_S = 30            periodo del latido (s)
#   NTP_HOST = "pool.ntp.org"   servidor de hora
#   T_STATUS / T_CMD            topicos de estado y de comandos
#   DEVICE_ID = "ev01"          nombre del nodo dentro de los JSON
#   FIRMWARE_VERSION = "1.0.0"  version que se anuncia al conectar
#   WIFI_SSID = "Wokwi-GUEST"   red a la que se conecta
#
# QUIEN LO USA
# ------------
#   app.py -> self.network = NetworkRunner(self) y luego
#             app.tasks.run(app.network.run(), "red")
#             app.tasks.run(app.network.heartbeat(), "latido")
#
# La clase NO se prueba en CPython porque depende del hardware y del broker;
# su logica es simple a proposito: reintentar y volver a empezar.

import asyncio
import json

import config as cfg
from mqtt_client import conectar_con_reintentos
from utils import log, mem_free


class NetworkRunner:
    # Supervisor de la conexion del nodo con la nube.
    #
    # Se crea UNA vez en App.__init__ y recibe `app` (el controlador completo)
    # en vez de cada pieza por separado. Asi puede leer y escribir el estado
    # compartido: app.wifi, app.clock, app.mqtt, app.store, app.display,
    # app.persist, app.cp y app.inputs.
    #
    # No guarda estado propio mas alla de esa referencia: todo el estado de la
    # conexion vive en los objetos que usa. Eso evita copias desincronizadas.
    #
    # Efectos: pantalla del LCD, radio WiFi, sockets TCP, flash (cola offline),
    #   eventos y consola.
    # Errores: ninguna excepcion deberia escapar; los fallos de red se
    #   convierten en esperas y reintentos. Si algo raro sube, lo atrapa
    #   TaskRunner._envolver y lo registra como "tarea red fallo: ...".
    def __init__(self, app):
        # Entrada: app (objeto App ya construido). Ejemplo: la App del nodo.
        # Salida: ninguna (constructor).
        # Efecto: solo guarda la referencia; no toca hardware ni red todavia.
        self.app = app

    async def run(self):
        # Bucle principal de la red: conectar, anunciar, reenviar y vigilar.
        #
        # Entradas: ninguna (lee config y app).
        # Salidas: ninguna; en la practica no termina nunca (while True).
        # Efectos: WiFi, NTP, MQTT, LCD, flash (flush_queue), eventos y log.
        # Errores: no lanza. Cada fallo se traduce en un sleep + continue.
        # Quien la usa: App.run() la lanza como tarea "red".
        # Llamada real: app.tasks.run(app.network.run(), "red")
        app = self.app
        # Espera inicial del backoff. Se guarda en variable local porque se
        # duplica en cada fallo: 2 -> 4 -> 8 -> 16 -> 32 -> 60 (tope).
        espera = cfg.MQTT_RETRY_MIN_S
        # El bucle no termina nunca: la red se vigila toda la vida del nodo.
        # Cada vuelta representa un ciclo "de arriba abajo": WiFi, reloj,
        # MQTT, anuncio, cola y espera de caida.
        while True:
            # Si no hay WiFi, todo lo demas es imposible: primero se muestra
            # en el LCD que se esta conectando y se intenta la conexion.
            if not app.wifi.conectado():
                app.display.text("Conectando WiFi", cfg.WIFI_SSID)
                # app.wifi.conectar() es asincrona: espera sin congelar el
                # control electrico. Devuelve True si logro asociarse.
                if not await app.wifi.conectar():
                    # Fallo: se duerme el backoff actual y se duplica para la
                    # proxima, con tope MQTT_RETRY_MAX_S (60 s).
                    await asyncio.sleep(espera)
                    espera = min(espera * 2, cfg.MQTT_RETRY_MAX_S)
                    # continue vuelve al inicio del while: reintenta el WiFi
                    # sin pasar por reloj ni MQTT.
                    continue
                # Conecto: el backoff vuelve al minimo (2 s) para el proximo
                # corte, que puede tardar horas.
                espera = cfg.MQTT_RETRY_MIN_S
            # El reloj solo se sincroniza si todavia no lo esta: repetir NTP
            # cada vuelta gastaria red y tiempo sin necesidad.
            if not app.clock.synced:
                # sync_any prueba NTP (pool.ntp.org) y, si falla, la cabecera
                # HTTP Date. Devuelve True si alguna via funciono.
                if app.clock.sync_any(cfg.NTP_HOST):
                    # now() devuelve (ts_ms, iso); el entero no se usa aca,
                    # por eso se descarta en `_ts`. Ejemplo de iso:
                    # "2026-05-01T08:00:03".
                    _ts, iso = app.clock.now()
                    log("reloj sincronizado (%s): %s" % (app.clock.source, iso))
                # Si NTP y HTTP fallan, se avisa y se sigue: las marcas de
                # tiempo usaran el RTC (que arranca en 2021). No es fatal.
                else:
                    log("reloj sin sincronizar: %s" % app.clock.last_error)

            # Conexion MQTT, probando los brokers en orden (modo hibrido):
            # primero el local del backend y, si no contesta, HiveMQ.
            ok = await self.conectar_broker()
            # Si ningun broker contesto, no tiene sentido publicar nada:
            # se espera 5 s (MQTT_RETRY_PAUSE_S) y se recomienza el ciclo
            # completo, incluido el WiFi.
            if not ok:
                await asyncio.sleep(cfg.MQTT_RETRY_PAUSE_S)
                continue

            # Anuncio "estoy online" en status. Se publica con QoS 1 y
            # retain=True: el broker guarda este JSON y lo entrega a cualquier
            # panel que se suscriba despues. Campos: device, online=true,
            # version de firmware, IP actual y cantidad de arranques.
            await app.mqtt.publicar(cfg.T_STATUS, json.dumps(
                {"device": cfg.DEVICE_ID, "online": True, "fw": cfg.FIRMWARE_VERSION,
                 "ip": app.wifi.ip(), "boots": app.persist["boots"],
                 "broker": app.broker}), 1, True)
            # Evento de dominio "online": se guarda en flash (log_event), se
            # publica en events con QoS 1 y se imprime. `boots` permite ver
            # reinicios desde la nube.
            app.emit_event("online", {"ip": app.wifi.ip(),
                                      "boots": app.persist["boots"]})
            # Con la sesion MQTT viva, se vacia la cola de mensajes guardados
            # mientras no habia red (store-and-forward).
            await self.flush_queue()
            # esperar_caida() se bloquea hasta que el cliente MQTT detecte que
            # la conexion se perdio (socket roto o keepalive sin respuesta).
            # No consume CPU: es un Event de asyncio.
            await app.mqtt.esperar_caida()
            log("MQTT caido; reconectando")
            # Cierre ordenado del cliente: corta sus tareas internas de lectura
            # y keepalive y libera el socket antes de reintentar.
            await app.mqtt.cerrar()

    async def conectar_broker(self):
        # Prueba los brokers de app.brokers en orden y se queda con el primero
        # que acepte la conexion.
        #
        # Entradas: ninguna (usa app.brokers y app.mqtt).
        # Salidas: True si quedo conectado y suscrito; False si ninguno contesto.
        # Efectos: cambia host, puerto, TLS y CA de app.mqtt y anota en
        #   app.broker cual se esta usando ("local" o "nube").
        # Ejemplo: backend apagado -> "local" falla 2 veces -> "nube" conecta.
        app = self.app
        # Se recorren los brokers de arriba abajo (el local primero).
        for nombre, host, port, tls, ca, intentos in app.brokers:
            # El mismo cliente sirve para cualquier broker: solo cambia a
            # donde se conecta. La CA es la que firma el certificado de ESE
            # broker (la propia para el local, la de Amazon para HiveMQ).
            app.mqtt.host, app.mqtt.port, app.mqtt.tls, app.mqtt.ca = host, port, tls, ca
            #   - topicos: comandos (T_CMD) y la lista firmada de manillas
            #     (T_IDTAGS, retenida: llega apenas se suscribe), con QoS 1.
            #   - will_topic=will_msg: Last Will. Si el nodo desaparece, el
            #     broker publica {"device":"ev01","online":false} en status.
            #   - intentos: 2 con el local (falla rapido si el backend esta
            #     apagado) y 5 con HiveMQ.
            ok = await conectar_con_reintentos(
                app.mqtt, [(cfg.T_CMD, 1), (cfg.T_IDTAGS, 1)], will_topic=cfg.T_STATUS,
                will_msg=json.dumps({"device": cfg.DEVICE_ID, "online": False}),
                log=log, intentos=intentos)
            # Este broker contesto: se anota y no se prueban los demas.
            if ok:
                app.broker = nombre
                log("usando el broker %s (%s:%d)" % (nombre, host, port))
                return True
            # No contesto: se avisa y se pasa al siguiente de la lista.
            log("broker %s no disponible" % nombre)
        app.broker = ""
        return False

    async def flush_queue(self):
        # Reenvia los mensajes que quedaron guardados offline.
        #
        # Entradas: ninguna (usa app.store y app.mqtt).
        # Salidas: ninguna. Devuelve al llamador cuando la cola quedo vacia,
        #   cuando fallo un envio o cuando no habia nada pendiente.
        # Efectos: lee y borra pendientes.jsonl (take_queue) y publica MQTT;
        #   si un envio falla, vuelve a guardar el resto (enqueue).
        # Errores: no lanza; cualquier fallo de publicacion corta el envio y
        #   devuelve los mensajes a la cola para el proximo ciclo.
        # Quien la usa: solo run(), justo despues del anuncio online.
        # Llamada real: await self.flush_queue()
        app = self.app
        # take_queue() renombra pendientes.jsonl a .sending y devuelve la lista
        # de dicts {"t": topico, "p": payload}. El rename hace que un corte de
        # energia a mitad de envio no pierda ni duplique lineas.
        pendientes = app.store.take_queue()
        # Si no habia nada guardado, no hay nada que hacer: se sale sin
        # imprimir el log de reenvio (evita ruido en cada reconexion normal).
        if not pendientes:
            return
        # Se informa cuantos mensajes habia: util para diagnosticar cortes
        # largos de red. Ejemplo: "reenviando 3 mensajes guardados offline".
        log("reenviando %d mensajes guardados offline" % len(pendientes))
        # Se recorre en orden (primero el mas viejo) para que la nube reciba
        # los eventos en el mismo orden en que ocurrieron. `i` es la posicion
        # actual y sirve para saber desde donde devolver si algo falla.
        for i, item in enumerate(pendientes):
            # Un solo mensaje puede fallar (broker que se cae justo ahora,
            # payload raro); se protege el envio individual.
            try:
                await app.mqtt.publicar(item["t"], item["p"], 1)
            # Si falla el mensaje i, los anteriores ya se entregaron. Se
            # devuelven a la cola el actual y todos los siguientes, desde
            # pendientes[i:] (incluye item). Asi no se pierde nada y no se
            # duplica lo ya publicado.
            except Exception:  # noqa: BLE001
                # Se devuelven a la cola el mensaje actual y todos los que
                # seguian: pendientes[i:] incluye item, asi no se pierde nada.
                for resto in pendientes[i:]:
                    app.store.enqueue(resto["t"], resto["p"])
                # Se corta el flush: la red acaba de fallar, insistir con los
                # siguientes solo generaria mas errores.
                return

    async def heartbeat(self):
        # Imprime un latido de diagnostico cada HEARTBEAT_S segundos.
        #
        # Entradas: ninguna (lee app.cp.state, app.mqtt.conectado,
        #   app.store.queue_len(), app.inputs.count y mem_free()).
        # Salidas: ninguna; no termina nunca.
        # Efectos: escribe una linea en la consola y, a traves de mem_free(),
        #   ejecuta gc.collect() (libera RAM).
        # Errores: no lanza; si un dato no existe, el formato % fallaria y lo
        #   registraria TaskRunner como "tarea latido fallo: ...".
        # Quien la usa: App.run() como tarea "latido".
        # Llamada real: app.tasks.run(app.network.heartbeat(), "latido")
        app = self.app
        # Bucle infinito: el latido acompana toda la vida del nodo.
        while True:
            # Se espera primero y se imprime despues: asi el primer latido
            # sale a los 30 s, cuando ya hay datos utiles (no en el arranque).
            await asyncio.sleep(cfg.HEARTBEAT_S)
            # Resincronizacion periodica del reloj: el cristal se desfasa con
            # las horas y la hora importa para el TLS y para el vencimiento de
            # los comandos. Solo con WiFi; si falla, se reintenta en el
            # proximo latido y la hora anterior se sigue usando.
            # Se resincroniza solo con WiFi, con una hora previa buena y si ya
            # paso CLOCK_RESYNC_S (la primera sincronizacion es de run()).
            if app.wifi.conectado() and app.clock.synced and                     app.clock.needs_resync(cfg.CLOCK_RESYNC_S):
                # Solo se avisa si funciono; si no, se reintenta en el proximo
                # latido con la hora anterior.
                if app.clock.sync_any(cfg.NTP_HOST):
                    log("reloj resincronizado (%s)" % app.clock.source)
            # %s: texto/bool; %d: enteros (cola, IRQ, memoria libre).
            log("latido estado=%s mqtt=%s cola=%d irq=%d mem=%d" % (
                app.cp.state, app.mqtt.conectado, app.store.queue_len(),
                app.inputs.count, mem_free()))
