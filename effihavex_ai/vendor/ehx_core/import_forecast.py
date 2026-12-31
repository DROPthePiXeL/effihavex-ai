"""Deterministic single-meter grid import forecasting (stdlib only).

Predicts next full local day ``grid_import`` in kWh from closed qualified daily
records strictly prior to ``data_cutoff``. Never infers whole-home consumption
when PV, storage or submeters are unknown, never fabricates hourly shapes from
daily totals, and separates immutable as-issued scoring from retrospective
walk-forward reconstruction.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, localcontext
from hashlib import sha256
from math import isfinite
import re
from threading import Event
from typing import Any

from .engineering import finite_decimal
from .temporal import as_utc

IMPORT_FORECAST_TARGET = "grid_import"
IMPORT_FORECAST_METHOD_VERSION = "grid_import_local_v1"
REMOTE_IMPORT_FORECAST_CAPABILITY = "remote_import_forecast"
MIN_COMPLETE_DAYS = 3
MAX_HISTORY_DAYS = 30
_MAX_KWH = Decimal("1000000")
_DECIMAL_PRECISION = 28
_HEX64 = re.compile(r"[a-f0-9]{64}")
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_HOURLY_MIN_DAYS = 3
_ORIGIN_VALUES = frozenset({"local", "worker_pc"})


def _fmt(value: Decimal, *, places: str = "0.0001") -> str:
    with localcontext(prec=_DECIMAL_PRECISION):
        quantized = value.quantize(Decimal(places)).normalize()
        return "0" if quantized.is_zero() else format(quantized, "f")


def _median(values: Sequence[Decimal]) -> Decimal:
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return ordered[mid]
    with localcontext(prec=_DECIMAL_PRECISION):
        return (ordered[mid - 1] + ordered[mid]) / Decimal(2)


def _mean(values: Sequence[Decimal]) -> Decimal:
    with localcontext(prec=_DECIMAL_PRECISION):
        return sum(values, Decimal(0)) / Decimal(len(values))


@dataclass(frozen=True, slots=True)
class QualifiedImportDay:
    """One closed, complete local day of grid import energy in kWh."""

    day: str
    kwh: Decimal
    weekday: int
    source_type: str
    hourly_kwh: tuple[Decimal, ...] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.day, str) or not _ISO_DATE.fullmatch(self.day):
            raise ValueError("day must be an ISO calendar date")
        parsed_day = date.fromisoformat(self.day)
        if parsed_day.weekday() != self.weekday:
            raise ValueError("weekday does not match calendar date")
        kwh = finite_decimal(self.kwh)
        if kwh < 0 or kwh > _MAX_KWH:
            raise ValueError("grid import energy must be non-negative and bounded")
        if self.source_type not in ("history", "statistics"):
            raise ValueError("source_type must be history or statistics")
        object.__setattr__(self, "kwh", kwh)


def _parse_hourly_profile(day_record: Mapping[str, Any]) -> tuple[Decimal, ...] | None:
    """Accept an hourly profile only when contiguous whole-hour buckets exist."""
    points = day_record.get("points")
    if not isinstance(points, list) or len(points) not in (23, 24, 25):
        return None
    values: list[Decimal] = []
    previous_end: datetime | None = None
    for point in points:
        if not isinstance(point, Mapping):
            return None
        try:
            start = as_utc(datetime.fromisoformat(str(point["start"])))
            end = as_utc(datetime.fromisoformat(str(point["end"])))
            val = finite_decimal(point["value"])
        except (KeyError, ValueError, TypeError, ArithmeticError):
            return None
        if end - start != timedelta(hours=1) or val < 0 or val > _MAX_KWH:
            return None
        if previous_end is not None and start != previous_end:
            return None
        previous_end = end
        values.append(val)
    return tuple(values)


def extract_qualified_import_days(
    days: Sequence[Mapping[str, Any]], *, data_cutoff: datetime,
) -> tuple[list[QualifiedImportDay], list[dict[str, str]]]:
    """Keep strictly completed closed days ending at or before ``data_cutoff``."""
    cutoff = as_utc(data_cutoff)
    qualified: list[QualifiedImportDay] = []
    skipped: list[dict[str, str]] = []
    seen_dates: set[str] = set()
    for record in days:
        day_str = str(record.get("date") or "")
        if not _ISO_DATE.fullmatch(day_str) or day_str in seen_dates:
            skipped.append({"date": day_str or "unknown", "reason": "invalid_date"})
            continue
        seen_dates.add(day_str)
        try:
            end_dt = as_utc(datetime.fromisoformat(str(record["end"])))
        except (KeyError, ValueError, TypeError):
            skipped.append({"date": day_str, "reason": "invalid_window"})
            continue
        if end_dt > cutoff:
            skipped.append({"date": day_str, "reason": "after_cutoff"})
            continue
        reason = record.get("reason")
        value = record.get("value")
        coverage = record.get("coverage")
        unit = record.get("unit")
        source_type = record.get("source_type")
        if (
            value is None
            or reason is not None
            or coverage != 1
            or unit != "kWh"
            or source_type not in ("history", "statistics")
        ):
            skipped.append({"date": day_str, "reason": str(reason or "incomplete")})
            continue
        try:
            kwh = finite_decimal(value)
        except (ValueError, ArithmeticError):
            skipped.append({"date": day_str, "reason": "invalid_value"})
            continue
        if kwh < 0 or kwh > _MAX_KWH:
            skipped.append({"date": day_str, "reason": "out_of_range"})
            continue
        parsed_day = date.fromisoformat(day_str)
        hourly = _parse_hourly_profile(record)
        qualified.append(
            QualifiedImportDay(day_str, kwh, parsed_day.weekday(), str(source_type), hourly)
        )
    qualified.sort(key=lambda item: item.day)
    return qualified[-MAX_HISTORY_DAYS:], skipped


def _predict_from_series(
    history: Sequence[QualifiedImportDay], target_weekday: int,
) -> tuple[Decimal, dict[str, str | None], tuple[str, ...]]:
    """Causal deterministic blend: recent median + same-weekday anchor when present."""
    recent = [item.kwh for item in history[-7:]]
    recent_median = _median(recent)
    same_weekday = [item.kwh for item in history if item.weekday == target_weekday]
    last_day = history[-1].kwh
    same_weekday_mean = _mean(same_weekday) if same_weekday else None
    codes = ["recent_median_7d"]
    if same_weekday_mean is not None:
        with localcontext(prec=_DECIMAL_PRECISION):
            predicted = (Decimal("0.6") * recent_median) + (Decimal("0.4") * same_weekday_mean)
        codes.append("same_weekday_anchor")
    else:
        predicted = recent_median
        codes.append("no_same_weekday_history")
    baselines: dict[str, str | None] = {
        "last_qualified_day": _fmt(last_day),
        "same_weekday": _fmt(same_weekday_mean) if same_weekday_mean is not None else None,
    }
    return predicted, baselines, tuple(codes)


def _hourly_profile_from_history(
    history: Sequence[QualifiedImportDay],
) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Return a 24-slot hourly profile only when enough complete hourly days exist."""
    complete_24 = [item.hourly_kwh for item in history if item.hourly_kwh is not None and len(item.hourly_kwh) == 24]
    if len(complete_24) < _HOURLY_MIN_DAYS:
        return None, "insufficient_hourly_history"
    profile: list[dict[str, Any]] = []
    for hour in range(24):
        hour_vals = [series[hour] for series in complete_24[-7:]]
        profile.append({
            "hour": hour,
            "predicted_kwh": _fmt(_median(hour_vals)),
            "sample_days": len(hour_vals),
        })
    return profile, None


