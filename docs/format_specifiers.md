# Format specifiers: `%s`, `%d`, `%.2f`, `%02X`…

Guía de los especificadores de formato que usa el firmware. Son los códigos
que van después de `%` dentro de una cadena y le dicen a Python cómo convertir
e imprimir un valor.

---

## 1. La idea básica

```python
"%s tiene %d anos" % ("Ana", 7)
# "Ana tiene 7 anos"
```

- La cadena de la izquierda es la **plantilla**.
- `%` es el operador de formato (no es módulo aquí).
- La tupla de la derecha trae los valores, en orden.
- Cada `%...` se reemplaza por un valor.

Con un solo valor no hace falta tupla:

```python
"hola %s" % "mundo"
```

Con varios, sí:

```python
"%s:%d" % ("ev01", 7)
```

Si necesitas un `%` literal, se escribe `%%`:

```python
"50%% de carga" % ()
# "50% de carga"
```

---

## 2. Tabla de especificadores

| Specifier | Tipo | Ejemplo | Resultado | Qué hace |
|---|---|---|---|---|
| `%s` | texto | `"%s" % "hola"` | `hola` | convierte a string |
| `%d` | entero | `"%d" % 7` | `7` | entero decimal |
| `%f` | float | `"%f" % 3.1416` | `3.141600` | 6 decimales por defecto |
| `%.1f` | float | `"%.1f" % 3.1416` | `3.1` | 1 decimal |
| `%.2f` | float | `"%.2f" % 3.1416` | `3.14` | 2 decimales |
| `%.3f` | float | `"%.3f" % 3.1416` | `3.142` | 3 decimales |
| `%5.1f` | float | `"%5.1f" % 3.4` | `"  3.4"` | ancho mínimo 5, 1 decimal |
| `%4.1f` | float | `"%4.1f" % 3.4` | `" 3.4"` | ancho mínimo 4, 1 decimal |
| `%5.2f` | float | `"%5.2f" % 3.4` | `" 3.40"` | ancho mínimo 5, 2 decimales |
| `%-9s` | texto | `"%-9s" % "CARGANDO"` | `"CARGANDO "` | ancho 9, alineado a la izquierda |
| `%02d` | entero | `"%02d" % 5` | `05` | 2 dígitos, rellena con 0 |
| `%04d` | entero | `"%04d" % 2026` | `2026` | 4 dígitos, rellena con 0 |
| `%03d` | entero | `"%03d" % 7` | `007` | 3 dígitos, rellena con 0 |
| `%02X` | entero | `"%02X" % 39` | `27` | hex MAYÚSCULA, 2 dígitos |
| `%08x` | entero | `"%08x" % 255` | `000000ff` | hex minúscula, 8 dígitos |
| `%x` | entero | `"%x" % 255` | `ff` | hex sin relleno |

### Ancho y precisión

En `%5.2f`:

- `5` es el **ancho mínimo** (incluye el punto y los decimales). Si el número
  ocupa menos, se rellena con espacios a la izquierda.
- `.2` es la **precisión**: 2 decimales.
- El ancho es mínimo, no máximo: un número más largo no se corta.

En `%-9s`:

- `-` alinea a la izquierda.
- `9` es el ancho mínimo.
- Sin `-`, el texto se alinea a la derecha.

---

## 3. Dónde se usan en el proyecto

### Telemetría — [`firmware/app.py`](../firmware/app.py)

```python
"tele seq=%d %s pv=%.2f load=%.2f ev=%.2f red=%.2f T=%s dist=%s"
```

| Parte | Tipo | Ejemplo |
|---|---|---|
| `seq=%d` | entero | `seq=7` |
| `%s` estado | texto | `CONNECTED` |
| `pv=%.2f` | float 2 decimales | `pv=4.87` |
| `load=%.2f` | float 2 decimales | `load=3.42` |
| `ev=%.2f` | float 2 decimales | `ev=0.00` |
| `red=%.2f` | float 2 decimales | `red=-1.45` |
| `T=%s` | texto o `None` | `T=31.0` |
| `dist=%s` | texto o `None` | `dist=35.5` |

