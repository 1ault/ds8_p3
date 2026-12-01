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
           "mqtt_client.py", "net.py"]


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

    async def subir(self, rutas):
        # Usa el menu 'Upload file(s)...' interceptando el selector de archivos.
        await self.c.send("Page.setInterceptFileChooserDialog", enabled=True)
        await self.c.click(211, 64)                    # flecha del menu de archivos
        await asyncio.sleep(0.8)
        pos = await self.boton(texto="Upload file")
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
        return await self.c.js("monaco.editor.getModels().map(m=>m.uri.toString()+':'+m.getValueLength())")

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


async def preparar(c: Chrome, w: Wokwi):
    await c.ir(URL_NUEVO, 8)
    rutas = [FW / m for m in MODULOS if m != "main.py"]
    await w.subir(rutas)
    log("archivos: %s" % await w.archivos())
    await w.fijar_contenido("main.py", (FW / "main.py").read_text(encoding="utf-8"))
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
