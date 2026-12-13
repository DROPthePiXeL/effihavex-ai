from dataclasses import replace
from datetime import UTC, datetime, timedelta
from math import exp, pi, sin

import pytest

from custom_components.effihavex_ai.ehx_core import TimeInterval
from ehx_worker.thermal import (
    ParameterConfidence,
    ParameterOrigin,
    ThermalBounds,
    ThermalForcing,
    ThermalModel,
    ThermalObservation,
    ThermalParameter,
    ThermalSampleKind,
    calibrate_thermal_model,
)

START = datetime(2026, 12, 12, tzinfo=UTC)
HOUR = timedelta(hours=1)
MODEL = ThermalModel.configured(resistance_k_per_kw=2.4, capacitance_kwh_per_k=6.2)
BOUNDS = ThermalBounds(resistance_k_per_kw=(0.1, 10.0), capacitance_kwh_per_k=(0.1, 40.0))


def test_passive_envelope_relaxation_matches_analytic_exponential():
    interval = TimeInterval(START, START + HOUR)
    output = MODEL.advance(20, ThermalForcing(interval, outdoor_temperature_c=5))
    expected_temperature = 5 + (20 - 5) * exp(-1 / (2.4 * 6.2))
    assert output.end_temperature_c == pytest.approx(expected_temperature)
    assert output.envelope_exchange_kwh < 0
    assert output.stored_heat_delta_kwh == pytest.approx(6.2 * (expected_temperature - 20))
    assert output.energy_residual_kwh == pytest.approx(0, abs=1e-12)
    assert output.kind is ThermalSampleKind.SIMULATED


def test_heating_can_hold_equilibrium_and_cooling_removes_heat():
    interval = TimeInterval(START, START + HOUR)
    model = ThermalModel.configured(resistance_k_per_kw=2, capacitance_kwh_per_k=5)
    equilibrium = model.advance(20, ThermalForcing(interval, 10, hvac_kw=3, solar_kw=1, internal_kw=1))
    assert equilibrium.end_temperature_c == 20
    assert equilibrium.envelope_exchange_kwh == -5
    assert equilibrium.energy_residual_kwh == 0
    cooled = model.advance(26, ThermalForcing(interval, 32, hvac_kw=-5))
    assert cooled.end_temperature_c < 26
    assert cooled.envelope_exchange_kwh > 0
    assert cooled.hvac_kwh == -5
    assert cooled.energy_residual_kwh == pytest.approx(0, abs=1e-12)


def test_24_hour_reference_trajectory_is_deterministic_and_conserves_energy():
    step = timedelta(minutes=15)

    def run():
        indoor = 20.0
        steps = []
        for index in range(96):
            begin = START + index * step
            daylight = sin(pi * ((index / 4) - 6) / 12)
            forcing = ThermalForcing(
                TimeInterval(begin, begin + step), outdoor_temperature_c=7 + 4 * daylight,
                hvac_kw=3.0 + index % 9 / 8, solar_kw=max(daylight, 0) * 1.4, internal_kw=0.4,
            )
            output = MODEL.advance(indoor, forcing)
            indoor = output.end_temperature_c
            steps.append(output)
        return steps

    first = run()
    assert first == run()
    assert first[-1].interval.end - first[0].interval.start == timedelta(days=1)
    assert max(abs(item.energy_residual_kwh) for item in first) < 1e-12
    total_stored = sum(item.stored_heat_delta_kwh for item in first)
    assert total_stored == pytest.approx(6.2 * (first[-1].end_temperature_c - 20), abs=1e-12)


def test_envelope_integral_remains_stable_at_short_intervals():
    interval = TimeInterval(START, START + timedelta(microseconds=100))
    output = MODEL.advance(20, ThermalForcing(interval, 10, hvac_kw=2, solar_kw=1.5))
    hours = float(interval.duration_hours)
    assert output.envelope_exchange_kwh == pytest.approx(hours * -10 / 2.4, rel=1e-10)
    assert abs(output.energy_residual_kwh) < 1e-22


def _observations(cases=72, *, no_heat=False):
    output = []
    inside = 21.0
    for index in range(cases):
        begin = START + index * HOUR
        forcing = ThermalForcing(
            TimeInterval(begin, begin + HOUR), 6 + 4 * sin(index * pi / 12),
            hvac_kw=0 if no_heat else 1 + 4 * (index % 5) / 4,
            internal_kw=0 if no_heat else 0.3,
        )
        simulated = MODEL.advance(inside, forcing)
        output.append(ThermalObservation(forcing, inside, simulated.end_temperature_c, simulated.kind, "synthetic"))
        inside = simulated.end_temperature_c
    return output


