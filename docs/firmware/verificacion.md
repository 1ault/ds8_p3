# Cobertura y verificación de la documentación

Este documento cierra los entregables 4 y 5: la **tabla de cobertura** de los 17
módulos y el **informe de verificación** de que documentar no cambió el
comportamiento.

- Documentación general: [`README.md`](README.md)
- Código: [`firmware/`](../../firmware/)

## Índice

1. [Método](#1-método)
2. [Tabla de cobertura](#2-tabla-de-cobertura)
3. [Verificación 1: cero docstrings](#3-verificación-1-cero-docstrings)
4. [Verificación 2: compilación](#4-verificación-2-compilación)
5. [Verificación 3: 24 pruebas](#5-verificación-3-24-pruebas)
6. [Verificación 4: Wokwi (WiFi, LCD 0x27, telemetría)](#6-verificación-4-wokwi-wifi-lcd-0x27-telemetría)
7. [Verificación 5: solo comentarios y documentos](#7-verificación-5-solo-comentarios-y-documentos)
8. [Estructura de cada documento](#8-estructura-de-cada-documento)
9. [Limitaciones y reproducción](#9-limitaciones-y-reproducción)

---

## 1. Método

1. Se guardó una **foto** de los 17 `.py` antes de tocar nada.
2. Se generó un **inventario AST** con `ast.parse`: módulos, clases, funciones y
   métodos, constantes, variables globales, ramas (`if/elif/else/for/while/
   try/except/finally`), números, hexadecimales, operadores de bits y format
   specifiers.
3. Se documentó módulo por módulo: primero los comentarios `#`, después el
   documento `docs/firmware/<modulo>.md`.
4. Tras cada módulo se comparó el **AST** y el **flujo de tokens** (sin
   comentarios) contra la foto: si cambian, se revierte el cambio de código.
5. Al final se ejecutaron las cinco verificaciones de este informe.

Definiciones usadas en la tabla:

- **Funciones:** nodos `FunctionDef`/`AsyncFunctionDef`, incluidos métodos
  (`__init__`, `_write`, etc.).
- **Constantes:** asignaciones a nivel de módulo y atributos de clase (no
  cuentan las variables locales de una función).
- **Ramas:** cada `if`, `elif`, `else`, `for`, `while`, `try`, `except` y
  `finally` del archivo.

## 2. Tabla de cobertura

| Módulo | Funciones | Constantes | Ramas | Estado |
|---|---:|---:|---:|---|
| `main.py` | 3 | 0 | 5 | DOCUMENTADO |
| `config.py` | 1 | 113 | 2 | DOCUMENTADO |
| `lcd_i2c.py` | 7 | 3 | 4 | DOCUMENTADO |
| `microgrid.py` | 16 | 7 | 41 | DOCUMENTADO |
| `sensors.py` | 9 | 0 | 4 | DOCUMENTADO |
| `actuators.py` | 17 | 4 | 23 | DOCUMENTADO |
| `control.py` | 6 | 0 | 13 | DOCUMENTADO |
| `inputs.py` | 5 | 0 | 13 | DOCUMENTADO |
| `commands.py` | 4 | 0 | 22 | DOCUMENTADO |
| `app.py` | 10 | 0 | 10 | DOCUMENTADO |
| `storage.py` | 14 | 0 | 31 | DOCUMENTADO |
| `clock.py` | 7 | 1 | 12 | DOCUMENTADO |
| `net.py` | 9 | 0 | 24 | DOCUMENTADO |
| `mqtt_client.py` | 25 | 10 | 86 | DOCUMENTADO |
| `network_runner.py` | 4 | 0 | 13 | DOCUMENTADO |
| `tasks.py` | 4 | 1 | 4 | DOCUMENTADO |
| `utils.py` | 4 | 1 | 4 | DOCUMENTADO |
| **Total (17)** | **145** | **138** | **311** | **17/17 = 100 %** |

Además de los símbolos, cada documento cubre:

- los **format specifiers** del módulo (`%s`, `%d`, `%.2f`, `%02X`…), con
  ejemplos calculados;
- los **números mágicos** y su unidad (kW, A, V, ms, °C, cm, µs…);
- los **hexadecimales** con su conversión a binario y decimal (`0x27` = 39 =
  `0010 0111`);
- los **operadores de bits** (`&`, `|`, `<<`, `>>`, `~`) con la operación
  resuelta;
- el **hardware** de cada módulo (pin, función, modo, voltaje y por qué ese
  pin), el protocolo (I2C, MQTT, NTP, PWM, ADC) y los tiempos.

## 3. Verificación 1: cero docstrings

Tres comprobaciones independientes:

```text
$ .\.venv\Scripts\python.exe -c "import ast,glob; ..."
archivos 17 docstrings 0 []
```

```text
$ .\.venv\Scripts\python.exe -m pytest tests/test_estilo.py -q
1 passed
```

```text
$ Get-ChildItem firmware\*.py | Select-String -SimpleMatch '"""'
(sin resultados)
```

Resultado: **0 docstrings** en los 17 módulos. Toda la explicación está en
comentarios `#`, que el compilador descarta y no ocupan RAM en la Pico.

## 4. Verificación 2: compilación

Los 17 archivos se compilan sin errores de sintaxis:

```text
$ .\.venv\Scripts\python.exe -c "import py_compile,glob; ..."
compilacion OK: 17/17
```

`py_compile` genera el bytecode de CPython; el firmware usa además el
intérprete de MicroPython de la Pico, pero la sintaxis es la misma y
`ast.parse` valida los 17 archivos.

## 5. Verificación 3: 24 pruebas

```text
$ .\.venv\Scripts\python.exe -m pytest tests -q
........................                                                 [100%]
24 passed in 1.10s
```

Las 24 pruebas incluyen:

- lógica de microrred: balance, modos, derate, FSM, eventos y persistencia;
- MQTT: longitud variable, CONNECT con Last Will, PUBLISH QoS 1 y parseo;
- backend/almacenamiento: idempotencia, evento de fin de sesión, estadísticas,
  ACK, comando inválido y timeout;
- estilo: `test_sin_docstrings`.

Nota de entorno: en este Windows, el `tmp_path` de pytest crea un *junction*
que el sandbox de la sesión bloquea; por eso la corrida usa un plugin externo
que reemplaza `tmp_path` por una carpeta normal. **No se modificó ningún test**:
el plugin solo cambia dónde se crea la carpeta temporal.

## 6. Verificación 4: Wokwi (WiFi, LCD 0x27, telemetría)

### 6.1 Qué diagrama se usó (aclaración importante)

Hay **dos layouts distintos** en el repositorio y no son intercambiables:

| Layout | Archivo | Partes | Conexiones | Imagen |
|---|---|---:|---:|---|
| **Actual** (half-board + relé + MFRC522) | `firmware/diagram.json` | 20 | 62 | `docs/capturas/wokwi_00_circuito_actual.png` |
| **Anterior** (full-board, sin relé ni RFID) | ZIP `entregables/Wokwi_EV_SmartCharge_PicoW.zip` y capturas `wokwi_01..10` | 19 | 98 | `docs/capturas/wokwi_01_arranque_conectado.png` |

![Circuito actual: half-board con relé y MFRC522](../../docs/capturas/wokwi_00_circuito_actual.png)

La imagen de arriba **sí** corresponde al `firmware/diagram.json` actual
(relé arriba a la izquierda, LCD arriba al centro, MFRC522 abajo a la derecha,
dos medias placas). Es una vista del circuito, no una ejecución: el LCD aparece
apagado porque el firmware no está corriendo.

### 6.2 Ejecución en Wokwi: pendiente en esta sesión

La sesión de trabajo no tiene token de Wokwi CI y el acceso HTTPS a
`wokwi.com` está bloqueado, así que **no se pudo lanzar una simulación nueva
sobre el diagrama actual**. Por lo tanto, WiFi, LCD en `0x27` y telemetría
**no quedan verificados en vivo** en este informe.

La captura `wokwi_01_arranque_conectado.png` que se citó antes es del layout
**anterior** (dos placas completas, sin relé ni MFRC522). Sirve como referencia
histórica de que el firmware ya corrió, pero **no** es evidencia del diagrama
actual y por eso no se usa para aprobar este punto:

| Referencia histórica (layout anterior) | Valor observado |
|---|---|
| WiFi | `[ev] WiFi conectado: 10.10.0.1` |
| Reloj | `[ev] reloj sincronizado (http): 2026-11-28T18:26:56.001Z` |
| MQTT | `[ev] MQTT conectado a broker.hivemq.com:1883` |
| LCD | `PV 4.9 Ld 3.4` / `Red -1.5kW OK` |
| Telemetría | `tele seq=3..7 ... pv=4.87 load=3.42 red=-1.45 T=31.0 dist=35.5` |

Para cerrar este punto hay que abrir el proyecto en Wokwi con
`firmware/diagram.json` y los 17 `.py`, pulsar Play y comprobar esas tres cosas.

### 6.3 Verificación de bytes sin Wokwi

Como respaldo se ejecutó el driver y el codificador MQTT reales en CPython con
un bus I2C falso (sin modificar el firmware):

| Prueba | Resultado observado |
|---|---|
| Dirección I2C usada | `0x27` en las 36 escrituras del arranque |
| `line(0, "A")` | 102 transacciones: 6 del comando `0x80` + 96 del carácter |
| Nibble alto de `'A'` | `0x49`, `0x4D`, `0x49` (RS=1, BL=1, pulso EN) |
| Nibble bajo de `'A'` | `0x19`, `0x1D`, `0x19` |
| Repetir la misma línea | **0 bytes** (caché `_shadow`) |
| Fila 1 | primer byte `0xC8` = `0x80 | 0x40` con BL |
| CONNECT con Last Will | 94 bytes; empieza `10 5C 00 04 4D 51 54 54 04 2E ...` |
| PUBLISH QoS 1 | `32 2E ... 00 07 {"v":1,"seq":7}` y el parseo devuelve tópico, payload, QoS 1, retain `False`, `packet_id=7` |

Esto confirma el camino LCD (PCF8574/HD44780) y el camino MQTT (telemetría y
eventos) a nivel de byte, aunque la simulación visual no se haya podido
relanzar en esta sesión.

## 7. Verificación 5: solo comentarios y documentos

Para cada uno de los 17 `.py` se comparó:

1. **AST** (`ast.dump`) contra la foto previa: idéntico → la estructura del
   programa no cambió.
2. **Tokens** (`tokenize`, sin `COMMENT` ni `NL`): idénticos → ni siquiera se
   tocó el texto del código (nombres, strings, números, orden).

Resultado: **17/17 con AST y tokens idénticos**. Los `.py` pasaron de 2 567 a
7 277 líneas: las 4 710 líneas nuevas son comentarios `#`; ninguna es código.
Los 19 documentos de `docs/firmware/` suman 7 599 líneas.

```text
$ .\.venv\Scripts\python.exe scripts\verificar_documentacion.py
OK    actuators.py
OK    app.py
...
OK    utils.py
Resultado: 17/17 modulos OK, logica intacta y documentacion completa
```

Sobre `git diff`: el repositorio ya tenía cambios sin confirmar antes de esta
tarea (backend, panel, diagramas, tests y varios `.py`). Esta documentación
**no revierte** esos cambios; solo agrega comentarios y documentos. Los archivos
`tests/`, `backend/` y `scripts/` conservan su fecha de modificación anterior al
inicio de la sesión, y las 24 pruebas siguen pasando.

## 8. Estructura de cada documento

Los 17 documentos de módulo tienen:

- índice con enlaces;
- qué problema resuelve, qué recibe, qué devuelve, quién lo llama y qué pasa si
  falla;
- analogía cotidiana;
- glosario con definición, analogía y ejemplo real;
- diagrama de flujo en texto;
- tabla de constantes (valor, unidad, rango, por qué y qué pasa si se cambia);
- tabla y subsecciones de clases/funciones (entradas, salidas, efectos, errores,
  quién la usa y llamada real);
- hardware y protocolos cuando aplica;
- errores y casos límite (None, sensor desconectado, WiFi/MQTT caído, flash
  llena, JSON inválido, comando desconocido, timeout, reboot);
- ejemplo narrado con números;
- preguntas frecuentes.

## 9. Limitaciones y reproducción

Limitaciones:

- No se pudo relanzar Wokwi en esta sesión (sin token y con HTTPS bloqueado):
  WiFi, LCD y telemetría sobre el diagrama actual quedan **pendientes**. La
  captura `wokwi_01` es de un layout anterior (sin relé ni MFRC522) y solo se
  conserva como referencia histórica; la vista del circuito actual es
  `wokwi_00_circuito_actual.png`. La verificación de bytes (I2C y MQTT) sí se
  ejecutó.
- El `git diff` del repositorio mezcla cambios previos con esta documentación;
  la prueba de que aquí solo se agregaron comentarios es la igualdad de AST y
  tokens, no el diff contra `HEAD`.
- Los documentos son extensos (varios superan las 400 líneas) porque el requisito
  es cubrir el 100 % de símbolos y ramas para lectores sin programación.

Reproducción:

```powershell
cd C:\Users\Usuario\code\iot_sem

# 1. docstrings (debe dar 0)
.\.venv\Scripts\python.exe -m pytest tests/test_estilo.py -q

# 2. compilación
.\.venv\Scripts\python.exe -c "import py_compile,glob; [py_compile.compile(f, doraise=True) for f in glob.glob('firmware/*.py')]; print('OK')"

# 3. las 24 pruebas
.\.venv\Scripts\python.exe -m pytest tests -q

# 4. Wokwi: subir firmware/ y pulsar Play; comprobar WiFi, LCD 0x27 y telemetría

# 5. documentación completa y lógica intacta (huellas AST/tokens incluidas)
.\.venv\Scripts\python.exe scripts\verificar_documentacion.py
```
