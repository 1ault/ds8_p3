# Consultas de historicos desde la terminal.
#
# Uso:
#     python -m backend.cli lecturas [--n 20]
#     python -m backend.cli historico [--horas 1]
#     python -m backend.cli eventos [--n 20] [--nivel critical]
#     python -m backend.cli comandos [--n 20]
#     python -m backend.cli sesiones
#     python -m backend.cli estadisticas [--horas 24]
#     python -m backend.cli enviar "set_mode:eco"      (requiere backend/broker)

from __future__ import annotations

import argparse
import asyncio
import json

from . import config
from .storage import Storage


def tabla(filas, columnas=None):
    if not filas:
        print("(sin datos)")
        return
    columnas = columnas or list(filas[0].keys())
    anchos = {c: max(len(c), *(len(_fmt(f.get(c))) for f in filas)) for c in columnas}
    print("  ".join(c.ljust(anchos[c]) for c in columnas))
    print("  ".join("-" * anchos[c] for c in columnas))
    for f in filas:
        print("  ".join(_fmt(f.get(c)).ljust(anchos[c]) for c in columnas))


def _fmt(v):
    if v is None:
        return "-"
    if isinstance(v, float):
        return "%.2f" % v
    return str(v)[:60]


async def _enviar(cfg, texto):
    from .commands import CommandService, parsear_texto
    from .mqtt_bridge import MqttBridge

    st = Storage(cfg.db_path)
    br = MqttBridge(cfg, asyncio.get_running_loop())
    br.iniciar()
    await asyncio.sleep(2)
    svc = CommandService(cfg, st, br)

    async def acks():
        while True:
            _dev, canal, d, _r = await br.cola.get()
            if canal == "ack":
                svc.recibir_ack(d)

    t = asyncio.create_task(acks())
    cmd, args = parsear_texto(texto)
    res = await svc.enviar(cmd, args, origen="cli")
    t.cancel()
    br.detener()
    print(json.dumps(res, indent=2, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description="Historicos EV SmartCharge")
    ap.add_argument("accion", choices=["lecturas", "historico", "eventos", "comandos",
                                       "sesiones", "estadisticas", "enviar"])
    ap.add_argument("texto", nargs="?")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--horas", type=float, default=24)
    ap.add_argument("--nivel")
    a = ap.parse_args()
    cfg = config.cargar()
    if a.accion == "enviar":
        asyncio.run(_enviar(cfg, a.texto or "ping"))
        return
    st = Storage(cfg.db_path)
    if a.accion == "lecturas":
        tabla(st.ultimas_lecturas(a.n))
    elif a.accion == "historico":
        tabla(st.historico(a.horas), ["ts_iso", "estado", "pv_kw", "carga_kw", "ev_kw", "red_kw",
                                      "temp_c"])
    elif a.accion == "eventos":
        tabla(st.eventos(a.n, a.nivel), ["ts_iso", "tipo", "nivel", "datos"])
    elif a.accion == "comandos":
        tabla(st.comandos(a.n), ["id", "comando", "argumentos", "origen", "estado", "latencia_ms"])
    elif a.accion == "sesiones":
        tabla(st.sesiones(a.n), ["sesion", "energia_kwh", "duracion_s", "costo_usd", "motivo"])
    elif a.accion == "estadisticas":
        e = st.estadisticas(a.horas)
        print("== Resumen de las ultimas %g h ==" % a.horas)
        tabla([{k: v for k, v in e.items() if not isinstance(v, (list, dict))}])
        print("\n== Tiempo por estado ==")
        tabla(e["por_estado"])
        print("\n== Eventos ==")
        tabla(e["eventos"])
        print("\n== Comandos ==")
        tabla(e["comandos"])
        print("\n== Sesiones de carga ==")
        tabla([e["energia_sesiones_kwh"]])


if __name__ == "__main__":
    main()
