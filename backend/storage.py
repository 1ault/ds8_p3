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

# Columnas que se agregaron a sesiones_carga con el RFID. Si la base es vieja y
# no las tiene, migrar() las crea con ALTER TABLE (nunca borra nada).
COLUMNAS_SESION_RFID = (
    ("uid", "TEXT"),
    ("idtag", "TEXT"),
    ("saldo_restante_usd", "REAL"),
)

# Columna que agrego OCPP 1.6J: el transactionId que asigna la CSMS.
COLUMNAS_SESION_OCPP = (
    ("ocpp_transaction_id", "INTEGER"),
)

# Columna de la billetera de la Pico: el id del cobro que hizo el nodo.
COLUMNAS_SESION_BILLETERA = (
    ("pago_id", "TEXT"),
)

# Cuantos ids de pago confirmados se le devuelven a la Pico en cada lista.
COBRADOS_EN_LISTA = 30


def normalizar_uid(uid) -> str | None:
    # Misma regla que firmware/rfid.py (el backend no puede importar el
    # firmware): "01:02:03:04" en mayusculas, 4 o 7 bytes. Acepta texto con
    # ":", "-", espacios o sin separadores, o una lista de enteros.
    # Devuelve None si no es un UID valido.
    if uid is None:
        return None
    if isinstance(uid, str):
        limpio = uid.strip().upper()
        for sep in (":", "-", " "):
            limpio = limpio.replace(sep, "")
        if len(limpio) not in (8, 14):
            return None
        try:
            datos = [int(limpio[i:i + 2], 16) for i in range(0, len(limpio), 2)]
        except ValueError:
            return None
    else:
        try:
            datos = list(uid)
        except TypeError:
            return None
    if len(datos) not in (4, 7):
        return None
    if any(not isinstance(b, int) or not 0 <= b <= 255 for b in datos):
        return None
    return ":".join("%02X" % b for b in datos)


