"""Tests for WP9 BMS/3-phase telemetry, capability suggestions, strategy selector, calibration, and N100 sanitizer."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
from pathlib import Path

import pytest

from custom_components.effihavex_ai.ehx_core.battery_health import BmsTelemetry, ValueProvenance
from custom_components.effihavex_ai.ehx_core.device_profiles import suggest_telemetry_mappings
from custom_components.effihavex_ai.ehx_core.forecast_weather import (
    assess_cold_start,
    rolling_origin_conformal_calibrate,
)
from custom_components.effihavex_ai.ehx_core.meter_intelligence import ThreePhaseTelemetry
from custom_components.effihavex_ai.ehx_core.n100_diagnostics import (
    RuntimeTelemetryCounters,
    sanitize_diagnostic_report,
)
from custom_components.effihavex_ai.ehx_core.solar import SolarSite
from custom_components.effihavex_ai.ehx_core.strategy_selector import (
    OptimizationStrategy,
    StrategyInputs,
    select_optimization_strategy,
)
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval
from tools.n100_soak_monitor import collect_sample, summarize_jsonl


def test_bms_telemetry_provenance_and_validation():
    t = BmsTelemetry(soc_pct=65.0, bms_soh_pct=98.0, voltage_v=52.1, temperature_c=23.5, cycle_count=42)
    d = t.as_dict()
    assert d["provenance"]["soc_pct"] == ValueProvenance.REPORTED.value
    assert d["provenance"]["voltage_v"] == ValueProvenance.MEASURED.value
    assert d["provenance"]["current_a"] == ValueProvenance.UNAVAILABLE.value
    assert d["values"]["current_a"] is None

    with pytest.raises(ValueError):
        BmsTelemetry(soc_pct=150.0)
    with pytest.raises(ValueError):
        BmsTelemetry(cycle_count=-1)


def test_three_phase_telemetry_and_apparent_power_warning():
    tp = ThreePhaseTelemetry(
        l1_kw=2.0, l2_kw=1.5, l3_kw=0.5,
        l1_v=230.0, l2_v=231.0, l3_v=229.0,
        l1_a=2.0, l2_a=7.0, l3_a=2.5,  # L1: 230*2 = 0.46 kVA < 2.0 kW -> warning!
        total_active_kw=4.0,
        imported_kwh=1200.5,
        exported_kwh=800.0,
    )
    out = tp.as_dict()
    assert out["power"]["sum_kw"] == pytest.approx(4.0)
    assert out["power"]["aggregate_discrepancy_kw"] == pytest.approx(0.0)
    assert "l1_active_exceeds_apparent_power" in out["apparent_power_warnings"]
    assert "algebraic" in out["billing_aggregation_note"]


def test_capability_based_telemetry_suggestions():
    candidates = [
        {"entity_id": "sensor.deye_l1_power", "name": "Deye L1 Power", "unit": "W", "device_class": "power"},
        {"entity_id": "sensor.deye_l2_voltage", "name": "Deye L2 Voltage", "unit": "V", "device_class": "voltage"},
        {"entity_id": "sensor.felicity_soh", "name": "Felicity Battery SOH", "unit": "%", "device_class": ""},
        {"entity_id": "sensor.felicity_temp", "name": "Felicity Battery Temp", "unit": "°C", "device_class": "temperature"},
        {"entity_id": "sensor.dtsu666_total_power", "name": "DTSU666 Total Active Power", "unit": "kW", "device_class": "power"},
    ]
    sug = suggest_telemetry_mappings(candidates)
    assert sug["l1_kw"][0]["entity_id"] == "sensor.deye_l1_power"
    assert "l2_kw" not in sug
    assert sug["l2_v"][0]["entity_id"] == "sensor.deye_l2_voltage"
    assert sug["bms_soh_pct"][0]["entity_id"] == "sensor.felicity_soh"
    assert sug["temperature_c"][0]["entity_id"] == "sensor.felicity_temp"
    assert sug["total_active_kw"][0]["entity_id"] == "sensor.dtsu666_total_power"


def test_strategy_selector_never_claims_proven_optimal():
    # Low data quality -> safe fallback
    s1 = select_optimization_strategy(StrategyInputs(10.0, 96, 1, 30, worker_available=True))
    assert s1.strategy is OptimizationStrategy.RULE_BASED_FALLBACK
    assert s1.proven_optimal_claimed is False

    # Worker unavailable with fresh validated plan -> reuse
    s2 = select_optimization_strategy(StrategyInputs(10.0, 96, 1, 90, worker_available=False, has_fresh_validated_plan=True))
    assert s2.strategy is OptimizationStrategy.REUSE_PREVIOUS_VALIDATED

    # Marginal savings -> skip MILP compute
    s3 = select_optimization_strategy(StrategyInputs(10.0, 96, 1, 90, worker_available=True, expected_savings_pln=0.05))
    assert s3.strategy is OptimizationStrategy.RULE_BASED_FALLBACK

    # Large horizon -> rolling MPC
    s4 = select_optimization_strategy(StrategyInputs(10.0, 288, 2, 95, worker_available=True, expected_savings_pln=2.50))
    assert s4.strategy is OptimizationStrategy.ROLLING_HORIZON_MPC
    assert s4.mpc_window_intervals == 96
    assert s4.proven_optimal_claimed is False

    # Normal problem -> time-limited MILP
    s5 = select_optimization_strategy(StrategyInputs(10.0, 96, 2, 95, worker_available=True, expected_savings_pln=1.80))
    assert s5.strategy is OptimizationStrategy.TIME_LIMITED_MILP
    assert s5.proven_optimal_claimed is False


def test_cold_start_and_rolling_origin_conformal_calibration():
    assert assess_cold_start(0).recommended_mode == "unavailable"
    assert assess_cold_start(10).is_cold_start is True
    assert assess_cold_start(72).recommended_mode == "daily_profile"
    assert assess_cold_start(200).recommended_mode == "weekly_profile"

    start = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)
    intervals = [TimeInterval(start + timedelta(hours=i), start + timedelta(hours=i + 1)) for i in range(48)]
    actuals = [2.0 + (i % 5) * 0.2 for i in range(48)]
    preds = [2.0 for _ in range(48)]
    cal = rolling_origin_conformal_calibrate(
        actuals, preds, intervals=intervals, solar_site=SolarSite(52.23, 21.01), daylight_only=False, min_train_points=12,
    )
    assert cal.calibration_points == 36
    assert cal.latest_half_width_kw is not None and cal.latest_half_width_kw > 0
    assert cal.out_of_sample.interval_coverage is not None
    assert cal.out_of_sample.interval_coverage >= 0.70
    assert cal.lowers[0] is None  # strictly causal: no calibration on first point


def test_n100_sanitizer_counters_and_soak_monitor(tmp_path: Path):
    dirty = {
        "worker_token": "super-secret",
        "latitude": 52.23,
        "nested": {"tls_key": "pem", "endpoint": "https://user:pass@192.168.1.10:8080/api"},
        "header": "Bearer abc.def.ghi",
        "safe_metric": 42,
    }
    clean = sanitize_diagnostic_report(dirty)
    assert clean["worker_token"] == "[REDACTED]"
    assert clean["latitude"] == "[REDACTED]"
    assert clean["nested"]["tls_key"] == "[REDACTED]"
    assert "[REDACTED]@" in clean["nested"]["endpoint"]
    assert "pass" not in clean["nested"]["endpoint"]
    assert "abc.def.ghi" not in clean["header"]
    assert clean["safe_metric"] == 42

    counters = RuntimeTelemetryCounters()
    counters.record_forecast_ms(12.5)
    counters.record_worker_ms(300.0)
    counters.pressure_events += 2
    assert counters.as_dict()["forecast_timing"]["count"] == 1
    assert counters.as_dict()["pressure_events"] == 2

    db = tmp_path / "test.sqlite3"
    db.write_bytes(b"x" * 1024)
    log = tmp_path / "soak.jsonl"
    row1 = collect_sample(db_path=db)
    db.write_bytes(b"x" * 2048)
    row2 = collect_sample(db_path=db)
    log.write_text(json.dumps(row1) + "\n" + json.dumps(row2) + "\n", encoding="utf-8")
    summary = summarize_jsonl(log)
    assert summary["samples"] == 2
    assert summary["storage_growth_bytes"] == 1024
    assert summary["physical_control_supported"] is False
