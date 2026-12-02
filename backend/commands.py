# Envio de comandos al nodo con validacion, auditoria y confirmacion (ACK).
#
# Flujo:  validar -> registrar (ENVIADO) -> firmar -> publicar en .../cmd ->
#         esperar ACK en .../ack -> OK | RECHAZADO   (o TIMEOUT a los N s)
#
# Firma: el broker es publico, asi que cada comando va firmado con
# HMAC-SHA256 y la clave CMD_KEY (la misma de firmware/secretos.py). Lo que
# viaja es {"v": 2, "body": "<json del comando>", "sig": "<hex>"}; la firma
# cubre el texto exacto de body, que lleva el id, el nodo destino y la hora
# (ts_ms) para que la Pico pueda rechazar copias viejas o repetidas.

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
import uuid

# lista blanca: comando -> validador de argumentos
def _sin_args(a):
    return {}


def _modo(a):
    m = str(a.get("mode", "")).lower()
    if m not in ("eco", "normal", "fast"):
        raise ValueError("mode debe ser eco | normal | fast")
    return {"mode": m}


def _limite(a):
    kw = float(a.get("kw"))
    if not 1 <= kw <= 50:
        raise ValueError("kw fuera de rango (1..50)")
    return {"kw": kw}


def _dr(a):
    v = a.get("limit_kw")
    if v in (None, "", "off", "none"):
        return {"limit_kw": None}
    kw = float(v)
    if not 0 <= kw <= 50:
        raise ValueError("limit_kw fuera de rango (0..50)")
    return {"limit_kw": kw}


def _hist(a):
    return {"n": max(1, min(int(a.get("n", 5)), 20))}


def _mute(a):
    return {"on": bool(a.get("on", True))}


COMANDOS = {
    "ping": _sin_args, "start": _sin_args, "stop": _sin_args, "reset": _sin_args,
    "estop": _sin_args, "set_mode": _modo, "set_limit": _limite,
    "demand_response": _dr, "history": _hist, "mute": _mute,
}


def parsear_texto(texto: str) -> tuple[str, dict]:
    # Formato de texto (CLI y ThingSpeak TalkBack):
    #
    #         start | stop | reset | ping | estop
    #         set_mode:eco        set_limit:7.5       demand_response:3.0 | demand_response:off
    #         history:10          mute:on | mute:off
    texto = (texto or "").strip()
    if ":" not in texto:
        return texto.lower(), {}
    cmd, val = [x.strip() for x in texto.split(":", 1)]
    cmd = cmd.lower()
    clave = {"set_mode": "mode", "set_limit": "kw", "demand_response": "limit_kw",
             "history": "n", "mute": "on"}.get(cmd)
    if clave is None:
        return cmd, {}
    if cmd == "mute":
        return cmd, {"on": val.lower() in ("1", "on", "true", "si")}
    return cmd, {clave: val}


def firmar_cuerpo(clave: str, cuerpo: dict) -> dict:
    # Envuelve cualquier contenido en el formato firmado que entiende la Pico
    # (version 2). Lo usan los comandos y la lista de manillas.
    texto = json.dumps(cuerpo, separators=(",", ":"))
    sig = hmac.new(clave.encode(), texto.encode(), hashlib.sha256).hexdigest()
    return {"v": 2, "body": texto, "sig": sig}


def firmar(clave: str, cid: str, dev: str, cmd: str, args: dict, origen: str,
           ts_ms: int | None = None) -> dict:
    # Arma un comando firmado.
    return firmar_cuerpo(clave, {"id": cid, "dev": dev, "cmd": cmd, "args": args,
                                 "source": origen,
                                 "ts_ms": int(time.time() * 1000) if ts_ms is None else ts_ms})


class CommandService:
    def __init__(self, cfg, storage, bridge, notificar=None):
        self.cfg = cfg
        self.storage = storage
        self.bridge = bridge
        self.notificar = notificar or (lambda *_: None)
        self._pendientes: dict[str, asyncio.Future] = {}

    async def enviar(self, cmd: str, args: dict | None = None, origen: str = "panel",
                     device: str | None = None) -> dict:
        cmd = (cmd or "").lower()
        if cmd not in COMANDOS:
            return {"ok": False, "estado": "INVALIDO", "error": "comando no permitido: %s" % cmd}
        try:
            args = COMANDOS[cmd](args or {})
        except (ValueError, TypeError) as exc:
            return {"ok": False, "estado": "INVALIDO", "error": str(exc)}

        dev = device or self.cfg.device_id
        clave = getattr(self.cfg, "cmd_key", "")
        if not clave:
            return {"ok": False, "estado": "INVALIDO",
                    "error": "falta CMD_KEY en el .env: la Pico no acepta comandos sin firma"}
        cid = uuid.uuid4().hex[:12]
        self.storage.registrar_comando(cid, dev, cmd, args, origen)
        fut = asyncio.get_running_loop().create_future()
        self._pendientes[cid] = fut
        msg = firmar(clave, cid, dev, cmd, args, origen)
        self.bridge.publicar(self.cfg.topic("cmd", dev), msg, qos=1)
        self.notificar("comando", {"id": cid, "cmd": cmd, "args": args, "origen": origen})
        try:
            ack = await asyncio.wait_for(fut, self.cfg.ack_timeout_s)
        except asyncio.TimeoutError:
            lat = self.storage.cerrar_comando(cid, "TIMEOUT")
            self.notificar("ack", {"id": cid, "cmd": cmd, "estado": "TIMEOUT"})
            return {"ok": False, "estado": "TIMEOUT", "id": cid, "latencia_ms": lat}
        finally:
            self._pendientes.pop(cid, None)
        estado = "OK" if ack.get("ok") else "RECHAZADO"
        lat = self.storage.cerrar_comando(cid, estado, ack.get("result"))
        res = {"ok": bool(ack.get("ok")), "estado": estado, "id": cid,
               "resultado": ack.get("result"), "latencia_ms": lat}
        self.notificar("ack", dict(res, cmd=cmd))
        return res

    def recibir_ack(self, ack: dict) -> None:
        fut = self._pendientes.get(ack.get("id"))
        if fut and not fut.done():
            fut.set_result(ack)
        elif ack.get("id"):
            # ACK tardio (o de un comando enviado por otro backend): se audita igual
            self.storage.cerrar_comando(ack["id"], "OK" if ack.get("ok") else "RECHAZADO",
                                        ack.get("result"))
