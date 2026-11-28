"""Genera firmware/diagram.json: montaje ORDENADO en DOS breadboards.

Como en un protoboard real, los componentes van INSERTADOS:

  bb2 (arriba) - "placa de entradas y senalizacion"
    * Sensores con sus patas en la fila f (el cuerpo queda sobre la mitad
      superior): DHT22, potenciometro, modulo LDR y HC-SR04.
    * Pulsadores E-STOP y SESION cruzando el canal central (filas c y h).
    * LED RGB con las patas en la fila a/b y sus 3 resistencias de 220 ohm
      verticales cruzando el canal (fila d -> fila h).
    * Rieles inferiores: + = 3V3, - = GND (alimentados desde bb1).
      Riel superior -: GND (para el comun del LED RGB).

  bb1 (abajo) - "placa del controlador"
    * Pico W insertada cruzando el canal (columnas 22-41).
    * Resistencia + LED amarillo de la salida EV (lado izquierdo).
    * Rieles: superior + = 3V3 / - = GND, inferior + = 5V (VBUS) / - = GND.
    * Debajo: modulos de potencia (rele, servo, LCD I2C, buzzer).

Cableado:
  * Cada senal baja RECTA desde la columna del componente en bb2 (fila j),
    corre por un carril horizontal propio entre las dos placas y baja RECTA
    a la columna del pin de la Pico (fila a). Los carriles se asignan con una
    busqueda que garantiza CERO cruces.
  * Alimentacion: cable vertical corto desde la columna al riel de abajo.
  * Colores: rojo = 3V3/5V, negro = GND, resto = senal (uno por senal).

La geometria (paso 9.6 px, filas, rieles y posicion de cada pata) se midio en
Wokwi con scripts/medir_pines.py.

Uso:
    python scripts/generar_diagrama.py [--remedir]
"""

from __future__ import annotations

import asyncio
import itertools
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
Y_BB2 = -330          # top de la placa superior (deja ~110 px de carriles)


def col_x(c):
    return 26 + (c - 1) * 9.6


