# Genera `firmware/diagram.json`: montaje ordenado en DOS breadboards.
#
# Diseno (2026-11, revision del montaje anterior):
#
#   * Dos breadboards de 830 puntos, lado a lado y alineadas.
#   * Solo la Pico W va INSERTADA en la placa izquierda (cruza el canal
#     central); es la unica parte con `rotate`, porque de otra forma sus
#     40 pines no pueden entrar en los agujeros.
#   * Todos los modulos van FUERA de las placas, en el espacio blanco, en una
#     sola fila horizontal y en su orientacion por defecto (`rotate` omitido).
#     Wokwi tiene problemas al girar partes; aqui no se gira ninguna.
#   * La fila esta ordenada por el pin de la Pico al que va cada senal, de
#     izquierda a derecha. Asi el mazo de cables no se cruza: las senales de
#     la fila superior bajan a la fila `a` y las de la fila inferior entran
#     por `j` rodeando la placa por la izquierda.
#   * Colores: rojo = 3V3/5V, negro = GND, un color distinto por senal.
#   * Ningun componente se superpone a otro ni queda sobre una placa.
#
# Geometria medida en Wokwi (scripts/medir_pines.py, .tmp/medidas_nuevas.json):
#   * paso horizontal 9.6, filas a..j y rieles en las Y de RIEL_Y;
#   * Pico rotada 270: pines superiores en y=66.06, inferiores en y=132.95,
#     primer pin en x=-47.15; se inserta con top=4.14 y left=274.75 para que
#     caiga en las columnas 22..41 y las filas c/h;
#   * offsets de patas de cada modulo a rotacion 0 (tabla PATAS).
#
# Uso:
#     python scripts/generar_diagrama.py
#     python scripts/generar_diagrama.py --check   # solo valida el JSON actual

from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SALIDA = RAIZ / "firmware" / "diagram.json"

# --------------------------------------------------------------- breadboard
FILAS = {"a": 51.0, "b": 60.6, "c": 70.2, "d": 79.8, "e": 89.4,
         "f": 118.2, "g": 127.8, "h": 137.4, "i": 147.0, "j": 156.6}
RIEL_Y = {"tp": 12.3, "tn": 22.3, "bp": 186.3, "bn": 196.3}
ANCHO_BB = 654.0
BB2_X = 674.0
PICO_C0 = 22                      # primera columna de la Pico en bb1


def col_x(c: int) -> float:
    return 26.0 + (c - 1) * 9.6


