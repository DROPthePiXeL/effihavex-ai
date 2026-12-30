"""Deterministic L0 read-only MVP pipeline reusing ``ehx_core`` directly.

Pipeline stages:
  1. Discover HA Energy Panel + labeled sources, fetch hourly Recorder stats.
  2. Detect duplicate profiles (never double-count) & assess quality (PV night sleep via ``ehx_core.solar``).
  3. Aggregate local days via ``ehx_core.observer_series.aggregate_day``.
  4. Forecast tomorrow (``ehx_core.forecast_baseline.issue_forecast`` + median-weighted local estimator).
  5. Estimate end-of-month bill via ``ehx_core.tariffs.settle`` (Decimal exact).
  6. Walk-forward self-evaluation via ``ehx_core.forecast_weather.score_forecast``:
     hourly, 4-hour block, and daily WAPE / MAE / RMSE / Bias vs week-ago baseline.
  7. Persist snapshot, accuracy metrics, and source status in dedicated SQLite store.
"""

from __future__ import annotations

import calendar
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite
from statistics import fmean, median
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ehx_core.engineering import Quantity, Unit
from ehx_core.forecast_baseline import BaselineOptions, ForecastRequest, HistoricalPoint, issue_forecast
from ehx_core.forecast_wire import BaselineModel, ForecastTarget
from ehx_core.forecast_weather import score_forecast
from ehx_core.observer_series import aggregate_day
from ehx_core.resource_governor import GovernorLimits, JobPriority, PriorityJobQueue
from ehx_core.safe_control import SafeControlGateway
from ehx_core.solar import SolarSite
from ehx_core.tariffs import GridEnergy, PriceWindow, SettlementRule, TariffSchedule, settle
from ehx_core.temporal import TimeInterval, as_utc, local_day

from .config import LOCKED_OPERATING_MODE, AddonConfig
from .data_quality import SourceQualityReport, assess_hourly_series_quality, extract_hourly_deltas
from .source_discovery import (
    detect_duplicate_sources,
    discover_labeled_entities,
    merge_discovered_sources,
    parse_energy_prefs,
)
from .store import MvpStore
from .supervisor_client import HaDataSource

_HOUR = timedelta(hours=1)
_LOOKBACK_DAYS = 56
_MIN_EVAL_DAYS = 8
_BLOCK_HOURS = 4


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


