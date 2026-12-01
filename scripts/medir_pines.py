# Mide la posicion de cada pin de cada parte (con su rotacion) en Wokwi.
#
# Para cada pin tiende un cable con un color unico hacia un LED de referencia y
# lee el punto inicial del <path> SVG: esa es la coordenada del pin en
# unidades del diagrama. Funciona tambien para partes que no exponen pinInfo
# (breadboard, Pico W, modulo rele).
#
# Uso como modulo: `await medir(partes, [("id","PIN"), ...])` -> {"id:PIN": (x, y)}
import asyncio
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cdp import Chrome  # noqa: E402
from wokwi_sim import URL_NUEVO, Wokwi  # noqa: E402

JS_PATHS = r"""(() => {
  const out=[]; const seen=new Set();
  function walk(root){ for(const e of root.querySelectorAll('path')){
     if(!seen.has(e)){ seen.add(e); out.push([e.getAttribute('d')||'', e.getAttribute('stroke')||'']); } }
     for(const e of root.querySelectorAll('*')) if(e.shadowRoot) walk(e.shadowRoot); }
  walk(document); return out;})()"""


def color(i):
    return "#%02x%02x%02x" % (1 + i // 250, 1 + i % 250, 7)


async def medir(partes, pines, puerto=9350):
    ref = {"type": "wokwi-led", "id": "zzref", "top": -900, "left": -900, "attrs": {}}
    conns = [["%s:%s" % p, "zzref:A", color(i), []] for i, p in enumerate(pines)]
    d = {"version": 1, "author": "m", "editor": "wokwi", "parts": partes + [ref],
         "connections": conns}
    async with Chrome(puerto=puerto) as c:
        w = Wokwi(c)
        await c.ir(URL_NUEVO, 8)
        await w.fijar_contenido("diagram.json", json.dumps(d))
        await asyncio.sleep(4)
        paths = await c.js(JS_PATHS)
    por_color = {}
    for dd, st in paths:
        por_color.setdefault(st.lower(), dd)
    res = {}
    for i, p in enumerate(pines):
        dd = por_color.get(color(i))
        if dd:
            n = re.findall(r"-?\d+\.?\d*", dd)
            res["%s:%s" % p] = (round(float(n[0]), 2), round(float(n[1]), 2))
    return res


if __name__ == "__main__":
    partes = json.loads(Path(sys.argv[1]).read_text())
    pines = [tuple(x.split(":")) for x in sys.argv[2].split(",")]
    print(json.dumps(asyncio.run(medir(partes, pines)), indent=1))
