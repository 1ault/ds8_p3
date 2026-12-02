# Documentación del firmware — EV SmartCharge (Raspberry Pi Pico W)

Esta carpeta explica, **módulo por módulo**, el firmware que corre en la Pico W.
Está escrita para alguien que **nunca ha programado**: cada término técnico se
define la primera vez que aparece, se compara con algo de la vida diaria y se
ilustra con un valor real del proyecto.

- Código fuente: [`firmware/`](../../firmware/)
- Documentación general del proyecto: [`docs/README.md`](../README.md)
- Arquitectura y decisiones: [`docs/arquitectura.md`](../arquitectura.md)
- LCD a fondo (bits y hexadecimal): [`docs/lcd_i2c.md`](../lcd_i2c.md)
- Formatos `%s`, `%d`, `%.2f`, `%02X`: [`docs/format_specifiers.md`](../format_specifiers.md)
- Pruebas: [`docs/pruebas.md`](../pruebas.md)

## Índice de módulos

| # | Módulo | Qué hace en una frase | Documento |
|---|---|---|---|
| 1 | `main.py` | Enciende el nodo y deja el relé abierto si algo falla | [main.md](main.md) |
| 2 | `config.py` | Único lugar con pines, tiempos, tópicos y límites | [config.md](config.md) |
| 3 | `microgrid.py` | Decide cuánta potencia entregar y en qué estado está | [microgrid.md](microgrid.md) |
| 4 | `sensors.py` | Lee LDR, potenciómetro, DHT22 y HC-SR04 | [sensors.md](sensors.md) |
| 5 | `actuators.py` | Maneja relé, servo, LED RGB, buzzer y LCD | [actuators.md](actuators.md) |
| 6 | `lcd_i2c.py` | Driver del LCD 16×2 sobre PCF8574 | [lcd_i2c.md](lcd_i2c.md) |
| 7 | `control.py` | Ciclo de 1 s: sensores → FSM → actuadores → LCD | [control.md](control.md) |
| 8 | `inputs.py` | Pulsadores de emergencia y sesión (ISR + antirrebote) | [inputs.md](inputs.md) |
| 9 | `commands.py` | Comandos MQTT: validación, ejecución y ACK | [commands.md](commands.md) |
| 10 | `app.py` | Ensambla todo y publica telemetría y eventos | [app.md](app.md) |
| 11 | `storage.py` | CSV, eventos, cola offline y estado atómico en flash | [storage.md](storage.md) |
| 12 | `clock.py` | Hora por NTP/HTTP y marcas ISO-8601 | [clock.md](clock.md) |
| 13 | `net.py` | WiFi con reintentos y consulta de estado | [net.md](net.md) |
| 14 | `mqtt_client.py` | Cliente MQTT 3.1.1 propio, byte a byte | [mqtt_client.md](mqtt_client.md) |
| 15 | `network_runner.py` | WiFi + reloj + MQTT + cola + latido | [network_runner.md](network_runner.md) |
| 16 | `tasks.py` | Tareas de fondo con errores registrados | [tasks.md](tasks.md) |
| 17 | `utils.py` | `log`, `rand32`, `num`, `mem_free` | [utils.md](utils.md) |
| — | Cobertura y verificación | 100 % de símbolos y ramas documentados | [verificacion.md](verificacion.md) |

## Orden de lectura recomendado

Para entender el sistema de arriba hacia abajo (y de lo simple a lo complejo):

1. **`main.py`** — el interruptor de encendido. Da el mapa general.
2. **`config.py`** — el tablero de ajustes. Explica pines, unidades y límites.
3. **`microgrid.py`** — el cerebro eléctrico: balance de potencia y FSM.
4. **`sensors.py`** y **`actuators.py`** — los sentidos y los músculos.
5. **`lcd_i2c.py`** — cómo se escribe en la pantalla (bits y pulsos).
6. **`control.py`** — el latido de 1 segundo que une todo lo anterior.
7. **`inputs.py`** — los botones y las interrupciones.
8. **`commands.py`** — las órdenes que llegan de la nube.
9. **`app.py`** — el ensamblaje y la publicación de datos.
10. **`storage.py`**, **`clock.py`**, **`net.py`**, **`mqtt_client.py`**,
    **`network_runner.py`**, **`tasks.py`**, **`utils.py`** — la infraestructura.

Si solo tienes 15 minutos, lee `main.md`, `config.md` y `microgrid.md`.

## Temas transversales explicados

Estos conceptos aparecen en varios módulos. Aquí va la explicación corta; cada
documento de módulo la amplía con el código concreto.

### Módulo, `import`, función, clase y objeto

- **Módulo:** un archivo `.py`. Es una caja de herramientas: `microgrid.py`
  guarda las cuentas de potencia.
