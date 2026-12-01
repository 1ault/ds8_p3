# Acceso a la base SQLite: guarda telemetria, eventos, comandos y sesiones.
#
# Todas las consultas son parametrizadas. Las inserciones de lecturas y
# eventos son idempotentes (UNIQUE + INSERT OR IGNORE): si el nodo reenvia
# mensajes guardados offline, no se duplican.

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SCHEMA = RAIZ / "sql" / "schema.sql"


class Storage:
    def __init__(self, ruta: Path | str):
        self.ruta = Path(ruta)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.ruta), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA.read_text(encoding="utf-8"))

    def cerrar(self):
        self.db.close()

    # ------------------------------------------------------------ escritura
    def guardar_lectura(self, t: dict) -> bool:
        self.tocar_dispositivo(t.get("device"), firmware=t.get("fw"), online=True)
        cur = self.db.execute(
            """INSERT OR IGNORE INTO lecturas (dispositivo, seq, ts_nodo, ts_iso, ts_recepcion,
               sincronizado, pv_kw, carga_kw, ev_kw, red_kw, temp_c, hum_pct, dist_cm, vehiculo,
               estado, sesion, sesion_kwh, total_kwh, modo, limite_kw, sobrecarga, rele, bloqueado)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (t.get("device"), t.get("seq"), t.get("ts"), t.get("iso"), time.time(),
             int(bool(t.get("synced"))), t.get("pv_kw"), t.get("load_kw"), t.get("charge_kw"),
             t.get("grid_kw"), t.get("temp_c"), t.get("hum_pct"), t.get("dist_cm"),
             int(bool(t.get("vehicle"))), t.get("state"), t.get("session"), t.get("session_kwh"),
             t.get("total_kwh"), t.get("mode"), t.get("grid_limit_kw"), int(bool(t.get("overload"))),
             int(bool(t.get("relay"))), int(bool(t.get("locked")))))
        self.db.commit()
        return cur.rowcount == 1

    def guardar_evento(self, e: dict) -> bool:
        cur = self.db.execute(
            """INSERT OR IGNORE INTO eventos (dispositivo, seq, ts_nodo, ts_iso, ts_recepcion,
               tipo, nivel, datos) VALUES (?,?,?,?,?,?,?,?)""",
            (e.get("device"), e.get("seq"), e.get("ts"), e.get("iso"), time.time(),
             e.get("type"), e.get("level", "info"), json.dumps(e.get("data") or {})))
        nuevo = cur.rowcount == 1
        if nuevo and e.get("type") == "session_end":
            d = e.get("data") or {}
            self.db.execute(
                """INSERT OR IGNORE INTO sesiones_carga (dispositivo, sesion, ts_fin, energia_kwh,
                   duracion_s, costo_usd, motivo) VALUES (?,?,?,?,?,?,?)""",
                (e.get("device"), d.get("session"), e.get("ts") or time.time(), d.get("kwh", 0),
                 d.get("duration_s", 0), d.get("cost", 0), d.get("motivo")))
        self.db.commit()
        return nuevo

    def tocar_dispositivo(self, dev, firmware=None, ip=None, online=None, arranques=None):
        if not dev:
            return
        self.db.execute("INSERT OR IGNORE INTO dispositivos (id) VALUES (?)", (dev,))
        self.db.execute(
            """UPDATE dispositivos SET ultimo_visto = ?, firmware = COALESCE(?, firmware),
               ip = COALESCE(?, ip), online = COALESCE(?, online),
               arranques = COALESCE(?, arranques) WHERE id = ?""",
            (time.time(), firmware, ip, None if online is None else int(online), arranques, dev))
        self.db.commit()

    def registrar_comando(self, cid, dev, cmd, args, origen):
        self.db.execute(
            """INSERT INTO comandos (id, dispositivo, comando, argumentos, origen, ts_envio)
               VALUES (?,?,?,?,?,?)""", (cid, dev, cmd, json.dumps(args or {}), origen, time.time()))
        self.db.commit()

    def cerrar_comando(self, cid, estado, resultado=None):
        fila = self.db.execute("SELECT ts_envio FROM comandos WHERE id = ?", (cid,)).fetchone()
        if not fila:
            return None
        ahora = time.time()
        lat = int((ahora - fila["ts_envio"]) * 1000)
        self.db.execute(
            """UPDATE comandos SET estado = ?, ts_ack = ?, resultado = ?, latencia_ms = ?
               WHERE id = ? AND estado = 'ENVIADO'""",
            (estado, ahora, json.dumps(resultado) if resultado is not None else None, lat, cid))
        self.db.commit()
        return lat

    # ------------------------------------------------------------- consultas
    def _filas(self, sql, params=()):
        return [dict(r) for r in self.db.execute(sql, params).fetchall()]

    def ultima_lectura(self, dev=None):
        f = self._filas("SELECT * FROM lecturas WHERE dispositivo = COALESCE(?, dispositivo) "
                        "ORDER BY ts_nodo DESC LIMIT 1", (dev,))
        return f[0] if f else None

    def historico(self, horas=1.0, limite=2000):
        return self._filas(
            "SELECT ts_nodo, ts_iso, pv_kw, carga_kw, ev_kw, red_kw, temp_c, hum_pct, estado "
            "FROM lecturas WHERE ts_nodo >= ? ORDER BY ts_nodo LIMIT ?",
            (time.time() - horas * 3600, limite))

    def ultimas_lecturas(self, n=20):
        return self._filas("SELECT ts_iso, estado, pv_kw, carga_kw, ev_kw, red_kw, temp_c, dist_cm "
                           "FROM lecturas ORDER BY ts_nodo DESC LIMIT ?", (n,))

    def eventos(self, n=30, nivel=None):
        if nivel:
            return self._filas("SELECT * FROM eventos WHERE nivel = ? ORDER BY ts_recepcion DESC "
                               "LIMIT ?", (nivel, n))
        return self._filas("SELECT * FROM eventos ORDER BY ts_recepcion DESC LIMIT ?", (n,))

    def comandos(self, n=20):
        return self._filas("SELECT * FROM comandos ORDER BY ts_envio DESC LIMIT ?", (n,))

    def sesiones(self, n=20):
        return self._filas("SELECT * FROM sesiones_carga ORDER BY ts_fin DESC LIMIT ?", (n,))

    def estadisticas(self, horas=24):
        desde = time.time() - horas * 3600
        r = self._filas(
            """SELECT COUNT(*) AS muestras, ROUND(AVG(pv_kw),2) AS pv_prom,
                      ROUND(MAX(pv_kw),2) AS pv_max, ROUND(AVG(carga_kw),2) AS carga_prom,
                      ROUND(AVG(ev_kw),2) AS ev_prom, ROUND(MAX(red_kw),2) AS red_pico,
                      ROUND(MIN(temp_c),1) AS temp_min, ROUND(MAX(temp_c),1) AS temp_max
               FROM lecturas WHERE ts_nodo >= ?""", (desde,))[0]
        r["por_estado"] = self._filas(
            "SELECT estado, COUNT(*) AS muestras FROM lecturas WHERE ts_nodo >= ? "
            "GROUP BY estado ORDER BY muestras DESC", (desde,))
        r["eventos"] = self._filas(
            "SELECT tipo, nivel, COUNT(*) AS veces FROM eventos WHERE ts_recepcion >= ? "
            "GROUP BY tipo, nivel ORDER BY veces DESC", (desde,))
        r["comandos"] = self._filas(
            "SELECT origen, estado, COUNT(*) AS n, ROUND(AVG(latencia_ms)) AS latencia_ms "
            "FROM comandos WHERE ts_envio >= ? GROUP BY origen, estado", (desde,))
        r["energia_sesiones_kwh"] = self._filas(
            "SELECT ROUND(COALESCE(SUM(energia_kwh),0),3) AS kwh, "
            "ROUND(COALESCE(SUM(costo_usd),0),2) AS usd, COUNT(*) AS sesiones "
            "FROM sesiones_carga WHERE ts_fin >= ?", (desde,))[0]
        return r

    def dispositivos(self):
        return self._filas("SELECT * FROM dispositivos")
