-- =============================================================================
--  EV SmartCharge - esquema de la base de datos (SQLite 3)
--
--  Tablas:
--    dispositivos   nodos registrados (Pico W) y su ultimo estado de conexion
--    lecturas       telemetria con marca de tiempo del nodo y de recepcion
--    eventos        cambios de estado, fallas, E-STOP, sobrecarga de red...
--    comandos       auditoria de comandos enviados (panel, CLI, ThingSpeak)
--    sesiones_carga resumen de cada sesion de carga (energia, costo, motivo)
--
--  Las marcas de tiempo se guardan como REAL (segundos UNIX UTC con ms)
--  y como texto ISO-8601 para lectura humana.
-- =============================================================================

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS dispositivos (
    id            TEXT PRIMARY KEY,
    firmware      TEXT,
    ip            TEXT,
    online        INTEGER NOT NULL DEFAULT 0,
    ultimo_visto  REAL,
    arranques     INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS lecturas (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    dispositivo   TEXT NOT NULL REFERENCES dispositivos(id),
    seq           INTEGER NOT NULL,
    ts_nodo       REAL NOT NULL,          -- marca atomica tomada en la Pico W
    ts_iso        TEXT NOT NULL,
    ts_recepcion  REAL NOT NULL,          -- cuando llego al backend
    sincronizado  INTEGER NOT NULL,       -- 1 si el reloj del nodo estaba en hora
    pv_kw         REAL,                   -- generacion solar
    carga_kw      REAL,                   -- demanda del edificio
    ev_kw         REAL,                   -- potencia entregada al vehiculo
    red_kw        REAL,                   -- importacion (+) / exportacion (-)
    temp_c        REAL,
    hum_pct       REAL,
    dist_cm       REAL,
    vehiculo      INTEGER,
    estado        TEXT,
    sesion        INTEGER,
    sesion_kwh    REAL,
    total_kwh     REAL,
    modo          TEXT,
    limite_kw     REAL,
    sobrecarga    INTEGER,
    rele          INTEGER,
    bloqueado     INTEGER,
    UNIQUE (dispositivo, seq, ts_nodo)    -- idempotente ante reenvios offline
);
CREATE INDEX IF NOT EXISTS ix_lecturas_ts ON lecturas (dispositivo, ts_nodo);
CREATE INDEX IF NOT EXISTS ix_lecturas_estado ON lecturas (estado);

CREATE TABLE IF NOT EXISTS eventos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    dispositivo   TEXT NOT NULL,
    seq           INTEGER,
    ts_nodo       REAL,
    ts_iso        TEXT,
    ts_recepcion  REAL NOT NULL,
    tipo          TEXT NOT NULL,
    nivel         TEXT NOT NULL DEFAULT 'info',   -- info | warning | critical
    datos         TEXT,                           -- JSON
    UNIQUE (dispositivo, seq, tipo, ts_nodo)
);
CREATE INDEX IF NOT EXISTS ix_eventos_ts ON eventos (ts_recepcion);
CREATE INDEX IF NOT EXISTS ix_eventos_tipo ON eventos (tipo);

CREATE TABLE IF NOT EXISTS comandos (
    id            TEXT PRIMARY KEY,               -- uuid corto
    dispositivo   TEXT NOT NULL,
    comando       TEXT NOT NULL,
    argumentos    TEXT,                           -- JSON
    origen        TEXT NOT NULL,                  -- panel | cli | thingspeak
    ts_envio      REAL NOT NULL,
    ts_ack        REAL,
    estado        TEXT NOT NULL DEFAULT 'ENVIADO', -- ENVIADO | OK | RECHAZADO | TIMEOUT
    resultado     TEXT,                           -- JSON devuelto por el nodo
    latencia_ms   INTEGER
);
CREATE INDEX IF NOT EXISTS ix_comandos_ts ON comandos (ts_envio);

CREATE TABLE IF NOT EXISTS sesiones_carga (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    dispositivo   TEXT NOT NULL,
    sesion        INTEGER NOT NULL,
    ts_fin        REAL NOT NULL,
    energia_kwh   REAL NOT NULL,
    duracion_s    INTEGER NOT NULL,
    costo_usd     REAL NOT NULL,
    motivo        TEXT,
    UNIQUE (dispositivo, sesion, ts_fin)
);

-- Vista de apoyo: ultima lectura de cada dispositivo
CREATE VIEW IF NOT EXISTS v_ultima_lectura AS
SELECT l.* FROM lecturas l
JOIN (SELECT dispositivo, MAX(ts_nodo) AS ts FROM lecturas GROUP BY dispositivo) u
  ON u.dispositivo = l.dispositivo AND u.ts = l.ts_nodo;

-- Vista: energia por hora (para graficas e informes)
CREATE VIEW IF NOT EXISTS v_energia_horaria AS
SELECT dispositivo,
       strftime('%Y-%m-%d %H:00', ts_nodo, 'unixepoch') AS hora,
       ROUND(AVG(pv_kw), 3)  AS pv_kw_prom,
       ROUND(AVG(carga_kw), 3) AS carga_kw_prom,
       ROUND(AVG(ev_kw), 3)  AS ev_kw_prom,
       ROUND(MAX(red_kw), 3) AS red_kw_pico,
       COUNT(*)              AS muestras
FROM lecturas GROUP BY dispositivo, hora;
