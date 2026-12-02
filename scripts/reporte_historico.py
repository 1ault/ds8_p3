# Genera las figuras de historicos del informe a partir de la base SQLite.
#
#   docs/capturas/historico_potencias.png   flujo de potencia de la microrred + eventos
#   docs/capturas/cli_*.png                 salida real de la CLI de historicos
#                                           (renderizada como imagen de terminal)
#
# No usa matplotlib: arma cada figura como una pagina HTML (la grafica es un
# SVG hecho a mano) y le saca una foto con Chrome headless, igual que las
# capturas de Wokwi. Asi no hace falta instalar nada mas.
#
# La grafica muestra la ultima sesion continua de lecturas (desde el ultimo
# hueco de mas de 2 minutos), que es la demo que se acaba de correr.
#
# Uso (despues de una demo, con data/evcharge.db poblada):
#     python scripts/reporte_historico.py
import asyncio
import html
import json
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cdp import Chrome  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
DB = RAIZ / "data" / "evcharge.db"
CAPT = RAIZ / "docs" / "capturas"
HUECO_S = 120

CLI = [
    ("cli_lecturas", ["lecturas", "--n", "12"]),
    ("cli_eventos", ["eventos", "--n", "16"]),
    ("cli_comandos", ["comandos", "--n", "14"]),
    ("cli_sesiones", ["sesiones"]),
    ("cli_estadisticas", ["estadisticas", "--horas", "24"]),
]

SERIES = [("pv_kw", "Solar", "#1a7f37"), ("carga_kw", "Edificio", "#8250df"),
          ("ev_kw", "Cargador EV", "#1f6feb"), ("red_kw", "Red (import.)", "#bf8700")]


def ultima_sesion():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    filas = con.execute(
        "SELECT ts_nodo, pv_kw, carga_kw, ev_kw, red_kw, limite_kw FROM lecturas "
        "ORDER BY ts_nodo").fetchall()
    if not filas:
        raise SystemExit("la base no tiene lecturas: ejecuta primero la demo")
    # Se busca hacia atras el primer hueco grande entre lecturas.
    inicio = 0
    for i in range(len(filas) - 1, 0, -1):
        if filas[i]["ts_nodo"] - filas[i - 1]["ts_nodo"] > HUECO_S:
            inicio = i
            break
    filas = filas[inicio:]
    evs = con.execute(
        "SELECT ts_nodo, tipo, nivel FROM eventos WHERE nivel IN ('warning','critical') "
        "AND ts_nodo BETWEEN ? AND ? ORDER BY ts_nodo",
        (filas[0]["ts_nodo"], filas[-1]["ts_nodo"])).fetchall()
    con.close()
    return filas, evs


