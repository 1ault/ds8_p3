# Descarga el ZIP del proyecto generado por el propio Wokwi.
#
# Carga firmware/*.py + diagram.json en un proyecto nuevo de Wokwi y usa el
# menu SAVE > "Download project ZIP". Resultado: entregables/wokwi-project.zip
#
# Uso:
#     python scripts/descargar_zip_wokwi.py
import asyncio
import shutil
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cdp import Chrome  # noqa: E402
from wokwi_sim import RAIZ, Wokwi, preparar  # noqa: E402

DESTINO = RAIZ / "entregables"


async def main():
    tmp = RAIZ / ".tmp" / "descarga"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    async with Chrome(puerto=9364) as c:
        w = Wokwi(c)
        await preparar(c, w)
        await c.send("Browser.setDownloadBehavior", behavior="allow", downloadPath=str(tmp))
        await c.click(208, 20)
        await asyncio.sleep(1)
        pos = await w.boton(texto="Download project ZIP")
        await c.click(*pos)
        for _ in range(60):
            zips = list(tmp.glob("*.zip"))
            if zips:
                break
            await asyncio.sleep(0.5)
        await asyncio.sleep(1)
    zips = list(tmp.glob("*.zip"))
    if not zips:
        raise SystemExit("no se descargo el ZIP")
    DESTINO.mkdir(exist_ok=True)
    final = DESTINO / "Wokwi_EV_SmartCharge_PicoW.zip"
    shutil.copy(zips[0], final)
    with zipfile.ZipFile(final) as z:
        print("ZIP de Wokwi:", final.name, "->", z.namelist())


asyncio.run(main())
