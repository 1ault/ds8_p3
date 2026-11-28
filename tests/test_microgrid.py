"""Pruebas de la logica de la microrred (firmware/microgrid.py)."""
import pytest

import config as cfg
import microgrid as mg


@pytest.fixture
def cp():
    return mg.ChargePoint(mg.Settings(cfg))


def test_adc_a_kw_escala_y_limites():
    assert mg.adc_a_kw(0, 6) == 0
    assert mg.adc_a_kw(65535, 6) == 6
    assert mg.adc_a_kw(70000, 6) == 6
    assert mg.adc_a_kw(-5, 6) == 0


def test_presupuesto_normal_respeta_maximo_del_cargador():
    s = mg.Settings(cfg)
    kw, motivo = mg.power_budget(pv_kw=5, load_kw=1, temp_c=25, s=s)
    assert kw == cfg.CHARGER_MAX_KW and motivo == "max"


def test_presupuesto_limitado_por_red():
    s = mg.Settings(cfg)
    kw, motivo = mg.power_budget(pv_kw=1, load_kw=6.8, temp_c=25, s=s)
    assert kw == pytest.approx(9 + 1 - 6.8) and motivo == "grid"


def test_modo_eco_usa_solo_excedente_solar():
    s = mg.Settings(cfg)
    s.mode = "eco"
    assert mg.power_budget(5, 1.5, 25, s) == (3.5, "solar")
    assert mg.power_budget(1, 3, 25, s)[0] == 0


def test_respuesta_a_demanda_y_modo_fast():
    s = mg.Settings(cfg)
    s.dr_limit_kw = 2.0
    assert mg.power_budget(5, 1, 25, s) == (2.0, "dr")
    s.mode = "fast"
    assert mg.power_budget(5, 1, 25, s)[0] == cfg.CHARGER_MAX_KW


def test_reduccion_por_temperatura():
    s = mg.Settings(cfg)
    kw, motivo = mg.power_budget(5, 1, 45, s)
    assert kw == cfg.CHARGER_MAX_KW / 2 and motivo == "temp"


def test_flujo_completo_de_sesion(cp):
    assert cp.step(4, 2, 25, vehicle=False) == []
    assert cp.state == mg.AVAILABLE
    ok, _ = cp.request_start()
    assert not ok                                   # sin vehiculo
    ev = cp.step(4, 2, 25, vehicle=True)
    assert cp.state == mg.CONNECTED and ev[0][0] == "state"
    ok, msg = cp.request_start()
    assert ok and "sesion 1" in msg
    cp.step(4, 2, 25, vehicle=True)
    assert cp.state == mg.CHARGING and cp.charge_kw == cfg.CHARGER_MAX_KW
    for _ in range(3599):
        cp.step(4, 2, 25, vehicle=True)
    assert cp.session_kwh == pytest.approx(7.4, rel=1e-3)   # 1 h a 7.4 kW
    ok, resumen = cp.request_stop()
    assert ok and resumen["kwh"] == pytest.approx(7.4, rel=1e-3)
    assert resumen["cost"] == pytest.approx(7.4 * cfg.TARIFF_PER_KWH, rel=1e-3)


def test_pausa_sin_potencia_minima(cp):
    cp.step(0, 8.5, 25, True)
    cp.request_start()
    cp.step(0, 8.5, 25, True)                         # 9 - 8.5 = 0.5 kW < 1.4
    assert cp.state == mg.PAUSED and cp.charge_kw == 0


def test_sobretemperatura_dispara_falla_y_cierra_sesion(cp):
    cp.step(4, 1, 25, True)
    cp.request_start()
    cp.step(4, 1, 25, True)
    ev = cp.step(4, 1, 60, True)
    tipos = [t for t, _ in ev]
    assert "fault" in tipos and "session_end" in tipos
    assert cp.state == mg.FAULT and not cp.session_active
    assert cp.reset_fault(60)[0] is False             # sigue caliente
    assert cp.reset_fault(30)[0] is True
    cp.step(4, 1, 30, True)
    assert cp.state == mg.CONNECTED


def test_estop_y_vehiculo_retirado(cp):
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
    ev = cp.step(0, 10, 25, False)                    # 10 kW de demanda > 9 kW
    assert any(t == "grid_overload" for t, _ in ev) and cp.overload
    ev = cp.step(3, 2, 25, False)
    assert any(t == "grid_normal" for t, _ in ev) and not cp.overload


def test_snapshot_tiene_codigo_de_estado(cp):
    snap = cp.snapshot()
    assert snap["state_code"] == 0 and snap["mode"] == "normal"
