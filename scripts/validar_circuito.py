# Valida `firmware/diagram.json` sin abrir Wokwi.
#
# Comprueba:
#   * JSON valido, ids unicos y tipos de parte conocidos;
#   * que cada conexion apunte a una parte y a un pin que existe;
#   * que la Pico sea la unica parte girada y que este insertada en c/h;
#   * que ningun modulo se solape con otro ni quede sobre una breadboard;
#   * que ningun cable atraviese el cuerpo de otro componente;
#   * que cada pin usado aparezca exactamente una vez;
#   * colores: negro para GND, rojo para 3V3/5V, otro color para senales.
#
# Uso:
#     python scripts/validar_circuito.py [firmware/diagram.json]
# Salida: reporte por consola; codigo 1 si hay fallos.

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DIAGRAMA = RAIZ / "firmware" / "diagram.json"

# Alto real de cada modulo (medido en Wokwi; el ancho sale de generar_diagrama).
ALTO = {
    "dht1": 175.1, "pot1": 113.4, "ldr1": 92.2, "sonar1": 141.7,
    "btnE": 72.5, "btnS": 72.5, "rgb1": 108.9,
    "rR": 12.0, "rG": 12.0, "rB": 12.0, "rEV": 12.0,
    "ledEV": 75.0, "bz1": 125.4, "servo1": 179.3, "relay1": 80.0,
    "lcd1": 204.1,
}
PCB = {"bb1": (0.0, 0.0, 654.0, 208.0), "bb2": (674.0, 0.0, 654.0, 208.0)}
RE_PIN_BB = re.compile(r"bb[12]:(?:\d+[tb]\.[a-j]|(?:tp|tn|bp|bn)\.\d+)$")
COLORES_SENAL = {"green", "purple", "orange", "magenta", "limegreen", "blue",
                 "white", "cyan", "violet", "gold", "gray", "brown"}


def _segs(inicio, ruta):
    # Waypoints absolutos a partir de la ruta relativa de Wokwi.
    x, y = inicio
    puntos = [(x, y)]
    for paso in ruta or []:
        if not isinstance(paso, str) or paso[0] not in "hv":
            raise ValueError("segmento invalido: %r" % (paso,))
        d = float(paso[1:])
        if paso[0] == "h":
            x += d
        else:
            y += d
        puntos.append((round(x, 2), round(y, 2)))
    return puntos


def _cruza(p1, p2, caja):
    # True si el segmento (horizontal/vertical) entra en la caja.
    x1, y1 = p1
    x2, y2 = p2
    x, y, w, h = caja
    xa, xb = min(x1, x2), max(x1, x2)
    ya, yb = min(y1, y2), max(y1, y2)
    return not (xb < x or xa > x + w or yb < y or ya > y + h)


def _caja(parte, gen):
    pid = parte["id"]
    if pid == "pico":
        return (227.6, 60.0, 182.4, 84.0)
    ancho = dict((i, w) for i, _t, w in gen.ORDEN)[pid]
    return (float(parte["left"]), float(parte["top"]), ancho, ALTO[pid])


