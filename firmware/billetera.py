# Billetera de manillas: la copia local del saldo, para cobrar sin internet.
#
# QUE HACE ESTE ARCHIVO
# ---------------------
# El saldo de cada manilla vive en el backend (tabla idtags de SQLite). Pero
# la Pico y el backend solo se hablan por el broker, que esta en internet. Si
# se cae la conexion, la Pico no podria saber si una manilla tiene saldo.
#
# Por eso la Pico guarda su propia copia:
#   1. el backend publica la lista de manillas (uid, nombre, saldo, activa)
#      en el topico cfg.T_IDTAGS, FIRMADA con CMD_KEY y retenida en el broker;
#   2. la Pico la verifica (commands.py) y la aplica aqui con `aplicar()`;
#   3. al pasar una manilla, `autorizar()` decide SIN preguntar a nadie;
#   4. durante la carga, control.py corta si el costo alcanza el saldo;
#   5. al terminar, `cobrar()` anota el cobro como PENDIENTE, con un id de
#      pago al azar. El session_end lleva ese id al backend;
#   6. cuando el backend lo cobro de verdad, la proxima lista trae ese id en
#      "cobrados" y la Pico borra el pendiente.
#
# Saldo disponible = saldo de la ultima lista - cobros pendientes.
#
# Asi, con o sin internet, la regla es una sola: la Pico cobra. El backend
# lleva la contabilidad oficial y se pone al dia cuando vuelve la conexion.
#
# ANALOGIA COTIDIANA
# ------------------
# Un kiosco de feria sin senal: el cajero tiene la libreta con el saldo de
# cada cliente (la lista), anota cada venta en una hoja aparte (pendientes) y
# al volver a la oficina entrega la hoja. Cuando la oficina le da la libreta
# nueva, tacha de la hoja lo que ya esta registrado.
#
# FORMATO EN LA FLASH (/data/billetera.json)
# ------------------------------------------
#   {"ts": 1796161429000,                   hora (ms) de la lista aplicada
#    "m": {"01:02:03:04": ["Manilla azul", 9.97, 1], ...},
#    "p": [["a1b2c3d4", "01:02:03:04", 0.009], ...]}   cobros pendientes
#
# Se escribe en un temporal y se renombra (igual que estado.json): un corte
# de luz deja la version vieja o la nueva, nunca una a medias.

import json
import os

import config as cfg
from utils import log, rand32


# _redondo: redondea un monto a 4 decimales (decimas de centavo de centavo).
# Entradas: un numero. Salidas: float. Ejemplo: _redondo(0.123456) -> 0.1235.
def _redondo(x):
    return round(float(x), 4)


