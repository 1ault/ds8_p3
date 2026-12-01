# Mide coordenadas de agujeros del breadboard y pines de la Pico W.
#
# El breadboard y la Pico W de Wokwi no exponen `pinInfo`, asi que se tiende un
# cable desde un LED (cuyas coordenadas si se conocen) hasta cada pin buscado y
# se lee el extremo del <path> SVG del cable. Se convierte a unidades del
# diagrama usando el LED como referencia.
#
# Salida: .tmp/agujeros.json  {"bb1:1t.a": [x, y], "pico:GP0": [x, y], ...}
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cdp import Chrome  # noqa: E402
from wokwi_sim import URL_NUEVO, Wokwi  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]

OBJETIVOS_VIEJOS = (["bb1:%dt.a" % c for c in (1, 2, 10, 30, 63)] +
             ["bb1:1t.e", "bb1:1b.f", "bb1:1b.j", "bb1:2b.j"] +
             ["bb1:tp.1", "bb1:tp.2", "bb1:tp.5", "bb1:tp.6", "bb1:tp.50", "bb1:tn.1", "bb1:tn.2",
              "bb1:bp.1", "bb1:bn.1", "bb1:bn.2", "bb1:bn.50"] +
             ["pico:GP0", "pico:GP1", "pico:GND.1", "pico:GP15", "pico:GP16", "pico:VBUS",
              "pico:VSYS", "pico:GND.8", "pico:3V3", "pico:GP28", "pico:GP22", "pico:GP26",
              "pico:GP27", "pico:GND.3", "pico:GND.4", "pico:GND.5", "pico:GND.6", "pico:GND.7",
              "pico:GND.2", "pico:3V3_EN", "pico:ADC_VREF", "pico:RUN"])

OBJETIVOS = ["pico:GP0", "pico:GP15", "pico:VBUS", "pico:GP16", "pico:GP1"]
ROT = int(sys.argv[1]) if len(sys.argv) > 1 else 270

JS_PATHS = r"""(() => {
  const out=[]; const seen=new Set();
  function walk(root){ for(const e of root.querySelectorAll('*')){
     if(e.tagName.toLowerCase()==='path' && !seen.has(e)){ seen.add(e);
       const d=e.getAttribute('d')||''; const sw=e.getAttribute('stroke-width')||getComputedStyle(e).strokeWidth;
       if(/^M/.test(d)) { const ctm=e.getScreenCTM(); out.push({d, a:ctm?[ctm.a,ctm.d,ctm.e,ctm.f]:null, stroke:e.getAttribute('stroke')||getComputedStyle(e).stroke}); } }
     if(e.shadowRoot) walk(e.shadowRoot);} }
  walk(document); return out;})()"""

JS_LED = r"""(() => { let r=null; function walk(root){ for(const e of root.querySelectorAll('*')){
  if(e.tagName.toLowerCase()==='wokwi-led'){ const b=e.getBoundingClientRect(); r=[b.x,b.y,b.width,b.height, e.pinInfo.map(p=>[p.name,p.x,p.y])]; }
  if(e.shadowRoot) walk(e.shadowRoot);} } walk(document); return r;})()"""


async def main():
    res = {}
    async with Chrome(puerto=9346) as c:
        w = Wokwi(c)
        await c.ir(URL_NUEVO, 8)
        for i in range(0, len(OBJETIVOS), 1):
            obj = OBJETIVOS[i]
            d = {"version": 1, "author": "m", "editor": "wokwi", "parts": [
                {"type": "wokwi-breadboard", "id": "bb1", "top": 0, "left": 0, "attrs": {}},
                {"type": "board-pi-pico-w", "id": "pico", "top": 300, "left": 0, "rotate": ROT, "attrs": {}},
                {"type": "wokwi-led", "id": "ref", "top": -200, "left": -200, "attrs": {"color": "magenta"}}],
                "connections": [["ref:A", obj, "magenta", []]]}
            await w.fijar_contenido("diagram.json", json.dumps(d))
            await asyncio.sleep(1.5)
            led = await c.js(JS_LED)
            paths = await c.js(JS_PATHS)
            cand = [p for p in paths if "magenta" in str(p["stroke"]) or "255, 0, 255" in str(p["stroke"])]
            res[obj] = {"led": led, "paths": cand[:3]}
            print(obj, cand[:1], led[:2] if led else None, flush=True)
    (RAIZ / ".tmp" / "pico_rot.json").write_text(json.dumps(res, indent=1))


asyncio.run(main())
