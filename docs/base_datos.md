# La base de datos

Todo lo que pasa en el cargador termina en una base **SQLite**: las
lecturas de los sensores, los eventos, los comandos que se enviaron y el
resumen de cada sesión de carga. Elegimos SQLite porque es un solo archivo,
no necesita servidor y viene con Python, que es justo lo que pide un
proyecto que tiene que funcionar en cualquier computadora.

La base trabaja en modo WAL (permite leer mientras se escribe) y con las
claves foráneas activadas. Su estructura está en
[`sql/schema.sql`](../sql/schema.sql); el backend la aplica cada vez que
arranca, y como todo está escrito con `IF NOT EXISTS`, hacerlo varias veces
no rompe nada. Las consultas de históricos están en
[`sql/consultas.sql`](../sql/consultas.sql).

![Modelo de datos](img/modelo_datos.png)

## Las tablas

### `dispositivos`: quién está conectado

Una fila por cada nodo que alguna vez habló con el backend. Hoy solo existe
`ev01`. Guarda la versión de firmware que reporta, su IP en la red de Wokwi,
si está en línea, cuándo se lo vio por última vez y cuántas veces arrancó.

| Columna | Tipo | Notas |
|---|---|---|
| `id` | TEXT, clave | `ev01` |
| `firmware` | TEXT | la versión que reporta el nodo |
| `ip` | TEXT | la IP que le dio Wokwi-GUEST |
| `online` | INTEGER | 0 o 1 |
| `ultimo_visto` | REAL | segundos desde 1970 |
| `arranques` | INTEGER | cuántas veces arrancó |

### `lecturas`: la telemetría

Es la tabla que más crece: una fila por cada mensaje de telemetría. Sus
columnas se entienden mejor por grupos:

| Grupo | Columnas |
|---|---|
| identificación | `id`, `dispositivo`, `seq`, `ts_nodo`, `ts_iso`, `ts_recepcion`, `sincronizado` |
| potencias | `pv_kw`, `carga_kw`, `ev_kw`, `red_kw` |
| ambiente | `temp_c`, `hum_pct`, `dist_cm`, `vehiculo` |
| estado | `estado`, `sesion`, `sesion_kwh`, `total_kwh`, `modo`, `limite_kw`, `sobrecarga` |
| actuadores | `rele`, `bloqueado` |

Hay una regla importante: la combinación de `dispositivo`, `seq` y `ts_nodo`
no se puede repetir. Es lo que permite que el nodo reenvíe su cola offline
sin miedo a duplicar lecturas.

### `eventos`: lo que va pasando

Cada cambio de estado, cada E-STOP, cada falla o sobrecarga queda aquí, con
su nivel (`info`, `warning` o `critical`) y sus datos en JSON. Igual que en
las lecturas, la combinación de dispositivo, secuencia, tipo y hora del nodo
es única.

### `comandos`: la auditoría

Cada orden que se manda al nodo tiene su fila, y se crea *antes* de enviarla.
Guarda el `id` de 12 caracteres, el comando y sus argumentos, de dónde vino
(`panel`, `cli` o `thingspeak`), cuándo se envió y cuándo se confirmó, el
estado final (`ENVIADO`, `OK`, `RECHAZADO` o `TIMEOUT`), el resultado y la
latencia en milisegundos. Con esto se puede responder siempre a la pregunta
"¿esa orden llegó?".

### `sesiones_carga`: el resumen de cada carga

Cuando una sesión termina, se guarda cuánta energía entregó, cuánto duró,
cuánto habría costado y por qué terminó: lo pidió el usuario, se pulsó el
botón, llegó una orden remota, se fue el auto, hubo una parada de emergencia
o se calentó demasiado.

Si la sesión la pagó una manilla, también quedan su `uid`, su nombre
(`idtag`), el saldo que le quedó (`saldo_restante_usd`) y el número de pago
que inventó la Pico al cobrar (`pago_id`). Ese número es el que evita cobrar
dos veces una sesión que llega repetida, y el que la Pico usa para saber que
el backend ya registró su cobro. Y si OCPP estaba
encendido, `ocpp_transaction_id` guarda el número que le dio la CSMS a esa
carga.

### `idtags`: las manillas y su saldo

Una fila por manilla: el UID del chip, un nombre, el saldo prepago simulado
y si está activa o bloqueada. Trae cuatro manillas de ejemplo, que se cargan
sin pisar un saldo ya recargado. Cada vez que algo cambia aquí, el backend
le manda a la Pico la lista completa, firmada, para que pueda cobrar sin
internet. El detalle está en
[`ocpp_rfid.md`](ocpp_rfid.md).

### `ocpp_mensajes`: la bitácora de OCPP

