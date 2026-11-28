-- =============================================================================
--  EV SmartCharge - consultas de historicos (SQLite 3)
--  Ejecutar:  sqlite3 data/evcharge.db < sql/consultas.sql
--  (el CLI `python -m backend.cli` usa estas mismas consultas)
-- =============================================================================

-- Q1. Ultimas 20 lecturas con hora legible
SELECT ts_iso, estado, pv_kw, carga_kw, ev_kw, red_kw, temp_c, dist_cm
FROM lecturas ORDER BY ts_nodo DESC LIMIT 20;

-- Q2. Lecturas de la ultima hora
SELECT ts_iso, pv_kw, carga_kw, ev_kw, red_kw
FROM lecturas WHERE ts_nodo >= strftime('%s','now') - 3600 ORDER BY ts_nodo;

-- Q3. Promedios, minimos y maximos de las ultimas 24 h
SELECT COUNT(*) AS muestras,
       ROUND(AVG(pv_kw),2) AS pv_prom,   ROUND(MAX(pv_kw),2) AS pv_max,
       ROUND(AVG(carga_kw),2) AS carga_prom, ROUND(MAX(carga_kw),2) AS carga_max,
       ROUND(AVG(ev_kw),2) AS ev_prom,   ROUND(MAX(red_kw),2) AS red_pico,
       ROUND(MIN(temp_c),1) AS temp_min, ROUND(MAX(temp_c),1) AS temp_max
FROM lecturas WHERE ts_nodo >= strftime('%s','now') - 86400;

-- Q4. Energia por hora (vista)
SELECT * FROM v_energia_horaria ORDER BY hora DESC LIMIT 24;

-- Q5. Tiempo (en muestras) en cada estado del cargador
SELECT estado, COUNT(*) AS muestras,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM lecturas), 1) AS porcentaje
FROM lecturas GROUP BY estado ORDER BY muestras DESC;

-- Q6. Eventos criticos y de advertencia recientes
SELECT ts_iso, tipo, nivel, datos FROM eventos
WHERE nivel IN ('critical','warning') ORDER BY ts_recepcion DESC LIMIT 20;

-- Q7. Conteo de eventos por tipo
SELECT tipo, nivel, COUNT(*) AS veces FROM eventos GROUP BY tipo, nivel ORDER BY veces DESC;

-- Q8. Auditoria de comandos: estado y latencia
SELECT datetime(ts_envio,'unixepoch') AS enviado, comando, argumentos, origen,
       estado, latencia_ms
FROM comandos ORDER BY ts_envio DESC LIMIT 20;

-- Q9. Efectividad de comandos por origen
SELECT origen, estado, COUNT(*) AS n, ROUND(AVG(latencia_ms)) AS latencia_prom_ms
FROM comandos GROUP BY origen, estado;

-- Q10. Sesiones de carga: energia, duracion y costo
SELECT sesion, datetime(ts_fin,'unixepoch') AS fin, energia_kwh, duracion_s,
       costo_usd, motivo
FROM sesiones_carga ORDER BY ts_fin DESC;

-- Q11. Episodios de sobrecarga de la red (importacion sobre el limite)
SELECT ts_iso, red_kw, limite_kw, carga_kw, ev_kw FROM lecturas
WHERE sobrecarga = 1 ORDER BY ts_nodo DESC LIMIT 20;

-- Q12. Autoconsumo solar: fraccion de la energia EV cubierta por el sol
SELECT ROUND(SUM(MIN(ev_kw, MAX(pv_kw - carga_kw, 0))) / NULLIF(SUM(ev_kw),0) * 100, 1)
       AS pct_ev_solar
FROM lecturas WHERE ev_kw > 0;

-- Q13. Lecturas reenviadas tras una desconexion (llegaron > 30 s tarde)
SELECT ts_iso, datetime(ts_recepcion,'unixepoch') AS recibida,
       ROUND(ts_recepcion - ts_nodo,1) AS retraso_s
FROM lecturas WHERE sincronizado = 1 AND ts_recepcion - ts_nodo > 30
ORDER BY ts_nodo DESC LIMIT 20;
