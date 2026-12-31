"""Local, advisory model comparisons. Never replace the issued forecast or bill."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from math import ceil, fsum, isfinite
from statistics import fmean
from typing import Any
from zoneinfo import ZoneInfo

from ehx_core.temporal import as_utc, local_day

_ANALYSES = {"grid": "import", "pv": "pv", "home": "home", "anomaly": "import"}
_METHODS = ("weekly", "adaptive")
_TRAIN_DAYS = 28
_MIN_TRAIN = 14
_EVAL_DAYS = 14
_MIN_PAIRED = 7
_DAY = timedelta(days=1)
_HOUR = timedelta(hours=1)


def validate_learning(value: Any) -> dict[str, str] | None:
    """Null clears the local preference; otherwise every purpose must be explicit."""
    if value is None:
        return None
    if (not isinstance(value, dict) or value.keys() != _ANALYSES.keys() or
            any(choice not in ("auto", *_METHODS) for choice in value.values())):
        raise ValueError("Invalid local model selection")
    return {key: value[key] for key in _ANALYSES}


def _calendar(today: date, zone: ZoneInfo) -> dict[date, range]:
    # Yesterday's oldest holdout is today - 16. Its 28 training days run
    # from today - 45 through today - 18, excluding the intervening issue day.
    calendar = {}
    for age in range(-1, _TRAIN_DAYS + _EVAL_DAYS + 4):
        day = today - age * _DAY
        interval = local_day(day, zone)
        if interval.duration % _HOUR:
            continue
        calendar[day] = range(int(interval.start.timestamp()), int(interval.end.timestamp()), 3600)
    return calendar


def _daily(values: Mapping[int, float | None], calendar: dict[date, range], today: date) -> dict[date, float]:
    """Use only complete days, normalized to mean kWh per elapsed hour for DST."""
    totals = {}
    for day, slots in calendar.items():
        if day >= today or not slots:
            continue
        samples = [values.get(ts) for ts in slots]
        if all(type(v) in (float, int) and isfinite(v) and v >= 0 for v in samples):
            totals[day] = fmean(samples)
    return totals


def _adaptive(train: list[tuple[int, float]], target_hours: int) -> float | None:
    """OLS with weekday intercepts and a single linear time slope, fitted locally.

    Demeaning within weekdays separates calendar effects from the trend without
    a matrix solver. Each complete day has exactly one vote.
    """
    groups = defaultdict(list)
    for offset, rate in train:
        groups[offset % 7].append((offset, rate))
    if len(train) < _MIN_TRAIN or len(groups[0]) < 2:
        return None
    covariance = variance = 0.0
    for points in groups.values():
        x_mean = fmean(x for x, _ in points)
        y_mean = fmean(y for _, y in points)
        covariance += fsum((x - x_mean) * (y - y_mean) for x, y in points)
        variance += fsum((x - x_mean) ** 2 for x, _ in points)
    slope = covariance / variance  # At least two distinct target weekdays.
    rate = fmean(y - slope * x for x, y in groups[0])
    return max(0.0, rate * target_hours)


def _candidates(target: date, daily: dict[date, float], hours: int) -> tuple[dict, int]:
    # At any issue on D-1, D-2 is the last fully closed local day.
    train = [((day - target).days, rate) for day, rate in daily.items()
             if 2 <= (target - day).days <= _TRAIN_DAYS + 1]
    weekly = daily.get(target - 7 * _DAY)
    return {
        "weekly": None if weekly is None else weekly * hours,
        "adaptive": _adaptive(train, hours),
    }, len(train)


def _compare(target: date, daily: dict[date, float], calendar: dict[date, range]) -> tuple[dict, list[date], int]:
    """Refit at each earlier issue. Score both methods only on the same eligible days."""
    eligible = []
    errors = {method: [] for method in _METHODS}
    for age in range(_EVAL_DAYS + 1, 1, -1):
        day = target - age * _DAY
        if day not in daily:
            continue
        hours = len(calendar[day])
        forecasts, _ = _candidates(day, daily, hours)
        if None in forecasts.values():
            continue
        eligible.append(day)
        for key, predicted in forecasts.items():
            errors[key].append(abs(predicted - daily[day] * hours))

    forecasts, n_train = _candidates(target, daily, len(calendar.get(target, ())))
    methods = {}
    for key in _METHODS:
        err = sorted(errors[key])
        pred = forecasts[key]
        methods[key] = {
            "prediction_kwh": round(pred, 6) if pred is not None and target in calendar else None,
            "mae_kwh": round(fmean(err), 6) if err else None,
            "p90_error_kwh": round(err[ceil(0.9 * len(err)) - 1], 6) if len(err) >= _MIN_PAIRED else None,
        }
    return methods, eligible, n_train


def build_learning(*, summary: Mapping[str, Any], deltas_by_eid: Mapping, now_utc: datetime,
                   zone: ZoneInfo, config: dict | None) -> dict[str, Any]:
    settings = validate_learning(config) or dict.fromkeys(_ANALYSES, "auto")
    today = as_utc(now_utc).astimezone(zone).date()
    calendar = _calendar(today, zone)
    energy = summary.get("energy", {})
    analyses = {}
    histories = {}
    for key, role in _ANALYSES.items():
        anomaly = key == "anomaly"
        target = today - _DAY if anomaly else today + _DAY
        requested = settings[key]
        source = energy.get("sources", {}).get(role)
        state = energy.get("states", {}).get(role, "unavailable")
        daily = {}
        if source and state == "fresh":
            if source not in histories:
                histories[source] = _daily(deltas_by_eid.get(source, {}), calendar, today)
            daily = histories[source]
        methods, eligible, training_days = _compare(target, daily, calendar)
        recommended = None
        if len(eligible) >= _MIN_PAIRED:
            available = [m for m in _METHODS if methods[m]["prediction_kwh"] is not None]
            if available:
                # Stable order favours the simpler weekly reference on ties.
                recommended = min(available, key=lambda m: methods[m]["mae_kwh"])
        selected = recommended if requested == "auto" else requested
        if selected and methods[selected]["prediction_kwh"] is None:
            selected = None  # Never silently substitute for an unavailable manual choice.
        prediction = methods[selected]["prediction_kwh"] if selected else None
        actual = round(daily[target] * len(calendar[target]), 6) if anomaly and target in daily else None
        deviation = round(actual - prediction, 6) if actual is not None and prediction is not None else None
        tolerance = methods[selected]["p90_error_kwh"] if selected else None
        status = "ready"
        if state in ("stale", "invalid"):
            status = state
        elif not source:
            status = "missing_source"
        elif prediction is None:
            status = "insufficient_history"
        elif anomaly and actual is None:
            status = "missing_actual"
        elif not recommended:
            status = "insufficient_evidence"
        analyses[key] = {
            "status": status, "entity_id": source, "target_date": target.isoformat(),
            "requested": requested, "selected": selected, "recommended": recommended,
            "prediction_kwh": prediction, "actual_kwh": actual, "deviation_kwh": deviation,
            "outside_usual": abs(deviation) > tolerance if deviation is not None and tolerance is not None else None,
            "training_cutoff": (target - 2 * _DAY).isoformat(),
            "training_days": training_days, "holdout_days": len(eligible),
            "holdout_start": eligible[0].isoformat() if eligible else None,
            "holdout_end": eligible[-1].isoformat() if eligible else None,
            "methods": methods, "provenance": "calculated" if anomaly else "predicted",
            "pv_night_estimated": role == "pv" and any(
                row.get("entity_id") == source and row.get("quality", {}).get("natural_night_sleep_hours", 0) > 0
                for row in summary.get("sources", [])
            ),
        }
    return {
        "model_revision": "local-weekday-trend-v1", "config": settings,
        "target_date": (today + _DAY).isoformat(), "analyses": analyses,
        "evidence": "rolling_backtest", "min_paired_days": _MIN_PAIRED,
        "holdout_window": _EVAL_DAYS, "training_window": _TRAIN_DAYS,
    }
