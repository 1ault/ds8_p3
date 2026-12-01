# Base de datos

Motor: **SQLite 3** en modo WAL, con claves foráneas activas. El esquema vive
en [`sql/schema.sql`](../sql/schema.sql) y el backend lo aplica al arrancar
(`executescript` es idempotente). Las consultas de históricos están en
[`sql/consultas.sql`](../sql/consultas.sql).

![Modelo de datos](img/modelo_datos.png)

---

## 1. Tablas

### `dispositivos` — nodos registrados

| Columna | Tipo | Notas |
|---|---|---|
| `id` | TEXT PK | `ev01` |
| `firmware` | TEXT | versión que reporta el nodo |
| `ip` | TEXT | IP de Wokwi-GUEST |
| `online` | INTEGER | 0/1 |
| `ultimo_visto` | REAL | segundos UNIX |
| `arranques` | INTEGER | contador de boots |

### `lecturas` — telemetría

| Grupo | Columnas |
|---|---|
| identificación | `id`, `dispositivo`, `seq`, `ts_nodo`, `ts_iso`, `ts_recepcion`, `sincronizado` |
| potencias | `pv_kw`, `carga_kw`, `ev_kw`, `red_kw` |
| ambiente | `temp_c`, `hum_pct`, `dist_cm`, `vehiculo` |
| estado | `estado`, `sesion`, `sesion_kwh`, `total_kwh`, `modo`, `limite_kw`, `sobrecarga` |
| actuadores | `rele`, `bloqueado` |

Restricción: `UNIQUE (dispositivo, seq, ts_nodo)`. Es la clave de
idempotencia para los reenvíos offline.

### `eventos` — eventos del sistema

`dispositivo`, `seq`, `ts_nodo`, `ts_iso`, `ts_recepcion`, `tipo`, `nivel`
(`info`/`warning`/`critical`) y `datos` (JSON). Restricción:
`UNIQUE (dispositivo, seq, tipo, ts_nodo)`.

### `comandos` — auditoría de comandos

`id` (12 hex, PK), `dispositivo`, `comando`, `argumentos` (JSON), `origen`
(`panel`/`cli`/`thingspeak`), `ts_envio`, `ts_ack`, `estado`
(`ENVIADO`/`OK`/`RECHAZADO`/`TIMEOUT`), `resultado` (JSON) y `latencia_ms`.

### `sesiones_carga` — resumen de cada sesión

`dispositivo`, `sesion`, `ts_fin`, `energia_kwh`, `duracion_s`, `costo_usd` y
`motivo` (`usuario`, `boton`, `remoto`, `vehiculo retirado`,
`parada de emergencia`, `sobretemperatura`). Restricción:
`UNIQUE (dispositivo, sesion, ts_fin)`.

---

## 2. Vistas

| Vista | Para qué sirve |
|---|---|
| `v_ultima_lectura` | última lectura de cada dispositivo |
| `v_energia_horaria` | promedios y pico de red por hora |

La vista horaria usa `strftime('%Y-%m-%d %H:00', ts_nodo, 'unixepoch')`, así
que funciona directamente sobre `ts_nodo` (segundos UNIX).

---

## 3. Índices

| Índice | Uso |
|---|---|
| `ix_lecturas_ts (dispositivo, ts_nodo)` | históricos y última lectura |
| `ix_lecturas_estado (estado)` | conteo por estado |
| `ix_eventos_ts (ts_recepcion)` | feed de eventos |
| `ix_eventos_tipo (tipo)` | filtros por tipo |
| `ix_comandos_ts (ts_envio)` | tabla de comandos |

---

## 4. Consultas de históricos (Q1–Q13)

[`sql/consultas.sql`](../sql/consultas.sql) trae trece consultas listas:

| # | Consulta | CLI equivalente |
|---|---|---|
| Q1 | últimas 20 lecturas | `python -m backend.cli lecturas --n 20` |
| Q2 | lecturas de la última hora | `python -m backend.cli historico --horas 1` |
| Q3 | promedios/máximos de 24 h | `python -m backend.cli estadisticas --horas 24` |
| Q4 | energía por hora (vista) | `sqlite3 ... < sql/consultas.sql` |
| Q5 | tiempo en cada estado | `python -m backend.cli estadisticas` |
| Q6 | eventos críticos y warnings | `python -m backend.cli eventos --nivel critical` |
| Q7 | conteo de eventos por tipo | `python -m backend.cli eventos` |
| Q8 | auditoría de comandos | `python -m backend.cli comandos` |
| Q9 | efectividad por origen | `python -m backend.cli comandos` |
| Q10 | sesiones de carga | `python -m backend.cli sesiones` |
| Q11 | episodios de sobrecarga | SQL directo |
| Q12 | autoconsumo solar del EV | SQL directo |
| Q13 | lecturas reenviadas con retraso | SQL directo |

Ejemplos:

```sql
-- Q3: resumen de las últimas 24 h
SELECT COUNT(*) AS muestras, ROUND(AVG(pv_kw),2) AS pv_prom,
       ROUND(MAX(red_kw),2) AS red_pico, ROUND(MAX(temp_c),1) AS temp_max
FROM lecturas WHERE ts_nodo >= strftime('%s','now') - 86400;

-- Q10: sesiones con costo
SELECT sesion, datetime(ts_fin,'unixepoch') AS fin,
       energia_kwh, duracion_s, costo_usd, motivo
FROM sesiones_carga ORDER BY ts_fin DESC;
```

---

## 5. Dónde está la base

| Ruta | Qué es |
|---|---|
| `data/evcharge.db` | base real, creada al arrancar el backend |
| `data/evcharge.db-wal` | WAL de SQLite (se integra al cerrar) |
| `sql/schema.sql` | DDL versionado |
| `sql/consultas.sql` | consultas versionadas |

`data/*.db` está en `.gitignore`: **la base no se publica**, solo el esquema.
Si borras `data/evcharge.db`, el backend la crea vacía al arrancar.

Para inspeccionarla:

```powershell
sqlite3 data/evcharge.db ".tables"
sqlite3 data/evcharge.db "SELECT COUNT(*) FROM lecturas;"
sqlite3 data/evcharge.db < sql/consultas.sql
```

Si no tienes `sqlite3`, usa la CLI del proyecto:

```powershell
.venv\Scripts\python -m backend.cli lecturas --n 5
.venv\Scripts\python -m backend.cli estadisticas --horas 24
```

---

## 6. Operación y mantenimiento

- **Retención:** hoy no hay purga automática. Para un histórico largo conviene
  añadir un `DELETE FROM lecturas WHERE ts_nodo < ...` programado o una vista
  de archivo.
- **Respaldo:** copiar `data/evcharge.db` con el backend detenido (o usar
  `sqlite3 .backup`).
- **Migraciones:** el esquema es idempotente (`CREATE ... IF NOT EXISTS`), pero
  no hay versionado de migraciones; un cambio de columna requiere un script
  aparte.
- **Concurrencia:** un solo proceso escribe; SQLite en WAL permite leer
  mientras se escribe. No abras la base con dos backends a la vez.