def forecast_id_for(
    *,
    source_id: str,
    target_date: str,
    issued_at: str,
    data_cutoff: str,
    method_version: str,
    origin: str,
    settings_revision: str,
) -> str:
    raw = "|".join((source_id, target_date, issued_at, data_cutoff, method_version, origin, settings_revision))
    return sha256(raw.encode("utf-8")).hexdigest()


def build_import_forecast(
    days: Sequence[Mapping[str, Any]],
    *,
    target_date: str,
    issued_at: datetime,
    data_cutoff: datetime,
    timezone_name: str,
    source_id: str,
    source_revision: str,
    settings_revision: str,
    origin: str = "local",
) -> dict[str, Any]:
    """Build one next-day ``grid_import`` forecast payload or an explicit gap report."""
    if origin not in _ORIGIN_VALUES:
        raise ValueError("unsupported forecast origin")
    if not _ISO_DATE.fullmatch(target_date):
        raise ValueError("target_date must be ISO YYYY-MM-DD")
    issued = as_utc(issued_at)
    cutoff = as_utc(data_cutoff)
    if cutoff > issued:
        raise ValueError("data_cutoff cannot follow issued_at")
    qualified, skipped = extract_qualified_import_days(days, data_cutoff=cutoff)
    base = {
        "schema_version": 1,
        "target": IMPORT_FORECAST_TARGET,
        "unit": "kWh",
        "target_date": target_date,
        "issued_at": issued.isoformat(timespec="seconds"),
        "data_cutoff": cutoff.isoformat(timespec="seconds"),
        "timezone": timezone_name,
        "method_version": IMPORT_FORECAST_METHOD_VERSION,
        "origin": origin,
        "source_revision": source_revision,
        "settings_revision": settings_revision,
        "input_days_used": len(qualified),
        "input_days_skipped": len(skipped),
        "skipped_days": skipped,
        "scope_note": "grid_import_only",
    }
    if len(qualified) < MIN_COMPLETE_DAYS:
        return {
            **base,
            "status": "insufficient_history",
            "reason": "insufficient_complete_days",
            "required_days": MIN_COMPLETE_DAYS,
            "predicted_kwh": None,
            "baselines": {"last_qualified_day": None, "same_weekday": None},
            "hourly_profile_kwh": None,
            "hourly_unavailable_reason": "insufficient_history",
            "input_quality": "insufficient",
            "input_dates": [item.day for item in qualified],
            "explanation_codes": ["insufficient_complete_days"],
        }
    target_weekday = date.fromisoformat(target_date).weekday()
    predicted, baselines, codes = _predict_from_series(qualified, target_weekday)
    hourly_profile, hourly_reason = _hourly_profile_from_history(qualified)
    sources = {item.source_type for item in qualified}
    if len(skipped) > 0:
        quality = "partial_window"
    elif sources == {"history"}:
        quality = "complete_raw"
    else:
        quality = "mixed_raw_stats"
    fid = forecast_id_for(
        source_id=source_id,
        target_date=target_date,
        issued_at=base["issued_at"],
        data_cutoff=base["data_cutoff"],
        method_version=IMPORT_FORECAST_METHOD_VERSION,
        origin=origin,
        settings_revision=settings_revision,
    )
    return {
        **base,
        "forecast_id": fid,
        "status": "ready",
        "reason": None,
        "required_days": MIN_COMPLETE_DAYS,
        "predicted_kwh": _fmt(predicted),
        "baselines": baselines,
        "hourly_profile_kwh": hourly_profile,
        "hourly_unavailable_reason": hourly_reason,
        "input_quality": quality,
        "input_dates": [item.day for item in qualified],
        "explanation_codes": list(codes),
    }


