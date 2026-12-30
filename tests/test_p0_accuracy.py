"""Offline tests of the model used by the standalone add-on."""
from datetime import UTC, datetime, timedelta
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pytest

ADDON = Path(__file__).resolve().parents[1] / "effihavex_ai"
sys.path[:0] = [str(ADDON), str(ADDON / "vendor")]

from app import mvp_pipeline as m  # noqa: E402

ZONE = ZoneInfo("Europe/Warsaw")
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
FIRST = datetime(2026, 1, 1, tzinfo=ZONE)


def _series(first=FIRST, days=56, value=1.0):
    starts = m._build_hour_starts(first, first + days * DAY)
    return starts, {int(s.timestamp()): value for s in starts}


def _score(starts, actuals):
    return m._evaluate_walk_forward(starts, actuals, ZONE, median_weight=0.625)


def _counts(report):
    scores = report["horizons"]
    for pair in scores.values():
        assert pair["local_model"]["count"] == pair["week_ago_baseline"]["count"]
    return tuple(scores[key]["local_model"]["count"] for key in ("hourly", "block_4h", "daily"))


@pytest.mark.parametrize("first, expected", [
    (FIRST, (1008, 252, 42)),
    (FIRST + 3 * HOUR, (1008, 251, 41)),
    # The 00–04 local window spanning a clock change lasts 3 or 5 real hours.
    (datetime(2026, 3, 1, tzinfo=ZONE), (1007, 251, 42)),
    (datetime(2026, 10, 1, tzinfo=ZONE), (1009, 251, 42)),
])
def test_complete_clock_windows(first, expected):
    report = _score(*_series(first))
    assert _counts(report) == expected
    assert report["evaluated_days"] == expected[-1]
    assert report["zero_future_leakage"] and report["kind"] == "backtest"
    assert report["horizons"]["daily"]["local_model"]["wape_pct"] == 0


def test_daily_gaps_never_join_across_midnight_or_train_bias():
    starts, data = _series()
    for stamp in starts[14 * 24:]:
        if stamp.astimezone(ZONE).hour == 2:
            data.pop(int(stamp.timestamp()))
    report = _score(starts, data)
    assert _counts(report) == (966, 210, 0)
    assert report["evaluated_days"] == 0 and report["status"] != "ready"
    assert report["confidence_code"] == "insufficient_history"
    assert report["bias_correction_days_used"] == 0
    assert report["horizons"]["daily"]["local_model"]["wape_pct"] is None


def test_zero_import_is_measured_but_relative_errors_undefined():
    starts, data = _series(value=0.0)
    report = _score(starts, data)
    assert _counts(report) == (1008, 252, 42)
    for pair in report["horizons"].values():
        assert pair["local_model"]["mae_kwh"] == 0.0
        assert pair["local_model"]["wape_pct"] is None
        assert pair["local_model"]["bias_pct"] is None
    assert _forecast(starts, data, FIRST + 56 * DAY)["total_p50_kwh"] == 0


def _forecast(starts, data, cutoff):
    return m._forecast_tomorrow(now_utc=cutoff.astimezone(UTC), zone=ZONE, expected_starts=starts,
                                cleaned_deltas=data, median_weight=0.625)


def test_issue_cutoff_excludes_later_observations_and_unfinished_day(monkeypatch):
    starts, data = _series()
    cutoff = FIRST + 45 * DAY + 12 * HOUR
    changed = {ts: 999.0 if ts >= cutoff.timestamp() else v for ts, v in data.items()}
    assert _forecast(starts, data, cutoff) == _forecast(starts, changed, cutoff)
    # Observe the actual inputs used for both model and benchmark on the target day.
    target = (cutoff + DAY).date()
    for name in ("_raw_median_weighted_estimate", "_baseline_with_fallback"):
        calls = []
        original = getattr(m, name)

        def watch(stamp, zone, history, **kwargs):
            if stamp.astimezone(zone).date() == target:
                calls.append(max(history))
            return original(stamp, zone, history, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(m, name, watch)
            _score(starts, changed)
        assert calls and max(calls) + 3600 <= cutoff.timestamp()


def test_quantiles_and_sparse_inputs():
    target = FIRST + 45 * DAY
    raw = {int((target - DAY).timestamp()): 1.0, int((target - 2 * DAY).timestamp()): 9.0}
    lo, point, hi, *_ = m._raw_median_weighted_estimate(target, ZONE, raw, median_weight=0.625)
    assert point == 5.0
    assert (lo is None and hi is None) or lo <= point <= hi
    starts, full = _series()
    cutoff = FIRST + 56 * DAY
    for insufficient in ({}, {int((cutoff - 15 * DAY).timestamp()): 1.0},
                         {ts: v for ts, v in full.items() if ts < (cutoff - DAY).timestamp()}):
        forecast = _forecast(starts, insufficient, cutoff)
        assert forecast["total_p50_kwh"] is None and not forecast["hourly"]


def test_minimum_history_and_utc_cutoff():
    starts, data = _series(days=8)
    assert _forecast(starts, data, FIRST + 6 * DAY)["status"] == "insufficient_history"
    assert _forecast(starts, data, FIRST + 7 * DAY)["status"] == "ready"
    assert _forecast(starts, data, FIRST + 9 * DAY)["status"] == "stale"
    # A missing local 02:00 one week ago is not the 03:00 observation.
    target = datetime(2026, 4, 5, 2, tzinfo=ZONE)
    other_slot = datetime(2026, 3, 29, 3, tzinfo=ZONE)
    values = {int(other_slot.timestamp()): 9.0}
    assert m._raw_median_weighted_estimate(target, ZONE, values, median_weight=0.625)[1] is None
    assert m._baseline_with_fallback(target, ZONE, values)[1]


def test_shared_pair_mask_excludes_missing_predicted_slot(monkeypatch):
    starts, values = _series()
    original = m._baseline_with_fallback
    omitted = starts[-2]

    def missing_baseline(stamp, zone, history):
        if stamp == omitted:
            return None, True, "unavailable"
        return original(stamp, zone, history)

    monkeypatch.setattr(m, "_baseline_with_fallback", missing_baseline)
    assert _counts(_score(starts, values)) == (1007, 251, 41)


@pytest.mark.parametrize("target, slots", [(datetime(2026, 3, 29, tzinfo=ZONE), 23),
                                            (datetime(2026, 10, 25, tzinfo=ZONE), 25)])
def test_real_utc_slots_no_summed_daily_intervals(target, slots):
    cutoff = target - DAY + 12 * HOUR
    starts, history = _series(cutoff - 56 * DAY)
    fc = _forecast(starts, history, cutoff)
    assert fc["total_p50_kwh"] == slots
    assert fc["total_p10_kwh"] is None and fc["total_p90_kwh"] is None
    assert len({row["start"] for row in fc["hourly"]}) == slots
    for row in fc["hourly"]:
        assert row["p10_kwh"] <= row["p50_kwh"] <= row["p90_kwh"]
