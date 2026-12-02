# Módulo `main.py` — arranque y red de seguridad

> Documento para leer **sin saber programar**. Cada término nuevo se define
> aquí y se ilustra con un valor real del proyecto.
> Archivo comentado: [`firmware/main.py`](../../firmware/main.py)

## Índice

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Analogía cotidiana](#2-analogía-cotidiana)
3. [Glosario](#3-glosario)
4. [Diagrama de flujo](#4-diagrama-de-flujo)
5. [Funciones](#5-funciones)
6. [Ramas y decisiones](#6-ramas-y-decisiones)
7. [Errores y casos límite](#7-errores-y-casos-límite)
8. [Ejemplo narrado](#8-ejemplo-narrado)
9. [Preguntas frecuentes](#9-preguntas-frecuentes)

---

## 1. Qué problema resuelve

Una Raspberry Pi Pico W no arranca sola: alguien tiene que decirle **cuál es el
primer archivo** y qué hacer si algo falla. `main.py` cumple ese papel.

- **Qué recibe:** nada por parámetros. Lo ejecuta Wokwi al pulsar *Play* o la
  placa al encenderse.
- **Qué devuelve:** nada. Su efecto es arrancar el nodo.
- **Quién lo llama:** el intérprete de MicroPython. Es el único archivo que se
  ejecuta solo; los demás son módulos que se importan.
- **Qué pasa si falla:** si el fallo ocurre antes de `asyncio.run`, el `except`
  final abre el relé, imprime el error y reinicia la placa. Si el fallo ocurre
  dentro de `App.run()`, lo maneja la tarea que corresponda y, si es fatal,
  termina en el mismo `except`.

Sin `main.py`, la Pico quedaría con los pines en su estado de fábrica: el relé
podría quedar cerrado y el vehículo recibiendo potencia sin control. Por eso la
primera acción de seguridad es siempre `machine.Pin(PIN_RELAY, OUT, value=0)`.

## 2. Analogía cotidiana

`main.py` es el **botón de encendido de un electrodoméstico**. No lava ni
cocina: enciende el aparato, y si detecta una falla corta la corriente y lo
reinicia. El trabajo real lo hacen `app.py` y los demás módulos.

La "red de seguridad" es como el **disyuntor de la casa**: si algo se
sobrecarga, se baja solo aunque nadie esté mirando.

## 3. Glosario

| Término | Definición | Analogía | Ejemplo del proyecto |
|---|---|---|---|
| Módulo | Archivo `.py` que agrupa código | Una caja de herramientas | `main.py`, `config.py` |
| `import` | Orden de traer un módulo | Pedir la caja prestada | `import machine` |
| Función | Receta con nombre que hace una tarea | "Preparar café" | `safe_state()` |
| Llamar | Ejecutar la función escribiendo `()` | Apretar el botón de la receta | `main()` |
| Clase | Molde que agrupa datos y funciones | Plano de una casa | `App` |
| Objeto | Casa construida con ese plano | La casa concreta | `App()` |
| Excepción | Aviso de error que corta el flujo | Alarma que obliga a atender | `OSError` de WiFi |
| `try` / `except` | Intenta; si falla, haz esto otro | Red de seguridad del trapecista | `try: wifi_inicial()` |
| `asyncio` | Reparte el tiempo entre tareas | Mozo que atiende varias mesas | `asyncio.run(...)` |
| Bucle de eventos | Director que decide a quién le toca | Director de orquesta | lo crea `asyncio.run` |
| `await` | "Espera aquí sin bloquear el resto" | Esperar el microondas sin dejar de cocinar | `await self.control.run()` |
| Corrutina | Función que puede pausarse en un `await` | Receta que se puede dejar a medias | `App.run()` |
| `gc.collect()` | Libera memoria que nadie usa | Pasar el recolector de basura | antes de arrancar |
| `lambda` | Función corta sin nombre | Nota adhesiva con una instrucción | `lambda m: print("[ev] " + m)` |
| `machine.reset()` | Reinicia el chip | Apagar y encender | tras un error fatal |
| `__name__` | Nombre interno del archivo | Etiqueta de "soy el programa principal" | `"__main__"` |

## 4. Diagrama de flujo

```text
Encendido / Play en Wokwi
        |
        v
[1] time.sleep(0.1)  ......... espera a que el USB serie esté listo
        |
        v
[2] try:
        |
        +--> wifi_inicial()
        |       |
        |       +--> Wifi(...).conectar_bloqueante(30 s)
        |               |
        |               +-- conectó --> sigue
        |               +-- no conectó --> sigue igual (modo offline)
        |
        +--> from app import App
        +--> gc.collect()  ..... libera RAM de la compilación
        +--> asyncio.run(App().run())
        |       |
        |       +--> Timer cada 1000 ms, tareas de LED, buzzer,
        |            entradas, red, latido y control
        |       |
        |       +--> termina o falla
        |
        +-- KeyboardInterrupt --> safe_state() --> "[ev] detenido por el usuario"
        |
        +-- Exception ---------> safe_state() --> imprime traza
                                 --> espera 5 s --> machine.reset()
```

## 5. Funciones

### Tabla resumen

| Función | Para qué | Devuelve | Quién la usa |
|---|---|---|---|
| `safe_state()` | Abrir relé y poner LED rojo | Nada | `main()` |
| `wifi_inicial()` | Conectar WiFi una vez, bloqueante | `True`/`False` | `main()` |
| `main()` | Arrancar WiFi + App y proteger fallos | Nada | el bloque `__main__` |

### `safe_state()`

- **Para qué existe:** dejar el hardware en el estado menos peligroso cuando
  algo salió mal. Es la última línea de defensa.
- **Entradas:** ninguna.
- **Salidas:** ninguna. El efecto está en los pines.
- **Efectos secundarios:**
  - `GP2` (relé) a `0` → contactor abierto, el vehículo no recibe potencia.
  - `GP21` y `GP20` (verde y azul) a `0` → se apagan.
  - `GP22` (rojo) a `1` → LED rojo encendido (el LED es de cátodo común: 1
    enciende).
- **Errores:** no captura errores. Si `machine.Pin` falla, el error sube y el
  `except` de `main()` ya no puede hacer más: la placa se reinicia.
- **Quién la usa:** solo `main()`.
- **Llamada real:** `safe_state()`.

```text
Antes:  relé cerrado (GP2=1), LED azul (cargando)
Después: relé abierto (GP2=0), LED rojo (falla)
```

### `wifi_inicial()`

- **Para qué existe:** conectar el WiFi **antes** de crear timers,
  interrupciones y objetos. En la Pico W el chip de red (CYW43) es sensible a la
  carga del arranque: si el DHCP corre en paralelo con todo lo demás, a veces no
  termina.
- **Entradas:** ninguna (lee `WIFI_SSID`, `WIFI_PASSWORD`, `WIFI_TIMEOUT_S`).
- **Salidas:** `True` si conectó dentro de 45 s; `False` si no.
- **Efectos secundarios:** activa la radio, se asocia a la red y pide IP por
  DHCP. Imprime `[ev] WiFi conectado: <ip>` o `[ev] WiFi sin conexion inicial`.
- **Errores:** no lanza; `conectar_bloqueante` devuelve `False`.
- **Quién la usa:** `main()`.
- **Llamada real:** `wifi_inicial()`.
- **Detalle del `lambda`:** `lambda m: print("[ev] " + m)` es una función
  anónima que recibe un mensaje `m` y lo imprime con prefijo. Ejemplo:
  `m = "WiFi conectado: 10.0.0.7"` → `[ev] WiFi conectado: 10.0.0.7`.

### `main()`

- **Para qué existe:** ordenar el arranque y capturar cualquier fallo fatal.
- **Entradas:** ninguna.
- **Salidas:** ninguna.
- **Efectos secundarios:** puede reiniciar la placa (`machine.reset()`).
- **Errores que maneja:**
  - `KeyboardInterrupt`: el usuario detuvo el programa. Se abre el relé y se
    sale sin reiniciar.
  - `Exception`: cualquier otro error. Se abre el relé, se imprime la traza, se
    esperan 5 s y se reinicia.
- **Quién la usa:** el bloque `if __name__ == "__main__":`.
- **Llamada real:** `main()`.

### Bloque `if __name__ == "__main__":`

- **Para qué existe:** que el nodo arranque solo cuando `main.py` es el programa
  principal, y **no** cuando las pruebas hacen `import main`.
- **Qué es `__name__`:** Python crea en cada archivo una variable especial
  `__name__`. Vale `"__main__"` si el archivo se ejecuta directamente y
  `"main"` si se importa. Es como la etiqueta "soy el plato principal" en una
  bandeja.
- **Ejemplo real:** al pulsar Play en Wokwi, `__name__` vale `"__main__"` y se
  llama `main()`. En `pytest`, `import main` deja `__name__ == "main"` y no se
  arranca nada.

## 6. Ramas y decisiones

| Línea | Rama | Por qué |
|---|---|---|
| `try:` | intenta arrancar | un error de importación o de red no debe dejar el relé cerrado |
| `except KeyboardInterrupt:` | parada del usuario | no es una falla: se limpia y se sale sin reiniciar |
| `except Exception as exc:` | fallo fatal | se protege el hardware, se informa y se reinicia para reintentar |
| `for p in (...)` en `safe_state` | recorrer verde y azul | evita repetir dos líneas iguales |
| `if __name__ == "__main__":` | solo como programa | evita arrancar el nodo desde las pruebas |

Detalle del `try` interno: `from app import App` está **dentro** del `try` a
propósito. Si `app.py` tuviera un error de sintaxis, el `except` lo atraparía y
el relé quedaría abierto.

## 7. Errores y casos límite

| Caso | Qué ocurre | Cómo se recupera |
|---|---|---|
| WiFi caído | `wifi_inicial()` devuelve `False`; el nodo arranca offline | `network_runner` reintenta con backoff |
| `app.py` no importa | excepción en el `try` | relé abierto, traza, reinicio a los 5 s |
| Sin memoria | `gc.collect()` libera; si igual falla, excepción fatal | reinicio |
| Usuario detiene | `KeyboardInterrupt` | relé abierto, sin reinicio |
| Relé bloqueado | `safe_state()` escribe 0 igual | requiere revisar el hardware |
| Arranque en bucle | cada reinicio emite evento `boot` y suma `boots` | el contador en flash delata el bucle |

## 8. Ejemplo narrado

Son las 08:00. Se pulsa *Play* en Wokwi.

1. `time.sleep(0.1)` espera 100 ms para que el monitor serie esté listo.
2. `wifi_inicial()` activa la radio y se asocia a `Wokwi-GUEST`. A los 2.3 s
   obtiene la IP `10.13.37.2` e imprime `[ev] WiFi conectado: 10.13.37.2`.
3. Se importa `App`. `gc.collect()` libera 18 000 bytes.
4. `asyncio.run(App().run())` arranca. `App` crea el relé (GP2=0), el servo
   (0°, libre), el LED (blanco de arranque) y el LCD (`0x27`).
5. A los 5 s el nodo publica su primera telemetría: `pv=4.87 kW`,
   `load=3.42 kW`, `charge=0.00 kW`, `grid=-1.45 kW` (exporta a la red).
6. Si en ese momento el cable del DHT22 estuviera suelto, `temp_c` sería
   `None`; el nodo seguiría funcionando y el LCD mostraría `T=None`.
7. Si alguien desconecta la alimentación, no hay `except` que valga: la placa se
   apaga y, al volver, `main.py` arranca de nuevo desde el paso 1. El contador
   `boots` en `estado.json` sube a 2.

## 9. Preguntas frecuentes

**¿Por qué `time.sleep(0.1)` y no más?**
 Porque solo se espera a que el USB enumerare. Más tiempo retrasa el arranque
 sin beneficio.

**¿Por qué se importa `App` dentro de `main()` y no arriba?**
 Para que un error de importación caiga en el `try`. Además, en la Pico cada
 import crea objetos: retrasarlo ahorra RAM durante el WiFi inicial.

**¿Qué pasa si el WiFi nunca conecta?**
 El nodo arranca igual. `network_runner` reintenta y el LCD muestra
 "Conectando WiFi". La carga eléctrica funciona sin nube.

**¿Por qué `machine.reset()` después de 5 s?**
 Para que el monitor serie alcance a mostrar el error. Sin esa pausa, el reinicio
 borra el mensaje y el fallo queda invisible.

**¿`safe_state()` cierra la sesión?**
 No. Solo abre el relé y pone el LED rojo. El cierre ordenado de sesión lo hace
 `CommandService` o `InputEvents` cuando el sistema sigue vivo.