def _median_weighted_estimate(
    target_start: datetime,
    zone: ZoneInfo,
    cleaned_deltas: Mapping[int, float | None],
    *,
    median_weight: float,
    lookback_days: int = 28,
) -> tuple[float | None, float | None, float | None, int]:
    """Strictly causal median-weighted local estimator for one UTC hour slot.

    Blends ``w * median(same_weekday_hour) + (1 - w) * mean(recent_same_hour)``,
    using only completed slots strictly before ``target_start``.
    """
    t_local = target_start.astimezone(zone)
    t_epoch = int(target_start.timestamp())
    same_weekday_vals: list[float] = []
    recent_same_hour_vals: list[float] = []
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
        if cand_local.weekday() == t_local.weekday():
            same_weekday_vals.append(float(val))

    if not same_weekday_vals and not recent_same_hour_vals:
        return None, None, None, 0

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
    return round(max(0.0, p10), 4), round(max(0.0, p50), 4), round(max(0.0, p90), 4), n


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
    if not actuals or len(actuals) != len(preds):
        return {"count": 0, "wape_pct": None, "mae_kwh": None, "rmse_kwh": None, "bias_kwh": None}
    q = score_forecast(actuals, preds)
    return {
        "count": q.count,
        "wape_pct": round(q.wape * 100.0, 2) if q.wape is not None else None,
        "mae_kwh": round(q.mae_kw, 4) if q.mae_kw is not None else None,
        "rmse_kwh": round(q.rmse_kw, 4) if q.rmse_kw is not None else None,
        "bias_kwh": round(q.bias_kw, 4) if q.bias_kw is not None else None,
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

    # First 14 days warm up median/weekday pool; evaluate the remaining window.
    warmup_hours = 14 * 24
    if len(expected_starts) < warmup_hours + _MIN_EVAL_DAYS * 24:
        return {
            "status": "insufficient_history",
            "reason": f"Wymagane co najmniej {14 + _MIN_EVAL_DAYS} dni historii do rzetelnej samooceny.",
            "evaluated_hours": 0,
            "horizons": {},
        }

    for slot_start in expected_starts[warmup_hours:]:
        ts = int(slot_start.timestamp())
        actual = cleaned_deltas.get(ts)
        if actual is None or not isfinite(actual):
            continue
        week_ago_ts = int((slot_start.astimezone(zone) - timedelta(days=7)).astimezone(UTC).timestamp())
        base_pred = cleaned_deltas.get(week_ago_ts)
        _, loc_p50, _, n = _median_weighted_estimate(
            slot_start, zone, cleaned_deltas, median_weight=median_weight, lookback_days=28,
        )
        if base_pred is None or not isfinite(base_pred) or loc_p50 is None or n == 0:
            continue
        actuals.append(float(actual))
        local_preds.append(float(loc_p50))
        baseline_preds.append(float(base_pred))

    if len(actuals) < 24:
        return {
            "status": "insufficient_history",
            "reason": "Zbyt mało parowanych godzin z historią sprzed 7 dni.",
            "evaluated_hours": len(actuals),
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

    return {
        "status": "ready",
        "method": f"median_blend(w={median_weight:.3f}) vs week_ago_baseline",
        "evaluated_hours": len(actuals),
        "evaluated_days": round(len(actuals) / 24.0, 1),
        "zero_future_leakage": True,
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

    # Also invoke canonical ehx_core.forecast_baseline.issue_forecast for provenance parity.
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

    hourly: list[dict[str, Any]] = []
    tot_p10 = tot_p50 = tot_p90 = 0.0
    for s in tomorrow_starts:
        p10, p50, p90, n = _median_weighted_estimate(s, zone, cleaned_deltas, median_weight=median_weight)
        method = f"median_blend_{median_weight:.3f}"
        if p50 is None:
            fb = fallback_by_ts.get(int(s.timestamp()))
            if fb is not None:
                p10, p50, p90 = fb
                method = "ehx_core_seasonal_fallback"
            else:
                p10 = p50 = p90 = 0.0
                method = "cold_start_unavailable"
        local_dt = s.astimezone(zone)
        hourly.append({
            "start": s.isoformat(),
            "local_hour": local_dt.strftime("%H:%M"),
            "p10_kwh": round(p10, 4),
            "p50_kwh": round(p50, 4),
            "p90_kwh": round(p90, 4),
            "sample_count": n,
            "method": method,
        })
        tot_p10 += p10
        tot_p50 += p50
        tot_p90 += p90

    return {
        "target_date": tomorrow_local_date.isoformat(),
        "median_blend_weight": median_weight,
        "core_baseline_snapshot_id": baseline_snapshot_id,
        "total_p10_kwh": round(tot_p10, 2),
        "total_p50_kwh": round(tot_p50, 2),
        "total_p90_kwh": round(tot_p90, 2),
        "hourly": hourly,
    }


def _estimate_monthly_bill(
    *,
    now_utc: datetime,
    zone: ZoneInfo,
    config: AddonConfig,
    import_deltas: Mapping[int, float | None],
    export_deltas: Mapping[int, float | None] | None,
    tomorrow_kwh_p50: float | None,
) -> dict[str, Any]:
    """Compute month-to-date measured cost + projected full-month bill using ``ehx_core.tariffs.settle``."""
    today = now_utc.astimezone(zone).date()
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    month_start_date = today.replace(day=1)
    month_start = local_day(month_start_date, zone).start
    month_end_date = today.replace(day=days_in_month)
    month_end = local_day(month_end_date, zone).end

    mtd_import_kwh = Decimal(0)
    mtd_export_kwh = Decimal(0)
    measured_days: list[float] = []
    cur_date = month_start_date
    while cur_date < today:
        win = local_day(cur_date, zone)
        day_starts = _build_hour_starts(win.start, win.end)
        day_imp = 0.0
        day_valid = 0
        day_exp = 0.0
        for s in day_starts:
            v = import_deltas.get(int(s.timestamp()))
            if v is not None and isfinite(v) and v >= 0:
                day_imp += v
                day_valid += 1
            if export_deltas is not None:
                ev = export_deltas.get(int(s.timestamp()))
                if ev is not None and isfinite(ev) and ev >= 0:
                    day_exp += ev
        if day_valid > 0:
            mtd_import_kwh += Decimal(str(round(day_imp, 6)))
            mtd_export_kwh += Decimal(str(round(day_exp, 6)))
            measured_days.append(day_imp)
        cur_date += timedelta(days=1)

    remaining_days = max(0, (month_end_date - today).days + 1)
    daily_forecast = (
        Decimal(str(round(tomorrow_kwh_p50, 4)))
        if (tomorrow_kwh_p50 is not None and tomorrow_kwh_p50 > 0)
        else (Decimal(str(round(fmean(measured_days), 4))) if measured_days else Decimal(0))
    )
    remaining_predicted_kwh = (daily_forecast * remaining_days).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    projected_import_kwh = mtd_import_kwh + remaining_predicted_kwh

    billing = TimeInterval(month_start, month_end)
    schedule = TariffSchedule(
        tariff_id="addon_flat_tariff",
        revision="mvp-1",
        published_at=month_start,
        currency=config.tariff_currency,
        windows=(PriceWindow(billing, config.flat_import_rate, config.flat_export_rate),),
        source="addon_config",
    )
    rule = SettlementRule(
        rule_id="addon_flat_rule",
        revision="mvp-1",
        effective=billing,
        currency=config.tariff_currency,
        fixed_charge=config.monthly_fixed_charge,
    )
    settlement = settle(
        schedule,
        rule,
        billing,
        (GridEnergy(billing, projected_import_kwh, mtd_export_kwh),),
        as_of=max(month_start, now_utc),
    )
    mtd_cost = (mtd_import_kwh * config.flat_import_rate - mtd_export_kwh * config.flat_export_rate).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return {
        "month": today.strftime("%Y-%m"),
        "currency": config.tariff_currency,
        "days_elapsed": len(measured_days),
        "days_remaining": remaining_days,
        "month_to_date_kwh": float(mtd_import_kwh.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "month_to_date_export_kwh": float(mtd_export_kwh.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "month_to_date_cost": float(mtd_cost),
        "remaining_predicted_kwh": float(remaining_predicted_kwh),
        "projected_month_kwh": float(projected_import_kwh.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "import_rate": float(config.flat_import_rate),
        "export_rate": float(config.flat_export_rate),
        "fixed_charge": float(config.monthly_fixed_charge),
        "export_credit": float(settlement.export_credit.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "projected_month_bill": float(settlement.amount_due),
        "calculation_engine": "ehx_core.tariffs.settle (Decimal)",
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


def run_mvp_cycle(
    source: HaDataSource,
    config: AddonConfig,
    store: MvpStore,
    *,
    now: datetime | None = None,
    mode: str = "supervisor",
) -> dict[str, Any]:
    """Execute one complete L0 read-only MVP cycle and store results in SQLite."""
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

        # 1. Discover sources via HA Energy Panel + HA labels.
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

        # 3. Deduplicate profiles & assess quality (with solar night-sleep classification for PV).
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

        # 4. Run forecast, monthly bill estimate, and walk-forward self-evaluation on primary import meter.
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
            eval_report = _evaluate_walk_forward(
                expected_starts,
                imp_clean,
                zone,
                median_weight=config.median_blend_weight,
            )
            bill = _estimate_monthly_bill(
                now_utc=now_utc,
                zone=zone,
                config=config,
                import_deltas=imp_clean,
                export_deltas=exp_clean,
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
            }
            eval_report = {
                "status": "insufficient_history",
                "reason": "Nie znaleziono licznika poboru energii (Panel Energia lub etykieta 'EffiHavex import').",
                "evaluated_hours": 0,
                "horizons": {},
            }
            bill = {
                "month": now_utc.astimezone(zone).strftime("%Y-%m"),
                "currency": config.tariff_currency,
                "projected_month_bill": None,
                "month_to_date_kwh": None,
                "remaining_predicted_kwh": None,
                "status": "no_import_source",
            }
            yesterday = None

        summary: dict[str, Any] = {
            "schema_version": 1,
            "addon_version": "0.1.0-mvp.1",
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
        return summary
    finally:
        if job is not None:
            queue.complete(job.job_id)
