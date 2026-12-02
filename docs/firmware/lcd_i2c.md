# Módulo `lcd_i2c.py` — pantalla LCD 16×2 por I2C

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí, con analogía y un valor real del proyecto.
> Archivo comentado: [`firmware/lcd_i2c.py`](../../firmware/lcd_i2c.py)
> Guía de hardware y bits: [`docs/lcd_i2c.md`](../lcd_i2c.md)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes](#5-constantes)
6. [Clase `LcdI2C` y métodos](#6-clase-lcdi2c-y-métodos)
7. [Hardware y protocolo](#7-hardware-y-protocolo)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

El nodo necesita mostrar, sin depender de Internet, cuatro cosas: estado
(`CARGANDO`), potencia entregada (`7.4 kW`), energía de la sesión (`3.25 kWh`) y
balance de red (`Red -1.4 kW OK`).

El LCD HD44780 tiene 16 pines y la Pico no puede dedicarle tantos. La solución
es una **mochila I2C PCF8574**: un chip que recibe **un byte** por dos cables y
lo reparte en 8 salidas. `lcd_i2c.py` traduce "escribe CARGANDO en la fila 1" a
la secuencia exacta de bytes y pulsos que ese chip entiende.

- **Qué recibe:** un bus I2C ya creado, la dirección `0x27`, el texto y la fila.
- **Qué devuelve:** nada; el efecto es lo que se ve en la pantalla.
- **Quién lo llama:** `actuators.Display`, que a su vez lo usa `control.py` cada
  segundo, y `app.py` al arrancar (`"EV SmartCharge"` / `"fw 1.0.0"`).
- **Qué pasa si falla:** `Display` captura `OSError` y deja `self.lcd = None`.
  El nodo sigue operando sin pantalla; la telemetría y el control no se afectan.

## 2. Analogía cotidiana

Es como dictarle una palabra por teléfono a alguien que la escribe en un
pizarrón: como la línea es lenta, le dictas **primero la mitad de cada letra y
después la otra mitad**, y al final golpeas la mesa ("¡listo!") para que la
escriba. Ese golpe es el **pulso EN**.

La mochila PCF8574 es un **enchufe múltiple**: un solo cable de datos entra y
salen ocho señales ordenadas (RS, EN, luz de fondo y los 4 bits de datos).

## 3. Glosario

| Término | Definición | Analogía | Ejemplo |
|---|---|---|---|
| LCD | Pantalla de cristal líquido | Pizarrón electrónico | 16 columnas × 2 filas |
| HD44780 | Chip que controla el LCD | Cerebro del pizarrón | entiende `0x01` = limpiar |
| PCF8574 | Expansor de 8 salidas por I2C | Enchufe múltiple | dirección `0x27` |
| I2C | Bus de 2 cables con direcciones | Intercomunicador por departamento | SDA=GP4, SCL=GP5 |
| SDA / SCL | Cables de datos y de reloj | Dos manos: una pasa datos, otra marca el ritmo | 100 kHz |
| Byte | 8 bits (0..255) | Una palabra de 8 letras | `0x41` = `'A'` |
| Bit | Un 0 o un 1 | Interruptor prendido/apagado | bit 0 = RS |
| Nibble | 4 bits (medio byte) | Media palabra | `0x4` de `0x41` |
| Hexadecimal | Base 16, se escribe `0x…` | Taquigrafía de 4 bits por dígito | `0x27` = 39 |
| Máscara | Número para conservar/borrar bits con `&` | Plantilla con agujeros | `b & 0xF0` |
| `&` (AND) | Deja 1 solo si ambos lados son 1 | Dos llaves en serie | `0xAB & 0xF0 = 0xA0` |
| `\|` (OR) | Pone 1 si cualquiera es 1 | Dos llaves en paralelo | `0x40 \| 0x01 = 0x41` |
| `<<` (shift left) | Mueve bits a la izquierda (×16 con 4) | Correr una fila de sillas | `0x0A << 4 = 0xA0` |
| `>>` (shift right) | Mueve bits a la derecha (÷16 con 4) | Volver las sillas | `0xA0 >> 4 = 0x0A` |
| RS | Bit que elige comando (0) o dato (1) | Cartel "orden" vs "letra" | `0x01` |
| RW | Bit de lectura/escritura | Aquí siempre escribe: 0 | no se usa |
| EN | Pulso que ordena copiar el dato | Golpe en la mesa | `0x04` |
| BL | Luz de fondo | Lámpara del pizarrón | `0x08` |
| DDRAM | Memoria donde viven los caracteres | Cinta de escribir | fila 0 = `0x00` |
| Comando | Orden para el LCD | "Limpiar", "ir a la fila 2" | `0x01` |
| Dato | Un carácter a mostrar | La letra `A` | `0x41` |
| ACK | Confirmación de I2C | "Recibido" | si falta → `OSError` |
| `sleep_ms` | Pausa en milisegundos | Contar hasta 2 | `2 ms` tras limpiar |

## 4. Diagrama de flujo

```text
Display("EV SmartCharge", "fw 1.0.0")
        |
        v
LcdI2C.__init__(i2c, 0x27, 16, 2)
        |
        +--> espera 50 ms (LCD_BOOT_MS)
        +--> 3 × _nibble(0x30)   ... "despierta en 8 bits"
        +--> _nibble(0x20)       ... "pasa a 4 bits"
        +--> cmd(0x28)           ... 4 bits, 2 líneas, fuente 5×8
        +--> cmd(0x0C)           ... enciende pantalla, sin cursor
        +--> cmd(0x06)           ... el cursor avanza a la derecha
        +--> clear()             ... 0x01 y borra la caché
        |
        v
line(0, "EV SmartCharge")
        |
        +--> rellena/recorta a 16 caracteres
        +--> ¿ya se ve igual? --sí--> no envía nada
        +--> cmd(0x80 | 0x40*0) = 0x80   ... fila 0
        +--> por cada carácter:
               _byte(ord(ch) & 0xFF, RS=1)
                 +--> _nibble((b & 0xF0) | 0x01)   ... mitad alta
                 +--> _nibble(((b << 4) & 0xF0) | 0x01) ... mitad baja
                        +--> _write(b)      ... EN=0
                        +--> _write(b | EN) ... EN=1
                        +--> _write(b)      ... EN=0 → el LCD copia
        |
        v
line(1, "fw 1.0.0")  ... misma secuencia con dirección 0xC0
```

## 5. Constantes

| Constante | Valor | Unidad | Por qué ese valor | Si se cambia |
|---|---|---|---|---|
| `_RS` | `0x01` = `0000 0001` = 1 | bit | P0 del PCF8574 elige comando/dato | el LCD interpretaría letras como órdenes (basura) |
| `_EN` | `0x04` = `0000 0100` = 4 | bit | P2 es el pulso de *enable* | no habría pulsos: no se escribe nada |
| `_BL` | `0x08` = `0000 1000` = 8 | bit | P3 enciende la luz de fondo | pantalla a oscuras |
| `addr` | `0x27` = 39 = `0010 0111` | dirección I2C de 7 bits | dirección de fábrica del PCF8574 | `i2c.scan()` no la encuentra y no hay LCD |
| `cols` | 16 | columnas | tamaño del LCD del proyecto | texto cortado o espacios de más |
| `rows` | 2 | filas | tamaño del LCD del proyecto | `IndexError` al escribir la fila 1 |

Conversiones que exige el examen:

```text
0x01 = 1   = 0000 0001   -> RS
0x02 = 2   = 0000 0010   -> RW (no se usa)
0x04 = 4   = 0000 0100   -> EN
0x08 = 8   = 0000 1000   -> BL
0x27 = 39  = 0010 0111   -> dirección del PCF8574
0x40 = 64  = 0100 0000   -> offset de la fila 1
0x80 = 128 = 1000 0000   -> "fijar dirección DDRAM"
```

## 6. Clase `LcdI2C` y métodos

### Tabla resumen

| Elemento | Para qué | Entradas | Salidas | Quién lo usa |
|---|---|---|---|---|
| `LcdI2C.__init__` | inicializar el LCD | bus, dirección, 16, 2 | — | `Display` |
| `_write(b)` | enviar 1 byte al PCF8574 | byte 0..255 | — | `_nibble` |
| `_nibble(b)` | enviar medio byte con pulso EN | nibble en bits 4..7 | — | `__init__`, `_byte` |
| `_byte(b, rs)` | enviar un byte completo | byte, RS | — | `cmd`, `line` |
| `cmd(c)` | enviar un comando | código 0..255 | — | `__init__`, `clear`, `line` |
| `clear()` | borrar pantalla y caché | — | — | `__init__` |
| `line(row, texto)` | escribir una fila | fila 0/1, texto | — | `Display.text/render` |

### `__init__(i2c, addr, cols, rows)`

- **Para qué existe:** dejar el LCD listo para recibir texto, en modo 4 bits.
- **Entradas:** `i2c` (bus ya creado en `app.py`), `addr=0x27`, `cols=16`,
  `rows=2`.
- **Salidas:** ninguna; devuelve el objeto.
- **Efectos secundarios:** escribe por I2C, hace pausas (50 ms de arranque, 5 ms
  entre los `0x30`, 2 ms tras `clear`) y deja la pantalla limpia.
- **Errores:** `OSError` si el PCF8574 no responde o no da ACK.
- **Ejemplo real:** `LcdI2C(i2c, 0x27, 16, 2)`.

### `_write(b)`

- **Para qué existe:** hacer la transacción I2C mínima.
- **Entradas:** `b`, un byte con los bits ya colocados.
- **Salidas:** ninguna.
- **Efectos:** `i2c.writeto(0x27, b | 0x08)`.
- **Errores:** `OSError` (sin ACK).
- **Ejemplo:** `_write(0x09)` enciende BL y pone RS=1.

### `_nibble(b)`

- **Para qué existe:** generar el pulso físico que el HD44780 necesita.
- **Entradas:** `b` con el nibble en los bits 4..7 (ej. `0x40`).
- **Salidas:** ninguna.
- **Efectos:** **tres** escrituras I2C: `b`, `b | EN`, `b`.
- **Por qué tres:** el LCD copia los datos en la **bajada** de EN. No se manda
  el dato tres veces: se dibuja el pulso.
- **Errores:** `OSError`.
- **Ejemplo:** `_nibble(0x40)` → `0x48`, `0x4C`, `0x48` (con BL ya encendido).

### `_byte(b, rs)`

- **Para qué existe:** partir un byte en dos nibbles y mandarlos en orden.
- **Entradas:** `b` (0..255), `rs` (0 comando, 1 dato).
- **Salidas:** ninguna.
- **Cálculo:** `(b & 0xF0) | rs` para la mitad alta; `((b << 4) & 0xF0) | rs`
  para la baja.
- **Ejemplo:** `'A'` = `0x41` → `_nibble(0x40 | rs)` y `_nibble(0x10 | rs)`.

### `cmd(c)`

- **Para qué existe:** mandar una orden (no un carácter).
- **Entradas:** `c`, código de comando.
- **Salidas:** ninguna.
- **Efectos:** si `c` es `0x01` o `0x02`, espera 2 ms.
- **Errores:** `OSError`.
- **Ejemplo:** `cmd(0x0C)` enciende la pantalla sin cursor.

### `clear()`

- **Para qué existe:** borrar la pantalla y la copia local (`_shadow`).
- **Entradas:** ninguna.
- **Salidas:** ninguna.
- **Efectos:** `cmd(0x01)`, espera 2 ms, `_shadow` vuelve a 16 espacios por fila.
- **Ejemplo:** tras `clear()`, la fila 0 muestra 16 espacios.

### `line(row, texto)`

- **Para qué existe:** escribir una fila completa sin desbordar.
- **Entradas:** `row` (0 = arriba, 1 = abajo), `texto` (str).
- **Salidas:** ninguna.
- **Efectos:** rellena con espacios o recorta a 16; si el texto no cambió, no
  envía nada; si cambió, fija la dirección DDRAM y manda 16 caracteres.
- **Errores:** `IndexError` si `row` no es 0 ni 1; `OSError` de I2C.
- **Quién la usa:** `Display.text()` y `Display.render()`.
- **Ejemplo real:** `line(0, "CARGANDO")` → `"CARGANDO        "` (16 chars).

## 7. Hardware y protocolo

### Pines del PCF8574

| Bit | PCF8574 | Va a | Función |
|---|---|---|---|
| 0 | P0 | RS | 0 = comando, 1 = dato |
| 1 | P1 | RW | siempre 0 (solo escritura) |
| 2 | P2 | EN | pulso de copia |
| 3 | P3 | BL | luz de fondo |
| 4 | P4 | D4 | dato bit 4 |
| 5 | P5 | D5 | dato bit 5 |
| 6 | P6 | D6 | dato bit 6 |
| 7 | P7 | D7 | dato bit 7 |

### Comandos usados

| Comando | Binario | Qué hace | Pausa |
|---|---|---|---|
| `0x30` | `0011 0000` | function set 8 bits (×3 al inicio) | 5 ms |
| `0x20` | `0010 0000` | pasa a 4 bits | — |
| `0x28` | `0010 1000` | 4 bits, 2 líneas, 5×8 | — |
| `0x0C` | `0000 1100` | pantalla on, cursor off | — |
| `0x06` | `0000 0110` | cursor avanza a la derecha | — |
| `0x01` | `0000 0001` | limpiar | 2 ms |
| `0x02` | `0000 0010` | volver a inicio | 2 ms |
| `0x80` | `1000 0000` | fijar dirección DDRAM | — |
| `0x40` | `0100 0000` | offset de la fila 1 | — |

Dirección de cada fila: `0x80 | (0x40 * row)`.
- Fila 0: `0x80 | 0x00 = 0x80`.
- Fila 1: `0x80 | 0x40 = 0xC0`.

### Tiempos

| Espera | Valor | Para qué |
|---|---|---|
| `LCD_BOOT_MS` | 50 ms | el HD44780 estabiliza su alimentación |
| `LCD_NIBBLE_MS` | 5 ms | entre los tres `0x30` |
| `LCD_CMD_MS` | 2 ms | tras `clear` y `home` |

## 8. Errores y casos límite

| Caso | Qué ocurre | Recuperación |
|---|---|---|
| LCD desconectado | `i2c.scan()` no devuelve `0x27` | `Display` deja `lcd=None`; el nodo sigue |
| Dirección distinta (`0x3F`) | no se encuentra el LCD | cambiar `LCD_ADDR` en `config.py` |
| Texto de más de 16 | se recorta con `[:16]` | no hay error |
| Texto con acentos | `ord('á')` = 225, se manda igual | el HD44780 puede mostrar otro símbolo |
| Fila 2 en un LCD de 2 filas | `IndexError` | usar solo filas 0 y 1 |
| `row=-1` | Python acepta el índice negativo | evitar; la dirección DDRAM sería inválida |
| Reinicio en plena escritura | el LCD queda a medias | `__init__` vuelve a inicializarlo |
| I2C saturado | `OSError` (timeout) | `Display` no reintenta; la siguiente muestra reescribe |

## 9. Ejemplo narrado

El nodo pasa a `CARGANDO` con `charge_kw = 7.4`, sesión `3`, `3.25 kWh`.

1. `control.py` llama `display.render(snap, 4.87, 3.42, page=0)`.
2. `Display` arma `l1 = "%-9s%5.1fkW" % ("CARGANDO", 7.4)` →
   `"CARGANDO    7.4kW"` (16 caracteres exactos).
3. `line(0, "CARGANDO    7.4kW")`: el texto es distinto del anterior, así que
   fija la dirección `0x80` (fila 0).
4. Por cada carácter, por ejemplo `'C'` = `0x43`:
   - nibble alto `0x40 | 0x01 = 0x41` → se manda `0x41`, `0x45`, `0x41` (EN).
   - nibble bajo `(0x43 << 4) & 0xF0 = 0x30` → `0x31`, `0x35`, `0x31`.
   - el LCD reconstruye `0x43` y dibuja `C`.
5. En total: el comando de dirección son 2 nibbles × 3 escrituras = 6, y los 16
   caracteres son 16 × 2 × 3 = 96; en total **102 transacciones I2C**, unos
   10 ms a 100 kHz.
6. Si el mismo texto se repite al segundo siguiente, `_shadow` coincide y no se
   envía nada: pantalla estable y bus libre.

## 10. Preguntas frecuentes

**¿Por qué no se usa la librería `lcd_i2c` de terceros?**
Porque en MicroPython cada import y cada objeto cuesta RAM, y el proyecto
necesita solo escribir texto. 180 líneas propias hacen exactamente eso.

**¿Por qué se manda `0x30` tres veces?**
El datasheet del HD44780 lo exige para despertarlo en modo 8 bits antes de
cambiar a 4 bits, sin importar en qué estado quedó tras un corte.

**¿Qué es `_shadow`?**
Una copia del texto que ya está en pantalla. Evita reescribir lo mismo: menos
parpadeo y menos tráfico I2C.

**¿Se puede leer del LCD?**
No. RW está siempre en 0; el driver es solo de escritura.

**¿Qué pasa si el LCD se desconecta en caliente?**
La siguiente escritura lanza `OSError`; `Display` ya validó el bus al arrancar y
no vuelve a intentar, así que el nodo sigue sin pantalla.
