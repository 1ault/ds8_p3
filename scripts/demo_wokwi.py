# Demostracion completa automatizada (Wokwi + backend + panel) con capturas.
#
# Requiere el backend corriendo (python -m backend.main). Abre dos Chrome
# headless: uno con la simulacion de Wokwi y otro con el panel local. Recorre
# los escenarios de la microrred e interactua con los componentes como lo haria
# una persona (sliders de los sensores, pulsadores, comandos del panel). Las
# capturas salen sin cursor ni overlays (headless).
#
# Uso:
#     python scripts/demo_wokwi.py [--sin-capturas]

from __future__ import annotations

import argparse
import base64
import asyncio
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parents[1]))
from cdp import Chrome  # noqa: E402
from backend.config import cargar, ruta_env  # noqa: E402
from ver_circuito import ajustar_vista  # noqa: E402
from wokwi_sim import CAPT, TMP, Wokwi, log, preparar  # noqa: E402

PANEL = "http://127.0.0.1:%d" % cargar().web_port


def basic_auth():
    # Cabecera Basic con el usuario y la clave del panel (se leen del .env).
    cfg = cargar()
    par = ("%s:%s" % (cfg.panel_user, cfg.panel_password)).encode("utf-8")
    return "Basic " + base64.b64encode(par).decode("ascii")