### Client ID MQTT — [`firmware/app.py`](../firmware/app.py)

```python
"ds8-%s-%08x" % (cfg.DEVICE_ID, rand32())
```

- `%s` → `ev01`.
- `%08x` → 8 dígitos hex en minúscula, rellenos con 0.
- Ejemplo: `ds8-ev01-00a1b2c3`.

### Dirección I²C — [`firmware/app.py`](../firmware/app.py)

```python
"listo en 0x%02X" % cfg.LCD_ADDR
```

- `%02X` → hex en MAYÚSCULA, 2 dígitos.
- `0x27` → `0x27`; `0x3F` → `0x3F`.

### LCD — [`firmware/actuators.py`](../firmware/actuators.py)

```python
"%-9s%5.1fkW" % (estado, snap["charge_kw"])
```

- `%-9s`: estado alineado a la izquierda en 9 columnas.
- `%5.1f`: potencia con 1 decimal, ancho 5.
- Ejemplo: `CARGANDO    7.4kW`.

```python
"S%d %5.2fkWh %s" % (session, session_kwh, mode)
```

- `S%d`: número de sesión entero.
- `%5.2f`: kWh con 2 decimales.
- `%s`: modo.

```python
"PV%4.1f Ld%4.1f" % (pv_kw, load_kw)
"Red%5.1fkW %s" % (grid_kw, "SOBRE" if overload else "OK")
```

### Fecha ISO — [`firmware/clock.py`](../firmware/clock.py)

```python
"%04d-%02d-%02dT%02d:%02d:%02d.%03dZ"
```

| Parte | Significado |
|---|---|
| `%04d` | año con 4 dígitos |
| `%02d` | mes, día, hora, minuto, segundo con 2 dígitos |
| `%03d` | milisegundos con 3 dígitos |
| `T` y `Z` | literales (separador y UTC) |

Ejemplo: `2026-12-01T18:35:53.000Z`.

### CSV local — [`firmware/storage.py`](../firmware/storage.py)

```python
"%d,%d,%s,%.2f,%.2f,%.2f,%.2f,%s,%s,%s,%s,%.3f\n"
```

| Columna | Specifier |
|---|---|
| `seq`, `ts_ms` | `%d` |
| `iso` | `%s` |
| potencias | `%.2f` |
| humedad, distancia, estado | `%s` |
| energía de sesión | `%.3f` |

### Latido — [`firmware/network_runner.py`](../firmware/network_runner.py)

```python
"latido estado=%s mqtt=%s cola=%d irq=%d mem=%d"
```

- `%s`: estado y booleano MQTT como texto.
- `%d`: cola, IRQ y memoria como enteros.

### Mensajes de error — [`firmware/microgrid.py`](../firmware/microgrid.py)

```python
"temperatura aun alta (%.1f C)" % temp_c
"sesion %d iniciada" % self.session_id
"en falla: %s" % self.fault_reason
```

---

## 4. Errores comunes

| Error | Qué pasa | Correcto |
|---|---|---|
| `"%d" % 3.7` | truncamiento/TypeError según versión | `"%.1f" % 3.7` |
| `"%s %s" % "a"` | faltan argumentos | `"%s %s" % ("a", "b")` |
| `"%s" % (a, b)` | demasiados argumentos | un `%s` por valor |
| `"100% listo"` | `%` intenta formatear | `"100%% listo"` |
| `"%02d" % "7"` | `%d` espera número | `int("7")` primero |
| `"%s" % None` | imprime `None` | válido, pero revisa si es lo que quieres |

## 5. `%` vs f-string

Python moderno permite:

```python
f"{valor:.2f}"
```

El proyecto usa `%` porque:

- es compacto y compatible con MicroPython;
- ya está probado en el firmware;
- no crea una cadena intermedia extra en los logs.

Las dos formas producen el mismo texto; elige una y mantén el estilo.
