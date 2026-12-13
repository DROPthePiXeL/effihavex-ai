from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from custom_components.effihavex_ai.ehx_core.tariff_forecast import (
    ForecastBlocker, ForecastRateGap, ForecastStatus, compile_tariff_forecast,
)
from custom_components.effihavex_ai.ehx_core.tariff_profiles import TariffCatalog
from custom_components.effihavex_ai.ehx_core.tariffs import GridEnergy, SettlementRule, project_cost, settle
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval


_EXPORT_PRICE = {"mode": "entity", "entity_id": "sensor.sale_price"}


def _instant(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


def _manual(amount: str) -> dict[str, str]:
    return {"mode": "manual", "value": amount}


def _rule(**fields):
    return {
        "id": "special", "name": "Special", "weekdays": [0], "start": "06:00", "end": "07:00",
        "import_price": _manual("-0.15"), **fields,
    }


def _catalog(*rules, import_price=None, export_price=None) -> TariffCatalog:
    profile = {
        "id": "grid", "name": "Grid", "currency": "PLN",
        "import_price": import_price if import_price is not None else _manual("0.60"),
        "export_price": export_price if export_price is not None else _manual("0.20"),
    }
    if rules:
        profile["calendar"] = {"time_zone": "Europe/Warsaw", "rules": list(rules)}
    return TariffCatalog.from_dict({"active_profile_id": "grid", "profiles": [profile]})


def test_calendar_vintage_is_usable_by_settlement_and_cost_projection():
    catalog = _catalog(_rule())
    available = _instant("2026-12-13T23:00:00")
    start = _instant("2026-12-14T04:45:00")
    end = _instant("2026-12-14T05:15:00")
    interval = TimeInterval(start, end)
    forecast = compile_tariff_forecast(catalog, interval, published_at=available, as_of=start)

    assert forecast.status is ForecastStatus.COMPLETE
    schedule = forecast.as_schedule()
    assert schedule is not None
    assert schedule.revision == catalog.revision
    assert schedule.published_at == available
    assert schedule.source == "manual_tariff_profile"
    split = _instant("2026-12-14T05:00:00")
    intervals = (TimeInterval(start, split), TimeInterval(split, end))
    assert tuple(window.interval for window in schedule.windows) == intervals
    assert tuple(window.import_rate for window in schedule.windows) == (Decimal("0.60"), Decimal("-0.15"))
    assert all(window.export_rate == Decimal("0.20") for window in schedule.windows)
    with pytest.raises(ValueError, match="unavailable"):
        schedule.rate_for(intervals[0], as_of=available - timedelta(seconds=1))
    with pytest.raises(ValueError, match="single tariff window"):
        schedule.rate_for(interval, as_of=start)

    rows = (GridEnergy(intervals[0], "2.5", "0.25"), GridEnergy(intervals[1], "1.25", "0.5"))
    rule = SettlementRule("billing", "revision", interval, "PLN", fixed_charge=Decimal("1.25"))
    bill = settle(schedule, rule, interval, rows, as_of=start)
    # 2.5 × 0.60 + 1.25 × -0.15 minus the two export credits plus 1.25 fixed.
    assert bill.import_cost == Decimal("1.3125")
    assert bill.export_credit == Decimal("0.15")
    assert bill.unrounded_total == Decimal("2.4125")
    assert bill.amount_due == Decimal("2.41")
    assert project_cost(schedule, rule, interval, intervals, as_of=start).evaluate(rows) == bill.unrounded_total


def test_missing_directions_stay_visible_without_a_settlement_schedule():
    catalog = _catalog(
        _rule(import_price={"mode": "unconfigured"}, export_price=_EXPORT_PRICE), export_price=_manual("0"),
    )
    start = _instant("2026-12-14T04:00:00")
    interval = TimeInterval(start, start + timedelta(hours=3))
    forecast = compile_tariff_forecast(catalog, interval, published_at=start, as_of=start)
    assert forecast.status is ForecastStatus.PARTIAL
    assert forecast.as_schedule() is None
    before, during, after = forecast.windows
    assert before.export_rate == after.export_rate == Decimal(0)
    assert before.export_reason is after.export_reason is None
    assert during.rule_id == "special" and during.rule_name == "Special"
    assert during.import_rate is during.export_rate is None
    assert during.import_reason is ForecastRateGap.PRICE_UNCONFIGURED
    assert during.export_reason is ForecastRateGap.ENTITY_VALIDITY_UNVERIFIED
    assert forecast.as_dict()["windows"] == [
        {"start": "2026-12-14T04:00:00+00:00", "end": "2026-12-14T05:00:00+00:00",
         "import_rate": "0.60", "export_rate": "0", "import_reason": None, "export_reason": None,
         "rule_id": None, "rule_name": None},
        {"start": "2026-12-14T05:00:00+00:00", "end": "2026-12-14T06:00:00+00:00",
         "import_rate": None, "export_rate": None, "import_reason": "price_unconfigured",
         "export_reason": "entity_validity_unverified", "rule_id": "special", "rule_name": "Special"},
        {"start": "2026-12-14T06:00:00+00:00", "end": "2026-12-14T07:00:00+00:00",
         "import_rate": "0.60", "export_rate": "0", "import_reason": None, "export_reason": None,
         "rule_id": None, "rule_name": None},
    ]


def test_entity_only_horizon_exposes_gaps_and_no_manual_rates():
    start = _instant("2026-12-14T04:00:00")
    interval = TimeInterval(start, start + timedelta(hours=1))
    catalog = _catalog(import_price=_EXPORT_PRICE, export_price={"mode": "unconfigured"})
    forecast = compile_tariff_forecast(catalog, interval, published_at=start, as_of=start)
    assert forecast.status is ForecastStatus.UNAVAILABLE
    assert forecast.blocker is ForecastBlocker.NO_MANUAL_RATES
    assert len(forecast.windows) == 1
    assert forecast.windows[0].import_reason is ForecastRateGap.ENTITY_VALIDITY_UNVERIFIED
    assert forecast.windows[0].export_reason is ForecastRateGap.PRICE_UNCONFIGURED
    assert "sensor.sale_price" not in repr(forecast.as_dict())


@pytest.mark.parametrize("published_delta, blocker", [
    (None, ForecastBlocker.PUBLICATION_MISSING),
    (timedelta(microseconds=1), ForecastBlocker.PUBLICATION_IN_FUTURE),
])
def test_unpublished_catalog_does_not_expose_rates(published_delta, blocker):
    start = _instant("2026-12-14T04:00:00")
    publication = start + published_delta if published_delta is not None else None
    forecast = compile_tariff_forecast(
        _catalog(), TimeInterval(start + timedelta(hours=1), start + timedelta(hours=2)),
        published_at=publication, as_of=start,
    )
    assert forecast.profile_id == "grid"
    assert forecast.blocker is blocker
    assert forecast.status is ForecastStatus.UNAVAILABLE
    assert forecast.as_schedule() is None
    assert forecast.windows == ()


def test_no_active_profile_does_not_expose_rates():
    start = _instant("2026-12-14T04:00:00")
    forecast = compile_tariff_forecast(
        TariffCatalog(), TimeInterval(start, start + timedelta(hours=1)), published_at=None, as_of=start,
    )
    assert forecast.blocker is ForecastBlocker.NO_ACTIVE_PROFILE
    assert forecast.status is ForecastStatus.UNAVAILABLE
    assert forecast.windows == ()


def test_forecast_clips_small_end_segments_and_bounds_its_utc_horizon():
    offset = timezone(timedelta(hours=1))
    start = datetime(2026, 12, 14, 5, 59, 59, tzinfo=offset)
    end = start + timedelta(seconds=2)
    catalog = _catalog(_rule())
    forecast = compile_tariff_forecast(catalog, TimeInterval(start, end), published_at=start, as_of=start)
    assert forecast.interval.start == _instant("2026-12-14T04:59:59")
    assert forecast.as_of.tzinfo is UTC
    assert forecast.published_at.tzinfo is UTC
    assert forecast.windows[0].interval.end == _instant("2026-12-14T05:00:00")
    assert forecast.windows[1].interval.end == _instant("2026-12-14T05:00:01")
    for stop, as_of in ((start + timedelta(hours=49), start), (end, start + timedelta(microseconds=1))):
        with pytest.raises(ValueError, match="future interval"):
            compile_tariff_forecast(catalog, TimeInterval(start, stop), published_at=start, as_of=as_of)


def test_repeated_local_clock_becomes_disjoint_utc_windows():
    start = _instant("2026-10-25T00:00:00")
    interval = TimeInterval(start, start + timedelta(hours=2))
    catalog = _catalog(_rule(weekdays=[6], start="02:15", end="02:45"))
    forecast = compile_tariff_forecast(catalog, interval, published_at=start, as_of=start)

    assert [window.rule_id for window in forecast.windows] == [None, "special", None, "special", None]
    assert [window.interval.end for window in forecast.windows] == [
        _instant(f"2026-10-25T{clock}:00") for clock in ("00:15", "00:45", "01:15", "01:45", "02:00")
    ]
    assert forecast.as_schedule() is not None


def test_wholly_skipped_spring_rule_does_not_create_a_price_window():
    start = _instant("2026-03-29T00:00:00")
    interval = TimeInterval(start, start + timedelta(hours=2))
    catalog = _catalog(_rule(weekdays=[6], start="02:15", end="02:45"))
    forecast = compile_tariff_forecast(catalog, interval, published_at=start, as_of=start)
    assert len(forecast.windows) == 1
    assert forecast.windows[0].rule_id is None
    assert forecast.windows[0].interval == interval
