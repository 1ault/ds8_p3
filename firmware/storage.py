# ---------------------------------------------------------------------------
# Almacenamiento local resiliente en la flash de la Pico W.
# ---------------------------------------------------------------------------
#
# Archivos en /data:
#
#   lecturas.csv       una fila por muestra (con rotacion a lecturas.1.csv)
#   eventos.jsonl      eventos y comandos ejecutados (JSON por linea)
#   pendientes.jsonl   cola store-and-forward: mensajes MQTT no entregados
#   estado.json        contadores persistentes (seq, energia total, sesion)
#
# Resiliencia:
#   * `estado.json` se escribe en un temporal y se renombra (os.rename es
#     atomico en LittleFS): un corte de energia nunca deja el archivo a medias.
#   * La cola de pendientes se vacia al reconectar MQTT, en orden.
#   * Cada escritura hace flush inmediato; si la flash falla, el error se
#     cuenta y el nodo sigue operando (la nube tiene la copia principal).
#
# QUE ES ESTE ARCHIVO
# -------------------
# Es el "cuaderno de campo" del nodo. Guarda en la flash cuatro cosas: las
# lecturas periodicas (CSV), los eventos de dominio (JSONL), los mensajes que
# no se pudieron enviar por MQTT (cola store-and-forward) y los contadores que
# deben sobrevivir a un corte de luz (estado.json).
#
# Ningun otro modulo abre archivos: todos pasan por LocalStore. Asi hay un solo
# lugar donde se decide cuando rotar, como escribir sin corromper y que hacer
# si la flash esta llena.
#
# ANALOGIA COTIDIANA
# ------------------
# Es el archivero de una oficina: un cuaderno de planilla (CSV) donde se anota
# una linea cada 10 s, una carpeta de novedades (eventos), una bandeja de
# "salida" con cartas que no se pudieron entregar (cola) y una ficha con los
# totales que hay que conservar (estado). Cuando el cuaderno se llena, se
# archiva el tomo viejo y se empieza uno nuevo (rotacion). Y para no escribir
# una ficha a medias si se corta la luz, primero se escribe en un borrador y
# despues se cambia la hoja de un solo movimiento (rename atomico).
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - Flash: memoria que conserva datos sin energia. Analogia: un cuaderno que
#   no se borra al apagar la luz. Aqui es la de la Pico (2 MB compartidos).
# - LittleFS: sistema de archivos de MicroPython, resistente a cortes. La
#   operacion os.rename es atomica: o pasa entera o no pasa.
# - Archivo / ruta: nombre y ubicacion. Ejemplo: "/data/lecturas.csv".
# - CSV: texto con valores separados por comas, una fila por linea. Analogia:
#   una planilla simple. Ejemplo: "12,1714560000,2026-05-01T08:00:00,...".
# - JSON: texto con llaves y valores. Analogia: una ficha con campos.
#   Ejemplo: {"seq": 12, "total_kwh": 3.25}.
# - JSONL (JSON Lines): un JSON por linea. Se puede leer linea a linea sin
#   cargar todo en RAM. Ejemplo: eventos.jsonl.
# - Rotacion: cuando un archivo crece demasiado se archiva el viejo y se
#   empieza otro. Analogia: cambiar de tomo el cuaderno. Aqui hay un solo
#   nivel: lecturas.csv -> lecturas.1.csv.
# - Escritura atomica: escribir en un temporal y renombrarlo al final. Un
#   corte deja el temporal o el original, nunca el archivo mezclado.
# - os.rename: renombra/mueve un archivo. En LittleFS es atomico.
# - os.stat: pide datos de un archivo. El campo [6] es el tamano en bytes.
# - os.statvfs: pide datos del sistema de archivos (espacio libre total).
# - os.mkdir: crea una carpeta nueva.
# - os.remove: borra un archivo.
# - Cola FIFO: primero en entrar, primero en salir. Analogia: la fila del banco.
# - Store-and-forward: guardar el mensaje cuando no hay red y reenviarlo al
#   reconectar. Lo llena app.publish() y lo vacia network_runner.flush_queue().
# - flush: forzar que lo escrito salga del buffer al disco.
# - OSError: excepcion de sistema operativo (archivo inexistente, flash llena,
#   sin permisos). Es el error tipico de este modulo.
# - ValueError: excepcion de contenido invalido (un JSON roto). La lanza
#   json.load/json.loads.
# - Error contador (`self.errors`): cuantas escrituras fallaron desde el
#   arranque; se publica en `stats` y sirve de diagnostico.
# - %d: formato entero. Ejemplo: "seq=12".
# - %s: formato de texto; acepta None y lo imprime como "None". Ejemplo:
#   "temp=None" cuando el DHT22 no responde.
# - %.2f: float con 2 decimales. Ejemplo: "4.87".
# - %.3f: float con 3 decimales. Ejemplo: "3.250" (kWh de la sesion).
# - KiB: 1024 bytes. 24 KiB = 24576 bytes.
#
# CONSTANTES DE config.py QUE USA (valores de fabrica)
# ----------------------------------------------------
#   DATA_DIR = "/data"              carpeta de trabajo
#   DATA_CSV = "lecturas.csv"       lecturas actuales
#   DATA_CSV_OLD = "lecturas.1.csv" tomo rotado
#   DATA_EVENTS = "eventos.jsonl"   eventos y comandos
#   DATA_QUEUE = "pendientes.jsonl" cola store-and-forward
#   DATA_STATE = "estado.json"      contadores persistentes
#   LOG_MAX_BYTES = 24576           tope del CSV y de eventos (24 KiB)
#   LOG_KEEP_LINES = 100            lineas que se conservan al recortar eventos
#   QUEUE_MAX_LINES = 200           tope de mensajes pendientes
#   CSV_HEADER = "seq,ts_ms,iso,pv_kw,load_kw,charge_kw,grid_kw,temp_c,"
#                "hum_pct,dist_cm,state,session_kwh\n"
#
# QUIEN LO USA
# ------------
#   app.py       -> LocalStore(...), load_state(), save_state(),
#                   append_reading(), log_event(), enqueue(), queue_len()
#   commands.py  -> last_readings(), last_events(), stats() para `history`
#   network_runner -> take_queue() y enqueue() en flush_queue()
#
# Cuentas utiles: a una fila cada 10 s (LOG_S), el CSV de 24 KiB rota cada
# ~50 minutos; la cola aguanta 200 mensajes, que a un evento cada 5 s son unos
# 16 minutos de red caida.

