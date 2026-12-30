"""One explicit L0 worker request, isolated from the automation and planning bridge."""

from __future__ import annotations

import asyncio
from hashlib import sha256
from math import isfinite
import secrets
from time import monotonic

import probatio
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .ehx_core.compute import DatasetFeature, DatasetPurpose, DatasetSnapshot
from .worker_client import SeriesSummary, WorkerError, WorkerIncompatible, WorkerStale

_LOCK = HassKey[asyncio.Lock](f"{DOMAIN}.worker_trial")
_BASE = f"{DOMAIN}/worker_trial"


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
    return {
        "configured": configured, "remote": remote, "revision": revision, "enabled": observer.enabled,
        "ready": issue is None, "can_probe": can_probe, "reason": issue,
        "effective_autonomy": "l0", "physical_control_supported": False,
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
        return {"state": "ready", "engine_version": health.engine_version, "capability": capability,
                "elapsed_ms": round((monotonic() - start) * 1000, 1)}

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
    # WorkerClient negotiates capabilities and checks current() before submitting.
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
            return {"state": "succeeded", "count": result.result.count, "minimum": result.result.minimum,
                    "maximum": result.result.maximum, "mean": result.result.mean, "unit": "kWh",
                    "date": report["days"][0]["date"], "elapsed_ms": round((monotonic() - start) * 1000, 1)}
    finally:
        if ticket is not None and not finished:
            # Release only this bounded analytics job, including after a WS disconnect.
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

    def register(name: str) -> None:
        fields = {} if name == "status" else {
            probatio.Required("revision"): str, probatio.Required("confirm"): bool,
        }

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
            status = _status(entry.runtime_data)
            if name == "status":
                connection.send_result(msg["id"], status)
                return
            if (msg["confirm"] is not True or msg["revision"] != status["revision"]
                    or not status["can_probe" if name == "probe" else "ready"]):
                connection.send_error(msg["id"], "trial_unavailable", "Refresh the trial and confirm")
                return
            if lock.locked():
                connection.send_error(msg["id"], "busy", "Another trial is pending")
                return
            async with lock:
                task = entry.async_create_background_task(
                    hass, _run(entry, connection, status["revision"], probe=name == "probe"),
                    "EffiHavex single worker trial",
                )
                connection.subscriptions[msg["id"]] = task.cancel
                try:
                    result = await task
                except asyncio.CancelledError:
                    if asyncio.current_task().cancelling():
                        raise
                    connection.send_error(msg["id"], "cancelled", "Trial cancelled")
                except (ValueError, RuntimeError):
                    connection.send_error(msg["id"], "history_required", "Complete raw import day required")
                except (WorkerError, TimeoutError, OSError):
                    connection.send_error(msg["id"], "worker_failed", "Unable to verify worker response")
                else:
                    connection.send_result(msg["id"], result)
                finally:
                    connection.subscriptions.pop(msg["id"], None)

        websocket_api.async_register_command(hass, handler)

    for name in ("status", "probe", "run"):
        register(name)
