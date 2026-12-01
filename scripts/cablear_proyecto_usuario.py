# Cablea el diagrama de Wokwi del usuario SIN mover sus partes.
#
# Toma las partes tal como estan en el proyecto del usuario (posiciones y giros
# medidos en Wokwi) y traza cables ortogonales con un enrutador A* en rejilla:
#
#   * no atraviesa cuerpos de componentes ni agujeros ajenos de las breadboards;
#   * dos cables nunca comparten tramo (sin solapes);
#   * cada cruce cuesta mucho y cada codo algo, asi que busca pocos de ambos;
#   * para la alimentacion elige el agujero de riel mas conveniente.
#
# Los pines coinciden con firmware/config.py (proyecto ds8_p3).
#
# Uso:  python scripts/cablear_proyecto_usuario.py [entrada.json] [salida.json]
from __future__ import annotations

import heapq
import itertools
import json
import random
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ENTRADA = RAIZ / ".tmp" / "proyecto_usuario.json"
SALIDA = RAIZ / ".tmp" / "proyecto_usuario_cableado.json"

G = 4.8                      # paso de la rejilla (medio paso de breadboard)
X0, Y0, X1, Y1 = -370.0, -200.0, 830.0, 318.0
NX, NY = int((X1 - X0) / G) + 1, int((Y1 - Y0) / G) + 1
C_PASO, C_PLACA, C_CODO, C_CRUCE, C_VECINO = 1.0, 4.0, 22.0, 70.0, 5.0
STUB_EXTRA = 2              # celdas rectas extra al salir de un pin

# ---------------------------------------------------------------- geometria medida
# Cajas de los componentes (coordenadas del diagrama) medidas en Wokwi.
CAJAS = {
    "pico": [207.8, 42.4, 407.1, 121.4], "ledEV": [-34.6, -109.2, 5.4, -39.2],
    "servo1": [230.4, 190, 400.5, 309.5], "bz1": [11.4, -122.4, 86.4, -38.8],
    "lcd1": [120.8, -195.2, 423.2, -59.1], "dht1": [474.6, -191.7, 531.7, -75],
    "pot1": [-153.8, -135.7, -78.2, -60.1], "ldr1": [-364, 176, -190.3, 237.5],
    "rgb1": [567.5, -140, 609.6, -67.4], "btnE": [500.2, 86.4, 560.5, 153.7],
    "btnS": [649.4, 86.6, 709.7, 153.9], "sonar1": [648.7, -171.3, 818.8, -76.8],
}
PLACAS = {"bb1": (434.8, 6.6, 763.6, 214.5), "bb2": (-150.792, 25.803, 178.0, 233.7)}

# Pines (x, y, salida) con salida = direccion en la que el cable deja el pin.
PINES: dict[str, tuple[float, float, str]] = {}
_sup = ["VBUS", "VSYS", "GND.8", "3V3_EN", "3V3", "ADC_VREF", "GP28", "GND.7", "GP27",
        "GP26", "RUN", "GP22", "GND.6", "GP21", "GP20", "GP19", "GP18", "GND.5", "GP17", "GP16"]
_inf = ["GP0", "GP1", "GND.1", "GP2", "GP3", "GP4", "GP5", "GND.2", "GP6", "GP7", "GP8",
        "GP9", "GND.3", "GP10", "GP11", "GP12", "GP13", "GND.4", "GP14", "GP15"]
for i, n in enumerate(_sup):
    PINES["pico:" + n] = (220.8 + 9.6 * i, 48.5, "N")
for i, n in enumerate(_inf):
    PINES["pico:" + n] = (220.8 + 9.6 * i, 115.4, "S")
