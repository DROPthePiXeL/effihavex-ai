"""Deterministic L0 read-only MVP pipeline reusing ``ehx_core`` directly.

Pipeline stages:
  1. Discover HA Energy Panel (including optional battery/devices) + labeled sources, fetch hourly Recorder stats.
  2. Detect duplicate profiles (never double-count) & assess quality (PV night sleep via ``ehx_core.solar``).
  3. Aggregate local days via ``ehx_core.observer_series.aggregate_day``.
  4. Forecast tomorrow (causal local estimator).
  5. Annotate multi-zone tariffs (``flat``/``G11``/``G12``/``G12w``) & settle monthly bill via ``ehx_core.tariffs.settle``.
  6. Walk-forward self-evaluation via ``ehx_core.forecast_weather.score_forecast``.
  7. Build non-3D topology, autonomy L0–L4 readiness gates, live resource telemetry, and persist in SQLite v4.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import ctypes
from hashlib import sha256
import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from math import isfinite
from pathlib import Path
from statistics import fmean, median, quantiles
import sys
from time import perf_counter
from typing import Any
from zoneinfo import ZoneInfo

from ehx_core.forecast_weather import score_forecast
from ehx_core.observer_series import aggregate_day
from ehx_core.resource_governor import GovernorLimits, JobPriority, PriorityJobQueue
from ehx_core.safe_control import SafeControlGateway
from ehx_core.solar import SolarSite
from ehx_core.temporal import as_utc, local_day

from . import __version__ as ADDON_VERSION
from .config import LOCKED_OPERATING_MODE, AddonConfig
from .data_quality import SourceQualityReport, assess_hourly_series_quality, extract_hourly_deltas
from .energy_profile import build_energy_profile
from .home import discover_home, resolve_home
from .source_discovery import (
    build_energy_topology,
    detect_duplicate_sources,
    discover_labeled_entities,
    merge_discovered_sources,
    normalize_statistics,
    select_meter_sources,
    duplicate_guard_ready,
    parse_energy_prefs,
)
from .preferences import ac_sources, resolve_tariff, read_preference, read_tariffs
from .observations import read_context
from .outlook import build_outlook
from .insights import build_insights
from .comparison import month_slots, extend_grid_history, compare_month
from .learning import build_learning
from .media import build_media
from .resources import DEFAULTS as RESOURCE_DEFAULTS
from .store import MvpStore
from .supervisor_client import HaDataSource
from .tariff_engine import annotate_tomorrow_tariffs, estimate_monthly_bill_tariffs

MODEL_REVISION = "local-import-v2"
_HOUR = timedelta(hours=1)
_LOOKBACK_DAYS = 56
_MIN_EVAL_DAYS = 8
_BLOCK_HOURS = 4


def _read_process_rss_mb() -> float | None:
    """Return current process RSS memory in MiB cross-platform without third-party deps."""
    proc_status = Path("/proc/self/status")
    if proc_status.is_file():
        try:
            for line in proc_status.read_text(encoding="ascii", errors="ignore").splitlines():
                if line.startswith("VmRSS:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        return round(int(parts[1]) / 1024.0, 2)
        except OSError:
            pass
    if sys.platform != "win32":
        try:
            import resource

            rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            if sys.platform == "darwin":
                return round(rss / (1024.0 * 1024.0), 2)
            return round(rss / 1024.0, 2)
        except Exception:
            return None
    try:
        class _ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        psapi = ctypes.windll.psapi  # type: ignore[attr-defined]
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        proc = kernel32.GetCurrentProcess()
        if psapi.GetProcessMemoryInfo(proc, ctypes.byref(counters), counters.cb):
            return round(counters.WorkingSetSize / (1024.0 * 1024.0), 2)
    except Exception:
        pass
    return None


def _build_hour_starts(start: datetime, end: datetime) -> list[datetime]:
    cur = as_utc(start).replace(minute=0, second=0, microsecond=0)
    limit = as_utc(end).replace(minute=0, second=0, microsecond=0)
    out: list[datetime] = []
    while cur < limit:
        out.append(cur)
        cur += _HOUR
    return out


def _day_starts(day: date, zone: ZoneInfo) -> list[datetime]:
    window = local_day(day, zone)
    return _build_hour_starts(window.start, window.end)


def _backtest_cutoff(target_day: date, zone: ZoneInfo) -> datetime:
    """Reconstruct at noon local time the day before delivery, not as-issued evidence."""
    prior = target_day - timedelta(days=1)
    return datetime(prior.year, prior.month, prior.day, 12, tzinfo=zone).astimezone(UTC)


def _closed_history(
    values: Mapping[int, float | None], cutoff: datetime,
) -> dict[int, float]:
    latest = int(cutoff.timestamp()) - 3600
    return {ts: val for ts, val in values.items()
            if ts <= latest and val is not None and isfinite(val) and val >= 0}


def _lag(t_local: datetime, days: int) -> int | None:
    """Use a local clock lag. A nonexistent spring hour cannot borrow the next slot."""
    past = t_local - timedelta(days=days)
    stamp = int(past.timestamp())
    return stamp if datetime.fromtimestamp(stamp, t_local.tzinfo).hour == t_local.hour else None


def _raw_median_weighted_estimate(
    target_start: datetime,
    zone: ZoneInfo,
    cleaned_deltas: Mapping[int, float | None],
    *,
    median_weight: float,
    lookback_days: int = 28,
) -> tuple[float | None, float | None, float | None, int, bool]:
    """Strictly causal median-weighted local estimator (before daily bias correction)."""
    t_local = target_start.astimezone(zone)
    same_weekday_vals: list[float] = []
    recent_same_hour_vals: list[float] = []
    pool: list[float] = []
    has_i168 = False
    for d in range(1, lookback_days + 1):
        cand_epoch = _lag(t_local, d)
        if cand_epoch is None:
            continue
        val = cleaned_deltas.get(cand_epoch)
        if val is None or not isfinite(val):
            continue
        if d <= 14:
            recent_same_hour_vals.append(float(val))
        if d == 7:
            has_i168 = True
        if d % 7 == 0:
            same_weekday_vals.append(float(val))
        if d <= 14 or d % 7 == 0:
            pool.append(float(val))  # Count each observation just once in the empirical band.

    used_i168_fallback = not has_i168
    if not same_weekday_vals and not recent_same_hour_vals:
        return None, None, None, 0, True

    w = max(0.0, min(1.0, float(median_weight)))
    if same_weekday_vals and recent_same_hour_vals:
        med = median(same_weekday_vals)
        avg = fmean(recent_same_hour_vals)
        p50 = w * med + (1.0 - w) * avg
    elif same_weekday_vals:
        p50 = median(same_weekday_vals)
    else:
        p50 = median(recent_same_hour_vals) if w >= 0.5 else fmean(recent_same_hour_vals)

    n = len(pool)
    if n >= 2:
        cuts = quantiles(pool, n=10, method="inclusive")
        if cuts[0] <= p50 <= cuts[-1]:
            return round(cuts[0], 4), round(p50, 4), round(cuts[-1], 4), n, used_i168_fallback
    return None, round(p50, 4), None, n, used_i168_fallback


def _causal_bias_factor(
    target_local_date: date,
    zone: ZoneInfo,
    cleaned_deltas: Mapping[int, float | None],
    *,
    median_weight: float,
    cache: dict[date, float | None],
    min_days: int = 3,
    max_days: int = 7,
    alpha: float = 0.45,
) -> tuple[float, int]:
    """Train on complete local days closed before issue, each predicted at D-1 noon."""
    ratios: list[float] = []
    # D-1 is still in progress at issue. Cache each D-2 or older day's ratio once.
    for d_back in range(max_days + 1, 1, -1):
        past_date = target_local_date - timedelta(days=d_back)
        if past_date not in cache:
            cache[past_date] = None
            slots = _day_starts(past_date, zone)
            actuals = [cleaned_deltas.get(int(s.timestamp())) for s in slots]
            if any(v is None or not isfinite(v) or v < 0 for v in actuals):
                continue
            history = _closed_history(cleaned_deltas, _backtest_cutoff(past_date, zone))
            predictions = [
                _raw_median_weighted_estimate(s, zone, history, median_weight=median_weight)[1]
                for s in slots
            ]
            if None not in predictions and sum(predictions) > 1e-6:
                ratio = sum(actuals) / sum(predictions)
                cache[past_date] = max(0.65, min(1.45, ratio))
        ratio = cache[past_date]
        if ratio is not None:
            ratios.append(ratio)

    if len(ratios) < min_days:
        result = (1.0, len(ratios))
    else:
        ewma = ratios[0]
        for r in ratios[1:]:
            ewma = alpha * r + (1.0 - alpha) * ewma
        med = median(ratios)
        blended = 0.5 * ewma + 0.5 * med
        result = (round(max(0.70, min(1.35, blended)), 4), len(ratios))
    return result


def _baseline_with_fallback(
    slot_start: datetime,
    zone: ZoneInfo,
    cleaned_deltas: Mapping[int, float | None],
) -> tuple[float | None, bool, str]:
    """Compare the same local hour a week ago (167/168/169 elapsed hours)."""
    t_local = slot_start.astimezone(zone)
    t_epoch = int(slot_start.timestamp())

    w1_ts = _lag(t_local, 7)
    w1_val = cleaned_deltas.get(w1_ts) if w1_ts is not None else None
    if w1_val is not None and isfinite(w1_val):
        return float(w1_val), False, "i_168"

    older_weekly: list[float] = []
    for days_back in (14, 21, 28):
        cand_ts = _lag(t_local, days_back)
        if cand_ts is None:
            continue
        v = cleaned_deltas.get(cand_ts)
        if v is not None and isfinite(v):
            older_weekly.append(float(v))
    if older_weekly:
        return float(median(older_weekly)), True, "older_weekly_lags"

    same_hour_vals: list[float] = []
    for days_back in range(1, 15):
        cand_ts = _lag(t_local, days_back)
        if cand_ts is None:
            continue
        v = cleaned_deltas.get(cand_ts)
        if v is not None and isfinite(v):
            same_hour_vals.append(float(v))
    if same_hour_vals:
        return float(fmean(same_hour_vals)), True, "daily_same_hour_mean"

    prior_vals: list[float] = []
    for h_back in range(1, 7 * 24 + 1):
        v = cleaned_deltas.get(t_epoch - h_back * 3600)
        if v is not None and isfinite(v):
            prior_vals.append(float(v))
    if prior_vals:
        return float(fmean(prior_vals)), True, "daily_average"
    return None, True, "unavailable"


def _aggregate_blocks(
    slots: Sequence[datetime],
    paired: Mapping[int, tuple[float, float, float]],
    zone: ZoneInfo,
) -> list[tuple[float, float, float]]:
    """Only whole local 00–04, 04–08, ... windows lasting exactly four real hours."""
    blocks: list[tuple[float, float, float]] = []
    for start in range(0, 24, _BLOCK_HOURS):
        stamps = [int(s.timestamp()) for s in slots
                  if start <= s.astimezone(zone).hour < start + _BLOCK_HOURS]
        if len(stamps) == _BLOCK_HOURS and all(ts in paired for ts in stamps):
            blocks.append(_sum_triplets([paired[ts] for ts in stamps]))
    return blocks


def _sum_triplets(samples: Sequence[tuple[float, float, float]]) -> tuple[float, float, float]:
    actuals, local, baseline = zip(*samples, strict=True)
    return sum(actuals), sum(local), sum(baseline)


def _format_quality_metrics(actuals: Sequence[float], preds: Sequence[float]) -> dict[str, Any]:
    """Sign convention for bias/MBE: ``forecast - actual``."""
    if not actuals or len(actuals) != len(preds):
        return {
            "count": 0, "wape_pct": None, "mae_kwh": None, "rmse_kwh": None,
            "bias_kwh": None, "mbe_kwh": None, "bias_pct": None,
        }
    q = score_forecast(actuals, preds)
    denom = sum(abs(float(y)) for y in actuals if isfinite(y))
    signed_err = sum(float(p) - float(y) for y, p in zip(actuals, preds, strict=True) if isfinite(y) and isfinite(p))
    bias_pct = round((signed_err / denom) * 100.0, 2) if denom > 1e-9 else None
    bias_kwh = round(q.bias_kw, 4) if q.bias_kw is not None else None
    return {
        "count": q.count,
        "wape_pct": round(q.wape * 100.0, 2) if q.wape is not None else None,
        "mae_kwh": round(q.mae_kw, 4) if q.mae_kw is not None else None,
        "rmse_kwh": round(q.rmse_kw, 4) if q.rmse_kw is not None else None,
        "bias_kwh": bias_kwh,
        "mbe_kwh": bias_kwh,
        "bias_pct": bias_pct,
    }


def _evaluate_walk_forward(
    expected_starts: Sequence[datetime],
    cleaned_deltas: Mapping[int, float | None],
    zone: ZoneInfo,
    *,
    median_weight: float,
) -> dict[str, Any]:
    """Backtest against the same eligible UTC intervals for both models."""
    starts = sorted({as_utc(s) for s in expected_starts})
    # Fourteen local days can span 335 or 337 hours at DST.
    if not starts or starts[-1] + _HOUR < (
        starts[0].astimezone(zone) + timedelta(days=14 + _MIN_EVAL_DAYS)
    ).astimezone(UTC):
        return {
            "kind": "backtest",
            "status": "insufficient_history",
            "reason_code": "insufficient_days",
            "reason_params": {"min_days": 14 + _MIN_EVAL_DAYS},
            "evaluated_hours": 0,
            "evaluated_days": 0,
            "zero_future_leakage": False,
            "confidence_code": "insufficient_history",
            "horizons": {},
        }

    warmup_end = (starts[0].astimezone(zone) + timedelta(days=14)).astimezone(UTC)
    values = {int(s.timestamp()): cleaned_deltas.get(int(s.timestamp())) for s in starts}
    days = sorted({s.astimezone(zone).date() for s in starts if s >= warmup_end})
    hourly: list[tuple[float, float, float]] = []
    blocks: list[tuple[float, float, float]] = []
    daily: list[tuple[float, float, float]] = []
    fallback_count = 0
    bias_cache: dict[date, float | None] = {}
    last_factor, last_bias_days = 1.0, 0
    cutoffs_checked = 0
    for target_day in days:
        slots = _day_starts(target_day, zone)
        cutoff = _backtest_cutoff(target_day, zone)
        history = _closed_history(values, cutoff)
        if not history:
            continue
        if max(history) + 3600 > cutoff.timestamp() or cutoff >= slots[0]:
            raise ValueError("Backtest observations must close before day-ahead issue")
        cutoffs_checked += 1
        factor, days_used = _causal_bias_factor(
            target_day, zone, history, median_weight=median_weight, cache=bias_cache,
        )
        paired: dict[int, tuple[float, float, float]] = {}
        for slot in slots:
            ts = int(slot.timestamp())
            actual = values.get(ts)
            if slot < warmup_end or actual is None or not isfinite(actual) or actual < 0:
                continue
            base, base_fb, _ = _baseline_with_fallback(slot, zone, history)
            _, point, _, _, model_fb = _raw_median_weighted_estimate(
                slot, zone, history, median_weight=median_weight,
            )
            if base is None or point is None or not isfinite(base) or not isfinite(point):
                continue
            paired[ts] = (float(actual), round(point * factor, 4), base)
            fallback_count += int(base_fb or model_fb)
        if paired:
            last_factor, last_bias_days = factor, days_used
            hourly.extend(paired.values())
            blocks.extend(_aggregate_blocks(slots, paired, zone))
            if len(paired) == len(slots):
                daily.append(_sum_triplets(list(paired.values())))

    horizons = {}
    for label, samples in (("hourly", hourly), ("block_4h", blocks), ("daily", daily)):
        actuals, local, baseline = zip(*samples, strict=True) if samples else ((), (), ())
        loc_m = _format_quality_metrics(actuals, local)
        base_m = _format_quality_metrics(actuals, baseline)
        loc_wape, base_wape = loc_m["wape_pct"], base_m["wape_pct"]
        horizons[label] = {
            "local_model": loc_m,
            "week_ago_baseline": base_m,
            "wape_delta_pp": (round(loc_wape - base_wape, 2)
                              if loc_wape is not None and base_wape is not None else None),
        }

    ready = len(daily) >= _MIN_EVAL_DAYS
    confidence = confidence_code = "normal" if ready else "insufficient_history"
    if ready and fallback_count:
        confidence = "reduced_due_to_i168_fallback"
        confidence_code = "reduced_i168_fallback"
    return {
        "kind": "backtest",
        "cutoff_rule": "previous_day_12_local",
        "status": "ready" if ready else "insufficient_history",
        "method": f"median_blend(w={median_weight:.3f}, bias_corr) vs week_ago_baseline",
        "reason_code": None if ready else "insufficient_days",
        "reason_params": {} if ready else {"min_days": _MIN_EVAL_DAYS},
        "evaluated_hours": len(hourly),
        "evaluated_days": len(daily),
        "zero_future_leakage": bool(hourly) and cutoffs_checked == len(days),
        "bias_correction_enabled": True,
        "latest_bias_factor": last_factor,
        "bias_correction_days_used": last_bias_days,
        "i168_missing_hours": fallback_count,
        "i168_fallback_used_hours": fallback_count,
        "confidence": confidence,
        "confidence_code": confidence_code,
        "horizons": horizons,
    }


def _forecast_tomorrow(
    *,
    now_utc: datetime,
    zone: ZoneInfo,
    expected_starts: Sequence[datetime],
    cleaned_deltas: Mapping[int, float | None],
    median_weight: float,
) -> dict[str, Any]:
    """Estimate grid import only from closed observations. No synthetic default profile."""
    cutoff = as_utc(now_utc)
    today = cutoff.astimezone(zone).date()
    tomorrow = today + timedelta(days=1)
    history = _closed_history(
        {int(s.timestamp()): cleaned_deltas.get(int(s.timestamp())) for s in expected_starts},
        cutoff,
    )
    result: dict[str, Any] = {
        "target_date": tomorrow.isoformat(),
        "status": "insufficient_history",
        "confidence_code": "insufficient_history",
        "median_blend_weight": median_weight,
        "total_p10_kwh": None,  # Hourly quantiles do not define a daily interval.
        "total_p50_kwh": None,
        "total_p90_kwh": None,
        "hourly": [],
        "core_baseline_snapshot_id": None,
    }
    if not history:
        return result
    if cutoff.timestamp() - (max(history) + 3600) >= 86400:
        result.update(status="stale", confidence_code="stale")
        return result

    # Require at least one week of complete local days in the four-week lookback.
    complete_days = sum(
        all(int(slot.timestamp()) in history for slot in _day_starts(today - timedelta(days=d), zone))
        for d in range(1, 29)
    )
    result["complete_history_days"] = complete_days
    if complete_days < 7:
        return result

    bias_factor, bias_days = _causal_bias_factor(
        tomorrow, zone, history, median_weight=median_weight, cache={},
    )
    hourly = []
    fallback_count = 0
    for slot in _day_starts(tomorrow, zone):
        lo, point, hi, count, fallback = _raw_median_weighted_estimate(
            slot, zone, history, median_weight=median_weight,
        )
        if point is None:
            return result
        fallback_count += int(fallback)
        method = f"median_blend_{median_weight:.3f}" + ("_i168_fallback" if fallback else "")
        local = slot.astimezone(zone)
        hourly.append({
            "start": slot.isoformat(),
            "local_hour": (local.strftime("%H:%M UTC%z") if
                           local.replace(fold=0).utcoffset() != local.replace(fold=1).utcoffset()
                           else local.strftime("%H:%M")),
            "p10_kwh": round(lo * bias_factor, 4) if lo is not None else None,
            "p50_kwh": round(point * bias_factor, 4),
            "p90_kwh": round(hi * bias_factor, 4) if hi is not None else None,
            "sample_count": count,
            "method": method,
            "i168_fallback": fallback,
        })

    result.update(
        status="ready",
        bias_correction_factor=bias_factor,
        bias_correction_days_used=bias_days,
        i168_fallback_hours=fallback_count,
        confidence="reduced_due_to_i168_fallback" if fallback_count else "normal",
        confidence_code="reduced_i168_fallback" if fallback_count else "normal",
        total_p50_kwh=round(sum(row["p50_kwh"] for row in hourly), 2),
        hourly=hourly,
    )
    return result


def _yesterday_observer_check(
    *,
    now_utc: datetime,
    zone: ZoneInfo,
    stat_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Cross-check yesterday's total using ``ehx_core.observer_series.aggregate_day``."""
    y_date = (now_utc.astimezone(zone).date() - timedelta(days=1))
    win = local_day(y_date, zone)
    return aggregate_day(win, y_date.isoformat(), "import", (), stat_rows)


