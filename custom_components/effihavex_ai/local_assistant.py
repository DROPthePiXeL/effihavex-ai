"""Local read-only questions over currently authorized HA dashboards."""
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from math import isfinite
from typing import Protocol

import probatio
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .ehx_core import MeasurementPolicy, RawMeasurement, Unit, normalize_measurement
from .forecast_runtime import ForecastUnavailable, StaleForecastSettings
from .runtime import Runtime

_REGISTERED = HassKey[bool](f"{DOMAIN}.assistant_registered")


class Topic(StrEnum):
    GRID = "grid"
    SOLAR = "solar"
    PRICES = "prices"
    FORECAST = "forecast"
    BATTERY = "battery"
    ADVICE = "advice"
    QUALITY = "quality"
    DIAGNOSTICS = "diagnostics"


@dataclass(frozen=True, slots=True)
class Fact:
    key: str
    value: str | float | int
    unit: str = ""


class EvidenceProvider(Protocol):
    """Provider-neutral structured facts. A renderer receives no HA credentials."""
    async def answer(self, topic: Topic) -> tuple[Fact, ...]: ...


class LocalEvidence:
    def __init__(self, hass: HomeAssistant, runtime: Runtime) -> None:
        self.hass = hass
        self.runtime = runtime

    async def answer(self, topic: Topic) -> tuple[Fact, ...]:
        rt = self.runtime
        if rt.closed or rt.forecasts is None or rt.tariffs is None or rt.advisory is None:
            raise ForecastUnavailable
        facts = []
        if topic is Topic.SOLAR:
            entity = rt.forecasts.learning_sources.get("pv")
            state = self.hass.states.get(entity) if entity else None
            if state is not None:
                now = dt_util.utcnow()
                measurement = normalize_measurement(
                    RawMeasurement(
                        entity, "home_assistant", state.state,
                        state.attributes.get("unit_of_measurement"), state.last_reported, now,
                        rt.forecasts.revision,
                    ),
                    MeasurementPolicy(Unit.KW, timedelta(minutes=15)),
                    evaluated_at=now,
                )
                if measurement.quantity is None or measurement.observed_at is None:
                    return ()
                value = float(measurement.quantity.value)
                if isfinite(value) and 0 <= value <= 1_000_000:
                    facts.append(Fact("solar", value, "kW"))
                    facts.append(Fact("observed", measurement.observed_at.isoformat()))
        elif topic is Topic.FORECAST:
            report = await rt.forecasts.async_generate(rt.forecasts.revision)
            for target in report["targets"]:
                if target["points"] and target["points"][0]["kw"] is not None:
                    if not facts:
                        facts.append(Fact("start", target["points"][0]["start"]))
                    facts.append(Fact(target["role"], target["points"][0]["kw"], "kW"))
        elif topic is Topic.PRICES:
            tariff = rt.tariffs.dashboard()
            quote, estimate = tariff["quote"], tariff["estimate"]
            if quote:
                for key in ("import_price", "export_price"):
                    rate = quote[key]
                    if rate["status"] == "ready" and rate["value"] is not None:
                        facts.append(Fact(key, rate["value"], quote["currency"] + "/kWh"))
            if estimate and estimate["net_cost"] is not None:
                facts.append(Fact("net_cost", estimate["net_cost"], estimate["currency"]))
                facts.append(Fact("duration", estimate["duration_minutes"], "min"))
        else:
            dash = await rt.advisory.async_dashboard()
            live = dash["monitoring"]
            if topic is Topic.GRID and live["grid"]:
                facts = [Fact(key, live["grid"][key], "kW") for key in ("import_kw", "export_kw")]
                facts.append(Fact("observed", live["grid"]["observed_at"]))
            elif topic is Topic.BATTERY:
                for key in ("battery_power", "soc"):
                    role = live["roles"].get(key)
                    if role and role["status"] == "ready":
                        facts.append(Fact(key, role["value"], role["unit"]))
            elif topic is Topic.QUALITY:
                facts = [Fact("quality", live["status"]), Fact("issues", len(live["issues"]))]
                facts.extend(Fact(k, v["status"]) for k, v in live["roles"].items() if v["status"] != "ready")
            elif topic is Topic.ADVICE:
                if dash["stopped"]:
                    facts.append(Fact("status", "advisory_stopped"))
                elif rec := dash["recommendation"]:
                    facts.append(Fact("reason", rec["reason"]))
                    if rec["proposed_kw"] is not None:
                        facts.extend((Fact("action", rec["action"]), Fact("power", rec["proposed_kw"], "kW"),
                                      Fact("expires", rec["expires_at"])))
            elif topic is Topic.DIAGNOSTICS:
                facts = [Fact("version", dash["integration_version"]), Fact("mode", dash["mode"]),
                         Fact("health", dash["health"]["message"] or "ready"), Fact("worker", dash["worker"]["status"])]
        return tuple(facts)


@websocket_api.websocket_command({"type": f"{DOMAIN}/assistant/query", probatio.Required("topic"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def _query(hass, connection, message):
    entry = next((e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED), None)
    if entry is None:
        connection.send_error(message["id"], "unavailable", "Entry unavailable")
        return
    runtime = entry.runtime_data
    try:
        topic = Topic(message["topic"])
        facts = await LocalEvidence(hass, runtime).answer(topic)
    except (ValueError, ForecastUnavailable, StaleForecastSettings, RuntimeError):
        connection.send_error(message["id"], "unavailable", "Question or data unavailable")
        return
    if runtime.closed:
        connection.send_error(message["id"], "unavailable", "Entry unavailable")
        return
    connection.send_result(message["id"], {
        "schema_version": 1, "topic": topic, "as_of": dt_util.utcnow().isoformat(),
        "facts": [{"key": f.key, "value": f.value, "unit": f.unit} for f in facts],
    })


@callback
def async_register_assistant_commands(hass: HomeAssistant) -> None:
    if _REGISTERED not in hass.data:
        websocket_api.async_register_command(hass, _query)
        hass.data[_REGISTERED] = True