class Storage:
    def __init__(self, ruta: Path | str):
        self.ruta = Path(ruta)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.ruta), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA.read_text(encoding="utf-8"))
        self.migrar()

    def migrar(self) -> list[str]:
        # Agrega a sesiones_carga las columnas del RFID y de OCPP que falten. PRAGMA
        # table_info devuelve una fila por columna existente; solo se hace
        # ALTER TABLE ... ADD COLUMN para las que no estan. Es idempotente:
        # correrlo dos veces no cambia nada. Devuelve las columnas agregadas.
        existentes = {f["name"] for f in self.db.execute("PRAGMA table_info(sesiones_carga)")}
        agregadas = []
        for nombre, tipo in COLUMNAS_SESION_RFID + COLUMNAS_SESION_OCPP + COLUMNAS_SESION_BILLETERA:
            if nombre not in existentes:
                # nombre y tipo salen de la tupla fija de arriba, no del usuario.
                self.db.execute("ALTER TABLE sesiones_carga ADD COLUMN %s %s" % (nombre, tipo))
                agregadas.append(nombre)
        self.db.commit()
        return agregadas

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
            uid = normalizar_uid(d.get("uid"))
            costo = d.get("cost", 0) or 0
            pago = d.get("pago") or None
            # Un pago que ya se registro (el mismo session_end por otro camino)
            # no se vuelve a cobrar.
            if pago and self.db.execute("SELECT 1 FROM sesiones_carga WHERE pago_id = ?",
                                        (pago,)).fetchone():
                self.db.commit()
                return nuevo
            ses = self.db.execute(
                """INSERT OR IGNORE INTO sesiones_carga (dispositivo, sesion, ts_fin, energia_kwh,
                   duracion_s, costo_usd, motivo, uid, idtag, pago_id)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (e.get("device"), d.get("session"), e.get("ts") or time.time(), d.get("kwh", 0),
                 d.get("duration_s", 0), costo, d.get("motivo"), uid, d.get("idtag"), pago))
            # Se cobra solo si la fila de la sesion es nueva: un session_end
            # reenviado desde la cola offline del nodo ya choco con el UNIQUE
            # de eventos (y de sesiones_carga), asi que el saldo se descuenta
            # una sola vez. Todo va en la misma transaccion que el evento.
            if uid and ses.rowcount == 1:
                saldo = self._descontar(uid, costo)
                self.db.execute("UPDATE sesiones_carga SET saldo_restante_usd = ? WHERE id = ?",
                                (saldo, ses.lastrowid))
        self.db.commit()
        return nuevo

    # ------------------------------------------------------------ manillas
    # El "pago" es un saldo prepago SIMULADO: no hay pasarela ni dinero real.

    def _descontar(self, uid: str, costo: float) -> float | None:
        # Resta `costo` del saldo sin bajar de 0 y devuelve el saldo restante.
        # No hace commit: la usa guardar_evento dentro de su transaccion.
        # Un UID desconocido devuelve None y no cobra nada.
        fila = self.db.execute("SELECT saldo_usd FROM idtags WHERE uid = ?", (uid,)).fetchone()
        if fila is None:
            return None
        saldo = round(max(0.0, fila["saldo_usd"] - max(0.0, float(costo))), 4)
        self.db.execute("UPDATE idtags SET saldo_usd = ? WHERE uid = ?", (saldo, uid))
        return saldo

    def autorizar_uid(self, uid) -> tuple[bool, str | None, float | None]:
        # Decide si una manilla puede cargar. Devuelve (ok, nombre, saldo):
        #   desconocida              -> (False, None, None)
        #   bloqueada (activo = 0)   -> (False, nombre, saldo)
        #   sin saldo (saldo <= 0)   -> (False, nombre, saldo)
        #   activa y con saldo       -> (True, nombre, saldo)
        uid = normalizar_uid(uid)
        if uid is None:
            return False, None, None
        fila = self.db.execute("SELECT nombre, saldo_usd, activo FROM idtags WHERE uid = ?",
                               (uid,)).fetchone()
        if fila is None:
            return False, None, None
        ok = bool(fila["activo"]) and fila["saldo_usd"] > 0
        return ok, fila["nombre"], fila["saldo_usd"]

    def recargar_saldo(self, uid, monto: float) -> float | None:
        # Suma `monto` (mayor que 0 y hasta 1000) al saldo. Devuelve el saldo
        # nuevo, o None si la manilla no existe. No desbloquea: bloquear es
        # una decision aparte (fijar_activo).
        monto = float(monto)
        if not 0 < monto <= 1000:
            raise ValueError("monto fuera de rango (0..1000]")
        uid = normalizar_uid(uid)
        if uid is None:
            return None
        cur = self.db.execute("UPDATE idtags SET saldo_usd = ROUND(saldo_usd + ?, 4) WHERE uid = ?",
                              (monto, uid))
        self.db.commit()
        if cur.rowcount != 1:
            return None
        return self.db.execute("SELECT saldo_usd FROM idtags WHERE uid = ?",
                               (uid,)).fetchone()["saldo_usd"]

    def cobrar_sesion(self, uid, kwh: float, costo: float) -> float | None:
        # Cobro en su propia transaccion (`with self.db` hace COMMIT al final
        # o ROLLBACK si algo falla). El flujo normal no la llama: guardar_evento
        # ya cobra al llegar session_end. `kwh` se acepta para dejar claro que
        # el costo sale de la energia (costo = kwh x tarifa del nodo).
        uid = normalizar_uid(uid)
        if uid is None:
            return None
        with self.db:
            return self._descontar(uid, costo)

    def fijar_activo(self, uid, activo: bool) -> bool:
        # Bloquea (activo=False) o desbloquea una manilla. True si existia.
        uid = normalizar_uid(uid)
        if uid is None:
            return False
        cur = self.db.execute("UPDATE idtags SET activo = ? WHERE uid = ?", (int(bool(activo)), uid))
        self.db.commit()
        return cur.rowcount == 1

    def lista_manillas(self, dev: str) -> dict:
        # Lo que se le manda a la Pico para que cobre sola (ver
        # firmware/billetera.py): todas las manillas con su saldo y si estan
        # activas, y los ultimos ids de pago de ese nodo que ya se cobraron.
        manillas = [[f["uid"], f["nombre"], round(f["saldo_usd"], 4), int(f["activo"])]
                    for f in self.db.execute(
                        "SELECT uid, nombre, saldo_usd, activo FROM idtags ORDER BY uid")]
        cobrados = [f["pago_id"] for f in self.db.execute(
            "SELECT pago_id FROM sesiones_carga WHERE dispositivo = ? AND pago_id IS NOT NULL "
            "ORDER BY id DESC LIMIT ?", (dev, COBRADOS_EN_LISTA))]
        return {"manillas": manillas, "cobrados": cobrados}

    def idtags(self) -> list[dict]:
        # Manillas con su ultima sesion cobrada (si la hay), para el panel y
        # la CLI. Solo UID, nombre, saldo y estado: nada sensible.
        return self._filas(
            """SELECT i.uid, i.nombre, ROUND(i.saldo_usd, 3) AS saldo_usd, i.activo,
                      s.sesion AS ultima_sesion, s.ts_fin AS ultima_ts,
                      s.energia_kwh AS ultima_kwh, s.costo_usd AS ultimo_costo
               FROM idtags i
               LEFT JOIN sesiones_carga s ON s.id = (
                   SELECT id FROM sesiones_carga WHERE uid = i.uid ORDER BY ts_fin DESC LIMIT 1)
               ORDER BY i.nombre""")

    def registrar_evento_backend(self, dev, tipo, datos, nivel="info") -> None:
        # Evento que genera el backend (no el nodo), por ejemplo una manilla
        # rechazada por saldo. Va sin seq ni ts_nodo, asi no choca con los del
        # nodo en el UNIQUE de eventos.
        self.db.execute(
            """INSERT INTO eventos (dispositivo, seq, ts_nodo, ts_iso, ts_recepcion, tipo, nivel,
               datos) VALUES (?,?,?,?,?,?,?,?)""",
            (dev, None, None, None, time.time(), tipo, nivel, json.dumps(datos or {})))
        self.db.commit()

    # ------------------------------------------------------------ OCPP 1.6J
    def registrar_ocpp(self, dev, direccion, tipo, mensaje_id, accion, payload) -> None:
        # Guarda un mensaje OCPP en la bitacora (ver ocpp_mensajes en schema.sql).
        self.db.execute(
            """INSERT INTO ocpp_mensajes (ts, dispositivo, direccion, tipo, mensaje_id, accion,
               payload) VALUES (?,?,?,?,?,?,?)""",
            (time.time(), dev, direccion, tipo, mensaje_id, accion, json.dumps(payload)))
        self.db.commit()

    def fijar_transaccion(self, dev, sesion, tx_id) -> bool:
        # Anota el transactionId de la CSMS en la sesion del nodo. Se usa la
        # ultima fila de esa sesion que todavia no tenga uno, porque el numero
        # de sesion del nodo se reinicia si se borra su memoria.
        cur = self.db.execute(
            """UPDATE sesiones_carga SET ocpp_transaction_id = ? WHERE id = (
                   SELECT id FROM sesiones_carga WHERE dispositivo = ? AND sesion = ?
                   AND ocpp_transaction_id IS NULL ORDER BY ts_fin DESC LIMIT 1)""",
            (tx_id, dev, sesion))
        self.db.commit()
        return cur.rowcount == 1

    def ultimo_tx_id(self) -> int:
        # Mayor transactionId ya guardado; la CSMS de demo sigue desde ahi para
        # no repetir numeros despues de reiniciar el backend.
        fila = self.db.execute("SELECT MAX(ocpp_transaction_id) AS m FROM sesiones_carga").fetchone()
        return int(fila["m"] or 0)

    def ocpp_mensajes(self, n=30):
        return self._filas("SELECT * FROM ocpp_mensajes ORDER BY id DESC LIMIT ?", (n,))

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

    def pagos(self, uid=None, n=50):
        # Historial de pagos con manilla: una fila por sesion cobrada, lo mas
        # nuevo arriba. Con `uid` solo los de esa manilla. Un UID que no es
        # valido no devuelve nada (en vez de devolver todos).
        if uid:
            uid = normalizar_uid(uid)
            if uid is None:
                return []
        return self._filas(
            """SELECT s.ts_fin, s.sesion, s.uid, COALESCE(s.idtag, i.nombre) AS idtag,
                      s.energia_kwh, s.duracion_s, s.costo_usd, s.saldo_restante_usd,
                      s.motivo, s.pago_id, s.ocpp_transaction_id
               FROM sesiones_carga s LEFT JOIN idtags i ON i.uid = s.uid
               WHERE s.uid IS NOT NULL AND (? IS NULL OR s.uid = ?)
               ORDER BY s.ts_fin DESC LIMIT ?""", (uid, uid, n))

    def resumen_pagos(self):
        # Totales por manilla: cuantas cargas pago, cuanta energia y cuanto
        # dinero en total. Las manillas que nunca pagaron salen con ceros.
        return self._filas(
            """SELECT i.uid, i.nombre, COUNT(s.id) AS cargas,
                      ROUND(COALESCE(SUM(s.energia_kwh), 0), 3) AS energia_kwh,
                      ROUND(COALESCE(SUM(s.costo_usd), 0), 3) AS total_usd,
                      MAX(s.ts_fin) AS ultima_ts
               FROM idtags i LEFT JOIN sesiones_carga s ON s.uid = i.uid
               GROUP BY i.uid ORDER BY i.nombre""")

    def ultima_transaccion(self):
        # Ultima sesion pagada con manilla (la que muestra el panel).
        f = self._filas("SELECT sesion, ts_fin, energia_kwh, costo_usd, uid, idtag, "
                        "saldo_restante_usd, motivo, ocpp_transaction_id FROM sesiones_carga "
                        "WHERE uid IS NOT NULL "
                        "ORDER BY ts_fin DESC LIMIT 1")
        return f[0] if f else None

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
