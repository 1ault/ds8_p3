# Cableado del proyecto Wokwi del usuario, siguiendo su estilo.
#
# * Respeta las partes y la alimentacion que el usuario dibujo (bajadas rectas a
#   los rieles). Solo reescribe esos cables con puntos exactos.
# * Agrega las resistencias de 220 ohm del LED de salida y del LED RGB.
# * Las senales salen de la Pico en carriles horizontales paralelos y suben
#   derecho a cada pin. El orden de los carriles se elige probando todas las
#   permutaciones y quedandose con la de menos cruces.
#
# Uso:  python scripts/cablear_estilo_usuario.py entrada.json salida.json
from __future__ import annotations

import itertools
import json
import sys

# ------------------------------------------------------------------ geometria
BB = {"bb1": (425.2, 25.8), "bb2": (-150.8, 25.8)}
FILAS = {"a": 51, "b": 60.6, "c": 70.2, "d": 79.8, "e": 89.4,
         "f": 118.2, "g": 127.8, "h": 137.4, "i": 147, "j": 156.6}
RIEL_Y = {"tp": 12.3, "tn": 22.3, "bp": 186.3, "bn": 196.3}


def hueco(nombre):
    bb, resto = nombre.split(":")
    ox, oy = BB[bb]
    if resto[:2] in RIEL_Y:
        n = int(resto.split(".")[1])
        return (ox + 34 + (n - 1) * 9.6 + ((n - 1) // 5) * 9.6, oy + RIEL_Y[resto[:2]])
    col, fila = resto.split(".")
    return (ox + 26 + (int(col[:-1]) - 1) * 9.6, oy + FILAS[fila])


P = {  # pines medidos en Wokwi (coordenadas del diagrama)
    "pico:GND.8": (240, 77.3), "pico:3V3": (259.2, 77.3), "pico:GP28": (278.4, 77.3),
    "pico:GP27": (297.6, 77.3), "pico:GP26": (307.2, 77.3), "pico:GP22": (326.4, 77.3),
    "pico:GP21": (345.6, 77.3), "pico:GP20": (355.2, 77.3), "pico:GP19": (364.8, 77.3),
    "pico:GP18": (374.4, 77.3), "pico:GND.5": (384, 77.3), "pico:GP17": (393.6, 77.3),
    "pico:GP16": (403.2, 77.3),
    "pico:GP2": (249.6, 144.2), "pico:GP3": (259.2, 144.2), "pico:GP4": (268.8, 144.2),
    "pico:GP5": (278.4, 144.2), "pico:GP6": (297.6, 144.2),
    "ledEV:A": (-9.6, -67.2), "ledEV:C": (-19.6, -67.2),
    "servo1:GND": (230.4, 258.9), "servo1:V+": (230.4, 268.4), "servo1:PWM": (230.4, 277.9),
    "bz1:1": (38.4, -38.6), "bz1:2": (48.4, -38.6),
    "lcd1:GND": (125, -163.1), "lcd1:VCC": (125, -153.6), "lcd1:SDA": (125, -144.1),
    "lcd1:SCL": (125, -134.6),
    "dht1:VCC": (470.4, -76.9), "dht1:SDA": (479.9, -76.9), "dht1:GND": (499.3, -76.9),
    "pot1:GND": (-115.4, -67.4), "pot1:SIG": (-105.4, -67.4), "pot1:VCC": (-95.4, -67.4),
    "ldr1:VCC": (-192.1, 211.4), "ldr1:GND": (-192.1, 221.4), "ldr1:AO": (-192.1, 240.9),
    "rgb1:R": (576, -96.2), "rgb1:COM": (585.5, -86.2), "rgb1:G": (593.9, -96.2),
    "rgb1:B": (603.3, -96.2),
    "sonar1:VCC": (700.8, -76.6), "sonar1:TRIG": (710.8, -76.6),
    "sonar1:ECHO": (720.8, -76.6), "sonar1:GND": (730.8, -76.6),
}

# resistencias (rotadas 90): pin1 arriba, pin2 58.8 mas abajo
RES_PIN1 = (29.35, -24.0)
RES_PASO = 58.8
RESISTENCIAS = {"rEV": (-9.6, -52.0), "rR": (571.2, -86.0), "rG": (598.4, -86.0),
                "rB": (614.4, -86.0)}
for rid, (x, y1) in RESISTENCIAS.items():
    P[rid + ":1"] = (x, y1)
    P[rid + ":2"] = (x, y1 + RES_PASO)


def pt(n):
    return P[n] if n in P else hueco(n)


# ------------------------------------------------------------------ cables fijos
# Alimentacion tal como la dibujo el usuario, con recorridos exactos.
def L_vh(a, b):          # baja/sube y luego horizontal
    (x0, y0), (x1, y1) = pt(a), pt(b)
    return [(x0, y0), (x0, y1), (x1, y1)]


def L_hv(a, b):          # horizontal y luego vertical
    (x0, y0), (x1, y1) = pt(a), pt(b)
    return [(x0, y0), (x1, y0), (x1, y1)]


FIJOS = [
    ("pico:3V3", "bb2:tp.25", "red", L_vh), ("pico:GND.8", "bb2:tn.25", "black", L_vh),
    ("pico:GND.5", "bb1:tn.1", "black", L_vh),
    ("pot1:GND", "bb2:tn.1", "black", L_vh), ("pot1:VCC", "bb2:tp.3", "red", L_vh),
    ("bz1:1", "bb2:tn.15", "black", L_vh), ("ledEV:C", "bb2:tn.10", "black", L_vh),
    ("lcd1:GND", "bb2:tn.19", "black", L_hv), ("lcd1:VCC", "bb2:tp.20", "red", L_hv),
    ("bb2:tn.4", "bb2:bn.4", "black", L_vh), ("bb2:tp.5", "bb2:bp.5", "red", L_vh),
    ("ldr1:VCC", "bb2:bp.1", "red", L_hv), ("ldr1:GND", "bb2:bn.1", "black", L_hv),
    ("servo1:GND", "bb2:bn.25", "black", L_hv), ("servo1:V+", "bb2:bp.24", "red", L_hv),
    ("sonar1:VCC", "bb1:tp.22", "red", L_vh), ("sonar1:GND", "bb1:tn.25", "black", L_vh),
    ("dht1:GND", "bb1:tn.5", "black", L_vh), ("dht1:VCC", "bb1:tp.2", "red", L_vh),
    ("bb1:24t.a", "bb1:tn.20", "black", L_vh), ("bb1:8t.a", "bb1:tn.6", "black", L_vh),
    # nuevos: GND del LED RGB y 3V3 del riel rojo de la breadboard derecha
    ("rgb1:COM", "bb1:tn.12", "black", L_vh),
    ("bb1:tp.3", "bb1:bp.3", "red", L_vh),
]
# puente inferior bb2 -> bb1 (por debajo de la Pico, por encima del servo)
PUENTE = ("bb2:bp.23", "bb1:bp.1", "red")
Y_PUENTE = 200.0

# conexiones cortas resistencia <-> componente
CORTOS = [("ledEV:A", "rEV:1", "yellow"), ("rgb1:R", "rR:1", "red"),
          ("rgb1:G", "rG:1", "limegreen"), ("rgb1:B", "rB:1", "blue")]


def corto(a, b):
    (x0, y0), (x1, y1) = pt(a), pt(b)
    if abs(x0 - x1) < 0.05:
        return [(x0, y0), (x1, y1)]
    ym = y1 - 5
    return [(x0, y0), (x0, ym), (x1, ym), (x1, y1)]


# ------------------------------------------------------------------ senales
# derecha: sube desde la Pico a un carril y luego sube/baja al destino
DERECHA = [("pico:GP28", "dht1:SDA", "green"), ("pico:GP22", "rR:2", "red"),
           ("pico:GP21", "rG:2", "limegreen"), ("pico:GP20", "rB:2", "blue"),
           ("pico:GP19", "bb1:10t.a", "white"), ("pico:GP18", "bb1:22t.a", "cyan"),
           ("pico:GP17", "sonar1:TRIG", "violet"), ("pico:GP16", "sonar1:ECHO", "orange")]
CARRILES_DER = [-46, -36, -20, -13, -6, 1, 8, 15]

# izquierda arriba: GP27 al pot y GP26 rodea por la izquierda hasta el LDR
X_LDR = -170.0
# izquierda abajo: bajan de la Pico, van al pasillo entre bb2 y la Pico y suben
ABAJO = [("pico:GP2", "rEV:2", "yellow", None), ("pico:GP4", "lcd1:SDA", "blue", 104.0),
         ("pico:GP5", "lcd1:SCL", "gold", 112.0), ("pico:GP6", "bz1:2", "purple", None)]
CARRILES_IZQ = [-30, -22, -14, -6, 2, 10, 18]
CARRILES_BAJO = [158, 165, 172, 179, 186]
PASILLO = [184, 190, 196, 202]


def ruta_derecha(o, d, y):
    (x0, y0), (x1, y1) = pt(o), pt(d)
    return [(x0, y0), (x0, y), (x1, y), (x1, y1)]


def ruta_izq_arriba(o, d, y):
    (x0, y0), (x1, y1) = pt(o), pt(d)
    if d == "ldr1:AO":
        return [(x0, y0), (x0, y), (X_LDR, y), (X_LDR, y1), (x1, y1)]
    return [(x0, y0), (x0, y), (x1, y), (x1, y1)]


def ruta_abajo(o, d, xv, yb, xg, yt):
    (x0, y0), (x1, y1) = pt(o), pt(d)
    if xv is None:
        return [(x0, y0), (x0, yb), (xg, yb), (xg, yt), (x1, yt), (x1, y1)]
    return [(x0, y0), (x0, yb), (xg, yb), (xg, yt), (xv, yt), (xv, y1), (x1, y1)]


def ruta_servo(yb, xg):
    (x0, y0), (x1, y1) = pt("pico:GP3"), pt("servo1:PWM")
    return [(x0, y0), (x0, yb), (xg, yb), (xg, y1), (x1, y1)]


def ruta_puente():
    (x0, y0), (x1, y1) = pt(PUENTE[0]), pt(PUENTE[1])
    return [(x0, y0), (x0, Y_PUENTE), (x1, Y_PUENTE), (x1, y1)]


# ------------------------------------------------------------------ evaluacion
def segmentos(pts):
    return [(a, b) for a, b in zip(pts, pts[1:]) if abs(a[0] - b[0]) + abs(a[1] - b[1]) > 0.05]


def cruces(polis):
    segs = [(k, a, b) for k, p in enumerate(polis) for a, b in segmentos(p)]
    n = sol = 0
    for (k1, a1, b1), (k2, a2, b2) in itertools.combinations(segs, 2):
        if k1 == k2:
            continue
        h1, h2 = abs(a1[1] - b1[1]) < 0.05, abs(a2[1] - b2[1]) < 0.05
        if h1 == h2:      # paralelos: solape si son colineales y se tocan
            if h1 and abs(a1[1] - a2[1]) < 2.5 and min(max(a1[0], b1[0]), max(a2[0], b2[0])) - max(min(a1[0], b1[0]), min(a2[0], b2[0])) > 0.5:
                sol += 1
            if not h1 and abs(a1[0] - a2[0]) < 2.5 and min(max(a1[1], b1[1]), max(a2[1], b2[1])) - max(min(a1[1], b1[1]), min(a2[1], b2[1])) > 0.5:
                sol += 1
            continue
        (ha, hb), (va, vb) = ((a1, b1), (a2, b2)) if h1 else ((a2, b2), (a1, b1))
        y, x = ha[1], va[0]
        if min(ha[0], hb[0]) + 0.3 < x < max(ha[0], hb[0]) - 0.3 and \
           min(va[1], vb[1]) + 0.3 < y < max(va[1], vb[1]) - 0.3:
            n += 1
    return n, sol


def costo(polis):
    n, sol = cruces(polis)
    return sol * 1000 + n


def construir(ld, li, lb):
    # ld: carril por cable derecho; li: (y GP26, y GP27, yt por cable de ABAJO);
    #     lb: (yb, xg) por cable de ABAJO + servo.
    polis, conns = [], []
    for (o, d, c), y in zip(DERECHA, ld):
        polis.append(ruta_derecha(o, d, y)); conns.append((o, d, c))
    y26, y27, yts = li
    polis.append(ruta_izq_arriba("pico:GP26", "ldr1:AO", y26)); conns.append(("pico:GP26", "ldr1:AO", "orange"))
    polis.append(ruta_izq_arriba("pico:GP27", "pot1:SIG", y27)); conns.append(("pico:GP27", "pot1:SIG", "purple"))
    for (o, d, c, xv), yt, (yb, xg) in zip(ABAJO, yts, lb[:-1]):
        polis.append(ruta_abajo(o, d, xv, yb, xg, yt)); conns.append((o, d, c))
    yb, xg = lb[-1]
    polis.append(ruta_servo(yb, xg)); conns.append(("pico:GP3", "servo1:PWM", "orange"))
    return polis, conns


def fijos():
    polis, conns = [], []
    for o, d, c, f in FIJOS:
        polis.append(f(o, d)); conns.append((o, d, c))
    polis.append(ruta_puente()); conns.append(PUENTE)
    for o, d, c in CORTOS:
        polis.append(corto(o, d)); conns.append((o, d, c))
    return polis, conns


def valido_der(ld):
    for (o, d, _), y in zip(DERECHA, ld):
        yd = pt(d)[1]
        if d.startswith("r") and not y > yd + 3:     # el carril debe quedar bajo la resistencia
            return False
        if d.startswith(("dht", "sonar")) and not y > yd + 3:
            return False
    return True


class Cache:
    # Cruces entre pares de cables, calculados una sola vez.

    def __init__(self, fijos_polis):
        self.fijos = fijos_polis
        self.c_fijo = {}
        self.c_par = {}

    def fijo(self, key, poli):
        if key not in self.c_fijo:
            self.c_fijo[key] = sum(costo([poli, f]) for f in self.fijos)
        return self.c_fijo[key]

    def par(self, k1, p1, k2, p2):
        k = (k1, k2) if k1 <= k2 else (k2, k1)
        if k not in self.c_par:
            self.c_par[k] = costo([p1, p2])
        return self.c_par[k]


def optimizar():
    fp, fc = fijos()
    cache = Cache(fp)
    # estado: parametros por cable
    est = {}
    for i, _ in enumerate(DERECHA):
        est[("D", i)] = (CARRILES_DER[i],)
    est[("I", "GP26")] = (CARRILES_IZQ[0],)
    est[("I", "GP27")] = (CARRILES_IZQ[1],)
    for i, _ in enumerate(ABAJO):
        est[("A", i)] = (CARRILES_BAJO[i], PASILLO[3 - i], CARRILES_IZQ[3 + i])
    est[("S", 0)] = (CARRILES_BAJO[4], 181.6)

    def poli(w, prm):
        g, i = w
        if g == "D":
            o, d, _ = DERECHA[i]
            return ruta_derecha(o, d, prm[0])
        if g == "I":
            return ruta_izq_arriba("pico:" + i, "ldr1:AO" if i == "GP26" else "pot1:SIG", prm[0])
        if g == "A":
            o, d, _, xv = ABAJO[i]
            yb, xg, yt = prm
            return ruta_abajo(o, d, xv, yb, xg, yt)
        return ruta_servo(prm[0], prm[1])

    def costo_cable(w, prm, est):
        p = poli(w, prm)
        k = (w, prm)
        c = cache.fijo(k, p)
        for w2, prm2 in est.items():
            if w2 != w:
                c += cache.par(k, p, (w2, prm2), poli(w2, prm2))
        return c

    def total(est):
        ws = list(est)
        c = sum(cache.fijo((w, est[w]), poli(w, est[w])) for w in ws)
        for a, b in itertools.combinations(ws, 2):
            c += cache.par((a, est[a]), poli(a, est[a]), (b, est[b]), poli(b, est[b]))
        return c

    def grupo_perm(ws, slots, idx, extra_ok=lambda e: True):
        # Prueba todas las asignaciones distintas del parametro idx para los cables ws.
        mejor = None
        for perm in itertools.permutations(slots, len(ws)):
            e = dict(est)
            for w, v in zip(ws, perm):
                prm = list(e[w]); prm[idx] = v; e[w] = tuple(prm)
            if not extra_ok(e):
                continue
            c = total_parcial(e, ws)
            if mejor is None or c < mejor[0]:
                mejor = (c, e)
        return mejor

    def total_parcial(e, ws):
        c = 0
        for w in ws:
            c += cache.fijo((w, e[w]), poli(w, e[w]))
            for w2 in e:
                if w2 == w or (w2 in ws and w2 < w):
                    continue
                c += cache.par((w, e[w]), poli(w, e[w]), (w2, e[w2]), poli(w2, e[w2]))
        return c

    def ok_der(e):
        for i, (o, d, _) in enumerate(DERECHA):
            if not d.startswith("bb") and not e[("D", i)][0] > pt(d)[1] + 3:
                return False
        return True

    def ok_led(e):
        return e[("A", 0)][2] > pt("rEV:2")[1] + 3

    der = [("D", i) for i in range(len(DERECHA))]
    izq = [("I", "GP26"), ("I", "GP27")] + [("A", i) for i in range(len(ABAJO))]
    baj = [("A", i) for i in range(len(ABAJO))] + [("S", 0)]
    anterior = None
    for vuelta in range(4):
        global est_ref
        _, e = grupo_perm(der, CARRILES_DER, 0, ok_der); est.update(e)
        # izquierda arriba: GP26/GP27 usan el indice 0, los de abajo el indice 2
        mejor = None
        for perm in itertools.permutations(CARRILES_IZQ, len(izq)):
            e = dict(est)
            for w, v in zip(izq, perm):
                prm = list(e[w]); prm[0 if w[0] == "I" else 2] = v; e[w] = tuple(prm)
            if not ok_led(e):
                continue
            c = total_parcial(e, izq)
            if mejor is None or c < mejor[0]:
                mejor = (c, e)
        est.update(mejor[1])
        _, e = grupo_perm(baj, CARRILES_BAJO, 0); est.update(e)
        _, e = grupo_perm(baj, PASILLO + [181.6], 1); est.update(e)
        t = total(est)
        print("vuelta %d: costo %d" % (vuelta + 1, t))
        if t == anterior:
            break
        anterior = t
    polis, conns = [], []
    for w in der + [("I", "GP26"), ("I", "GP27")] + [("A", i) for i in range(len(ABAJO))] + [("S", 0)]:
        polis.append(poli(w, est[w]))
        g, i = w
        if g == "D":
            conns.append(DERECHA[i])
        elif g == "I":
            conns.append(("pico:" + i, "ldr1:AO" if i == "GP26" else "pot1:SIG", "orange" if i == "GP26" else "purple"))
        elif g == "A":
            conns.append(ABAJO[i][:3])
        else:
            conns.append(("pico:GP3", "servo1:PWM", "orange"))
    return fp + polis, fc + conns


def waypoints(pts):
    out = []
    for a, b in segmentos(pts):
        dx, dy = b[0] - a[0], b[1] - a[1]
        if abs(dx) > 0.05:
            out.append("h" + fmt(dx))
        if abs(dy) > 0.05:
            out.append("v" + fmt(dy))
    return out


def fmt(v):
    s = ("%.2f" % v).rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def main():
    ent, sal = sys.argv[1], sys.argv[2]
    base = json.load(open(ent, encoding="utf-8"))
    base["parts"] = [p for p in base["parts"] if p["id"] not in RESISTENCIAS]
    for rid, (x, y1) in RESISTENCIAS.items():
        base["parts"].append({"type": "wokwi-resistor", "id": rid, "top": round(y1 - RES_PIN1[1], 2),
                              "left": round(x - RES_PIN1[0], 2), "rotate": 90, "attrs": {"value": "220"}})
    polis, conns = optimizar()
    n, sol = cruces(polis)
    print("cruces: %d, solapes: %d" % (n, sol))
    out = [c for c in base["connections"] if c[3] and c[3][0] == "$bb"]
    for (o, d, color), pts in zip(conns, polis):
        out.append([o, d, color, waypoints(pts)])
    base["connections"] = out
    json.dump(base, open(sal, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print("conexiones:", len(out), "->", sal)


if __name__ == "__main__":
    main()
