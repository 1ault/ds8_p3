# Controlador del nodo: programacion orientada a eventos.
#
# Fuentes de eventos y como se atienden:
#
#   +------------------------+-------------------------------+------------------+
#   | Fuente                 | Mecanismo                     | Consumidor       |
#   +------------------------+-------------------------------+------------------+
#   | Pulsador E-STOP        | IRQ de hardware (flanco bajo) | _task_irq        |
#   | Pulsador de sesion     | IRQ de hardware (flanco bajo) | _task_irq        |
#   | Muestreo de sensores   | machine.Timer periodico 1 Hz  | _task_control    |
#   | Comandos MQTT          | callback del cliente MQTT     | _handle_command  |
#   | Perdida de WiFi/MQTT   | asyncio.Event del cliente     | _task_network    |
#   +------------------------+-------------------------------+------------------+
#
# Las rutinas de interrupcion (ISR) solo anotan el evento y despiertan una
# `asyncio.ThreadSafeFlag`: todo el trabajo real ocurre fuera de la ISR, en
# tareas cooperativas de asyncio. Asi el sistema reacciona en milisegundos sin
# bloquear el ciclo de control ni la red.

import asyncio
import json
import time

import machine
from machine import I2C, Pin, Timer

import config as cfg
import microgrid
from actuators import Buzzer, ConnectorLock, Contactor, Display, StatusLed
from clock import Clock
from mqtt_client import MqttClient, conectar_con_reintentos
from net import Wifi
from sensors import ClimateSensor, LoadSensor, SolarSensor, VehicleSensor
from storage import LocalStore


def log(msg):
    print("[ev] " + msg)


