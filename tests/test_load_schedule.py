"""Verify small multi-load plans against independent whole-site billing calculations."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import product
from unittest.mock import patch

import pytest

from custom_components.effihavex_ai.ehx_core import Quantity, TimeInterval, Unit, load_schedule
from custom_components.effihavex_ai.ehx_core.forecasts import ForecastPoint, ForecastSnapshot
from custom_components.effihavex_ai.ehx_core.tariff_forecast import ForecastPriceWindow, TariffForecast


START = datetime(2026, 10, 25, tzinfo=UTC)  # Covers both occurrences of Warsaw 02:00.
HOUR = timedelta(hours=1)
NOW = START - timedelta(minutes=5)


def _load(key="one", **changes):
    return {
        "id": key, "name": "Load", "rated_kw": "3", "power_kw": "1", "priority": 5,
        "duration_minutes": 60, "earliest_minute": 0, "latest_minute": 180, "min_run_minutes": 60,
        "min_down_minutes": 0, "allowed": [], "forbidden": [], "interruptible": False, "daily_kwh": "0",
        **changes,
    }


def _settings(**changes):
    return {
        "horizon_hours": 3, "step_minutes": 60, "objective": "cost",
        "weights": {"cost": 1, "pv": 1, "independence": 1, "peak": 1, "comfort": 1},
        "max_load_kw": "8", "import_limit_kw": "6", "export_limit_kw": "6",
        "loads": [_load()], **changes,
    }


def _window(begin, end, buy, sell):
    return ForecastPriceWindow(
        TimeInterval(START + timedelta(minutes=begin), START + timedelta(minutes=end)),
        None if buy is None else Decimal(buy), None if sell is None else Decimal(sell),
        None, None, None, None,
    )


def _inputs(*, solar=(0, 3, 0), base=(1, 1, 1), windows=None, **settings):
    def issue(role, values):
        return ForecastSnapshot(
            role, "recorder:" + role, NOW, "config", "recorder_hourly_mean",
            tuple(ForecastPoint(
                TimeInterval(START + i * HOUR, START + (i + 1) * HOUR),
                Quantity(kw, Unit.KW), method="daily_profile", sample_count=3,
            ) for i, kw in enumerate(values) if kw is not None),
        )

    return {
        "pv": issue("pv", solar), "base_load": issue("base_load", base),
        "prices": TariffForecast(
            TimeInterval(START, START + len(solar) * HOUR), NOW, NOW - HOUR,
            "price-vintage", "grid", "PLN", windows or (
                _window(0, 60, "0.5", "0.2"), _window(60, 120, "1", "0.2"), _window(120, 180, "-0.1", "0.2"),
            ), None,
        ),
        "as_of": NOW, "forecast_revision": "config", "settings": _settings(**settings),
    }


def _plan(**options):
    return load_schedule.schedule_loads(**_inputs(**options))


def test_multiple_loads_compare_against_exhaustive_site_bills():
    # Distinct loads must share one surplus and one installation limit.
    result = _plan(loads=[_load("one", power_kw="2.1"), _load("two", power_kw="1.2")],
                   max_load_kw="4")
    assert result["status"] == "ready" and result["validated"] and result["optimal"]
    references = {}
    for a, b in product(range(3), repeat=2):
        load = [Decimal("2.1") * (i == a) + Decimal("1.2") * (i == b) + 1 for i in range(3)]
        if max(load) > 4:
            continue
        net = [load[0], load[1] - 3, load[2]]
        bill = sum(flow * Decimal(price if flow >= 0 else "0.2")
                   for flow, price in zip(net, ("0.5", "1", "-0.1"), strict=True))
        base_bill = Decimal("0.5") - Decimal("0.4") - Decimal("0.1")
        references[(a, b)] = bill - base_bill
    assert result["evaluated"] == len(references) == 6
    selected = tuple((datetime.fromisoformat(run["start"]) - START) // HOUR for run in result["runs"])
    assert references[selected] == Decimal(result["cost"]) == min(references.values())
    assert Decimal(result["pv_kwh"]) + Decimal(result["grid_kwh"]) == Decimal("3.3")
    assert Decimal(result["savings"]) == references[min(references)] - min(references.values())


def test_strategies_priorities_weights_and_negative_rates():
    expected = {"cost": 2, "pv": 1, "peak": 1, "independence": 1, "battery": 2, "comfort": 0, "balanced": 2}
    for goal, slot in expected.items():
        result = _plan(objective=goal, weights={"cost": 1, "pv": 0, "peak": 0, "comfort": 0, "independence": 0})
        assert result["runs"][0]["start"] == (START + slot * HOUR).isoformat()
        assert {item["objective"] for item in result["alternatives"]} == set(expected) | {"earliest"}
    result = _plan(objective="comfort", loads=[_load("low", priority=1), _load("high", priority=10)],
                   max_load_kw=2)
    runs = {run["id"]: run["start"] for run in result["runs"]}
    assert runs == {"high": START.isoformat(), "low": (START + HOUR).isoformat()}


def test_interrupted_runs_windows_and_minimum_downtime():
    args = _load(
        interruptible=True, duration_minutes=90, min_run_minutes=30, min_down_minutes=30, daily_kwh="1.5",
        allowed=[[0, 45], [45, 150]], forbidden=[[75, 105]], earliest_minute=15, latest_minute=135,
    )
    result = _plan(loads=[args], step_minutes=15)
    assert result["evaluated"] == 1
    assert [(run["start"], run["end"]) for run in result["runs"]] == [
        ((START + timedelta(minutes=a)).isoformat(), (START + timedelta(minutes=b)).isoformat())
        for a, b in [(15, 75), (105, 135)]
    ]
    for change in ({"interruptible": False}, {"min_run_minutes": 45}, {"min_down_minutes": 45},
                   {"daily_kwh": "1.501"}, {"latest_minute": 120}, {"earliest_minute": 30}):
        blocked = _plan(loads=[{**args, **change}], step_minutes=15)
        assert blocked["reason"] == "infeasible" and not blocked["validated"] and not blocked["runs"]


def test_intra_step_rate_change_and_half_hour_arithmetic():
    result = _plan(
        solar=(0, 0, 0), step_minutes=30, loads=[_load(duration_minutes=30, min_run_minutes=30)],
        windows=(_window(0, 10, "-1", None), _window(10, 30, "0.2", None), _window(30, 180, "0.7", None)),
    )
    assert result["cost"] == "-0.1" and result["grid_kwh"] == "0.5" and result["pv_kwh"] == "0"
    assert result["evaluated"] == 6


def test_net_constraints_apply_at_all_times_and_include_base_load():
    assert _plan(export_limit_kw=0)["reason"] == "infeasible"
    forced = _plan(export_limit_kw="1")
    assert forced["evaluated"] == 1 and forced["pv_kwh"] == "1"
    assert _plan(import_limit_kw=0)["reason"] == "infeasible"
    assert _plan(max_load_kw="1.9")["reason"] == "infeasible"
    assert _plan(base=(1, 10, 1))["reason"] == "infeasible"


def test_no_fabricated_forecasts_or_prices():
    assert _plan(solar=(None, 3, 0))["reason"] == "forecast_gap"
    missing = _plan(windows=(_window(0, 180, "0.5", None),))
    assert missing["reason"] == "export_price_gap" and missing["status"] == "fallback"
    assert not missing["optimal"] and missing["validated"] and missing["evaluated"] == 2
    unpriced = _plan(windows=(_window(0, 180, None, "0.5"),))
    assert unpriced["evaluated"] == 1 and unpriced["savings"] is None
    assert all(item["objective"] != "earliest" for item in unpriced["alternatives"])
    assert _plan(solar=(0, 0, 0), windows=(_window(0, 180, None, "1"),))["reason"] == "import_price_gap"
    args = _inputs()
    with pytest.raises(ValueError):
        load_schedule.schedule_loads(**{**args, "pv": replace(args["pv"], configuration_revision="old")})
    with pytest.raises(ValueError):
        load_schedule.schedule_loads(**{**args, "prices": replace(args["prices"], published_at=NOW + HOUR)})


def test_budget_incumbents_are_checked_and_never_reported_optimal():
    with patch.object(load_schedule, "_MAX_NODES", 6):
        incumbent = _plan()
        assert incumbent["status"] == "fallback" and incumbent["reason"] == "search_limit"
        assert incumbent["validated"] and incumbent["runs"] and not incumbent["optimal"]
        with patch.object(load_schedule, "validate_assignment", return_value=False):
            rejected = _plan()
            assert rejected["reason"] == "validation_failed" and not rejected["runs"]
    with patch.object(load_schedule, "_MAX_SECONDS", 0):
        declined = _plan()
        assert declined["reason"] == "deadline" and not declined["validated"] and not declined["runs"]


def test_malformed_or_unauthorized_requests_are_rejected():
    wrong_loads = (
        {"id": "../one"}, {"name": ""}, {"power_kw": "3.001"}, {"allowed": [[0, 61]]},
        {"forbidden": [[0, 60]] * 25}, {"interruptible": 1}, {"priority": False}, {"service": "switch.turn_on"},
        {"duration_minutes": 0}, {"daily_kwh": "NaN"}, {"min_down_minutes": -1},
    )
    wrong_settings = (
        {"step_minutes": 20}, {"horizon_hours": True}, {"loads": [_load(), _load()]}, {"loads": []},
        {"loads": [_load(str(i)) for i in range(9)]}, {"objective": "unknown"}, {"objective": []},
        {"objective": {}}, {"weights": {}},
        {"weights": dict.fromkeys(_settings()["weights"], 0), "objective": "balanced"},
        {"import_limit_kw": True}, {"max_load_kw": "Infinity"}, {"entity_id": "switch.one"},
    )
    for settings in (*wrong_settings, *({"loads": [_load(**row)]} for row in wrong_loads)):
        with pytest.raises(ValueError):
            load_schedule.validate_settings(_settings(**settings))


def test_independent_external_assignment_validator_rejects_bad_solver_output():
    request = load_schedule.parse_load_settings(_settings(
        loads=[_load(earliest_minute=60, forbidden=[[120, 180]])], max_load_kw=2,
    ))
    pv = (Decimal(0),) * 3
    base = (Decimal(1),) * 3
    assert load_schedule.validate_assignment(request, ((1,),), pv, base)
    for wrong in ((), ((0,),), ((2,),), ((True,),), ((1.0,),), ((-1,),), ((1, 1),), ((99,),)):
        assert not load_schedule.validate_assignment(request, wrong, pv, base)
    for bad_series in ((Decimal("NaN"),) * 3, (Decimal(-1),) * 3, base[:-1], (Decimal("1.00001"),) * 3):
        assert not load_schedule.validate_assignment(request, ((1,),), pv, bad_series)
