# Logica pura de la microrred y del punto de carga (sin hardware).
#
# Este modulo decide, a partir de las lecturas, cuanta potencia puede entregar
# el cargador y en que estado esta la sesion. No importa `machine`, por eso se
# prueba en CPython con pytest y se ejecuta igual en la Pico W.
#
# Balance de potencia (kW):
#
#     disponible = limite_red + generacion_solar - demanda_edificio
#
#     modo eco    -> solo excedente solar (generacion - demanda)
#     modo normal -> red + solar, respetando el limite contratado
#     modo fast   -> como normal, sin limitar por respuesta a la demanda
#
# Estados del cargador:
#
#     AVAILABLE  sin vehiculo en la plaza
#     CONNECTED  vehiculo presente, sin sesion
#     CHARGING   sesion activa entregando potencia (rele cerrado)
#     PAUSED     sesion activa pero sin potencia suficiente (>= 6 A)
#     FAULT      parada de emergencia o sobretemperatura (requiere reset)
#
# ANALOGIA COTIDIANA
# ------------------
# microgrid.py es el "guardia de energia" de un edificio con techo solar: mira
# cuanto sol entra, cuanto consume el edificio y cuanto permite la red, y decide
# cuanta potencia abrirle al cargador del auto. Si el edificio ya consume mucho
# o no hay sol, cierra la canilla o la deja a medias; si algo se recalienta,
# corta todo y espera a que alguien rearme el interruptor.
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - kW (kilovatio): potencia = energia por segundo. Analogia: el caudal de una
#   canilla. Ejemplo real: el cargador llega a 7.4 kW (32 A x 230 V).
# - kWh (kilovatio-hora): energia acumulada durante una hora. Analogia: los
#   litros que salieron de la canilla. Ejemplo: 3.7 kW durante 1 h = 3.7 kWh.
# - Balance de potencia: suma de lo que entra y lo que sale. Formula de este
#   modulo: disponible = limite_red + solar - demanda.
# - Demanda: lo que consume el edificio (potenciometro -> 0..10 kW). Ejemplo:
#   3.42 kW con la perilla a un tercio.
# - Generacion solar (pv): lo que entregan los paneles (LDR -> 0..6 kW).
#   Ejemplo: 4.87 kW con el LDR a un 81 %.
# - Limite de red (grid limit): potencia contratada que el nodo intenta no
#   superar. Ejemplo: 9.0 kW. Si se pasa de verdad, el breaker puede saltar.
# - Excedente solar: solar - demanda. Es lo unico que usa el modo eco.
#   Ejemplo: 4.87 - 3.42 = 1.45 kW.
# - Respuesta a la demanda (DR, demand response): orden de la nube de bajar el
#   consumo con un tope en kW. Ejemplo: dr_limit_kw = 2.0. None = sin orden.
# - Derate (derrateo): reducir la potencia por proteccion termica. Ejemplo: con
#   41.2 C el cargador baja de 7.4 kW a 3.7 kW (la mitad).
# - FSM (maquina de estados finitos): modelo con estados y reglas de cambio.
#   Analogia: un semaforo. Aqui: AVAILABLE -> CONNECTED -> CHARGING -> PAUSED.
# - Estado: situacion actual del cargador, una de las 5 constantes de arriba.
# - Transicion: cambio de un estado a otro. Genera un evento "state".
# - Evento: aviso (tipo, datos) que consume el resto del firmware. Ejemplo:
#   ("state", {"from": "CONNECTED", "to": "CHARGING", "charge_kw": 7.4}).
# - Sesion: periodo entre request_start y request_stop. Tiene id, kWh y costo.
# - Snapshot: foto resumida del estado para telemetria y LCD. Es un dict.
# - Telemetria: mensaje periodico con potencias y estado (topico MQTT).
# - ADC: convertidor analogico-digital. La Pico entrega 0..65535 (16 bits) y
#   este modulo lo pasa a kW con adc_a_kw. Analogia: una balanza de voltajes.
# - clamp: "abrazadera" que recorta un numero al rango [minimo, maximo].
# - Redondeo (round): dejar 2 decimales para que la telemetria no muestre
#   ruido. Ejemplo: 3.6972 se publica como 3.7.
# - dict (diccionario): coleccion de pares clave -> valor. Analogia: una ficha
#   con casilleros rotulados. Ejemplo: {"mode": "normal"}.
# - JSON: texto con la misma forma que un dict; viaja por MQTT y se guarda en
#   flash. Ejemplo: {"mode": "eco", "grid_limit_kw": 7.5}.
# - None: "no hay valor". Ejemplo: temp_c = None si el DHT22 no responde.
# - CPython: el Python de la PC donde corren los tests (sin la placa).
# - config: modulo con los valores de fabrica (GRID_LIMIT_KW, ADC_MAX, etc.).
# - Umbral: valor frontera que dispara una accion. Ejemplo: 40.0 C derratea y
#   55.0 C dispara FAULT.
# - dt_s: segundos que duro el ciclo de control. Ejemplo: 1.0 s cuando
#   SAMPLE_MS = 1000. Con el se integra la energia: kWh = kW * dt / 3600.
#
# config es el unico import: trae los valores de fabrica (limites electricos,
# tarifa, fondo de escala del ADC). Se apoda `config` igual que el modulo.
import config as config

