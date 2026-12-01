# Genera las figuras de historicos del informe a partir de la base SQLite.
#
#   docs/capturas/historico_potencias.png   flujo de potencia de la microrred + eventos
#   docs/capturas/cli_*.png                 salida real de la CLI de historicos
#                                           (renderizada como imagen de terminal)
#
# Uso (despues de una demo, con data/evcharge.db poblada):
#     python scripts/reporte_historico.py
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
DB = RAIZ / "data" / "evcharge.db"
CAPT = RAIZ / "docs" / "capturas"

CLI = [
    ("cli_lecturas", ["lecturas", "--n", "12"]),
    ("cli_eventos", ["eventos", "--n", "16"]),
    ("cli_comandos", ["comandos", "--n", "14"]),
    ("cli_sesiones", ["sesiones"]),
    ("cli_estadisticas", ["estadisticas", "--horas", "24"]),
]


def grafico_potencias():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    filas = con.execute(
        "SELECT ts_nodo, pv_kw, carga_kw, ev_kw, red_kw, limite_kw FROM lecturas "
        "ORDER BY ts_nodo").fetchall()
    evs = con.execute(
        "SELECT ts_nodo, tipo, nivel FROM eventos WHERE nivel IN ('warning','critical') "
        "ORDER BY ts_nodo").fetchall()
    con.close()
    if not filas:
        raise SystemExit("la base no tiene lecturas: ejecuta primero la demo")
    t = [datetime.fromtimestamp(f["ts_nodo"]) for f in filas]
    fig, ax = plt.subplots(figsize=(12, 5), dpi=150)
    series = [("pv_kw", "Solar", "#1a7f37"), ("carga_kw", "Edificio", "#8250df"),
              ("ev_kw", "Cargador EV", "#1f6feb"), ("red_kw", "Red (import.)", "#bf8700")]
    for col, nombre, color in series:
        ax.plot(t, [f[col] for f in filas], label=nombre, color=color, lw=1.8)
    ax.step(t, [f["limite_kw"] for f in filas], where="post", ls="--", color="#cf222e",
            lw=1.2, label="Límite de red")
    y_max = ax.get_ylim()[1]
    for e in evs:
        x = datetime.fromtimestamp(e["ts_nodo"])
        color = "#cf222e" if e["nivel"] == "critical" else "#bf8700"
        ax.axvline(x, color=color, alpha=.35, lw=1)
        ax.text(x, y_max * .98, " " + e["tipo"], rotation=90, va="top", fontsize=7, color=color)
    ax.set_ylabel("kW")
    ax.set_title("Histórico de la microrred (SQLite: tabla lecturas + eventos)")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M:%S"))
    ax.grid(alpha=.25)
    ax.legend(loc="upper left", ncol=5, fontsize=8, framealpha=.9)
    fig.tight_layout()
    salida = CAPT / "historico_potencias.png"
    fig.savefig(salida)
    plt.close(fig)
    print("->", salida.relative_to(RAIZ))


def imagen_terminal(nombre, comando, texto):
    lineas = ["$ python -m backend.cli " + " ".join(comando), ""] + texto.rstrip().splitlines()
    ancho = max(len(x) for x in lineas)
    fig = plt.figure(figsize=(max(6, ancho * 0.08 + 0.3), 0.24 * len(lineas) + 0.5), dpi=150)
    fig.patch.set_facecolor("#0d1117")
    for i, linea in enumerate(lineas):
        fig.text(0.015, 1 - (i + 1) / (len(lineas) + 1), linea, family="monospace", fontsize=8.5,
                 color="#7ee787" if i == 0 else "#e6edf3", va="center")
    salida = CAPT / (nombre + ".png")
    fig.savefig(salida, facecolor=fig.get_facecolor())
    plt.close(fig)
    print("->", salida.relative_to(RAIZ))


def capturas_cli():
    for nombre, args in CLI:
        r = subprocess.run([sys.executable, "-m", "backend.cli", *args], cwd=RAIZ,
                           capture_output=True, text=True, encoding="utf-8")
        imagen_terminal(nombre, args, r.stdout or r.stderr)


if __name__ == "__main__":
    CAPT.mkdir(parents=True, exist_ok=True)
    grafico_potencias()
    capturas_cli()
