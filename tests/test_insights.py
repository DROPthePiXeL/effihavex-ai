"""Synthetic, closed AC intervals only. No HA or device transport."""
from datetime import UTC, datetime, timedelta
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pytest

ADDON = Path(__file__).resolve().parents[1] / "effihavex_ai"
sys.path[:0] = [str(ADDON), str(ADDON / "vendor")]

HOUR = timedelta(hours=1)
ZONE = ZoneInfo("Europe/Warsaw")
NOW = datetime(2026, 1, 21, 12, tzinfo=UTC)


def fixture(now=NOW, **flows):
    keys = {key: f"sensor.{key}" for key in flows}
    snapshot = {
        "energy": {"sources": keys, "states": {key: "fresh" for key in keys}},
        "home": {"ac_boundary_confirmed": True},
        "availability": {"state": "fresh"},
    }
    data = {eid: {int((now - i * HOUR).timestamp()): flows[key] for i in range(1, 56 * 24)}
            for key, eid in keys.items()}
    return snapshot, data


def result(summary, data, now=NOW):
    from app.insights import build_insights

    return build_insights(summary=summary, deltas_by_eid=data, now_utc=now, zone=ZONE)


@pytest.mark.parametrize(("month", "day", "hours"), [(3, 30, 23), (10, 26, 25), (1, 21, 24)])
def test_pv_direct_use_requires_complete_confirmed_intervals(month, day, hours):
    now = datetime(2026, month, day, 12, tzinfo=UTC)
    summary, data = fixture(now, **{"import": 1, "export": 0.5, "pv": 2, "home": 2.5})
    b = result(summary, data, now)["balance"]
    assert b["status"] == "balanced" and b["hours"] == hours == b["paired_hours"]
    assert b["pv_direct_kwh"] == 1.5 * hours and b["pv_direct_pct"] == 75
    assert b["abs_residual_kwh"] == 0
    summary["home"]["ac_boundary_confirmed"] = False
    assert result(summary, data, now)["balance"]["pv_direct_kwh"] is None
    summary["home"]["ac_boundary_confirmed"] = True
    data["sensor.home"].pop(int((now - 20 * HOUR).timestamp()))
    b = result(summary, data, now)["balance"]
    assert b["paired_hours"] == hours - 1 and b["status"] == "gaps"
    assert b["pv_direct_kwh"] is None and b["totals"]["home"] is None


def test_storage_is_not_generation_and_hourly_errors_cannot_cancel():
    summary, data = fixture(**{"import": 1, "export": 0.5, "pv": 2, "home": 2, "battery_charge": 0.5})
    b = result(summary, data)["balance"]
    assert b["status"] == "storage_incomplete" and b["pv_direct_kwh"] is None
    summary["energy"]["sources"]["battery_discharge"] = "sensor.out"
    summary["energy"]["states"]["battery_discharge"] = "fresh"
    data["sensor.out"] = dict.fromkeys(data["sensor.home"], 0)
    b = result(summary, data)["balance"]
    assert b["status"] == "balanced" and b["storage_net_kwh"] == 12
    assert b["pv_direct_kwh"] is None and b["pv_direct_range_kwh"] == [24, 36]
    tick = int((NOW - 20 * HOUR).timestamp())
    data["sensor.home"][tick] += 1
    data["sensor.home"][tick + 3600] -= 1
    b = result(summary, data)["balance"]
    assert b["status"] == "imbalance" and b["residual_kwh"] == 0
    assert b["abs_residual_kwh"] == 2 and b["bad_hours"] == 2
    assert b["pv_direct_range_kwh"] is None


def test_single_meter_comparison_ignores_future_and_respects_staleness():
    summary, data = fixture(**{"import": 1})
    data["sensor.import"][int((NOW - 3 * HOUR).timestamp())] = 4
    data["sensor.import"][int(NOW.timestamp())] = 50
    insights = result(summary, data)
    assert insights["balance"]["totals"]["home"] is None
    peak = insights["comparison"]["focus"]
    assert peak["signal"] == "high" and peak["baseline_kwh"] == 1 and peak["delta_kwh"] == 3
    assert peak["samples"] == 7
    summary["availability"]["state"] = "stale"
    assert result(summary, data)["comparison"]["focus"] is None
    summary["availability"]["state"] = "fresh"
    data["sensor.import"] = dict.fromkeys(sorted(data["sensor.import"])[-120:], 0)
    assert result(summary, data)["comparison"]["focus"] is None


def test_confirmed_price_shift_only_with_complete_tomorrow_and_variable_tariff():
    summary, data = fixture(**{"import": 1})
    first = datetime(2026, 1, 22, tzinfo=ZONE).astimezone(UTC)
    rows = [{"start": (first + h * HOUR).isoformat(), "import_rate": 0.25 if h in (9, 10) else 0.7,
             "p50_kwh": 3.2 if h == 16 else 0.2} for h in range(24)]
    summary["tomorrow_forecast"] = {"status": "ready", "hourly": rows}
    summary["monthly_bill"] = {"confirmed": False, "currency": "EUR"}
    assert result(summary, data)["shift"]["status"] == "unconfirmed"
    summary["monthly_bill"]["confirmed"] = True
    shift = result(summary, data)["shift"]
    assert shift["status"] == "window" and shift["rate_difference"] == 0.45
    assert shift["start"] == rows[9]["start"] and shift["end"] == rows[11]["start"]
    assert shift["from_start"] == rows[16]["start"] and shift["from_kwh"] == 3.2
    assert "savings" not in shift
    for row in rows:
        row["import_rate"] = 0.5
    assert result(summary, data)["shift"]["status"] == "flat"
    rows.pop()
    assert result(summary, data)["shift"]["status"] == "no_forecast"