- **`import`:** pedir prestada esa caja. `import config as cfg` trae
  `config.py` y lo apoda `cfg` para escribir menos.
- **Función:** una receta con nombre. `clamp(12, 0, 10)` devuelve `10`.
- **Clase:** un molde que agrupa datos y funciones. `ChargePoint` es el molde
  del punto de carga.
- **Objeto:** una cosa concreta hecha con ese molde. `App()` es el nodo real que
  se está ejecutando.

Analogía: la clase es el plano de una casa; el objeto es la casa construida; el
módulo es la carpeta del arquitecto; el `import` es pedir la carpeta.

### `__name__ == "__main__"`

Cada archivo tiene una etiqueta interna `__name__`. Vale `"__main__"` si el
archivo se ejecuta directamente (Play en Wokwi) y `"main"` si otro archivo lo
importa. El bloque `if __name__ == "__main__": main()` hace que el nodo arranque
solo cuando `main.py` es el programa principal, y no cuando las pruebas lo
importan.

### Variable global y por qué se evita en la Pico

Una **variable global** vive fuera de toda función y cualquiera puede cambiarla.
Es cómoda, pero en la Pico W tiene dos problemas: ocupa RAM permanente y hace
difícil saber quién la modificó. Por eso el firmware pasa los datos como
parámetros (`self.app`) y usa `config.py` con `const()` para lo que no cambia.

### `const()` y el ahorro de RAM

`const(1883)` le dice a MicroPython "reemplaza este nombre por el número al
compilar". Así no queda una variable en RAM ni se busca el nombre cada vez. La
Pico tiene 264 KB de RAM: cada objeto cuenta. Analogía: grabar el número en el
metal en vez de escribirlo en una pizarra.

### Comentario `#` y por qué no ocupa RAM

Un comentario es texto para personas. El intérprete lo descarta al compilar: no
se ejecuta, no ocupa RAM y no cambia el comportamiento. Por eso toda esta
documentación va en comentarios y no en cadenas de texto.

### Byte, bit, nibble, hexadecimal y binario

- **Bit:** un 0 o un 1. Es la unidad mínima.
- **Byte:** 8 bits, valores de 0 a 255. Ejemplo: `0x41` = 65 = `'A'`.
- **Nibble:** 4 bits, la mitad de un byte. Ejemplo: los `4` y `1` de `0x41`.
- **Binario:** base 2, se escribe `0b...`. `0b0100 0001` = 65.
- **Hexadecimal:** base 16, se escribe `0x...`. Cada dígito hex son 4 bits.
  `0x27` = `2×16 + 7` = 39 = `0010 0111`.

### Operadores de bits: `&`, `|`, `<<`, `>>`, `~`

- `&` (AND): deja 1 solo si ambos lados son 1. Sirve de **máscara**:
  `0xAB & 0xF0 = 0xA0` conserva la mitad alta.
- `|` (OR): enciende bits: `0x40 | 0x01 = 0x41`.
- `<<` (shift left): mueve bits a la izquierda; con 4 multiplica por 16.
  `0x0A << 4 = 0xA0`.
- `>>` (shift right): mueve a la derecha; con 8 divide por 256. Se usa para
  sacar el byte alto de un número: `keepalive >> 8`.
- `~` (NOT): invierte todos los bits. `~0x0F` = `0xF0` en 8 bits.

En el proyecto se usan en el LCD (`b & 0xF0`), en MQTT (`tipo << 4`) y en
`rand32()` (`b[0] << 24 | ...`).

### Format specifiers `%s`, `%d`, `%.2f`, `%02X`…

Son códigos que van después de `%` en una cadena y dicen cómo mostrar un valor.
`"%s: %.2f kW" % ("PV", 4.87)` produce `PV: 4.87 kW`. El símbolo `%` entre la
cadena y los valores es el **operador de formato** (no es una división): toma la
plantilla de la izquierda y la rellena con la tupla de la derecha. Si se necesita
un `%` literal se escribe `%%`. La tabla completa está en
[`docs/format_specifiers.md`](../format_specifiers.md). Los más usados:
`%s` texto, `%d` entero, `%f` flotante con 6 decimales, `%.2f` dos decimales,
`%5.1f` ancho 5 con un decimal, `%-9s` texto alineado a la izquierda, `%02d`
entero de 2 dígitos con relleno de 0, `%03d` y `%04d` con 3 y 4 dígitos,
`%02X` hexadecimal mayúscula de 2 dígitos y `%08x` hexadecimal minúscula de 8.

### `asyncio`, event loop, tarea, `await`, `ThreadSafeFlag`, ISR, callback

