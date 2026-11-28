"""Exploracion: lista botones y estructura del editor de Wokwi."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cdp import Chrome  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / ".tmp"


async def main():
    async with Chrome(puerto=9341) as c:
        await c.ir("https://wokwi.com/projects/new/micropython-pi-pico-w", 8)
        botones = await c.js("""[...document.querySelectorAll('button,[role=button],[role=menuitem]')].map(b=>{const r=b.getBoundingClientRect();return [b.innerText.trim().slice(0,30), b.getAttribute('aria-label'), b.title, Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]})""")
        print(json.dumps(botones, ensure_ascii=False))
        await c.captura(OUT / "explore1.png")


asyncio.run(main())
