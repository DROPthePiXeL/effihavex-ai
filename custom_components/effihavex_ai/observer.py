"""One explicitly approved registry source. No remote compute or actuator interface."""
from __future__ import annotations

import asyncio
from math import isfinite
from time import monotonic
from uuid import uuid4

import probatio
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import __version__ as CORE_VERSION
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from . import advisory_history
from .const import DOMAIN
from .development import async_build_info
from .ehx_core import OperatingMode
from .ehx_core.observer_series import AC_BRANCHES, ac_balance, supported

_KEY = "observer"
_REGISTERED = HassKey[bool](f"{DOMAIN}.observer")
_MODULES = ["overview", "setup-wizard", "device-management", "data-quality", "diagnostics", "export-center"]


def _metrics(state):
    if state is None or state.attributes.get("restored"):
        return []
    attrs = state.attributes
    unit = attrs.get("unit_of_measurement")
    kind, mode = attrs.get("device_class"), attrs.get("state_class")
    if unit in ("Wh", "kWh") and kind in (None, "energy") and mode in ("total_increasing", "total"):
        return ["import", "export"] + (["net"] if mode == "total" else [])
    if mode in (None, "measurement"):
        if unit in ("W", "kW") and kind in (None, "power"):
            return ["power"]
        if unit in ("°C", "°F", "K") and kind in (None, "temperature"):
            return ["temperature"]
    return []


def _value(state):
    try:
        value = float(state.state)
        return value if isfinite(value) else None
    except (ValueError, TypeError, OverflowError):
        return None


