"""Unit tests for single-meter grid import forecasting (stdlib only)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from threading import Event
import secrets

import pytest

from custom_components.effihavex_ai.ehx_core.import_forecast import (
    IMPORT_FORECAST_METHOD_VERSION,
    RemoteImportForecastRequest,
    RemoteImportForecastResult,
    build_import_forecast,
    compute_remote_import_forecast,
    evaluate_as_issued,
    evaluate_retrospective,
    extract_qualified_import_days,
)


def _day(d: str, value: float | None, *, coverage: float = 1.0, reason: str | None = None,
         source_type: str = "history", hourly: list[float] | None = None) -> dict:
    start = datetime.fromisoformat(f"{d}T00:00:00+00:00")
    end = start + timedelta(days=1)
    points = []
    if hourly is not None:
        for h, kwh in enumerate(hourly):
            hs = start + timedelta(hours=h)
            points.append({"start": hs.isoformat(), "end": (hs + timedelta(hours=1)).isoformat(), "value": kwh})
    return {
        "date": d, "start": start.isoformat(), "end": end.isoformat(),
        "value": value, "unit": "kWh", "coverage": coverage, "reason": reason,
        "source_type": source_type, "points": points,
    }


def test_cold_start_requires_three_complete_days():
    cutoff = datetime(2026, 1, 10, 8, 0, tzinfo=UTC)
    days = [_day("2026-01-08", 10.0), _day("2026-01-09", 12.0)]
    fc = build_import_forecast(
        days, target_date="2026-01-11", issued_at=cutoff, data_cutoff=cutoff,
        timezone_name="UTC", source_id="src1", source_revision="rev1", settings_revision="set1",
    )
    assert fc["status"] == "insufficient_history"
    assert fc["predicted_kwh"] is None
    assert fc["required_days"] == 3
    assert fc["input_days_used"] == 2
    assert fc["hourly_profile_kwh"] is None
    assert fc["scope_note"] == "grid_import_only"


def test_forecast_uses_only_closed_days_and_gates_hourly_profile():
    cutoff = datetime(2026, 1, 12, 6, 0, tzinfo=UTC)
    hourly_vals = [0.5] * 24
    days = [
        _day("2026-01-05", 10.0),  # Monday
        _day("2026-01-06", 12.0),
        _day("2026-01-07", None, reason="no_history", coverage=0.0),
        _day("2026-01-08", 14.0),
        _day("2026-01-09", 16.0),
        _day("2026-01-10", 12.0, hourly=hourly_vals),
        _day("2026-01-11", 10.0, hourly=hourly_vals),
        _day("2026-01-12", 99.0),  # after cutoff -> must be skipped
    ]
    # Only 2 hourly days -> hourly profile MUST stay None (never fabricated!)
    fc = build_import_forecast(
        days, target_date="2026-01-12", issued_at=cutoff, data_cutoff=cutoff,
        timezone_name="UTC", source_id="src1", source_revision="rev1", settings_revision="set1",
    )
    assert fc["status"] == "ready"
    assert fc["input_days_used"] == 6
    assert fc["input_days_skipped"] == 2
    assert fc["hourly_profile_kwh"] is None
    assert fc["hourly_unavailable_reason"] == "insufficient_hourly_history"
    assert fc["baselines"]["last_qualified_day"] == "10"
    assert fc["baselines"]["same_weekday"] == "10"  # 2026-01-05 was Monday
    # 0.6 * median([10,12,14,16,12,10]=12) + 0.4 * 10 = 7.2 + 4 = 11.2
    assert fc["predicted_kwh"] == "11.2"

    # Adding a 3rd complete hourly day unlocks the hourly profile.
    days[4] = _day("2026-01-09", 16.0, hourly=hourly_vals)
    fc2 = build_import_forecast(
        days, target_date="2026-01-12", issued_at=cutoff, data_cutoff=cutoff,
        timezone_name="UTC", source_id="src1", source_revision="set2", settings_revision="set2",
    )
    assert fc2["hourly_profile_kwh"] is not None
    assert len(fc2["hourly_profile_kwh"]) == 24
    assert fc2["hourly_profile_kwh"][0]["predicted_kwh"] == "0.5"


def test_as_issued_vs_retrospective_and_zero_denominator_wape():
    cutoff = datetime(2026, 1, 10, 6, 0, tzinfo=UTC)
    zero_days = [_day(f"2026-01-0{i}", 0.0) for i in range(1, 7)]
    retro = evaluate_retrospective(zero_days, data_cutoff=cutoff)
    assert retro["as_issued"] is False
    assert retro["model"]["compared_days"] == 3
    assert retro["model"]["mae_kwh"] == "0"
    assert retro["model"]["wape_pct"] is None
    assert retro["model"]["wape_unavailable_reason"] == "zero_actual_denominator"

    archived = [{
        "status": "ready", "target_date": "2026-01-06", "issued_at": "2026-01-05T08:00:00+00:00",
        "predicted_kwh": "12", "baselines": {"last_qualified_day": "10", "same_weekday": None},
    }]
    actuals = [_day("2026-01-06", 10.0)]
    scored = evaluate_as_issued(archived, actuals)
    assert scored["as_issued"] is True
    assert scored["model"]["compared_days"] == 1
    assert scored["model"]["mae_kwh"] == "2"
    assert scored["model"]["bias_kwh"] == "2"  # pred - actual = +2
    assert scored["model"]["wape_pct"] == "20"
    assert scored["baseline_last_day"]["mae_kwh"] == "0"
    # Mutating archived input later cannot happen if callers pass immutable snapshot
    future_mutated = [_day("2026-01-06", 100.0)]
    assert archived[0]["predicted_kwh"] == "12"
    assert evaluate_as_issued(archived, future_mutated)["model"]["bias_kwh"] == "-88"


def test_remote_import_forecast_wire_contract_and_rejection():
    cutoff = datetime(2026, 1, 12, 6, 0, tzinfo=UTC)
    days = [_day(f"2026-01-0{i}", 8.0 + i) for i in range(1, 6)]
    qualified, _ = extract_qualified_import_days(days, data_cutoff=cutoff)
    req = RemoteImportForecastRequest.from_qualified(
        qualified, target_date="2026-01-06", pseudonym_key=secrets.token_bytes(32),
    )
    wire = req.to_wire()
    assert "sensor." not in str(wire) and "2026-01-01" not in str(wire)
    parsed = RemoteImportForecastRequest.from_wire(wire)
    assert parsed == req
    result = compute_remote_import_forecast(parsed, Event())
    assert result is not None
    assert RemoteImportForecastResult.from_wire(result.to_wire()) == result
    # Reject extra keys, foreign fields or negative predictions
    with pytest.raises(ValueError):
        RemoteImportForecastResult.from_wire({**result.to_wire(), "command": "turn_on"})
    with pytest.raises(ValueError):
        RemoteImportForecastResult.from_wire({**result.to_wire(), "predicted_kwh": -1.0})
    with pytest.raises(ValueError):
        RemoteImportForecastRequest.from_wire({**wire, "entity_id": "sensor.leak"})
    assert result.method_version == IMPORT_FORECAST_METHOD_VERSION
