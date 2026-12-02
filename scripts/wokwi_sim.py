# Carga el firmware en Wokwi (Chrome headless), lo ejecuta y captura.
#
# Pasos que automatiza:
#   1. Abre un proyecto nuevo "MicroPython on Raspberry Pi Pico W" en wokwi.com
#      (no requiere cuenta).
#   2. Sube los modulos .py y el diagram.json de `firmware/` (Upload file(s)).
#   3. Pulsa Play, lee el monitor serie y ejecuta un guion de interaccion
#      (vehiculo llega, sesion, E-STOP, ...), tomando capturas en cada paso.
#
# Las capturas se hacen con Page.captureScreenshot de Chrome headless: no
# aparece cursor del mouse ni ningun resplandor/overlay.
#
# Uso:
#     python scripts/wokwi_sim.py --guion basico --segundos 60

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cdp import Chrome  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
FW = RAIZ / "firmware"
CAPT = RAIZ / "docs" / "capturas"
TMP = RAIZ / ".tmp"
URL_NUEVO = "https://wokwi.com/projects/new/micropython-pi-pico-w"
MODULOS = ["main.py", "config.py", "app.py", "microgrid.py", "sensors.py",
           "actuators.py", "lcd_i2c.py", "storage.py", "clock.py",
           "mqtt_client.py", "net.py", "commands.py", "control.py",
           "inputs.py", "network_runner.py", "tasks.py", "utils.py",
           "rfid.py", "billetera.py"]


def secretos_para_web(con_clave):
    # Arma un secretos.py aparte (en la carpeta temporal del sistema, fuera del
    # repo) para subirlo a Wokwi web. MQTT_CA_LOCAL va vacio porque desde el
    # navegador no se llega al broker local. Solo una simulacion de prueba que
    # no se guarda lleva la clave real; el ZIP y el proyecto guardado llevan la
    # de ejemplo para no publicarla.
    real = FW / "secretos.py"
    origen = real if con_clave and real.exists() else FW / "secretos.example.py"
    lineas = [l for l in origen.read_text(encoding="utf-8").splitlines()
              if not l.startswith("MQTT_CA_LOCAL")]
    lineas.append('MQTT_CA_LOCAL = ""')
    destino = Path(tempfile.mkdtemp(prefix="ds8-secretos-")) / "secretos.py"
    destino.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    return destino


def log(m):
    print("[sim %s] %s" % (time.strftime("%H:%M:%S"), m), flush=True)