def _score_pairs(pairs: Sequence[tuple[Decimal, Decimal]]) -> dict[str, Any]:
    """Score (predicted, actual) pairs with explicit zero-denominator WAPE guard."""
    if not pairs:
        return {
            "compared_days": 0,
            "mae_kwh": None,
            "bias_kwh": None,
            "wape_pct": None,
            "wape_unavailable_reason": "no_compared_days",
        }
    with localcontext(prec=_DECIMAL_PRECISION):
        count = Decimal(len(pairs))
        abs_sum = sum((abs(pred - actual) for pred, actual in pairs), Decimal(0))
        diff_sum = sum((pred - actual for pred, actual in pairs), Decimal(0))
        actual_sum = sum((actual for _, actual in pairs), Decimal(0))
        mae = abs_sum / count
        bias = diff_sum / count
        if actual_sum.is_zero():
            wape_pct: str | None = None
            wape_reason: str | None = "zero_actual_denominator"
        else:
            wape_pct = _fmt((abs_sum / actual_sum) * Decimal(100), places="0.01")
            wape_reason = None
    return {
        "compared_days": len(pairs),
        "mae_kwh": _fmt(mae),
        "bias_kwh": _fmt(bias),
        "wape_pct": wape_pct,
        "wape_unavailable_reason": wape_reason,
    }


