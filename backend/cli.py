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
#     python -m backend.cli rfid listar
#     python -m backend.cli rfid recargar 01:02:03:04 5
#     python -m backend.cli rfid bloquear AA:BB:CC:DD
#     python -m backend.cli rfid desbloquear AA:BB:CC:DD
#     python -m backend.cli ocpp [--n 20]          (bitacora de mensajes OCPP)
#     python -m backend.cli pagos [01:02:03:04] [--n 20]  (historial de pagos)
#
# Los comandos `rfid` trabajan directo sobre SQLite (no necesitan broker ni
# nodo). El saldo es SIMULADO: recargar no cobra dinero real.

from __future__ import annotations

import argparse
import asyncio
import json
import time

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
    from . import certificados
    from .mqtt_bridge import crear_puentes

    st = Storage(cfg.db_path)
    # Mismos brokers que el backend (local y nube), pero con otro client_id
    # y sesion limpia, para no desplazar la sesion del backend.
    ca = certificados.CARPETA / "ca.crt"
    ca_local = str(ca) if cfg.local_broker_tls and ca.exists() else ""
    br = crear_puentes(cfg, asyncio.get_running_loop(), ca_local, rol="cli", persistente=False)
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


def _rfid(st, args):
    # args = [accion, uid?, monto?]
    accion = args[0] if args else "listar"
    if accion == "listar":
        tabla(st.idtags(), ["uid", "nombre", "saldo_usd", "activo", "ultima_sesion",
                            "ultima_kwh", "ultimo_costo"])
        return 0
    if len(args) < 2:
        print("falta el UID (ejemplo: rfid %s 01:02:03:04)" % accion)
        return 2
    uid = args[1]
    if accion == "recargar":
        if len(args) < 3:
            print("falta el monto (ejemplo: rfid recargar %s 5)" % uid)
            return 2
        try:
            saldo = st.recargar_saldo(uid, args[2])
        except ValueError as exc:
            print("monto invalido: %s" % exc)
            return 2
        if saldo is None:
            print("manilla desconocida: %s" % uid)
            return 1
        print("%s recargada; saldo %.2f USD (simulado)" % (uid, saldo))
        return 0
    if accion in ("bloquear", "desbloquear"):
        if not st.fijar_activo(uid, accion == "desbloquear"):
            print("manilla desconocida: %s" % uid)
            return 1
        print("%s %s" % (uid, "bloqueada" if accion == "bloquear" else "desbloqueada"))
        return 0
    print("accion rfid desconocida: %s (listar | recargar | bloquear | desbloquear)" % accion)
    return 2


def _hora(ts):
    return time.strftime("%H:%M:%S", time.localtime(ts))


def _usd(v):
    # Montos con 3 decimales: una carga de la demo cuesta centavos (0.029).
    return "-" if v is None else "%.3f" % v


def _pagos(st, args, n):
    # Historial de pagos con manilla (opcional: solo los de un UID) y los
    # totales por manilla.
    uid = args[0] if args else None
    filas = st.pagos(uid, n)
    if uid and not filas:
        print("sin pagos para %s" % uid)
        return 0
    for f in filas:
        f["fecha"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(f["ts_fin"]))
        f["kwh"] = "%.3f" % f["energia_kwh"]
        f["cobrado_usd"] = _usd(f["costo_usd"])
        f["saldo_despues"] = _usd(f["saldo_restante_usd"])
    tabla(filas, ["fecha", "idtag", "sesion", "kwh", "duracion_s", "cobrado_usd",
                  "saldo_despues", "motivo", "pago_id"])
    print("\n== Total por manilla ==")
    resumen = st.resumen_pagos()
    for f in resumen:
        f["total_usd"] = _usd(f["total_usd"])
        f["energia_kwh"] = "%.3f" % f["energia_kwh"]
    tabla(resumen, ["nombre", "uid", "cargas", "energia_kwh", "total_usd"])
    return 0


def main():
    ap = argparse.ArgumentParser(description="Historicos EV SmartCharge")
    ap.add_argument("accion", choices=["lecturas", "historico", "eventos", "comandos",
                                       "sesiones", "estadisticas", "enviar", "rfid",
                                       "ocpp", "pagos"])
    ap.add_argument("texto", nargs="*")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--horas", type=float, default=24)
    ap.add_argument("--nivel")
    a = ap.parse_args()
    cfg = config.cargar()
    if a.accion == "enviar":
        asyncio.run(_enviar(cfg, " ".join(a.texto) or "ping"))
        return
    st = Storage(cfg.db_path)
    if a.accion == "rfid":
        raise SystemExit(_rfid(st, a.texto))
    if a.accion == "pagos":
        raise SystemExit(_pagos(st, a.texto, a.n))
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
        tabla(st.sesiones(a.n), ["sesion", "energia_kwh", "duracion_s", "costo_usd", "motivo",
                                 "uid", "idtag", "saldo_restante_usd", "ocpp_transaction_id"])
    elif a.accion == "ocpp":
        # Lo mas nuevo arriba. dir: tx = lo mando el cargador, rx = la CSMS.
        filas = st.ocpp_mensajes(a.n)
        for f in filas:
            f["hora"] = _hora(f["ts"])
        tabla(filas, ["hora", "direccion", "tipo", "accion", "payload"])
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