# Billetera: la copia local de los saldos y los cobros pendientes.
#
# Atributos:
#   ts          ms UNIX de la lista aplicada (0 = nunca llego una lista).
#   manillas    {uid: [nombre, saldo, activa]}.
#   pendientes  [[pago, uid, costo], ...] cobros que el backend aun no confirmo.
# Se crea una vez en App.__init__ (`self.billetera = Billetera()`).
class Billetera:
    # Constructor: arma la ruta y carga lo que haya en la flash.
    # Entradas: base (carpeta de datos, "/data") y log (funcion de una linea).
    # Efectos: lee /data/billetera.json si existe.
    def __init__(self, base=cfg.DATA_DIR, log_fn=log):
        self.ruta = base + "/" + cfg.DATA_WALLET
        self._log = log_fn
        self.ts = 0
        self.manillas = {}
        self.pendientes = []
        self.cargar()

    # cargar: lee la billetera de la flash.
    # Errores: no lanza. Archivo ausente o roto = billetera vacia (sin lista).
    def cargar(self):
        try:
            with open(self.ruta) as f:
                d = json.load(f)
            self.ts = int(d.get("ts", 0))
            self.manillas = d.get("m") or {}
            self.pendientes = d.get("p") or []
        # Primer arranque (no hay archivo) o archivo danado: se empieza vacio
        # y se espera la proxima lista del backend.
        except (OSError, ValueError):
            self.ts = 0
            self.manillas = {}
            self.pendientes = []

    # guardar: escribe la billetera en la flash de forma atomica.
    # Errores: no lanza; si la flash falla, se avisa y se sigue en RAM.
    def guardar(self):
        tmp = self.ruta + ".tmp"
        try:
            with open(tmp, "w") as f:
                json.dump({"ts": self.ts, "m": self.manillas, "p": self.pendientes}, f)
            # En LittleFS (la Pico) rename reemplaza el archivo de un golpe.
            try:
                os.rename(tmp, self.ruta)
            # Windows (las pruebas en la PC) no deja renombrar encima de un
            # archivo que existe: se borra el viejo primero. En la Pico este
            # camino no se usa.
            except OSError:
                os.remove(self.ruta)
                os.rename(tmp, self.ruta)
        # Flash llena o danada: la billetera sigue valiendo en RAM hasta el
        # proximo reinicio.
        except OSError as exc:
            self._log("billetera no se pudo guardar: %s" % exc)

    # tiene_lista: True si alguna vez llego una lista firmada.
    def tiene_lista(self):
        return self.ts > 0

    # aplicar: reemplaza la lista por una nueva que ya paso la firma.
    #
    # Entradas: cuerpo (dict) con dev, ts_ms, manillas y cobrados.
    #   manillas: [[uid, nombre, saldo, activa], ...]
    #   cobrados: ids de pago que el backend ya cobro.
    # Salidas: None si se aplico, o el motivo por el que no.
    # Efectos: cambia la billetera y la guarda en la flash.
    # Ejemplo: aplicar({"dev": "ev01", "ts_ms": 1796161429000,
    #   "manillas": [["01:02:03:04", "Manilla azul", 9.97, 1]],
    #   "cobrados": ["a1b2c3d4"]}) -> None.
    def aplicar(self, cuerpo):
        # Firmada, pero para otro cargador.
        if cuerpo.get("dev") != cfg.DEVICE_ID:
            return "lista para otro nodo"
        ts = cuerpo.get("ts_ms")
        # Sin hora no se puede saber si es mas nueva que la que hay.
        if not isinstance(ts, int):
            return "lista sin hora"
        # Misma lista que ya se aplico: pasa en cada reconexion, porque el
        # broker la tiene retenida. No es un error.
        if ts == self.ts:
            return "sin cambios"
        # Mas vieja que la actual: alguien podria estar reenviando una lista
        # firmada de antes, con mas saldo. Se rechaza.
        if ts < self.ts:
            return "lista vieja"
        nuevas = {}
        try:
            for uid, nombre, saldo, activa in cuerpo.get("manillas") or []:
                nuevas[str(uid)] = [str(nombre), _redondo(saldo), 1 if activa else 0]
        # Una fila con otra forma: se descarta la lista entera, no a medias.
        except (TypeError, ValueError):
            return "lista mal formada"
        cobrados = cuerpo.get("cobrados") or []
        self.ts = ts
        self.manillas = nuevas
        # Los pendientes que el backend ya cobro se borran: su descuento ya
        # viene incluido en el saldo de la lista nueva.
        self.pendientes = [p for p in self.pendientes if p[0] not in cobrados]
        self.guardar()
        return None

    # disponible: saldo que la Pico considera disponible para una manilla.
    # Entradas: uid. Salidas: float, o None si la manilla no esta en la lista.
    # Ejemplo: saldo 10.0 y un pendiente de 0.03 -> 9.97.
    def disponible(self, uid):
        fila = self.manillas.get(uid)
        # Manilla que el backend no conoce.
        if fila is None:
            return None
        gastado = 0.0
        # Se suman solo los pendientes de esta manilla.
        for _pago, u, costo in self.pendientes:
            # Pendiente de otra manilla: no cuenta.
            if u == uid:
                gastado += costo
        return _redondo(fila[1] - gastado)

    # autorizar: decide si una manilla puede empezar a cargar.
    # Entradas: uid. Salidas: (ok, nombre, saldo, motivo).
    #   ok=True solo si hay lista, la manilla existe, esta activa y tiene saldo.
    # Ejemplo: autorizar("01:02:03:04") -> (True, "Manilla azul", 9.97, None).
    def autorizar(self, uid):
        # Nunca llego una lista: sin saldos no se puede cobrar, asi que no se
        # autoriza a nadie. El boton de sesion sigue funcionando.
        if not self.tiene_lista():
            return False, None, None, "sin lista de saldos"
        fila = self.manillas.get(uid)
        # UID que no esta en la lista.
        if fila is None:
            return False, None, None, "desconocido"
        nombre, _saldo, activa = fila
        saldo = self.disponible(uid)
        # Bloqueada desde el panel o la CLI.
        if not activa:
            return False, nombre, saldo, "bloqueada"
        # Sin saldo (o gastado en cobros todavia pendientes).
        if saldo <= 0:
            return False, nombre, saldo, "sin saldo"
        return True, nombre, saldo, None

    # cobrar: anota el cobro de una sesion terminada.
    # Entradas: uid y costo (USD). Salidas: (pago, saldo_restante).
    #   pago es un id al azar de 8 hex que viaja en el session_end.
    # Efectos: agrega un pendiente y guarda en la flash.
    # Ejemplo: cobrar("01:02:03:04", 0.009) -> ("a1b2c3d4", 9.961).
    def cobrar(self, uid, costo):
        pago = "%08x" % rand32()
        self.pendientes.append([pago, uid, _redondo(max(0.0, costo))])
        # La lista de pendientes no crece sin limite: si el backend nunca
        # confirma (por ejemplo, un session_end perdido), se olvida el mas
        # viejo. Ese cobro quedaria sin registrar en el backend.
        if len(self.pendientes) > cfg.BILLETERA_MAX_PENDIENTES:
            self.pendientes.pop(0)
        self.guardar()
        restante = self.disponible(uid)
        return pago, (max(0.0, restante) if restante is not None else None)