def test_calibration_identifies_physical_parameters_and_reports_later_fidelity():
    data = _observations()
    result = calibrate_thermal_model(data[:48], data[48:], bounds=BOUNDS)
    assert result.model.resistance_k_per_kw.value == pytest.approx(2.4, rel=1e-12)
    assert result.model.capacitance_kwh_per_k.value == pytest.approx(6.2, rel=1e-12)
    assert result.model.resistance_k_per_kw.origin is ParameterOrigin.CALIBRATED
    assert result.model.resistance_k_per_kw.confidence is ParameterConfidence.RESIDUAL_ESTIMATE
    assert result.model.resistance_k_per_kw.standard_error < 1e-12
    assert result.model.capacitance_kwh_per_k.standard_error < 1e-12
    assert result.excitation_score > 0.01
    assert result.training.observations == 48
    assert result.holdout.observations == 24
    assert result.holdout.rmse_c < 1e-12
    assert result.holdout.sample_kinds == (ThermalSampleKind.SIMULATED,)


def test_holdout_errors_never_influence_learned_parameters():
    data = _observations()
    ordinary = calibrate_thermal_model(data[:48], data[48:], bounds=BOUNDS)
    noisy_holdout = [replace(item, end_temperature_c=item.end_temperature_c + 2) for item in data[48:]]
    changed = calibrate_thermal_model(data[:48], noisy_holdout, bounds=BOUNDS)
    assert ordinary.model == changed.model
    assert changed.holdout.rmse_c == pytest.approx(2)
    assert changed.holdout.bias_c == pytest.approx(-2)
    assert changed.holdout.mae_c == pytest.approx(2)


def test_unobservable_out_of_order_and_physically_invalid_fits_are_rejected():
    passive = _observations(no_heat=True)
    with pytest.raises(ValueError, match="insufficient thermal excitation"):
        calibrate_thermal_model(passive[:48], passive[48:], bounds=BOUNDS)

    active = _observations()
    with pytest.raises(ValueError, match="holdout must start"):
        calibrate_thermal_model(active[:48], active[43:], bounds=BOUNDS)
    with pytest.raises(ValueError, match="outside its physical bounds"):
        calibrate_thermal_model(active[:48], active[48:], bounds=ThermalBounds((3, 8), (1, 15)))

    wrong_direction = [replace(item, end_temperature_c=2 * item.start_temperature_c - item.end_temperature_c)
                       for item in active[:48]]
    with pytest.raises(ValueError, match="physically invalid transition"):
        calibrate_thermal_model(wrong_direction, active[48:], bounds=BOUNDS)


def test_calibration_rejects_collinear_excitation_and_irregular_training_durations():
    data = _observations()
    collinear = [
        replace(item, forcing=replace(
            item.forcing,
            hvac_kw=item.start_temperature_c - item.forcing.outdoor_temperature_c,
            solar_kw=0,
            internal_kw=0,
        )) for item in data[:48]
    ]
    with pytest.raises(ValueError, match="independent thermal excitation"):
        calibrate_thermal_model(collinear, data[48:], bounds=BOUNDS)
    first = data[0]
    shortened = replace(first.forcing, interval=TimeInterval(START, START + timedelta(minutes=30)))
    with pytest.raises(ValueError, match="fixed interval duration"):
        calibrate_thermal_model([replace(first, forcing=shortened), *data[1:48]], data[48:], bounds=BOUNDS)


@pytest.mark.parametrize("value", [0, -0.5, True, float("nan"), float("inf")])
def test_invalid_thermal_parameters_are_rejected(value):
    with pytest.raises(ValueError):
        ThermalParameter(value, ParameterOrigin.CONFIGURED)


def test_configured_parameters_have_explicit_unknown_confidence_and_forcing_validates_ranges():
    assert MODEL.resistance_k_per_kw.confidence is ParameterConfidence.UNKNOWN
    assert MODEL.resistance_k_per_kw.standard_error is None
    interval = TimeInterval(START, START + HOUR)
    with pytest.raises(ValueError, match="absolute zero"):
        ThermalForcing(interval, -274)
    with pytest.raises(ValueError, match="non-negative"):
        ThermalForcing(interval, 20, solar_kw=-1)