# ---------------------------------------------------------------------------
# Estados y modos (vocabulario cerrado de la FSM)
# ---------------------------------------------------------------------------
# AVAILABLE = "AVAILABLE": no hay vehiculo en la plaza (sensor de distancia
#   por encima de VEHICLE_DIST_CM). Es el estado de reposo y el unico desde el
#   que no se puede pedir start. Si se renombra, STATE_CODES deja de tener su
#   clave y snapshot() lanza KeyError.
# CONNECTED = "CONNECTED": el vehiculo esta en la plaza pero no hay sesion.
#   Se llego aca desde AVAILABLE al detectar el auto. Si se renombra, el LCD
#   muestra un texto que no reconoce y la nube recibe un estado desconocido.
# CHARGING = "CHARGING": sesion activa y presupuesto >= CHARGER_MIN_KW; el
#   rele esta cerrado y el auto recibe charge_kw. Es el unico estado con
#   potencia mayor que cero.
# PAUSED = "PAUSED": hay sesion pero el presupuesto no llega al minimo de
#   1.4 kW (6 A). El rele se abre y el auto queda esperando. Se vuelve solo a
#   CHARGING cuando el balance mejora.
# FAULT = "FAULT": parada de emergencia o sobretemperatura. Requiere
#   reset_fault(); sin ese reset no se acepta un start. Es el estado seguro.
AVAILABLE = "AVAILABLE"
CONNECTED = "CONNECTED"
CHARGING = "CHARGING"
PAUSED = "PAUSED"
FAULT = "FAULT"

# STATE_CODES: diccionario estado -> numero fijo 0..4. La nube y el CSV no
#   guardan texto sino un entero corto (ocupa menos y no depende del idioma).
#   AVAILABLE=0, CONNECTED=1, CHARGING=2, PAUSED=3, FAULT=4. El orden va de
#   "sin auto" a "falla" y NO debe cambiar: un cambio reinterpreta el
#   historial ya guardado. Solo se lee en snapshot().
#   Ejemplo: en el CSV una fila con state=2 significa CHARGING.
STATE_CODES = {AVAILABLE: 0, CONNECTED: 1, CHARGING: 2, PAUSED: 3, FAULT: 4}
# MODES: tupla con los tres modos validos del cargador. Se usa para validar
#   el comando set_mode y el archivo estado.json (from_dict): cualquier otro
#   texto se descarta y queda el modo por defecto. "eco" = solo excedente
#   solar; "normal" = red + solar con limite contratado; "fast" = como normal
#   pero ignorando dr_limit_kw. Si se agrega un modo aca, power_budget debe
#   tratarlo (todo lo que no es "eco" cae hoy en la rama de red).
MODES = ("eco", "normal", "fast")


def clamp(valor, minimo, maximo):
    # Recorta `valor` al intervalo [minimo, maximo], como una abrazadera.
    #
    # Entradas: valor (numero, cualquier unidad), minimo y maximo (misma
    #   unidad, con minimo <= maximo). Ejemplo: (12000, 0, 65535).
    # Salida: numero dentro del rango, mismo tipo que la entrada.
    # Efectos: ninguno (funcion pura, no toca hardware ni memoria global).
    # Errores: no lanza; si los limites vienen invertidos, devuelve uno de
    #   ellos sin avisar (el llamador es responsable del orden).
    # Quien la usa: adc_a_kw (para no pasar de 0 ni de ADC_MAX) y los tests.
    # Ejemplo: clamp(-3, 0, 10) -> 0; clamp(4.87, 0, 10) -> 4.87.
    # Si el valor ya esta por debajo del piso, se devuelve el piso exacto:
    # asi una lectura negativa del ADC (ruido) se convierte en 0 kW.
    if valor < minimo:
        return minimo
    # Si el valor se paso del techo, se devuelve el techo: una lectura mayor
    # que ADC_MAX (o un kW fuera de escala) se recorta al maximo fisico.
    if valor > maximo:
        return maximo
    # Dentro del intervalo no hay nada que corregir: se devuelve tal cual.
    return valor


def adc_a_kw(raw, maximo_kw):
    # Convierte una lectura ADC de 16 bits (0..65535) a kW.
    #
    # Entradas: raw (entero 0..65535, cuenta del ADC), maximo_kw (flotante,
    #   kW que representa el fondo de escala). Ejemplo: (53330, 6.0).
    # Salida: flotante en kW con 2 decimales, entre 0.0 y maximo_kw.
    # Efectos: ninguno; es la misma cuenta que usa sensors.SolarSensor.
    # Errores: si raw o maximo_kw son None, TypeError (el llamador los
    #   valida); los valores fuera de rango se recortan con clamp.
    # Formula: kW = raw / 65535 * maximo_kw. Es una regla de tres: 65535
    #   cuentas equivalen al 100 % de los paneles.
    # Quien la usa: sensors.py para el LDR (6.0 kW) y el potenciometro
    #   (10.0 kW); los tests la llaman con valores conocidos.
    # Ejemplo real: raw = 53330 -> 53330 / 65535 = 0.8138 -> 4.88 kW con
    #   maximo_kw = 6.0; redondeado a 2 decimales queda 4.88.
    return round(clamp(raw, 0, config.ADC_MAX) / config.ADC_MAX * maximo_kw, 2)