import json
import os

import config as cfg


# _exists: dice si una ruta existe en la flash, sin lanzar excepcion.
#
# Entradas: path (str) ruta absoluta. Ejemplo: "/data/estado.json".
# Salidas: True si existe, False si no (o si no se puede consultar).
# Efectos: consulta el sistema de archivos; no escribe nada.
# Errores: no lanza; convierte el OSError en False.
# Quien la usa: LocalStore.__init__ (crear /data), append_reading (rotacion),
#   take_queue (saber si hay pendientes).
# Llamada real: _exists("/data") -> True
def _exists(path):
    # os.stat lanza OSError si el archivo no existe: se usa como "pregunta y
    # responde" barata, sin listar el directorio.
    try:
        os.stat(path)
        return True
    # Si el archivo no existe (o la ruta es invalida) se responde False: el
    # llamador decide si eso es normal (primera vez) o un problema.
    except OSError:
        return False


# _size: devuelve el tamano de un archivo en bytes, o 0 si no existe.
#
# Entradas: path (str). Ejemplo: "/data/lecturas.csv".
# Salidas: int >= 0 en bytes. Ejemplo: 24580.
# Efectos: consulta el sistema de archivos.
# Errores: no lanza; un archivo ausente "pesa" 0, que es justo lo que conviene
#   para decidir si hay que rotar (0 < max_bytes).
# Quien la usa: append_reading, log_event y stats().
# Llamada real: _size("/data/lecturas.csv") -> 24580
def _size(path):
    # os.stat devuelve una tupla; la posicion 6 es st_size (tamano en bytes).
    # Se pide solo el tamano, sin abrir el archivo: mas rapido y sin riesgo.
    try:
        return os.stat(path)[6]
    # Si el archivo no existe todavia, se responde 0: el primer append creara
    # el archivo con su cabecera.
    except OSError:
        return 0


