"""Cliente minimo de Chrome DevTools Protocol (CDP) para capturas limpias.

Se usa Chrome en modo *headless*: no hay puntero del mouse ni overlays del
sistema, por lo que las capturas salen sin cursor ni resplandor alrededor.
"""

from __future__ import annotations

import asyncio
import base64
import json
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

import websockets

NAVEGADORES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
)


def encontrar_navegador() -> str:
    for ruta in NAVEGADORES:
        if Path(ruta).exists():
            return ruta
    raise SystemExit("No se encontro Chrome/Edge")


class Chrome:
    def __init__(self, puerto=9333, ancho=1920, alto=1080, headless=True):
        self.puerto = puerto
        self.ancho = ancho
        self.alto = alto
        self.headless = headless
        self.proc = None
        self.ws = None
        self._id = 0
        self._pend: dict[int, asyncio.Future] = {}
        self._eventos: list[dict] = []
        self._esperas: list[tuple[str, asyncio.Future]] = []
        self.perfil = Path(tempfile.mkdtemp(prefix="cdp-wokwi-"))

    async def __aenter__(self):
        args = [encontrar_navegador(),
                "--remote-debugging-port=%d" % self.puerto,
                "--user-data-dir=%s" % self.perfil,
                "--window-size=%d,%d" % (self.ancho, self.alto),
                "--no-first-run", "--no-default-browser-check",
                "--autoplay-policy=no-user-gesture-required",
                "--disable-background-timer-throttling",
                "--disable-renderer-backgrounding",
                "--disable-backgrounding-occluded-windows",
                "--hide-scrollbars", "--mute-audio",
                # El sandbox de Chrome falla cuando el proceso se lanza desde
                # una tarea automatizada (job object de Windows); en headless
                # no aporta aislamiento util y evita el cierre con 0x80000003.
                "--no-sandbox", "--disable-dev-shm-usage"]
        if self.headless:
            args.append("--headless=new")
        args.append("about:blank")
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
        url = None
        for _ in range(100):
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/json" % self.puerto,
                                            timeout=1) as r:
                    tabs = [t for t in json.load(r) if t["type"] == "page"]
                    if tabs:
                        url = tabs[0]["webSocketDebuggerUrl"]
                        break
            except OSError:
                pass
            await asyncio.sleep(0.2)
        if not url:
            raise RuntimeError("Chrome no abrio el puerto de depuracion")
        self.ws = await websockets.connect(url, max_size=64 * 1024 * 1024)
        self._lector = asyncio.create_task(self._leer())
        await self.send("Page.enable")
        await self.send("Runtime.enable")
        await self.send("DOM.enable")
        await self.send("Emulation.setDeviceMetricsOverride", width=self.ancho,
                        height=self.alto, deviceScaleFactor=1, mobile=False)
        return self

    async def __aexit__(self, *exc):
        try:
            await self.ws.close()
        except Exception:  # noqa: BLE001
            pass
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        shutil.rmtree(self.perfil, ignore_errors=True)

    async def _leer(self):
        async for raw in self.ws:
            msg = json.loads(raw)
            if "id" in msg and msg["id"] in self._pend:
                fut = self._pend.pop(msg["id"])
                if "error" in msg:
                    fut.set_exception(RuntimeError(str(msg["error"])))
                else:
                    fut.set_result(msg.get("result", {}))
            elif "method" in msg:
                self._eventos.append(msg)
                for nombre, fut in list(self._esperas):
                    if nombre == msg["method"] and not fut.done():
                        fut.set_result(msg.get("params", {}))
                        self._esperas.remove((nombre, fut))

    async def send(self, metodo, **params):
        self._id += 1
        fut = asyncio.get_running_loop().create_future()
        self._pend[self._id] = fut
        await self.ws.send(json.dumps({"id": self._id, "method": metodo, "params": params}))
        return await asyncio.wait_for(fut, 60)

    def esperar_evento(self, metodo):
        fut = asyncio.get_running_loop().create_future()
        self._esperas.append((metodo, fut))
        return fut

    async def js(self, expr, await_promise=True):
        r = await self.send("Runtime.evaluate", expression=expr,
                            awaitPromise=await_promise, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"].get("exception", {}).get(
                "description", str(r["exceptionDetails"])))
        return r.get("result", {}).get("value")

    async def ir(self, url, espera=4.0):
        await self.send("Page.navigate", url=url)
        await asyncio.sleep(espera)

    async def captura(self, ruta, clip=None):
        params = {"format": "png"}
        if clip:
            x, y, w, h = clip
            params["clip"] = {"x": x, "y": y, "width": w, "height": h, "scale": 1}
        r = await self.send("Page.captureScreenshot", **params)
        Path(ruta).parent.mkdir(parents=True, exist_ok=True)
        Path(ruta).write_bytes(base64.b64decode(r["data"]))
        return ruta

    async def click(self, x, y):
        for tipo in ("mousePressed", "mouseReleased"):
            await self.send("Input.dispatchMouseEvent", type=tipo, x=x, y=y,
                            button="left", clickCount=1)

    async def press(self, x, y, ms=300):
        await self.send("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y,
                        button="left", clickCount=1)
        await asyncio.sleep(ms / 1000)
        await self.send("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y,
                        button="left", clickCount=1)

    async def mover_fuera(self):
        """Saca el puntero virtual del lienzo (evita tooltips en la captura)."""
        await self.send("Input.dispatchMouseEvent", type="mouseMoved", x=self.ancho - 2,
                        y=self.alto - 2)