def riel_x(n: int) -> float:
    return 46.0 + (n - 1) * 9.6 + ((n - 1) // 5) * 9.6


def riel_cerca(x: float) -> int:
    return min(range(1, 51), key=lambda n: abs(riel_x(n) - x))


def hueco(bb: str, col: int, fila: str) -> tuple[str, float, float]:
    x0 = 0.0 if bb == "bb1" else BB2_X
    mitad = "t" if fila in "abcde" else "b"
    return "%s:%d%s.%s" % (bb, col, mitad, fila), x0 + col_x(col), FILAS[fila]





# --------------------------------------------------------------- las partes
# (tipo, ancho, alto, patas a rotacion 0, attrs)
# Offsets medidos en Wokwi con scripts/medir_pines.py y .tmp/geometria.json.
PATAS = {
    "dht1": {"VCC": (15.0, 114.9), "SDA": (24.5, 114.9), "GND": (43.8, 114.9)},
    "pot1": {"GND": (29.0, 68.5), "SIG": (39.0, 68.5), "VCC": (49.0, 68.5)},
    "ldr1": {"VCC": (172.0, 16.0), "GND": (172.0, 26.0), "AO": (172.0, 45.5)},
    "sonar1": {"VCC": (71.3, 94.5), "TRIG": (81.3, 94.5),
               "ECHO": (91.3, 94.5), "GND": (101.3, 94.5)},
    "btnE": {"1.l": (0.0, 13.0), "2.l": (0.0, 32.0),
             "1.r": (67.0, 13.0), "2.r": (67.0, 32.0)},
    "btnS": {"1.l": (0.0, 13.0), "2.l": (0.0, 32.0),
             "1.r": (67.0, 13.0), "2.r": (67.0, 32.0)},
    "rgb1": {"R": (8.5, 44.0), "COM": (18.0, 54.0),
             "G": (26.4, 44.0), "B": (35.7, 44.0)},
    "rR": {"1": (0.0, 5.65), "2": (58.8, 5.65)},
    "rG": {"1": (0.0, 5.65), "2": (58.8, 5.65)},
    "rB": {"1": (0.0, 5.65), "2": (58.8, 5.65)},
    "rEV": {"1": (0.0, 5.65), "2": (58.8, 5.65)},
    "ledEV": {"A": (25.0, 42.0), "C": (15.0, 42.0)},
    "bz1": {"1": (27.0, 84.0), "2": (37.0, 84.0)},
    "servo1": {"GND": (0.0, 50.0), "V+": (0.0, 59.5), "PWM": (0.0, 69.0)},
    "relay1": {"VCC": (0.0, 19.0), "GND": (0.0, 29.0), "IN": (0.0, 38.4),
               "NC": (114.0, 20.2), "COM": (114.0, 30.0), "NO": (114.0, 40.0)},
    "lcd1": {"GND": (4.0, 32.0), "VCC": (4.0, 41.5),
             "SDA": (4.0, 51.0), "SCL": (4.0, 60.5)},
}

# Orden de la fila. Los primeros son los que bajan a la fila `j` (actuadores
# de la fila inferior de la Pico); despues los que bajan a la fila `a`,
# ordenados por columna de la Pico para que el mazo no se cruce.
ORDEN = [
    ("relay1", "wokwi-relay-module", 114.0),
    ("rEV", "wokwi-resistor", 60.0),
    ("ledEV", "wokwi-led", 60.0),
    ("servo1", "wokwi-servo", 255.1),
    ("bz1", "wokwi-buzzer", 112.5),
    ("lcd1", "wokwi-lcd1602", 453.5),
    ("dht1", "wokwi-dht22", 85.6),
    ("pot1", "wokwi-potentiometer", 113.4),
    ("ldr1", "wokwi-photoresistor-sensor", 260.5),
    ("rgb1", "wokwi-rgb-led", 63.2),
    ("rR", "wokwi-resistor", 60.0),
    ("rG", "wokwi-resistor", 60.0),
    ("rB", "wokwi-resistor", 60.0),
    ("btnE", "wokwi-pushbutton", 100.9),
    ("btnS", "wokwi-pushbutton", 100.9),
    ("sonar1", "wokwi-hc-sr04", 255.1),
]

ATTRS = {
    "dht1": {"temperature": "31", "humidity": "58"},
    "pot1": {"value": "350"},
    "ldr1": {"lux": "800"},
    "sonar1": {"distance": "35"},
    "rgb1": {"common": "cathode"},
    "rR": {"value": "220"}, "rG": {"value": "220"}, "rB": {"value": "220"},
    "rEV": {"value": "220"},
    "ledEV": {"color": "yellow", "label": "Salida EV"},
    "bz1": {"volume": "0.05"},
    "servo1": {"horn": "single"},
    "lcd1": {"pins": "i2c"},
    "btnE": {"color": "red", "label": "E-STOP", "bounce": "0"},
    "btnS": {"color": "green", "label": "SESION", "bounce": "0"},
}

TOP = -420.0
GAP = 18.0
PICO = {"type": "board-pi-pico-w", "id": "pico", "left": 274.75,
        "top": 4.14, "rotate": 270,
        "attrs": {"env": "micropython-20260406-v1.28.0"}}

# pines de la Pico por fila (los mismos del firmware/config)
PICO_ARRIBA = ["VBUS", "VSYS", "GND.8", "3V3_EN", "3V3", "ADC_VREF", "GP28", "GND.7",
               "GP27", "GP26", "RUN", "GP22", "GND.6", "GP21", "GP20", "GP19", "GP18",
               "GND.5", "GP17", "GP16"]
PICO_ABAJO = ["GP0", "GP1", "GND.1", "GP2", "GP3", "GP4", "GP5", "GND.2", "GP6", "GP7",
              "GP8", "GP9", "GND.3", "GP10", "GP11", "GP12", "GP13", "GND.4", "GP14", "GP15"]


def col_pico(pin: str) -> tuple[int, str]:
    if pin in PICO_ARRIBA:
        return PICO_C0 + PICO_ARRIBA.index(pin), "c"
    return PICO_C0 + PICO_ABAJO.index(pin), "h"


# senales de la fila superior: (parte, pata, pin Pico, color)
SENALES_TOP = [
    ("dht1", "SDA", "GP28", "green"),
    ("pot1", "SIG", "GP27", "purple"),
    ("ldr1", "AO", "GP26", "orange"),
    ("rR", "2", "GP22", "magenta"),
    ("rG", "2", "GP21", "limegreen"),
    ("rB", "2", "GP20", "blue"),
    ("btnE", "1.r", "GP19", "white"),
    ("btnS", "1.r", "GP18", "cyan"),
    ("sonar1", "TRIG", "GP17", "violet"),
    ("sonar1", "ECHO", "GP16", "gold"),
]
# senales de la fila inferior (entran por la fila j)
SENALES_BOTTOM = [
    ("relay1", "IN", "GP2", "orange"),
    ("servo1", "PWM", "GP3", "orange"),
    ("lcd1", "SDA", "GP4", "blue"),
    ("lcd1", "SCL", "GP5", "gold"),
    ("bz1", "2", "GP6", "purple"),
]
# alimentacion: (parte, pata, riel)
P3V3 = [("dht1", "VCC"), ("ldr1", "VCC"), ("pot1", "VCC"), ("lcd1", "VCC"),
        ("relay1", "COM")]
PGND = [("dht1", "GND"), ("ldr1", "GND"), ("pot1", "GND"), ("lcd1", "GND"),
        ("rgb1", "COM"), ("ledEV", "C"), ("btnE", "2.r"), ("btnS", "2.r"),
        ("bz1", "1"), ("relay1", "GND"), ("servo1", "GND"), ("sonar1", "GND")]
P5V = [("relay1", "VCC"), ("servo1", "V+"), ("sonar1", "VCC")]

# cables cortos entre patas que no van a la placa (RGB -> resistencia, etc.)
CORTOS = [
    ("rgb1", "R", "rR", "1", "magenta"),
    ("rgb1", "G", "rG", "1", "limegreen"),
    ("rgb1", "B", "rB", "1", "blue"),
    ("relay1", "NO", "rEV", "1", "gold"),
    ("rEV", "2", "ledEV", "A", "gold"),
]


def segs(puntos: list[tuple[float, float]]) -> list[str]:
    # Convierte waypoints absolutos en segmentos relativos de Wokwi.
    salida = []
    for (x0, y0), (x1, y1) in zip(puntos, puntos[1:]):
        dx, dy = round(x1 - x0, 2), round(y1 - y0, 2)
        if abs(dx) >= 0.05:
            salida.append("h%g" % dx)
        if abs(dy) >= 0.05:
            salida.append("v%g" % dy)
    return salida


class Diseno:
    def __init__(self):
        self.parts: list[dict] = [
            {"type": "wokwi-breadboard", "id": "bb1", "top": 0, "left": 0, "attrs": {}},
            {"type": "wokwi-breadboard", "id": "bb2", "top": 0, "left": BB2_X, "attrs": {}},
            dict(PICO),
        ]
        self.pos: dict[str, tuple[float, float]] = {"pico": (PICO["left"], PICO["top"])}
        self.conns: list[list] = []

        ancho = sum(w for _, _, w in ORDEN) + GAP * (len(ORDEN) - 1)
        x = (ANCHO_BB + BB2_X - ancho) / 2.0
        for pid, tipo, w in ORDEN:
            self.parts.append({"type": tipo, "id": pid, "top": TOP, "left": round(x, 2),
                               "attrs": dict(ATTRS.get(pid, {}))})
            self.pos[pid] = (round(x, 2), TOP)
            x += w + GAP

        self._insertar_pico()
        self._cortos()
        self._senales_top()
        self._senales_bottom()
        self._potencia()
        self._rieles()

    # -- utilidades ------------------------------------------------------
    def pin(self, pid: str, pata: str) -> tuple[float, float]:
        if pid == "pico":
            dx, dy = (-47.15 + 9.6 * PICO_ARRIBA.index(pata), 66.06) \
                if pata in PICO_ARRIBA else \
                (-47.15 + 9.6 * PICO_ABAJO.index(pata), 132.95)
        else:
            dx, dy = PATAS[pid][pata]
        px, py = self.pos[pid]
        return round(px + dx, 2), round(py + dy, 2)

    def conectar(self, a: str, b: str, color: str, puntos=None):
        self.conns.append([a, b, color, segs(puntos) if puntos else []])

    def _insertar_pico(self):
        for pin in PICO_ARRIBA:
            c, f = col_pico(pin)
            self.conns.append(["pico:" + pin, hueco("bb1", c, f)[0], "", []])
        for pin in PICO_ABAJO:
            c, f = col_pico(pin)
            self.conns.append(["pico:" + pin, hueco("bb1", c, f)[0], "", []])

    def _cortos(self):
        for a, pa, b, pb, color in CORTOS:
            ax, ay = self.pin(a, pa)
            bx, by = self.pin(b, pb)
            if a == "rgb1":
                # Las tres resistencias estan alineadas: el cable de G y B no
                # puede pasar por la linea de sus pines (cruzaria las otras).
                # Baja por debajo de los cuerpos y sube al pin de la izquierda.
                self.conectar("%s:%s" % (a, pa), "%s:%s" % (b, pb), color,
                              [(ax, ay), (ax, -400.0), (bx, -400.0), (bx, by)])
            else:
                self.conectar("%s:%s" % (a, pa), "%s:%s" % (b, pb), color,
                              [(ax, ay), (ax, by), (bx, by)])

    # -- senales ---------------------------------------------------------
    def _senales_top(self):
        # Los componentes sobre bb2 entran en bb2 y saltan a la Pico.
        #
        #         Asi las dos placas se usan: el modulo se conecta a una columna de su
        #         propia placa (fila b) y un puente sale de la fila a de esa columna,
        #         sube al mazo, cruza a bb1 y baja en la columna de la Pico.
        ancho_riel = 10.0
        y0 = -200.0
        usadas: set[int] = set()
        for i, (pid, pata, gp, color) in enumerate(SENALES_TOP):
            sx, sy = self.pin(pid, pata)
            col, _ = col_pico(gp)
            tx = col_x(col)
            lane = y0 + i * ancho_riel
            if sx <= ANCHO_BB:
                # sobre bb1: va directo a la columna de la Pico
                self.conectar("%s:%s" % (pid, pata), hueco("bb1", col, "a")[0],
                              color, [(sx, sy), (sx, lane), (tx, lane), (tx, FILAS["a"])])
                continue

            # sobre bb2 (o a su derecha): columna local propia
            local = max(1, min(63, round((sx - BB2_X - 26.0) / 9.6) + 1))
            while local in usadas and local > 1:
                local -= 1
            while local in usadas:
                local += 1
            usadas.add(local)
            hx = BB2_X + col_x(local)
            # baja recto hasta la fila b y corre por la fila hasta su columna:
            # a esa altura ya no hay ningun modulo, asi no cruza componentes
            drop = [(sx, sy), (sx, FILAS["b"]), (hx, FILAS["b"])]
            self.conectar("%s:%s" % (pid, pata), "%s:%dt.b" % ("bb2", local),
                          color, drop)
            self.conectar("%s:%dt.a" % ("bb2", local), hueco("bb1", col, "a")[0],
                          color, [(hx, FILAS["a"]), (hx, lane), (tx, lane),
                                  (tx, FILAS["a"])])

    def _senales_bottom(self):
        # Tres carriles por debajo de la placa; el objetivo mas a la izquierda
        # usa el carril exterior para no cruzar a los demas.
        n = len(SENALES_BOTTOM)
        objetivo = []
        for pid, pata, gp, color in SENALES_BOTTOM:
            col, _ = col_pico(gp)
            sx, sy = self.pin(pid, pata)
            objetivo.append((col_x(col), sx, sy, pid, pata, color))
        objetivo.sort(key=lambda t: t[0])
        for i, (tx, sx, sy, pid, pata, color) in enumerate(objetivo):
            lane = -68.0 - 8.0 * (n - 1 - i)
            trunk = -80.0 - 12.0 * (n - 1 - i)
            fondo = 220.0 + 8.0 * (n - 1 - i)
            self.conectar("%s:%s" % (pid, pata), hueco("bb1", self._col_de(tx), "j")[0],
                          color, [(sx, sy), (sx, lane), (trunk, lane), (trunk, fondo),
                                  (tx, fondo), (tx, FILAS["j"])])

    @staticmethod
    def _col_de(x: float) -> int:
        return round((x - 26.0) / 9.6) + 1

    # -- alimentacion ----------------------------------------------------
    def _potencia(self):
        for pid, pata in P3V3:
            sx, sy = self.pin(pid, pata)
            bb = "bb1" if sx < BB2_X else "bb2"
            n = riel_cerca(sx - (0 if bb == "bb1" else BB2_X))
            rx = (0 if bb == "bb1" else BB2_X) + riel_x(n)
            self.conectar("%s:%s" % (pid, pata), "%s:tp.%d" % (bb, n), "red",
                          [(sx, sy), (sx, 0.0), (rx, 0.0), (rx, RIEL_Y["tp"])])

        for pid, pata in PGND:
            sx, sy = self.pin(pid, pata)
            bb = "bb1" if sx <= 654 else "bb2"
            n = riel_cerca(sx - (0 if bb == "bb1" else BB2_X))
            rx = (0 if bb == "bb1" else BB2_X) + riel_x(n)
            self.conectar("%s:%s" % (pid, pata), "%s:tn.%d" % (bb, n), "black",
                          [(sx, sy), (sx, 0.0), (rx, 0.0), (rx, RIEL_Y["tn"])])

        for i, (pid, pata) in enumerate(P5V):
            sx, sy = self.pin(pid, pata)
            derecha = sx > 1000.0
            bb = "bb2" if derecha else "bb1"
            # agujeros distintos para que los tres cables no se monten
            n = riel_cerca((sx - BB2_X) if derecha else 40.0 + 18.0 * i)
            rx = (BB2_X if derecha else 0.0) + riel_x(n)
            borde = 1358.0 if derecha else -80.0
            self.conectar("%s:%s" % (pid, pata), "%s:bp.%d" % (bb, n), "red",
                          [(sx, sy), (sx, -50.0), (borde, -50.0), (borde, 250.0),
                           (rx, 250.0), (rx, RIEL_Y["bp"])])

        # Pico: 3V3 y GND desde el agujero donde esta insertada.
        c3, _ = col_pico("3V3")
        cg, _ = col_pico("GND.8")
        n3 = riel_cerca(col_x(c3))
        ng = riel_cerca(col_x(cg))
        self.conectar(hueco("bb1", c3, "c")[0], "bb1:tp.%d" % n3, "red",
                      [(col_x(c3), FILAS["c"]), (col_x(c3), 0.0),
                       (riel_x(n3), 0.0), (riel_x(n3), RIEL_Y["tp"])])
        self.conectar(hueco("bb1", cg, "c")[0], "bb1:tn.%d" % ng, "black",
                      [(col_x(cg), FILAS["c"]), (col_x(cg), 0.0),
                       (riel_x(ng), 0.0), (riel_x(ng), RIEL_Y["tn"])])
        # VBUS (5 V) baja por el borde izquierdo de la Pico hasta el riel +.
        cb, _ = col_pico("VBUS")
        nb = riel_cerca(col_x(PICO_C0 - 1))
        self.conectar(hueco("bb1", cb, "c")[0], "bb1:bp.%d" % nb, "red",
                      [(col_x(cb), FILAS["c"]), (col_x(PICO_C0 - 1), FILAS["c"]),
                       (col_x(PICO_C0 - 1), RIEL_Y["bp"]), (riel_x(nb), RIEL_Y["bp"])])

    def _rieles(self):
        # Une los cuatro rieles de las dos placas y las dos mitades de GND.
        for nombre, color in (("tp", "red"), ("tn", "black"),
                              ("bp", "red"), ("bn", "black")):
            self.conns.append(["bb1:%s.49" % nombre, "bb2:%s.1" % nombre, color, []])
        for bb in ("bb1", "bb2"):
            self.conns.append(["%s:tn.20" % bb, "%s:bn.20" % bb, "black", []])


def construir() -> dict:
    d = Diseno()
    return {"version": 1,
            "author": "DS8 - Proyecto Final (EV SmartCharge)",
            "editor": "wokwi",
            "parts": d.parts,
            "connections": d.conns,
            "dependencies": {}}


def main() -> int:
    if "--check" in sys.argv:
        from validar_circuito import validar_archivo
        return 0 if validar_archivo(SALIDA) else 1
    datos = construir()
    SALIDA.write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    print("diagram.json: %d partes, %d conexiones" % (len(datos["parts"]),
                                                      len(datos["connections"])))
    from validar_circuito import validar_archivo
    return 0 if validar_archivo(SALIDA) else 1


if __name__ == "__main__":
    sys.exit(main())
