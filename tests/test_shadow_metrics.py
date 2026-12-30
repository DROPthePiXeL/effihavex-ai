"""Verify that shadow counterfactuals use frozen inputs and comparable energy."""

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.effihavex_ai.shadow_metrics import EnergyEquivalencePolicy, evaluate_shadow


_START = datetime(2026, 10, 25, tzinfo=UTC)
_HOUR = timedelta(hours=1)
_END = _START + 2 * _HOUR


def _record():
    first, second, end = [(_START + k * _HOUR).isoformat() for k in range(3)]
    return {
        "window_start": first, "window_end": end, "horizon_hours": 2, "duration_hours": 1,
        "start": second, "end": end, "power_kw": "1",
        "issued_at": (_START - _HOUR).isoformat(), "as_of": (_START - _HOUR).isoformat(),
        "recorded_at": (_START - timedelta(minutes=5)).isoformat(),
        "tariff_published_at": (_START - 10 * _HOUR).isoformat(),
        "forecasts": {"pv": {first: "0.1"}, "base_load": {first: "0.2"}},
        "rates": [[first, second, "0.8", None], [second, end, "-0.2", "0.1"]],
    }


def _observations():
    return [
        {"start": _START.isoformat(), "device": "1", "pv": "0", "base_load": "0.2"},
        {"start": (_START + _HOUR).isoformat(), "device": "0", "pv": "0.6", "base_load": "0.2"},
    ]


def test_actuals_remain_distinct_from_the_estimated_alternative():
    outcome = evaluate_shadow(_record(), _observations(), _END)["outcome"]
    # 0.6 kWh imported at a negative rate + 0.4 kWh displaced exports at a positive rate.
    assert outcome["actual_cost"] == "0.8" and outcome["proposed_cost"] == "-0.08"
    assert outcome["benefit"] == "0.88"
    assert outcome["actual_peak_kw"] == "1.2" and outcome["proposed_peak_kw"] == "0.6"
    assert outcome["forecast_hours"] == 1 and outcome["pv_mae_kw"] == "0.1"


def test_gap_and_unequal_energy_prevent_a_savings_claim():
    meter = _observations()
    meter[0]["device"] = "0.999"
    result = evaluate_shadow(_record(), meter, _END)
    assert result["status"] == "unequal_energy" and result["outcome"]["benefit"] is None
    for rows in (meter[:1], meter[::-1], [meter[0], meter[0]]):
        assert evaluate_shadow(_record(), rows, _END)["reason"] == "measurement_gap"
    record = _record()
    record["rates"][1][3] = None
    assert evaluate_shadow(record, meter, _END) == {"status": "gap", "reason": "price_gap", "outcome": None}


def test_future_price_and_early_evaluation_are_rejected():
    for key in ("recorded_at", "issued_at", "tariff_published_at"):
        with pytest.raises(ValueError):
            evaluate_shadow({**_record(), key: _START.isoformat()}, _observations(), _END)
    with pytest.raises(ValueError):
        evaluate_shadow(_record(), _observations(), _END - timedelta(seconds=1))
    with pytest.raises(ValueError):
        evaluate_shadow(_record(), _observations(), _END.replace(tzinfo=None))


def test_equivalence_policy_reports_tolerance_and_double_counting():
    meter = _observations()
    meter[0]["device"] = "0.996"
    strict = evaluate_shadow(_record(), meter, _END)
    assert strict["status"] == "unequal_energy"
    assert strict["outcome"]["benefit"] is None
    assert strict["outcome"]["benefit_reliable"] is False
    assert strict["outcome"]["data_quality"] == "insufficient_equivalence"
    assert strict["outcome"]["energy_delta_kwh"] == "-0.004"

    class1 = EnergyEquivalencePolicy.for_meter_class("class_1")
    relaxed = evaluate_shadow(_record(), meter, _END, policy=class1)
    assert relaxed["status"] == "evaluated"
    assert relaxed["outcome"]["data_quality"] == "within_meter_tolerance"
    assert relaxed["outcome"]["benefit_reliable"] is True
    assert relaxed["outcome"]["benefit"] is not None

    overlap_record = {**_record(), "base_load_includes_device": True}
    assert evaluate_shadow(overlap_record, _observations(), _END)["reason"] == "base_load_double_counting"
    zero_base = _observations()
    zero_base[0]["base_load"] = "0"
    warned = evaluate_shadow(_record(), zero_base, _END)
    assert warned["outcome"]["base_load_overlap_warning"] is True
    assert warned["outcome"]["benefit_reliable"] is False
