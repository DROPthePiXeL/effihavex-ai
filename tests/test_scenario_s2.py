from dataclasses import replace
from datetime import UTC, datetime, timedelta
from math import pi, sin

import pytest

from custom_components.effihavex_ai.ehx_core import TimeInterval
from ehx_worker.digital_twin import BatteryModel, ElectricalInput
from ehx_worker.scenario_s2 import (
    HeatPumpConstraint,
    HeatPumpMode,
    HeatPumpModel,
    HotWaterTank,
    S2Input,
    S2State,
    S2System,
    advance_s2,
    simulate_s2,
)
from ehx_worker.thermal import ThermalModel

START = datetime(2026, 12, 12, tzinfo=UTC)
SLOT = timedelta(minutes=15)
SYSTEM = S2System(
    BatteryModel(10, 4, 5, 0.9, 0.8, 2),
    ThermalModel.configured(resistance_k_per_kw=2.4, capacitance_kwh_per_k=6.2),
    HotWaterTank(180, ThermalModel.configured(resistance_k_per_kw=40, capacitance_kwh_per_k=0.21)),
    HeatPumpModel(1.5, 3.2, 2.4, 3 * SLOT, 2 * SLOT),
)
INITIAL = S2State(START, 5, 20, 48, HeatPumpMode.OFF, 2 * SLOT)


def _input(index, mode, *, pv=0, base_kw=0.6, grid_kw=5, battery_kw=0, draw=0, available=True):
    start = START + index * SLOT
    electrical = ElectricalInput(TimeInterval(start, start + SLOT), pv, base_kw, grid_kw, 2,
                                 battery_discharge_kw=battery_kw)
    return S2Input(electrical, mode, 6, 18, 12, water_draw_l=draw, heat_pump_available=available)


def test_s2_reference_48h_is_reproducible_and_conserves_each_energy_boundary():
    inputs = []
    for index in range(192):
        daylight = max(0.0, sin(pi * ((index % 96 / 4) - 6) / 12))
        phase = index % 20
        mode = HeatPumpMode.SPACE if phase < 6 else HeatPumpMode.HOT_WATER if phase < 8 else HeatPumpMode.OFF
        draw = 38 if index % 48 == 28 else 0
        step = _input(index, mode, pv=4.5 * daylight, grid_kw=0 if 103 <= index < 106 else 5,
                      battery_kw=0.5, draw=draw)
        inputs.append(replace(step, solar_kw=0.7 * daylight, internal_kw=0.25))

    result = simulate_s2(SYSTEM, INITIAL, inputs)
    assert result == simulate_s2(SYSTEM, INITIAL, inputs)
    assert len(result) == 192 and result[-1].end_state.at == START + timedelta(hours=48)
    assert any(step.building.hvac_kwh > 0 for step in result)
    assert any(step.tank.hvac_kwh > 0 for step in result)
    assert any(step.hot_water_draw_kwh > 0 for step in result)
    assert any(step.constraint is HeatPumpConstraint.INSUFFICIENT_ELECTRICITY for step in result)
    previous = INITIAL
    for demand, step in zip(inputs, result, strict=True):
        assert step.electrical.bus_residual_kwh == pytest.approx(0, abs=1e-12)
        assert step.building.energy_residual_kwh == pytest.approx(0, abs=1e-12)
        assert step.tank_residual_kwh == pytest.approx(0, abs=1e-12)
        assert step.heat_pump_residual_kwh == pytest.approx(0, abs=1e-12)
        assert step.tank_stored_delta_kwh == pytest.approx(
            0.21 * (step.end_state.tank_temperature_c - previous.tank_temperature_c), abs=1e-12,
        )
        assert step.electrical.load_kwh == pytest.approx(0.25 * demand.electrical.load_kw + step.heat_pump_electrical_kwh)
        assert previous.stored_kwh + step.electrical.charge_kwh - step.electrical.discharge_kwh == pytest.approx(
            step.end_state.stored_kwh + step.electrical.battery_loss_kwh, abs=1e-12,
        )
        modes = (previous.heat_pump_mode, step.end_state.heat_pump_mode)
        if modes[0] is HeatPumpMode.OFF and modes[1] is not HeatPumpMode.OFF:
            assert previous.compressor_state_duration >= SYSTEM.heat_pump.minimum_downtime
        if modes[0] is not HeatPumpMode.OFF and modes[1] is HeatPumpMode.OFF:
            if step.constraint not in (HeatPumpConstraint.INSUFFICIENT_ELECTRICITY, HeatPumpConstraint.UNAVAILABLE):
                assert previous.compressor_state_duration >= SYSTEM.heat_pump.minimum_runtime
        previous = step.end_state


