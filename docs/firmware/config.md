# Módulo `config.py` — el tablero de ajustes del nodo

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí, con analogía y un valor real del proyecto.
> Archivo comentado: [`firmware/config.py`](../../firmware/config.py)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Constantes](#5-constantes)
6. [Función `const()`](#6-función-const)
7. [Ramas y decisiones](#7-ramas-y-decisiones)
8. [Errores y casos límite](#8-errores-y-casos-límite)
9. [Ejemplo narrado](#9-ejemplo-narrado)
10. [Preguntas frecuentes](#10-preguntas-frecuentes)

---

## 1. Qué problema resuelve

El firmware tiene 17 archivos. Si el número del pin del relé (`2`), la
dirección del LCD (`0x27`) o el tiempo entre muestras (`1000 ms`) estuvieran
escritos en cada archivo, cambiar un cable obligaría a editar media docena de
lugares y sería fácil olvidar uno.

`config.py` es el **único** archivo con esos valores. Los demás módulos lo
importan (`import config as cfg`) y leen `cfg.PIN_RELAY`, `cfg.LCD_ADDR`, etc.

- **Qué recibe:** nada. Es una lista de valores.
- **Qué devuelve:** cada valor cuando otro módulo lo pide.
- **Quién lo llama:** todos: `main`, `app`, `sensors`, `actuators`, `lcd_i2c`,
  `storage`, `clock`, `net`, `mqtt_client`, `inputs`, `control`, `commands`,
  `network_runner`, `microgrid`, `utils`, `tasks`.
- **Qué pasa si falla:** si el archivo no importa (error de sintaxis) o un valor
  tiene un tipo imposible, el nodo no arranca; `main.py` abre el relé y
  reinicia. Si un valor es *válido pero equivocado* (por ejemplo, otro pin), el
  nodo arranca y falla el hardware concreto: el LCD "no encontrado", el relé que
  no cierra, el servo que no gira.

## 2. Analogía cotidiana

Es la **caja de fusibles rotulada** de una casa. Cada interruptor tiene su
etiqueta ("heladera", "luces") y, si cambias una etiqueta, no hay que recablear
la casa. También es el **menú de configuración** de un televisor: idioma,
brillo y canales están en un solo lugar, no repartidos por dentro del aparato.

## 3. Glosario

| Término | Definición | Analogía | Ejemplo |
|---|---|---|---|
| Variable | Caja con nombre cuyo valor puede cambiar | Pizarra con un número | `self.tick` |
| Constante | Caja cuyo valor no debe cambiar | Número grabado en metal | `PIN_RELAY = 2` |
| `const()` | Marca un valor como constante de compilación | Grabar el número en el chip | `const(2)` |
| Módulo | Archivo `.py` con código | Caja de herramientas | `config.py` |
| `import` | Traer un módulo | Pedir la caja prestada | `import config as cfg` |
| RAM | Memoria de trabajo (264 KB en la Pico) | Mesada de la cocina | se ahorra con `const()` |
| Pin / GPIO | Patita programable del chip | Tomacorriente | `GP2` = relé |
| Voltaje (V) | "Fuerza" eléctrica | Presión del agua | 3.3 V en los pines |
| Corriente (A) | Electrones que circulan | Caudal de agua | 32 A del cargador |
| Potencia (kW) | Energía por segundo | Velocidad de llenado | 7.4 kW |
| Energía (kWh) | Potencia durante una hora | Agua acumulada | 3.25 kWh |
| ADC | Traduce voltaje a número | Balanza de voltajes | LDR en GP26 |
| PWM | Pulsos que simulan voltaje medio | Abrir/cerrar la canilla rápido | servo, LED, buzzer |
| I2C | Bus de 2 cables con direcciones | Intercomunicador | LCD en `0x27` |
| Hexadecimal | Base 16 (`0x…`) | Taquigrafía de 4 bits | `0x27` = 39 |
| Byte / bit / nibble | 8 / 1 / 4 bits | Palabra / letra / media palabra | `0x41` = `'A'` |
| Tópico MQTT | Canal con nombre | Casillero de correo | `ds8/evcharge/ev01/telemetry` |
| Broker | Oficina que reparte mensajes | Central de correos | `broker.hivemq.com` |
| QoS | Calidad de entrega (0 o 1) | Carta simple o con acuse | eventos usan QoS 1 |
| NTP | Protocolo de hora por Internet | Reloj atómico por teléfono | `pool.ntp.org` |
| UTC | Hora universal sin zona | Meridiano de Greenwich | Bogotá = UTC-5 |
| Flash | Memoria que conserva datos sin luz | Cuaderno | `/data/estado.json` |
| CSV | Texto con valores separados por comas | Planilla simple | `lecturas.csv` |
| JSON | Texto con llaves y valores | Ficha con campos | `{"state": "CHARGING"}` |
| FSM | Máquina de estados | Semáforo con reglas | `AVAILABLE → CHARGING` |
| ms / s / µs | 1/1000 s / 1 s / 1/1 000 000 s | Parpadeo / segundo / instante | `SAMPLE_MS = 1000` |

## 4. Diagrama de flujo

```text
config.py  (valores únicos)
   |
   +--> main.py ....... WIFI_SSID, WIFI_PASSWORD, PIN_RELAY
   +--> app.py ........ DEVICE_ID, MQTT_*, T_*, PIN_*
   +--> sensors.py .... PIN_DHT, PIN_LDR, PIN_POT, PIN_TRIG/ECHO, ADC_MAX
   +--> actuators.py .. PIN_RELAY, PIN_SERVO, PIN_RGB_*, PIN_BUZZER, LCD_*
   +--> lcd_i2c.py .... LCD_ADDR, LCD_COLS, LCD_ROWS, LCD_RS/EN/BL
   +--> storage.py .... DATA_DIR, DATA_*, LOG_MAX_BYTES, QUEUE_MAX_LINES
   +--> clock.py ...... NTP_HOST, NTP_HOST_ALT, HTTP_TIME_HOST
   +--> net.py ........ WIFI_*, WIFI_STATUS_POLL_S
   +--> mqtt_client.py  MQTT_*, T_CMD
   +--> microgrid.py .. PV_MAX_KW, GRID_LIMIT_KW, CHARGER_*, TEMP_*
   +--> control.py .... SAMPLE_MS, TELEMETRY_S, LOG_S, LCD_PAGE_TICKS
   +--> network_runner  MQTT_RETRY_*, HEARTBEAT_S
```

Cambiar un valor aquí cambia el comportamiento de **todos** los módulos a la
vez, que es justamente lo que se busca.

## 5. Constantes

### 5.1 Identidad del dispositivo

| Constante | Valor | Unidad | Por qué ese valor / rango | Si se cambia |
|---|---|---|---|---|
| `FIRMWARE_VERSION` | `"1.0.0"` | — | primera versión estable | la nube y el panel muestran otra versión |
| `DEVICE_ID` | `"ev01"` | — | nombre corto; va en los tópicos, sin `/` | el backend deja de reconocer el nodo |
| `PROTOCOL_VERSION` | `1` | — | contrato de mensajes que hablan backend y firmware | si no coincide, el backend rechaza los JSON |

### 5.2 WiFi

| Constante | Valor | Unidad | Por qué ese valor / rango | Si se cambia |
|---|---|---|---|---|
| `WIFI_SSID` | `"Wokwi-GUEST"` | — | red virtual del simulador (1..32 caracteres) | sin Internet; el nodo sigue en local |
| `WIFI_PASSWORD` | `""` | — | red abierta (0..64 caracteres) | si es incorrecta, no conecta |
| `WIFI_TIMEOUT_S` | `45` | s | cubre el arranque lento del simulador | muy bajo: reconexiones constantes |
| `WIFI_CONNECT_POLL_S` | `0.5` | s | consulta cada medio segundo, sin saturar | más consultas o más lentitud |
| `WIFI_STATUS_POLL_S` | `0.25` | s | 4 consultas/s para detectar la caída | muy bajo: CPU de más |
| `WIFI_BLOCK_TIMEOUT_S` | `30` | s | tope de la conexión inicial bloqueante | un WiFi muerto congelaría el arranque |

### 5.3 Broker MQTT

| Constante | Valor | Unidad | Por qué ese valor / rango | Si se cambia |
|---|---|---|---|---|
| `MQTT_HOST` | `"broker.hivemq.com"` | — | broker público de pruebas | sin broker, el nodo guarda en cola |
| `MQTT_PORT` | `1883` | puerto | MQTT sin cifrar (8883 = TLS) | puerto equivocado: no conecta |
| `MQTT_USER` | `""` | — | el broker público no pide usuario | si el broker exige y falta, rechaza |
| `MQTT_PASSWORD` | `""` | — | idem | idem |
| `MQTT_KEEPALIVE_S` | `30` | s | latido cada 30 s; detecta caída en < 1 min | 0 desactiva el latido |
| `MQTT_CONNECT_TIMEOUT_S` | `10` | s | tolera la latencia del simulador | muy bajo: falsos timeouts |
| `MQTT_ACK_TIMEOUT_S` | `5.0` | s | espera del PUBACK/SUBACK | muy bajo: reintentos innecesarios |
| `MQTT_RETRY_MIN_S` | `2` | s | primer backoff | reconexión demasiado agresiva |
| `MQTT_RETRY_MAX_S` | `60` | s | tope del backoff | esperas eternas entre intentos |
| `MQTT_KEEPALIVE_FAIL` | `3` | PINGREQ | 3 latidos sin respuesta = caído | 1 corta por un pico de latencia |
| `MQTT_CONNECT_ATTEMPTS` | `5` | intentos | antes de pausar y recomenzar | más intentos: arranque más lento |
| `MQTT_RETRY_PAUSE_S` | `5` | s | pausa al agotar los intentos | más pausa: más tiempo offline |

### 5.4 Tópicos MQTT

| Constante | Valor | Unidad | Por qué ese valor | Si se cambia |
|---|---|---|---|---|
| `TOPIC_PREFIX` | `"ds8/evcharge"` | — | raíz del proyecto; sin `#`, `+` ni `/` final | todos los tópicos cambian |
| `T_TELEMETRY` | `…/telemetry` | — | telemetría periódica, QoS 0 | el backend no recibe potencias |
| `T_EVENTS` | `…/events` | — | eventos de dominio, QoS 1 | se pierden eventos críticos |
| `T_STATUS` | `…/status` | — | retenido + Last Will (online/offline) | el panel no sabe si el nodo vive |
| `T_ACK` | `…/ack` | — | respuesta a cada comando | el panel no confirma comandos |
| `T_HISTORY` | `…/history` | — | respuesta al comando `history` | no se puede pedir historial |
| `T_CMD` | `…/cmd` | — | único tópico al que el nodo se suscribe | no llegan comandos |

### 5.5 Reloj

| Constante | Valor | Unidad | Por qué ese valor | Si se cambia |
|---|---|---|---|---|
| `NTP_HOST` | `"pool.ntp.org"` | — | servidores NTP públicos | el reloj no sincroniza por NTP |
| `NTP_HOST_ALT` | `"time.google.com"` | — | segundo intento | idem |
| `HTTP_TIME_HOST` | `"www.google.com"` | — | respaldo por cabecera `Date` | idem |
| `HTTP_TIME_TIMEOUT_S` | `8` | s | tolera la latencia del simulador | el respaldo falla por timeout |

### 5.6 Pines

| Constante | Valor | Unidad | Por qué ese pin / rango | Si se cambia |
|---|---|---|---|---|
| `PIN_DHT` | `28` | GPIO | GP28 libre, digital | el DHT22 no responde |
| `PIN_LDR` | `26` | GPIO | GP26 = ADC0 | lectura solar errónea |
| `PIN_POT` | `27` | GPIO | GP27 = ADC1 | demanda errónea |
| `PIN_TRIG` | `17` | GPIO | salida del HC-SR04 | el sensor no dispara |
| `PIN_ECHO` | `16` | GPIO | entrada del HC-SR04 (5 V → divisor) | sin distancia |
| `PIN_BTN_ESTOP` | `19` | GPIO | entrada con pull-up, IRQ | la parada de emergencia no funciona |
| `PIN_BTN_SESSION` | `18` | GPIO | entrada con pull-up, IRQ | no se inicia/termina sesión |
| `PIN_RELAY` | `2` | GPIO | salida del contactor | **peligro**: no se corta la potencia |
| `PIN_SERVO` | `3` | GPIO | PWM 50 Hz | el conector no traba |
| `PIN_RGB_R` | `22` | GPIO | PWM, rojo | color equivocado |
| `PIN_RGB_G` | `21` | GPIO | PWM, verde | color equivocado |
| `PIN_RGB_B` | `20` | GPIO | PWM, azul | color equivocado |
| `PIN_BUZZER` | `6` | GPIO | PWM | sin avisos sonoros |
| `PIN_I2C_SDA` | `4` | GPIO | I2C0 datos | LCD "no encontrado" |
| `PIN_I2C_SCL` | `5` | GPIO | I2C0 reloj | LCD "no encontrado" |
| `LCD_ADDR` | `0x27` = 39 | dirección I2C 7 bits | dirección de fábrica del PCF8574 | el LCD no responde |

### 5.7 Modelo de la microrred

| Constante | Valor | Unidad | Rango y por qué | Si se cambia |
|---|---|---|---|---|
| `PV_MAX_KW` | `6.0` | kW | 0.5..50; paneles pequeños | el balance solar miente |
| `LOAD_MAX_KW` | `10.0` | kW | 1..100; edificio del proyecto | cambia la escala del potenciómetro |
| `GRID_LIMIT_KW` | `9.0` | kW | 1..50; potencia contratada | más carga o breaker disparado |
| `CHARGER_MAX_KW` | `7.4` | kW | 32 A × 230 V | riesgo de recalentar el cableado |
| `CHARGER_MIN_KW` | `1.4` | kW | 6 A × 230 V (IEC 61851) | por debajo, el auto no carga |
| `TEMP_DERATE_C` | `40.0` | °C | 30..60; protege el cargador | se protege antes o se arriesga |
| `TEMP_FAULT_C` | `55.0` | °C | 45..80; debe superar al derate | cortes por temperatura |
| `VEHICLE_DIST_CM` | `60.0` | cm | 10..200 | falsos positivos o autos no detectados |
| `TARIFF_PER_KWH` | `0.18` | USD/kWh | 0.01..2.00 | cambia el costo mostrado |
| `DEFAULT_MODE` | `"normal"` | — | `eco`, `normal`, `fast` | otro modo inicial |

### 5.8 Tiempos del bucle

| Constante | Valor | Unidad | Rango y por qué | Si se cambia |
|---|---|---|---|---|
| `SAMPLE_MS` | `1000` | ms | 200..5000; una muestra/s | CPU saturada o reacción lenta |
| `TELEMETRY_S` | `5` | s | 1..300 | más tráfico y RAM |
| `LOG_S` | `10` | s | 1..3600 | la flash rota antes |
| `DHT_MIN_S` | `2` | s | el DHT22 no admite más | lecturas con error |
| `DEBOUNCE_MS` | `250` | ms | 50..1000; antirrebote | un toque cuenta doble o cuesta |
| `HEARTBEAT_S` | `30` | s | 5..300; solo diagnóstico | más o menos líneas de log |

### 5.9 Hardware

| Constante | Valor | Unidad | Por qué ese valor | Si se cambia |
|---|---|---|---|---|
| `ADC_MAX` | `65535` | cuentas | ADC de 16 bits de MicroPython | todas las conversiones a kW fallan |
| `I2C_FREQ_HZ` | `100000` | Hz | 100 kHz, modo estándar | errores de I2C con cables largos |
| `MS_PER_S` | `1000` | ms/s | conversión fija | los tiempos se desescalan |
| `PWM_8BIT_SCALE` | `257` | factor | 255 × 257 = 65535 | el LED pierde la escala |
| `LCD_PAGE_TICKS` | `4` | ciclos | 4 s por página | el texto cambia ilegible |
| `SONAR_TIMEOUT_US` | `30000` | µs | ~5 m de alcance | ecos lejanos o espera eterna |
| `SONAR_CM_DIVISOR` | `58.0` | µs/cm | ida y vuelta del sonido | distancias mal calculadas |
| `SONAR_SETTLE_US` | `2` | µs | reposo antes del pulso | medición inestable |
| `SONAR_TRIG_US` | `10` | µs | mínimo del datasheet | el sensor no dispara |
| `SERVO_FREQ_HZ` | `50` | Hz | período de 20 ms del SG90 | el servo vibra |
| `SERVO_MIN_US` | `500` | µs | pulso para 0° | el servo fuerza el mecanismo |
| `SERVO_MAX_US` | `2500` | µs | pulso para 180° | idem |
| `SERVO_PERIOD_US` | `20000` | µs | 1/50 Hz | el duty se calcula mal |
| `SERVO_LOCK_DEG` | `90` | ° | conector trabado | la sesión arranca suelta |
| `SERVO_UNLOCK_DEG` | `0` | ° | conector libre | idem |
| `RGB_PWM_FREQ_HZ` | `1000` | Hz | sin parpadeo visible | parpadeo o zumbido |
| `LED_BLINK_MS` | `250` | ms | 2 parpadeos/s | parpadeo nervioso o lento |
| `BUZZER_DUTY` | `32768` | cuentas | 50 % de 65535 | casi no suena |
| `BUZZER_FREQ` | `1800` | Hz | tono alto de sirena | sirena más aguda o grave |
| `BUZZER_FREQ_ALT` | `1200` | Hz | tono bajo de sirena | idem |
| `BUZZER_SIREN_MS` | `300` | ms | duración de cada tono | sirena más corta o larga |
| `BUZZER_POLL_MS` | `200` | ms | revisión en silencio | arranque lento o más CPU |
| `LCD_BOOT_MS` | `50` | ms | arranque del HD44780 | el LCD muestra basura |
| `LCD_CMD_MS` | `2` | ms | `clear` y `home` lentos | comandos perdidos |
| `LCD_NIBBLE_MS` | `5` | ms | entre los tres `0x30` | inicialización fallida |
| `LCD_RS` | `0x01` = 1 | bit | P0: comando/dato | el LCD interpreta mal |
| `LCD_EN` | `0x04` = 4 | bit | P2: pulso de copia | no se escribe nada |
| `LCD_BL` | `0x08` = 8 | bit | P3: luz de fondo | pantalla a oscuras |
| `LCD_COLS` | `16` | columnas | LCD del proyecto | texto cortado |
| `LCD_ROWS` | `2` | filas | LCD del proyecto | `IndexError` en la fila 1 |

### 5.10 Tonos

| Constante | Valor | Unidad | Por qué ese valor | Si se cambia |
|---|---|---|---|---|
| `BEEP_START_HZ` | `2400` | Hz | pitido agudo de arranque | el piezo puede no responder |
| `BEEP_START_MS` | `80` | ms | pitido corto | pitidos largos |
| `BEEP_START_N` | `2` | veces | dos pitidos al cargar | más o menos avisos |
| `BEEP_STOP_HZ` | `1500` | Hz | tono de fin de sesión | aviso distinto |
| `BEEP_STOP_MS` | `150` | ms | duración media | idem |
| `BEEP_OK_HZ` | `2000` | Hz | confirmación | idem |
| `BEEP_OK_MS` | `100` | ms | confirmación corta | idem |
| `BEEP_DENIED_HZ` | `600` | Hz | rechazo grave | idem |
| `BEEP_DENIED_MS` | `300` | ms | rechazo largo | idem |

### 5.11 Almacenamiento

| Constante | Valor | Unidad | Por qué ese valor | Si se cambia |
|---|---|---|---|---|
| `DATA_DIR` | `"/data"` | ruta | carpeta de datos en la flash | hay que crear la carpeta |
| `LOG_MAX_BYTES` | `24 * 1024` = 24576 | bytes | 24 KiB antes de rotar | la flash se llena antes |
| `QUEUE_MAX_LINES` | `200` | líneas | mensajes offline | se descarta telemetría |
| `LOG_KEEP_LINES` | `100` | líneas | se conservan al recortar eventos | se pierde historia |
| `DATA_CSV` | `"lecturas.csv"` | — | CSV actual | el backend busca otro nombre |
| `DATA_CSV_OLD` | `"lecturas.1.csv"` | — | CSV rotado | idem |
| `DATA_EVENTS` | `"eventos.jsonl"` | — | eventos, un JSON por línea | idem |
| `DATA_QUEUE` | `"pendientes.jsonl"` | — | cola store-and-forward | idem |
| `DATA_STATE` | `"estado.json"` | — | contadores persistentes | idem |
| `CSV_HEADER` | 12 columnas | — | nombres y unidades del CSV | el CSV queda sin cabecera |

## 6. Función `const()`

- **Para qué existe:** decirle a MicroPython "este valor no cambia; reemplázalo
  por el número al compilar". Así no se crea una variable global en RAM ni se
  busca el nombre cada vez.
- **Entradas:** un valor (texto, entero o flotante). Ejemplo: `const(1883)`.
- **Salidas:** el mismo valor.
- **Efectos secundarios:** en la Pico, ninguno en tiempo de ejecución; el
  nombre desaparece del código compilado.
- **Errores:** ninguno propio. Si `micropython` no existe (CPython), el
  `except ImportError` define una versión de relleno.
- **Quién la usa:** todo `config.py` y también `microgrid.py` no (usa valores
  directos); es la base de la configuración.
- **Llamada real:** `MQTT_PORT = const(1883)`.

## 7. Ramas y decisiones

| Línea | Rama | Por qué |
|---|---|---|
| `try:` + `from micropython import const` | intenta la versión de la placa | en MicroPython `const` existe y ahorra RAM |
| `except ImportError:` | versión de escritorio | permite correr `pytest` en la PC |
| `def const(valor): return valor` | relleno | mismo comportamiento, sin compilación |

## 8. Errores y casos límite

| Caso | Qué ocurre | Recuperación |
|---|---|---|
| `config.py` con error de sintaxis | ningún módulo importa | `main.py` no arranca |
| `PIN_*` repetido | dos periféricos pelean por un pin | revisar contra `docs/circuito.md` |
| `MQTT_PORT` no numérico | `socket` lanza error | `network_runner` reintenta |
| `GRID_LIMIT_KW` < `CHARGER_MIN_KW` | el cargador nunca pasa de PAUSED | subir el límite |
| `TEMP_FAULT_C` ≤ `TEMP_DERATE_C` | FAULT antes de derratear | corregir los umbrales |
| `LCD_ADDR` equivocada | `i2c.scan()` no la encuentra | cambiar a `0x3F` |
| `DEVICE_ID` con `/` | tópicos inválidos | usar solo letras y números |
| `LOG_MAX_BYTES` muy chico | rotación constante | subir a 24 KiB |

## 9. Ejemplo narrado

Un alumno cambia el buzzer de `GP6` a `GP7`:

1. Edita **una** línea: `PIN_BUZZER = const(7)`.
2. Mueve el cable en el breadboard de GP6 a GP7.
3. `actuators.Buzzer.__init__` recibe `cfg.PIN_BUZZER` = 7 y crea
   `PWM(Pin(7))`. Nadie más cambió.
4. Al arrancar, `app.py` hace `Buzzer(cfg.PIN_BUZZER)`: el pitido de inicio
   (`2400 Hz`, `80 ms`, 2 veces) sale por GP7.
5. Si se olvida de mover el cable, el PWM se genera en GP7 pero el buzzer sigue
   en GP6: no suena. El firmware no puede detectarlo; el síntoma es silencio.

Otro caso: `set_limit` con `kw=6.0` cambia `self.settings.grid_limit_kw`, no
`config.py`. Por eso el cambio se guarda en `estado.json` y sobrevive al
reinicio, mientras que `config.py` sigue teniendo el valor de fábrica `9.0`.

## 10. Preguntas frecuentes

**¿Por qué no usar un archivo `.json` de configuración?**
Porque leerlo y parsearlo cuesta RAM y código. `config.py` se compila con el
firmware y `const()` lo deja casi gratis.

**¿`const()` realmente ahorra RAM?**
Sí: MicroPython sustituye el nombre por el valor en el *bytecode*; no queda una
entrada en el diccionario de globales.

**¿Por qué los flotantes no llevan `const()`?**
Porque en este proyecto se decidió dejarlos como constantes normales: el ahorro
es mínimo y así se evitan diferencias entre MicroPython y CPython.

**¿Puedo cambiar `SAMPLE_MS` a 100 ms?**
Se puede, pero el DHT22 no acepta lecturas tan seguidas y el CPU se satura. El
mínimo práctico es 200 ms.

**¿Dónde se cambian los ajustes en caliente?**
Con los comandos `set_mode`, `set_limit` y `demand_response`; se guardan en
`/data/estado.json` y se restauran al arrancar. `config.py` solo tiene los
valores de fábrica.
