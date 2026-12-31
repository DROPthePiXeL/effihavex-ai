"""Explicit L0 worker trials (single-day, multi-day summary, remote import forecast).

Isolated from the automation and planning bridge. Opening a view or saving
configuration never contacts the PC worker. Every remote operation requires
explicit, separate administrator consent bound to the current revision and
writes a persistent redacted record to SQLite ``decision_journal``.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from math import isfinite
from pathlib import Path
import secrets
from time import monotonic
from typing import Any

import probatio
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .ehx_core.compute import DatasetFeature, DatasetPurpose, DatasetSnapshot
from .ehx_core.import_forecast import (
    IMPORT_FORECAST_METHOD_VERSION,
    MIN_COMPLETE_DAYS,
    REMOTE_IMPORT_FORECAST_CAPABILITY,
    RemoteImportForecastRequest,
    RemoteImportForecastResult,
    extract_qualified_import_days,
    forecast_id_for,
)
from .ehx_core.temporal import as_utc
from .storage import OperationalStore
from .worker_client import SeriesSummary, WorkerError, WorkerIncompatible, WorkerStale

_LOCK = HassKey[asyncio.Lock](f"{DOMAIN}.worker_trial")
_BASE = f"{DOMAIN}/worker_trial"


def _store_path(hass: HomeAssistant, entry_id: str) -> Path:
    return Path(hass.config.path(".storage", f"{DOMAIN}-{entry_id}.sqlite3"))


def _read_journal(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    store = OperationalStore(path)
    return [
        entry for entry in store.read_decision_journal(limit=40)
        if entry["kind"] in ("worker_computation", "refusal")
    ]


def _append_journal(
    path: Path,
    *,
    kind: str,
    origin: str,
    outcome: str,
    revision: str,
    details: dict[str, Any],
    request_id: str | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    store = OperationalStore(path)
    store.append_decision_journal(
        occurred_at=dt_util.utcnow(),
        kind=kind,
        origin=origin,
        outcome=outcome,
        revision=revision[:64],
        request_id=request_id,
        payload=details,
    )


def _persist_remote_forecast(path: Path, source_id: str, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    store = OperationalStore(path)
    store.record_import_forecast(source_id, record)


def _status(runtime) -> dict:
    """This path is local. It never negotiates with a worker or scans Recorder."""
    observer = runtime.observer
    preview = observer._preview()
    configured = runtime.trial_client is not None
    remote = runtime.trial_remote
    issue = None
    if not observer.enabled:
        issue = "observer_disabled"
    elif not configured:
        issue = "not_configured"
    elif observer.paused or runtime.advisory.stopped:
        issue = "paused"
    elif runtime.effective_budget != runtime.resources.budget:
        issue = "pressure"
    can_probe = issue is None
    if can_probe and (not preview or preview["metric"] != "import" or preview["issue"]):
        issue = "meter_required"
    revision = sha256(
        f"{observer.revision}:{runtime.advisory.stop_generation}:{dt_util.now().date()}:"
        f"{observer.hass.config.time_zone}:{remote}:{configured}".encode()
    ).hexdigest()
    meta = getattr(runtime, "trial_meta", None) or {}
    return {
        "configured": configured,
        "remote": remote,
        "revision": revision,
        "enabled": observer.enabled,
        "ready": issue is None,
        "can_probe": can_probe,
        "reason": issue,
        "effective_autonomy": "l0",
        "physical_control_supported": False,
        "last_contact_at": meta.get("last_contact_at"),
        "last_engine_version": meta.get("last_engine_version"),
        "last_capabilities": list(meta.get("last_capabilities") or ()),
        "last_executor": meta.get("last_executor"),
        "last_result": meta.get("last_result"),
    }


def _import_value(report: dict, source_id: str) -> float:
    """A complete measured register delta. No derived power, statistics or ambiguous gaps."""
    if (report.get("status") != "checked" or report.get("source_id") != source_id
            or report.get("input_provenance") != "measured"
            or report.get("metric") != "import" or len(report.get("days", [])) != 1):
        raise ValueError
    day = report["days"][0]
    value = day["value"]
    if (day["unit"] != "kWh" or day["source_type"] != "history"
            or day.get("provenance") != "calculated" or day.get("raw_coverage") != 1
            or day["estimation_method"] != "counter_delta" or day["coverage"] != 1
            or day["reason"] or set(day["quality_flags"]) - {"sparse_distribution", "unit_changed"}
            or type(value) not in (int, float) or not isfinite(value) or value < 0):
        raise ValueError
    return float(value)


def _is_contiguous(dates: list[str]) -> bool:
    if len(dates) <= 1:
        return True
    from datetime import date as dt_date

    ordered = sorted(dt_date.fromisoformat(d) for d in dates)
    return all((b - a).days == 1 for a, b in zip(ordered, ordered[1:]))


def _update_meta(runtime, **kwargs: Any) -> None:
    meta = getattr(runtime, "trial_meta", None)
    if meta is None:
        meta = {}
        runtime.trial_meta = meta
    meta.update(kwargs)


async def _preview_scope(entry, connection, scope: str, days: int) -> dict[str, Any]:
    """Locally summarize exactly what would be sent to the PC worker. Zero PC contact."""
    runtime = entry.runtime_data
    status = _status(runtime)
    if not status["ready"]:
        raise ValueError(status["reason"] or "unavailable")
    if scope == "single_day":
        days = 1
    elif days not in (7, 30):
        raise ValueError("days must be 7 or 30 for multi-day scopes")
    report = await runtime.observer.history(connection.user.id, days)
    if scope == "single_day":
        value = _import_value(report, runtime.observer.binding["source_id"])
        return {
            "scope": scope, "days_requested": 1, "date_range": [report["days"][0]["date"], report["days"][0]["date"]],
            "data_type": "daily_import_kwh", "used_days": 1, "skipped_days": 0, "contiguous": True,
            "purpose": "single_day_verification", "revision": status["revision"], "preview_count": 1 if value >= 0 else 0,
            "capabilities_known": status["last_capabilities"],
        }
    qualified, skipped = extract_qualified_import_days(report.get("days", ()), data_cutoff=as_utc(dt_util.utcnow()))
    used_dates = [item.day for item in qualified]
    purpose = "multi_day_summary" if scope == "multi_day" else "next_day_import_forecast"
    supported = True
    fallback_hint = None
    if scope == "remote_forecast" and status["last_capabilities"]:
        if REMOTE_IMPORT_FORECAST_CAPABILITY not in status["last_capabilities"]:
            supported = False
            fallback_hint = "worker_lacks_remote_import_forecast"
    return {
        "scope": scope,
        "days_requested": days,
        "date_range": [used_dates[0], used_dates[-1]] if used_dates else None,
        "data_type": "daily_import_kwh",
        "used_days": len(qualified),
        "skipped_days": len(skipped),
        "contiguous": _is_contiguous(used_dates),
        "purpose": purpose,
        "revision": status["revision"],
        "min_required_days": MIN_COMPLETE_DAYS if scope == "remote_forecast" else 1,
        "capability_supported": supported,
        "fallback_hint": fallback_hint,
        "capabilities_known": status["last_capabilities"],
    }


async def _run(entry, connection, revision: str, *, probe: bool) -> dict:
    runtime = entry.runtime_data
    client, observer = runtime.trial_client, runtime.observer
    start = monotonic()
    wire_revision = secrets.token_hex(16)

    def current() -> str:
        if (entry.state is not ConfigEntryState.LOADED or entry.runtime_data is not runtime
                or runtime.trial_client is not client or not connection.user.is_admin):
            return ""
        status = _status(runtime)
        if revision != status["revision"] or not status["can_probe" if probe else "ready"]:
            return ""
        return wire_revision

    if not current():
        raise WorkerStale
    if probe:
        health = await client.health()
        capability = "dataset_summary" if runtime.trial_remote else "series_summary"
        if not current() or health.dataset_scope != runtime.trial_remote or capability not in health.capabilities:
            raise WorkerIncompatible
        _update_meta(
            runtime,
            last_contact_at=dt_util.utcnow().isoformat(),
            last_engine_version=health.engine_version,
            last_capabilities=list(health.capabilities),
        )
        return {
            "state": "ready", "engine_version": health.engine_version, "capability": capability,
            "capabilities": list(health.capabilities), "executor": "worker_pc",
            "elapsed_ms": round((monotonic() - start) * 1000, 1),
        }

    report = await observer.history(connection.user.id, 1)
    if not current():
        raise WorkerStale
    value = _import_value(report, observer.binding["source_id"])
    if runtime.trial_remote:
        payload = DatasetSnapshot.from_rows(
            purpose=DatasetPurpose.SUMMARY, features=(DatasetFeature.DAILY_IMPORT_KWH,),
            rows=((value,),), source_id=observer.binding["source_id"], pseudonym_key=secrets.token_bytes(32),
        )
        submit = client.submit_dataset_summary
    else:
        payload, submit = (value,), client.submit_summary
    ticket = None
    finished = False
    try:
        async with asyncio.timeout(10):
            ticket = await submit(payload, current_revision=current, lifetime=12.0)
            for _ in range(20):
                result = await client.poll(ticket, current_revision=current)
                if result.state not in ("queued", "running"):
                    finished = True
                    break
                await asyncio.sleep(0.25)
            if not current():
                raise WorkerStale
            if (result.state != "succeeded" or not isinstance(result.result, SeriesSummary)
                    or result.result != SeriesSummary(1, value, value, value)):
                raise WorkerIncompatible
            outcome = {
                "state": "succeeded", "count": result.result.count, "minimum": result.result.minimum,
                "maximum": result.result.maximum, "mean": result.result.mean, "unit": "kWh",
                "date": report["days"][0]["date"], "executor": "worker_pc",
                "elapsed_ms": round((monotonic() - start) * 1000, 1),
            }
            _update_meta(runtime, last_contact_at=dt_util.utcnow().isoformat(), last_executor="worker_pc", last_result=outcome)
            return outcome
    finally:
        if ticket is not None and not finished:
            try:
                async with asyncio.timeout(1):
                    await client.cancel(ticket, current_revision=lambda: wire_revision)
            except (TimeoutError, WorkerError, OSError):
                pass


async def _run_multi_day(entry, connection, revision: str, days: int) -> dict:
    runtime = entry.runtime_data
    client, observer = runtime.trial_client, runtime.observer
    start = monotonic()
    wire_revision = secrets.token_hex(16)

    def current() -> str:
        if (entry.state is not ConfigEntryState.LOADED or entry.runtime_data is not runtime
                or runtime.trial_client is not client or not connection.user.is_admin):
            return ""
        status = _status(runtime)
        if revision != status["revision"] or not status["ready"]:
            return ""
        return wire_revision

    if not current():
        raise WorkerStale
    report = await observer.history(connection.user.id, days)
    if not current():
        raise WorkerStale
    qualified, skipped = extract_qualified_import_days(report.get("days", ()), data_cutoff=as_utc(dt_util.utcnow()))
    if not qualified:
        raise ValueError("no qualified closed days available")
    values = tuple(float(item.kwh) for item in qualified)
    dates = [item.day for item in qualified]
    contiguous = _is_contiguous(dates)
    if runtime.trial_remote:
        payload = DatasetSnapshot.from_rows(
            purpose=DatasetPurpose.SUMMARY, features=(DatasetFeature.DAILY_IMPORT_KWH,),
            rows=((v,) for v in values), source_id=observer.binding["source_id"],
            pseudonym_key=secrets.token_bytes(32),
        )
        submit = client.submit_dataset_summary
    else:
        payload, submit = values, client.submit_summary
    ticket = None
    finished = False
    try:
        async with asyncio.timeout(15):
            ticket = await submit(payload, current_revision=current, lifetime=15.0)
            for _ in range(30):
                result = await client.poll(ticket, current_revision=current)
                if result.state not in ("queued", "running"):
                    finished = True
                    break
                await asyncio.sleep(0.25)
            if not current():
                raise WorkerStale
            if (result.state != "succeeded" or not isinstance(result.result, SeriesSummary)
                    or result.result.count != len(values)
                    or abs(result.result.minimum - min(values)) > 1e-6
                    or abs(result.result.maximum - max(values)) > 1e-6):
                raise WorkerIncompatible
            outcome = {
                "state": "succeeded",
                "scope": "multi_day",
                "days_requested": days,
                "used_days": len(qualified),
                "skipped_days": len(skipped),
                "contiguous": contiguous,
                "date_range": [dates[0], dates[-1]],
                "count": result.result.count,
                "minimum": result.result.minimum,
                "maximum": result.result.maximum,
                "mean": result.result.mean,
                "unit": "kWh",
                "executor": "worker_pc",
                "elapsed_ms": round((monotonic() - start) * 1000, 1),
            }
            _update_meta(runtime, last_contact_at=dt_util.utcnow().isoformat(), last_executor="worker_pc", last_result=outcome)
            return outcome
    finally:
        if ticket is not None and not finished:
            try:
                async with asyncio.timeout(1):
                    await client.cancel(ticket, current_revision=lambda: wire_revision)
            except (TimeoutError, WorkerError, OSError):
                pass


async def _run_remote_forecast(entry, connection, revision: str, days: int) -> dict:
    runtime = entry.runtime_data
    client, observer = runtime.trial_client, runtime.observer
    start = monotonic()
    wire_revision = secrets.token_hex(16)

    def current() -> str:
        if (entry.state is not ConfigEntryState.LOADED or entry.runtime_data is not runtime
                or runtime.trial_client is not client or not connection.user.is_admin):
            return ""
        status = _status(runtime)
        if revision != status["revision"] or not status["ready"]:
            return ""
        return wire_revision

    if not current():
        raise WorkerStale
    # Negotiate capabilities BEFORE reading or sending any forecast payload.
    health = await client.health()
    if not current():
        raise WorkerStale
    _update_meta(
        runtime,
        last_contact_at=dt_util.utcnow().isoformat(),
        last_engine_version=health.engine_version,
        last_capabilities=list(health.capabilities),
    )
    if REMOTE_IMPORT_FORECAST_CAPABILITY not in health.capabilities:
        raise WorkerIncompatible("capability_unsupported")

    report = await observer.history(connection.user.id, days)
    if not current():
        raise WorkerStale
    now = dt_util.utcnow()
    qualified, skipped = extract_qualified_import_days(report.get("days", ()), data_cutoff=as_utc(now))
    if len(qualified) < MIN_COMPLETE_DAYS:
        raise ValueError("insufficient_complete_days")
    zone = await dt_util.async_get_time_zone(observer.hass.config.time_zone)
    target_date = (as_utc(now).astimezone(zone).date() + timedelta(days=1)).isoformat()
    request = RemoteImportForecastRequest.from_qualified(
        qualified, target_date=target_date, pseudonym_key=secrets.token_bytes(32),
    )
    ticket = None
    finished = False
    try:
        async with asyncio.timeout(15):
            ticket = await client.submit_remote_import_forecast(request, current_revision=current, lifetime=15.0)
            for _ in range(30):
                result = await client.poll(ticket, current_revision=current)
                if result.state not in ("queued", "running"):
                    finished = True
                    break
                await asyncio.sleep(0.25)
            if not current():
                raise WorkerStale
            if result.state != "succeeded" or not isinstance(result.result, RemoteImportForecastResult):
                raise WorkerIncompatible("invalid_remote_forecast")
            remote_res = result.result
            if remote_res.dataset_snapshot_id != request.dataset_snapshot_id or remote_res.rows_used != len(qualified):
                raise WorkerIncompatible("snapshot_mismatch")
            issued_str = as_utc(now).isoformat(timespec="seconds")
            settings_rev = f"{observer.revision[:16]}:{observer.hass.config.time_zone}"
            source_id = str(observer.binding["source_id"])
            fid = forecast_id_for(
                source_id=source_id, target_date=target_date, issued_at=issued_str,
                data_cutoff=issued_str, method_version=remote_res.method_version,
                origin="worker_pc", settings_revision=settings_rev,
            )
            pred_str = format(Decimal(str(round(remote_res.predicted_kwh, 4))).normalize(), "f")
            last_str = format(Decimal(str(round(remote_res.baseline_last_day_kwh, 4))).normalize(), "f")
            sw_str = (
                format(Decimal(str(round(remote_res.baseline_same_weekday_kwh, 4))).normalize(), "f")
                if remote_res.baseline_same_weekday_kwh is not None else None
            )
            archived_record = {
                "schema_version": 1, "forecast_id": fid, "target": "grid_import", "unit": "kWh",
                "status": "ready", "reason": None, "target_date": target_date,
                "issued_at": issued_str, "data_cutoff": issued_str,
                "timezone": observer.hass.config.time_zone,
                "method_version": IMPORT_FORECAST_METHOD_VERSION, "origin": "worker_pc",
                "source_revision": observer.revision, "settings_revision": settings_rev,
                "predicted_kwh": "0" if Decimal(pred_str).is_zero() else pred_str,
                "baselines": {"last_qualified_day": last_str, "same_weekday": sw_str},
                "hourly_profile_kwh": None, "hourly_unavailable_reason": "remote_daily_series_only",
                "input_days_used": len(qualified), "input_days_skipped": len(skipped),
                "skipped_days": skipped, "input_dates": [item.day for item in qualified],
                "input_quality": "partial_window" if skipped else "complete_raw",
                "scope_note": "grid_import_only", "explanation_codes": ["worker_pc_remote_forecast"],
                "engine_version": health.engine_version,
            }
            path = _store_path(observer.hass, entry.entry_id)
            await observer.hass.async_add_executor_job(_persist_remote_forecast, path, source_id, archived_record)
            outcome = {
                "state": "succeeded",
                "scope": "remote_forecast",
                "target_date": target_date,
                "predicted_kwh": archived_record["predicted_kwh"],
                "unit": "kWh",
                "used_days": len(qualified),
                "skipped_days": len(skipped),
                "contiguous": _is_contiguous([item.day for item in qualified]),
                "engine_version": health.engine_version,
                "executor": "worker_pc",
                "elapsed_ms": round((monotonic() - start) * 1000, 1),
            }
            _update_meta(runtime, last_contact_at=dt_util.utcnow().isoformat(), last_executor="worker_pc", last_result=outcome)
            return outcome
    finally:
        if ticket is not None and not finished:
            try:
                async with asyncio.timeout(1):
                    await client.cancel(ticket, current_revision=lambda: wire_revision)
            except (TimeoutError, WorkerError, OSError):
                pass


@callback
def async_register_worker_trial(hass: HomeAssistant) -> None:
    if _LOCK in hass.data:
        return
    lock = hass.data[_LOCK] = asyncio.Lock()

    def register(name: str, fields: dict[Any, Any]) -> None:
        @websocket_api.websocket_command({"type": f"{_BASE}/{name}", **fields})
        @websocket_api.require_admin
        @websocket_api.async_response
        async def handler(hass, connection, msg):
            entries = [e for e in hass.config_entries.async_entries(DOMAIN)
                       if e.state is ConfigEntryState.LOADED and not e.runtime_data.closed]
            if len(entries) != 1:
                connection.send_error(msg["id"], "unavailable", "Entry unavailable")
                return
            entry = entries[0]
            runtime = entry.runtime_data
            status = _status(runtime)
            path = _store_path(hass, entry.entry_id)

            if name == "status":
                journal = await hass.async_add_executor_job(_read_journal, path)
                connection.send_result(msg["id"], {
                    **status, "events": list(runtime.trial_events), "journal": journal,
                })
                return

            if name == "preview":
                try:
                    preview = await _preview_scope(entry, connection, msg["scope"], msg.get("days", 7))
                except (ValueError, RuntimeError):
                    connection.send_error(msg["id"], "history_required", "Unable to build preview")
                    return
                connection.send_result(msg["id"], preview)
                return

            required_scope = {"run_multi_day": "multi_day", "run_forecast": "remote_forecast"}.get(name)
            if required_scope and msg.get("scope_confirm") != required_scope:
                connection.send_error(msg["id"], "trial_unavailable", "Separate consent required for this scope")
                return
            if (msg["confirm"] is not True or msg["revision"] != status["revision"]
                    or not status["can_probe" if name == "probe" else "ready"]):
                connection.send_error(msg["id"], "trial_unavailable", "Refresh the trial and confirm")
                return
            if lock.locked():
                connection.send_error(msg["id"], "busy", "Another trial is pending")
                return

            response_error: tuple[str, str] | None = None
            response_result: dict[str, Any] | None = None
            async with lock:
                events = runtime.trial_events
                outcome = "cancelled"
                journal_kind = "worker_computation"
                details: dict[str, Any] = {"operation": name, "scope": required_scope or ("probe" if name == "probe" else "single_day")}
                if name == "probe":
                    coro = _run(entry, connection, status["revision"], probe=True)
                elif name == "run":
                    coro = _run(entry, connection, status["revision"], probe=False)
                elif name == "run_multi_day":
                    days = msg["days"]
                    if days not in (7, 30):
                        connection.send_error(msg["id"], "invalid_format", "days must be 7 or 30")
                        return
                    details["days_requested"] = days
                    coro = _run_multi_day(entry, connection, status["revision"], days)
                else:
                    days = msg["days"]
                    if days not in (7, 30):
                        connection.send_error(msg["id"], "invalid_format", "days must be 7 or 30")
                        return
                    details["days_requested"] = days
                    coro = _run_remote_forecast(entry, connection, status["revision"], days)

                task = entry.async_create_background_task(hass, coro, "EffiHavex worker trial")
                connection.subscriptions[msg["id"]] = task.cancel
                try:
                    result = await task
                except asyncio.CancelledError:
                    if asyncio.current_task().cancelling():
                        raise
                    journal_kind = "refusal"
                    response_error = ("cancelled", "Trial cancelled")
                except (ValueError, RuntimeError):
                    outcome = "history_required"
                    journal_kind = "refusal"
                    response_error = ("history_required", "Complete raw import day required")
                except WorkerIncompatible as error:
                    outcome = "capability_unsupported" if "capability_unsupported" in str(error) else "worker_failed"
                    journal_kind = "refusal"
                    code = "capability_unsupported" if outcome == "capability_unsupported" else "worker_failed"
                    response_error = (code, "Worker capability unavailable or incompatible")
                except (WorkerError, TimeoutError, OSError):
                    outcome = "worker_failed"
                    journal_kind = "refusal"
                    response_error = ("worker_failed", "Unable to verify worker response")
                else:
                    outcome = result["state"]
                    for k in ("used_days", "skipped_days", "contiguous", "count", "mean", "minimum",
                              "maximum", "unit", "predicted_kwh", "engine_version", "capability", "elapsed_ms"):
                        if k in result:
                            details[k] = result[k]
                    response_result = result
                finally:
                    events.appendleft({"at": dt_util.utcnow().isoformat(), "operation": name, "outcome": outcome})
                    try:
                        await hass.async_add_executor_job(
                            lambda: _append_journal(
                                path, kind=journal_kind, origin="worker_pc",
                                outcome=outcome, revision=status["revision"], details=details,
                            )
                        )
                    except OSError:
                        pass
                    connection.subscriptions.pop(msg["id"], None)
            # Send reply only AFTER the lock is released and the journal is durable.
            if response_error is not None:
                connection.send_error(msg["id"], response_error[0], response_error[1])
            elif response_result is not None:
                connection.send_result(msg["id"], response_result)

        websocket_api.async_register_command(hass, handler)

    register("status", {})
    register("preview", {probatio.Required("scope"): str, probatio.Optional("days"): int})
    for cmd in ("probe", "run"):
        register(cmd, {probatio.Required("revision"): str, probatio.Required("confirm"): bool})
    for cmd in ("run_multi_day", "run_forecast"):
        register(cmd, {
            probatio.Required("revision"): str,
            probatio.Required("confirm"): bool,
            probatio.Required("scope_confirm"): str,
            probatio.Required("days"): int,
        })
