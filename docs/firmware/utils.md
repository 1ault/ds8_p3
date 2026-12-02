# Módulo `utils.py` — la caja de herramientas chica

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí, con analogía y un valor real del proyecto.
> Archivo comentado: [`firmware/utils.py`](../../firmware/utils.py)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes y literales](#5-constantes-y-literales)
6. [Funciones](#6-funciones)
7. [Hardware y protocolos](#7-hardware-y-protocolos)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

Cuatro operaciones se repiten en casi todos los módulos del firmware:

1. **Escribir un mensaje en la consola** con un prefijo común, para poder
   filtrar el monitor serie y ver solo lo del nodo.
2. **Fabricar un número aleatorio de 32 bits** para el `client_id` de MQTT.
   Si dos nodos usan el mismo identificador, el broker desconecta a uno.
3. **Convertir un texto en número** sin que un dato malo de la nube tumbe el
   programa: si llega `"abc"` donde se espera `3.25`, se devuelve `None`.
4. **Saber cuánta RAM queda** para el diagnóstico (latido y comando `ping`).

`utils.py` guarda esas cuatro recetas en un solo archivo de 30 líneas de
código. No tiene estado propio, no toca pines y no escribe en la flash.

- **Qué recibe:** un mensaje (`log`), un valor cualquiera (`num`), o nada
  (`rand32`, `mem_free`).
- **Qué devuelve:** nada, un entero de 32 bits, un `float`/`None`, o un entero
  de bytes libres.
- **Quién lo llama:** `main`, `app`, `network_runner`, `commands`, `mqtt_client`,
  `net`, `clock`, `inputs`, `control`, `sensors`, `actuators` y `lcd_i2c`.
- **Qué pasa si falla:** `log` no falla; `rand32` puede lanzar una excepción de
  sistema (muy rara); `num` y `mem_free` tienen `try/except` y nunca lanzan.

## 2. Analogía cotidiana

Es la **caja de herramientas chica** del taller: un destornillador, una cinta
métrica, un trapo y un tester. No construyen el mueble —eso lo hacen `app.py`,
`control.py` y compañía—, pero están siempre a mano y evitan que cada operario
traiga los suyos. Si la cinta métrica se rompe, el taller sigue funcionando:
solo se pierde una comodidad.

## 3. Glosario

| Término | Definición | Analogía | Ejemplo del proyecto |
|---|---|---|---|
| Función | Receta con nombre que recibe datos y puede devolver un valor | "Preparar café" | `log("MQTT caido")` |
| Parámetro | Dato que se pasa a una función | El pedido del cliente | `"MQTT caido"` |
| Prefijo | Texto fijo que va delante de otro | Matrícula del auto | `"[ev] "` |
| Entero (`int`) | Número sin decimales | Contar sillas enteras | `2694951619` |
| `float` | Número con decimales | `3.25 kWh` | `num("3.25")` → `3.25` |
| `None` | Valor especial: "no hay nada" | Casillero vacío | `num("abc")` → `None` |
| Bit | Un `0` o un `1` | Interruptor | bit 0 del entero |
| Byte | 8 bits | Una palabra de 8 letras | `os.urandom` da 4 |
| `<<` (shift left) | Mueve bits a la izquierda; multiplica por 2 por paso | Correr sillas a la izquierda | `b[1] << 16` |
| OR (`\|`) | Enciende un bit sin tocar los demás | Dos llaves en paralelo | `0x12000000 \| 0x00340000` |
| `os.urandom(4)` | Pide 4 bytes aleatorios al sistema | Sacar 4 bolillas de un bolillero | `b'\xa0\xa1\xb2\xc3'` |
| Excepción | Aviso de error que corta el flujo | Alarma que obliga a atender | `float("abc")` → `ValueError` |
| `TypeError` | El tipo del dato es imposible | Pedirle un número a una foto | `float(None)` |
| `ValueError` | El tipo está bien pero el contenido no sirve | "abc" no es un número | `float("abc")` |
| `try` / `except` | Intenta; si falla, haz esto otro | Red de seguridad del trapecista | `num()` |
| RAM | Memoria de trabajo (264 KB en la Pico) | Mesada de la cocina | `mem_free()` |
| `gc` | Recolector de basura | Pasar el recolector por la casa | `gc.collect()` |
| Latido | Línea periódica de diagnóstico | "Sigo vivo" por radio | `mem=%d` cada 30 s |
| `%s` | Formato de texto | Rellenar un formulario con letras | `"estado=%s"` |
| `%d` | Formato de entero | Rellenar con números enteros | `"mem=%d"` |

## 4. Diagrama de flujo

```text
log("MQTT caido")
   |
   +--> print("[ev] " + "MQTT caido")
            |
            v
        consola serie:  [ev] MQTT caido


rand32()
   |
   +--> import os           (solo la primera vez)
   +--> b = os.urandom(4)   -> b'\xa0\xa1\xb2\xc3'
   +--> (b[0] << 24)        -> 0xA0000000 = 2684354560
   +--> (b[1] << 16)        -> 0x00A10000 =   10551296
   +--> (b[2] << 8)         -> 0x0000B200 =      45568
   +--> b[3]                -> 0x000000C3 =        195
   +--> OR de los cuatro    -> 0xA0A1B2C3 = 2694951619
            |
            v
   app.py: "ds8-ev01-a0a1b2c3"


num("3.25")            num(None)               num("abc")
   |                      |                       |
   +--> float("3.25")     +--> float(None)        +--> float("abc")
          |                      |  TypeError             |  ValueError
          v                      v                       v
        3.25                   None                    None


mem_free()
   |
   +--> gc.collect()        ..... libera 18 000 bytes
   +--> gc.mem_free()       ..... devuelve 41000
   |        (en CPython no existe -> -1)
   v
   latido: "mem=41000"
```

## 5. Constantes y literales

`utils.py` no define constantes propias (no hay ninguna línea `NOMBRE = valor`
a nivel de módulo). Los valores fijos están dentro de las funciones; esta tabla
los documenta porque el examen los pregunta.

| Literal | Valor | Unidad | Por qué ese valor | Qué pasa si se cambia |
|---|---|---|---|---|
| `"[ev] "` | 5 caracteres | texto | prefijo corto, fácil de filtrar con `grep` | los filtros del monitor serie dejan de encontrarlo |
| `4` de `os.urandom(4)` | 4 | bytes | 4 bytes = 32 bits, tamaño del `client_id` | con menos bits suben las colisiones entre nodos |
| `24` | 24 | bits | posición del byte más significativo en 32 bits | el entero deja de ser de 32 bits |
| `16` | 16 | bits | segundo byte | se pisan los bytes y el número se repite |
| `8` | 8 | bits | tercer byte | idem |
| `0` | 0 | bits | cuarto byte, sin shift | idem |
| `-1` | -1 | centinela | "no se pudo medir", distinto de "0 libre" | un 0 haría creer que la flash está llena |
| `""` / `None` | vacío | — | valor inicial de los contadores de `mem_free` | — |

Los formatos `%s` y `%d` no son constantes del módulo, pero se usan en la
cadena del latido que arma `network_runner`: `"estado=%s mqtt=%s cola=%d
irq=%d mem=%d"`.

## 6. Funciones

### Tabla resumen

| Función | Para qué | Entradas | Salidas | Quién la usa |
|---|---|---|---|---|
| `log(mensaje)` | imprimir con prefijo `[ev]` | `str` | `None` | todos los módulos |
| `rand32()` | entero aleatorio de 32 bits | — | `int` 0..4294967295 | `app.py` |
| `num(valor)` | convertir a número sin fallar | cualquier tipo | `float` o `None` | `commands.py` |
| `mem_free()` | RAM libre en bytes | — | `int` o `-1` | `network_runner`, `commands` |

### `log(mensaje)`

- **Para qué existe:** que todas las líneas del firmware lleven el mismo
  prefijo y se puedan separar de los mensajes del sistema o de otras librerías.
- **Entradas:** `mensaje` (`str`). Rango práctico: menos de 100 caracteres para
  que no se corte en la consola. Ejemplo: `"MQTT caido"`.
- **Salidas:** ninguna (`None`). El efecto es el texto en la consola.
- **Efectos secundarios:** escribe en la salida estándar (USB serie en la Pico,
  terminal en la PC). No toca pines, flash ni red.
- **Errores:** no lanza por sí misma. Si se le pasa algo que no sea texto, la
  concatenación `+` lanza `TypeError`; por eso todos los llamadores arman el
  texto antes con `%` o `json.dumps`.
- **Quién la usa:** casi todos. En `app.py`, por ejemplo:
  `log("arranque firmware %s (%s)" % (cfg.FIRMWARE_VERSION, cfg.DEVICE_ID))`.
- **Llamada real:** `log("reloj sincronizado (ntp): 2026-05-01T08:00:03")`

### `rand32()`

- **Para qué existe:** dar un sufijo aleatorio al `client_id` de MQTT. El
  protocolo exige que dos clientes no compartan identificador; si coinciden, el
  broker expulsa al primero. Con 32 bits aleatorios, la probabilidad de choque
  es 1 en 4 294 967 296 por par de nodos.
- **Entradas:** ninguna.
- **Salidas:** `int` entre 0 y 4 294 967 295 (2³² − 1). Ejemplo:
  `2694951619` = `0xA0A1B2C3`.
- **Efectos secundarios:** importa `os` la primera vez (queda cacheado) y
  consume entropía del sistema. No toca pines ni flash.
- **Errores:** no captura. Si el sistema no puede entregar bytes aleatorios,
  la excepción sube y `main.py` la trata como fallo fatal: relé abierto y
  reinicio.
- **Quién la usa:** `app.py`, al construir el cliente:
  `client_id="ds8-%s-%08x" % (cfg.DEVICE_ID, rand32())`.
- **Llamada real:** `rand32()` → `2694951619` → `"ds8-ev01-a0a1b2c3"`.
- **El cálculo, bit a bit:** de `b'\xa0\xa1\xb2\xc3'` se arma un entero de 32
  bits colocando cada byte en su sitio con `<<` y uniéndolos con `|`:

  ```text
  b[0] = 0xA0 = 160
  160 << 24 = 0xA0000000 = 2684354560   (bits 24..31)
  b[1] = 0xA1 = 161
  161 << 16 = 0x00A10000 =   10551296   (bits 16..23)
  b[2] = 0xB2 = 178
  178 << 8  = 0x0000B200 =      45568   (bits 8..15)
  b[3] = 0xC3 = 195                     (bits 0..7)
  ---------------------------------------------------
  OR total  = 0xA0A1B2C3 = 2694951619
  ```

### `num(valor)`

- **Para qué existe:** blindar al nodo contra argumentos de la nube. El comando
  `set_limit` llega como JSON y sus valores pueden ser texto (`"6.0"`), número
  (`6`), nulo o basura (`"abc"`); `num()` acepta los dos primeros y convierte
  el resto en `None`, que el comando interpreta como "inválido".
- **Entradas:** cualquier valor. Ejemplos: `"3.25"`, `6`, `7.4`, `None`,
  `"abc"`.
- **Salidas:** `float` o `None`. Ejemplos: `"3.25"`→`3.25`, `6`→`6.0`,
  `None`→`None`, `"abc"`→`None`.
- **Efectos secundarios:** ninguno; es una función pura.
- **Errores:** no lanza nunca. Atrapa `TypeError` (tipo imposible, como `None`
  o una lista) y `ValueError` (texto no numérico, como `"abc"`).
- **Quién la usa:** `commands.py`, por ejemplo `kw = num(args.get("kw"))` y
  luego `if kw is None: rechazar`.
- **Llamada real:** `num("3.25")` → `3.25`.

### `mem_free()`

- **Para qué existe:** dar una cifra de RAM libre para el diagnóstico. En la
  Pico, quedarse sin RAM reinicia el nodo; ver la tendencia en el latido avisa
  antes de que pase.
- **Entradas:** ninguna.
- **Salidas:** `int` ≥ 0 con bytes libres (ejemplo `41000`) o `-1` si no se
  puede medir.
- **Efectos secundarios:** ejecuta `gc.collect()`, que recorre la memoria y
  libera objetos sin referencias. Tarda unos milisegundos y puede fragmentar la
  RAM; por eso se llama cada 30 s (latido) y no en cada muestra.
- **Errores:** no lanza. En CPython (pruebas en la PC) `gc.mem_free()` no
  existe y lanza `AttributeError`; se traduce a `-1`.
- **Quién la usa:** `network_runner.heartbeat()` en el campo `mem=%d` y
  `commands.py` en la respuesta al comando `ping` (campo `"free"`).
- **Llamada real:** `mem_free()` → `41000`.

## 7. Hardware y protocolos

Aunque no toca pines, `utils.py` conversa con tres piezas del sistema:

| Pieza | Qué aporta | Dónde se nota |
|---|---|---|
| Consola USB serie | Canal de texto a 115 200 baudios | `log()` y el prefijo `[ev]` |
| Generador de entropía del RP2040 | Ruido físico para `os.urandom` | `rand32()` y el `client_id` |
| Recolector de basura | Libera RAM y reporta bytes libres | `gc.collect()` / `gc.mem_free()` |

Detalle del `client_id` MQTT: el protocolo 3.1.1 permite hasta 23 caracteres.
El proyecto usa `ds8-ev01-a0a1b2c3`, que son 17. Con `%08x` el sufijo siempre
ocupa 8 dígitos hexadecimales, aunque el número sea chico (`0x0000001a`).

## 8. Errores y casos límite

| Caso | Qué ocurre | Cómo se recupera |
|---|---|---|
| `log(None)` | `TypeError` al concatenar | no se llama así; se arma el texto antes |
| `num(None)` | `TypeError` atrapado | devuelve `None`; el comando se rechaza |
| `num("")` | `ValueError` atrapado | devuelve `None` |
| `num("1e3")` | se acepta | devuelve `1000.0` (notación científica) |
| `num(True)` | se acepta | devuelve `1.0` (en Python `bool` es un entero) |
| `mem_free()` en CPython | `AttributeError` atrapado | devuelve `-1`; el latido imprime `-1` |
| `os.urandom` sin entropía | excepción no atrapada | `main.py` reinicia la placa |
| `client_id` repetido | el broker desconecta al nodo viejo | reinicio con otro sufijo aleatorio |
| `gc.collect()` lento | el latido tarda unos ms | no afecta el control (otra tarea) |
| RAM muy baja | `mem_free()` devuelve poco (ej. 3000) | señal de alarma: revisar colas y tareas |

## 9. Ejemplo narrado

Son las 08:00:03 y la App acaba de construir el cliente MQTT.

1. `app.py` ejecuta `rand32()`. `os.urandom(4)` devuelve `b'\xa0\xa1\xb2\xc3'`.
2. Los shifts arman `0xA0A1B2C3` = **2 694 951 619**.
3. El formato `%08x` lo imprime como `a0a1b2c3` y el `client_id` queda
   `ds8-ev01-a0a1b2c3`.
4. El broker acepta la conexión (CONNACK código 0) porque ese identificador no
   está en uso.
5. A los 30 s, `heartbeat()` llama `mem_free()`: `gc.collect()` libera
   18 000 bytes y `gc.mem_free()` devuelve **41 000**. La línea sale:
   `[ev] latido estado=CHARGING mqtt=True cola=0 irq=7 mem=41000`.
6. Llega un comando `set_limit` con `{"kw": "6.0"}`. `commands.py` hace
   `num("6.0")` → `6.0`, comprueba el rango y aplica el límite.
7. Si el mismo comando llegara con `{"kw": "seis"}`, `num()` devolvería `None`,
   el comando respondería `invalid_args` y el límite seguiría en 9.0 kW.

## 10. Preguntas frecuentes

**¿Por qué no usar `print` directamente?**
Porque cada módulo repetiría el prefijo y alcanzaría con olvidarlo en uno para
que el filtro del monitor serie deje de funcionar.

**¿`rand32()` es seguro para criptografía?**
No se usa para eso. Solo evita colisiones de `client_id`. `os.urandom` sí es
impredecible, pero el número se publica en el tópico y no protege nada.

**¿Por qué `num()` devuelve `float` y no `int`?**
Porque los límites de potencia son decimales (`6.0`, `7.4`). Un `int` perdería
los decimales; quien necesite enteros hace `int(num(x))`, como en `history`.

**¿Qué significa `mem=%d` con `-1`?**
Que la plataforma no supo medir la RAM (por ejemplo, en las pruebas con
CPython). En la Pico siempre da un número positivo.

**¿`gc.collect()` no es peligroso en medio de una tarea?**
No: asyncio ejecuta las tareas de a una, así que el recolector corre entre
`await`, nunca a mitad de una escritura de flash.

**¿Por qué `utils` importa solo `gc`?**
Porque `os` se importa dentro de `rand32()`: así el arranque no paga su carga y
solo se hace cuando se construye el cliente MQTT.
