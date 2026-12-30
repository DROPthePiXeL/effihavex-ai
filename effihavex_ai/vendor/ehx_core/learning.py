"""Chronological, fixed-origin laboratory comparison of point forecasts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from hashlib import sha256
import json
from math import fsum, isfinite, sqrt
from statistics import median
from time import perf_counter_ns

from .engineering import Unit
from .forecast_baseline import HistoricalPoint
from .solar import SolarSite, interval_has_daylight
from .temporal import TimeInterval, as_utc

METHODS = ("profile", "persistence", "ewma", "linear")
MODES = ("auto", "pinned", "challenger", "disabled")
_HOUR = timedelta(hours=1)
_VALIDATION = 24 * _HOUR


class InsufficientHistory(ValueError):
    """The same complete validation period cannot be scored for all models."""


@dataclass(frozen=True, slots=True)
class _Sample:
    start: datetime
    local_hour: int
    kw: float


def _fit(model: str, samples: tuple[_Sample, ...]) -> tuple[float, ...]:
    if model == "profile":
        groups: list[list[float]] = [[] for _ in range(24)]
        for sample in samples:
            groups[sample.local_hour].append(sample.kw)
        if any(len(group) < 3 for group in groups):
            raise InsufficientHistory("three training hours per local slot required")
        return tuple(median(values) for values in groups)
    if model == "persistence":
        return (samples[-1].kw,)
    if model == "ewma":
        estimate = samples[0].kw
        for sample in samples[1:]:
            estimate += 0.25 * (sample.kw - estimate)
        return (estimate,)
    if model != "linear":
        raise ValueError("unsupported method")
    # OLS against the actual UTC time coordinate. Missing hours stay missing.
    xs = [(sample.start - samples[-1].start) // _HOUR for sample in samples]
    center = fsum(xs) / len(xs)
    mean = fsum(sample.kw for sample in samples) / len(samples)
    slope = fsum((x - center) * (s.kw - mean) for x, s in zip(xs, samples, strict=True))
    slope /= fsum((x - center) ** 2 for x in xs)
    return mean - center * slope, slope


def _estimate(params: tuple[float, ...], local_hour: int, elapsed_hours: int) -> float:
    if len(params) == 24:
        return params[local_hour]
    if len(params) == 1:
        return params[0]
    return min(1_000_000.0, max(0.0, params[0] + elapsed_hours * params[1]))


def benchmark(
    points: tuple[HistoricalPoint, ...], role: str, revision: str, as_of: datetime, zone: tzinfo,
    *, solar_site: SolarSite | None = None,
) -> dict:
    """Score one retrospective split, never pretending a revised bucket was available in the past."""
    now = as_utc(as_of)
    boundary = now.replace(minute=0, second=0, microsecond=0)
    if not 96 <= len(points) <= 336 or role not in ("pv", "base_load"):
        raise InsufficientHistory("at least 96 observations required")
    samples = []
    fingerprint = sha256(f"recorder-hourly-v1:{revision}:{role}".encode())
    for point in points:
        start = point.interval.start
        value = float(point.quantity.value)
        if (point.signal_id != role or point.source != "recorder_hourly_mean" or point.available_at > now
                or point.quantity.unit is not Unit.KW or not isfinite(value) or not 0 <= value <= 1_000_000
                or point.interval.duration != _HOUR or start.minute or start.second or start.microsecond
                or start < boundary - 336 * _HOUR or point.interval.end > boundary
                or samples and samples[-1].start >= start):
            raise ValueError("ineligible or unordered hourly observations")
        samples.append(_Sample(start, start.astimezone(zone).hour, value))
        fingerprint.update(f"{start.isoformat()}:{point.quantity.value}\n".encode())
    rows = tuple(samples)
    train, holdout = rows[:-24], rows[-24:]
    end = rows[-1].start + _HOUR
    if end < boundary - 2 * _HOUR or train[-1].start + _HOUR != end - _VALIDATION:
        raise InsufficientHistory("one complete recent holdout and its preceding hour required")
    target = boundary + _HOUR
    span = max(s.kw for s in train) - min(s.kw for s in train)
    scores = []
    for model in METHODS:
        tick = perf_counter_ns()
        params = _fit(model, train)
        fitted = perf_counter_ns()
        predictions = [
            0.0 if (
                role == "pv" and solar_site is not None
                and not interval_has_daylight(solar_site, TimeInterval(s.start, s.start + _HOUR))
            ) else _estimate(params, s.local_hour, i)
            for i, s in enumerate(holdout, 1)
        ]
        predicted = perf_counter_ns()
        errors = [p - s.kw for p, s in zip(predictions, holdout, strict=True)]
        mae = fsum(map(abs, errors)) / 24
        rmse = sqrt(fsum(e * e for e in errors) / 24)
        # A separate refit at the present issue time only supplies the preview.
        current = _fit(model, rows)
        preview_kw = (
            0.0 if (
                role == "pv" and solar_site is not None
                and not interval_has_daylight(solar_site, TimeInterval(target, target + _HOUR))
            ) else _estimate(current, target.astimezone(zone).hour, (target - rows[-1].start) // _HOUR)
        )
        scores.append({
            "model": model, "version": 1, "mae_kw": mae, "rmse_kw": rmse, "bias_kw": fsum(errors) / 24,
            "nrmse": rmse / span if span >= 0.05 else None, "fit_ms": (fitted - tick) / 1e6,
            "inference_ms": (predicted - fitted) / 1e6, "peak_memory_bytes": None,
            "model_bytes": len(json.dumps(params, separators=(",", ":")).encode()),
            "preview_kw": preview_kw,
        })
    # A shift is a reason for review. It does not identify a fault.
    shift = fsum(s.kw for s in holdout) / 24 - fsum(s.kw for s in train) / len(train)
    return {
        "schema_version": 1, "source": "recorder_hourly_mean", "role": role, "revision": revision,
        "dataset_id": fingerprint.hexdigest(), "as_of": now.isoformat(),
        "training_start": train[0].start.isoformat(), "training_hours": len(train),
        "validation_start": holdout[0].start.isoformat(), "validation_end": end.isoformat(),
        "validation_hours": 24, "preview_at": target.isoformat(), "scores": scores,
        "drift_kw": shift, "drift": abs(shift) > max(0.05, 0.25 * span),
    }


def new_registry() -> dict:
    return {
        "mode": "auto", "champion": "profile", "challenger": "linear", "previous": None,
        "rejected_model": None, "history": [], "audit": [], "report": None,
    }


def improves(report: dict, candidate: str, current: str) -> bool:
    """Require a meaningful MAE improvement without sacrificing RMSE."""
    if report["validation_hours"] != 24:
        return False
    scores = {row["model"]: row for row in report["scores"]}
    new, old = scores[candidate], scores[current]
    return (old["mae_kw"] - new["mae_kw"] >= max(1e-6, 0.01 * old["mae_kw"])
            and new["rmse_kw"] <= old["rmse_kw"])


def select(state: dict, mode: str, challenger: str) -> dict:
    if mode not in MODES or challenger not in METHODS:
        raise ValueError("unknown laboratory selection")
    return {**state, "mode": mode, "challenger": challenger}


def _append_audit(state: dict, action: str, *, now: datetime, **details: object) -> list[dict]:
    entry = {"action": action, "at": as_utc(now).isoformat(), **details}
    existing = list(state.get("audit", ()))
    return [entry, *existing[:23]]


def rollback(state: dict, *, now: datetime | None = None, reason: str = "operator_rollback") -> dict:
    """Immediately restore the previously validated model regardless of mode or report age."""
    previous = state.get("previous")
    champion = state.get("champion")
    if previous not in METHODS or champion not in METHODS:
        raise ValueError("no previously validated model is available for rollback")
    timestamp = as_utc(now) if now is not None else datetime.now(UTC)
    clean_reason = (str(reason).strip() or "operator_rollback")[:80]
    audit = _append_audit(
        state, "rollback", now=timestamp, restored=previous, rejected=champion, reason=clean_reason,
    )
    return {
        **state,
        "mode": "pinned",
        "champion": previous,
        "previous": None,
        "rejected_model": champion,
        "audit": audit,
    }


def promote(state: dict, *, rollback: bool = False, now: datetime | None = None) -> dict:
    """Promote a validated challenger; rollback delegates to immediate safe restore."""
    if rollback:
        return globals()["rollback"](state, now=now)
    choice = state["challenger"]
    report = state["report"]
    if (state["mode"] != "challenger" or choice not in METHODS or not report
            or not improves(report, choice, state["champion"])):
        raise ValueError("the candidate must beat the current model on the same validation window")
    timestamp = as_utc(now) if now is not None else datetime.fromisoformat(report["as_of"])
    audit = _append_audit(state, "promote", now=timestamp, previous=state["champion"], champion=choice)
    return {
        **state, "previous": state["champion"], "champion": choice,
        "rejected_model": None if state.get("rejected_model") == choice else state.get("rejected_model"),
        "audit": audit,
    }


def record(state: dict, report: dict) -> dict:
    """Keep twelve compact benchmark summaries and one detailed report per role."""
    if state["mode"] == "disabled":
        raise ValueError("laboratory disabled")
    champion = state["champion"]
    scores = report["scores"]
    prior = next((row for row in state["history"] if row["validation_end"] <= report["validation_start"]), None)
    mae = {row["model"]: row["mae_kw"] for row in scores}
    degraded = bool(prior and mae[champion] - prior["mae_kw"][champion] >
                    max(0.01, prior["mae_kw"][champion] * 0.2))
    result = {**state, "report": {**report, "degraded": degraded}}
    if state["mode"] == "auto":
        rejected = state.get("rejected_model")
        eligible = [
            row for row in scores
            if row["model"] != rejected and improves(report, row["model"], champion)
        ]
        if eligible:
            result.update(previous=champion, champion=min(eligible, key=lambda row: row["mae_kw"])["model"])
    summary = {k: report[k] for k in ("as_of", "dataset_id", "validation_end", "training_hours")}
    summary.update(mae_kw=mae, champion=result["champion"])
    previous = [item for item in state["history"] if item["dataset_id"] != report["dataset_id"]]
    return {**result, "history": [summary, *previous[:11]]}
