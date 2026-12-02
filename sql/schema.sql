-- =============================================================================
--  EV SmartCharge - esquema de la base de datos (SQLite 3)
--
--  Tablas:
--    dispositivos   nodos registrados (Pico W) y su ultimo estado de conexion
--    lecturas       telemetria con marca de tiempo del nodo y de recepcion
--    eventos        cambios de estado, fallas, E-STOP, sobrecarga de red...
--    comandos       auditoria de comandos enviados (panel, CLI, ThingSpeak)
--    sesiones_carga resumen de cada sesion de carga (energia, costo, motivo,
--                   manilla que la pago y saldo que le quedo)
--    idtags         manillas RFID con saldo prepago SIMULADO (no hay pago real)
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
    uid           TEXT,                   -- UID de la manilla ("01:02:03:04"); NULL si
                                          -- la sesion la abrio el boton o un comando
    idtag         TEXT,                   -- nombre de la manilla que informo el nodo
    saldo_restante_usd REAL,              -- saldo de la manilla despues de cobrar
    ocpp_transaction_id INTEGER,          -- transactionId que dio la CSMS (OCPP 1.6J);
                                          -- NULL si OCPP estaba apagado o sin conexion
    pago_id       TEXT,                   -- id del cobro que hizo la billetera de la Pico
                                          -- ("a1b2c3d4"); sirve para no cobrar dos veces
                                          -- y para confirmarle el cobro a la Pico
    UNIQUE (dispositivo, sesion, ts_fin)
);
-- Bases creadas antes del RFID no tienen uid/idtag/saldo_restante_usd: el
-- backend (backend/storage.py, migrar()) las agrega con ALTER TABLE al arrancar
-- si faltan. SQLite no tiene "ADD COLUMN IF NOT EXISTS", por eso se hace en Python.

-- Manillas RFID y su saldo prepago SIMULADO.
--   uid        UID normalizado en mayusculas con ":" ("01:02:03:04"; 7 bytes
--              para etiquetas NFC: "04:11:22:33:44:55:66")
--   nombre     nombre visible en el panel ("Manilla azul")
--   saldo_usd  saldo en dolares; se descuenta al terminar cada sesion y nunca
--              baja de 0. Con saldo 0 la siguiente sesion se rechaza.
--   activo     1 = puede cargar; 0 = bloqueada (comando `rfid bloquear`)
--   creado_en  segundos UNIX en que se dio de alta
-- No se guarda ningun dato de tarjeta bancaria ni personal: solo el UID del
-- chip y un nombre de fantasia.
CREATE TABLE IF NOT EXISTS idtags (
    uid           TEXT PRIMARY KEY,
    nombre        TEXT NOT NULL,
    saldo_usd     REAL NOT NULL DEFAULT 0,
    activo        INTEGER NOT NULL DEFAULT 1,
    creado_en     REAL NOT NULL
);

-- Manillas de demostracion: son las tarjetas que trae el MFRC522 de Wokwi.
-- INSERT OR IGNORE: si la manilla ya existe NO se toca (no se pisa un saldo
-- recargado ni se desbloquea una manilla). Nunca se borran datos.
INSERT OR IGNORE INTO idtags (uid, nombre, saldo_usd, activo, creado_en) VALUES
    ('01:02:03:04', 'Manilla azul',     10.00, 1, CAST(strftime('%s','now') AS REAL)),
    ('11:22:33:44', 'Manilla verde',     5.00, 1, CAST(strftime('%s','now') AS REAL)),
    ('55:66:77:88', 'Manilla amarilla',  1.00, 1, CAST(strftime('%s','now') AS REAL)),
    ('AA:BB:CC:DD', 'Manilla roja',      0.00, 0, CAST(strftime('%s','now') AS REAL));

-- Bitacora de OCPP 1.6J: cada mensaje que el gateway manda o recibe de la CSMS.
--   direccion  'tx' = el cargador lo mando, 'rx' = llego de la CSMS
--   tipo       2 = CALL (pedido), 3 = CALLRESULT (respuesta), 4 = CALLERROR
--   mensaje_id el id unico del mensaje OCPP; une cada pedido con su respuesta
--   accion     BootNotification, StartTransaction, ... (en 3 y 4, la del pedido)
--   payload    el JSON tal cual
CREATE TABLE IF NOT EXISTS ocpp_mensajes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            REAL NOT NULL,
    dispositivo   TEXT NOT NULL,
    direccion     TEXT NOT NULL,
    tipo          INTEGER NOT NULL,
    mensaje_id    TEXT NOT NULL,
    accion        TEXT,
    payload       TEXT
);
CREATE INDEX IF NOT EXISTS ix_ocpp_ts ON ocpp_mensajes (ts);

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
