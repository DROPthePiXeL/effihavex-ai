"""Deterministic L0 read-only MVP pipeline reusing ``ehx_core`` directly.

Pipeline stages:
  1. Discover HA Energy Panel (including optional battery/devices) + labeled sources, fetch hourly Recorder stats.
  2. Detect duplicate profiles (never double-count) & assess quality (PV night sleep via ``ehx_core.solar``).
  3. Aggregate local days via ``ehx_core.observer_series.aggregate_day``.
  4. Forecast tomorrow (``ehx_core.forecast_baseline.issue_forecast`` + median-weighted local estimator).
  5. Annotate multi-zone tariffs (``flat``/``G11``/``G12``/``G12w``) & settle monthly bill via ``ehx_core.tariffs.settle``.
  6. Walk-forward self-evaluation via ``ehx_core.forecast_weather.score_forecast``.
  7. Build non-3D topology, autonomy L0–L4 readiness gates, live resource telemetry, and persist in SQLite v3.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import ctypes
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from math import isfinite
from pathlib import Path
from statistics import fmean, median
import sys
from time import perf_counter
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ehx_core.engineering import Quantity, Unit
from ehx_core.forecast_baseline import BaselineOptions, ForecastRequest, HistoricalPoint, issue_forecast
from ehx_core.forecast_weather import score_forecast
from ehx_core.forecast_wire import BaselineModel, ForecastTarget
from ehx_core.observer_series import aggregate_day
from ehx_core.resource_governor import GovernorLimits, JobPriority, PriorityJobQueue
from ehx_core.safe_control import SafeControlGateway
from ehx_core.solar import SolarSite
from ehx_core.temporal import TimeInterval, as_utc, local_day

from .config import LOCKED_OPERATING_MODE, AddonConfig
from .data_quality import SourceQualityReport, assess_hourly_series_quality, extract_hourly_deltas
from .source_discovery import (
    build_energy_topology,
    detect_duplicate_sources,
    discover_labeled_entities,
    merge_discovered_sources,
    parse_energy_prefs,
)
from .store import MvpStore
from .supervisor_client import HaDataSource
from .tariff_engine import annotate_tomorrow_tariffs, estimate_monthly_bill_tariffs

ADDON_VERSION = "0.2.0-mvp.1"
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


def _resolve_tz(name: str | None) -> ZoneInfo:
    if name:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, KeyError, ValueError):
            pass
    return ZoneInfo("UTC")


def _build_hour_starts(start: datetime, end: datetime) -> list[datetime]:
    cur = as_utc(start).replace(minute=0, second=0, microsecond=0)
    limit = as_utc(end).replace(minute=0, second=0, microsecond=0)
    out: list[datetime] = []
    while cur < limit:
        out.append(cur)
        cur += _HOUR
    return out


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
    t_epoch = int(target_start.timestamp())
    same_weekday_vals: list[float] = []
    recent_same_hour_vals: list[float] = []
    has_i168 = False
    for d in range(1, lookback_days + 1):
        cand_local = t_local - timedelta(days=d)
        cand_utc = cand_local.astimezone(UTC)
        cand_epoch = int(cand_utc.timestamp())
        if cand_epoch >= t_epoch:
            continue
        val = cleaned_deltas.get(cand_epoch)
        if val is None or not isfinite(val):
            continue
        if d <= 14:
            recent_same_hour_vals.append(float(val))
        if d == 7:
            has_i168 = True
        if cand_local.weekday() == t_local.weekday():
            same_weekday_vals.append(float(val))

    used_i168_fallback = not has_i168
    if not same_weekday_vals and not recent_same_hour_vals:
        fallback_vals: list[float] = []
        for h_back in range(1, 7 * 24 + 1):
            v = cleaned_deltas.get(t_epoch - h_back * 3600)
            if v is not None and isfinite(v):
                fallback_vals.append(float(v))
        if not fallback_vals:
            return None, None, None, 0, True
        pool = sorted(fallback_vals)
        avg = fmean(fallback_vals)
        n = len(pool)
        p10 = pool[max(0, int((n - 1) * 0.10))]
        p90 = pool[min(n - 1, int((n - 1) * 0.90))]
        return round(max(0.0, p10), 4), round(max(0.0, avg), 4), round(max(0.0, p90), 4), n, True

    w = max(0.0, min(1.0, float(median_weight)))
    if same_weekday_vals and recent_same_hour_vals:
        med = median(same_weekday_vals)
        avg = fmean(recent_same_hour_vals)
        p50 = w * med + (1.0 - w) * avg
        pool = sorted(same_weekday_vals + recent_same_hour_vals)
    elif same_weekday_vals:
        p50 = median(same_weekday_vals)
        pool = sorted(same_weekday_vals)
    else:
        p50 = median(recent_same_hour_vals) if w >= 0.5 else fmean(recent_same_hour_vals)
        pool = sorted(recent_same_hour_vals)

    n = len(pool)
    p10 = pool[max(0, int((n - 1) * 0.10))]
    p90 = pool[min(n - 1, int((n - 1) * 0.90))]
    return round(max(0.0, p10), 4), round(max(0.0, p50), 4), round(max(0.0, p90), 4), n, used_i168_fallback


def _causal_bias_factor(
    target_local_date: Any,
    zone: ZoneInfo,
    cleaned_deltas: Mapping[int, float | None],
    *,
    median_weight: float,
    cache: dict[Any, tuple[float, int]],
    min_days: int = 3,
    max_days: int = 7,
    min_hours_per_day: int = 18,
    alpha: float = 0.45,
) -> tuple[float, int]:
    """Compute strictly causal multiplicative daily level correction from prior 3–7 days."""
    cached = cache.get(target_local_date)
    if cached is not None:
        return cached

    ratios: list[float] = []
    for d_back in range(max_days, 0, -1):
        past_date = target_local_date - timedelta(days=d_back)
        win = local_day(past_date, zone)
        day_starts = _build_hour_starts(win.start, win.end)
        actual_sum = 0.0
        raw_pred_sum = 0.0
        valid_hours = 0
        for s in day_starts:
            ts = int(s.timestamp())
            actual = cleaned_deltas.get(ts)
            if actual is None or not isfinite(actual):
                continue
            _, raw_p50, _, n, _ = _raw_median_weighted_estimate(
                s, zone, cleaned_deltas, median_weight=median_weight, lookback_days=28,
            )
            if raw_p50 is None or n == 0 or not isfinite(raw_p50):
                continue
            actual_sum += float(actual)
            raw_pred_sum += float(raw_p50)
            valid_hours += 1
        if valid_hours >= min_hours_per_day and raw_pred_sum > 1e-6:
            day_ratio = max(0.65, min(1.45, actual_sum / raw_pred_sum))
            ratios.append(day_ratio)

    if len(ratios) < min_days:
        result = (1.0, len(ratios))
    else:
        ewma = ratios[0]
        for r in ratios[1:]:
            ewma = alpha * r + (1.0 - alpha) * ewma
        med = median(ratios)
        blended = 0.5 * ewma + 0.5 * med
        result = (round(max(0.70, min(1.35, blended)), 4), len(ratios))
    cache[target_local_date] = result
    return result


def _baseline_with_fallback(
    slot_start: datetime,
    zone: ZoneInfo,
    cleaned_deltas: Mapping[int, float | None],
) -> tuple[float | None, bool, str]:
    """Return week-ago baseline ``i-168`` with explicit causal fallbacks on missing lag."""
    t_local = slot_start.astimezone(zone)
    t_epoch = int(slot_start.timestamp())

    w1_ts = int((t_local - timedelta(days=7)).astimezone(UTC).timestamp())
    w1_val = cleaned_deltas.get(w1_ts)
    if w1_val is not None and isfinite(w1_val):
        return float(w1_val), False, "i_168"

    older_weekly: list[float] = []
    for days_back in (14, 21, 28):
        cand_ts = int((t_local - timedelta(days=days_back)).astimezone(UTC).timestamp())
        if cand_ts >= t_epoch:
            continue
        v = cleaned_deltas.get(cand_ts)
        if v is not None and isfinite(v):
            older_weekly.append(float(v))
    if older_weekly:
        return float(median(older_weekly)), True, "older_weekly_lags"

    same_hour_vals: list[float] = []
    for days_back in range(1, 15):
        cand_ts = int((t_local - timedelta(days=days_back)).astimezone(UTC).timestamp())
        if cand_ts >= t_epoch:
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
    actuals: Sequence[float],
    preds: Sequence[float],
    block_size: int,
) -> tuple[list[float], list[float]]:
    a_blk: list[float] = []
    p_blk: list[float] = []
    for i in range(0, len(actuals) - block_size + 1, block_size):
        a_blk.append(sum(actuals[i : i + block_size]))
        p_blk.append(sum(preds[i : i + block_size]))
    return a_blk, p_blk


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
    """Strictly chronological walk-forward eval vs week-ago baseline (zero leakage)."""
    actuals: list[float] = []
    local_preds: list[float] = []
    baseline_preds: list[float] = []
    i168_missing_hours = 0
    i168_fallback_used_hours = 0
    bias_cache: dict[Any, tuple[float, int]] = {}
    last_factor = 1.0
    last_bias_days = 0

    warmup_hours = 14 * 24
    if len(expected_starts) < warmup_hours + _MIN_EVAL_DAYS * 24:
        return {
            "status": "insufficient_history",
            "reason": f"Wymagane co najmniej {14 + _MIN_EVAL_DAYS} dni historii do rzetelnej samooceny.",
            "reason_code": "insufficient_days",
            "reason_params": {"min_days": 14 + _MIN_EVAL_DAYS},
            "evaluated_hours": 0,
            "confidence_code": "normal",
            "horizons": {},
        }

    for slot_start in expected_starts[warmup_hours:]:
        ts = int(slot_start.timestamp())
        actual = cleaned_deltas.get(ts)
        if actual is None or not isfinite(actual):
            continue
        base_pred, base_used_fallback, _ = _baseline_with_fallback(slot_start, zone, cleaned_deltas)
        _, raw_p50, _, n, model_used_fallback = _raw_median_weighted_estimate(
            slot_start, zone, cleaned_deltas, median_weight=median_weight, lookback_days=28,
        )
        if base_pred is None or not isfinite(base_pred) or raw_p50 is None or n == 0:
            continue
        slot_date = slot_start.astimezone(zone).date()
        factor, days_used = _causal_bias_factor(
            slot_date, zone, cleaned_deltas, median_weight=median_weight, cache=bias_cache,
        )
        last_factor, last_bias_days = factor, days_used
        loc_p50 = max(0.0, float(raw_p50) * factor)

        if base_used_fallback or model_used_fallback:
            i168_missing_hours += 1
            i168_fallback_used_hours += 1
        actuals.append(float(actual))
        local_preds.append(loc_p50)
        baseline_preds.append(float(base_pred))

    if len(actuals) < 24:
        return {
            "status": "insufficient_history",
            "reason": "Zbyt mało parowanych godzin z historią sprzed 7 dni.",
            "reason_code": "insufficient_paired_hours",
            "reason_params": {"min_hours": 24},
            "evaluated_hours": len(actuals),
            "confidence_code": "normal",
            "horizons": {},
        }

    horizons: dict[str, dict[str, Any]] = {}
    for label, blk_size in (("hourly", 1), ("block_4h", _BLOCK_HOURS), ("daily", 24)):
        if blk_size == 1:
            a_seq, l_seq, b_seq = actuals, local_preds, baseline_preds
        else:
            a_seq, l_seq = _aggregate_blocks(actuals, local_preds, blk_size)
            _, b_seq = _aggregate_blocks(actuals, baseline_preds, blk_size)
        loc_m = _format_quality_metrics(a_seq, l_seq)
        base_m = _format_quality_metrics(a_seq, b_seq)
        delta_pp = (
            round(loc_m["wape_pct"] - base_m["wape_pct"], 2)
            if (loc_m["wape_pct"] is not None and base_m["wape_pct"] is not None)
            else None
        )
        horizons[label] = {
            "local_model": loc_m,
            "week_ago_baseline": base_m,
            "wape_delta_pp": delta_pp,
        }

    used_fb = i168_fallback_used_hours > 0
    return {
        "status": "ready",
        "method": f"median_blend(w={median_weight:.3f}, bias_corr) vs week_ago_baseline",
        "method_label_pl": "Mediana ważona z korektą dryftu vs ten sam dzień tydzień wcześniej",
        "reason_code": None,
        "reason_params": {},
        "evaluated_hours": len(actuals),
        "evaluated_days": round(len(actuals) / 24.0, 1),
        "zero_future_leakage": True,
        "bias_correction_enabled": True,
        "latest_bias_factor": last_factor,
        "bias_correction_days_used": last_bias_days,
        "i168_missing_hours": i168_missing_hours,
        "i168_fallback_used_hours": i168_fallback_used_hours,
        "confidence": "reduced_due_to_i168_fallback" if used_fb else "normal",
        "confidence_code": "reduced_i168_fallback" if used_fb else "normal",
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
    tomorrow_local_date = (now_utc.astimezone(zone).date() + timedelta(days=1))
    tomorrow_window = local_day(tomorrow_local_date, zone)
    tomorrow_starts = _build_hour_starts(tomorrow_window.start, tomorrow_window.end)
    if not tomorrow_starts:
        return {"target_date": tomorrow_local_date.isoformat(), "hourly": [], "total_p10_kwh": None, "total_p50_kwh": None, "total_p90_kwh": None}

    hist_points: list[HistoricalPoint] = []
    for slot_start in expected_starts[-(28 * 24):]:
        val = cleaned_deltas.get(int(slot_start.timestamp()))
        if val is None or not isfinite(val) or val < 0:
            continue
        hist_points.append(HistoricalPoint(
            observation_id=f"h_{int(slot_start.timestamp())}",
            signal_id="mvp:import",
            interval=TimeInterval(slot_start, slot_start + _HOUR),
            quantity=Quantity(Decimal(str(round(val, 6))), Unit.KW),
            available_at=slot_start + _HOUR,
            source="recorder_hourly_delta",
        ))

    baseline_snapshot_id = None
    fallback_by_ts: dict[int, tuple[float, float, float]] = {}
    if hist_points and tomorrow_starts[0] >= now_utc:
        req = ForecastRequest(
            signal_id="mvp:import",
            target=ForecastTarget.BASE_LOAD,
            issued_at=now_utc,
            intervals=tuple(TimeInterval(s, s + _HOUR) for s in tomorrow_starts),
            configuration_revision="mvp-v1",
            input_revision=f"obs-{len(hist_points)}",
            default=Quantity(Decimal("0.5"), Unit.KW),
            zone=zone,
        )
        snap = issue_forecast(req, hist_points, model=BaselineModel.SEASONAL, options=BaselineOptions())
        baseline_snapshot_id = snap.snapshot_id
        for pt in snap.points:
            p50_v = float(pt.p50.value)
            p10_v = float(pt.p10.value) if pt.p10 is not None else p50_v
            p90_v = float(pt.p90.value) if pt.p90 is not None else p50_v
            fallback_by_ts[int(pt.interval.start.timestamp())] = (p10_v, p50_v, p90_v)

    bias_cache: dict[Any, tuple[float, int]] = {}
    bias_factor, bias_days = _causal_bias_factor(
        tomorrow_local_date, zone, cleaned_deltas, median_weight=median_weight, cache=bias_cache,
    )

    hourly: list[dict[str, Any]] = []
    tot_p10 = tot_p50 = tot_p90 = 0.0
    i168_fallback_hours = 0
    for s in tomorrow_starts:
        p10, p50, p90, n, used_fallback = _raw_median_weighted_estimate(
            s, zone, cleaned_deltas, median_weight=median_weight,
        )
        method = f"median_blend_{median_weight:.3f}"
        if p50 is None:
            fb = fallback_by_ts.get(int(s.timestamp()))
            if fb is not None:
                p10, p50, p90 = fb
                method = "ehx_core_seasonal_fallback"
                used_fallback = True
            else:
                p10 = p50 = p90 = 0.0
                method = "cold_start_unavailable"
                used_fallback = True
        else:
            p10 = round(max(0.0, p10 * bias_factor), 4)
            p50 = round(max(0.0, p50 * bias_factor), 4)
            p90 = round(max(0.0, p90 * bias_factor), 4)
            if used_fallback:
                method = f"{method}_i168_fallback"
        if used_fallback:
            i168_fallback_hours += 1
        local_dt = s.astimezone(zone)
        hourly.append({
            "start": s.isoformat(),
            "local_hour": local_dt.strftime("%H:%M"),
            "p10_kwh": round(p10, 4),
            "p50_kwh": round(p50, 4),
            "p90_kwh": round(p90, 4),
            "sample_count": n,
            "method": method,
            "i168_fallback": used_fallback,
        })
        tot_p10 += p10
        tot_p50 += p50
        tot_p90 += p90

    return {
        "target_date": tomorrow_local_date.isoformat(),
        "median_blend_weight": median_weight,
        "bias_correction_factor": bias_factor,
        "bias_correction_days_used": bias_days,
        "i168_fallback_hours": i168_fallback_hours,
        "confidence": "reduced_due_to_i168_fallback" if i168_fallback_hours > 0 else "normal",
        "confidence_code": "reduced_i168_fallback" if i168_fallback_hours > 0 else "normal",
        "core_baseline_snapshot_id": baseline_snapshot_id,
        "total_p10_kwh": round(tot_p10, 2),
        "total_p50_kwh": round(tot_p50, 2),
        "total_p90_kwh": round(tot_p90, 2),
        "hourly": hourly,
    }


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
    duplicate_pairs: Sequence[Mapping[str, Any]],
    solar_site: SolarSite | None,
    cycle_duration_ms: float,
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

    gates = [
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
            "passed": True,
            "actual": len(duplicate_pairs),
            "threshold": 0,
            "unit": "duplicates",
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
        "blocked_commands_count": int(observer_safety.get("blocked_dispatches", 0)),
        "levels": levels,
        "readiness_gates": gates,
        "resources": {
            "process_rss_mb": _read_process_rss_mb(),
            "ram_budget_mb": 256,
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

    queue = PriorityJobQueue(GovernorLimits(cpu_cap_pct=75.0, ram_cap_mb=256, max_concurrent_jobs=config.compute_threads))
    now_utc = as_utc(now or datetime.now(UTC)).replace(minute=0, second=0, microsecond=0)
    ok, reason = queue.enqueue("mvp_cycle", JobPriority.FORECAST_OPTIMIZATION, "mvp_forecast", now=now_utc)
    if not ok:
        raise RuntimeError(f"Resource governor deferred MVP job: {reason}")
    job = queue.dequeue(now=now_utc)

    try:
        ha_cfg = source.get_config()
        tz_name = str(ha_cfg.get("time_zone") or "UTC")
        zone = _resolve_tz(tz_name)
        lat = config.latitude_deg if config.latitude_deg is not None else ha_cfg.get("latitude")
        lon = config.longitude_deg if config.longitude_deg is not None else ha_cfg.get("longitude")
        solar_site = (
            SolarSite(float(lat), float(lon))
            if (isinstance(lat, (int, float)) and isinstance(lon, (int, float)))
            else None
        )

        # 1. Discover sources via HA Energy Panel (incl. optional battery/devices) + HA labels.
        energy_cands = parse_energy_prefs(source.get_energy_prefs())
        label_cands = discover_labeled_entities(source.get_label_registry(), source.get_entity_registry())
        candidates = merge_discovered_sources(energy_cands, label_cands)

        # 2. Fetch 56 days of hourly Recorder statistics in safe chunks.
        window_end = now_utc
        window_start = window_end - timedelta(days=_LOOKBACK_DAYS)
        expected_starts = _build_hour_starts(window_start, window_end)
        all_ids = [c.entity_id for c in candidates]
        raw_stats = (
            source.get_hourly_statistics(all_ids, window_start - _HOUR, window_end)
            if all_ids
            else {}
        )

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
        primary_sources: dict[str, str] = {}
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
            quality_by_eid[r.entity_id] = q
            entry = r.to_dict()
            entry["quality"] = q.to_dict()
            sources_payload.append(entry)
            if r.excluded_duplicate:
                duplicate_pairs.append({
                    "duplicate_entity": r.entity_id,
                    "primary_entity": r.duplicate_of,
                    "role": r.role,
                    "profile_diff_pct": r.profile_diff_pct,
                    "correlation": r.correlation,
                })
            elif r.role not in primary_sources:
                primary_sources[r.role] = r.entity_id

        topology = build_energy_topology(resolved, quality_by_eid, duplicate_pairs)

        # 4. Run forecast, multi-zone tariff settlement & walk-forward self-evaluation.
        imp_eid = primary_sources.get("import")
        exp_eid = primary_sources.get("export")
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
                "confidence_code": "normal",
            }
            eval_report = {
                "status": "insufficient_history",
                "reason": "Nie znaleziono licznika poboru energii (Panel Energia lub etykieta 'EffiHavex import').",
                "reason_code": "no_import_source",
                "reason_params": {},
                "evaluated_hours": 0,
                "confidence_code": "normal",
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

        cycle_duration_ms = round((perf_counter() - t0) * 1000.0, 1)
        autonomy = _build_autonomy_payload(
            observer_safety=observer_safety,
            config=config,
            queue_limits=queue.limits,
            store=store,
            eval_report=eval_report,
            resolved_sources=resolved,
            quality_by_eid=quality_by_eid,
            duplicate_pairs=duplicate_pairs,
            solar_site=solar_site,
            cycle_duration_ms=cycle_duration_ms,
        )

        summary: dict[str, Any] = {
            "schema_version": 2,
            "addon_version": ADDON_VERSION,
            "generated_at": now_utc.isoformat(),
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
                "ram_target_normal_mb": 256,
                "ram_target_training_mb": 512,
                "avg_cpu_target_pct": 3.0,
            },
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
        run_id = store.save_run(summary)
        summary["run_id"] = run_id
        summary["accuracy_history"] = store.list_accuracy_trend(30)
        return summary
    finally:
        if job is not None:
            queue.complete(job.job_id)