for k, v in {
    "ledEV:A": (-9.6, -67.2, "S"), "ledEV:C": (-19.6, -67.2, "S"),
    "bz1:1": (38.4, -38.6, "S"), "bz1:2": (48.4, -38.6, "S"),
    "lcd1:GND": (125, -163.1, "W"), "lcd1:VCC": (125, -153.6, "W"),
    "lcd1:SDA": (125, -144.1, "W"), "lcd1:SCL": (125, -134.6, "W"),
    "pot1:GND": (-125, -67.4, "S"), "pot1:SIG": (-115, -67.4, "S"), "pot1:VCC": (-105, -67.4, "S"),
    "dht1:VCC": (489.6, -76.9, "S"), "dht1:SDA": (499.1, -76.9, "S"),
    "dht1:NC": (508.7, -76.9, "S"), "dht1:GND": (518.4, -76.9, "S"),
    "rgb1:R": (576.1, -96.2, "S"), "rgb1:COM": (585.6, -86.2, "S"),
    "rgb1:G": (594.0, -96.2, "S"), "rgb1:B": (603.3, -96.2, "S"),
    "sonar1:VCC": (720, -76.5, "S"), "sonar1:TRIG": (730, -76.5, "S"),
    "sonar1:ECHO": (740, -76.5, "S"), "sonar1:GND": (750, -76.5, "S"),
    "servo1:GND": (230.4, 239.8, "W"), "servo1:V+": (230.4, 249.3, "W"),
    "servo1:PWM": (230.4, 258.8, "W"),
    "ldr1:VCC": (-192.2, 192.2, "E"), "ldr1:GND": (-192.2, 202.2, "E"),
    "ldr1:DO": (-192.2, 212.0, "E"), "ldr1:AO": (-192.2, 221.7, "E"),
}.items():
    PINES[k] = v