class LocalStore:
    # Acceso unico a los archivos del nodo.
    #
    # Se construye UNA vez en App.__init__:
    #   self.store = LocalStore(cfg.DATA_DIR, cfg.LOG_MAX_BYTES,
    #                           cfg.QUEUE_MAX_LINES)
    #
    # Guarda:
    #   * `base`: carpeta de datos ("/data");
    #   * `max_bytes`: tope antes de rotar CSV y eventos (24576);
    #   * `queue_max`: tope de mensajes en cola (200);
    #   * `errors`: contador de fallos de escritura desde el arranque;
    #   * las rutas completas de los cuatro archivos (f_csv, f_events,
    #     f_queue, f_state).
    #
    # Efectos del constructor: puede crear la carpeta /data si no existe.
    # Errores: si os.mkdir falla (flash llena o ruta invalida), el OSError
    #   sube y main.py lo trata como fallo fatal (rele abierto + reset).
    def __init__(self, base=cfg.DATA_DIR, max_bytes=cfg.LOG_MAX_BYTES,
                 queue_max=cfg.QUEUE_MAX_LINES):
        # Entradas:
        #   base: carpeta donde viven los archivos. Rango: ruta absoluta
        #     escribible. Ejemplo: "/data".
        #   max_bytes: tamano en bytes que dispara la rotacion. Rango tipico
        #     4..200 KiB. Ejemplo: 24576.
        #   queue_max: maximo de lineas en pendientes.jsonl. Rango 10..1000.
        #     Ejemplo: 200.
        # Salida: ninguna (constructor).
        # Efecto: guarda la configuracion y crea la carpeta si falta.
        self.base = base
        self.max_bytes = max_bytes
        self.queue_max = queue_max
        # Contador de fallos de escritura: no se guarda en flash (se pierde al
        # reiniciar) y se publica en stats() para diagnostico.
        self.errors = 0
        # Rutas completas: concat simple para no depender de os.path.join, que
        # en MicroPython ocupa mas y aqui no aporta nada.
        self.f_csv = base + "/" + cfg.DATA_CSV
        self.f_events = base + "/" + cfg.DATA_EVENTS
        self.f_queue = base + "/" + cfg.DATA_QUEUE
        self.f_state = base + "/" + cfg.DATA_STATE
        # En el primer arranque la carpeta no existe: se crea una sola vez.
        if not _exists(base):
            os.mkdir(base)

    # -- estado persistente (escritura atomica) ------------------------------
    def load_state(self):
        # Lee los contadores persistentes de estado.json.
        #
        # Entradas: ninguna (usa self.f_state).
        # Salidas: dict. Si el archivo existe y es valido, su contenido; si no,
        #   el estado de fabrica:
        #   {"seq": 0, "total_kwh": 0.0, "session_id": 0, "boots": 0,
        #    "settings": {}}.
        # Efectos: lee flash; no modifica nada.
        # Errores: no lanza. Archivo ausente (OSError) o JSON roto (ValueError)
        #   se resuelven con el estado de fabrica, y el nodo arranca de cero
        #   sin perder mas que los contadores.
        # Quien la usa: App.__init__ (`self.persist = self.store.load_state()`).
        # Llamada real: store.load_state() -> {"seq": 42, "boots": 3, ...}
        # El archivo se abre en modo lectura de texto (open sin "r" explicito).
        try:
            with open(self.f_state) as f:
                return json.load(f)
        # ValueError = el archivo existe pero su contenido no es JSON valido
        # (por ejemplo, un corte a mitad de escritura con un firmware viejo).
        # OSError = el archivo no existe (primer arranque). En ambos casos se
        # devuelve el estado inicial, que app.py completa con valores por
        # defecto (`persist.get("boots", 0)`).
        except (OSError, ValueError):
            return {"seq": 0, "total_kwh": 0.0, "session_id": 0,
                    "boots": 0, "settings": {}}

    def save_state(self, estado):
        # Guarda los contadores persistentes de forma atomica.
        #
        # Entradas: estado (dict JSON-serializable). Ejemplo:
        #   {"seq": 42, "total_kwh": 3.25, "session_id": 3, "boots": 3,
        #    "settings": {"mode": "eco"}}.
        # Salidas: True si se guardo; False si fallo.
        # Efectos: escribe /data/estado.json.tmp, hace flush al cerrar y lo
        #   renombra a /data/estado.json. Un corte de luz deja intacto el
        #   estado anterior.
        # Errores: atrapa OSError (flash llena, ruta invalida), suma 1 a
        #   self.errors y devuelve False. No lanza.
        # Quien la usa: App._save_state() cada LOG_S y tras cada comando.
        # Llamada real: store.save_state(app.persist) -> True
        # El temporal se llama igual que el destino mas ".tmp".
        tmp = self.f_state + ".tmp"
        # Se escribe primero el borrador completo...
        try:
            with open(tmp, "w") as f:
                json.dump(estado, f)
            # ...y recien entonces se reemplaza el original de un solo golpe.
            # os.rename es atomico en LittleFS: o queda el archivo viejo o el
            # nuevo, nunca uno a medias.
            os.rename(tmp, self.f_state)
            return True
        # Si falla la escritura o el rename, se cuenta el error y se avisa con
        # False. Quien llama (app.py) no hace nada especial: la nube tiene la
        # copia principal y el nodo sigue operando.
        except OSError:
            self.errors += 1
            return False

    # -- lecturas ------------------------------------------------------------
    def append_reading(self, r):
        # Agrega una fila de lectura al CSV, rotando si esta lleno.
        #
        # Entradas: r (dict) con las 12 claves del CSV:
        #   seq (int), ts_ms (int), iso (str), pv_kw (float), load_kw (float),
        #   charge_kw (float), grid_kw (float), temp_c (float o None),
        #   hum_pct (float o None), dist_cm (float o None), state (str),
        #   session_kwh (float).
        #   Ejemplo: {"seq": 12, "ts_ms": 1714560000,
        #     "iso": "2026-05-01T08:00:00", "pv_kw": 4.87, "load_kw": 3.42,
        #     "charge_kw": 1.45, "grid_kw": 0.0, "temp_c": 31.5,
        #     "hum_pct": 48.0, "dist_cm": 35.0, "state": "CHARGING",
        #     "session_kwh": 3.25}.
        # Salidas: True si se escribio; False si fallo.
        # Efectos: puede borrar lecturas.1.csv, renombrar lecturas.csv a
        #   lecturas.1.csv y agregar una linea (con cabecera si es nuevo).
        # Errores: OSError (flash llena) -> self.errors += 1 y False. Un
        #   KeyError en `r` no se atrapa: seria un error de programacion.
        # Quien la usa: App._log_local() cada LOG_S (10 s).
        # Llamada real: store.append_reading(fila) -> True
        # Todo el bloque va protegido porque cualquier paso toca la flash.
        try:
            # Antes de escribir se mira el tamano: si ya supero el tope, se
            # rota. Se comparan bytes (24576 = 24 KiB).
            if _size(self.f_csv) > self.max_bytes:
                # Ruta del tomo viejo: "/data/lecturas.1.csv".
                viejo = self.base + "/" + cfg.DATA_CSV_OLD
                # Solo existe un nivel de rotacion: si ya hay un .1.csv se
                # borra para que el "nuevo viejo" ocupe su lugar.
                if _exists(viejo):
                    os.remove(viejo)
                # El CSV actual pasa a ser el rotado; el proximo append crea
                # un lecturas.csv limpio. El rename es atomico.
                os.rename(self.f_csv, viejo)
            # Se calcula ANTES de abrir: si el archivo no existe (primer
            # arranque o recien rotado), hay que escribir la cabecera.
            nuevo = not _exists(self.f_csv)
            # Modo "a" (append): agrega al final sin borrar lo anterior.
            with open(self.f_csv, "a") as f:
                # Al cerrar el `with` se hace flush: la linea queda en flash.
                # Solo el archivo nuevo recibe la cabecera de 12 columnas.
                if nuevo:
                    f.write(cfg.CSV_HEADER)
                # Formato de la fila, columna por columna:
                #   seq=%d, ts_ms=%d, iso=%s  -> enteros y fecha ISO
                #   pv/load/charge/grid=%.2f  -> potencias en kW con 2 decimales
                #   temp/hum/dist/state=%s    -> texto; si el sensor fallo el
                #                                valor es None y sale "None"
                #   session_kwh=%.3f          -> energia de la sesion, 3 decimales
                # El \n final separa una fila de la siguiente.
                f.write("%d,%d,%s,%.2f,%.2f,%.2f,%.2f,%s,%s,%s,%s,%.3f\n" % (
                    r["seq"], r["ts_ms"], r["iso"], r["pv_kw"], r["load_kw"],
                    r["charge_kw"], r["grid_kw"], r["temp_c"], r["hum_pct"],
                    r["dist_cm"], r["state"], r["session_kwh"]))
            return True
        # Si la flash esta llena o el archivo esta bloqueado, se cuenta el
        # fallo y se devuelve False: la muestra se pierde, el nodo sigue.
        except OSError:
            self.errors += 1
            return False

    def last_readings(self, n=10):
        # Devuelve las ultimas n filas del CSV como texto.
        #
        # Entradas: n (int) cantidad de filas. Rango razonable 1..100; 10 por
        #   defecto. Ejemplo: 5.
        # Salidas: lista de str, de la mas vieja a la mas nueva. Vacia si no
        #   hay archivo. Ejemplo: ["12,1714560000,2026-05-01T08:00:00,..."].
        # Efectos: solo lectura.
        # Errores: no lanza (los OSError los absorbe _tail).
        # Quien la usa: commands.py, comando `history`, campo "readings".
        # Llamada real: store.last_readings(5) -> 5 lineas del CSV
        # Consulta historica local: ultimas `n` filas del CSV.
        # skip_header=True descarta la cabecera para no devolverla como dato.
        return self._tail(self.f_csv, n, skip_header=True)

    # -- eventos -------------------------------------------------------------
    def log_event(self, registro):
        # Agrega un evento o comando al archivo JSONL y lo recorta si crece.
        #
        # Entradas: registro (dict JSON-serializable). Ejemplo:
        #   {"type": "state", "level": "info", "data": {"to": "CHARGING"},
        #    "seq": 42, "ts_ms": 1714560000, "iso": "2026-05-01T08:00:00"}.
        # Salidas: True si se escribio; False si fallo.
        # Efectos: agrega una linea a eventos.jsonl; si supera max_bytes,
        #   conserva solo las ultimas LOG_KEEP_LINES (100) lineas.
        # Errores: OSError -> self.errors += 1 y False.
        # Quien la usa: App.emit_event() para cada evento de dominio; tambien
        #   commands.py para registrar cada comando recibido.
        # Llamada real: store.log_event(reg) -> True
        # Se protege todo: escribir y recortar tocan la flash.
        try:
            # Un JSON por linea: facil de agregar y de leer sin cargar todo.
            # json.dumps convierte el dict en texto; el \n lo separa del resto.
            with open(self.f_events, "a") as f:
                f.write(json.dumps(registro) + "\n")
            # Si el archivo paso el tope, se recorta a las ultimas 100 lineas.
            # Se hace en dos pasos: leer las que se conservan y reescribir.
            if _size(self.f_events) > self.max_bytes:
                lineas = self._tail(self.f_events, cfg.LOG_KEEP_LINES)
                # Modo "w": borra el contenido anterior y escribe solo lo que
                # se conserva. Una linea por evento, con su \n.
                with open(self.f_events, "w") as f:
                    # Se reescriben las lineas elegidas en orden cronologico.
                    for l in lineas:
                        f.write(l + "\n")
            return True
        # Flash llena o archivo inaccesible: se cuenta y se sigue. Perder un
        # evento local no detiene el control del cargador.
        except OSError:
            self.errors += 1
            return False

    def last_events(self, n=10):
        # Devuelve los ultimos n eventos ya convertidos a dict.
        #
        # Entradas: n (int), 10 por defecto. Ejemplo: 5.
        # Salidas: lista de dict, de mas viejo a mas nuevo (lista vacia si no
        #   hay archivo). Ejemplo: [{"type": "boot", ...}, ...].
        # Efectos: solo lectura.
        # Errores: puede lanzar ValueError si alguna linea no es JSON valido
        #   (archivo corrupto); el comando `history` corre dentro de una tarea
        #   y TaskRunner registra el fallo.
        # Quien la usa: commands.py, comando `history`, campo "events".
        # Llamada real: store.last_events(5) -> 5 dicts
        return [json.loads(l) for l in self._tail(self.f_events, n)]

    # -- cola store-and-forward ---------------------------------------------
    def enqueue(self, topic, payload):
        # Guarda un mensaje MQTT para reenviarlo cuando vuelva la red.
        #
        # Entradas:
        #   topic (str): topico de destino. Ejemplo: "ds8/evcharge/ev01/events".
        #   payload (str): cuerpo ya serializado (JSON en texto). Ejemplo:
        #     '{"type": "fault", "seq": 43}'.
        # Salidas: True si se guardo; False si la cola esta llena o la flash
        #   fallo.
        # Efectos: agrega una linea {"t": topico, "p": payload} a
        #   pendientes.jsonl.
        # Errores: OSError -> self.errors += 1 y False.
        # Quien la usa: App.publish() cuando no hay MQTT (o falla el envio) y
        #   network_runner.flush_queue() para devolver lo no enviado.
        # Llamada real: store.enqueue(cfg.T_EVENTS, datos) -> True
        # Se protege porque consultar el largo y escribir tocan la flash.
        try:
            # Tope de seguridad: si la cola ya tiene 200 lineas se descarta lo
            # NUEVO. Es preferible perder telemetria reciente antes que llenar
            # la flash y romper el resto del nodo.
            if self.queue_len() >= self.queue_max:
                return False
            # Una linea JSON por mensaje. "t" = topico, "p" = payload; nombres
            # cortos para gastar menos bytes en la flash.
            with open(self.f_queue, "a") as f:
                f.write(json.dumps({"t": topic, "p": payload}) + "\n")
            return True
        # Cualquier fallo de flash: se cuenta y se avisa con False.
        except OSError:
            self.errors += 1
            return False

    def queue_len(self):
        # Cuenta cuantos mensajes esperan en la cola.
        #
        # Entradas: ninguna.
        # Salidas: int >= 0 (0 si no hay archivo). Ejemplo: 3.
        # Efectos: lee la flash; no modifica nada.
        # Errores: no lanza; un archivo ausente equivale a cola vacia.
        # Quien la usa: enqueue() para aplicar el tope, app.py para publicar
        #   el campo "queue" de la telemetria y el latido.
        # Llamada real: store.queue_len() -> 3
        # Se abre en modo texto y se cuenta linea por linea.
        try:
            with open(self.f_queue) as f:
                # sum(1 for _ in f) recorre el archivo sin guardarlo entero en
                # RAM: ideal para la Pico, donde 200 lineas ya pesan.
                return sum(1 for _ in f)
        # Si el archivo no existe todavia, la cola esta vacia.
        except OSError:
            return 0

    def take_queue(self):
        # Saca todos los pendientes de la cola y los devuelve como lista.
        #
        # Entradas: ninguna.
        # Salidas: lista de dicts [{"t": topico, "p": payload}, ...] en el
        #   orden en que se guardaron; [] si no habia nada o si fallo.
        # Efectos: renombra pendientes.jsonl a pendientes.jsonl.sending, lo lee
        #   y borra el temporal. La cola queda vacia.
        # Errores: OSError (rename/lectura) o ValueError (linea con JSON roto)
        #   -> self.errors += 1 y devuelve []. Ojo: en ese caso el lote se
        #   pierde, pero la cola no queda trabada.
        # Quien la usa: network_runner.flush_queue(), al reconectar MQTT.
        # Llamada real: store.take_queue() -> [{"t": "...", "p": "..."}]
        # Si no hay archivo, no hay nada que extraer: se evita el rename.
        if not _exists(self.f_queue):
            return []
        # El rename "congela" la cola: lo que llegue mientras se envia se
        # escribe en un pendientes.jsonl nuevo, no se mezcla con este lote.
        tmp = self.f_queue + ".sending"
        # A partir de aca se trabaja sobre el temporal.
        try:
            os.rename(self.f_queue, tmp)
            with open(tmp) as f:
                # Se ignoran lineas vacias (por ejemplo, un \n final de mas).
                items = [json.loads(l) for l in f if l.strip()]
            # Leido el lote, se borra el temporal: la cola ya no lo contiene.
            os.remove(tmp)
            return items
        # JSON roto: el lote entero se descarta para no reintentar para siempre
        # el mismo mensaje invalido. Se cuenta el error y se devuelve [].
        except (OSError, ValueError):
            self.errors += 1
            return []

    # -- utilidades ----------------------------------------------------------
    def _tail(self, path, n, skip_header=False):
        # Devuelve las ultimas n lineas de un archivo de texto.
        #
        # Entradas:
        #   path (str): archivo a leer. Ejemplo: "/data/eventos.jsonl".
        #   n (int): cuantas lineas del final. Ejemplo: 10.
        #   skip_header (bool): si True, descarta la primera linea cuando
        #     empieza con "seq," (la cabecera del CSV). Ejemplo: True.
        # Salidas: lista de str sin el \n final, de mas vieja a mas nueva.
        #   Vacia si el archivo no existe. Ejemplo: ["12,1714...", "13,..."].
        # Efectos: lee el archivo entero a RAM (es chico: 24 KiB como maximo).
        # Errores: no lanza; un OSError devuelve [].
        # Quien la usa: last_readings(), last_events() y log_event().
        # Llamada real: self._tail(self.f_csv, 5, skip_header=True)
        # Se lee todo el archivo: son pocos KiB y evita calcular offsets.
        try:
            with open(path) as f:
                # rstrip("\n") quita solo el salto de linea, no los espacios
                # internos de la fila CSV.
                lineas = [l.rstrip("\n") for l in f]
        # Si el archivo no existe (primera consulta o rotacion), no hay lineas.
        except OSError:
            return []
        # La cabecera del CSV empieza con "seq,"; se descarta solo si se pidio
        # y si el archivo tiene al menos una linea.
        if skip_header and lineas and lineas[0].startswith("seq,"):
            lineas = lineas[1:]
        # [-n:] toma las ultimas n; si hay menos, devuelve todas sin error.
        return lineas[-n:]

    def stats(self):
        # Resume el uso de la flash para diagnostico.
        #
        # Entradas: ninguna.
        # Salidas: dict con:
        #   csv_bytes (int): tamano de lecturas.csv en bytes;
        #   events_bytes (int): tamano de eventos.jsonl;
        #   queue (int): mensajes pendientes;
        #   free_bytes (int): espacio libre del sistema de archivos, o -1;
        #   errors (int): fallos de escritura desde el arranque.
        #   Ejemplo: {"csv_bytes": 8120, "events_bytes": 2140, "queue": 3,
        #             "free_bytes": 1536000, "errors": 0}.
        # Efectos: consulta statvfs y los tamanos; solo lectura.
        # Errores: no lanza; si statvfs no existe (CPython en Windows) o falla,
        #   free_bytes = -1.
        # Quien la usa: commands.py, comando `history`, campo "storage".
        # Llamada real: store.stats() -> {"queue": 3, "errors": 0, ...}
        # statvfs("/") resume el sistema de archivos que contiene la raiz.
        try:
            st = os.statvfs("/")
            # st[0] = tamano de bloque (f_bsize) y st[3] = bloques libres
            # disponibles (f_bavail). Multiplicar da bytes libres.
            libre = st[0] * st[3]
        # Si la plataforma no tiene statvfs (CPython en Windows) o la llamada
        # falla, se informa -1: "no se pudo medir", distinto de "0 libre".
        except (OSError, AttributeError):
            libre = -1
        # Se arma el resumen con los datos ya calculados.
        return {"csv_bytes": _size(self.f_csv), "events_bytes": _size(self.f_events),
                "queue": self.queue_len(), "free_bytes": libre, "errors": self.errors}
