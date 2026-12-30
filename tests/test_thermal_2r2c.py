"""Tests for optional 2R2C thermal model and COP curve."""

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.effihavex_ai.ehx_core import TimeInterval
from ehx_worker.thermal import (
    CopCurve,
    CopCurvePoint,
    ThermalForcing,
    ThermalModel,
    TwoNodeThermalModel,
)

START = datetime(2026, 1, 15, 0, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)


def test_2r2c_steady_state_equilibrium_and_energy_conservation():
    model = TwoNodeThermalModel.configured(
        r_air_ext_k_per_kw=5.0,
        c_air_kwh_per_k=2.0,
        r_slab_air_k_per_kw=0.5,
        c_slab_kwh_per_k=10.0,
    )
    forcing = ThermalForcing(TimeInterval(START, START + HOUR), outdoor_temperature_c=0.0, hvac_kw=4.0)
    # Equilibrium: T_air_eq = T_out + R_ae * Q = 0 + 5 * 4 = 20°C; T_slab_eq = 20 + 0.5 * 3.2 = 21.6°C
    step = model.advance(20.0, 21.6, forcing, slab_fraction=0.8)
    assert abs(step.end_air_c - 20.0) < 1e-6
    assert abs(step.end_slab_c - 21.6) < 1e-6
    assert abs(step.stored_heat_delta_kwh) < 1e-6


def test_1r1c_remains_preserved_and_cop_curve_handles_part_load():
    one_node = ThermalModel.configured(resistance_k_per_kw=5.0, capacitance_kwh_per_k=8.0)
    forcing = ThermalForcing(TimeInterval(START, START + HOUR), outdoor_temperature_c=0.0, hvac_kw=2.0)
    step = one_node.advance(20.0, forcing)
    assert abs(step.energy_residual_kwh) < 1e-9

    curve = CopCurve((
        CopCurvePoint(-7.0, 35.0, 2.7),
        CopCurvePoint(2.0, 35.0, 3.8),
        CopCurvePoint(7.0, 35.0, 4.5),
    ))
    assert curve.cop_at(2.0, 35.0) == pytest.approx(3.8)
    assert curve.cop_at(2.0, 35.0, part_load_ratio=0.15) < 3.8
    assert curve.cop_at(-7.0, 35.0) < curve.cop_at(7.0, 35.0)