class Settings:
    # Parametros ajustables en caliente por comando (set_limit, set_mode).
    #
    # Es la "pizarra de ajustes" de la microrred: se crea una vez al arrancar
    # con los valores de config.py y luego commands.py puede cambiarla. Los
    # valores que el usuario modifica se guardan en /data/estado.json y se
    # restauran al arrancar con from_dict.
    #
    # Ejemplo: s = Settings(config); s.mode -> "normal"; s.grid_limit_kw -> 9.0.

    def __init__(self, cfg):
        # Copia a atributos propios los valores de fabrica de config.py.
        #
        # Entradas: cfg (modulo config o cualquier objeto con esos nombres).
        # Salidas: ninguna (constructor); deja el objeto listo para usar.
        # Efectos: solo memoria RAM; no escribe flash ni toca pines.
        # Errores: AttributeError si a cfg le falta alguno de los nombres.
        # Quien la usa: ChargePoint.__init__ (recibe un Settings ya hecho) y
        #   from_dict, que construye uno nuevo y luego lo corrige.
        # Ejemplo: Settings(config).mode -> "normal".
        self.mode = cfg.DEFAULT_MODE
        # Potencia contratada con la red (kW). Es el techo del modo normal:
        # 9.0 kW. power_budget lo suma a la solar antes de restar la demanda.
        self.grid_limit_kw = cfg.GRID_LIMIT_KW
        # Maxima potencia del cargador (kW): 7.4 kW = 32 A x 230 V. Es el tope
        # fisico que power_budget aplica con min(); no se puede superar.
        self.charger_max_kw = cfg.CHARGER_MAX_KW
        # Minima potencia que el auto acepta (kW): 1.4 kW = 6 A. Por debajo de
        # esto el estandar IEC 61851 no garantiza carga y el estado va a PAUSED.
        self.charger_min_kw = cfg.CHARGER_MIN_KW
        # Temperatura (C) desde la que se reduce la potencia a la mitad: 40.0.
        # Protege el cableado y el conector en dias de calor.
        self.temp_derate_c = cfg.TEMP_DERATE_C
        # Temperatura (C) que dispara FAULT y corta la carga: 55.0. Debe ser
        # mayor que temp_derate_c para que el derrateo alcance a actuar antes.
        self.temp_fault_c = cfg.TEMP_FAULT_C
        # Distancia (cm) por debajo de la cual se considera que hay vehiculo:
        # 60.0 cm. La usa sensors.py para decidir el valor de `vehicle`.
        self.vehicle_dist_cm = cfg.VEHICLE_DIST_CM
        # Precio de la energia (USD por kWh): 0.18. Solo se usa para el costo
        # de la sesion en session_summary; no afecta la potencia entregada.
        self.tariff = cfg.TARIFF_PER_KWH
        # Tope de respuesta a la demanda (kW). None = la nube no pidio bajar
        # nada; un numero 0.0..50.0 recorta power_budget salvo en modo fast.
        self.dr_limit_kw = None      # respuesta a la demanda (None = sin limite)

    def as_dict(self):
        # Vista completa de ajustes para publicar por MQTT (comando settings).
        #
        # Entradas: ninguna.
        # Salida: dict con 6 claves (mode, grid_limit_kw, charger_max_kw,
        #   dr_limit_kw, temp_derate_c, temp_fault_c).
        # Efectos: ninguno; crea un dict nuevo en RAM.
        # Errores: no lanza.
        # Quien la usa: commands.py para responder al comando `settings` y
        #   app.py para mostrar los ajustes en la nube.
        # Ejemplo: {"mode": "normal", "grid_limit_kw": 9.0, ...}.
        return {
            "mode": self.mode,
            "grid_limit_kw": self.grid_limit_kw,
            "charger_max_kw": self.charger_max_kw,
            "dr_limit_kw": self.dr_limit_kw,
            "temp_derate_c": self.temp_derate_c,
            "temp_fault_c": self.temp_fault_c,
        }

    def persist_dict(self):
        # Subconjunto que se guarda en flash: solo lo que el usuario cambia.
        #
        # Entradas: ninguna.
        # Salida: dict con mode, grid_limit_kw y dr_limit_kw (las tres claves
        #   que acepta from_dict al arrancar).
        # Efectos: ninguno; storage.save_state es quien escribe el archivo.
        # Errores: no lanza.
        # Quien la usa: app.py, al guardar el estado atomico en estado.json.
        # Ejemplo: {"mode": "eco", "grid_limit_kw": 7.5, "dr_limit_kw": None}.
        # Solo lo que el usuario puede cambiar por comando.
        return {"mode": self.mode,
                "grid_limit_kw": self.grid_limit_kw,
                "dr_limit_kw": self.dr_limit_kw}

    @classmethod
    def from_dict(cls, cfg, datos):
        # Restaura ajustes validando que no rompan la microrred.
        #
        # Entradas: cfg (modulo config), datos (dict leido de estado.json, o
        #   cualquier cosa si el archivo estaba corrupto).
        # Salida: instancia Settings; nunca None.
        # Efectos: ninguno; el objeto creado no se guarda solo.
        # Errores: no lanza nunca. Un dato invalido se ignora en silencio y
        #   queda el valor de fabrica: es preferible arrancar seguro que
        #   negarse a arrancar por un JSON raro.
        # Quien la usa: app.py al cargar /data/estado.json en el arranque.
        # Ejemplo: from_dict(config, {"mode": "ECO", "grid_limit_kw": 120})
        #   -> mode "eco" (se pasa a minusculas) y grid_limit_kw 9.0 (120 se
        #   descarta por estar fuera de 1..50).
        # Primero se crea el objeto con los valores de fabrica; si `datos` no
        # es un dict, se devuelve tal cual y el nodo arranca con los defaults.
        s = cls(cfg)
        # Un estado.json truncado puede devolver una lista o un texto: en ese
        # caso no hay nada que restaurar y se conservan los valores de fabrica.
        if not isinstance(datos, dict):
            return s
        # El modo se normaliza a minusculas para aceptar "ECO" o "Normal"; el
        # valor por defecto "" no esta en MODES y no cambia nada.
        modo = str(datos.get("mode", "")).lower()
        # Solo se acepta un modo de la lista blanca; cualquier otro texto se
        # ignora. Asi un comando mal escrito no deja el cargador en un modo
        # que power_budget no entiende.
        if modo in MODES:
            s.mode = modo
        # La conversion a float puede fallar si el JSON traia null o texto:
        # se intenta y, si falla, se conserva el limite de fabrica.
        try:
            kw = float(datos.get("grid_limit_kw"))
            # El rango electrico seguro va de 1.0 a 50.0 kW: por debajo de 1 kW
            # el cargador no arrancaria y por encima de 50 kW el breaker real
            # saltaria. Un valor fuera de rango se descarta.
            if 1.0 <= kw <= 50.0:
                s.grid_limit_kw = kw
        # ValueError = el texto no era un numero; TypeError = era None o una
        # lista. En ambos casos se ignora y queda el valor por defecto.
        except (TypeError, ValueError):
            pass
        # dr_limit_kw es especial: None significa "sin orden de la nube", asi
        # que se distingue el None explicito del resto de los valores.
        dr = datos.get("dr_limit_kw")
        # Si el archivo dice null, se restaura "sin limite" (no el 0.0, que
        # cortaria toda la carga).
        if dr is None:
            s.dr_limit_kw = None
        # Si hay un numero, se valida contra el rango fisico 0.0..50.0 kW.
        else:
            # Puede ser un numero, pero tambien texto o una lista: se intenta
            # la conversion dentro de try para no romper el arranque.
            try:
                dr = float(dr)
                # Solo se acepta un tope entre 0 y 50 kW; fuera de ahi se
                # descarta y queda None (sin limite), que es el estado seguro
                # para no bloquear una sesion por un dato corrupto.
                if 0.0 <= dr <= 50.0:
                    s.dr_limit_kw = dr
            # Texto no numerico o estructura rara: se ignora el valor.
            except (TypeError, ValueError):
                pass
        return s


