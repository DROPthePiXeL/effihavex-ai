"""Regression tests for solar daylight masking and PV forecast physical bounds."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from custom_components.effihavex_ai.ehx_core.engineering import Quantity, Unit
from custom_components.effihavex_ai.ehx_core.forecast_baseline import (
    ForecastRequest,
    HistoricalPoint,
    issue_forecast,
)
from custom_components.effihavex_ai.ehx_core.forecast_wire import BaselineModel, ForecastTarget
from custom_components.effihavex_ai.ehx_core.solar import (
    SolarSite,
    interval_has_daylight,
    solar_elevation_deg,
)
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval

HOUR = timedelta(hours=1)
WARSAW = ZoneInfo("Europe/Warsaw")
WARSAW_SITE = SolarSite(52.2297, 21.0122)
TROMSO_SITE = SolarSite(69.6492, 18.9553)


def _point(start: datetime, kw: Decimal | int | str) -> HistoricalPoint:
    return HistoricalPoint(
        f"pv-{start.isoformat()}",
        "pv",
        TimeInterval(start, start + HOUR),
        Quantity(Decimal(str(kw)), Unit.KW),
        start + HOUR,
        "test",
    )


def _pv_history(issued: datetime, *, days: int = 5, sunny_spike: bool = False) -> list[HistoricalPoint]:
    points = []
    for d in range(days, 0, -1):
        day = issued - timedelta(days=d)
        for h in range(24):
            start = day.replace(minute=0, second=0, microsecond=0) + h * HOUR
            if start >= issued:
                continue
            local_hour = start.astimezone(WARSAW).hour
            if 9 <= local_hour <= 15:
                val = Decimal("3.0") if (sunny_spike and d == 1) else Decimal("1.0")
            else:
                val = Decimal("0")
            points.append(_point(start, val))
    return points


def test_solar_site_validation_and_seasonal_daylight():
    with pytest.raises(ValueError):
        SolarSite(91, 0)
    with pytest.raises(ValueError):
        SolarSite(0, float("nan"))
    # Summer noon in Warsaw is high; winter midnight is well below horizon.
    assert solar_elevation_deg(WARSAW_SITE, datetime(2026, 6, 21, 10, 40, tzinfo=UTC)) > 55.0
    assert solar_elevation_deg(WARSAW_SITE, datetime(2026, 12, 21, 23, 0, tzinfo=UTC)) < -50.0
    # Winter daylight in Warsaw is strictly shorter than summer.
    summer_day = datetime(2026, 6, 21, 0, tzinfo=UTC)
    summer_hours = sum(
        interval_has_daylight(WARSAW_SITE, TimeInterval(summer_day + h * HOUR, summer_day + (h + 1) * HOUR))
        for h in range(24)
    )
    winter_day = datetime(2026, 12, 21, 0, tzinfo=UTC)
    winter_hours = sum(
        interval_has_daylight(WARSAW_SITE, TimeInterval(winter_day + h * HOUR, winter_day + (h + 1) * HOUR))
        for h in range(24)
    )
    assert summer_hours > winter_hours + 6


def test_polar_night_and_midnight_sun():
    assert not interval_has_daylight(
        TROMSO_SITE,
        TimeInterval(datetime(2026, 12, 21, 11, tzinfo=UTC), datetime(2026, 12, 21, 12, tzinfo=UTC)),
    )
    assert interval_has_daylight(
        TROMSO_SITE,
        TimeInterval(datetime(2026, 6, 21, 23, tzinfo=UTC), datetime(2026, 6, 22, 0, tzinfo=UTC)),
    )


def test_seasonal_ewma_never_forecasts_nighttime_pv_with_solar_site():
    # Issue right after a sunny afternoon spike in late autumn.
    issued = datetime(2026, 11, 10, 16, 0, tzinfo=UTC)
    intervals = tuple(TimeInterval(issued + i * HOUR, issued + (i + 1) * HOUR) for i in range(12))
    history = _pv_history(issued, days=5, sunny_spike=True)
    # Add recent sunny afternoon hours right before issuance.
    for h in (11, 12, 13, 14, 15):
        history = [p for p in history if p.interval.start != datetime(2026, 11, 10, h, tzinfo=UTC)]
        history.append(_point(datetime(2026, 11, 10, h, tzinfo=UTC), Decimal("6.0")))

    request = ForecastRequest(
        "pv", ForecastTarget.PV, issued, intervals, "rev", "inp",
        default=Quantity(0, Unit.KW), zone=WARSAW, solar_site=WARSAW_SITE,
    )
    snapshot = issue_forecast(request, history, model=BaselineModel.SEASONAL_EWMA)
    for point in snapshot.points:
        assert point.p50.value >= 0
        if not interval_has_daylight(WARSAW_SITE, point.interval):
            assert point.p50.value == Decimal(0)
            assert point.p10.value == Decimal(0)
            assert point.p90.value == Decimal(0)
            assert point.method == "solar_night_mask"


def test_missing_solar_metadata_prevents_zero_profile_midnight_leaks():
    issued = datetime(2026, 11, 10, 16, 0, tzinfo=UTC)
    intervals = tuple(TimeInterval(issued + i * HOUR, issued + (i + 1) * HOUR) for i in range(12))
    history = _pv_history(issued, days=5, sunny_spike=True)
    for h in (11, 12, 13, 14, 15):
        history = [p for p in history if p.interval.start != datetime(2026, 11, 10, h, tzinfo=UTC)]
        history.append(_point(datetime(2026, 11, 10, h, tzinfo=UTC), Decimal("6.0")))

    request = ForecastRequest(
        "pv", ForecastTarget.PV, issued, intervals, "rev", "inp",
        default=Quantity(0, Unit.KW), zone=WARSAW, solar_site=None,
    )
    snapshot = issue_forecast(request, history, model=BaselineModel.SEASONAL_EWMA)
    for point in snapshot.points:
        local_hour = point.interval.start.astimezone(WARSAW).hour
        if local_hour >= 20 or local_hour <= 4:
            assert point.p50.value == Decimal(0)
            assert point.p90.value == Decimal(0)


def test_dst_fall_back_pv_mask_is_utc_accurate():
    issued = datetime(2026, 10, 25, 0, 0, tzinfo=UTC)
    intervals = tuple(TimeInterval(issued + i * HOUR, issued + (i + 1) * HOUR) for i in range(4))
    request = ForecastRequest(
        "pv", ForecastTarget.PV, issued, intervals, "rev", "inp",
        default=Quantity(0, Unit.KW), zone=WARSAW, solar_site=WARSAW_SITE,
    )
    snapshot = issue_forecast(request, (), model=BaselineModel.SEASONAL_EWMA)
    assert all(p.p50.value == Decimal(0) and p.method == "solar_night_mask" for p in snapshot.points)
    assert [p.interval.start.astimezone(WARSAW).fold for p in snapshot.points[:3]] == [0, 1, 0]


def test_cloudy_daytime_zero_history_stays_distinct_from_night_mask():
    issued = datetime(2026, 6, 21, 8, 0, tzinfo=UTC)
    intervals = (TimeInterval(issued + 2 * HOUR, issued + 3 * HOUR),)
    history = tuple(_point(issued - timedelta(days=d) + 2 * HOUR, Decimal(0)) for d in range(1, 5))
    request = ForecastRequest(
        "pv", ForecastTarget.PV, issued, intervals, "rev", "inp",
        default=Quantity(0, Unit.KW), zone=WARSAW, solar_site=WARSAW_SITE,
    )
    snapshot = issue_forecast(request, history, model=BaselineModel.SEASONAL)
    assert snapshot.points[0].method != "solar_night_mask"
    assert snapshot.points[0].p50.value == Decimal(0)
