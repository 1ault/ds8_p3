# ---------------------------------------------------------------------------
# Pruebas de la logica pura de la microrred (firmware/microgrid.py)
# ---------------------------------------------------------------------------
#
# QUE SE PRUEBA
# -------------
# Esta es la parte que NO toca hardware: el balance de potencia, los modos
# eco/normal/fast, el derrateo por temperatura, la FSM de carga, la energia y
# costo de una sesion, y la persistencia de ajustes.
#
# COMO SE EJECUTA
# ---------------
#     .venv\Scripts\python -m pytest tests\test_microgrid.py -v
#
# No necesita Pico ni Wokwi: microgrid.py solo usa matematicas y constantes.
# Eso permite probar la FSM en CPython en milisegundos.
#
# COMO SE LEE CADA PRUEBA
# -----------------------
# 1. Preparar: crear Settings/ChargePoint y/o cambiar un valor.
# 2. Actuar: llamar step(), request_start(), trip(), etc.
# 3. Verificar: assert sobre el estado, la potencia o los eventos devueltos.
#
# Los eventos son listas de tuplas: [("state", {...}), ("session_end", {...})].

import pytest

import config as cfg
import microgrid as mg


@pytest.fixture
def cp():
    # ChargePoint limpio con los valores por defecto de config.py.
    # Cada prueba que recibe `cp` arranca en AVAILABLE y sin sesion.
    return mg.ChargePoint(mg.Settings(cfg))


def test_adc_a_kw_escala_y_limites():
    # Un ADC de 16 bits (0..65535) se convierte a kW y se recorta.
    # 0 -> 0 kW; 65535 -> maximo; 70000 (fuera de rango) -> maximo;
    # -5 (fuera de rango) -> 0.
    assert mg.adc_a_kw(0, 6) == 0
    assert mg.adc_a_kw(65535, 6) == 6
    assert mg.adc_a_kw(70000, 6) == 6
    assert mg.adc_a_kw(-5, 6) == 0


def test_presupuesto_normal_respeta_maximo_del_cargador():
    # Con 5 kW solares y 1 kW de edificio hay 4 kW de excedente, pero el
    # cargador entrega como maximo 7,4 kW. El limite fisico manda: "max".
    s = mg.Settings(cfg)
    kw, motivo = mg.power_budget(pv_kw=5, load_kw=1, temp_c=25, s=s)
    assert kw == cfg.CHARGER_MAX_KW and motivo == "max"


def test_presupuesto_limitado_por_red():
    # Red 9 kW + solar 1 kW - edificio 6,8 kW = 3,2 kW disponibles.
    # No llega al maximo del cargador, asi que el motivo es "grid".
    s = mg.Settings(cfg)
    kw, motivo = mg.power_budget(pv_kw=1, load_kw=6.8, temp_c=25, s=s)
    assert kw == pytest.approx(9 + 1 - 6.8) and motivo == "grid"


def test_modo_eco_usa_solo_excedente_solar():
    # En eco no se importa de la red: solo solar - edificio.
    # 5 - 1,5 = 3,5 kW. Si el edificio consume mas que el sol, no hay carga.
    s = mg.Settings(cfg)
    s.mode = "eco"
    assert mg.power_budget(5, 1.5, 25, s) == (3.5, "solar")
    assert mg.power_budget(1, 3, 25, s)[0] == 0


def test_respuesta_a_demanda_y_modo_fast():
    # demand_response pone un tope de 2 kW; manda sobre el maximo del cargador.
    # En fast se ignora ese tope y se permite el maximo del cargador.
    s = mg.Settings(cfg)
    s.dr_limit_kw = 2.0
    assert mg.power_budget(5, 1, 25, s) == (2.0, "dr")
    s.mode = "fast"
    assert mg.power_budget(5, 1, 25, s)[0] == cfg.CHARGER_MAX_KW


def test_reduccion_por_temperatura():
    # A 45 C (>= TEMP_DERATE_C) la potencia se reduce al 50 %.
    # El motivo debe ser "temp" para que el panel lo muestre.
    s = mg.Settings(cfg)
    kw, motivo = mg.power_budget(5, 1, 45, s)
    assert kw == cfg.CHARGER_MAX_KW / 2 and motivo == "temp"