class App:
    # Ensambla sensores, actuadores, logica, almacenamiento y red.

    def __init__(self):
        log("arranque firmware %s (%s)" % (cfg.FIRMWARE_VERSION, cfg.DEVICE_ID))
        # -- almacenamiento y estado persistente --
        self.store = LocalStore(cfg.DATA_DIR, cfg.LOG_MAX_BYTES, cfg.QUEUE_MAX_LINES)
        self.persist = self.store.load_state()
        self.persist["boots"] = self.persist.get("boots", 0) + 1
        self.clock = Clock()

        # -- logica de la microrred --
        self.settings = microgrid.Settings(cfg)
        self.cp = microgrid.ChargePoint(self.settings)
        self.cp.total_kwh = self.persist.get("total_kwh", 0.0)
        self.cp.session_id = self.persist.get("session_id", 0)

        # -- sensores --
        self.solar = SolarSensor(cfg.PIN_LDR, cfg.PV_MAX_KW)
        self.load = LoadSensor(cfg.PIN_POT, cfg.LOAD_MAX_KW)
        self.climate = ClimateSensor(cfg.PIN_DHT, cfg.DHT_MIN_S)
        self.vehicle = VehicleSensor(cfg.PIN_TRIG, cfg.PIN_ECHO, cfg.VEHICLE_DIST_CM)

        # -- actuadores --
        self.relay = Contactor(cfg.PIN_RELAY)
        self.lock = ConnectorLock(cfg.PIN_SERVO)
        self.led = StatusLed(cfg.PIN_RGB_R, cfg.PIN_RGB_G, cfg.PIN_RGB_B)
        self.buzzer = Buzzer(cfg.PIN_BUZZER)
        i2c = I2C(0, sda=Pin(cfg.PIN_I2C_SDA), scl=Pin(cfg.PIN_I2C_SCL),
                  freq=cfg.I2C_FREQ_HZ)
        self.display = Display(i2c, cfg.LCD_ADDR)
        log("LCD %s" % ("listo en 0x%02X" % cfg.LCD_ADDR if self.display.ok() else "no encontrado"))
        self.led.show("BOOT")
        self.display.text("EV SmartCharge", "fw " + cfg.FIRMWARE_VERSION)

        # -- red --
        self.wifi = Wifi(cfg.WIFI_SSID, cfg.WIFI_PASSWORD, cfg.WIFI_TIMEOUT_S, log)
        self.mqtt = MqttClient(cfg.MQTT_HOST, cfg.MQTT_PORT,
                               client_id="ds8-%s-%08x" % (cfg.DEVICE_ID, _rand32()),
                               keepalive=cfg.MQTT_KEEPALIVE_S,
                               timeout_ack_s=cfg.MQTT_ACK_TIMEOUT_S,
                               usuario=cfg.MQTT_USER, clave=cfg.MQTT_PASSWORD, log=log)
        self.mqtt.on_message = self._on_mqtt_message

        # -- eventos de hardware --
        self._irq_flag = asyncio.ThreadSafeFlag()
        self._tick_flag = asyncio.ThreadSafeFlag()
        self._pending_irq = []          # se llena dentro de la ISR
        self._last_irq_ms = {}
        self.btn_estop = Pin(cfg.PIN_BTN_ESTOP, Pin.IN, Pin.PULL_UP)
        self.btn_session = Pin(cfg.PIN_BTN_SESSION, Pin.IN, Pin.PULL_UP)
        self.btn_estop.irq(trigger=Pin.IRQ_FALLING, handler=self._isr_estop)
        self.btn_session.irq(trigger=Pin.IRQ_FALLING, handler=self._isr_session)
        self.timer = Timer()

        # -- ultimas lecturas --
        self.reading = {}
        self._tick = 0
        self.irq_count = 0

    # ------------------------------------------------------------------ ISR
    def _isr(self, nombre):
        # Codigo de interrupcion: minimo, sin asignar memoria grande.
        ahora = time.ticks_ms()
        previo = self._last_irq_ms.get(nombre, 0)
        if time.ticks_diff(ahora, previo) < cfg.DEBOUNCE_MS:
            return                       # rebote mecanico: se ignora
        self._last_irq_ms[nombre] = ahora
        self._pending_irq.append(nombre)
        self._irq_flag.set()

    def _isr_estop(self, _pin):
        self._isr("estop")

    def _isr_session(self, _pin):
        self._isr("session")

    def _on_timer(self, _t):
        self._tick_flag.set()            # despierta al ciclo de control

    # ---------------------------------------------------------- publicacion
    def _stamp(self, payload):
        self.persist["seq"] = self.persist.get("seq", 0) + 1
        ts, iso = self.clock.now()
        payload["v"] = 1
        payload["device"] = cfg.DEVICE_ID
        payload["seq"] = self.persist["seq"]
        payload["ts_ms"] = ts
        payload["iso"] = iso
        payload["synced"] = self.clock.synced
        return payload

    def publish(self, topic, payload, qos=0, retain=False, queue=True):
        # Publica si hay broker; si no, guarda en la cola local.
        datos = json.dumps(payload)
        if self.mqtt.conectado:
            asyncio.create_task(self._safe_publish(topic, datos, qos, retain, queue))
        elif queue:
            self.store.enqueue(topic, datos)

    async def _safe_publish(self, topic, datos, qos, retain, queue):
        try:
            ok = await self.mqtt.publicar(topic, datos, qos, retain)
            if not ok and queue:
                self.store.enqueue(topic, datos)
        except Exception as exc:  # noqa: BLE001
            log("publicacion fallida (%s); a la cola" % exc)
            if queue:
                self.store.enqueue(topic, datos)

    def emit_event(self, tipo, datos=None, nivel="info"):
        # Evento de dominio: flash + MQTT (QoS 1) + consola.
        reg = self._stamp({"type": tipo, "level": nivel, "data": datos or {}})
        self.store.log_event(reg)
        self.publish(cfg.T_EVENTS, reg, qos=1)
        log("evento %s %s" % (tipo, json.dumps(datos or {})))

    # -------------------------------------------------------------- control
    def _apply_actuators(self):
        st = self.cp.state
        self.relay.set(st == microgrid.CHARGING)
        self.lock.set(self.cp.session_active)
        self.led.show(st, parpadeo=st in (microgrid.CHARGING, microgrid.FAULT))
        self.buzzer.alarm = st == microgrid.FAULT

    def _read_sensors(self):
        pv_kw, pv_raw = self.solar.read_kw()
        load_kw, load_raw = self.load.read_kw()
        temp, hum = self.climate.read()
        dist = self.vehicle.distance_cm()
        return {"pv_kw": pv_kw, "load_kw": load_kw, "temp_c": temp,
                "hum_pct": hum, "dist_cm": dist,
                "vehicle": self.vehicle.present(dist),
                "ldr_raw": pv_raw, "pot_raw": load_raw}

    def _handle_domain_events(self, eventos):
        for tipo, datos in eventos:
            if tipo == "state":
                self.emit_event("state", datos)
                if datos["to"] == microgrid.CHARGING:
                    asyncio.create_task(self.buzzer.beep(
                        cfg.BEEP_START_HZ, cfg.BEEP_START_MS, cfg.BEEP_START_N))
            elif tipo == "session_end":
                self.emit_event("session_end", datos)
                asyncio.create_task(self.buzzer.beep(
                    cfg.BEEP_STOP_HZ, cfg.BEEP_STOP_MS))
            elif tipo == "fault":
                self.emit_event("fault", datos, "critical")
            elif tipo == "grid_overload":
                self.emit_event("grid_overload", datos, "warning")
            else:
                self.emit_event(tipo, datos)

    async def _task_control(self):
        # Ciclo de control disparado por el Timer de hardware (1 Hz).
        while True:
            await self._tick_flag.wait()
            self._tick += 1
            r = self._read_sensors()
            self.reading = r
            eventos = self.cp.step(r["pv_kw"], r["load_kw"], r["temp_c"],
                                   r["vehicle"], cfg.SAMPLE_MS / cfg.MS_PER_S)
            self._handle_domain_events(eventos)
            self._apply_actuators()
            snap = self.cp.snapshot()
            self.display.render(snap, r["pv_kw"], r["load_kw"],
                                (self._tick // cfg.LCD_PAGE_TICKS) % 2)

            if self._tick % cfg.TELEMETRY_S == 0:
                self._publish_telemetry(r, snap)
            if self._tick % cfg.LOG_S == 0:
                self._log_local(r, snap)

    def _telemetry(self, r, snap):
        t = {}
        for k in ("pv_kw", "load_kw", "temp_c", "hum_pct", "dist_cm", "vehicle"):
            t[k] = r[k]
        for k in ("state", "state_code", "charge_kw", "grid_kw", "limit_reason",
                  "session", "session_kwh", "session_s", "total_kwh", "mode",
                  "overload", "fault"):
            t[k] = snap[k]
        t["relay"] = self.relay.closed
        t["locked"] = bool(self.lock.locked)
        t["grid_limit_kw"] = self.settings.grid_limit_kw
        t["dr_limit_kw"] = self.settings.dr_limit_kw
        t["ip"] = self.wifi.ip() if self.wifi.conectado() else None
        t["queue"] = self.store.queue_len()
        t["fw"] = cfg.FIRMWARE_VERSION
        return self._stamp(t)

    def _publish_telemetry(self, r, snap):
        t = self._telemetry(r, snap)
        self.last_telemetry = t
        # la telemetria solo se encola en los ciclos de registro (cada LOG_S)
        self.publish(cfg.T_TELEMETRY, t, qos=0,
                     queue=self._tick % cfg.LOG_S == 0)
        log("tele seq=%d %s pv=%.2f load=%.2f ev=%.2f red=%.2f T=%s dist=%s" % (
            t["seq"], t["state"], t["pv_kw"], t["load_kw"], t["charge_kw"],
            t["grid_kw"], t["temp_c"], t["dist_cm"]))

    def _log_local(self, r, snap):
        ts, iso = self.clock.now()
        fila = {"seq": self.persist.get("seq", 0), "ts_ms": ts, "iso": iso,
                "pv_kw": r["pv_kw"], "load_kw": r["load_kw"],
                "charge_kw": snap["charge_kw"], "grid_kw": snap["grid_kw"],
                "temp_c": r["temp_c"], "hum_pct": r["hum_pct"],
                "dist_cm": r["dist_cm"], "state": snap["state"],
                "session_kwh": snap["session_kwh"]}
        self.store.append_reading(fila)
        self.persist["total_kwh"] = round(self.cp.total_kwh, 4)
        self.persist["session_id"] = self.cp.session_id
        self.store.save_state(self.persist)

    # ---------------------------------------------------------- interrupts
    async def _task_irq(self):
        # Atiende los eventos anotados por las ISR de los pulsadores.
        while True:
            await self._irq_flag.wait()
            while self._pending_irq:
                nombre = self._pending_irq.pop(0)
                self.irq_count += 1
                if nombre == "estop":
                    resumen = self.cp.trip("parada de emergencia")
                    self.relay.set(False)          # corte inmediato
                    self.emit_event("estop", {"source": "boton"}, "critical")
                    if resumen:
                        self.emit_event("session_end", resumen)
                    self._apply_actuators()
                elif nombre == "session":
                    if self.cp.fault_reason:
                        ok, msg = self.cp.reset_fault(self.reading.get("temp_c"))
                        self.emit_event("fault_reset" if ok else "fault_reset_denied",
                                        {"source": "boton", "msg": msg})
                    else:
                        ok, res = self.cp.toggle_session()
                        if ok and isinstance(res, dict):
                            self.emit_event("session_end", res)
                        elif ok:
                            self.emit_event("session_start",
                                            {"source": "boton", "session": self.cp.session_id})
                            asyncio.create_task(self.buzzer.beep(
                                cfg.BEEP_OK_HZ, cfg.BEEP_OK_MS))
                        else:
                            self.emit_event("session_denied", {"source": "boton", "msg": res}, "warning")
                            asyncio.create_task(self.buzzer.beep(
                                cfg.BEEP_DENIED_HZ, cfg.BEEP_DENIED_MS))

    # ------------------------------------------------------------ comandos
    def _on_mqtt_message(self, topic, payload, _qos, _retain):
        if topic != cfg.T_CMD:
            return
        try:
            msg = json.loads(payload)
        except ValueError:
            log("comando con JSON invalido")
            return
        asyncio.create_task(self._handle_command(msg))

    async def _handle_command(self, msg):
        cid = msg.get("id", "")
        cmd = str(msg.get("cmd", "")).lower()
        args = msg.get("args") or {}
        source = msg.get("source", "mqtt")
        ok, result = self.execute(cmd, args)
        ack = self._stamp({"id": cid, "cmd": cmd, "ok": ok, "result": result,
                           "state": self.cp.state, "source": source})
        self.store.log_event({"type": "command", "id": cid, "cmd": cmd, "args": args,
                              "ok": ok, "source": source, "ts_ms": ack["ts_ms"], "iso": ack["iso"]})
        self.publish(cfg.T_ACK, ack, qos=1)
        log("comando %s (%s) -> %s %s" % (cmd, source, "OK" if ok else "RECHAZADO", result))

    def execute(self, cmd, args):
        # Ejecuta un comando de la nube. Devuelve (ok, resultado).
        s = self.settings
        if cmd == "ping":
            return True, {"uptime_s": time.ticks_ms() // cfg.MS_PER_S,
                          "free": _mem_free()}
        if cmd == "start":
            ok, msg = self.cp.request_start()
            if ok:
                asyncio.create_task(self.buzzer.beep(cfg.BEEP_OK_HZ, cfg.BEEP_OK_MS))
            return ok, msg
        if cmd == "stop":
            ok, res = self.cp.request_stop("remoto")
            if ok:
                self.emit_event("session_end", res)
            return ok, res
        if cmd == "set_mode":
            modo = str(args.get("mode", "")).lower()
            if modo not in microgrid.MODES:
                return False, "modo invalido (eco|normal|fast)"
            s.mode = modo
            return True, s.as_dict()
        if cmd == "set_limit":
            kw = _num(args.get("kw"))
            if kw is None or not 1.0 <= kw <= 50.0:
                return False, "kw fuera de rango (1..50)"
            s.grid_limit_kw = kw
            return True, s.as_dict()
        if cmd == "demand_response":
            kw = args.get("limit_kw")
            if kw is None:
                s.dr_limit_kw = None
            else:
                kw = _num(kw)
                if kw is None or not 0.0 <= kw <= 50.0:
                    return False, "limit_kw fuera de rango (0..50)"
                s.dr_limit_kw = kw
            self.emit_event("demand_response", {"limit_kw": s.dr_limit_kw}, "warning")
            return True, s.as_dict()
        if cmd == "reset":
            ok, msg = self.cp.reset_fault(self.reading.get("temp_c"))
            if ok:
                self.emit_event("fault_reset", {"source": "remoto"})
            return ok, msg
        if cmd == "estop":
            res = self.cp.trip("parada remota")
            self.relay.set(False)
            self._apply_actuators()
            self.emit_event("estop", {"source": "remoto"}, "critical")
            if res:
                self.emit_event("session_end", res)
            return True, "cargador detenido"
        if cmd == "mute":
            self.buzzer.muted = bool(args.get("on", True))
            return True, {"muted": self.buzzer.muted}
        if cmd == "history":
            n = int(_num(args.get("n")) or 5)
            n = max(1, min(n, 20))
            datos = {"readings": self.store.last_readings(n),
                     "events": self.store.last_events(n),
                     "storage": self.store.stats()}
            self.publish(cfg.T_HISTORY, self._stamp(datos), qos=1, queue=False)
            return True, {"sent": n}
        return False, "comando desconocido: %s" % cmd

    # --------------------------------------------------------------- red
    async def _task_network(self):
        # Mantiene WiFi + NTP + MQTT con reconexion y vacia la cola local.
        espera = cfg.MQTT_RETRY_MIN_S
        while True:
            if not self.wifi.conectado():
                self.display.text("Conectando WiFi", cfg.WIFI_SSID)
                if not await self.wifi.conectar():
                    await asyncio.sleep(espera)
                    espera = min(espera * 2, cfg.MQTT_RETRY_MAX_S)
                    continue
                espera = cfg.MQTT_RETRY_MIN_S
            if not self.clock.synced:
                if self.clock.sync_any(cfg.NTP_HOST):
                    ts, iso = self.clock.now()
                    log("reloj sincronizado (%s): %s" % (self.clock.source, iso))
                else:
                    log("reloj sin sincronizar: %s" % self.clock.last_error)

            ok = await conectar_con_reintentos(
                self.mqtt, [(cfg.T_CMD, 1)], will_topic=cfg.T_STATUS,
                will_msg=json.dumps({"device": cfg.DEVICE_ID, "online": False}),
                log=log, intentos=cfg.MQTT_CONNECT_ATTEMPTS)
            if not ok:
                await asyncio.sleep(cfg.MQTT_RETRY_PAUSE_S)
                continue

            await self.mqtt.publicar(cfg.T_STATUS, json.dumps(
                {"device": cfg.DEVICE_ID, "online": True, "fw": cfg.FIRMWARE_VERSION,
                 "ip": self.wifi.ip(), "boots": self.persist["boots"]}), 1, True)
            self.emit_event("online", {"ip": self.wifi.ip(), "boots": self.persist["boots"]})
            await self._flush_queue()
            await self.mqtt.esperar_caida()
            log("MQTT caido; reconectando")
            await self.mqtt.cerrar()

    async def _flush_queue(self):
        pendientes = self.store.take_queue()
        if not pendientes:
            return
        log("reenviando %d mensajes guardados offline" % len(pendientes))
        for i, item in enumerate(pendientes):
            try:
                await self.mqtt.publicar(item["t"], item["p"], 1)
            except Exception:  # noqa: BLE001 - se vuelve a encolar el resto
                for resto in pendientes[i:]:
                    self.store.enqueue(resto["t"], resto["p"])
                return

    async def _task_heartbeat(self):
        while True:
            await asyncio.sleep(cfg.HEARTBEAT_S)
            log("latido estado=%s mqtt=%s cola=%d irq=%d mem=%d" % (
                self.cp.state, self.mqtt.conectado, self.store.queue_len(),
                self.irq_count, _mem_free()))

    # ------------------------------------------------------------- arranque
    async def run(self):
        if self.wifi.conectado() and self.clock.sync_any(cfg.NTP_HOST):
            log("reloj sincronizado (%s): %s" % (self.clock.source, self.clock.now()[1]))
        self.emit_event("boot", {"fw": cfg.FIRMWARE_VERSION, "boots": self.persist["boots"],
                                 "reset_cause": machine.reset_cause()})
        self.timer.init(period=cfg.SAMPLE_MS, mode=Timer.PERIODIC, callback=self._on_timer)
        asyncio.create_task(self.led.run())
        asyncio.create_task(self.buzzer.run())
        asyncio.create_task(self._task_irq())
        asyncio.create_task(self._task_network())
        asyncio.create_task(self._task_heartbeat())
        await self._task_control()


def _rand32():
    # Identificador aleatorio para el client_id MQTT (evita choques entre corridas).
    import os

    b = os.urandom(4)
    return (b[0] << 24) | (b[1] << 16) | (b[2] << 8) | b[3]


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _mem_free():
    try:
        import gc

        gc.collect()
        return gc.mem_free()
    except Exception:  # noqa: BLE001
        return -1