class Observer:
    """Entry-scoped approval, listener and a single bounded, coalesced Recorder job."""

    def __init__(self, hass, entry):
        self.hass, self.entry = hass, entry
        self.runtime = entry.runtime_data
        raw = entry.options.get(_KEY, {})
        valid = isinstance(raw, dict) and (not raw or raw.get("schema_version") == 1)
        self.paused = not valid or raw.get("paused", False) is not False
        binding = raw.get("binding") if valid else None
        self.binding = binding if isinstance(binding, dict) and all(
            isinstance(binding.get(k), str) for k in ("registry_id", "source_id", "metric", "unit", "entity_id")
        ) else None
        if self.binding and not supported(self.binding["metric"], self.binding["unit"]):
            self.binding = None
        self._valid_schema = valid and (binding is None or self.binding is not None)
        branches = raw.get("branches", {}) if valid else {}
        self._branches = branches if isinstance(branches, dict) and all(
            role in AC_BRANCHES and isinstance(v, str) for role, v in branches.items()) else {}
        self._balance = None
        if not self._valid_schema:
            self.paused = True
        self.revision = uuid4().hex
        self._job = self._key = self._cache = self._unsubscribe = self._listening = None
        self._waiters = 0
        self.last_input = self.last_error = self.latency_ms = None
        self.queries = self.hits = 0
        self.last_error = None if self._valid_schema else "unconfirmed"
        entry.async_on_unload(self.close)
        entry.async_on_unload(hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, self._registry_event))
        self._listen()

    @property
    def enabled(self):
        return self.runtime.modes.mode is OperatingMode.MONITOR and not self.runtime.closed

    def _entity(self):
        if self.binding:
            reg = er.async_get(self.hass).async_get(self.binding["registry_id"])
            if reg and reg.id == self.binding["registry_id"] and not reg.disabled and reg.domain == "sensor":
                return reg.entity_id
        return None

    @callback
    def _registry_event(self, event):
        if self.binding and self._entity() != self._listening and self.enabled and not self.paused:
            self._invalidate()
            self.last_input = None
            self._listen()
        elif event.data.get("action") == "remove" and event.data["entity_id"].startswith("sensor."):
            # A device may be replaced under a recycled entity_id while the form is open.
            self.revision = uuid4().hex

    def _listen(self):
        if self._unsubscribe:
            self._unsubscribe()
        self._unsubscribe = self._listening = None
        if not self.enabled or self.paused or not (entity_id := self._entity()):
            return
        self._listening = entity_id

        @callback
        def changed(event):
            self._preview()

        self._unsubscribe = async_track_state_change_event(self.hass, entity_id, changed)
        self._preview()

    def _preview(self):
        if not self.binding:
            return None
        entity_id = self._entity()
        state = self.hass.states.get(entity_id) if entity_id else None
        value = issue = None
        if self.paused or not self.enabled:
            issue = "paused"
        elif not entity_id:
            issue = "missing"
        elif not state or state.state in ("unknown", "unavailable") or state.attributes.get("restored"):
            issue = "unavailable"
        elif self.binding["unit"] != state.attributes.get("unit_of_measurement"):
            issue = "unit_changed"
        elif self.binding["metric"] not in _metrics(state) or (value := _value(state)) is None:
            issue = "invalid"
        else:
            self.last_input = state.last_reported.isoformat()
        return {k: self.binding[k] for k in ("source_id", "metric", "unit")} | {
            "entity_id": entity_id or self.binding["entity_id"], "value": value, "issue": issue,
        }

    def _invalidate(self):
        self.revision = uuid4().hex
        self._cache = self._key = self._balance = None
        if self._job:
            self._job.cancel()
        self._job = None
        self._waiters = 0

    @callback
    def close(self):
        self._invalidate()
        if self._unsubscribe:
            self._unsubscribe()
        self._unsubscribe = self._listening = None

    def _save(self):
        options = dict(self.entry.options)
        options[_KEY] = {"schema_version": 1, "paused": self.paused, "binding": self.binding,
                         "branches": self._branches}
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        self.last_error = self.last_input = self.latency_ms = None
        self._invalidate()
        self._listen()

    def _choices(self):
        for state in self.hass.states.async_all("sensor"):
            if not (metrics := _metrics(state)):
                continue
            reg = er.async_get(self.hass).async_get(state.entity_id)
            if reg and not reg.disabled and reg.platform != DOMAIN:
                yield {"entity_id": state.entity_id, "name": state.name[:128], "metrics": metrics,
                       "unit": state.attributes["unit_of_measurement"], "value": _value(state)}

    def configure(self, msg):
        if not self.enabled or self.paused or msg["revision"] != self.revision:
            raise ValueError
        state = self.hass.states.get(msg["entity_id"])
        reg = er.async_get(self.hass).async_get(msg["entity_id"])
        if (not reg or reg.domain != "sensor" or reg.entity_id != msg["entity_id"] or reg.disabled
                or reg.platform == DOMAIN or msg["metric"] not in _metrics(state)
                or msg["unit"] != state.attributes["unit_of_measurement"] or _value(state) is None):
            raise ValueError
        if self.binding and msg.get("replace") is not True:
            raise ValueError
        self.binding = {"registry_id": reg.id, "entity_id": reg.entity_id, "source_id": uuid4().hex,
                        "metric": msg["metric"], "unit": msg["unit"]}
        self._branches = {}
        self._save()

    def _balance_sources(self):
        resolved = {}
        registry = er.async_get(self.hass)
        for role in AC_BRANCHES:
            key = self._branches.get(role, "")
            if key in ("", "absent"):
                resolved[role] = key
            else:
                reg = registry.async_get(key)
                resolved[role] = reg.entity_id if reg and reg.id == key and not reg.disabled else ""
        return resolved

    async def balance(self, user_id, msg):
        preview = self._preview()
        names = msg["sources"]
        if (not preview or preview["issue"] or preview["metric"] != "import" or not self.enabled
                or self.revision != msg["revision"] or msg["confirmed"] is not True
                or set(names) != set(AC_BRANCHES) or names["load"] == "absent"):
            raise ValueError
        if self._job:
            raise RuntimeError
        seen = {preview["entity_id"]}
        keys, units = {}, {}
        for role in AC_BRANCHES:
            source = names[role]
            if source in ("absent", ""):
                keys[role] = source
                continue
            if not isinstance(source, str) or source in seen:
                raise ValueError
            reg = er.async_get(self.hass).async_get(source)
            state = self.hass.states.get(source)
            if (not reg or reg.domain != "sensor" or reg.entity_id != source or reg.disabled
                    or reg.platform == DOMAIN or "import" not in _metrics(state)):
                raise ValueError
            keys[role] = reg.id
            units[role] = state.attributes["unit_of_measurement"]
            seen.add(source)
        if keys != self._branches:
            self._branches = keys
            self._save()
        # One explicit request, up to seven single-day reads in sequence, no periodic work.
        revision = self.revision
        self._balance = None
        main = await self.history(user_id, 1)
        primary_day = main["days"][0]
        now = dt_util.utcnow()

        async def read_branches():
            rows = {}
            for role, unit in units.items():
                if self.revision != revision or self._balance_sources() != names:
                    raise RuntimeError
                self.queries += 1
                result = await advisory_history.async_read_observer_history(
                    self.hass, entity_id=names[role], source_id=role, unit=unit,
                    metric="export" if role == "export" else "import", now=now, days=1,
                )
                rows[role] = result["days"][0]
            return ac_balance(primary_day, {**keys, **rows})

        if self._job or not self._report(user_id):
            raise RuntimeError
        self._job = job = self.entry.async_create_background_task(
            self.hass, read_branches(), "EffiHavex AC balance")
        self._key = None
        try:
            async with asyncio.timeout(30):
                result = await job
            if self.revision != revision or self._balance_sources() != names or not self._report(user_id):
                raise RuntimeError
            self._balance = (names.copy(), result)
            return self.dashboard(user_id)
        except asyncio.CancelledError:
            if not asyncio.current_task().cancelling():
                raise RuntimeError from None
            raise
        except TimeoutError:
            self.last_error = "query_failed"
            raise RuntimeError from None
        finally:
            if self._job is job:
                self._job = None

    def _report(self, user_id):
        if self._cache:
            key, _, report = self._cache
            if (key[0] == user_id and key[1] == self.revision and key[2] == self.hass.config.time_zone
                    and key[3] == dt_util.now().date() and key[4] == self._entity()):
                return report
        return None

    async def history(self, user_id, days):
        preview = self._preview()
        if (not self.enabled or self.paused or not preview or preview["issue"] or days not in (1, 7, 30)
                or type(days) is not int):
            raise ValueError
        entity = preview["entity_id"]
        key = (user_id, self.revision, self.hass.config.time_zone, dt_util.now().date(), entity, days)
        if (self._cache and self._cache[0] == key and monotonic() - self._cache[1] < 60
                and (report := self._report(user_id))):
            self.hits += 1
            return report
        if self._job and self._key != key:
            raise RuntimeError
        if not self._job:
            self._key = key
            self.queries += 1
            self._job = self.entry.async_create_background_task(
                self.hass, advisory_history.async_read_observer_history(
                    self.hass, entity_id=entity, source_id=preview["source_id"], metric=preview["metric"],
                    unit=preview["unit"], now=dt_util.utcnow(), days=days,
                ), "EffiHavex observation",
            )
        task = self._job
        self._waiters += 1
        start = monotonic()
        try:
            async with asyncio.timeout(30):
                report = await asyncio.shield(task)
            if task is not self._job or self._entity() != entity or self._preview()["issue"]:
                raise RuntimeError
            self.latency_ms = round(1000 * (monotonic() - start), 2)
            self.last_error = report.get("reason")
            report["queried_at"] = dt_util.utcnow().isoformat()
            self._balance = None
            self._cache = (key, monotonic(), report)
            return report
        except asyncio.CancelledError:
            if task.cancelled() and not asyncio.current_task().cancelling():
                raise RuntimeError from None
            raise
        except TimeoutError:
            self.last_error = "query_failed"
            raise RuntimeError from None
        finally:
            if task is self._job:
                self._waiters -= 1
                if not self._waiters:
                    if not task.done():
                        task.cancel()
                    self._job = None

    def dashboard(self, user_id, *, export=False):
        build = async_build_info(self.hass)
        preview = self._preview()
        report = self._report(user_id)
        sources = self._balance_sources()
        balance = self._balance[1] if report and self._balance and self._balance[0] == sources else None
        shared = {"schema_version": 1, "core_version": CORE_VERSION, "version": build["integration"],
                  "paused": self.paused, "enabled": self.enabled, "worker": "disconnected" if self.enabled else None,
                  "worker_trial_configured": self.enabled and self.runtime.trial_client is not None,
                  "pending": int(self._job is not None and not self._job.done()), "last_error": self.last_error,
                  "balance": balance,
                  "modules": _MODULES + (["energy-flow"] if preview and preview["metric"] != "temperature" else []),
                  "effective_autonomy": "l0", "hardware_qualified": False, "physical_control_supported": False}
        if export:
            # Positive allowlist. No state labels, identifiers, private paths or raw intervals.
            return {**shared, "build": build["frontend"], "mode": self.runtime.modes.mode.value,
                    "safety": self.runtime.building.observer_status(),
                    "binding": {k: preview[k] for k in ("metric", "unit", "issue")} if preview else None,
                    "timings": {"history_ms": self.latency_ms, "queries": self.queries, "cache_hits": self.hits,
                                "listeners": int(bool(self._unsubscribe)), "retries": 0},
                    "history": None if not report else {
                        "status": report["status"], "reason": report.get("reason"),
                        "queried_at": report["queried_at"], "interval": report["interval"],
                        "metric": report["metric"], "boundary": report["boundary"],
                        "period_summary": report.get("period_summary"),
                        "days": [{k: d.get(k) for k in ("date", "value", "unit", "coverage", "reason",
                                  "quality_flags", "source_type", "provenance", "estimation_method")}
                                 for d in report["days"]]}}
        return {**shared, "binding": preview, "revision": self.revision, "last_input": self.last_input,
                "balance_sources": sources,
                "sources": list(self._choices()) if self.enabled and not self.paused else [], "history": report}