def test_flujo_completo_de_sesion(cp):
    # Recorrido feliz completo:
    # AVAILABLE -> CONNECTED -> CHARGING -> (1 h) -> Stop con energia y costo.
    assert cp.step(4, 2, 25, vehicle=False) == []
    assert cp.state == mg.AVAILABLE

    # Sin vehiculo no se puede iniciar una sesion.
    ok, _ = cp.request_start()
    assert not ok

    # Aparece el vehiculo: evento "state" y pasa a CONNECTED.
    ev = cp.step(4, 2, 25, vehicle=True)
    assert cp.state == mg.CONNECTED and ev[0][0] == "state"

    # Ahora si se inicia; el mensaje incluye el numero de sesion.
    ok, msg = cp.request_start()
    assert ok and "sesion 1" in msg
    cp.step(4, 2, 25, vehicle=True)
    assert cp.state == mg.CHARGING and cp.charge_kw == cfg.CHARGER_MAX_KW

    # 3599 pasos adicionales de 1 s = 1 h a 7,4 kW -> 7,4 kWh.
    for _ in range(3599):
        cp.step(4, 2, 25, vehicle=True)
    assert cp.session_kwh == pytest.approx(7.4, rel=1e-3)

    # Stop: resumen con kWh y costo (kWh * tarifa).
    ok, resumen = cp.request_stop()
    assert ok and resumen["kwh"] == pytest.approx(7.4, rel=1e-3)
    assert resumen["cost"] == pytest.approx(7.4 * cfg.TARIFF_PER_KWH, rel=1e-3)


def test_pausa_sin_potencia_minima(cp):
    # Red 9 - edificio 8,5 = 0,5 kW, por debajo del minimo de 1,4 kW.
    # La sesion sigue activa pero PAUSED y sin entrega.
    cp.step(0, 8.5, 25, True)
    cp.request_start()
    cp.step(0, 8.5, 25, True)
    assert cp.state == mg.PAUSED and cp.charge_kw == 0


def test_sobretemperatura_dispara_falla_y_cierra_sesion(cp):
    # A 60 C (>= TEMP_FAULT_C) se dispara "fault", se cierra la sesion y se
    # pasa a FAULT. No se puede resetear mientras siga caliente (60 C);
    # a 30 C el reset se acepta y vuelve a CONNECTED.
    cp.step(4, 1, 25, True)
    cp.request_start()
    cp.step(4, 1, 25, True)
    ev = cp.step(4, 1, 60, True)
    tipos = [t for t, _ in ev]
    assert "fault" in tipos and "session_end" in tipos
    assert cp.state == mg.FAULT and not cp.session_active
    assert cp.reset_fault(60)[0] is False
    assert cp.reset_fault(30)[0] is True
    cp.step(4, 1, 30, True)
    assert cp.state == mg.CONNECTED


def test_estop_y_vehiculo_retirado(cp):
    # E-STOP: trip() devuelve el resumen, deja FAULT y abre el contactor.
    # Despues del reset, si el vehiculo se retira, termina la sesion y vuelve
    # a AVAILABLE con evento "session_end".
    cp.step(4, 1, 25, True)
    cp.request_start()
    cp.step(4, 1, 25, True)
    resumen = cp.trip("parada de emergencia")
    assert resumen["motivo"] == "parada de emergencia"
    cp.step(4, 1, 25, True)
    assert cp.state == mg.FAULT

    cp.reset_fault()
    cp.request_start()
    ev = cp.step(4, 1, 25, False)
    assert ("session_end" in [t for t, _ in ev]) and cp.state == mg.AVAILABLE


def test_evento_de_sobrecarga_de_red(cp):
    # Si el edificio demanda 10 kW y el limite es 9 kW, se emite
    # "grid_overload" y se marca overload. Al bajar la demanda, "grid_normal".
    ev = cp.step(0, 10, 25, False)
    assert any(t == "grid_overload" for t, _ in ev) and cp.overload
    ev = cp.step(3, 2, 25, False)
    assert any(t == "grid_normal" for t, _ in ev) and not cp.overload


def test_snapshot_tiene_codigo_de_estado(cp):
    # El panel no interpreta strings: usa state_code (0 = AVAILABLE).
    # El snapshot tambien expone el modo actual.
    snap = cp.snapshot()
    assert snap["state_code"] == 0 and snap["mode"] == "normal"


def test_settings_persistencia():
    # Ida y vuelta de los ajustes que se guardan en estado.json:
    # mode, grid_limit_kw y dr_limit_kw deben restaurarse iguales.
    s = mg.Settings(cfg)
    s.mode = "eco"
    s.grid_limit_kw = 5.5
    s.dr_limit_kw = 3.0
    s2 = mg.Settings.from_dict(cfg, s.persist_dict())
    assert s2.mode == "eco"
    assert s2.grid_limit_kw == 5.5
    assert s2.dr_limit_kw == 3.0

    # Un estado corrupto o manipulado no debe romper el arranque:
    # modo invalido, limite fuera de rango y DR negativo vuelven al default.
    malo = mg.Settings.from_dict(cfg, {"mode": "x", "grid_limit_kw": 99,
                                      "dr_limit_kw": -1})
    assert malo.mode == cfg.DEFAULT_MODE
    assert malo.grid_limit_kw == cfg.GRID_LIMIT_KW
    assert malo.dr_limit_kw is None