def power_budget(pv_kw, load_kw, temp_c, s):
    # Potencia que puede tomar el cargador ahora mismo y el motivo.
    #
    #     Devuelve (kw, motivo). `motivo` explica el factor que mas limito, para
    #     mostrarlo en el LCD y en la nube.
    #
    # Entradas:
    #   pv_kw (float, kW, 0.0..6.0): solar instantanea (LDR via adc_a_kw).
    #   load_kw (float, kW, 0.0..10.0): demanda del edificio (potenciometro).
    #   temp_c (float o None, C, -40..125): temperatura del DHT22; None si el
    #     sensor no respondio (en ese caso no se derratea).
    #   s (Settings): limites y modo vigentes.
    # Salida: (kw, motivo) con kw redondeado a 2 decimales y >= 0.0; motivo es
    #   uno de "solar", "grid", "max", "dr", "temp".
    # Efectos: ninguno; no modifica `s` ni toca hardware (funcion pura).
    # Errores: TypeError si pv_kw o load_kw son None; no valida rangos.
    # Quien la usa: ChargePoint.step (cada ciclo) y control.py para el LCD.
    # Ejemplo: power_budget(4.87, 3.42, 41.2, s) con modo normal -> (3.7, "temp").
    # En modo eco el cargador solo puede usar el excedente solar: si el
    # edificio consume mas de lo que generan los paneles, el resultado sera
    # negativo y mas abajo se recorta a 0 (el auto no carga).
    if s.mode == "eco":
        disponible = pv_kw - load_kw
        motivo = "solar"
    # En normal y fast se suma la red al sol: el cargador puede tomar hasta el
    # limite contratado mas la generacion, menos lo que ya consume el edificio.
    else:
        disponible = s.grid_limit_kw + pv_kw - load_kw
        motivo = "grid"
    # El tope fisico del cargador manda sobre cualquier balance: aunque haya
    # 20 kW disponibles, solo se entregan 7.4 kW. Si el limite es el cargador
    # (no la red ni el sol), el motivo pasa a "max".
    kw = min(disponible, s.charger_max_kw)
    # Igualdad exacta porque ambos lados son el mismo float de config: si el
    # minimo fue el cargador, se informa "max" en lugar de "grid" o "solar".
    if kw == s.charger_max_kw:
        motivo = "max"
    # La orden de respuesta a la demanda solo aplica si existe (no None) y el
    # modo no es "fast" (fast existe justamente para ignorarla). Si el tope de
    # la nube es menor que el presupuesto, se recorta y se informa "dr".
    if s.dr_limit_kw is not None and s.mode != "fast" and kw > s.dr_limit_kw:
        kw = s.dr_limit_kw
        motivo = "dr"
    # Proteccion termica: a partir de TEMP_DERATE_C (40.0 C) se baja a la mitad
    # de la potencia maxima, pero solo si se estaba por encima de esa mitad
    # (no tiene sentido "reducir" de 1.0 a 3.7 kW). temp_c None = sin lectura.
    if temp_c is not None and temp_c >= s.temp_derate_c and kw > s.charger_max_kw / 2:
        kw = s.charger_max_kw / 2
        motivo = "temp"
    # Un balance negativo (edificio consumiendo mas que red + sol) no puede
    # convertirse en "cargar al reves": se recorta a 0.0. El round deja 2
    # decimales para que la telemetria y el LCD no muestren colas binarias.
    kw = round(max(0.0, kw), 2)
    return kw, motivo


