"""Genera firmware/diagram.json con un montaje ORDENADO sobre breadboard.

Montaje (como en un protoboard real):
  * La Pico W va INSERTADA en el breadboard, cruzando el canal central:
    sus pines GP16..VBUS quedan en la fila c (mitad superior) y GP0..GP15 en
    la fila h (mitad inferior), columnas 22 a 41. Cada pin "es dueno" de su
    columna de 5 agujeros.
  * Cada componente se cablea al agujero libre de la columna de su pin
    (fila a arriba, fila j abajo): asi se ve directo "que va con que".
  * Rieles:  superior + = 3V3 / - = GND   ·   inferior + = 5V (VBUS) / - = GND.
  * Arriba: sensores, LED de estado y pulsadores.  Abajo: actuadores de potencia.
  * Colores: rojo = 3V3/5V, negro = GND, el resto = senal (un color por senal).
  * Los cables corren en "carriles" horizontales escalonados para no cruzarse.

La geometria de agujeros se midio en Wokwi (scripts/medir_pines.py):
paso 9.6 px; fila a y=51 ... fila j y=156.6; rieles cada 9.6 con hueco cada 5.

Uso:
    python scripts/generar_diagrama.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

RAIZ = Path(__file__).resolve().parents[1]
SALIDA = RAIZ / "firmware" / "diagram.json"
CACHE = RAIZ / ".tmp" / "pines_medidos.json"

# ---------------------------------------------------------------- geometria
FILAS = {"a": 51, "b": 60.6, "c": 70.2, "d": 79.8, "e": 89.4,
         "f": 118.2, "g": 127.8, "h": 137.4, "i": 147, "j": 156.6}
RIEL_Y = {"tp": 12.3, "tn": 22.3, "bp": 186.3, "bn": 196.3}


def col_x(c):
    return 26 + (c - 1) * 9.6


def hueco(c, fila):
    mitad = "t" if fila in "abcde" else "b"
    return "bb1:%d%s.%s" % (c, mitad, fila), (col_x(c), FILAS[fila])


def riel_x(n):
    return 46 + (n - 1) * 9.6 + ((n - 1) // 5) * 9.6


def riel_cercano(nombre, x, usados):
    """Agujero del riel mas cercano a x que no este ocupado."""
    mejor = min((n for n in range(1, 51) if (nombre, n) not in usados),
                key=lambda n: abs(riel_x(n) - x))
    usados.add((nombre, mejor))
    return "bb1:%s.%d" % (nombre, mejor), (riel_x(mejor), RIEL_Y[nombre])


# Pico W rotada 270: USB a la izquierda; columna = C0 + indice
C0 = 22
PICO_ARRIBA = ["VBUS", "VSYS", "GND.8", "3V3_EN", "3V3", "ADC_VREF", "GP28", "GND.7",
               "GP27", "GP26", "RUN", "GP22", "GND.6", "GP21", "GP20", "GP19", "GP18",
               "GND.5", "GP17", "GP16"]
PICO_ABAJO = ["GP0", "GP1", "GND.1", "GP2", "GP3", "GP4", "GP5", "GND.2", "GP6", "GP7",
              "GP8", "GP9", "GND.3", "GP10", "GP11", "GP12", "GP13", "GND.4", "GP14", "GP15"]


def col_pico(pin):
    if pin in PICO_ARRIBA:
        return C0 + PICO_ARRIBA.index(pin), "a"
    return C0 + PICO_ABAJO.index(pin), "j"


# ------------------------------------------------------------------- partes
def P(tipo, id_, left, top, rotate=0, **attrs):
    d = {"type": tipo, "id": id_, "top": top, "left": left, "attrs": attrs}
    if rotate:
        d["rotate"] = rotate
    return d


PARTES = [
    P("wokwi-breadboard", "bb1", 0, 0),
    # Pico W insertada: GP0 en (col 22, fila h) y VBUS en (col 22, fila c)
    P("board-pi-pico-w", "pico", col_x(C0) + 47.15, 137.4 - 132.95, 270,
      env="micropython-20260406-v1.28.0"),
    # ---------------- ARRIBA: sensores, estado y pulsadores --------------
    P("wokwi-dht22", "dht1", 10, -245, temperature="31", humidity="58"),
    P("wokwi-potentiometer", "pot1", 85, -205, value="350"),
    P("wokwi-photoresistor-sensor", "ldr1", 130, -235, 90, lux="800"),
    P("wokwi-rgb-led", "rgb1", 318, -265, common="cathode"),
    P("wokwi-resistor", "rR", 0, 0, 90, value="220"),
    P("wokwi-resistor", "rG", 0, 0, 90, value="220"),
    P("wokwi-resistor", "rB", 0, 0, 90, value="220"),
    P("wokwi-pushbutton", "btnE", 410, -175, 90, color="red", bounce="0", label="E-STOP"),
    P("wokwi-pushbutton", "btnS", 480, -175, 90, color="green", bounce="0", label="SESION"),
    P("wokwi-hc-sr04", "sonar1", 545, -205, distance="35"),
    # ---------------- ABAJO: actuadores ----------------------------------
    P("wokwi-relay-module", "relay1", 40, 300, 90),
    P("wokwi-resistor", "rEV", 0, 0, 90, value="220"),
    P("wokwi-led", "ledEV", 0, 0, color="yellow", label="Salida EV"),
    P("wokwi-servo", "servo1", 200, 290, 0, horn="single"),
    P("wokwi-lcd1602", "lcd1", 360, 290, pins="i2c"),
    P("wokwi-buzzer", "bz1", 650, 300, 180, volume="0.05"),
]

# Senales: (parte, pin del componente, pin de la Pico, color)
SENALES = [
    ("dht1", "SDA", "GP28", "green"),
    ("pot1", "SIG", "GP27", "purple"),
    ("ldr1", "AO", "GP26", "orange"),
    ("rR", "2", "GP22", "red"),          # via resistencia -> LED R
    ("rG", "2", "GP21", "green"),
    ("rB", "2", "GP20", "blue"),
    ("btnE", "1.r", "GP19", "white"),
    ("btnS", "1.r", "GP18", "limegreen"),
    ("sonar1", "TRIG", "GP17", "blue"),
    ("sonar1", "ECHO", "GP16", "gold"),
    ("relay1", "IN", "GP2", "orange"),
    ("servo1", "PWM", "GP3", "orange"),
    ("lcd1", "SDA", "GP4", "blue"),
    ("lcd1", "SCL", "GP5", "gold"),
    ("bz1", "2", "GP6", "purple"),
]

# Alimentacion: (parte, pin, riel)
POTENCIA = [
    ("dht1", "VCC", "tp"), ("dht1", "GND", "tn"),
    ("pot1", "VCC", "tp"), ("pot1", "GND", "tn"),
    ("ldr1", "VCC", "tp"), ("ldr1", "GND", "tn"),
    ("rgb1", "COM", "tn"),
    ("btnE", "2.r", "tn"), ("btnS", "2.r", "tn"),
    ("sonar1", "VCC", "tp"), ("sonar1", "GND", "tn"),
    ("relay1", "VCC", "bp"), ("relay1", "GND", "bn"), ("relay1", "COM", "bp"),
    ("servo1", "V+", "bp"), ("servo1", "GND", "bn"),
    ("lcd1", "VCC", "bp"), ("lcd1", "GND", "bn"),
    ("bz1", "1", "bn"),
    ("ledEV", "C", "bn"),
]

# Uniones directas entre componentes (cortas, fuera del breadboard)
DIRECTAS = [
    ("rgb1:R", "rR:1", "red"), ("rgb1:G", "rG:1", "green"), ("rgb1:B", "rB:1", "blue"),
    ("relay1:NO", "rEV:1", "gold"), ("rEV:2", "ledEV:A", "gold"),
]

# Pines cuya posicion hay que medir
A_MEDIR = sorted({(p, n) for p, n, *_ in SENALES} | {(p, n) for p, n, _ in POTENCIA}
                 | {tuple(a.split(":")) for a, b, _ in DIRECTAS}
                 | {tuple(b.split(":")) for a, b, _ in DIRECTAS})


def ajustar(partes, pos):
    """Alinea resistencias/LED con los pines a los que se unen (snap)."""
    por_id = {p["id"]: p for p in partes}

    def mover(id_, dx, dy):
        por_id[id_]["left"] = round(por_id[id_]["left"] + dx, 2)
        por_id[id_]["top"] = round(por_id[id_]["top"] + dy, 2)
        for k in list(pos):
            if k.startswith(id_ + ":"):
                pos[k] = (round(pos[k][0] + dx, 2), round(pos[k][1] + dy, 2))

    # resistencias del RGB: verticales justo debajo de cada pata
    # (escalonadas en altura: las patas estan a 9 px y la resistencia es mas ancha)
    for pata, res, baja in (("R", "rR", 14), ("G", "rG", 40), ("B", "rB", 66)):
        px, py = pos["rgb1:" + pata]
        rx, ry = pos[res + ":1"]
        mover(res, px - rx, py + baja - ry)
    # resistencia y LED de la salida EV a la derecha del rele
    nx, ny = pos["relay1:NO"]
    rx, ry = pos["rEV:1"]
    mover("rEV", nx - 45 - rx, ny + 10 - ry)
    ax, ay = pos["ledEV:A"]
    r2x, r2y = pos["rEV:2"]
    mover("ledEV", r2x - ax, r2y + 14 - ay)


def construir(pos):
    conns = []
    usados = set()

    # 1. Pico insertada en el breadboard (conexiones invisibles "$bb")
    for i, pin in enumerate(PICO_ARRIBA):
        conns.append(["pico:" + pin, "bb1:%dt.c" % (C0 + i), "", []])
    for i, pin in enumerate(PICO_ABAJO):
        conns.append(["pico:" + pin, "bb1:%db.h" % (C0 + i), "", []])

    # 2. puentes de alimentacion desde la Pico a los rieles
    for pin, riel in (("3V3", "tp"), ("GND.8", "tn"), ("GND.1", "bn"), ("GND.4", "bn"),
                      ("GND.5", "tn")):
        c, fila = col_pico(pin)
        h, (hx, hy) = hueco(c, fila)
        r, _ = riel_cercano(riel, hx, usados)
        conns.append([h, r, "red" if riel.endswith("p") else "black", []])
    # VBUS (arriba) -> riel inferior + (5V): rodea la Pico por la izquierda
    h, (hx, _) = hueco(C0, "b")
    r, (rx, _) = riel_cercano("bp", col_x(C0 - 3), usados)
    conns.append([h, r, "red", ["h-%g" % round(hx - col_x(C0 - 3), 2), "v%g" % round(RIEL_Y["bp"] - FILAS["b"], 2)]])

    # 3. senales con carriles escalonados
    def carriles(lista, arriba):
        # izquierda y derecha del hueco: el mas lejano usa el carril mas cercano a la placa
        izq = sorted([s for s in lista if s[3] < s[5]], key=lambda s: -(s[5] - s[3]))
        der = sorted([s for s in lista if s[3] >= s[5]], key=lambda s: -(s[3] - s[5]))
        for grupo in (izq, der):
            for k, (parte, pin, gp, px, py, hx, hy, color) in enumerate(grupo):
                if arriba:
                    lane = -8 - 7 * k
                else:
                    lane = 216 + 7 * k
                h, _ = hueco(*col_pico(gp))
                lateral = PINES_LATERALES.get((parte, pin)) or 0
                ruta = ["v%g" % round(lane - py, 2), "h%g" % round(hx - px - lateral, 2)]
                if lateral:
                    ruta = ["h%g" % lateral] + ruta
                conns.append(["%s:%s" % (parte, pin), h, color, ruta])

    arriba, abajo = [], []
    for parte, pin, gp, color in SENALES:
        px, py = pos["%s:%s" % (parte, pin)]
        c, fila = col_pico(gp)
        hx, hy = col_x(c), FILAS[fila]
        (arriba if fila == "a" else abajo).append((parte, pin, gp, px, py, hx, hy, color))
    carriles(arriba, True)
    carriles(abajo, False)

    # 4. alimentacion de cada componente al riel mas cercano (cable recto)
    for parte, pin, riel in POTENCIA:
        px, py = pos["%s:%s" % (parte, pin)]
        r, (rx, ry) = riel_cercano(riel, px, usados)
        color = "red" if riel.endswith("p") else "black"
        lateral = PINES_LATERALES.get((parte, pin))
        ruta = ["h%g" % lateral] if lateral else []
        conns.append(["%s:%s" % (parte, pin), r, color, ruta])

    # 5. uniones directas
    for a, b, color in DIRECTAS:
        conns.append([a, b, color, []])
    return conns


# Pines que salen por un costado: primero se separan horizontalmente
PINES_LATERALES = {
    ("lcd1", "SDA"): -14, ("lcd1", "SCL"): -22, ("lcd1", "VCC"): -30, ("lcd1", "GND"): -38,
    ("servo1", "PWM"): -14, ("servo1", "V+"): -22, ("servo1", "GND"): -30,
}


def main():
    if "--remedir" in sys.argv or not CACHE.exists():
        from medir_pines import medir

        pos = asyncio.run(medir(PARTES, A_MEDIR))
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_text(json.dumps(pos, indent=1))
    pos = {k: tuple(v) for k, v in json.loads(CACHE.read_text()).items()}
    faltan = ["%s:%s" % p for p in A_MEDIR if "%s:%s" % p not in pos]
    if faltan:
        raise SystemExit("no se midieron: %s" % faltan)
    partes = json.loads(json.dumps(PARTES))
    ajustar(partes, pos)
    conns = construir(pos)
    diagrama = {"version": 1, "author": "DS8 - Proyecto Final (Smart EV Charging)",
                "editor": "wokwi", "parts": partes, "connections": conns,
                "dependencies": {}}
    SALIDA.write_text(json.dumps(diagrama, indent=2), encoding="utf-8")
    print("diagram.json: %d partes, %d conexiones" % (len(partes), len(conns)))


if __name__ == "__main__":
    main()