def test_minimum_runtime_survives_switching_between_space_and_hot_water():
    requests = [HeatPumpMode.SPACE, HeatPumpMode.HOT_WATER, HeatPumpMode.OFF, HeatPumpMode.OFF, HeatPumpMode.SPACE,
                HeatPumpMode.SPACE]
    result = simulate_s2(SYSTEM, INITIAL, tuple(_input(index, mode) for index, mode in enumerate(requests)))
    assert result[0].building.hvac_kwh == pytest.approx(1.2)
    assert result[1].tank.hvac_kwh == pytest.approx(0.9)
    assert result[1].end_state.compressor_state_duration == 2 * SLOT
    assert result[2].constraint is HeatPumpConstraint.MINIMUM_RUNTIME
    assert result[2].end_state.heat_pump_mode is HeatPumpMode.HOT_WATER
    assert result[3].end_state.heat_pump_mode is HeatPumpMode.OFF
    assert result[4].constraint is HeatPumpConstraint.MINIMUM_DOWNTIME
    assert result[5].end_state.heat_pump_mode is HeatPumpMode.SPACE


@pytest.mark.parametrize("grid_kw,available,reason", [
    (0, True, HeatPumpConstraint.INSUFFICIENT_ELECTRICITY),
    (5, False, HeatPumpConstraint.UNAVAILABLE),
])
def test_outage_interrupts_minimum_runtime_and_elapsed_outage_counts_as_downtime(grid_kw, available, reason):
    start = advance_s2(SYSTEM, INITIAL, _input(0, HeatPumpMode.SPACE))
    outage = advance_s2(SYSTEM, start.end_state, _input(1, HeatPumpMode.SPACE, grid_kw=grid_kw, available=available))
    assert outage.constraint is reason
    assert outage.end_state.heat_pump_mode is HeatPumpMode.OFF
    assert outage.end_state.compressor_state_duration == SLOT
    assert outage.heat_pump_electrical_kwh == 0
    assert outage.building.hvac_kwh == outage.tank.hvac_kwh == 0
    assert outage.electrical.unserved_kwh == pytest.approx(0.15 if not grid_kw else 0.0)
    early_restore = advance_s2(SYSTEM, outage.end_state, _input(2, HeatPumpMode.SPACE))
    assert early_restore.constraint is HeatPumpConstraint.MINIMUM_DOWNTIME
    restart = advance_s2(SYSTEM, early_restore.end_state, _input(3, HeatPumpMode.SPACE))
    assert restart.end_state.heat_pump_mode is HeatPumpMode.SPACE


def test_tank_draw_accounting_and_island_operation():
    step = advance_s2(SYSTEM, INITIAL, _input(0, HeatPumpMode.HOT_WATER, pv=3, grid_kw=0, draw=90))
    assert step.electrical.grid_import_kwh == 0
    assert step.tank.start_temperature_c == 30
    assert step.hot_water_draw_kwh == pytest.approx(0.21 * 18)
    assert step.heat_pump_electrical_kwh == pytest.approx(0.375)
    assert step.tank.hvac_kwh == pytest.approx(0.9)
    assert step.building.hvac_kwh == 0
    with pytest.raises(ValueError, match="more than one tank volume"):
        advance_s2(SYSTEM, INITIAL, _input(0, HeatPumpMode.OFF, draw=181))
    with pytest.raises(ValueError, match="state timestamp"):
        advance_s2(SYSTEM, INITIAL, _input(1, HeatPumpMode.OFF))