def agujeros(bb: str) -> dict[str, tuple[float, float]]:
    # Todos los agujeros de una breadboard-half (30 columnas, rieles de 25).
    ox, oy = PLACAS[bb][:2]
    out = {}
    filas = {"a": 51, "b": 60.6, "c": 70.2, "d": 79.8, "e": 89.4,
             "f": 118.2, "g": 127.8, "h": 137.4, "i": 147, "j": 156.6}
    for c in range(1, 31):
        for f, y in filas.items():
            lado = "t" if f in "abcde" else "b"
            out["%s:%d%s.%s" % (bb, c, lado, f)] = (ox + 26 + (c - 1) * 9.6, oy + y)
    for riel, y in (("tp", 12.3), ("tn", 22.3), ("bp", 186.3), ("bn", 196.3)):
        for n in range(1, 26):
            out["%s:%s.%d" % (bb, riel, n)] = (ox + 34 + (n - 1) * 9.6 + ((n - 1) // 5) * 9.6, oy + y)
    return out


AGUJEROS = {**agujeros("bb1"), **agujeros("bb2")}
# Agujeros que ya ocupan las patas de los pulsadores (montados por el usuario).
OCUPADOS = {"bb1:10t.d", "bb1:8t.d", "bb1:10b.i", "bb1:8b.i",
            "bb1:22b.i", "bb1:24b.i", "bb1:22t.d", "bb1:24t.d"}


def riel(bb, nombre):
    return [k for k in AGUJEROS if k.startswith("%s:%s." % (bb, nombre))]


def columna(bb, col, lado):
    return [k for k in AGUJEROS if k.startswith("%s:%d%s." % (bb, col, lado)) and k not in OCUPADOS]


# ---------------------------------------------------------------- conexiones
# (origenes, destinos, color). Cada lista es un conjunto: el enrutador elige el
# par que da el mejor recorrido.
V33, GND = "red", "black"
RIELES = {V33: [("bb2", "tp"), ("bb2", "bp"), ("bb1", "tp"), ("bb1", "bp")],
          GND: [("bb2", "tn"), ("bb2", "bn"), ("bb1", "tn"), ("bb1", "bn")]}
FUENTE = {V33: ["pico:3V3"],
          GND: ["pico:GND.%d" % i for i in range(1, 9)]}


def huecos(pol):
    return [h for bb, r in RIELES[pol] for h in riel(bb, r)]


def destino_pot(pol):
    # Un pin de alimentacion puede ir a cualquier riel de su polaridad o a la Pico.
    # el pin 3V3 de la Pico queda reservado para alimentar los rieles
    return huecos(pol) + (FUENTE[pol] if pol == GND else [])


CONEXIONES = [
    # senales (pines de firmware/config.py)
    (["pico:GP28"], ["dht1:SDA"], "green"),
    (["pico:GP27"], ["pot1:SIG"], "purple"),
    (["pico:GP26"], ["ldr1:AO"], "orange"),
    (["pico:GP22"], ["rgb1:R"], "magenta"),
    (["pico:GP21"], ["rgb1:G"], "limegreen"),
    (["pico:GP20"], ["rgb1:B"], "blue"),
    (["pico:GP19"], columna("bb1", 10, "t"), "white"),
    (["pico:GP18"], columna("bb1", 22, "t"), "cyan"),
    (["pico:GP17"], ["sonar1:TRIG"], "violet"),
    (["pico:GP16"], ["sonar1:ECHO"], "gold"),
    (["pico:GP2"], ["ledEV:A"], "yellow"),
    (["pico:GP3"], ["servo1:PWM"], "orange"),
    (["pico:GP4"], ["lcd1:SDA"], "blue"),
    (["pico:GP5"], ["lcd1:SCL"], "gold"),
    (["pico:GP6"], ["bz1:2"], "purple"),
] + [([pin], destino_pot(pol), pol) for pin, pol in [
    ("pot1:VCC", V33), ("pot1:GND", GND), ("ledEV:C", GND), ("bz1:1", GND),
    ("lcd1:VCC", V33), ("lcd1:GND", GND), ("ldr1:VCC", V33), ("ldr1:GND", GND),
    ("servo1:V+", V33), ("servo1:GND", GND), ("dht1:VCC", V33), ("dht1:GND", GND),
    ("rgb1:COM", GND), ("sonar1:VCC", V33), ("sonar1:GND", GND)]] + [
    (columna("bb1", 8, "t"), destino_pot(GND), GND),
    (columna("bb1", 24, "t"), destino_pot(GND), GND),
]


def riel_de(nodo):
    if nodo in AGUJEROS:
        bb, resto = nodo.split(":")
        r = resto.split(".")[0]
        if r in ("tp", "tn", "bp", "bn"):
            return (bb, r)
    return None


# ---------------------------------------------------------------- rejilla
DIRS = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}


def celda(x, y):
    return int(round((x - X0) / G)), int(round((y - Y0) / G))


def coord(i, j):
    return X0 + i * G, Y0 + j * G


def dentro(c):
    return 0 <= c[0] < NX and 0 <= c[1] < NY


class Rejilla:
    def __init__(self):
        self.bloq: set = set()
        self.placa: set = set()
        for caja in CAJAS.values():
            a, b = celda(caja[0], caja[1])
            c, d = celda(caja[2], caja[3])
            for i in range(a, c + 1):
                for j in range(b, d + 1):
                    self.bloq.add((i, j))
        for x0, y0, x1, y1 in PLACAS.values():
            a, b = celda(x0, y0)
            c, d = celda(x1, y1)
            for i in range(a, c + 1):
                for j in range(b, d + 1):
                    self.placa.add((i, j))
        self.agujero = {celda(*p): k for k, p in AGUJEROS.items()}
        self.pin = {}
        for k, (x, y, _) in PINES.items():
            self.pin[celda(x, y)] = k
        self.uso: dict = {}          # celda -> set('H','V')
        self.usados: set = set()     # agujeros/pines con cable
        self.stub_ocupado: set = set()

    # tramo de salida de un pin: hasta quedar fuera de su componente
    def salida(self, pin):
        x, y, d = PINES[pin]
        dx, dy = DIRS[d]
        c = celda(x, y)
        camino = [c]
        while c in self.bloq or len(camino) < 2:
            c = (c[0] + dx, c[1] + dy)
            camino.append(c)
        for _ in range(STUB_EXTRA):
            n = (c[0] + dx, c[1] + dy)
            if n in self.bloq or n in self.agujero or n in self.pin:
                break
            c = n
            camino.append(c)
        return camino, d

    def coste_paso(self, c, orient, n_ok):
        if c in self.bloq and c not in n_ok:
            return None
        if c in self.agujero and c not in n_ok:
            return None
        if c in self.pin and c not in n_ok:
            return None
        u = self.uso.get(c)
        extra = 0.0
        if u:
            if orient in u:
                return None          # solape
            extra += C_CRUCE
        for d in DIRS.values():      # mantener distancia con cables paralelos
            v = self.uso.get((c[0] + d[0], c[1] + d[1]))
            if v and orient in v:
                extra += C_VECINO
        return (C_PLACA if c in self.placa else C_PASO) + extra

    def ruta(self, origenes, destinos):
        # A* multi-origen/multi-destino. Devuelve (celdas, extremo_o, extremo_d).
        inicios = []
        for o in origenes:
            if o in PINES:
                cam, d = self.salida(o)
                if any(c in self.stub_ocupado for c in cam[1:]):
                    continue
                inicios.append((cam, d, o))
            else:
                if o in self.usados and not o.startswith(("bb1:tp", "bb1:tn", "bb2:tp", "bb2:tn", "bb2:bp", "bb2:bn")):
                    pass
                if o in self.usados:
                    continue
                inicios.append(([celda(*AGUJEROS[o])], None, o))
        metas = {}
        for t in destinos:
            if t in self.usados:
                continue
            if t in PINES:
                cam, d = self.salida(t)
                metas[cam[-1]] = (t, cam)
            else:
                metas[celda(*AGUJEROS[t])] = (t, [celda(*AGUJEROS[t])])
        n_ok = set()
        for cam, _, _ in inicios:
            n_ok.update(cam)
        for _, cam in metas.values():
            n_ok.update(cam)
        mx = [m for m in metas]
        if not mx or not inicios:
            return None

        def h(c):
            return min(abs(c[0] - m[0]) + abs(c[1] - m[1]) for m in mx)

        pq, mejor, padre = [], {}, {}
        cnt = itertools.count()
        for cam, d, o in inicios:
            s = (cam[-1], d)
            mejor[s] = 0.0
            padre[s] = (None, (cam, o))
            heapq.heappush(pq, (h(cam[-1]), next(cnt), 0.0, s))
        fin = None
        while pq:
            f, _, g, s = heapq.heappop(pq)
            if g > mejor.get(s, 1e18):
                continue
            c, d = s
            if c in metas:
                fin = s
                break
            for nd, (dx, dy) in DIRS.items():
                if d and DIRS[d] == (-dx, -dy):
                    continue
                n = (c[0] + dx, c[1] + dy)
                if not dentro(n):
                    continue
                orient = "H" if dx else "V"
                cp = self.coste_paso(n, orient, n_ok)
                if cp is None:
                    continue
                if d and nd != d:
                    if self.uso.get(c):
                        continue      # no doblar encima de otro cable
                    cp += C_CODO
                ng = g + cp
                ns = (n, nd)
                if ng < mejor.get(ns, 1e18):
                    mejor[ns] = ng
                    padre[ns] = (s, None)
                    heapq.heappush(pq, (ng + h(n), next(cnt), ng, ns))
        if fin is None:
            return None
        celdas = []
        s = fin
        while True:
            p, ini = padre[s]
            celdas.append(s[0])
            if p is None:
                cam_o, o = ini
                break
            s = p
        celdas.reverse()
        t, cam_t = metas[fin[0]]
        return cam_o[:-1] + celdas + list(reversed(cam_t[:-1])), o, t, mejor[fin]

    def marcar(self, celdas, o, t):
        for a, b in zip(celdas, celdas[1:]):
            orient = "H" if a[1] == b[1] else "V"
            for c in (a, b):
                self.uso.setdefault(c, set()).add(orient)
        for e in (o, t):
            self.usados.add(e)
            if e in PINES:
                self.stub_ocupado.update(self.salida(e)[0])


# ---------------------------------------------------------------- polilinea exacta
def polilinea(celdas, o, t):
    # Celdas -> segmentos alternos H/V con los extremos en la posicion exacta.
    pts = [coord(*c) for c in celdas]
    segs = []   # (orient, linea)
    for a, b in zip(pts, pts[1:]):
        orient = "H" if abs(a[1] - b[1]) < 1e-6 else "V"
        linea = a[1] if orient == "H" else a[0]
        if segs and segs[-1][0] == orient:
            continue
        segs.append([orient, linea])
    po = PINES[o][:2] if o in PINES else AGUJEROS[o]
    pt = PINES[t][:2] if t in PINES else AGUJEROS[t]
    if not segs:
        segs = [["H", po[1]]]
    # anclar primer y ultimo segmento a los extremos exactos
    segs[0][1] = po[1] if segs[0][0] == "H" else po[0]
    need = pt[1] if segs[-1][0] == "H" else pt[0]
    if len(segs) == 1 and abs(segs[0][1] - need) > 1e-6:
        # un solo tramo desalineado: agregar un pequeno quiebre al final
        orient = segs[0][0]
        otro = "V" if orient == "H" else "H"
        mid = (po[0] + pt[0]) / 2 if orient == "H" else (po[1] + pt[1]) / 2
        segs = [[orient, segs[0][1]], [otro, mid], [orient, need]]
    else:
        segs[-1][1] = need
    # puntos de quiebre
    puntos = [po]
    for (oa, la), (ob, lb) in zip(segs, segs[1:]):
        puntos.append((lb, la) if oa == "H" else (la, lb))
    puntos.append(pt)
    return puntos


def a_waypoints(puntos):
    out = []
    for a, b in zip(puntos, puntos[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        if abs(dx) > 0.05:
            out.append("h%s" % _n(dx))
        if abs(dy) > 0.05:
            out.append("v%s" % _n(dy))
    return out


def _n(v):
    s = ("%.2f" % v).rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


def cruces(polis):
    segs = []
    for k, pts in enumerate(polis):
        for a, b in zip(pts, pts[1:]):
            segs.append((k, a, b))
    n = 0
    for (k1, a1, b1), (k2, a2, b2) in itertools.combinations(segs, 2):
        if k1 == k2:
            continue
        h1 = abs(a1[1] - b1[1]) < 1e-6
        h2 = abs(a2[1] - b2[1]) < 1e-6
        if h1 == h2:
            continue
        (ha, hb), (va, vb) = ((a1, b1), (a2, b2)) if h1 else ((a2, b2), (a1, b1))
        y, x = ha[1], va[0]
        if min(ha[0], hb[0]) + 0.5 < x < max(ha[0], hb[0]) - 0.5 and \
           min(va[1], vb[1]) + 0.5 < y < max(va[1], vb[1]) - 0.5:
            n += 1
    return n


def alimentar(rj, res):
    # Agrega cables que alimentan los rieles usados que aun no tienen fuente.
    for pol in (V33, GND):
        while True:
            usados = {riel_de(n) for _, o, t, *_ in res for n in (o, t)} - {None}
            alim = set()
            # rieles conectados a la fuente (directa o por otro riel)
            cambio = True
            fuentes = set(FUENTE[pol])
            while cambio:
                cambio = False
                for _, o, t, *_ in res:
                    for a, b in ((o, t), (t, o)):
                        if (a in fuentes or riel_de(a) in alim) and riel_de(b) and riel_de(b) not in alim:
                            alim.add(riel_de(b))
                            cambio = True
            falta = [r for r in RIELES[pol] if r in usados and r not in alim]
            if not falta:
                break
            dst = FUENTE[pol] + [h for r in alim for h in riel(*r)]
            mejor = None
            for r in falta:
                ruta = rj.ruta(riel(*r), dst)
                if ruta and (mejor is None or ruta[3] < mejor[0][3]):
                    mejor = (ruta, riel(*r))
            if mejor is None:
                return None
            (celdas, o, t, coste), org = mejor
            rj.marcar(celdas, o, t)
            res.append((("feed", pol, riel_de(o)), o, t, pol, celdas, org, dst))
    return res


def enrutar(orden):
    rj = Rejilla()
    res, total = [], 0.0
    for idx in orden:
        org, dst, color = CONEXIONES[idx]
        r = rj.ruta(org, dst)
        if r is None:
            return None
        celdas, o, t, coste = r
        rj.marcar(celdas, o, t)
        res.append((idx, o, t, color, celdas, org, dst))
        total += coste
    res = alimentar(rj, res)
    if res is None:
        return None
    return total, res


def codos(pts):
    return max(0, len(pts) - 2)


def puntaje(res):
    # Coste global: largo + codos + cruces (los cruces pesan como ~45 celdas).
    polis = [polilinea(c, a, b) for _, a, b, _, c, *_ in res]
    largo = sum(abs(p[0] - q[0]) + abs(p[1] - q[1]) for pts in polis for p, q in zip(pts, pts[1:])) / G
    return largo + C_CODO * sum(codos(p) for p in polis) + C_CRUCE * cruces(polis)


def rejilla_con(res, excepto=None):
    rj = Rejilla()
    for k, (idx, o, t, color, celdas, *_) in enumerate(res):
        if k != excepto:
            rj.marcar(celdas, o, t)
    return rj


def mejorar(res, pasadas=4):
    # Rip-up and reroute: saca cada cable y lo vuelve a trazar con los demas fijos.
    for p in range(pasadas):
        cambios = 0
        for k in range(len(res)):
            idx, o, t, color, celdas, org, dst = res[k]
            rj = rejilla_con(res, excepto=k)
            if isinstance(idx, int) and color in (V33, GND):
                # solo rieles que ya estan alimentados por otros cables
                ok = set(FUENTE[color]) | {h for _, a, b, *_ in res[:k] + res[k + 1:]
                                           for n in (a, b) if riel_de(n) for h in riel(*riel_de(n))}
                dst = [d for d in dst if d in ok or d == t]
            r = rj.ruta(org, dst)
            if r is None:
                continue
            nuevas, no, nt, _ = r
            prueba = res[:k] + [(idx, no, nt, color, nuevas, org, dst)] + res[k + 1:]
            if puntaje(prueba) < puntaje(res) - 1e-6:
                res = prueba
                cambios += 1
        nc = cruces([polilinea(c, a, b) for _, a, b, _, c, *_ in res])
        print("  pasada %d: %d cambios, cruces %d, puntaje %.0f" % (p + 1, cambios, nc, puntaje(res)))
        if not cambios:
            break
    return res


def conectado(res):
    # Comprueba que todo 3V3/GND llegue a la Pico (union-find sobre rieles).
    padre = {}

    def f(x):
        padre.setdefault(x, x)
        while padre[x] != x:
            x = padre[x]
        return x
    nodo = lambda n: riel_de(n) or (("pico", "GND") if n.startswith("pico:GND") else n)
    for _, o, t, *_ in res:
        padre[f(nodo(o))] = f(nodo(t))
    malos = []
    for _, o, t, color, *_ in res:
        if color == V33 and f(nodo(o)) != f("pico:3V3"):
            malos.append((o, t))
        if color == GND and f(nodo(o)) != f(("pico", "GND")):
            malos.append((o, t))
    return malos


def main():
    ent = Path(sys.argv[1]) if len(sys.argv) > 1 else ENTRADA
    sal = Path(sys.argv[2]) if len(sys.argv) > 2 else SALIDA
    base = json.loads(ent.read_text(encoding="utf-8"))
    n = len(CONEXIONES)
    rnd = random.Random(7)
    largo = lambda i: sum(abs(a - b) for a, b in zip(PINES.get(CONEXIONES[i][0][0], (0, 0))[:2],
                                                      (PINES.get(CONEXIONES[i][1][0]) or AGUJEROS[CONEXIONES[i][1][0]])[:2]))
    ordenes = [sorted(range(n), key=largo), sorted(range(n), key=largo, reverse=True), list(range(n))]
    ordenes += [rnd.sample(range(n), n) for _ in range(int(sys.argv[3]) if len(sys.argv) > 3 else 6)]
    mejor = None
    for k, orden in enumerate(ordenes):
        r = enrutar(orden)
        if r is None:
            print("orden %d: sin solucion" % k)
            continue
        total, res = r
        res = mejorar(res)
        polis = [polilinea(c, o, t) for _, o, t, _, c, *_ in res]
        nc = cruces(polis)
        print("orden %d: coste %.0f, cruces %d" % (k, total, nc))
        sc = puntaje(res)
        print("   puntaje %.0f" % sc)
        if mejor is None or sc < mejor[0][1]:
            mejor = ((nc, sc), res, polis)
    (nc, total), res, polis = mejor
    conns = [c for c in base["connections"] if "$bb" in c[3]]
    print("sin conexion a la fuente:", conectado(res))
    for (idx, o, t, color, *_), pts in sorted(zip(res, polis), key=lambda z: str(z[0][0]).zfill(3)):
        conns.append([o, t, color, a_waypoints(pts)])
    base["connections"] = conns
    sal.write_text(json.dumps(base, indent=2, ensure_ascii=False), encoding="utf-8")
    print("mejor: cruces %d, coste %.0f, conexiones %d -> %s" % (nc, total, len(conns), sal))


if __name__ == "__main__":
    main()