def svg_potencias(filas, evs, ancho=1500, alto=620):
    izq, der, arr, aba = 70, 45, 70, 50
    t0, t1 = filas[0]["ts_nodo"], filas[-1]["ts_nodo"]
    valores = [f[c] for f in filas for c, _, _ in SERIES] + [f["limite_kw"] for f in filas]
    y_min = min(0, min(valores)) - 0.5
    y_max = max(valores) + 1.5

    def px(t):
        return izq + (t - t0) / max(t1 - t0, 1) * (ancho - izq - der)

    def py(v):
        return arr + (y_max - v) / (y_max - y_min) * (alto - arr - aba)

    p = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
         'font-family="Segoe UI, Arial" font-size="13">' % (ancho, alto),
         '<rect width="100%" height="100%" fill="white"/>',
         '<text x="%d" y="26" font-size="17" text-anchor="middle">Histórico de la '
         'microrred (SQLite: tabla lecturas + eventos)</text>' % (ancho / 2)]
    # Rejilla horizontal y eje Y.
    paso = 2 if y_max - y_min <= 16 else 5
    v = int(y_min) - int(y_min) % paso
    while v <= y_max:
        if v >= y_min:
            p.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="#ddd"/>'
                     % (izq, ancho - der, py(v), py(v)))
            p.append('<text x="%d" y="%.1f" text-anchor="end" dy="4">%d</text>'
                     % (izq - 8, py(v), v))
        v += paso
    p.append('<text x="18" y="%d" transform="rotate(-90 18 %d)">kW</text>'
             % ((arr + alto - aba) / 2, (arr + alto - aba) / 2))
    # Marcas de hora en el eje X.
    for k in range(7):
        t = t0 + (t1 - t0) * k / 6
        p.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>'
                 % (px(t), alto - aba + 22, datetime.fromtimestamp(t).strftime("%H:%M:%S")))
    # Eventos: linea vertical y nombre.
    for e in evs:
        color = "#cf222e" if e["nivel"] == "critical" else "#bf8700"
        x = px(e["ts_nodo"])
        p.append('<line x1="%.1f" x2="%.1f" y1="%d" y2="%d" stroke="%s" stroke-opacity=".4"/>'
                 % (x, x, arr, alto - aba, color))
        p.append('<text x="%.1f" y="%d" fill="%s" font-size="11" transform="rotate(90 %.1f %d)">%s</text>'
                 % (x + 3, arr + 4, color, x + 3, arr + 4, html.escape(e["tipo"])))
    # Series de potencia.
    for col, _, color in SERIES:
        pts = " ".join("%.1f,%.1f" % (px(f["ts_nodo"]), py(f[col])) for f in filas)
        p.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="2.2"/>' % (pts, color))
    # Limite de red en escalones.
    pts = []
    for i, f in enumerate(filas):
        if i:
            pts.append("%.1f,%.1f" % (px(f["ts_nodo"]), py(filas[i - 1]["limite_kw"])))
        pts.append("%.1f,%.1f" % (px(f["ts_nodo"]), py(f["limite_kw"])))
    p.append('<polyline points="%s" fill="none" stroke="#cf222e" stroke-width="1.6" '
             'stroke-dasharray="7 5"/>' % " ".join(pts))
    # Leyenda.
    x = izq + 10
    for _, nombre, color in SERIES + [("", "Límite de red", "#cf222e")]:
        p.append('<line x1="%d" x2="%d" y1="50" y2="50" stroke="%s" stroke-width="3"%s/>'
                 % (x, x + 26, color, ' stroke-dasharray="6 4"' if "mite" in nombre else ""))
        p.append('<text x="%d" y="54">%s</text>' % (x + 32, nombre))
        x += 50 + len(nombre) * 8
    p.append('<rect x="%d" y="%d" width="%d" height="%d" fill="none" stroke="#999"/>'
             % (izq, arr, ancho - izq - der, alto - arr - aba))
    p.append("</svg>")
    return "".join(p)


def html_terminal(comando, texto):
    lineas = ["$ python -m backend.cli " + " ".join(comando), ""] + texto.rstrip().splitlines()
    cuerpo = "\n".join(
        '<span style="color:#7ee787">%s</span>' % html.escape(l) if i == 0 else html.escape(l)
        for i, l in enumerate(lineas))
    return ('<pre id="fig" style="display:inline-block;margin:0;padding:16px 20px;'
            'background:#0d1117;color:#e6edf3;font:14px Consolas, monospace;'
            'line-height:1.45">%s</pre>' % cuerpo)


async def foto(c, contenido, salida):
    # Pone el contenido en una pagina en blanco y fotografia solo la figura.
    await c.js("document.body.style.margin='0';document.body.style.background='white';"
               "document.body.innerHTML=%s;" % json.dumps(contenido))
    await asyncio.sleep(0.4)
    r = await c.js("(() => {const r=document.getElementById('fig').getBoundingClientRect();"
                   "return [r.x, r.y, Math.ceil(r.width), Math.ceil(r.height)];})()")
    await c.captura(salida, clip=r)
    print("->", salida.relative_to(RAIZ))


async def main():
    CAPT.mkdir(parents=True, exist_ok=True)
    filas, evs = ultima_sesion()
    async with Chrome(puerto=9381, ancho=1700, alto=1400) as c:
        await c.ir("about:blank", 1)
        await foto(c, '<div id="fig" style="display:inline-block">%s</div>'
                   % svg_potencias(filas, evs), CAPT / "historico_potencias.png")
        for nombre, args in CLI:
            r = subprocess.run([sys.executable, "-m", "backend.cli", *args], cwd=RAIZ,
                               capture_output=True, text=True, encoding="utf-8")
            await foto(c, html_terminal(args, r.stdout or r.stderr), CAPT / (nombre + ".png"))


if __name__ == "__main__":
    asyncio.run(main())