Cada mensaje que el cargador intercambia con la CSMS: cuándo, en qué
sentido (`tx` sale, `rx` entra), de qué tipo (pedido, respuesta o error), su
id único, la acción y el contenido. Sirve para ver, por ejemplo, qué
contestó la CSMS cuando se rechazó una manilla.

## Las vistas

Dos vistas ahorran escribir siempre las mismas consultas:

- **`v_ultima_lectura`** devuelve la última lectura de cada dispositivo; es
  lo que el panel muestra al abrirse.
- **`v_energia_horaria`** agrupa por hora los promedios y el pico de consumo
  de red. Agrupa con `strftime('%Y-%m-%d %H:00', ts_nodo, 'unixepoch')`, así
  que trabaja directo sobre la hora del nodo.

## Los índices

Los índices están pensados para lo que más se consulta: el histórico de un
dispositivo ordenado por hora (`ix_lecturas_ts`), el tiempo en cada estado
(`ix_lecturas_estado`), el feed de eventos por hora de llegada
(`ix_eventos_ts`) y por tipo (`ix_eventos_tipo`), y la tabla de comandos
ordenada por envío (`ix_comandos_ts`).

## Consultar el histórico

En [`sql/consultas.sql`](../sql/consultas.sql) hay trece consultas listas
para usar. La mayoría también se puede pedir desde la CLI del proyecto, que
es más cómoda si no tienes `sqlite3` instalado:

| # | Qué responde | Desde la CLI |
|---|---|---|
| Q1 | las últimas 20 lecturas | `python -m backend.cli lecturas --n 20` |
| Q2 | las lecturas de la última hora | `python -m backend.cli historico --horas 1` |
| Q3 | promedios y máximos de las últimas 24 h | `python -m backend.cli estadisticas --horas 24` |
| Q4 | la energía por hora | solo con SQL |
| Q5 | cuánto tiempo pasó en cada estado | `python -m backend.cli estadisticas` |
| Q6 | los eventos críticos y las advertencias | `python -m backend.cli eventos --nivel critical` |
| Q7 | cuántos eventos hubo de cada tipo | `python -m backend.cli eventos` |
| Q8 | la auditoría de comandos | `python -m backend.cli comandos` |
| Q9 | qué tan bien funcionan los comandos según su origen | `python -m backend.cli comandos` |
| Q10 | las sesiones de carga | `python -m backend.cli sesiones` |
| Q11 | los episodios de sobrecarga | solo con SQL |
| Q12 | cuánta energía del auto vino del sol | solo con SQL |
| Q13 | las lecturas que llegaron tarde por la cola offline | solo con SQL |

Dos ejemplos para hacerse una idea:

```sql
-- Q3: cómo estuvieron las últimas 24 horas
SELECT COUNT(*) AS muestras, ROUND(AVG(pv_kw),2) AS pv_prom,
       ROUND(MAX(red_kw),2) AS red_pico, ROUND(MAX(temp_c),1) AS temp_max
FROM lecturas WHERE ts_nodo >= strftime('%s','now') - 86400;

-- Q10: las sesiones, con su costo
SELECT sesion, datetime(ts_fin,'unixepoch') AS fin,
       energia_kwh, duracion_s, costo_usd, motivo
FROM sesiones_carga ORDER BY ts_fin DESC;
```

## Dónde está el archivo

La base de verdad es `data/evcharge.db`, y el backend la crea al arrancar si
no existe. Mientras está abierta verás también un `evcharge.db-wal`, que es
el diario de SQLite y se integra al cerrar.

La base **no se sube a GitHub**: `data/*.db` está en el `.gitignore`. Lo que
sí se versiona es el esquema y las consultas. Si un día borras la base, el
backend la vuelve a crear vacía.

Para echarle un vistazo con `sqlite3`:

```powershell
sqlite3 data/evcharge.db ".tables"
sqlite3 data/evcharge.db "SELECT COUNT(*) FROM lecturas;"
sqlite3 data/evcharge.db < sql/consultas.sql
```

Y si no lo tienes, la CLI del proyecto hace lo mismo:

```powershell
.venv\Scripts\python -m backend.cli lecturas --n 5
.venv\Scripts\python -m backend.cli estadisticas --horas 24
```

## Pensando a futuro

Para una demo esto alcanza de sobra, pero si el sistema corriera meses habría
que pensar en algunas cosas:

- **Limpieza.** Hoy nada se borra. Con el tiempo convendría purgar las
  lecturas viejas o moverlas a un archivo histórico.
- **Respaldo.** Lo más simple es copiar `data/evcharge.db` con el backend
  detenido, o usar `.backup` de `sqlite3`.
- **Cambios de estructura.** El esquema se puede aplicar muchas veces, pero
  no hay migraciones con versión. Cambiar una columna requeriría un script
  aparte.
- **Un solo escritor.** SQLite en modo WAL deja leer mientras se escribe,
  pero no conviene abrir la misma base con dos backends a la vez.
