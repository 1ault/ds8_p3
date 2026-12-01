# Mide en Wokwi la posicion de los pines (breadboard, Pico W y componentes).
#
# Recorre el DOM (incluidos shadow roots) buscando los elementos wokwi-* y lee
# su `pinInfo` (coordenadas de cada pin en unidades del diagrama). Con eso se
# coloca la Pico W y los componentes exactamente sobre los agujeros.
#
# Salida: .tmp/geometria.json
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cdp import Chrome  # noqa: E402
from wokwi_sim import URL_NUEVO, Wokwi  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]

TIPOS = ["wokwi-breadboard", "board-pi-pico-w", "wokwi-dht22", "wokwi-photoresistor-sensor",
         "wokwi-potentiometer", "wokwi-hc-sr04", "wokwi-pushbutton", "wokwi-relay-module",
         "wokwi-servo", "wokwi-resistor", "wokwi-rgb-led", "wokwi-buzzer", "wokwi-lcd1602",
         "wokwi-led", "wokwi-pushbutton-6mm", "wokwi-slide-switch"]

JS = r"""(() => {
  const out = {}; const seen = new Set();
  function walk(root){
    for (const e of root.querySelectorAll('*')) {
      const t = e.tagName.toLowerCase();
      if ((t.startsWith('wokwi-') || t.startsWith('board-')) && !seen.has(e)) {
        seen.add(e);
        const r = e.getBoundingClientRect();
        out[e.id || t + '_' + seen.size] = {tag: t, x: r.x, y: r.y, w: r.width, h: r.height,
          pins: (e.pinInfo || []).map(p => [p.name, p.x, p.y])};
      }
      if (e.shadowRoot) walk(e.shadowRoot);
    }
  }
  walk(document);
  return out;
})()"""


async def main():
    partes = [{"type": "board-pi-pico-w", "id": "pico", "top": 0, "left": -200, "attrs": {}}]
    x = 0
    for i, t in enumerate(TIPOS):
        if t == "board-pi-pico-w":
            continue
        partes.append({"type": t, "id": "p%d" % i, "top": 300, "left": x,
                       "attrs": {"pins": "i2c"} if t == "wokwi-lcd1602" else {}})
        x += 260
    diagrama = {"version": 1, "author": "m", "editor": "wokwi", "parts": partes, "connections": []}
    async with Chrome(puerto=9344) as c:
        w = Wokwi(c)
        await c.ir(URL_NUEVO, 8)
        await w.fijar_contenido("diagram.json", json.dumps(diagrama))
        await asyncio.sleep(4)
        geo = await c.js(JS)
        res = {"parts": partes, "dom": geo}
        (RAIZ / ".tmp" / "geometria.json").write_text(json.dumps(res, indent=1))
        for k, v in (geo or {}).items():
            print(k, v["tag"], len(v["pins"]), v["pins"][:4])


asyncio.run(main())