class SinRedireccion(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def cookie_de_sesion():
    # Entra por /login como lo haria una persona y devuelve la cookie firmada.
    cfg = cargar()
    datos = urllib.parse.urlencode({"usuario": cfg.panel_user,
                                    "clave": cfg.panel_password}).encode()
    abridor = urllib.request.build_opener(SinRedireccion)
    try:
        abridor.open(PANEL + "/login", datos, timeout=10)
    except urllib.error.HTTPError as e:
        cabecera = e.headers.get("Set-Cookie", "")
    else:
        cabecera = ""
    if "=" not in cabecera:
        raise SystemExit("no pude entrar al panel: revisa PANEL_USER/PANEL_PASSWORD")
    nombre, valor = cabecera.split(";", 1)[0].split("=", 1)
    return nombre, valor


async def entrar_al_panel(panel):
    # Deja la cookie de sesion en el Chrome del panel antes de abrirlo.
    nombre, valor = await asyncio.to_thread(cookie_de_sesion)
    await panel.send("Network.enable")
    await panel.send("Network.setCookie", name=nombre, value=valor,
                     url=PANEL + "/", httpOnly=True)
    log("sesion del panel lista")

JS_RECTS = r"""(() => {const out={}; function walk(root){ for(const e of root.querySelectorAll('*')){
  const t=e.tagName.toLowerCase(); if(t.startsWith('wokwi-') && e.id){const r=e.getBoundingClientRect();
  out[e.id]=[r.x,r.y,r.width,r.height];}
  if(e.shadowRoot) walk(e.shadowRoot);} } walk(document); return out;})()"""


class Demo:
    def __init__(self, sim: Chrome, panel: Chrome, capturar=True):
        self.sim = sim
        self.panel = panel
        self.w = Wokwi(sim)
        self.capturar = capturar
        self.rects = {}
        self.n = 0

    async def centro(self, pid):
        self.rects = await self.sim.js(JS_RECTS)
        x, y, w, h = self.rects[pid]
        return x + w / 2, y + h / 2

    async def slider(self, pid, valores):
        # Abre el editor del componente y fija sus sliders (en orden).
        await self.sim.click(*await self.centro(pid))
        await asyncio.sleep(0.8)
        ok = await self.sim.js("""(() => {const vals=%s; const ins=[...document.querySelectorAll('input[type=range]')];
          const set=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
          vals.forEach((v,i)=>{ if(v===null||!ins[i]) return; set.call(ins[i], v);
            ins[i].dispatchEvent(new Event('input',{bubbles:true})); ins[i].dispatchEvent(new Event('change',{bubbles:true}));});
          return ins.length;})()""" % json.dumps(valores))
        await asyncio.sleep(0.4)
        return ok

    async def cerrar_popup(self):
        await self.sim.send("Input.dispatchKeyEvent", type="keyDown", key="Escape", code="Escape",
                            windowsVirtualKeyCode=27)
        await self.sim.send("Input.dispatchKeyEvent", type="keyUp", key="Escape", code="Escape",
                            windowsVirtualKeyCode=27)
        # click en una zona vacia del lienzo para cerrar cualquier editor
        await self.sim.click(self.sim.ancho - 60, 140)
        await asyncio.sleep(0.4)
        await self.sim.mover_fuera()

    async def potenciometro(self, valor):
        # Gira el potenciometro (0..1023) via el propio elemento de Wokwi.
        return await self.sim.js("""(() => {let el=null; (function walk(r){for(const e of r.querySelectorAll('*')){
            if(e.id==='pot1') el=e; if(e.shadowRoot) walk(e.shadowRoot);}})(document);
          if(!el) return false; el.value=%d; el.dispatchEvent(new InputEvent('input',{bubbles:true,composed:true,detail:el.value}));
          return el.value;})()""" % valor)

    async def pulsar(self, pid, ms=250):
        x, y = await self.centro(pid)
        await self.sim.press(x, y, ms)
        await asyncio.sleep(0.3)
        await self.sim.mover_fuera()

    async def comando(self, cmd, args=None):
        req = urllib.request.Request(PANEL + "/api/comando", method="POST",
                                     data=json.dumps({"cmd": cmd, "args": args or {}}).encode(),
                                     headers={"Content-Type": "application/json",
                                              "Authorization": basic_auth()})
        res = await asyncio.to_thread(lambda: json.load(urllib.request.urlopen(req, timeout=20)))
        log("comando %s %s -> %s" % (cmd, args or "", res))
        return res

    async def talkback(self, texto):
        # Encola un comando en ThingSpeak TalkBack (como lo haria el operador).
        env = dict(l.split("=", 1) for l in ruta_env().read_text(
            encoding="utf-8").splitlines() if "=" in l and not l.startswith("#"))
        tid, key = env.get("THINGSPEAK_TALKBACK_ID"), env.get("THINGSPEAK_TALKBACK_KEY")
        if not tid or not key:
            log("TalkBack sin configurar: se omite")
            return False
        datos = urllib.parse.urlencode({"api_key": key, "command_string": texto}).encode()
        url = "https://api.thingspeak.com/talkbacks/%s/commands.json" % tid
        res = await asyncio.to_thread(lambda: json.load(urllib.request.urlopen(url, datos, timeout=20)))
        log("TalkBack <- '%s' (id %s)" % (texto, res.get("id")))
        return True

    async def esperar_serie(self, texto, timeout=90):
        # Espera hasta que el monitor serie muestre `texto`.
        t0 = time.time()
        while time.time() - t0 < timeout:
            if texto in await self.w.serie():
                log("serie: '%s' tras %.0f s" % (texto, time.time() - t0))
                return True
            await asyncio.sleep(1)
        log("AVISO: no aparecio '%s'" % texto)
        return False

    async def serie(self, n=8):
        lineas = [l for l in (await self.w.serie()).split("\n") if l.strip()]
        for l in lineas[-n:]:
            print("    | " + l)

    async def foto(self, nombre, panel=False):
        if not self.capturar:
            return
        if panel:
            await self.panel.ir(PANEL, 4)
            await self.panel.captura(CAPT / nombre)
        else:
            await self.cerrar_popup()
            await self.sim.captura(CAPT / nombre)
        log("captura %s" % nombre)

    async def esperar(self, s, motivo=""):
        log("esperando %ds %s" % (s, motivo))
        await asyncio.sleep(s)


async def guion(d: Demo):
    # 0. Arranque: WiFi -> reloj -> MQTT. Se espera a que el nodo este en linea.
    await d.esperar_serie("evento online")
    await d.esperar(6, "(primeras lecturas)")
    await d.serie(12)
    await d.foto("wokwi_01_arranque_conectado.png")

    # 1. Vehiculo en la plaza (35 cm) -> CONNECTED. Pulsador SESION (IRQ) -> CHARGING
    await d.pulsar("btnS")
    await d.esperar(7, "(sesion iniciada por IRQ)")
    await d.serie()
    await d.foto("wokwi_02_cargando.png")
    await d.foto("panel_01_cargando.png", panel=True)

    # 2. Nublado (10 lux) + demanda del edificio 6.8 kW -> carga limitada por la red
    await d.slider("ldr1", [1.0])
    await d.cerrar_popup()
    await d.potenciometro(700)
    await d.esperar(8, "(nublado y demanda alta)")
    await d.serie()
    await d.foto("wokwi_03_limitado_por_red.png")

    # 3. Pico de demanda casi de noche -> sobrecarga de red y PAUSA
    await d.slider("ldr1", [0.0])
    await d.cerrar_popup()
    await d.potenciometro(1023)
    await d.esperar(8, "(pico de demanda)")
    await d.serie()
    await d.foto("wokwi_04_sobrecarga_pausa.png")
    await d.foto("panel_02_sobrecarga.png", panel=True)

    # 4. Modo eco desde el panel + sol pleno y poca demanda -> carga 100 % solar
    await d.comando("set_mode", {"mode": "eco"})
    await d.slider("ldr1", [5.0])
    await d.cerrar_popup()
    await d.potenciometro(150)
    await d.esperar(8, "(sol pleno, modo eco)")
    await d.serie()
    await d.foto("wokwi_05_carga_solar_eco.png")
    await d.foto("panel_03_modo_eco_solar.png", panel=True)

    # 5. Respuesta a la demanda: la distribuidora limita el cargador a 2 kW
    await d.comando("set_mode", {"mode": "normal"})
    await d.comando("demand_response", {"limit_kw": 2.0})
    await d.esperar(7)
    await d.serie(4)
    await d.foto("wokwi_06_respuesta_demanda.png")
    await d.foto("panel_04_respuesta_demanda.png", panel=True)
    await d.comando("demand_response", {"limit_kw": None})

    # 6. Sobretemperatura del cargador (DHT22 a 62 C) -> FAULT + sirena
    await d.slider("dht1", [62, None])
    await d.cerrar_popup()
    await d.esperar(6, "(sobretemperatura)")
    await d.serie()
    await d.foto("wokwi_07_falla_temperatura.png")
    await d.slider("dht1", [30, None])
    await d.cerrar_popup()
    await d.esperar(4)
    await d.comando("reset")
    await d.esperar(3)

    # 7. Nueva sesion remota y PARADA DE EMERGENCIA por interrupcion de hardware
    await d.comando("start")
    await d.esperar(6)
    await d.pulsar("btnE")
    await d.esperar(4, "(E-STOP)")
    await d.serie()
    await d.foto("wokwi_08_estop.png")
    await d.foto("panel_05_falla_estop.png", panel=True)
    await d.pulsar("btnS")            # en FAULT el pulsador de sesion = reset local
    await d.esperar(4)

    # 8. Historial local almacenado en la flash de la Pico W
    await d.comando("history", {"n": 5})
    await d.comando("ping")

    # 8b. Comando desde la NUBE: se encola en ThingSpeak TalkBack; el backend lo
    #     recoge (execute.json), lo publica por MQTT y el nodo responde con ACK.
    if await d.talkback("set_limit:7.5"):
        await d.esperar_serie("comando set_limit (thingspeak)", timeout=60)
        await d.esperar(4)
        await d.serie(6)
        await d.foto("wokwi_10_comando_talkback.png")
        await d.foto("panel_07_comando_nube.png", panel=True)
        await d.talkback("set_limit:9")
        await d.esperar(20, "(TalkBack restablece el limite a 9 kW)")

    # 9. El vehiculo se va (sonar 250 cm) -> AVAILABLE
    await d.slider("sonar1", [250])
    await d.cerrar_popup()
    await d.esperar(6, "(vehiculo se retira)")
    await d.serie(10)
    await d.foto("wokwi_09_plaza_libre.png")
    await d.foto("panel_06_final.png", panel=True)


async def principal(capturar):
    CAPT.mkdir(parents=True, exist_ok=True)
    async with Chrome(puerto=9370) as sim, Chrome(puerto=9371, ancho=1600, alto=1000) as panel:
        w = Wokwi(sim)
        await entrar_al_panel(panel)
        # Simulacion de prueba que no se guarda: lleva la clave real para que
        # la Pico acepte los comandos firmados del backend.
        await preparar(sim, w, con_clave=True)
        await ajustar_vista(sim, w)
        if capturar:
            await sim.captura(CAPT / "wokwi_00_circuito_actual.png")
        d = Demo(sim, panel, capturar)
        for intento in range(1, 4):
            await w.play()
            await asyncio.sleep(3)
            await ajustar_vista(sim, w, alejar=3)   # deja libre la franja del monitor serie
            # En Wokwi web la Pico tarda: Wi-Fi, reloj y MQTT con TLS pueden
            # llevar varios minutos.
            if await d.esperar_serie("evento online", timeout=300):
                break
            # la red Wokwi-GUEST a veces no entrega IP: se reinicia la simulacion
            log("intento %d sin red: reiniciando la simulacion" % intento)
            parar = await w.boton(aria="Stop the simulation")
            if parar:
                await sim.click(*parar)
            await asyncio.sleep(3)
        else:
            raise SystemExit("la Pico W no logro conectarse a la red en 3 intentos")
        t0 = time.time()
        await guion(d)
        log("demo completa en %.0f s" % (time.time() - t0))
        (TMP / "serie_demo.txt").write_text(await w.serie(), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sin-capturas", action="store_true")
    a = ap.parse_args()
    asyncio.run(principal(not a.sin_capturas))
