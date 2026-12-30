"""Capture voluntary, in-memory power changes. No occupancy, export or control path."""
from collections import deque
from datetime import timedelta
from math import isfinite
from uuid import uuid4

import probatio
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .ehx_core.engineering import Dimension
from .ehx_core.signatures import MAX_SAMPLES, repeated_steps
from .forecast_runtime import _power_sensor
from .sources import sensor_choices, sensor_dimension, sensor_options

_KEY = "meter_signatures"
_REGISTERED = HassKey[bool](f"{DOMAIN}.signatures")
_BASE = f"{DOMAIN}/signatures"


class SignatureController:
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.runtime = entry.runtime_data
        self.samples = deque(maxlen=MAX_SAMPLES)
        self.invalid_events = 0
        self.gap_markers = 0
        self.unsubscribe = None
        self.revision = uuid4().hex
        self.busy = False
        stored = entry.options.get(_KEY, {})
        if not isinstance(stored, dict) or stored.get("schema_version") != 1:
            stored = {}
        self.source = stored.get("source", "")
        self.labels = stored.get("labels", {})
        if not isinstance(self.source, str) or not self.source.startswith("sensor.") or not isinstance(self.labels, dict):
            self.source, self.labels = "", {}
        self.sync_pause()
        entry.async_on_unload(self.close)

    @callback
    def sync_pause(self):
        """A paused observer must not collect or bridge two sampling windows."""
        if self.runtime.observer.paused:
            self.close()
            self.revision = uuid4().hex
        elif self.source and not self.unsubscribe and not self.runtime.closed:
            self._listen()

    @callback
    def close(self):
        if self.unsubscribe:
            self.unsubscribe()
            self.unsubscribe = None
        self.samples.clear()

    def _eligible(self, state):
        return (state is not None and _power_sensor(state)
                and sensor_dimension(self.hass, state) is Dimension.POWER)

    def _listen(self):
        @callback
        def changed(event):
            if self.runtime.observer.paused:
                return
            state = event.data.get("new_state")
            if self.runtime.closed or event.data["entity_id"] != self.source:
                return
            if not self._eligible(state):
                self.invalid_events += 1
                self.gap_markers += 1
                return
            unit = state.attributes.get("unit_of_measurement")
            if unit not in ("W", "kW"):
                self.invalid_events += 1
                self.gap_markers += 1
                return
            try:
                kw = float(state.state) / (1000 if unit == "W" else 1)
            except (TypeError, ValueError):
                self.invalid_events += 1
                self.gap_markers += 1
                return
            if not isfinite(kw) or not 0 <= kw <= 1_000_000:
                self.invalid_events += 1
                self.gap_markers += 1
                return
            now = state.last_updated
            if self.samples and now <= self.samples[-1][0]:
                # Ignore duplicate/out-of-order timestamps instead of wiping history.
                self.invalid_events += 1
                return
            if self.samples and now - self.samples[-1][0] > timedelta(seconds=60):
                self.gap_markers += 1
            if not self.samples or now - self.samples[-1][0] >= timedelta(seconds=1):
                self.samples.append((now, kw))

        self.unsubscribe = async_track_state_change_event(self.hass, self.source, changed)

    def _save(self):
        self.hass.config_entries.async_update_entry(self.entry, options={
            **self.entry.options, _KEY: {"schema_version": 1, "source": self.source, "labels": self.labels},
        })
        self.revision = uuid4().hex

    async def request(self, command, message):
        if self.busy or self.runtime.closed or self.runtime.observer.paused:
            raise RuntimeError
        self.busy = True
        try:
            if command != "dashboard" and message["revision"] != self.revision:
                raise ValueError
            if command == "configure":
                source = message["source"]
                if source and (not source.startswith("sensor.") or len(source) > 255
                               or not self._eligible(self.hass.states.get(source))):
                    raise ValueError
                if source != self.source:
                    self.close()
                    self.source, self.labels = source, {}
                    if source:
                        self._listen()
                    self._save()
            snapshot = tuple(self.samples)
            revision = self.revision
            result = await self.hass.async_add_executor_job(repeated_steps, snapshot)
            if self.runtime.closed or self.runtime.observer.paused or revision != self.revision:
                raise RuntimeError
            if command == "confirm":
                key, label = message["key"], message["label"].strip()
                if (key not in {s["key"] for s in result["signatures"]} or len(label) > 64
                        or not label.isprintable() or label and key not in self.labels and len(self.labels) >= 24):
                    raise ValueError
                self.labels = {k: v for k, v in self.labels.items() if k != key}
                if label:
                    self.labels[key] = label
                self._save()
            for item in result["signatures"]:
                item["label"] = self.labels.get(item["key"])
            candidates = sensor_choices(self.hass, (self.source,))["power"]
            if not self.source:
                result["status"] = "disabled"
            elif not self._eligible(self.hass.states.get(self.source)):
                result["status"] = "unavailable"
            return {**result, "source": self.source, "revision": self.revision, "schema_version": 1,
                    "invalid_events": self.invalid_events, "gap_markers": self.gap_markers,
                    "sources": sensor_options([s for s in candidates if _power_sensor(s)]),
                    "last_sample": snapshot[-1][0].isoformat() if snapshot else None}
        finally:
            self.busy = False


@callback
def async_register_signature_commands(hass: HomeAssistant):
    if _REGISTERED in hass.data:
        return

    def register(command, fields):
        @websocket_api.websocket_command({"type": f"{_BASE}/{command}", **fields})
        @websocket_api.require_admin
        @websocket_api.async_response
        async def handler(hass, connection, message):
            runtime = next((e.runtime_data for e in hass.config_entries.async_entries(DOMAIN)
                            if e.state is ConfigEntryState.LOADED), None)
            if runtime is None:
                connection.send_error(message["id"], "unavailable", "Entry unavailable")
                return
            try:
                result = await runtime.signatures.request(command, message)
            except ValueError:
                connection.send_error(message["id"], "invalid_configuration", "Check the selected meter and revision")
            except RuntimeError:
                connection.send_error(message["id"], "unavailable", "Meter unavailable")
            else:
                connection.send_result(message["id"], result)
        websocket_api.async_register_command(hass, handler)

    field = probatio.Required
    register("dashboard", {})
    register("configure", {field("source"): str, field("revision"): str})
    register("confirm", {field("key"): str, field("label"): str, field("revision"): str})
    hass.data[_REGISTERED] = True