- **asyncio:** permite que varias tareas avancen sin bloquearse. Analogía: un
  mozo que toma el pedido de una mesa mientras la cocina prepara otra.
- **Event loop:** el director que decide a qué tarea le toca el turno.
- **Tarea:** una corrutina lanzada a correr por su cuenta (`create_task`).
- **`await`:** "espera esto, pero deja que otros avancen mientras tanto".
- **`ThreadSafeFlag`:** bandera segura para despertar una tarea desde una
  interrupción.
- **ISR:** rutina de interrupción; código que corre cuando cambia un pin. Debe
  ser **muy corto**: solo anota el evento y despierta la tarea.
- **callback:** función que se pasa para que otro la llame más tarde. Ejemplo:
  `on_message` se ejecuta cuando llega un mensaje MQTT.
- **cola:** lista de espera. La cola offline guarda mensajes hasta que vuelve la
  red.
- **fire-and-forget:** lanzar una tarea y no esperar su resultado. Es peligroso
  porque un error se pierde; `TaskRunner` lo evita registrando la excepción.

### JSON, MQTT, tópico, QoS 0/1, ACK, Last Will, store-and-forward

- **JSON:** texto con llaves y valores. Ejemplo real:
  `{"v":1,"device":"ev01","seq":7,"pv_kw":4.87}`.
- **MQTT:** protocolo de mensajes para dispositivos. Un **broker** recibe y
  reparte; los clientes publican o se suscriben.
- **Tópico:** el "canal" con nombre, como `ds8/evcharge/ev01/telemetry`.
- **QoS 0:** se envía una vez, sin confirmación (telemetría).
- **QoS 1:** se envía hasta que llega un **ACK** (PUBACK); puede duplicarse
  (eventos y comandos).
- **Last Will:** mensaje que el broker publica solo si el nodo se desconecta sin
  avisar; aquí avisa `online: false`.
- **store-and-forward:** guardar en flash lo que no se pudo enviar y reenviarlo
  al reconectar (cola `pendientes.jsonl`).

### FSM: estado, transición, evento, snapshot

Una **FSM** (máquina de estados finitos) es un semáforo con reglas: está en un
**estado** (`AVAILABLE`, `CONNECTED`, `CHARGING`, `PAUSED`, `FAULT`), y solo
cambia por **transiciones** disparadas por **eventos** (llegó un vehículo, se
presionó el botón, subió la temperatura). Un **snapshot** es la foto del estado
en un instante, que se publica por MQTT.

### PWM, ADC, I2C, SPI, pull-up, antirrebote, timeout

- **PWM:** pulsos rápidos que simulan un voltaje intermedio. Regula el servo,
  el brillo del LED y el tono del buzzer.
- **ADC:** convierte un voltaje (0..3.3 V) en un número (0..65535). Lee el LDR y
  el potenciómetro.
- **I2C:** bus de 2 cables con direcciones; se usa para el LCD.
- **SPI:** bus de 4 cables, más rápido; **no se usa** en este proyecto.
- **pull-up:** resistencia interna que mantiene un pin en 1 cuando nadie lo
  toca; los pulsadores lo llevan a 0 al presionar.
- **antirrebote:** ignorar los rebotes mecánicos de un pulsador durante 250 ms.
- **timeout:** tiempo máximo de espera antes de declarar un fallo.

### PCF8574, HD44780, DDRAM, nibble, enable

El **HD44780** es el cerebro del LCD; la **PCF8574** es la mochila que recibe un
byte por I2C y lo reparte en 8 pines. Como el LCD se usa en modo 4 bits, cada
byte se parte en dos **nibbles**. El pulso **enable** (EN) le dice "copia esto".
La **DDRAM** es la memoria donde quedan los caracteres: fila 0 en `0x00`, fila 1
en `0x40`. Todo el detalle está en [`lcd_i2c.md`](lcd_i2c.md) y
[`docs/lcd_i2c.md`](../lcd_i2c.md).

### Firmware, backend y nube

- **Firmware:** el programa que corre dentro de la Pico W (este proyecto).
- **Backend:** el programa en una computadora o servidor que recibe los datos,
  los guarda en SQLite y expone el panel.
- **Nube:** servicios de Internet (broker MQTT, ThingSpeak) que permiten ver los
  datos desde cualquier lugar.

Analogía: el firmware es el empleado en la estación de carga; el backend es la
oficina que lleva los libros; la nube es el servicio de mensajería entre ambos.

## Estado de la documentación

- Comentarios `#` en los 17 módulos, sin docstrings.
- Un documento por módulo, con índice, diagrama, tablas, glosario, ejemplo
  narrado y preguntas frecuentes.
- Tabla de cobertura y verificación: [verificacion.md](verificacion.md).