@callback
def async_register_observer(hass):
    if _REGISTERED in hass.data:
        return

    def register(name, fields):
        @websocket_api.websocket_command({"type": f"{DOMAIN}/observer/{name}", **fields})
        @websocket_api.require_admin
        @websocket_api.async_response
        async def handler(hass, connection, msg):
            entries = [e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED]
            if len(entries) != 1:
                connection.send_error(msg["id"], "unavailable", "Entry unavailable")
                return
            observer = entries[0].runtime_data.observer
            user_id = connection.user.id
            try:
                if name in {"history", "balance"}:
                    task = asyncio.current_task()
                    connection.subscriptions[msg["id"]] = task.cancel
                    try:
                        if name == "balance":
                            data = await observer.balance(user_id, msg)
                        else:
                            data = await observer.history(user_id, msg["days"])
                    finally:
                        connection.subscriptions.pop(msg["id"], None)
                else:
                    if name == "save":
                        observer.configure(msg)
                    elif name == "pause":
                        if (not observer.enabled or not observer._valid_schema
                                or msg.get("revision", observer.revision) != observer.revision):
                            raise ValueError
                        observer.paused = msg["paused"]
                        observer._save()
                        observer.runtime.signatures.sync_pause()
                    data = observer.dashboard(user_id, export=name == "export")
            except ValueError:
                connection.send_error(msg["id"], "invalid_configuration", "Check approved source and revision")
            except RuntimeError:
                connection.send_error(msg["id"], "unavailable", "Observation unavailable or busy")
            else:
                if not connection.user.is_admin or observer.runtime.closed:
                    connection.send_error(msg["id"], "unauthorized", "Access changed")
                    return
                connection.send_result(msg["id"], data)

        websocket_api.async_register_command(hass, handler)

    field = probatio.Required
    register("dashboard", {})
    register("save", {field("entity_id"): str, field("unit"): str, field("metric"): str, field("revision"): str,
                      probatio.Optional("replace"): bool})
    register("pause", {field("paused"): bool, probatio.Optional("revision"): str})
    register("history", {field("days"): int})
    register("balance", {field("revision"): str, field("confirmed"): bool, field("sources"): dict})
    register("export", {})
    hass.data[_REGISTERED] = True
