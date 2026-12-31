"""Independent meter differences and boundary cases for the hourly load comparison."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext

import pytest

from custom_components.effihavex_ai.ehx_core.engineering import Quantity, Unit
from custom_components.effihavex_ai.ehx_core.flexible_plan import (
    compare_starts, compare_tariff_only_starts,
)
from custom_components.effihavex_ai.ehx_core.forecasts import ForecastPoint, ForecastSnapshot
from custom_components.effihavex_ai.ehx_core.tariff_forecast import (
    ForecastPriceWindow, ForecastRateGap, TariffForecast, compile_tariff_forecast,
)
from custom_components.effihavex_ai.ehx_core.tariff_profiles import TariffCatalog
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval


_START = datetime(2026, 10, 25, tzinfo=UTC)
_NOW = _START - timedelta(minutes=25)
_HOUR = timedelta(hours=1)
_MINUTE = timedelta(minutes=1)


def _issue(role, values):
    return ForecastSnapshot(
        role, f"recorder:{role}", _NOW, "source-revision", "recorder_hourly_mean",
        tuple(ForecastPoint(
            TimeInterval(_START + i * _HOUR, _START + (i + 1) * _HOUR), Quantity(value, Unit.KW),
            method="daily_profile", sample_count=3,
        ) for i, value in enumerate(values) if value is not None),
    )


def _window(begin, end, buy="0.6", sell="0.2"):
    return ForecastPriceWindow(
        TimeInterval(_START + begin * _MINUTE, _START + end * _MINUTE),
        Decimal(buy) if buy is not None else None, Decimal(sell) if sell is not None else None,
        None if buy is not None else ForecastRateGap.ENTITY_VALIDITY_UNVERIFIED,
        None if sell is not None else ForecastRateGap.PRICE_UNCONFIGURED, None, None,
    )


def _inputs(solar=(0, 3, 5), base=(2, 2, 2), windows=None):
    horizon = len(solar)
    return dict(
        pv=_issue("pv", solar), base_load=_issue("base_load", base),
        prices=TariffForecast(
            TimeInterval(_START, _START + horizon * _HOUR), _NOW, _NOW - _HOUR, "r1", "grid", "PLN",
            tuple(windows) if windows is not None else (_window(0, horizon * 60),), None,
        ),
        as_of=_NOW, forecast_revision="source-revision", power_kw=Decimal("2"), duration_hours=1,
    )


def test_incremental_cost_includes_displaced_export_and_import():
    result = compare_starts(**_inputs())
    assert result["status"] == "ready" and result["valid_count"] == 3
    assert result["best_index"] == 2 and result["savings"] == "0.8"
    first, mixed, last = result["candidates"]
    assert first["cost"] == "1.2" and first["pv_kwh"] == "0"
    assert mixed == {
        "start": "2026-10-25T01:00:00+00:00", "end": "2026-10-25T02:00:00+00:00",
        "cost": "0.8", "pv_kwh": "1", "grid_kwh": "1", "reason": None,
    }
    assert last["cost"] == "0.4" and last["grid_kwh"] == "0"


def test_full_horizon_multihour_meter_reference_and_energy_conservation():
    solar = [Decimal((i * 3) % 7) for i in range(24)]
    base = [Decimal(i % 4) + Decimal("0.3") for i in range(24)]
    power = Decimal("2.7")
    buy = [Decimal(i % 5 - 1) / 5 for i in range(24)]
    sell = [Decimal(i % 3 - 1) / 10 for i in range(24)]
    prices = [_window(60 * i, 60 * (i + 1), buy[i], sell[i]) for i in range(24)]
    args = _inputs(solar, base, prices)
    args.update(power_kw=power, duration_hours=12)

    def bill(start):
        total = Decimal(0)
        for i in range(24):
            metered = base[i] - solar[i]
            if start is not None and start <= i < start + 12:
                metered += power
            total += metered * (buy[i] if metered >= 0 else sell[i])
        return total

    reference = [bill(i) - bill(None) for i in range(13)]
    with localcontext(prec=2):
        result = compare_starts(**args)
    assert result["valid_count"] == len(result["candidates"]) == 13
    assert result["best_index"] == reference.index(min(reference))
    assert Decimal(result["savings"]) == reference[0] - min(reference)
    for candidate, expected in zip(result["candidates"], reference, strict=True):
        assert Decimal(candidate["cost"]) == expected
        grid, pv = Decimal(candidate["grid_kwh"]), Decimal(candidate["pv_kwh"])
        assert grid >= 0 and pv >= 0 and grid + pv == 12 * power


def test_full_solar_run_cannot_create_negative_grid_energy_from_rounding():
    args = _inputs((5,) * 12, (0,) * 12)
    args.update(power_kw=Decimal("0." + "5" * 50), duration_hours=12)
    candidate, = compare_starts(**args)["candidates"]
    assert candidate["grid_kwh"] == "0"
    with localcontext(prec=60):
        assert Decimal(candidate["pv_kwh"]) == 12 * args["power_kw"]


def test_split_tariff_negative_prices_and_earliest_tie():
    inputs = _inputs((0, 0, 4), windows=[
        _window(0, 20, "0.7", None), _window(20, 60, "-0.5", None),
        _window(60, 120, "-0.1", None), _window(120, 180, None, "-0.05"),
    ])
    result = compare_starts(**inputs)
    # 2 kW at +0.7 for 1/3 hour and -0.5 for 2/3 hour equals 2 kWh at -0.1.
    assert [item["cost"] for item in result["candidates"]] == ["-0.2", "-0.2", "-0.1"]
    assert result["best_index"] == 0 and result["savings"] == "0"


def test_repeated_warsaw_hour_prices_both_folds_separately():
    catalog = TariffCatalog.from_dict({"active_profile_id": "grid", "profiles": [{
        "id": "grid", "name": "Grid", "currency": "PLN",
        "import_price": {"mode": "manual", "value": "1"},
        "export_price": {"mode": "entity", "entity_id": "sensor.sale"},
        "calendar": {"time_zone": "Europe/Warsaw", "rules": [{
            "id": "special", "name": "Special", "weekdays": [6], "start": "02:15", "end": "02:45",
            "import_price": {"mode": "manual", "value": "0"},
        }]},
    }]})
    args = _inputs((0, 0, 0))
    args["prices"] = compile_tariff_forecast(catalog, args["prices"].interval, published_at=_NOW, as_of=_NOW)
    result = compare_starts(**args)
    first, second, third = result["candidates"]
    assert first["start"] != second["start"] and first["end"] == second["start"]
    assert [first["cost"], second["cost"], third["cost"]] == ["1", "1", "2"]
    assert result["best_index"] == 0


def test_missing_forecast_blocks_each_overlapping_start_without_replacing_baseline():
    args = _inputs((0, None, 2, 3, 5), (1,) * 5)
    args["duration_hours"] = 2
    result = compare_starts(**args)
    assert result["status"] == "partial" and result["valid_count"] == 2
    assert result["best_index"] == 3 and result["savings"] is None
    for item in result["candidates"][:2]:
        assert item["reason"] == "forecast_gap"
        assert item["cost"] is item["grid_kwh"] is item["pv_kwh"] is None


def test_missing_rates_and_one_minute_tariff_hole_are_not_zero_prices():
    result = compare_starts(**_inputs(windows=[
        _window(0, 60, None), _window(60, 120, "1", None),
        _window(120, 152), _window(153, 180),
    ]))
    assert result["status"] == "unavailable" and result["valid_count"] == 0
    assert result["best_index"] is result["savings"] is None
    assert [item["reason"] for item in result["candidates"]] == [
        "import_price_gap", "export_price_gap", "tariff_gap",
    ]


def test_forecast_revision_issue_source_unit_and_sample_evidence():
    args = _inputs()
    pv, load = args["pv"], args["base_load"]
    point = pv.points[0]
    carried = replace(point, method="persistence", sample_count=1)
    allowed = replace(load, points=(carried,))
    assert compare_starts(**{**args, "base_load": allowed})["valid_count"] == 1
    for wrong in (
        replace(pv, issued_at=_NOW - _MINUTE), replace(pv, configuration_revision="old"),
        replace(pv, source="synthetic"), load, replace(pv, points=(carried,)),
        replace(pv, points=(replace(point, quantity=Quantity(-1, Unit.KW)),)),
        replace(pv, points=(replace(point, quantity=Quantity(1, Unit.KWH)),)),
        replace(pv, points=(replace(point, method="configured_default"),)),
        replace(pv, points=(replace(point, sample_count=2),)),
        replace(pv, points=(replace(point, interval=TimeInterval(_START, _START + _MINUTE)),)),
        replace(pv, points=(replace(point, interval=TimeInterval(_START + _MINUTE, _START + _MINUTE + _HOUR)),)),
    ):
        with pytest.raises(ValueError):
            compare_starts(**{**args, "pv": wrong})
    for stamp in (_NOW + _MINUTE, _START - _HOUR - _MINUTE):
        with pytest.raises(ValueError):
            compare_starts(**{**args, "pv": replace(pv, issued_at=stamp), "base_load": replace(load, issued_at=stamp)})


def test_invalid_horizon_load_and_tariff_rejected():
    args = _inputs()
    prices = args["prices"]
    for invalid in (
        replace(prices, published_at=_NOW + _MINUTE), replace(prices, as_of=_NOW + _MINUTE),
        replace(prices, published_at=None), replace(prices, windows=(_window(0, 61), _window(60, 90))),
        replace(prices, windows=(_window(0, 120, "NaN"),)),
        replace(prices, interval=TimeInterval(_START - _HOUR, _START + 3 * _HOUR)),
        replace(prices, interval=TimeInterval(_START, _START + 3 * _HOUR + _MINUTE)),
        replace(prices, interval=TimeInterval(_START, _START + 25 * _HOUR)),
    ):
        with pytest.raises(ValueError):
            compare_starts(**{**args, "prices": invalid})
    for field, invalid_values in (
        ("duration_hours", [True, 1.0, False, 0, 4, 13]),
        ("power_kw", [Decimal("-1"), Decimal(0), Decimal("Infinity"), Decimal("NaN"), Decimal("10000.1"), True]),
        ("as_of", [_NOW.replace(tzinfo=None), _START]),
    ):
        for value in invalid_values:
            with pytest.raises(ValueError):
                compare_starts(**{**args, field: value})


def test_tariff_only_mandatory_fixture_tie_midnight_and_missing_price():
    from custom_components.effihavex_ai.ehx_core.tariff_forecast import ForecastBlocker, TariffForecast

    # Mandatory fixture: 2 kW x 2 h = 4 kWh at rates 1.00 and 0.50 -> 4.00 vs 2.00 (diff 2.00).
    start = datetime(2026, 10, 24, 22, 0, tzinfo=UTC)  # crosses midnight in UTC
    prices = TariffForecast(
        interval=TimeInterval(start, start + 4 * _HOUR),
        as_of=start - _MINUTE,
        published_at=start - 10 * _MINUTE,
        revision="rev-1",
        profile_id="p1",
        currency="PLN",
        windows=(_window_at(start, 0, 120, "1.00"), _window_at(start, 120, 240, "0.50")),
        blocker=None,
    )
    res = compare_tariff_only_starts(
        prices=prices, as_of=start - _MINUTE, cycle_name="Laundry",
        hourly_kwh=(Decimal("2"), Decimal("2")),
        earliest_offset_hours=0, latest_end_offset_hours=4, reference_start_offset=0,
    )
    assert res["assumption"] == "grid_import_only" and res["fixed_fee_excluded"] is True
    assert res["total_kwh"] == "4"
    assert res["candidates"][0]["cost"] == "4"
    assert res["candidates"][1]["cost"] == "3"
    assert res["candidates"][1]["crosses_midnight"] is True
    assert res["candidates"][2]["cost"] == "2"
    assert res["best_index"] == 2 and res["reference_index"] == 0
    assert res["cost_delta"] == "2" and res["benefit_status"] == "savings_available"

    # Flat tariff tie -> explicit no_tariff_benefit.
    flat = replace(prices, windows=(_window_at(start, 0, 240, "0.80"),))
    tie = compare_tariff_only_starts(
        prices=flat, as_of=start - _MINUTE, cycle_name="Dishwasher",
        hourly_kwh=(Decimal("1.5"), Decimal("0.5")),
        earliest_offset_hours=0, latest_end_offset_hours=4,
    )
    assert tie["flat_tariff_tie"] is True and tie["benefit_status"] == "no_tariff_benefit"
    assert tie["cost_delta"] == "0" and tie["total_kwh"] == "2"

    # Missing price in reference window -> reference_unavailable & cost_delta is None (never fabricated!).
    gapped = replace(prices, windows=(_window_at(start, 0, 120, None), _window_at(start, 120, 240, "0.50")))
    gap_res = compare_tariff_only_starts(
        prices=gapped, as_of=start - _MINUTE, cycle_name="Dryer",
        hourly_kwh=(Decimal("2"), Decimal("2")),
        earliest_offset_hours=0, latest_end_offset_hours=4, reference_start_offset=0,
    )
    assert gap_res["status"] == "partial" and gap_res["best_index"] == 2
    assert gap_res["cost_delta"] is None and gap_res["benefit_status"] == "reference_unavailable"
    assert gap_res["candidates"][0]["reason"] == ForecastRateGap.ENTITY_VALIDITY_UNVERIFIED.value

    # Blocker without valid rates yields unavailable with zero valid windows (never falls back).
    blocked = replace(prices, blocker=ForecastBlocker.NO_ACTIVE_PROFILE, windows=())
    blocked_res = compare_tariff_only_starts(
        prices=blocked, as_of=start - _MINUTE, cycle_name="X",
        hourly_kwh=(Decimal("1"),), earliest_offset_hours=0, latest_end_offset_hours=4,
    )
    assert blocked_res["status"] == "unavailable" and blocked_res["valid_count"] == 0
    assert blocked_res["best_index"] is None and blocked_res["cost_delta"] is None


def _window_at(origin, start_m, end_m, rate):
    val = Decimal(rate) if rate is not None else None
    return ForecastPriceWindow(
        interval=TimeInterval(origin + timedelta(minutes=start_m), origin + timedelta(minutes=end_m)),
        import_rate=val,
        export_rate=None,
        import_reason=None if val is not None else ForecastRateGap.ENTITY_VALIDITY_UNVERIFIED,
        export_reason=ForecastRateGap.PRICE_UNCONFIGURED,
        rule_id=None,
        rule_name=None,
    )
