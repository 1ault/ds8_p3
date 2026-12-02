# LCD 16×2 I²C: hexadecimal, bits y nibbles

Guía del driver [`firmware/lcd_i2c.py`](../firmware/lcd_i2c.py). Explica el
hardware y cada operación de bits que usa.

---

## 1. El hardware

El LCD **HD44780 16×2** tiene 16 pines, pero en el proyecto se usa una
**mochila I²C PCF8574**: un expansor de 8 salidas. La Pico le manda 1 byte por
I²C y el PCF8574 pone ese byte en sus pines P0..P7; esos pines van al LCD.

Mapa de bits:

| Bit del byte | Pin PCF8574 | Va a | Para qué |
|---|---|---|---|
| 0 | P0 | RS | 0 = comando, 1 = dato |
| 1 | P1 | RW | no se usa; siempre 0 (escribir) |
| 2 | P2 | EN | pulso que copia el dato |
| 3 | P3 | BL | luz de fondo (1 = encendida) |
| 4 | P4 | D4 | dato bit 4 |
| 5 | P5 | D5 | dato bit 5 |
| 6 | P6 | D6 | dato bit 6 |
| 7 | P7 | D7 | dato bit 7 |

- Dirección I²C típica: `0x27` o `0x3F` (7 bits).
- El LCD se usa en **modo 4 bits**: no se mandan D0..D3; cada byte se parte en
  dos nibbles (4 bits) y se manda primero el alto y luego el bajo.

---

## 2. Hexadecimal

`0x` significa base 16. Un dígito hex son 4 bits:

| Hex | Decimal | Binario |
|---|---|---|
| `0x0` | 0 | `0000` |
| `0x1` | 1 | `0001` |
| `0x2` | 2 | `0010` |
| `0x4` | 4 | `0100` |
| `0x8` | 8 | `1000` |
| `0xC` | 12 | `1100` |
| `0xF` | 15 | `1111` |

Un byte son dos dígitos: `0x27` = `2×16 + 7` = **39**.
`0xF0` = `15×16 + 0` = **240** = `1111 0000`.

---

## 3. Operadores de bits

### `&` — AND (máscara)

Deja en 1 solo los bits que están en 1 **en ambos** lados. Sirve para
**conservar** unos bits y **borrar** otros.

```text
  0xAB = 1010 1011
& 0xF0 = 1111 0000
  ----------------
  0xA0 = 1010 0000   <- conserva la mitad alta, borra la baja
```

En el driver:

```python
(b & 0xF0)   # conserva D7..D4 y borra D3..D0
```

### `|` — OR (encender)

Pone en 1 los bits que estén en 1 en **cualquiera** de los lados. Sirve para
**encender** un bit sin tocar los demás.

```text
  0x40 = 0100 0000
| 0x01 = 0000 0001
  ----------------
  0x41 = 0100 0001   <- enciende RS
```

En el driver:

```python
b | self.bl    # enciende la luz de fondo (P3)
x | _EN        # enciende EN para el pulso
x | rs         # enciende RS si es un dato
```

### `<<` — shift left (desplazar a la izquierda)

Mueve los bits a la izquierda; cada paso multiplica por 2.

```text
0x04       = 0000 0100
0x04 << 4  = 0100 0000 = 0x40
```

En el driver sirve para subir el nibble bajo a la posición alta:

```text
b = 0x41 = 0100 0001
b << 4   = 0x410 = 0100 0001 0000
(b << 4) & 0xF0 = 0x10 = 0001 0000
```

### `>>` — shift right

Mueve a la derecha; cada paso divide por 2. En este driver no se usa, pero es
el inverso de `<<`.

---

## 4. Cómo se parte un byte en dos nibbles

Para mandar el carácter `'A'` (ASCII `0x41`):

```text
b = 0x41 = 0100 0001
```

1. **Nibble alto**:

```python
b & 0xF0 = 0x40 = 0100 0000
```

2. **Nibble bajo**, movido a la posición alta:

```python
b << 4        = 0x410
(b << 4) & 0xF0 = 0x10 = 0001 0000
```

3. Si es un **dato**, se enciende RS con `| 0x01`; si es un **comando**,
   RS queda en 0.

El LCD recibe primero `0x40`, luego `0x10`, y reconstruye `0x41`.

---

## 5. El pulso EN

El HD44780 copia los datos **cuando EN pasa de 1 a 0**. Por eso cada nibble
se manda tres veces:

```python
self._write(b)        # EN=0, datos estables
self._write(b | _EN)  # EN=1
self._write(b)        # EN=0 -> el LCD copia
```

No es que se mande el dato tres veces: es la secuencia física del pulso.

---

## 6. Comandos del HD44780

| Comando | Binario | Qué hace |
|---|---|---|
| `0x30` | `0011 0000` | function set, 8 bits (inicio) |
| `0x20` | `0010 0000` | function set, 4 bits |
| `0x28` | `0010 1000` | 4 bits, 2 líneas, fuente 5×8 |
| `0x0C` | `0000 1100` | display on, cursor off |
| `0x06` | `0000 0110` | el cursor avanza a la derecha |
| `0x01` | `0000 0001` | clear display (espera ~2 ms) |
| `0x02` | `0000 0010` | return home (espera ~2 ms) |
| `0x80` | `1000 0000` | set DDRAM address |

### Dirección de cada fila

```python
self.cmd(0x80 | (0x40 * row))
```

- Fila 0: `0x40 * 0 = 0x00`; comando `0x80 | 0x00 = 0x80`.
- Fila 1: `0x40 * 1 = 0x40`; comando `0x80 | 0x40 = 0xC0`.
- `0x80` es el bit que le dice al LCD “voy a fijar la dirección”.
- `0x40` es el offset de la segunda línea en la memoria DDRAM.

### Caracteres

```python
self._byte(ord(ch) & 0xFF, _RS)
```

- `ord(ch)` devuelve el código ASCII del carácter.
- `& 0xFF` lo deja en un byte (0..255).
- `_RS` enciende RS para que el LCD lo trate como **dato**, no como comando.

---

## 7. Caché `_shadow`

`_shadow` guarda el texto que ya está en cada fila. Antes de escribir:

```python
if self._shadow[row] == texto:
    return
```

Si el texto no cambió, no se manda nada por I²C. Eso evita parpadeo y tráfico
innecesario. `clear()` borra también la caché.

---

## 8. Flujo completo de una línea

```text
line(1, "CARGANDO")
  -> rellena/recorta a 16 caracteres
  -> si cambió, fija dirección 0xC0 (fila 1)
  -> por cada carácter:
       b = ord(ch)
       nibble alto = (b & 0xF0) | RS
       nibble bajo = ((b << 4) & 0xF0) | RS
       pulso EN para cada nibble
  -> el LCD muestra el texto
```

---

## 9. Si no se ve el texto

1. Verifica la dirección I²C (`i2c.scan()` debe devolver `0x27` o `0x3F`).
2. Ajusta el contraste del potenciómetro de la mochila.
3. Comprueba SDA/SCL y que la mochila tenga 5 V y GND.
4. Si el LCD existe pero no responde, revisa la secuencia de inicio (`0x30`
   tres veces y luego `0x20`).