class Wokwi:
    def __init__(self, c: Chrome):
        self.c = c

    async def boton(self, texto=None, aria=None):
        # Centro de un boton por texto o aria-label.
        return await self.c.js("""(() => {
          const b=[...document.querySelectorAll('button,[role=button],[role=menuitem],li')]
            .find(b => %s);
          if(!b) return null; const r=b.getBoundingClientRect();
          return [r.x+r.width/2, r.y+r.height/2];})()""" % (
            "b.innerText && b.innerText.trim().startsWith(%s)" % json.dumps(texto)
            if texto else "b.getAttribute('aria-label')===%s" % json.dumps(aria)))

    async def abrir_menu_archivos(self):
        # El boton de menu no tiene texto: es el boton pequeno sin texto que
        # esta a la derecha de las pestanas de archivos.
        pos = await self.c.js("""(() => {
          const bs=[...document.querySelectorAll('button')].filter(b => {
            const r=b.getBoundingClientRect();
            return r.y>40 && r.y<80 && r.width<30 && r.height<30
                   && !b.innerText.trim();
          });
          if(!bs.length) return null;
          const b=bs[bs.length-1]; const r=b.getBoundingClientRect();
          return [r.x+r.width/2, r.y+r.height/2];
        })()""")
        if not pos:
            raise RuntimeError("no encontre el menu de archivos")
        await self.c.click(*pos)
        await asyncio.sleep(0.8)

    async def subir(self, rutas):
        # Usa el menu 'Upload file(s)...' interceptando el selector de archivos.
        await self.c.send("Page.setInterceptFileChooserDialog", enabled=True)
        pos = None
        # Si la pagina aun esta cargando el menu no abre: se reintenta.
        for _ in range(6):
            try:
                await self.abrir_menu_archivos()
                pos = await self.boton(texto="Upload file")
            except RuntimeError:
                pos = None
            if pos:
                break
            await asyncio.sleep(5)
        if not pos:
            raise RuntimeError("no aparecio 'Upload file(s)...'")
        espera = self.c.esperar_evento("Page.fileChooserOpened")
        await self.c.click(*pos)
        ev = await asyncio.wait_for(espera, 10)
        await self.c.send("DOM.setFileInputFiles", files=[str(r) for r in rutas],
                          backendNodeId=ev["backendNodeId"])
        await asyncio.sleep(2)
        await self.c.send("Page.setInterceptFileChooserDialog", enabled=False)

    async def archivos(self):
        return await self.c.js("""typeof monaco === 'undefined' ? [] :
            monaco.editor.getModels().map(m=>m.uri.toString()+':'+m.getValueLength())""")

    async def abrir_pestana(self, nombre):
        pos = await self.c.js("""(() => {const b=[...document.querySelectorAll('button')]
            .find(b=>b.innerText.trim()===%s); if(!b) return null;
            const r=b.getBoundingClientRect(); return [r.x+r.width/2,r.y+r.height/2];})()"""
                              % json.dumps(nombre))
        if pos:
            await self.c.click(*pos)
            await asyncio.sleep(0.6)
        return pos

    async def fijar_contenido(self, nombre, texto):
        # Reemplaza el contenido de un archivo abierto en Monaco.
        await self.abrir_pestana(nombre)
        return await self.c.js("""(() => {const m=monaco.editor.getModels()
            .find(m=>m.uri.toString().endsWith(':'+%s)); if(!m) return false;
            m.setValue(%s); return true;})()""" % (json.dumps(nombre), json.dumps(texto)))

    async def play(self):
        pos = await self.boton(aria="Start the simulation")
        await self.c.click(*pos)

    async def serie(self):
        # Texto del monitor serie (xterm).
        return await self.c.js("""(() => {const rows=document.querySelectorAll('.xterm-rows > div');
            return [...rows].map(r=>r.innerText).join('\\n');})()""") or ""


async def preparar(c: Chrome, w: Wokwi, con_clave=False):
    await c.ir(URL_NUEVO, 20)   # el editor tarda en cargar
    rutas = [FW / m for m in MODULOS if m != "main.py"]
    rutas.append(secretos_para_web(con_clave))
    await w.subir(rutas)
    # Al subir archivos queda activa la pestana diagram.json; hay que abrir
    # main.py para que Wokwi inicialice el editor Monaco.
    for _ in range(30):
        await w.abrir_pestana("main.py")
        await asyncio.sleep(1)
        if await c.js("typeof monaco !== 'undefined'"):
            break
    else:
        raise RuntimeError("el editor de Wokwi no termino de cargar")
    await w.fijar_contenido("main.py", (FW / "main.py").read_text(encoding="utf-8"))
    log("archivos: %s" % await w.archivos())
    await w.fijar_contenido("diagram.json", (FW / "diagram.json").read_text(encoding="utf-8"))
    await asyncio.sleep(2)


async def explorar(segundos):
    async with Chrome(puerto=9342) as c:
        w = Wokwi(c)
        await preparar(c, w)
        await c.captura(TMP / "sim_cargado.png")
        await w.play()
        t0 = time.time()
        while time.time() - t0 < segundos:
            await asyncio.sleep(10)
            txt = await w.serie()
            log("serie (%d chars):\n%s" % (len(txt), txt[-1500:]))
        await c.mover_fuera()
        await c.captura(TMP / "sim_play.png")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--segundos", type=int, default=40)
    a = ap.parse_args()
    asyncio.run(explorar(a.segundos))