def riel_x(n):
    return 46 + (n - 1) * 9.6 + ((n - 1) // 5) * 9.6


def riel_de_col(c):
    """Agujero de riel que queda justo debajo/encima de la columna c."""
    for n in range(1, 51):
        if abs(riel_x(n) - col_x(c)) < 2:
            return n
    raise ValueError("la columna %d cae en un hueco del riel" % c)


def hueco(bb, c, fila):
    mitad = "t" if fila in "abcde" else "b"
    y0 = Y_BB2 if bb == "bb2" else 0
    return "%s:%d%s.%s" % (bb, c, mitad, fila), (col_x(c), y0 + FILAS[fila])


def riel(bb, nombre, n):
    y0 = Y_BB2 if bb == "bb2" else 0
    return "%s:%s.%d" % (bb, nombre, n), (riel_x(n), y0 + RIEL_Y[nombre])


# ---------------------------------------------------------------- Pico W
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


# ------------------------------------------------- offsets de patas (medidos)
# posicion de cada pata relativa a (left, top) de la parte, con su rotacion
PATAS = {
    ("wokwi-dht22", 0): {"VCC": (15.0, 114.9), "SDA": (24.5, 114.9), "NC": (34.1, 114.9),
                         "GND": (43.8, 114.9)},
    ("wokwi-potentiometer", 0): {"GND": (29.0, 68.5), "SIG": (39.0, 68.5), "VCC": (49.0, 68.5)},
    ("wokwi-photoresistor-sensor", 90): {"AO": (72.0, 115.5), "DO": (81.7, 115.5),
                                         "GND": (91.5, 115.5), "VCC": (101.5, 115.5)},
    ("wokwi-hc-sr04", 0): {"VCC": (71.3, 94.5), "TRIG": (81.3, 94.5), "ECHO": (91.3, 94.5),
                           "GND": (101.3, 94.5)},
    ("wokwi-rgb-led", 0): {"R": (8.5, 44.0), "COM": (18.0, 54.0), "G": (26.4, 44.0),
                           "B": (35.7, 44.0)},
    ("wokwi-resistor", 0): {"1": (0.0, 5.65), "2": (58.8, 5.65)},
    ("wokwi-resistor", 90): {"1": (29.35, -24.0), "2": (29.35, 34.8)},
    ("wokwi-pushbutton", 90): {"1.l": (44.5, -9.5), "2.l": (25.5, -9.5), "1.r": (44.5, 57.5),
                               "2.r": (25.5, 57.5)},
    ("wokwi-led", 0): {"A": (25.0, 42.0), "C": (15.0, 42.0)},
}

PARTES = []
PATAS_EN_HUECO = []      # (parte:pata, hueco)


def insertar(tipo, id_, rot, ancla, bb, col, fila, ocupa, **attrs):
    """Coloca la parte para que la pata `ancla` caiga en (bb, col, fila).

    `ocupa`: {pata: (col, fila)} de todas las patas que entran en el breadboard.
    """
    dx, dy = PATAS[(tipo, rot)][ancla]
    _, (hx, hy) = hueco(bb, col, fila)
    d = {"type": tipo, "id": id_, "top": round(hy - dy, 2), "left": round(hx - dx, 2),
         "attrs": attrs}
    if rot:
        d["rotate"] = rot
    PARTES.append(d)
    for pata, (c, f) in ocupa.items():
        PATAS_EN_HUECO.append(("%s:%s" % (id_, pata), hueco(bb, c, f)[0]))


def P(tipo, id_, left, top, rotate=0, **attrs):
    d = {"type": tipo, "id": id_, "top": top, "left": left, "attrs": attrs}
    if rotate:
        d["rotate"] = rotate
    PARTES.append(d)


# ----------------------------------------------------------------- montaje
P("wokwi-breadboard", "bb2", 0, Y_BB2)
P("wokwi-breadboard", "bb1", 0, 0)
P("board-pi-pico-w", "pico", col_x(C0) + 47.15, 137.4 - 132.95, 270,
  env="micropython-20260406-v1.28.0")

# --- bb2: sensores (patas en fila f) ---
insertar("wokwi-dht22", "dht1", 0, "VCC", "bb2", 4, "f",
         {"VCC": (4, "f"), "SDA": (5, "f"), "NC": (6, "f"), "GND": (7, "f")},
         temperature="31", humidity="58")
insertar("wokwi-potentiometer", "pot1", 0, "GND", "bb2", 13, "f",
         {"GND": (13, "f"), "SIG": (14, "f"), "VCC": (15, "f")}, value="350")
insertar("wokwi-photoresistor-sensor", "ldr1", 90, "AO", "bb2", 20, "f",
         {"AO": (20, "f"), "DO": (21, "f"), "GND": (22, "f"), "VCC": (23, "f")}, lux="800")
# --- bb2: LED RGB (patas en a/b) + resistencias verticales d -> h ---
insertar("wokwi-rgb-led", "rgb1", 0, "R", "bb2", 29, "a",
         {"R": (29, "a"), "COM": (30, "b"), "G": (31, "a"), "B": (32, "a")}, common="cathode")
for rid, c in (("rR", 29), ("rG", 31), ("rB", 32)):
    insertar("wokwi-resistor", rid, 90, "1", "bb2", c, "d", {"1": (c, "d"), "2": (c, "h")},
             value="220")
# --- bb2: pulsadores cruzando el canal (contacto 1 a la derecha) ---
for bid, c, color, txt in (("btnE", 37, "red", "E-STOP"), ("btnS", 42, "green", "SESION")):
    insertar("wokwi-pushbutton", bid, 90, "1.l", "bb2", c, "c",
             {"1.l": (c, "c"), "1.r": (c, "h"), "2.l": (c - 2, "c"), "2.r": (c - 2, "h")},
             color=color, bounce="0", label=txt)
# --- bb2: sensor ultrasonico ---
insertar("wokwi-hc-sr04", "sonar1", 0, "VCC", "bb2", 52, "f",
         {"VCC": (52, "f"), "TRIG": (53, "f"), "ECHO": (54, "f"), "GND": (55, "f")},
         distance="35")

# --- bb1: salida EV (resistencia horizontal en fila i + LED en fila g) ---
insertar("wokwi-resistor", "rEV", 0, "1", "bb1", 8, "i", {"1": (8, "i"), "2": (14, "i")},
         value="220")
insertar("wokwi-led", "ledEV", 0, "A", "bb1", 14, "g", {"A": (14, "g"), "C": (13, "g")},
         color="yellow", label="Salida EV")

# --- modulos de potencia bajo bb1 ---
P("wokwi-relay-module", "relay1", 40, 300, 90)
P("wokwi-servo", "servo1", 200, 290, 0, horn="single")
P("wokwi-lcd1602", "lcd1", 360, 290, pins="i2c")
P("wokwi-buzzer", "bz1", 650, 300, 180, volume="0.05")

# --------------------------------------------------------------- senales
# bb2 -> Pico (arriba): (columna en bb2, pin Pico, color)
SENALES_BB2 = [
    (5, "GP28", "green"),        # DHT22 SDA
    (14, "GP27", "purple"),      # potenciometro SIG
    (20, "GP26", "orange"),      # LDR AO
    (29, "GP22", "red"),         # RGB R (tras su resistencia)
    (31, "GP21", "limegreen"),   # RGB G
    (32, "GP20", "blue"),        # RGB B
    (37, "GP19", "white"),       # E-STOP
    (42, "GP18", "cyan"),        # SESION
    (53, "GP17", "violet"),      # HC-SR04 TRIG
    (54, "GP16", "gold"),        # HC-SR04 ECHO
]
# alimentacion en bb2: (columna, riel)  bp = 3V3, bn/tn = GND
POT_BB2 = [(4, "bp"), (7, "bn"), (13, "bn"), (15, "bp"), (22, "bn"), (23, "bp"),
           (35, "bn"), (40, "bn"), (52, "bp"), (55, "bn")]

# Pico -> modulos (abajo): (parte, pin, pin Pico, color)
SENALES_ABAJO = [
    ("relay1", "IN", "GP2", "orange"),
    ("servo1", "PWM", "GP3", "orange"),
    ("lcd1", "SDA", "GP4", "blue"),
    ("lcd1", "SCL", "GP5", "gold"),
    ("bz1", "2", "GP6", "purple"),
]
POTENCIA_MODULOS = [
    ("relay1", "VCC", "bp"), ("relay1", "GND", "bn"), ("relay1", "COM", "bp"),
    ("servo1", "V+", "bp"), ("servo1", "GND", "bn"),
    ("lcd1", "VCC", "bp"), ("lcd1", "GND", "bn"),
    ("bz1", "1", "bn"),
]
PINES_LATERALES = {
    ("lcd1", "SDA"): -14, ("lcd1", "SCL"): -22, ("lcd1", "VCC"): -30, ("lcd1", "GND"): -38,
    ("servo1", "PWM"): -14, ("servo1", "V+"): -22, ("servo1", "GND"): -30,
}
A_MEDIR = sorted({(p, n) for p, n, *_ in SENALES_ABAJO} | {(p, n) for p, n, _ in POTENCIA_MODULOS}
                 | {("relay1", "NO")})


# ----------------------------------------------------- carriles sin cruces
def cruces(w, lanes):
    """Cuenta cruces/solapes entre cables en L (baja en a, horizontal, baja en t)."""
    n = 0
    for i, j in itertools.permutations(range(len(w)), 2):
        ai, ti = w[i]
        aj, tj = w[j]
        li, lj = lanes[i], lanes[j]
        lo, hi = min(ai, ti), max(ai, ti)
        if ai != ti:
            # carril mayor = mas arriba (mas cerca de bb2)
            if lo <= aj <= hi and li > lj:   # mi horizontal corta su tramo de bajada inicial
                n += 1
            if lo <= tj <= hi and li < lj:   # ... o su tramo final hacia la Pico
                n += 1
    return n


def asignar_carriles(w):
    """Carril por cable (0 = el mas cercano a bb1) con cero cruces."""
    n = len(w)
    mejor = [None, 10 ** 9]

    def bt(i, asig, libres):
        if i == n:
            c = cruces(w, asig)
            if c < mejor[1]:
                mejor[:] = [list(asig), c]
            return
        for l in sorted(libres):
            asig.append(l)
            if cruces(w[:i + 1], asig) == 0:
                bt(i + 1, asig, libres - {l})
            asig.pop()
            if mejor[1] == 0:
                return

    bt(0, [], set(range(n)))
    if mejor[1]:
        raise SystemExit("no hay asignacion de carriles sin cruces (%d)" % mejor[1])
    return mejor[0]


# ------------------------------------------------------------- construccion
def construir(pos):
    conns = []

    # 1. patas insertadas (union directa pata -> agujero, sin cable visible)
    for i, pin in enumerate(PICO_ARRIBA):
        conns.append(["pico:" + pin, "bb1:%dt.c" % (C0 + i), "", []])
    for i, pin in enumerate(PICO_ABAJO):
        conns.append(["pico:" + pin, "bb1:%db.h" % (C0 + i), "", []])
    for pata, h in PATAS_EN_HUECO:
        conns.append([pata, h, "", []])

    def puente(a, b, color, ruta=()):
        conns.append([a, b, color, list(ruta)])

    # 2. alimentacion de bb1 desde la Pico
    for pin, rl in (("3V3", "tp"), ("GND.8", "tn"), ("GND.5", "tn"), ("GND.1", "bn"),
                    ("GND.4", "bn")):
        c, fila = col_pico(pin)
        h, (hx, hy) = hueco("bb1", c, fila)
        n = min(range(1, 51), key=lambda n: abs(riel_x(n) - hx))
        r, (rx, ry) = riel("bb1", rl, n)
        # si la columna cae en un hueco del riel: sube y hace un quiebre corto
        ruta = [] if abs(rx - hx) < 2 else ["v%g" % round((ry - hy) / 2, 2),
                                            "h%g" % round(rx - hx, 2)]
        puente(h, r, "red" if rl.endswith("p") else "black", ruta)
    # VBUS (fila c arriba) -> riel inferior + (5V), rodeando la Pico por la izquierda
    _, (hx, hy) = hueco("bb1", C0, "b")
    n5 = riel_de_col(C0 - 3)
    r5, (rx, ry) = riel("bb1", "bp", n5)
    puente(hueco("bb1", C0, "b")[0], r5, "red",
           ["h%g" % round(rx - hx, 2), "v%g" % round(ry - hy, 2)])

    # 3. rieles de bb2 alimentados desde bb1 (extremo derecho) y riel superior GND
    puente(riel("bb2", "bp", 49)[0], riel("bb1", "tp", 49)[0], "red")
    puente(riel("bb2", "bn", 50)[0], riel("bb1", "tn", 50)[0], "black")
    puente(riel("bb2", "tn", 20)[0], riel("bb2", "bn", 20)[0], "black")
    puente(hueco("bb2", 30, "a")[0], riel("bb2", "tn", riel_de_col(30))[0], "black")  # COM RGB

    # 4. alimentacion de cada componente de bb2: recta hacia abajo
    for c, rl in POT_BB2:
        puente(hueco("bb2", c, "j")[0], riel("bb2", rl, riel_de_col(c))[0],
               "red" if rl.endswith("p") else "black")

    # 5. senales bb2 -> Pico por carriles entre placas
    w = [(c, col_pico(gp)[0]) for c, gp, _ in SENALES_BB2]
    lanes = asignar_carriles(w)
    y_carril = lambda k: -14 - 8 * k                      # noqa: E731
    for (c, gp, color), (a, t), k in zip(SENALES_BB2, w, lanes):
        ini, (x0, y0) = hueco("bb2", c, "j")
        fin, _ = hueco("bb1", t, "a")
        ruta = [] if a == t else ["v%g" % round(y_carril(k) - y0, 2),
                                  "h%g" % round(col_x(t) - x0, 2)]
        puente(ini, fin, color, ruta)

    # 6. salida EV: LED -> GND, rele NO -> resistencia
    puente(hueco("bb1", 13, "j")[0], riel("bb1", "bn", riel_de_col(13))[0], "black")

    # 7. Pico -> modulos inferiores con carriles escalonados
    abajo = [(p, pin, gp, color) for p, pin, gp, color in SENALES_ABAJO]
    abajo.append(("relay1", "NO", None, "gold"))
    filas = []
    for parte, pin, gp, color in abajo:
        px, py = pos["%s:%s" % (parte, pin)]
        c = col_pico(gp)[0] if gp else 8
        filas.append((parte, pin, c, px, py, color))
    izq = sorted([f for f in filas if f[3] < col_x(f[2])], key=lambda f: -(col_x(f[2]) - f[3]))
    der = sorted([f for f in filas if f[3] >= col_x(f[2])], key=lambda f: -(f[3] - col_x(f[2])))
    for grupo in (izq, der):
        for k, (parte, pin, c, px, py, color) in enumerate(grupo):
            lane = 216 + 7 * k
            lateral = PINES_LATERALES.get((parte, pin)) or 0
            ruta = ["v%g" % round(lane - py, 2), "h%g" % round(col_x(c) - px - lateral, 2)]
            if lateral:
                ruta = ["h%g" % lateral] + ruta
            puente("%s:%s" % (parte, pin), hueco("bb1", c, "j")[0], color, ruta)

    # 8. alimentacion de los modulos al riel inferior mas cercano
    usados = set()
    for parte, pin, rl in POTENCIA_MODULOS:
        px, py = pos["%s:%s" % (parte, pin)]
        n = min((n for n in range(1, 51) if (rl, n) not in usados and
                 riel_x(n) not in (col_x(8), col_x(13))), key=lambda n: abs(riel_x(n) - px))
        usados.add((rl, n))
        lateral = PINES_LATERALES.get((parte, pin))
        puente("%s:%s" % (parte, pin), riel("bb1", rl, n)[0],
               "red" if rl.endswith("p") else "black", ["h%g" % lateral] if lateral else [])
    return conns, lanes


def main():
    if "--remedir" in sys.argv or not CACHE.exists():
        from medir_pines import medir

        modulos = [p for p in PARTES if p["id"] in ("relay1", "servo1", "lcd1", "bz1")]
        pos = asyncio.run(medir(modulos, A_MEDIR))
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_text(json.dumps(pos, indent=1))
    pos = {k: tuple(v) for k, v in json.loads(CACHE.read_text()).items()}
    faltan = ["%s:%s" % p for p in A_MEDIR if "%s:%s" % p not in pos]
    if faltan:
        raise SystemExit("no se midieron: %s" % faltan)
    conns, lanes = construir(pos)
    diagrama = {"version": 1, "author": "DS8 - Proyecto Final (Smart EV Charging)",
                "editor": "wokwi", "parts": PARTES, "connections": conns, "dependencies": {}}
    SALIDA.write_text(json.dumps(diagrama, indent=2), encoding="utf-8")
    print("diagram.json: %d partes, %d conexiones, carriles %s" % (len(PARTES), len(conns), lanes))


if __name__ == "__main__":
    main()