def evaluate_as_issued(
    archived_forecasts: Sequence[Mapping[str, Any]],
    actual_days: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Score previously archived immutable forecasts against completed actual days.

    Uses the latest issued vintage per ``target_date`` whose ``data_cutoff``
    precedes the actual day's end. Never mutates archived records.
    """
    actuals_by_date: dict[str, Decimal] = {}
    for row in actual_days:
        day_str = str(row.get("date") or "")
        if (
            _ISO_DATE.fullmatch(day_str)
            and row.get("value") is not None
            and row.get("reason") is None
            and row.get("coverage") == 1
            and row.get("unit") == "kWh"
        ):
            try:
                val = finite_decimal(row["value"])
            except (ValueError, ArithmeticError):
                continue
            if val >= 0:
                actuals_by_date[day_str] = val

    latest_by_target: dict[str, Mapping[str, Any]] = {}
    for fc in archived_forecasts:
        if fc.get("status") != "ready" or fc.get("predicted_kwh") is None:
            continue
        tdate = str(fc.get("target_date") or "")
        if tdate not in actuals_by_date:
            continue
        existing = latest_by_target.get(tdate)
        if existing is None or str(fc.get("issued_at", "")) > str(existing.get("issued_at", "")):
            latest_by_target[tdate] = fc

    model_pairs: list[tuple[Decimal, Decimal]] = []
    last_pairs: list[tuple[Decimal, Decimal]] = []
    weekday_pairs: list[tuple[Decimal, Decimal]] = []
    matched_dates: list[str] = []
    for tdate in sorted(latest_by_target):
        fc = latest_by_target[tdate]
        actual = actuals_by_date[tdate]
        try:
            pred = finite_decimal(fc["predicted_kwh"])
        except (KeyError, ValueError, ArithmeticError):
            continue
        model_pairs.append((pred, actual))
        matched_dates.append(tdate)
        baselines = fc.get("baselines") or {}
        if baselines.get("last_qualified_day") is not None:
            last_pairs.append((finite_decimal(baselines["last_qualified_day"]), actual))
        if baselines.get("same_weekday") is not None:
            weekday_pairs.append((finite_decimal(baselines["same_weekday"]), actual))

    return {
        "evaluation_kind": "as_issued",
        "as_issued": True,
        "dates": matched_dates,
        "model": _score_pairs(model_pairs),
        "baseline_last_day": _score_pairs(last_pairs),
        "baseline_same_weekday": _score_pairs(weekday_pairs),
    }


def evaluate_retrospective(
    days: Sequence[Mapping[str, Any]], *, data_cutoff: datetime,
) -> dict[str, Any]:
    """Causal walk-forward reconstruction over historical days (explicitly NOT as-issued)."""
    qualified, _ = extract_qualified_import_days(days, data_cutoff=data_cutoff)
    model_pairs: list[tuple[Decimal, Decimal]] = []
    last_pairs: list[tuple[Decimal, Decimal]] = []
    weekday_pairs: list[tuple[Decimal, Decimal]] = []
    dates: list[str] = []
    for idx in range(MIN_COMPLETE_DAYS, len(qualified)):
        prior = qualified[:idx]
        target = qualified[idx]
        pred, baselines, _ = _predict_from_series(prior, target.weekday)
        model_pairs.append((pred, target.kwh))
        if baselines["last_qualified_day"] is not None:
            last_pairs.append((finite_decimal(baselines["last_qualified_day"]), target.kwh))
        if baselines["same_weekday"] is not None:
            weekday_pairs.append((finite_decimal(baselines["same_weekday"]), target.kwh))
        dates.append(target.day)
    return {
        "evaluation_kind": "retrospective_reconstruction",
        "as_issued": False,
        "dates": dates,
        "model": _score_pairs(model_pairs),
        "baseline_last_day": _score_pairs(last_pairs),
        "baseline_same_weekday": _score_pairs(weekday_pairs),
    }


# ---------------------------------------------------------------------------
# Minimized remote PC worker wire contract (mTLS dataset_scope)
# ---------------------------------------------------------------------------

_REQ_FIELDS = frozenset({
    "schema_version", "dataset_snapshot_id", "target", "unit",
    "target_weekday", "rows", "method_version",
})
_RES_FIELDS = frozenset({
    "schema_version", "dataset_snapshot_id", "target", "unit",
    "predicted_kwh", "baseline_last_day_kwh", "baseline_same_weekday_kwh",
    "method_version", "rows_used",
})


@dataclass(frozen=True, slots=True)
class RemoteImportForecastRequest:
    """Strictly minimized numeric payload for PC worker import forecasting.

    Contains NO entity IDs, home names, calendar dates, HA tokens or metadata.
    Each row is ``(day_offset_int, weekday_0_to_6, daily_import_kwh_float)``.
    """

    dataset_snapshot_id: str
    target_weekday: int
    rows: tuple[tuple[int, int, float], ...]
    method_version: str = IMPORT_FORECAST_METHOD_VERSION
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Unsupported remote import forecast schema version.")
        if not isinstance(self.dataset_snapshot_id, str) or not _HEX64.fullmatch(self.dataset_snapshot_id):
            raise ValueError("dataset_snapshot_id must be a 64-hex pseudonym.")
        if type(self.target_weekday) is not int or not 0 <= self.target_weekday <= 6:
            raise ValueError("target_weekday must be an integer 0..6.")
        if self.method_version != IMPORT_FORECAST_METHOD_VERSION:
            raise ValueError("Unsupported import forecast method version.")
        if not MIN_COMPLETE_DAYS <= len(self.rows) <= MAX_HISTORY_DAYS:
            raise ValueError(f"rows must contain {MIN_COMPLETE_DAYS}..{MAX_HISTORY_DAYS} closed days.")
        prev_offset: int | None = None
        for row in self.rows:
            if not isinstance(row, tuple) or len(row) != 3:
                raise ValueError("each row must be (day_offset, weekday, kwh).")
            offset, weekday, kwh = row
            if (
                type(offset) is not int
                or not 0 <= offset <= 365
                or type(weekday) is not int
                or not 0 <= weekday <= 6
                or type(kwh) not in (int, float)
                or not isfinite(float(kwh))
                or float(kwh) < 0.0
                or float(kwh) > float(_MAX_KWH)
            ):
                raise ValueError("invalid numeric row in remote import forecast.")
            if prev_offset is not None and offset <= prev_offset:
                raise ValueError("day offsets must be strictly increasing.")
            prev_offset = offset

    @classmethod
    def from_qualified(
        cls,
        qualified: Sequence[QualifiedImportDay],
        *,
        target_date: str,
        pseudonym_key: bytes,
    ) -> RemoteImportForecastRequest:
        if len(pseudonym_key) < 16:
            raise ValueError("pseudonym_key must be at least 16 bytes.")
        ordered = sorted(qualified, key=lambda item: item.day)[-MAX_HISTORY_DAYS:]
        if len(ordered) < MIN_COMPLETE_DAYS:
            raise ValueError(f"requires at least {MIN_COMPLETE_DAYS} qualified days.")
        origin = date.fromisoformat(ordered[0].day)
        rows = tuple(
            ((date.fromisoformat(item.day) - origin).days, item.weekday, float(item.kwh))
            for item in ordered
        )
        digest_input = pseudonym_key + repr((target_date, rows)).encode("utf-8")
        snapshot_id = sha256(digest_input).hexdigest()
        return cls(
            dataset_snapshot_id=snapshot_id,
            target_weekday=date.fromisoformat(target_date).weekday(),
            rows=rows,
        )

    def to_wire(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "dataset_snapshot_id": self.dataset_snapshot_id,
            "target": IMPORT_FORECAST_TARGET,
            "unit": "kWh",
            "target_weekday": self.target_weekday,
            "method_version": self.method_version,
            "rows": [[offset, weekday, kwh] for offset, weekday, kwh in self.rows],
        }

    @classmethod
    def from_wire(cls, payload: object) -> RemoteImportForecastRequest:
        if not isinstance(payload, dict) or set(payload) != _REQ_FIELDS:
            raise ValueError("Invalid remote import forecast payload fields.")
        if payload["target"] != IMPORT_FORECAST_TARGET or payload["unit"] != "kWh":
            raise ValueError("Invalid remote import forecast target or unit.")
        raw_rows = payload["rows"]
        if not isinstance(raw_rows, list):
            raise ValueError("rows must be a list.")
        rows: list[tuple[int, int, float]] = []
        for item in raw_rows:
            if not isinstance(item, list) or len(item) != 3:
                raise ValueError("each row must be a 3-element list.")
            offset, weekday, kwh = item
            if type(kwh) not in (int, float):
                raise ValueError("kwh must be a number.")
            rows.append((offset, weekday, float(kwh)))
        return cls(
            dataset_snapshot_id=payload["dataset_snapshot_id"],
            target_weekday=payload["target_weekday"],
            rows=tuple(rows),
            method_version=payload["method_version"],
            schema_version=payload["schema_version"],
        )


@dataclass(frozen=True, slots=True)
class RemoteImportForecastResult:
    """Strictly validated result from the PC worker remote import forecast."""

    dataset_snapshot_id: str
    predicted_kwh: float
    baseline_last_day_kwh: float
    baseline_same_weekday_kwh: float | None
    method_version: str
    rows_used: int
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Unsupported remote import forecast result schema version.")
        if not isinstance(self.dataset_snapshot_id, str) or not _HEX64.fullmatch(self.dataset_snapshot_id):
            raise ValueError("Invalid dataset_snapshot_id.")
        if self.method_version != IMPORT_FORECAST_METHOD_VERSION:
            raise ValueError("Unsupported method_version.")
        if type(self.rows_used) is not int or not MIN_COMPLETE_DAYS <= self.rows_used <= MAX_HISTORY_DAYS:
            raise ValueError("Invalid rows_used.")
        for val in (self.predicted_kwh, self.baseline_last_day_kwh):
            if type(val) not in (int, float) or not isfinite(float(val)) or float(val) < 0.0 or float(val) > float(_MAX_KWH):
                raise ValueError("Invalid forecast number.")
        if self.baseline_same_weekday_kwh is not None:
            if (
                type(self.baseline_same_weekday_kwh) not in (int, float)
                or not isfinite(float(self.baseline_same_weekday_kwh))
                or float(self.baseline_same_weekday_kwh) < 0.0
                or float(self.baseline_same_weekday_kwh) > float(_MAX_KWH)
            ):
                raise ValueError("Invalid baseline_same_weekday_kwh.")

    def to_wire(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "dataset_snapshot_id": self.dataset_snapshot_id,
            "target": IMPORT_FORECAST_TARGET,
            "unit": "kWh",
            "predicted_kwh": self.predicted_kwh,
            "baseline_last_day_kwh": self.baseline_last_day_kwh,
            "baseline_same_weekday_kwh": self.baseline_same_weekday_kwh,
            "method_version": self.method_version,
            "rows_used": self.rows_used,
        }

    @classmethod
    def from_wire(cls, payload: object) -> RemoteImportForecastResult:
        if not isinstance(payload, dict) or set(payload) != _RES_FIELDS:
            raise ValueError("Invalid remote import forecast result fields.")
        if payload["target"] != IMPORT_FORECAST_TARGET or payload["unit"] != "kWh":
            raise ValueError("Invalid remote import forecast result target or unit.")
        same_wd = payload["baseline_same_weekday_kwh"]
        if same_wd is not None and type(same_wd) not in (int, float):
            raise ValueError("Invalid baseline_same_weekday_kwh type.")
        return cls(
            dataset_snapshot_id=payload["dataset_snapshot_id"],
            predicted_kwh=float(payload["predicted_kwh"]),
            baseline_last_day_kwh=float(payload["baseline_last_day_kwh"]),
            baseline_same_weekday_kwh=float(same_wd) if same_wd is not None else None,
            method_version=payload["method_version"],
            rows_used=payload["rows_used"],
            schema_version=payload["schema_version"],
        )


def compute_remote_import_forecast(
    request: RemoteImportForecastRequest, cancelled: Event,
) -> RemoteImportForecastResult | None:
    """Execute the deterministic forecast inside the PC worker process."""
    if cancelled.is_set():
        return None
    recent = [finite_decimal(kwh) for _, _, kwh in request.rows[-7:]]
    recent_median = _median(recent)
    same_wd = [finite_decimal(kwh) for _, weekday, kwh in request.rows if weekday == request.target_weekday]
    last_day = finite_decimal(request.rows[-1][2])
    same_wd_mean = _mean(same_wd) if same_wd else None
    if same_wd_mean is not None:
        with localcontext(prec=_DECIMAL_PRECISION):
            predicted = (Decimal("0.6") * recent_median) + (Decimal("0.4") * same_wd_mean)
    else:
        predicted = recent_median
    if cancelled.is_set():
        return None
    return RemoteImportForecastResult(
        dataset_snapshot_id=request.dataset_snapshot_id,
        predicted_kwh=float(predicted),
        baseline_last_day_kwh=float(last_day),
        baseline_same_weekday_kwh=float(same_wd_mean) if same_wd_mean is not None else None,
        method_version=request.method_version,
        rows_used=len(request.rows),
    )