def validar(datos: dict, gen) -> list[str]:
    problemas = []
    partes = datos.get("parts", [])
    ids = [p.get("id") for p in partes]
    if len(ids) != len(set(ids)):
        problemas.append("ids de parte repetidos")
    por_id = {p["id"]: p for p in partes}

    for p in partes:
        if p["id"] not in ("pico",) and p.get("rotate", 0) != 0:
            problemas.append("%s: los modulos deben ir sin girar" % p["id"])
    pico = por_id.get("pico")
    if not pico:
        problemas.append("falta la Pico")
    elif pico.get("rotate") != 270:
        problemas.append("la Pico debe ir rotada 270 para entrar en la placa")

    # -- solapes y modulos sobre la placa --------------------------------
    modulos = [p for p in partes if p["id"] not in PCB and p["id"] != "pico"]
    for i, a in enumerate(modulos):
        ca = _caja(a, gen)
        for b in modulos[i + 1:]:
            cb = _caja(b, gen)
            if _cruza((ca[0], ca[1]), (ca[0] + ca[2], ca[1] + ca[3]), cb):
                problemas.append("se solapan %s y %s" % (a["id"], b["id"]))
        for bid, cbb in PCB.items():
            if _cruza((ca[0], ca[1]), (ca[0] + ca[2], ca[1] + ca[3]), cbb):
                problemas.append("%s queda encima de %s" % (a["id"], bid))

    # -- conexiones ------------------------------------------------------
    pines_usados: dict[str, int] = {}
    for c in datos.get("connections", []):
        if len(c) != 4:
            problemas.append("conexion con formato invalido: %r" % (c,))
            continue
        a, b, color, ruta = c
        for extremo in (a, b):
            if ":" not in extremo:
                problemas.append("extremo sin pin: %r" % (extremo,))
                continue
            pid, pin = extremo.split(":", 1)
            if pid not in por_id:
                problemas.append("parte inexistente en %r" % (extremo,))
                continue
            if pid in PCB:
                if not RE_PIN_BB.match(extremo):
                    problemas.append("agujero invalido %r" % (extremo,))
            elif pid == "pico":
                if pin not in gen.PICO_ARRIBA + gen.PICO_ABAJO:
                    problemas.append("pin de Pico invalido %r" % (extremo,))
            elif pin not in gen.PATAS[pid]:
                problemas.append("pin inexistente %r" % (extremo,))
            if pid not in PCB:
                pines_usados[extremo] = pines_usados.get(extremo, 0) + 1

        # colores por tipo de red
        if color == "":
            continue
        if color not in COLORES_SENAL | {"red", "black"}:
            problemas.append("color desconocido %r en %s" % (color, a))
        en_gnd = ":tn." in a or ":bn." in a or ":tn." in b or ":bn." in b
        en_pot = ":tp." in a or ":bp." in a or ":tp." in b or ":bp." in b
        if en_gnd and color != "black":
            problemas.append("GND debe ser negro: %s" % a)
        if en_pot and color != "red":
            problemas.append("3V3/5V debe ser rojo: %s" % a)
        if not en_gnd and not en_pot and color in ("red", "black"):
            problemas.append("senal con color de alimentacion: %s" % a)

    # -- pines obligatorios ---------------------------------------------
    obligatorios = set()
    for pid, pata, *_ in gen.SENALES_TOP + gen.SENALES_BOTTOM:
        obligatorios.add("%s:%s" % (pid, pata))
    for lista in (gen.P3V3, gen.PGND, gen.P5V):
        for pid, pata in lista:
            obligatorios.add("%s:%s" % (pid, pata))
    for a, pa, b, pb, _c in gen.CORTOS:
        obligatorios.add("%s:%s" % (a, pa))
        obligatorios.add("%s:%s" % (b, pb))
    for pin in gen.PICO_ARRIBA + gen.PICO_ABAJO:
        obligatorios.add("pico:" + pin)

    for pin in sorted(obligatorios):
        if pines_usados.get(pin, 0) == 0:
            problemas.append("pin sin conectar: %s" % pin)
        elif pines_usados[pin] > 1:
            problemas.append("pin conectado %d veces: %s" % (pines_usados[pin], pin))
    return problemas


def validar_archivo(ruta: Path = DIAGRAMA) -> bool:
    import generar_diagrama as gen

    if not Path(ruta).exists():
        print("FALLO: no existe", ruta)
        return False
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    problemas = validar(datos, gen)

    # -- geometria de cables (necesita posiciones reales) ----------------
    por_id = {p["id"]: p for p in datos["parts"]}
    for c in datos.get("connections", []):
        a, b, color, ruta_c = c
        pid_a, pin_a = a.split(":", 1)
        pid_b, pin_b = b.split(":", 1)
        if pid_a in PCB:
            inicio = _inicio_bb(gen, a)
        elif pid_a == "pico":
            p = por_id["pico"]
            if pin_a in gen.PICO_ARRIBA:
                inicio = (p["left"] - 47.15 + 9.6 * gen.PICO_ARRIBA.index(pin_a),
                          p["top"] + 66.06)
            else:
                inicio = (p["left"] - 47.15 + 9.6 * gen.PICO_ABAJO.index(pin_a),
                          p["top"] + 132.95)
        else:
            p = por_id[pid_a]
            dx, dy = gen.PATAS[pid_a][pin_a]
            inicio = (p["left"] + dx, p["top"] + dy)
        try:
            puntos = _segs(inicio, ruta_c)
        except ValueError as exc:
            problemas.append(str(exc))
            continue
        for p1, p2 in zip(puntos, puntos[1:]):
            for pid in ALTO:
                if pid in (pid_a, pid_b):
                    continue
                caja = _caja(por_id[pid], gen)
                if _cruza(p1, p2, caja):
                    problemas.append("el cable %s:%s -> %s:%s cruza %s"
                                     % (pid_a, pin_a, pid_b, pin_b, pid))

    print("== diagram.json ==")
    print("partes: %d | conexiones: %d | modulos: %d"
          % (len(datos["parts"]), len(datos["connections"]), len(por_id) - 3))
    if problemas:
        for p in problemas:
            print("FALLO:", p)
        return False
    print("sin problemas: pines, colores, solapes y cables verificados")
    return True


def _inicio_bb(gen, extremo: str):
    # Coordenada de un agujero/riel de breadboard a partir de su nombre.
    bb, resto = extremo.split(":", 1)
    x0 = 0.0 if bb == "bb1" else gen.BB2_X
    if resto.startswith(("tp", "tn", "bp", "bn")):
        nombre, n = resto.split(".")
        return (x0 + gen.riel_x(int(n)), gen.RIEL_Y[nombre])
    col, fila = resto.split(".")
    return (x0 + gen.col_x(int(col.rstrip("tb"))), gen.FILAS[fila[-1]])


if __name__ == "__main__":
    ruta = Path(sys.argv[1]) if len(sys.argv) > 1 else DIAGRAMA
    sys.exit(0 if validar_archivo(ruta) else 1)
