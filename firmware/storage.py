# Almacenamiento local resiliente en la flash de la Pico W.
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

import json
import os

import config as cfg


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _size(path):
    try:
        return os.stat(path)[6]
    except OSError:
        return 0


class LocalStore:
    def __init__(self, base=cfg.DATA_DIR, max_bytes=cfg.LOG_MAX_BYTES,
                 queue_max=cfg.QUEUE_MAX_LINES):
        self.base = base
        self.max_bytes = max_bytes
        self.queue_max = queue_max
        self.errors = 0
        self.f_csv = base + "/" + cfg.DATA_CSV
        self.f_events = base + "/" + cfg.DATA_EVENTS
        self.f_queue = base + "/" + cfg.DATA_QUEUE
        self.f_state = base + "/" + cfg.DATA_STATE
        if not _exists(base):
            os.mkdir(base)

    # -- estado persistente (escritura atomica) ------------------------------
    def load_state(self):
        try:
            with open(self.f_state) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {"seq": 0, "total_kwh": 0.0, "session_id": 0, "boots": 0}

    def save_state(self, estado):
        tmp = self.f_state + ".tmp"
        try:
            with open(tmp, "w") as f:
                json.dump(estado, f)
            os.rename(tmp, self.f_state)
            return True
        except OSError:
            self.errors += 1
            return False

    # -- lecturas ------------------------------------------------------------
    def append_reading(self, r):
        try:
            if _size(self.f_csv) > self.max_bytes:
                viejo = self.base + "/" + cfg.DATA_CSV_OLD
                if _exists(viejo):
                    os.remove(viejo)
                os.rename(self.f_csv, viejo)
            nuevo = not _exists(self.f_csv)
            with open(self.f_csv, "a") as f:
                if nuevo:
                    f.write(cfg.CSV_HEADER)
                f.write("%d,%d,%s,%.2f,%.2f,%.2f,%.2f,%s,%s,%s,%s,%.3f\n" % (
                    r["seq"], r["ts_ms"], r["iso"], r["pv_kw"], r["load_kw"],
                    r["charge_kw"], r["grid_kw"], r["temp_c"], r["hum_pct"],
                    r["dist_cm"], r["state"], r["session_kwh"]))
            return True
        except OSError:
            self.errors += 1
            return False

    def last_readings(self, n=10):
        # Consulta historica local: ultimas `n` filas del CSV.
        return self._tail(self.f_csv, n, skip_header=True)

    # -- eventos -------------------------------------------------------------
    def log_event(self, registro):
        try:
            with open(self.f_events, "a") as f:
                f.write(json.dumps(registro) + "\n")
            if _size(self.f_events) > self.max_bytes:
                lineas = self._tail(self.f_events, cfg.LOG_KEEP_LINES)
                with open(self.f_events, "w") as f:
                    for l in lineas:
                        f.write(l + "\n")
            return True
        except OSError:
            self.errors += 1
            return False

    def last_events(self, n=10):
        return [json.loads(l) for l in self._tail(self.f_events, n)]

    # -- cola store-and-forward ---------------------------------------------
    def enqueue(self, topic, payload):
        try:
            if self.queue_len() >= self.queue_max:
                return False
            with open(self.f_queue, "a") as f:
                f.write(json.dumps({"t": topic, "p": payload}) + "\n")
            return True
        except OSError:
            self.errors += 1
            return False

    def queue_len(self):
        try:
            with open(self.f_queue) as f:
                return sum(1 for _ in f)
        except OSError:
            return 0

    def take_queue(self):
        # Extrae todos los pendientes (renombrando primero: atomico).
        if not _exists(self.f_queue):
            return []
        tmp = self.f_queue + ".sending"
        try:
            os.rename(self.f_queue, tmp)
            with open(tmp) as f:
                items = [json.loads(l) for l in f if l.strip()]
            os.remove(tmp)
            return items
        except (OSError, ValueError):
            self.errors += 1
            return []

    # -- utilidades ----------------------------------------------------------
    def _tail(self, path, n, skip_header=False):
        try:
            with open(path) as f:
                lineas = [l.rstrip("\n") for l in f]
        except OSError:
            return []
        if skip_header and lineas and lineas[0].startswith("seq,"):
            lineas = lineas[1:]
        return lineas[-n:]

    def stats(self):
        try:
            st = os.statvfs("/")
            libre = st[0] * st[3]
        except (OSError, AttributeError):
            libre = -1
        return {"csv_bytes": _size(self.f_csv), "events_bytes": _size(self.f_events),
                "queue": self.queue_len(), "free_bytes": libre, "errors": self.errors}