def _build_autonomy_payload(
    *,
    observer_safety: Mapping[str, Any],
    config: AddonConfig,
    queue_limits: GovernorLimits,
    store: MvpStore,
    eval_report: Mapping[str, Any],
    resolved_sources: Sequence[Any],
    quality_by_eid: Mapping[str, SourceQualityReport],
    solar_site: SolarSite | None,
    cycle_duration_ms: float,
    duplicate_guard: bool,
    fresh: bool,
) -> dict[str, Any]:
    active_sources = [s for s in resolved_sources if not s.excluded_duplicate]
    total_drops = sum(
        quality_by_eid[s.entity_id].counter_drop_count
        for s in active_sources
        if s.entity_id in quality_by_eid
    )
    has_pv = any(s.role == "pv" for s in active_sources)
    eval_days = float(eval_report.get("evaluated_days") or 0.0)
    daily_bias_pct = (
        ((eval_report.get("horizons") or {}).get("daily") or {}).get("local_model") or {}
    ).get("bias_pct")

    causal = eval_report.get("zero_future_leakage") is True
    gates = [
        {"gate_id": "fresh_meter", "passed": fresh, "actual": fresh, "threshold": True, "unit": "bool"},
        {"gate_id": "causal", "passed": causal, "actual": causal, "threshold": True, "unit": "bool"},
        {
            "gate_id": "history_coverage",
            "passed": eval_days >= 28.0,
            "actual": round(eval_days, 1),
            "threshold": 28.0,
            "unit": "days",
        },
        {
            "gate_id": "zero_counter_drops",
            "passed": total_drops == 0,
            "actual": int(total_drops),
            "threshold": 0,
            "unit": "count",
        },
        {
            "gate_id": "daily_bias_within_5pct",
            "passed": daily_bias_pct is not None and abs(float(daily_bias_pct)) < 5.0,
            "actual": round(float(daily_bias_pct), 2) if daily_bias_pct is not None else None,
            "threshold": 5.0,
            "unit": "%",
        },
        {
            "gate_id": "duplicate_guard_active",
            "passed": duplicate_guard,
            "actual": duplicate_guard,
            "threshold": True,
            "unit": "bool",
        },
        {
            "gate_id": "pv_night_sleep_classified",
            "passed": (solar_site is not None) if has_pv else True,
            "actual": solar_site is not None,
            "threshold": True,
            "unit": "bool",
        },
    ]

    levels = [
        {"level": "L0", "state": "active"},
        {"level": "L1", "state": "next_planned"},
        {"level": "L2", "state": "locked"},
        {"level": "L3", "state": "locked"},
        {"level": "L4", "state": "locked"},
    ]

    return {
        "current_level": "L0",
        "operating_mode": LOCKED_OPERATING_MODE,
        "control_enabled": False,
        "hardware_qualified": bool(observer_safety.get("hardware_qualified", False)),
        "sent_commands_count": int(observer_safety.get("physical_dispatches", 0)),
        "blocked_commands_count": store.denial_count(),
        "levels": levels,
        "readiness_gates": gates,
        "resources": {
            "process_rss_mb": _read_process_rss_mb(),
            "ram_budget_mb": queue_limits.ram_cap_mb,
            "ram_peak_budget_mb": 512,
            "compute_threads": config.compute_threads,
            "max_concurrent_jobs": queue_limits.max_concurrent_jobs,
            "sqlite_size_kb": store.db_size_kb(),
            "last_cycle_ms": cycle_duration_ms,
            "forecast_interval_minutes": config.forecast_interval_minutes,
            "avg_cpu_target_pct": 3.0,
        },
    }


