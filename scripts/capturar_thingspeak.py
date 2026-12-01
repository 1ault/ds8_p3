# Captura el dashboard publico del canal de ThingSpeak (sin cursor: Chrome headless).
#
#   docs/capturas/thingspeak_01_canal.png      graficas de los 8 campos
#
# Uso:
#     python scripts/capturar_thingspeak.py
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parents[1]))
from cdp import Chrome  # noqa: E402
from backend.config import ruta_env  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
CAPT = RAIZ / "docs" / "capturas"


def env():
    return dict(l.split("=", 1) for l in ruta_env().read_text(encoding="utf-8").splitlines()
                if "=" in l and not l.startswith("#"))


LIMPIAR = r"""(() => {
  // banner de cookies, avisos y barra de navegacion: fuera de la captura
  for (const s of ['#onetrust-consent-sdk', '.cookie-banner', '#cookie_banner', '.alert',
                   '[class*=cookie]', '[id*=cookie]']) document.querySelectorAll(s).forEach(e => e.remove());
  document.body.style.overflow = 'visible';
  return document.querySelectorAll('iframe').length;
})()"""


async def main():
    canal = env().get("THINGSPEAK_CHANNEL")
    if not canal:
        raise SystemExit("THINGSPEAK_CHANNEL vacio en .env")
    async with Chrome(puerto=9380, ancho=1500, alto=1900) as c:
        await c.ir("https://thingspeak.mathworks.com/channels/%s" % canal, 12)
        n = await c.js(LIMPIAR)
        await asyncio.sleep(3)
        print("graficas (iframes):", n)
        # recorta desde el titulo del canal hasta el final de las 8 graficas
        caja = await c.js(r"""(() => {
          const t = document.querySelector('h1, .channel-title') || document.body;
          const ifr = [...document.querySelectorAll('iframe')];
          const y0 = Math.max(0, t.getBoundingClientRect().top + scrollY - 10);
          const y1 = ifr.length ? Math.max(...ifr.map(f => f.getBoundingClientRect().bottom + scrollY)) + 20
                                : document.body.scrollHeight;
          return [y0, y1, document.documentElement.scrollWidth];})()""")
        y0, y1, ancho = caja
        await c.captura(CAPT / "thingspeak_01_canal.png",
                        clip=(0, y0, ancho, y1 - y0))
        print("-> docs/capturas/thingspeak_01_canal.png")


if __name__ == "__main__":
    asyncio.run(main())
