# Wokwi en VS Code (extensión) — puesta en marcha

Esta carpeta ya está preparada para la extensión **Wokwi Simulator** de VS Code:

| Archivo | Para qué |
|---|---|
| `wokwi.toml` | le dice a la extensión qué firmware cargar y el puerto serie 4000 |
| `diagram.json` | el circuito (dos breadboards, 16 módulos, Pico W) |
| `RPI_PICO_W-20260406-v1.28.0.uf2` | MicroPython ya compilado (no se versiona; descárgalo) |
| los 17 `.py` | el programa del nodo, los mismos que edita el repositorio |

> **No crees una copia aparte del firmware.** Si editas una copia, se
> desincroniza del repositorio. Esta carpeta es la única fuente.

## 1. Una sola vez

1. Instala la extensión **Wokwi Simulator** en VS Code.
2. `F1` → **Wokwi: Request a License** → licencia gratuita para uso personal.
3. Descarga el firmware de MicroPython para Pico W:
   <https://micropython.org/resources/firmware/RPI_PICO_W-20260406-v1.28.0.uf2>
   y guárdalo en esta carpeta con ese nombre exacto (es el que figura en
   `wokwi.toml`).
4. Instala `mpremote` en el entorno del proyecto:

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
```

## 2. Cada vez que quieras simular

1. VS Code → **File → Open Folder** → `firmware/`.
2. `F1` → **Wokwi: Start Simulator** (o abre `diagram.json` y pulsa Play).
3. **Deja la pestaña de Wokwi visible**: si se oculta, la simulación se pausa
   y el puerto serie deja de responder.
4. Ejecuta `subir_a_wokwi.bat` (doble clic o `Terminal → Run Task`). Sube los
   17 módulos por `mpremote` y reinicia la Pico.

El filesystem del simulador **no es persistente**: cada vez que arrancas la
simulación hay que volver a ejecutar el `.bat`. Por eso existe.

## 3. Qué debe verse

```
[ev] arranque firmware 1.0.0 (ev01)
[ev] WiFi conectado: 10.10.0.x
[ev] LCD listo en 0x27
[ev] reloj sincronizado (http): ...
[ev] evento online
[ev] tele seq=3 CONNECTED pv=4.87 load=3.42 ev=0.00 red=-1.45 T=31.0 dist=35.5
```

Si el monitor serie no responde:

- confirma que la simulación está corriendo y la pestaña visible;
- revisa que el puerto 4000 no esté ocupado;
- en la pestaña de Wokwi: `Ctrl+C`, `Ctrl+A` y vuelve a correr el `.bat`;
- si dice `could not enter raw repl`, haz clic dentro de la simulación y repite.

## 4. Diferencias con Wokwi web

| | Wokwi web | Wokwi en VS Code |
|---|---|---|
| Archivos | se pegan en el editor del navegador | se suben desde esta carpeta |
| Al cambiar un `.py` | hay que pegarlo de nuevo | se vuelve a correr el `.bat` |
| Serie/REPL | pestaña del navegador | terminal de VS Code |
| Firmware | lo pone Wokwi | el `.uf2` de esta carpeta |

El motor de simulación es el mismo; la ventaja de VS Code es que el código
fuente es el del repositorio, sin copias.
