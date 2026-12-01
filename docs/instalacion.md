# Puesta en marcha

Guía corta para dejar el sistema funcionando: backend + base de datos, Wokwi
(web o VS Code) y ThingSpeak. El circuito está en
[`circuito.md`](circuito.md); el firmware en
[`firmware/README_WOKWI.md`](../firmware/README_WOKWI.md) y
[`firmware/README_VSCODE.md`](../firmware/README_VSCODE.md).

> Índice de toda la documentación: [`README.md`](README.md). Antes de
> entregar, revisa [`cumplimiento_requisitos.md`](cumplimiento_requisitos.md)
> y [`checklist.md`](checklist.md): el circuito actual y las capturas todavía
> no están unificados.

## 0. Requisitos

- Python 3.11 o superior.
- Git.
- Navegador (Chrome o Firefox) para Wokwi web, o VS Code + extensión
  **Wokwi Simulator**.
- Opcional: cuenta de ThingSpeak (canal de 8 campos y TalkBack).

## 1. Backend, base de datos y panel

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env
# edita .env y completa las claves de ThingSpeak (o déjalas vacías)
.venv\Scripts\python -m backend.main
```

- Panel: <http://127.0.0.1:8000>.
- SQLite: `data/evcharge.db` (se crea sola desde `sql/schema.sql`).
- El backend busca `.env` en la raíz y, si no existe, en `entregables/.env`.
- Sin claves de ThingSpeak el sistema funciona igual en local; la nube queda
  desactivada.

### CLI de históricos

```powershell
.venv\Scripts\python -m backend.cli lecturas --n 20
.venv\Scripts\python -m backend.cli eventos --nivel critical
.venv\Scripts\python -m backend.cli sesiones
.venv\Scripts\python -m backend.cli estadisticas --horas 24
.venv\Scripts\python -m backend.cli enviar "set_mode:eco"
```

## 2. Nodo en Wokwi (web)

1. Crea un proyecto **MicroPython on Raspberry Pi Pico W** en
   <https://wokwi.com>.
2. Sube los 11 `.py` de `firmware/` y pega `firmware/diagram.json` en la
   pestaña `diagram.json`.
3. Play. La Pico se conecta a `Wokwi-GUEST`, sincroniza el reloj y publica en
   `ds8/evcharge/ev01/#`.

Detalle paso a paso: [`firmware/README_WOKWI.md`](../firmware/README_WOKWI.md).

Proyectos ya cargados:

- Base del estudiante (sin cableado completo):
  <https://wokwi.com/projects/481987577531457537>.
- Copia cableada de referencia, con relé y firmware:
  <https://wokwi.com/projects/481987487162024961>.
- Solo circuito de referencia:
  <https://wokwi.com/projects/481987387493791745>.

## 3. Nodo en Wokwi (VS Code)

1. Instala la extensión **Wokwi Simulator** y solicita la licencia gratuita.
2. Descarga `RPI_PICO_W-20260406-v1.28.0.uf2` en `firmware/` (no se versiona).
3. Abre la carpeta `firmware/`, ejecuta **Wokwi: Start Simulator** y luego
   `subir_a_wokwi.bat`.

Detalle: [`firmware/README_VSCODE.md`](../firmware/README_VSCODE.md).

## 4. Pruebas

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python scripts\validar_circuito.py
```

## 5. Entregables

La carpeta `entregables/` es local (está en `.gitignore`, salvo su README):

| Archivo | Contenido |
|---|---|
| `entregables/.env` | claves reales de ThingSpeak (nunca se sube) |
| `entregables/Wokwi_EV_SmartCharge_PicoW.zip` | firmware + `diagram.json` para Wokwi |
| `docs/latex/informe.pdf` | informe final |

Para regenerar el ZIP y el informe:

```powershell
.venv\Scripts\python scripts\descargar_zip_wokwi.py   # requiere el proyecto Wokwi
.venv\Scripts\python scripts\compilar_docs.py
```

## 6. Problemas frecuentes

| Síntoma | Causa / solución |
|---|---|
| Wokwi no pasa de `Conectando WiFi` | `Wokwi-GUEST` no entregó IP: detén y vuelve a iniciar la simulación |
| El nodo no aparece en el panel | broker caído o tópico distinto; revisa `firmware/config.py` y `.env` |
| ThingSpeak no recibe | claves vacías o intervalo < 15 s; revisa `.env` y `THINGSPEAK_INTERVAL_S` |
| El panel no abre | puerto 8000 ocupado; cambia `WEB_PORT` en `.env` |
| `subir_a_wokwi.bat` falla con *raw repl* | haz clic en la pestaña de Wokwi, `Ctrl+C`, `Ctrl+A` y reintenta |
