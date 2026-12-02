# Renderiza firmware/diagram.json en Wokwi y guarda una captura del circuito.
#
# Ensancha el panel de simulacion (arrastrando el separador) y usa
# "Zoom to fit" para que el circuito ocupe toda la imagen.
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cdp import Chrome  # noqa: E402
from wokwi_sim import FW, TMP, URL_NUEVO, Wokwi  # noqa: E402


async def ajustar_vista(c, w, ancho_editor=8, alejar=0):
    # Arrastra el separador editor|simulacion y ajusta el zoom al circuito.
    #
    #     `alejar`: pasos de rueda hacia afuera (anclados arriba) para dejar libre la
    #     franja inferior que ocupa el monitor serie durante la simulacion.
    sep = await c.js("""(() => {const els=[...document.querySelectorAll('*')].filter(e=>{
        const r=e.getBoundingClientRect(); const cs=getComputedStyle(e);
        return r.width>0 && r.width<=12 && r.height>500 && /col-resize|ew-resize/.test(cs.cursor);});
        if(!els.length) return null; const r=els[0].getBoundingClientRect();
        return [r.x+r.width/2, r.y+r.height/2];})()""")
    if sep:
        await c.send("Input.dispatchMouseEvent", type="mousePressed", x=sep[0], y=sep[1], button="left", clickCount=1)
        for x in range(int(sep[0]), ancho_editor, -40):
            await c.send("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=sep[1], button="left")
        await c.send("Input.dispatchMouseEvent", type="mouseMoved", x=ancho_editor, y=sep[1], button="left")
        await c.send("Input.dispatchMouseEvent", type="mouseReleased", x=ancho_editor, y=sep[1], button="left", clickCount=1)
        await asyncio.sleep(0.8)
    pos = await w.boton(aria="Zoom, grid, and more")
    if pos:
        await c.click(*pos)
        await asyncio.sleep(0.6)
        fit = await w.boton(texto="Fit")
        if not fit:
            items = await c.js("[...document.querySelectorAll('li,[role=menuitem]')].map(e=>e.innerText.trim())")
            print("menu:", items)
        else:
            await c.click(*fit)
        await asyncio.sleep(0.5)
        await c.send("Input.dispatchKeyEvent", type="keyDown", key="Escape", code="Escape", windowsVirtualKeyCode=27)
        await c.send("Input.dispatchKeyEvent", type="keyUp", key="Escape", code="Escape", windowsVirtualKeyCode=27)
        await asyncio.sleep(0.8)
    for _ in range(alejar):
        await c.send("Input.dispatchMouseEvent", type="mouseWheel", x=c.ancho / 2, y=95,
                     deltaX=0, deltaY=100)
        await asyncio.sleep(0.5)
    await c.mover_fuera()
    await c.js("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
    await asyncio.sleep(0.5)
    return sep


async def main(salida):
    async with Chrome(puerto=9352) as c:
        w = Wokwi(c)
        await c.ir(URL_NUEVO, 20)   # el editor tarda en cargar
        await w.fijar_contenido("diagram.json", (FW / "diagram.json").read_text(encoding="utf-8"))
        await asyncio.sleep(3)
        print("separador:", await ajustar_vista(c, w))
        await c.captura(salida)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else str(TMP / "circuito.png")))
