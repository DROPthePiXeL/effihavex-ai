"""Tests for WP8.1 runtime builders, Polish market presets, What-If billing, and dynamic tariffs."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from time import monotonic

import pytest

from custom_components.effihavex_ai.ehx_core.polish_market import (
    IntervalFlow,
    NetBillingPolicy,
    PolishTariffComponents,
    ProsumerRegime,
    settle_polish_net_billing,
)
from custom_components.effihavex_ai.ehx_core.tariff_forecast import (
    ForecastRateGap,
    compile_dynamic_tariff_forecast,
)
from custom_components.effihavex_ai.ehx_core.tariff_profiles import (
    PriceSource,
    PriceSourceMode,
    TariffCatalog,
    TariffProfile,
)
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval
from custom_components.effihavex_ai.ehx_core.what_if import Comparison, Scenario, compare
from custom_components.effihavex_ai.intelligence_runtime import (
    build_battery_health_report,
    build_device_profiles_report,
    build_meter_intelligence_report,
    build_thermal_intelligence_report,
)


def test_polish_net_billing_presets_and_vat_rules():
    rce = NetBillingPolicy.poland_rce_2024()
    rcem = NetBillingPolicy.poland_rcem_legacy()
    assert rce.regime is ProsumerRegime.RCE_HOURLY
    assert rce.deposit_multiplier == Decimal("1.23")
    assert rce.max_refund_fraction == Decimal("0.30")
    assert rce.deposit_expiry_months == 12
    assert rce.zero_export_value_on_negative_price is True

    assert rcem.regime is ProsumerRegime.RCEM_MONTHLY
    assert rcem.max_refund_fraction == Decimal("0.20")
    assert rcem.deposit_multiplier == Decimal("1.23")

    tariff = PolishTariffComponents(
        import_commodity_pln_per_kwh=Decimal("0.50"),
        variable_distribution_pln_per_kwh=Decimal("0.25"),
        capacity_charge_pln_per_kwh=Decimal("0.05"),
        excise_pln_per_kwh=Decimal("0.005"),
        fixed_monthly_pln=Decimal("20.00"),
        export_rce_pln_per_kwh=Decimal("0.40"),
    )
    neg_tariff = PolishTariffComponents(
        import_commodity_pln_per_kwh=Decimal("0.50"),
        variable_distribution_pln_per_kwh=Decimal("0.25"),
        capacity_charge_pln_per_kwh=Decimal("0.05"),
        excise_pln_per_kwh=Decimal("0.005"),
        fixed_monthly_pln=Decimal("20.00"),
        export_rce_pln_per_kwh=Decimal("-0.10"),
    )
    breakdown = settle_polish_net_billing(
        (
            IntervalFlow(date(2026, 6, 15), Decimal("100"), Decimal("100"), tariff),
            IntervalFlow(date(2026, 6, 16), Decimal("0"), Decimal("50"), neg_tariff),
        ),
        rce,
    )
    # Deposit covers commodity only; distribution, capacity, and fixed remain payable.
    assert breakdown.export_valuation_pln == Decimal("49.20")
    assert breakdown.deposit_applied_pln == Decimal("49.20")
    assert breakdown.payable_invoice_pln > Decimal("0")


def test_compile_dynamic_tariff_forecast_and_gaps():
    start = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)
    windows = (
        (TimeInterval(start, start + timedelta(hours=1)), Decimal("0.50"), Decimal("0.20")),
        (TimeInterval(start + timedelta(hours=1), start + timedelta(hours=2)), None, None),
        (TimeInterval(start + timedelta(hours=2), start + timedelta(hours=3)), Decimal("0.90"), Decimal("0.10")),
    )
    forecast = compile_dynamic_tariff_forecast(
        profile_id="dynamic_rce",
        currency="PLN",
        revision="rev-1",
        published_at=start - timedelta(hours=1),
        as_of=start,
        windows=windows,
    )
    assert len(forecast.windows) == 3
    assert forecast.windows[0].import_rate == Decimal("0.50")
    assert forecast.windows[1].import_rate is None
    assert forecast.windows[1].import_reason is ForecastRateGap.PRICE_UNCONFIGURED
    assert forecast.windows[2].export_rate == Decimal("0.10")


def test_what_if_polish_net_billing_and_battery_wear_cost():
    start = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)
    profile = TariffProfile(
        id="pln_flat",
        name="PLN Flat",
        currency="PLN",
        max_age_seconds=3600,
        import_price=PriceSource(PriceSourceMode.MANUAL, value=Decimal("0.90")),
        export_price=PriceSource(PriceSourceMode.MANUAL, value=Decimal("0.25")),
    )
    catalog = TariffCatalog(active_profile_id="pln_flat", profiles=(profile,))
    base = tuple(Decimal("1.0") for _ in range(24))
    pv = tuple(Decimal("3.0") if 8 <= i <= 15 else Decimal("0") for i in range(24))
    req = Comparison(
        days=1,
        without_pv=False,
        reference_pv=(),
        scenarios=(
            Scenario(
                name="battery_wear_rce",
                profile_id="pln_flat",
                capacity_kwh=Decimal("10"),
                battery_kw=Decimal("5"),
                efficiency_pct=Decimal("90"),
                efficiency_mode="one_way",
                polish_net_billing="rce_2024",
                battery_wear_pln_per_kwh=Decimal("0.15"),
            ),
        ),
    )
    report = compare(req, catalog, start - timedelta(hours=1), start + timedelta(hours=24), base, pv, monotonic() + 10.0)
    by_name = {row["name"]: row for row in report["results"]}
    assert Decimal(by_name["battery_wear_rce"]["throughput_kwh"]) > Decimal("0")
    assert Decimal(by_name["battery_wear_rce"]["wear_cost"]) > Decimal("0")
    assert by_name["battery_wear_rce"]["polish_net_billing"]["regime"] == "rce_hourly"


def test_intelligence_runtime_builders_are_honest():
    bh_empty = build_battery_health_report(capacity_kwh=0.0)
    assert bh_empty["status"] == "not_configured"
    assert bh_empty["soh_source"] == "unavailable"
    assert bh_empty["soh_percent"] is None

    bh_est = build_battery_health_report(capacity_kwh=16.0, charge_throughput_kwh=160.0, discharge_throughput_kwh=150.0)
    assert bh_est["status"] == "ready"
    assert bh_est["soh_source"] == "model_estimated"
    assert bh_est["cycle_economical"] in (True, False)

    mi = build_meter_intelligence_report(
        monitoring={"status": "ready", "grid_source_type": "split", "data_quality": {"score": 92, "reasons": []}},
        phase_kw=(1.0, 2.0, 1.5),
        reported_total_kw=4.5,
    )
    assert mi["data_quality_score"] == 92
    assert mi["three_phase"]["sum_kw"] == pytest.approx(4.5)

    ti = build_thermal_intelligence_report(outdoor_temp_c=0.0, indoor_setpoint_c=21.0)
    assert ti["status"] == "ready"
    assert ti["physical_control_supported"] is False
    assert ti["estimated_heat_demand_kw"] > 0

    dp = build_device_profiles_report()
    assert dp["hardware_verified_count"] == 0
    assert dp["reference_installations"] == []
    dp_lab = build_device_profiles_report(include_lab_fixtures=True)
    assert len(dp_lab["reference_installations"]) == 2