def run_mvp_cycle(
    source: HaDataSource,
    config: AddonConfig,
    store: MvpStore,
    *,
    now: datetime | None = None,
    mode: str = "supervisor",
) -> dict[str, Any]:
    """Execute one complete L0 read-only MVP cycle and store results in SQLite."""
    t0 = perf_counter()
    gateway = SafeControlGateway()
    observer_safety = gateway.observer_status()
    if observer_safety["physical_control_supported"] or observer_safety["physical_dispatches"] != 0:
        raise RuntimeError("Safety invariant violated: physical control must stay disabled")

    limits = read_preference(store, mode, "resources") or RESOURCE_DEFAULTS
    queue = PriorityJobQueue(GovernorLimits(cpu_cap_pct=limits["cpu_pct"], ram_cap_mb=limits["ram_mib"],
                                             max_concurrent_jobs=config.compute_threads))
    if mode not in ("demo", "supervisor") or source.is_demo != (mode == "demo"):
        raise ValueError("data_source_mode_mismatch")
    revision = store.settings_revision(mode)
    selection = read_preference(store, mode, "meters")
    now_utc = as_utc(now or datetime.now(UTC)).replace(minute=0, second=0, microsecond=0)
    ok, reason = queue.enqueue("mvp_cycle", JobPriority.FORECAST_OPTIMIZATION, "mvp_forecast", now=now_utc)
    if not ok:
        raise RuntimeError(f"Resource governor deferred MVP job: {reason}")
    job = queue.dequeue(now=now_utc)

    try:
        ha_cfg = source.get_config()
        tz_name = str(ha_cfg.get("time_zone") or "UTC")
        zone = ZoneInfo(tz_name)
        lat = config.latitude_deg if config.latitude_deg is not None else ha_cfg.get("latitude")
        lon = config.longitude_deg if config.longitude_deg is not None else ha_cfg.get("longitude")
        solar_site = (
            SolarSite(float(lat), float(lon))
            if (isinstance(lat, (int, float)) and isinstance(lon, (int, float)))
            else None
        )

        # 1. Discover sources via HA Energy Panel (incl. optional battery/devices) + HA labels.
        energy_prefs = source.get_energy_prefs()
        energy_cands = parse_energy_prefs(energy_prefs)
        entity_registry = source.get_entity_registry()
        label_cands = discover_labeled_entities(source.get_label_registry(), entity_registry)
        candidates = merge_discovered_sources(energy_cands, label_cands)
        home = read_preference(store, mode, "home")
        candidates, registry = discover_home(source, candidates, entity_registry, home, selection)
        media, media_candidates = build_media(
            source, entity_registry, read_preference(store, mode, "media") or {}, now_utc, zone,
            energy_prefs=energy_prefs, electric_ids=tuple(c.entity_id for c in candidates),
        )
        reserved = {item["entity_id"] for item in media_candidates if item["reserved"]}

        # 2. Fetch 56 days of hourly Recorder statistics in safe chunks.
        window_end = now_utc
        window_start = window_end - timedelta(days=_LOOKBACK_DAYS)
        expected_starts = _build_hour_starts(window_start, window_end)
        all_ids = sorted({c.entity_id for c in candidates})
        raw_stats = (
            source.get_hourly_statistics(all_ids, window_start - _HOUR, window_end)
            if all_ids
            else {}
        )

        metadata = source.get_statistics_metadata(all_ids) if all_ids and hasattr(source, "get_statistics_metadata") else {}
        raw_stats, units, issues = normalize_statistics(candidates, raw_stats, metadata)
        # A registry reclassification must not put a gas or heat meter on the AC bus.
        for eid in reserved.intersection(all_ids):
            raw_stats[eid] = []
            issues[eid] = "role_conflict"
        role_by_eid: dict[str, str] = {}
        for c in candidates:
            role_by_eid.setdefault(c.entity_id, c.role)
        deltas_by_eid: dict[str, dict[int, float | None]] = {}
        sums_by_eid: dict[str, dict[int, float | None]] = {}
        drops_by_eid: dict[str, int] = {}
        for eid in all_ids:
            deltas, obs_sums, drops = extract_hourly_deltas(
                raw_stats.get(eid, ()),
                expected_starts=expected_starts,
                role=role_by_eid.get(eid),
                solar_site=solar_site,
            )
            deltas_by_eid[eid] = deltas
            sums_by_eid[eid] = obs_sums
            drops_by_eid[eid] = drops

        # 3. Deduplicate profiles, assess quality & build non-3D topology.
        resolved = detect_duplicate_sources(
            candidates,
            deltas_by_eid,
            threshold_pct=config.duplicate_diff_threshold_pct,
        )
        quality_by_eid: dict[str, SourceQualityReport] = {}
        sources_payload: list[dict[str, Any]] = []
        primary_sources, selection_issues = select_meter_sources(resolved, issues, selection)
        duplicate_guard = duplicate_guard_ready(resolved, issues, primary_sources, selection_issues)
        duplicate_pairs: list[dict[str, Any]] = []

        for r in resolved:
            q = assess_hourly_series_quality(
                r.entity_id,
                r.role,
                expected_starts,
                deltas_by_eid.get(r.entity_id, {}),
                counter_drop_count=drops_by_eid.get(r.entity_id, 0),
                solar_site=solar_site,
                observed_sums=sums_by_eid.get(r.entity_id),
            )
            # A cumulative reading has a time even without an adjacent sample.
            last = max((ts for ts, val in sums_by_eid[r.entity_id].items() if val is not None), default=None)
            last_delta = max((ts for ts, val in q.cleaned_deltas.items() if val is not None), default=None)
            last_end = datetime.fromtimestamp(last, UTC) + _HOUR if last is not None else None
            if r.entity_id in issues:
                state = "invalid"
            elif last_end is None:
                state = "unavailable"
            elif (now_utc - last_end >= timedelta(hours=24) or
                  last_delta is not None and now_utc.timestamp() - (last_delta + 3600) >= 86400):
                state = "stale"
            elif last_delta is None:
                state = "unavailable"
            else:
                state = "fresh"
            if state != "fresh":
                q = replace(q, status="fault", status_code="error")
            quality_by_eid[r.entity_id] = q
            entry = r.to_dict()
            entry.update(
                quality=q.to_dict(), unit=units[r.entity_id], issue=issues.get(r.entity_id),
                selected=primary_sources.get(r.role) == r.entity_id, state=state,
                latest_measurement=last_end.isoformat() if last_end else None,
            )
            sources_payload.append(entry)
            if r.excluded_duplicate:
                duplicate_pairs.append({
                    "duplicate_entity": r.entity_id,
                    "primary_entity": r.duplicate_of,
                    "role": r.role,
                    "profile_diff_pct": r.profile_diff_pct,
                    "correlation": r.correlation,
                })

        topology = build_energy_topology(resolved, quality_by_eid, duplicate_pairs)

        # 4. Run forecast, multi-zone tariff settlement & walk-forward self-evaluation.
        imp_eid = primary_sources.get("import")
        exp_eid = primary_sources.get("export")
        selected = next((e for e in sources_payload if e["role"] == "import" and e["selected"]), {})
        meter_state = selected.get("state", "unavailable" if not candidates else "invalid")
        weather_entity = read_preference(store, mode, "weather_entity")
        prices, weather = read_context(source, as_utc(now or datetime.now(UTC)), weather_entity)
        by_id = {r["entity_id"]: r for r in prices}
        tariffs = read_tariffs(store, mode)
        active = (read_preference(store, mode, "tariff") or {}).get("tariff_plan")
        resolved_rates = {plan: resolve_tariff(config, fields, exp_eid is not None, by_id)
                          for plan, fields in tariffs.items()}
        if active in resolved_rates:
            config = resolved_rates[active][0]
        home_candidates, home_status = resolve_home(registry, sources_payload, home)
        home_candidates = [r for r in home_candidates if r["entity_id"] not in reserved]
        if home_status.get("ac_boundary_confirmed"):
            actual = ac_sources({"sources": sources_payload, "primary_sources": primary_sources})
            home_status["ac_boundary_confirmed"] = read_preference(store, mode, "ac_sources") == actual
        clean = {eid: q.cleaned_deltas for eid, q in quality_by_eid.items()}
        energy = build_energy_profile(
            now_utc=now_utc, zone=zone, deltas_by_eid=clean,
            primary_sources=primary_sources, home=home_status, sources=sources_payload,
            config=replace(config, tariff_confirmed=False) if selection_issues.get("export") else config,
        )
        imp_clean = {}
        if imp_eid is not None:
            imp_clean = quality_by_eid[imp_eid].cleaned_deltas
            exp_clean = quality_by_eid[exp_eid].cleaned_deltas if exp_eid else None
            tomorrow = _forecast_tomorrow(
                now_utc=now_utc,
                zone=zone,
                expected_starts=expected_starts,
                cleaned_deltas=imp_clean,
                median_weight=config.median_blend_weight,
            )
            annotated_hourly, t_meta = annotate_tomorrow_tariffs(tomorrow.get("hourly", []), zone, config)
            tomorrow["hourly"] = annotated_hourly
            tomorrow.update(t_meta)
            eval_report = _evaluate_walk_forward(
                expected_starts,
                imp_clean,
                zone,
                median_weight=config.median_blend_weight,
            )
            bill = estimate_monthly_bill_tariffs(
                now_utc=now_utc,
                zone=zone,
                config=config,
                import_deltas=imp_clean,
                export_deltas=exp_clean,
                tomorrow_hourly=annotated_hourly,
                tomorrow_kwh_p50=tomorrow.get("total_p50_kwh"),
            )
            if selection_issues.get("export"):
                bill.update(status="export_unresolved", projected_month_bill=None, variable_cost=None,
                            month_to_date_cost=None, export_assumption="unresolved")
            yesterday = _yesterday_observer_check(
                now_utc=now_utc,
                zone=zone,
                stat_rows=raw_stats.get(imp_eid, ()),
            )
        else:
            tomorrow = {
                "target_date": (now_utc.astimezone(zone).date() + timedelta(days=1)).isoformat(),
                "total_p10_kwh": None,
                "total_p50_kwh": None,
                "total_p90_kwh": None,
                "hourly": [],
                "status": "no_import_source",
                "confidence_code": "insufficient_history",
            }
            eval_report = {
                "status": "insufficient_history",
                "reason": "Nie znaleziono licznika poboru energii (Panel Energia lub etykieta 'EffiHavex import').",
                "reason_code": "no_import_source",
                "reason_params": {},
                "evaluated_hours": 0,
                "confidence_code": "insufficient_history",
                "horizons": {},
            }
            bill = {
                "month": now_utc.astimezone(zone).strftime("%Y-%m"),
                "currency": config.tariff_currency,
                "tariff_plan": config.tariff_plan,
                "projected_month_bill": None,
                "month_to_date_kwh": None,
                "remaining_predicted_kwh": None,
                "zones": {},
                "status": "no_import_source",
            }
            yesterday = None

        slots = month_slots(now_utc, zone)
        advanced = read_preference(store, mode, "advanced_rates")
        extended = (extend_grid_history(source, slots, window_start, candidates, metadata, primary_sources, clean)
                    if tariffs or advanced else clean)
        comparison = compare_month(
            slots=slots, zone=zone, active=active, tariffs=tariffs, resolved=resolved_rates,
            primary=primary_sources, states=energy["states"], selection_issues=selection_issues, deltas=extended,
            advanced_rates=advanced, source=source,
        )
        issued = as_utc(now if now is not None else datetime.now(UTC))
        outlook = build_outlook(
            now_utc=issued, zone=zone, weather_states=weather, weather_entity=weather_entity,
            energy=energy, deltas_by_eid=clean, grid_forecast=tomorrow,
            classifications_by_eid={eid: q.classifications for eid, q in quality_by_eid.items()},
            solar_site=solar_site,
        )
        cycle_duration_ms = round((perf_counter() - t0) * 1000.0, 1)
        autonomy = _build_autonomy_payload(
            observer_safety=observer_safety,
            config=config,
            queue_limits=queue.limits,
            store=store,
            eval_report=eval_report,
            resolved_sources=resolved,
            quality_by_eid=quality_by_eid,
            solar_site=solar_site,
            cycle_duration_ms=cycle_duration_ms,
            duplicate_guard=duplicate_guard,
            fresh=meter_state == "fresh" and not selection_issues and tomorrow.get("total_p50_kwh") is not None,
        )

        def revision_id(value: Any) -> str:
            return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:24]

        summary: dict[str, Any] = {
            "schema_version": 2,
            "addon_version": ADDON_VERSION,
            "generated_at": issued.isoformat(),
            "issued_at": issued.isoformat(),
            "observation_cutoff": now_utc.isoformat(),
            "settings_revision": revision,
            "model_revision": MODEL_REVISION,
            "source_revision": revision_id([imp_eid, units.get(imp_eid), exp_eid, units.get(exp_eid)]),
            "configuration_revision": revision_id([revision, tz_name, config.median_blend_weight,
                                                   config.duplicate_diff_threshold_pct, config.tariff_confirmed,
                                                   config.tariff_plan, config.tariff_currency, str(config.flat_import_rate),
                                                   str(config.off_peak_import_rate), str(config.flat_export_rate),
                                                   str(config.monthly_fixed_charge)]),
            "availability": {
                "state": meter_state,
                "last_success": issued.isoformat(),
                "latest_measurement": selected.get("latest_measurement"),
            },
            "boundary": "grid_import",
            "whole_site_kwh": None,
            "currency_hint": ha_cfg.get("currency"),
            "selection_issues": selection_issues,
            "mode": mode,
            "is_demo": bool(source.is_demo),
            "time_zone": tz_name,
            "solar_site_configured": solar_site is not None,
            "safety": {
                "operating_mode": LOCKED_OPERATING_MODE,
                "label": "L0 — tylko odczyt (brak sterowania)",
                "physical_control_supported": observer_safety["physical_control_supported"],
                "hardware_qualified": observer_safety["hardware_qualified"],
                "effective_autonomy": observer_safety["effective_autonomy"],
                "physical_dispatches": observer_safety["physical_dispatches"],
            },
            "resource_budget": {
                "compute_threads": config.compute_threads,
                "forecast_interval_minutes": config.forecast_interval_minutes,
                "limits": dict(limits),
                "gpu_effective_pct": 0,
                "ram_target_normal_mb": limits["ram_mib"],
                "ram_target_training_mb": 512,
                "avg_cpu_target_pct": 3.0,
            },
            "media": media,
            "home": home_status,
            "energy": energy,
            "tariff_comparison": comparison,
            "outlook": outlook,
            "primary_sources": primary_sources,
            "duplicate_pairs": duplicate_pairs,
            "sources": sources_payload,
            "topology": topology,
            "autonomy": autonomy,
            "yesterday_observer_check": {
                "date": yesterday.get("date"),
                "value_kwh": yesterday.get("value"),
                "coverage": yesterday.get("coverage"),
                "source_type": yesterday.get("source_type"),
                "reason": yesterday.get("reason"),
            } if yesterday else None,
            "tomorrow_forecast": tomorrow,
            "monthly_bill": bill,
            "accuracy_evaluation": eval_report,
        }
        if not yesterday or yesterday.get("value") is None:
            previous = store.latest_success(mode, revision)
            if previous and previous.get("source_revision") == summary["source_revision"]:
                summary["historical_observation"] = previous.get("yesterday_observer_check")
                if not summary["availability"]["latest_measurement"]:
                    summary["availability"]["latest_measurement"] = previous["availability"]["latest_measurement"]
        summary["insights"] = build_insights(summary=summary, deltas_by_eid=clean, now_utc=now_utc, zone=zone)
        summary["learning"] = build_learning(
            summary=summary, deltas_by_eid=clean, now_utc=now_utc, zone=zone,
            config=read_preference(store, mode, "learning"),
        )
        if read_preference(store, mode, "resources"):
            autonomy["resources"]["ram_peak_budget_mb"] = limits["ram_mib"]
            summary["resource_budget"]["ram_target_training_mb"] = limits["ram_mib"]
        autonomy["resources"]["last_cycle_ms"] = round((perf_counter() - t0) * 1000, 1)
        summary["issued_accuracy"] = store.issued_accuracy(summary, imp_clean)
        run_id = store.save_run(summary)
        # Keep the registry out of historical snapshots, which only need active meters.
        summary["media_candidates"] = media_candidates
        summary["price_entities"] = prices
        summary["tariff_history"] = store.tariff_history(mode, comparison["month"])
        summary["home_candidates"] = home_candidates
        summary["run_id"] = run_id
        summary["accuracy_history"] = store.list_accuracy_trend(30, mode, revision)
        return summary
    finally:
        if job is not None:
            queue.complete(job.job_id)