class ChargePoint:
    # Maquina de estados del punto de carga.
    #
    #     `step()` recibe las lecturas y devuelve la lista de eventos generados
    #     (cambios de estado, inicio/fin de sesion, fallas). Los actuadores y la
    #     nube reaccionan a esos eventos; esta clase no conoce el hardware.
    #
    # La FSM completa es:
    #
    #     AVAILABLE --(auto detectado)--> CONNECTED --(start)--> CHARGING
    #     CHARGING <--(presupuesto >= 1.4 kW)--> PAUSED
    #     cualquiera --(estop o 55 C)--> FAULT --(reset_fault)--> AVAILABLE
    #
    # Se instancia una sola vez en control.py y se reutiliza en cada ciclo.

    def __init__(self, settings):
        # Crea el punto de carga en reposo (AVAILABLE), sin sesion y sin falla.
        #
        # Entradas: settings (Settings) con los limites vigentes.
        # Salidas: ninguna; deja todos los contadores en cero.
        # Efectos: solo RAM; no cierra rele ni mueve el servo (eso lo hace
        #   control.py al leer los eventos y llamar a los actuadores).
        # Errores: no lanza.
        # Quien la usa: control.py al arrancar y los tests de la FSM.
        # Ejemplo: cp = ChargePoint(Settings(config)); cp.state -> "AVAILABLE".
        self.s = settings
        # Estado inicial: no hay auto en la plaza. `step` solo emite evento de
        # cambio cuando el estado nuevo es distinto de este.
        self.state = AVAILABLE
        # Bandera de sesion: True entre request_start y request_stop. Es
        # distinta del estado: en PAUSED y CHARGING la sesion sigue activa.
        self.session_active = False
        # Numero de sesion incremental (1, 2, 3...). Va en el resumen y en la
        # telemetria para que la nube agrupe las muestras de una misma carga.
        self.session_id = 0
        # Energia de la sesion actual en kWh, con todos los decimales. Se
        # redondea recien al mostrarla (session_summary / snapshot).
        self.session_kwh = 0.0
        # Duracion de la sesion en segundos enteros (se suma int(dt_s)).
        self.session_s = 0
        # Energia acumulada desde el arranque del nodo, en kWh. Se pierde al
        # reiniciar (la persistencia de contadores vive en storage.py).
        self.total_kwh = 0.0
        # Potencia que se esta entregando en este instante (kW), 0.0 si el
        # rele esta abierto. Es la que manda al servo/rele y a la telemetria.
        self.charge_kw = 0.0
        # Texto del factor que limito la potencia ("solar", "grid", "max",
        # "dr", "temp"); vacio cuando no se esta cargando.
        self.limit_reason = ""
        # Motivo de la falla ("sobretemperatura", "estop"...). Vacio = sano.
        # Mientras tenga texto, request_start se rechaza.
        self.fault_reason = ""
        # Potencia vista desde el medidor de red (kW): positiva = importa,
        # negativa = exporta. Se recalcula en cada step.
        self.grid_kw = 0.0           # importacion (+) / exportacion (-)
        # Bandera de sobrecarga de red, para detectar el flanco de subida y el
        # de bajada y emitir un solo evento en cada uno (no uno por ciclo).
        self.overload = False
        # Ultima lectura completa, reservada para diagnostico; arranca en None.
        self._last = None

    # -- ordenes externas (botones, comandos) -------------------------------
    # request_start: inicia una sesion de carga si las condiciones lo permiten.
    #
    # Entradas: ninguna (usa el estado interno).
    # Salida: tupla (ok, msg): (True, "sesion 1 iniciada") o
    #   (False, "no hay vehiculo en la plaza").
    # Efectos: pone session_active=True, incrementa session_id y resetea los
    #   contadores de kWh y segundos; NO cierra el rele (lo hace step).
    # Errores: no lanza; los rechazos se informan en `msg`.
    # Quien la usa: inputs.py (boton verde) y commands.py (comando start).
    # Ejemplo: (True, "sesion 1 iniciada").
    def request_start(self):
        # Una falla activa bloquea todo arranque: primero hay que rearmar con
        # reset_fault. Se devuelve el motivo para que el LCD lo muestre.
        if self.fault_reason:
            return False, "en falla: %s" % self.fault_reason
        # Sin vehiculo no hay a quien cargar. AVAILABLE es el unico estado sin
        # auto; en CONNECTED ya se puede iniciar.
        if self.state == AVAILABLE:
            return False, "no hay vehiculo en la plaza"
        # Evita dos sesiones solapadas (doble toque del boton, comando MQTT
        # repetido): si ya hay una activa, se rechaza.
        if self.session_active:
            return False, "la sesion ya esta activa"
        # Recien aca se confirma: se marca la sesion, se numera y se ponen los
        # contadores de energia y tiempo en cero.
        self.session_active = True
        self.session_id += 1
        self.session_kwh = 0.0
        self.session_s = 0
        return True, "sesion %d iniciada" % self.session_id

    # request_stop: cierra la sesion activa y devuelve el resumen con costo.
    #
    # Entradas: motivo (texto que se agrega al resumen: "usuario", "boton",
    #   "vehiculo retirado", "sobretemperatura"...).
    # Salida: (True, resumen_dict) o (False, "no hay sesion activa").
    # Efectos: session_active=False (el proximo step abrira el rele); no
    #   reinicia session_kwh, asi el resumen sigue disponible.
    # Errores: no lanza.
    # Quien la usa: toggle_session, trip, step (auto retirado) y commands.py.
    # Ejemplo: (True, {"session": 1, "kwh": 0.123, "duration_s": 120,
    #   "cost": 0.022, "motivo": "boton"}).
    def request_stop(self, motivo="usuario"):
        # Sin sesion no hay nada que cerrar: se informa y no se toca nada, para
        # que un boton repetido no invente un resumen vacio.
        if not self.session_active:
            return False, "no hay sesion activa"
        # Primero se marca el fin (asi step deja de acumular energia) y luego
        # se arma el resumen con los valores ya congelados.
        self.session_active = False
        resumen = self.session_summary()
        resumen["motivo"] = motivo
        return True, resumen

    # toggle_session: alterna inicio/fin con una sola llamada (boton verde).
    #
    # Entradas: ninguna.
    # Salida: lo mismo que request_start o request_stop.
    # Efectos: los de la operacion elegida (abre o cierra la sesion).
    # Errores: no lanza.
    # Quien la usa: inputs.py para el pulsador de sesion.
    # Ejemplo: si habia sesion -> (True, {...con "motivo": "boton"}).
    def toggle_session(self):
        # Si ya hay sesion, el boton la termina; si no, la inicia. La rama de
        # stop usa el motivo "boton" para distinguirlo de un comando MQTT.
        if self.session_active:
            return self.request_stop("boton")
        return self.request_start()

    # trip: dispara una parada de emergencia y deja el cargador en FAULT.
    #
    # Entradas: motivo (texto): "estop" desde el pulsador rojo,
    #   "sobretemperatura" desde step.
    # Salida: el resumen de la sesion cerrada, o None si no habia sesion.
    # Efectos: cierra la sesion si estaba activa, guarda fault_reason y pone
    #   charge_kw=0. El rele lo abre control.py al ver el evento.
    # Errores: no lanza. Llamarla dos veces solo actualiza el motivo.
    # Quien la usa: inputs.py (ISR del estop), commands.py (comando stop) y
    #   step (cuando la temperatura llega a TEMP_FAULT_C).
    # Ejemplo: cp.trip("estop") -> {"session": 1, ..., "motivo": "estop"}.
    def trip(self, motivo):
        # Lleva el cargador a FAULT (parada de emergencia, sobretemperatura).
        resumen = None
        # Si habia una sesion en curso, se cierra con el mismo motivo para que
        # la nube sepa por que termino y cuanto se llevaba cargado.
        if self.session_active:
            _ok, resumen = self.request_stop(motivo)
        # La falla se registra aunque no hubiera sesion: mientras exista, no se
        # acepta un nuevo start hasta llamar a reset_fault.
        self.fault_reason = motivo
        # Corte inmediato de potencia: el rele se abre al aplicar el evento.
        self.charge_kw = 0.0
        return resumen

    # reset_fault: rearma la falla si la temperatura ya bajo del umbral.
    #
    # Entradas: temp_c (float o None): temperatura actual; None = no se
    #   verifica (se rearma a ciegas, por ejemplo desde un comando remoto).
    # Salida: (True, "falla restablecida") o (False, texto del motivo).
    # Efectos: borra fault_reason; el proximo step recalcula el estado.
    # Errores: no lanza; un rechazo se informa en el texto.
    # Quien la usa: commands.py (comando reset) e inputs.py (boton mantenido).
    # Ejemplo: con temp_c=48.0 y fault por 55 C -> (True, ...); con 57.0 ->
    #   (False, "temperatura aun alta (57.0 C)").
    def reset_fault(self, temp_c=None):
        # Si no hay falla registrada no hay nada que rearmar: se avisa para que
        # el operador no crea que el reset hizo algo.
        if not self.fault_reason:
            return False, "no hay falla"
        # Seguridad termica: no se permite rearmar mientras el sensor siga en
        # o por encima de TEMP_FAULT_C (55.0 C), o el rele volveria a cerrarse
        # sobre un conector caliente.
        if temp_c is not None and temp_c >= self.s.temp_fault_c:
            return False, "temperatura aun alta (%.1f C)" % temp_c
        # Condiciones OK: se limpia el motivo y el proximo step elegira el
        # estado que corresponda (AVAILABLE, CONNECTED, ...).
        self.fault_reason = ""
        return True, "falla restablecida"

    # session_summary: resumen de la sesion para la nube y el recibo local.
    #
    # Entradas: ninguna.
    # Salida: dict con session (id), kwh (3 decimales), duration_s y cost
    #   (USD, 3 decimales).
    # Efectos: ninguno; no cierra la sesion (eso lo hace request_stop).
    # Errores: no lanza.
    # Quien la usa: request_stop y trip (para el evento session_end).
    # Ejemplo: {"session": 1, "kwh": 0.123, "duration_s": 120, "cost": 0.022}.
    def session_summary(self):
        # El costo se calcula en el momento: kWh de la sesion por la tarifa
        # vigente (0.18 USD/kWh). Si la tarifa cambia a mitad de sesion, el
        # costo usa la ultima, igual que el resto del firmware.
        return {
            "session": self.session_id,
            "kwh": round(self.session_kwh, 3),
            "duration_s": self.session_s,
            "cost": round(self.session_kwh * self.s.tariff, 3),
        }

    # -- ciclo de control ---------------------------------------------------
    # step: ejecuta un ciclo completo de la FSM con las lecturas actuales.
    #
    # Entradas: pv_kw (kW sol), load_kw (kW edificio), temp_c (C o None),
    #   vehicle (bool: hay auto en la plaza), dt_s (segundos del ciclo, 1.0).
    # Salida: lista de eventos (tipo, datos), vacia si no paso nada. Tipos:
    #   "fault", "session_end", "grid_overload", "grid_normal", "state".
    # Efectos: actualiza state, charge_kw, limit_reason, session_s,
    #   session_kwh, total_kwh, grid_kw y overload. No toca hardware.
    # Errores: no lanza con lecturas numericas; propaga TypeError si pv_kw o
    #   load_kw son None (control.py los normaliza antes de llamar).
    # Quien la usa: control.py una vez por segundo (o por muestra del Timer)
    #   y los tests de la FSM, que pasan dt_s fijo.
    # Ejemplo: step(4.87, 3.42, 41.2, True, 1.0) con sesion activa devuelve
    #   [("state", {... "to": "CHARGING", "charge_kw": 3.7})] la primera vez.
    def step(self, pv_kw, load_kw, temp_c, vehicle, dt_s=1.0):
        # Un ciclo de control. Devuelve lista de (tipo, datos) de eventos.
        eventos = []
        # Alias corto de los ajustes: se usa muchas veces en este metodo y
        # evita repetir self.s en cada linea.
        s = self.s

        # Primero la seguridad: si la temperatura alcanza TEMP_FAULT_C (55 C) y
        # todavia no hay falla, se dispara el trip antes de calcular potencia.
        # `not self.fault_reason` evita re-disparar la falla en cada ciclo.
        if temp_c is not None and temp_c >= s.temp_fault_c and not self.fault_reason:
            resumen = self.trip("sobretemperatura")
            eventos.append(("fault", {"reason": "sobretemperatura", "temp_c": temp_c}))
            # Si habia una sesion en curso, trip ya la cerro y devolvio su
            # resumen: se emite session_end para que la nube cierre la carga.
            if resumen:
                eventos.append(("session_end", resumen))

        # Si el vehiculo se retiro con la sesion activa, se cierra sola: no se
        # puede cargar un auto que ya no esta. El motivo queda registrado.
        if self.session_active and not vehicle:
            _ok, resumen = self.request_stop("vehiculo retirado")
            eventos.append(("session_end", resumen))

        # Se calcula el presupuesto del ciclo con las lecturas actuales y el
        # modo vigente; `motivo` explica que factor limito la potencia.
        budget, motivo = power_budget(pv_kw, load_kw, temp_c, s)

        # Una falla manda sobre todo: aunque haya presupuesto y vehiculo, el
        # cargador queda en FAULT y sin potencia hasta que se rearme.
        if self.fault_reason:
            nuevo = FAULT
            self.charge_kw = 0.0
        # Sin vehiculo no hay nada que hacer: se vuelve a AVAILABLE (o se queda
        # ahi). Es el unico estado que no admite start.
        elif not vehicle:
            nuevo = AVAILABLE
            self.charge_kw = 0.0
        # Hay vehiculo pero nadie apreto start (o la sesion ya termino): queda
        # CONNECTED, el auto enchufado esperando la orden.
        elif not self.session_active:
            nuevo = CONNECTED
            self.charge_kw = 0.0
        # Con sesion activa y presupuesto suficiente (>= 1.4 kW = 6 A) se carga
        # a la potencia calculada: el rele se cerrara al aplicar el evento.
        elif budget >= s.charger_min_kw:
            nuevo = CHARGING
            self.charge_kw = budget
        # Con sesion pero por debajo del minimo IEC 61851 no se puede entregar
        # nada: PAUSED y 0 kW, a la espera de que el balance mejore.
        else:
            nuevo = PAUSED
            self.charge_kw = 0.0

        # El motivo solo tiene sentido si realmente se esta cargando; en
        # PAUSED, CONNECTED o FAULT se limpia para no mostrar "solar" sin carga.
        self.limit_reason = motivo if nuevo == CHARGING else ""

        # La energia solo se acumula con la sesion activa, incluso si el estado
        # es PAUSED (ahi charge_kw vale 0 y el incremento es 0). dt_s se
        # trunca a segundos enteros para duration_s.
        if self.session_active:
            self.session_s += int(dt_s)
            # Integracion: kWh = kW x horas = kW x (segundos / 3600). Con
            # 3.7 kW y 1 s son 0.001028 kWh por ciclo. Se suma a la sesion y
            # al total historico del nodo.
            kwh = self.charge_kw * dt_s / 3600.0
            self.session_kwh += kwh
            self.total_kwh += kwh

        # Potencia vista desde el medidor de red: lo que consume el edificio
        # mas lo que toma el cargador, menos lo que aporta el sol. Positivo =
        # importa de la red; negativo = exporta excedente.
        self.grid_kw = round(load_kw + self.charge_kw - pv_kw, 2)
        # Sobrecarga = la red supera el limite contratado. Se compara contra
        # grid_limit_kw, no contra el presupuesto.
        sobrecarga = self.grid_kw > s.grid_limit_kw
        # Flanco de subida: antes no habia sobrecarga y ahora si. Se emite una
        # sola vez, no en cada ciclo, para no inundar la nube de eventos.
        if sobrecarga and not self.overload:
            eventos.append(("grid_overload", {"grid_kw": self.grid_kw,
                                              "limit_kw": s.grid_limit_kw}))
        # Flanco de bajada: habia sobrecarga y ya no. Avisa que la red volvio
        # a la normalidad (por ejemplo, porque el cargador se derrateo).
        elif self.overload and not sobrecarga:
            eventos.append(("grid_normal", {"grid_kw": self.grid_kw}))
        # Se recuerda el valor de este ciclo para detectar el proximo flanco.
        self.overload = sobrecarga

        # Si el estado calculado difiere del anterior, se emite un evento de
        # transicion; los actuadores (LED, buzzer, rele, LCD) reaccionan a el.
        if nuevo != self.state:
            eventos.append(("state", {"from": self.state, "to": nuevo,
                                      "charge_kw": self.charge_kw}))
            self.state = nuevo
        return eventos

    # snapshot: foto del estado completo para telemetria, LCD y flash.
    #
    # Entradas: ninguna.
    # Salida: dict con 12 claves (state, state_code, charge_kw, grid_kw,
    #   limit_reason, fault, session, session_kwh, session_s, total_kwh, mode,
    #   overload). Todos los valores son numeros o textos cortos.
    # Efectos: ninguno; crea un dict nuevo (no expone el objeto interno).
    # Errores: KeyError si self.state no esta en STATE_CODES (solo posible si
    #   alguien asigna un estado inventado a mano).
    # Quien la usa: control.py para el LCD, app.py para la telemetria y
    #   storage.py para la fila del CSV.
    # Ejemplo: {"state": "CHARGING", "state_code": 2, "charge_kw": 3.7,
    #   "grid_kw": 2.25, "limit_reason": "temp", "fault": "", "session": 1, ...}.
    def snapshot(self):
        # Estado resumido para telemetria y pantalla.
        return {
            "state": self.state,
            "state_code": STATE_CODES[self.state],
            "charge_kw": self.charge_kw,
            "grid_kw": self.grid_kw,
            "limit_reason": self.limit_reason,
            "fault": self.fault_reason,
            # La sesion se publica como 0 cuando no esta activa, para que la
            # nube distinga "sin sesion" de "sesion 1" sin mirar el estado.
            "session": self.session_id if self.session_active else 0,
            "session_kwh": round(self.session_kwh, 3),
            "session_s": self.session_s,
            "total_kwh": round(self.total_kwh, 3),
            "mode": self.s.mode,
            "overload": self.overload,
        }
