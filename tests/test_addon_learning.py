"""Synthetic, fully offline tests of the add-on's local model comparison."""
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pytest

ADDON = Path(__file__).resolve().parents[1] / "effihavex_ai"
sys.path[:0] = [str(ADDON), str(ADDON / "vendor")]

from app.learning import build_learning, validate_learning  # noqa: E402

ZONE = ZoneInfo("Europe/Warsaw")
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
TODAY = datetime(2026, 2, 28, tzinfo=ZONE)
AUTO = dict.fromkeys(("grid", "pv", "home", "anomaly"), "auto")


def _readings(today=TODAY, rate=lambda age, weekday: 80 - age + weekday):
    start = (today - 56 * DAY).astimezone(UTC)
    data = {}
    while start < today:
        local = start.astimezone(ZONE)
        age = (today.date() - local.date()).days
        data[int(start.timestamp())] = rate(age, local.weekday()) / 24
        start += HOUR
    return data


def _run(readings, *, config=None, today=TODAY, stale=False, sources=()):
    summary = {"energy": {"sources": {k: k for k in readings},
                          "states": {k: "stale" if stale else "fresh" for k in readings}},
               "tomorrow_forecast": {"total_p50_kwh": 123.0}, "sources": sources}
    data = build_learning(summary=summary, deltas_by_eid=readings,
                          now_utc=(today + 13 * HOUR).astimezone(UTC), zone=ZONE, config=config)
    assert summary["tomorrow_forecast"] == {"total_p50_kwh": 123.0}
    json.dumps(data, allow_nan=False)
    return data["analyses"]


def test_strict_settings_and_independent_effective_method():
    assert validate_learning(AUTO) == AUTO
    for bad in ({}, "auto", {**AUTO, "control": True}, {**AUTO, "pv": []}, {**AUTO, "home": "remote"}):
        with pytest.raises(ValueError):
            validate_learning(bad)
    values = _readings()
    rows = _run({"import": values, "home": values, "pv": values},
                config={**AUTO, "grid": "weekly", "pv": "adaptive"})
    assert rows["grid"]["recommended"] == "adaptive"
    assert rows["grid"]["selected"] == "weekly"
    assert rows["home"]["selected"] == rows["pv"]["selected"] == "adaptive"
    assert rows["home"]["prediction_kwh"] == 81 + (TODAY + DAY).weekday()
    assert rows["grid"]["prediction_kwh"] == rows["home"]["prediction_kwh"] - 7
    for row in rows.values():
        assert row["holdout_days"] == 14
        assert row["methods"]["weekly"]["mae_kwh"] == 7
        assert row["methods"]["adaptive"]["mae_kwh"] == 0


def test_anomaly_cannot_train_on_itself_or_later_intervals():
    history = _readings()
    initial = _run({"import": history})["anomaly"]
    for hour in range(-24, 48):
        history[int((TODAY + hour * HOUR).timestamp())] = 100
    anomaly = _run({"import": history})["anomaly"]
    assert anomaly["methods"] == initial["methods"]
    assert anomaly["actual_kwh"] == 2400
    assert anomaly["deviation_kwh"] == 2400 - initial["prediction_kwh"]
    assert anomaly["outside_usual"] is True
    assert anomaly["selected"] == "adaptive"
    manual = _run({"import": history}, config={**AUTO, "anomaly": "weekly"})["anomaly"]
    assert manual["prediction_kwh"] != anomaly["prediction_kwh"]
    assert manual["recommended"] == anomaly["recommended"]


def test_partial_days_do_not_enter_holdouts_or_invent_demand():
    readings = _readings()
    del readings[int((TODAY - DAY).timestamp())]
    data = _run({"import": readings})
    assert data["grid"]["holdout_days"] == 13
    assert data["anomaly"]["actual_kwh"] is None
    assert data["anomaly"]["outside_usual"] is None
    assert data["pv"]["prediction_kwh"] is data["home"]["prediction_kwh"] is None
    partial = {ts: val for ts, val in readings.items() if datetime.fromtimestamp(ts, ZONE).hour != 2}
    assert _run({"import": partial})["grid"]["prediction_kwh"] is None
    assert _run({"import": readings}, stale=True)["grid"]["prediction_kwh"] is None


@pytest.mark.parametrize("month, day, hours", [(3, 28, 23), (10, 24, 25)])
def test_local_calendar_day_lengths_and_tie_breaker(month, day, hours):
    today = datetime(2026, month, day, tzinfo=ZONE)
    rows = _run({"import": _readings(today, lambda *_: 24), "pv": _readings(today, lambda *_: 0)}, today=today)
    assert rows["grid"]["prediction_kwh"] == hours
    assert rows["grid"]["recommended"] == "weekly"
    assert rows["pv"]["prediction_kwh"] == 0


def test_no_silent_fallback_or_recommendation_without_matched_days():
    recent = {ts: val for ts, val in _readings().items() if ts >= (TODAY - 8 * DAY).timestamp()}
    data = _run({"import": recent}, config={**AUTO, "grid": "adaptive"})["grid"]
    assert data["recommended"] is None and data["prediction_kwh"] is None
    assert data["methods"]["weekly"]["prediction_kwh"] is not None
    assert data["methods"]["adaptive"]["prediction_kwh"] is None
    assert data["holdout_days"] == 0


def test_weekly_can_win_on_lower_error_and_inferred_pv_nights_are_disclosed():
    history = _readings(rate=lambda age, weekday: 80 if age == 25 else 10 + weekday)
    pv = {"entity_id": "pv", "quality": {"natural_night_sleep_hours": 17}}
    result = _run({"pv": history}, sources=[pv])["pv"]
    assert result["methods"]["weekly"]["mae_kwh"] == 0 < result["methods"]["adaptive"]["mae_kwh"]
    assert result["recommended"] == result["selected"] == "weekly"
    assert result["pv_night_estimated"] is True
    override = _run({"pv": history}, config={**AUTO, "pv": "adaptive"})["pv"]
    assert override["prediction_kwh"] != result["prediction_kwh"]
    assert override["recommended"] == "weekly" and override["selected"] == "adaptive"
