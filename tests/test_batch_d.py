"""Unit tests for Battery Health, Meter Intelligence, and Reference Device Profiles."""

from decimal import Decimal

import pytest

from custom_components.effihavex_ai.ehx_core.battery_health import (
    BatteryChemistry,
    BatteryHealthPolicy,
    SohSource,
    compute_battery_health,
    is_cycle_economical,
)
from custom_components.effihavex_ai.ehx_core.device_profiles import (
    BUILT_IN_PROFILES,
    CompatibilityLevel,
    REFERENCE_INSTALLATION_A,
    REFERENCE_INSTALLATION_B,
)
from custom_components.effihavex_ai.ehx_core.meter_intelligence import (
    ThreePhasePower,
    compute_data_quality_score,
)


def test_battery_health_distinguishes_soh_sources_and_wear_economics():
    policy = BatteryHealthPolicy(Decimal("16.0"), BatteryChemistry.LFP, Decimal("1000"), rated_cycles=4000)
    est = compute_battery_health(policy, charge_throughput_kwh=1600, discharge_throughput_kwh=1600, dod_samples_pct=[15, 45, 70, 85])
    assert est.equivalent_full_cycles == Decimal("100")
    assert est.soh_source is SohSource.MODEL_ESTIMATED
    assert est.dod_histogram == {"0_20": 1, "20_50": 1, "50_80": 1, "80_100": 1}

    bms = compute_battery_health(policy, charge_throughput_kwh=1600, discharge_throughput_kwh=1600, bms_soh_pct=96)
    assert bms.soh_source is SohSource.BMS_REPORTED

    unavail = compute_battery_health(policy, charge_throughput_kwh=0, discharge_throughput_kwh=0)
    assert unavail.soh_source is SohSource.UNAVAILABLE and unavail.soh_percent is None

    # Micro-cycling on tiny 0.05 PLN spread is uneconomical!
    assert not is_cycle_economical(
        charge_price_per_kwh=Decimal("0.40"), discharge_value_per_kwh=Decimal("0.45"),
        round_trip_efficiency=Decimal("0.85"), wear_cost_per_kwh_throughput=policy.wear_cost_per_kwh_throughput,
    )
    assert is_cycle_economical(
        charge_price_per_kwh=Decimal("0.20"), discharge_value_per_kwh=Decimal("1.00"),
        round_trip_efficiency=Decimal("0.85"), wear_cost_per_kwh_throughput=policy.wear_cost_per_kwh_throughput,
    )


def test_three_phase_meter_and_data_quality_score():
    p = ThreePhasePower(l1_kw=3.0, l2_kw=1.0, l3_kw=-0.5, reported_total_kw=3.5)
    assert p.sum_kw == pytest.approx(3.5)
    assert p.aggregate_discrepancy_kw() == pytest.approx(0.0)
    assert p.has_mixed_direction
    assert p.imbalance_percent > 50.0

    q = compute_data_quality_score(fresh_ratio=1.0, completeness_ratio=1.0, valid_ratio=1.0, coherence_ok=True)
    assert q.score == 100 and not q.reasons
    degraded = compute_data_quality_score(
        fresh_ratio=0.5, completeness_ratio=0.8, valid_ratio=1.0, coherence_ok=False, unit_mismatch=True, counter_resets=1,
    )
    assert degraded.score < 50 and "unit_mismatch" in degraded.reasons


def test_reference_installations_clip_dc_to_ac_without_claiming_hardware_verified():
    for profile in BUILT_IN_PROFILES.values():
        assert profile.compatibility is not CompatibilityLevel.HARDWARE_VERIFIED
    # Installation A: 6.05 kWp DC on 6.0 kW AC inverter
    assert REFERENCE_INSTALLATION_A.available_ac_pv_kw(6.05) == 6.0
    # Installation B: 10.8 kWp DC on Deye 8.0 kW AC inverter
    assert REFERENCE_INSTALLATION_B.available_ac_pv_kw(10.8) == 8.0
    assert BUILT_IN_PROFILES["deye_sun_8k_sg04lp3_eu"].clip_pv_ac_kw(10.8) == 8.0
