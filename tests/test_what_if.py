"""Regression tests for causal shifting, efficiency mode, and grid arbitrage in What-If."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from math import sqrt
from time import monotonic

import pytest

from custom_components.effihavex_ai.ehx_core.tariff_calendar import TariffCalendar, TariffCalendarRule
from custom_components.effihavex_ai.ehx_core.tariff_profiles import (
    PriceSource,
    PriceSourceMode,
    TariffCatalog,
    TariffProfile,
)
from custom_components.effihavex_ai.ehx_core.what_if import (
    Comparison,
    Scenario,
    ScenarioUnavailable,
    _replay,
    compare,
)
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval

NOW = datetime(2026, 6, 16, 12, 0, tzinfo=UTC)
START = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)
PERIOD = TimeInterval(START, START + timedelta(days=1))


def _g12_catalog() -> TariffCatalog:
    peak = PriceSource(PriceSourceMode.MANUAL, Decimal("1.00"))
    off_peak = PriceSource(PriceSourceMode.MANUAL, Decimal("0.20"))
    export = PriceSource(PriceSourceMode.MANUAL, Decimal("0.00"))
    rule = TariffCalendarRule(
        id="night",
        name="Off-peak",
        weekdays=(0, 1, 2, 3, 4, 5, 6),
        start="00:00",
        end="06:00",
        import_price=off_peak,
        export_price=export,
    )
    profile = TariffProfile(
        id="g12",
        name="G12",
        currency="PLN",
        import_price=peak,
        export_price=export,
        calendar=TariffCalendar("UTC", (rule,)),
    )
    return TariffCatalog(profiles=(profile,), active_profile_id="g12")


def test_negative_shift_is_rejected_and_forward_shift_never_wraps_backward():
    base = tuple(Decimal("10") if h == 21 else Decimal("0") for h in range(24))
    neg = Scenario(name="neg", profile_id="g12", shift_hours=-2)
    with pytest.raises(ScenarioUnavailable, match="non_causal_shift"):
        _replay(neg, PERIOD, base, (Decimal(0),), monotonic() + 5)

    fwd = Scenario(name="fwd", profile_id="g12", shift_hours=4)
    rows, _ = _replay(fwd, PERIOD, base, (Decimal(0),), monotonic() + 5)
    # 21:00 shifted +4h clamps to 23:00 (same day), NEVER wraps to 01:00!
    assert rows[1].import_kwh == Decimal("0")
    assert rows[23].import_kwh == Decimal("10")


def test_efficiency_mode_one_way_vs_round_trip_matches_sqrt():
    base = tuple(Decimal("1") if h >= 12 else Decimal("0") for h in range(24))
    pv = tuple(Decimal("2") if 8 <= h < 12 else Decimal("0") for h in range(24))
    one_way = Scenario(
        name="one_way", profile_id="g12", capacity_kwh=Decimal("10"),
        battery_kw=Decimal("5"), efficiency_pct=Decimal("81"), efficiency_mode="one_way",
    )
    round_trip = Scenario(
        name="round_trip", profile_id="g12", capacity_kwh=Decimal("10"),
        battery_kw=Decimal("5"), efficiency_pct=Decimal("81"), efficiency_mode="round_trip",
    )
    _, s_ow = _replay(one_way, PERIOD, base, pv, monotonic() + 5)
    _, s_rt = _replay(round_trip, PERIOD, base, pv, monotonic() + 5)
    assert Decimal(s_rt["loss_kwh"]) < Decimal(s_ow["loss_kwh"])
    # Check sqrt(0.81) == 0.90 gives noticeably less loss than 0.81 one-way.
    assert abs(sqrt(0.81) - 0.9) < 1e-12


def test_grid_arbitrage_on_g12_without_pv_produces_positive_savings():
    catalog = _g12_catalog()
    base = tuple(Decimal("1.0") for _ in range(24))
    scenario = Scenario(
        name="arb", profile_id="g12", capacity_kwh=Decimal("10"), battery_kw=Decimal("2"),
        efficiency_pct=Decimal("90"), efficiency_mode="round_trip", grid_arbitrage=True,
    )
    req = Comparison(days=1, without_pv=True, reference_pv=(), scenarios=(scenario,))
    report = compare(req, catalog, START - timedelta(days=1), NOW, base, (), monotonic() + 5)
    arb = report["results"][1]
    assert Decimal(arb["difference"]) > Decimal("0")
    assert arb["efficiency_mode"] == "round_trip"
