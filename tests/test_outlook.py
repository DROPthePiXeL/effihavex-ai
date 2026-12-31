"""Synthetic, fully offline HA weather and meter cases."""
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pytest

ADDON = Path(__file__).resolve().parents[1] / "effihavex_ai"
sys.path[:0] = [str(ADDON), str(ADDON / "vendor")]

from app.outlook import build_outlook  # noqa: E402
from ehx_core.solar import SolarSite  # noqa: E402

ZONE = ZoneInfo("Europe/Warsaw")
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
NOW = datetime(2026, 1, 15, 11, 45, tzinfo=UTC)
TARGET = datetime(2026, 1, 15, 23, tzinfo=UTC)


def _weather(**attrs):
    return {"entity_id": "weather.local", "state": "cloudy", "last_updated": NOW.isoformat(),
            "attributes": {"friendly_name": "Roof", "temperature_unit": "°C", "temperature": -1,
                           "private": "do_not_echo", **attrs}}


def _build(*, now=NOW, states=(), selected="weather.local", readings=None, grid=None, **extra):
    readings = readings or {}
    meters = {k: k for k in readings}
    if grid:
        meters["import"] = "grid_meter"
    return build_outlook(
        now_utc=now, zone=ZONE, weather_states=states, weather_entity=selected,
        energy={"sources": meters, "states": {k: "fresh" for k in meters}},
        deltas_by_eid=readings, grid_forecast=grid or {}, **extra,
    )


def _history(when=NOW):
    cutoff = when.replace(minute=0)
    return {int((cutoff - h * HOUR).timestamp()): 1.0 for h in range(1, 14 * 24 + 1)}


def test_current_ha_weather_is_not_a_forecast_or_household_demand():
    extra = {"entity_id": "sensor.outside", "state": "do_not_echo"}
    options = [_weather(), extra]
    off = _build(states=options, selected=None)
    assert off["weather"]["current"] is None
    result = _build(states=options)
    weather = result["weather"]
    assert weather["options"] == [{"entity_id": "weather.local", "name": "Roof"}]
    assert weather["current"]["temperature"] == -1 and weather["tomorrow"] is None
    assert result["home"]["total_kwh"] is result["pv"]["total_kwh"] is None
    assert "do_not_echo" not in json.dumps(result, allow_nan=False)


def test_forecast_selection_freshness_and_weather_gaps():
    values = [{"datetime": TARGET.isoformat(), "temperature": 5, "templow": 0, "condition": "sunny"}]
    weather = _weather(forecast=values, forecast_type="daily")
    assert _build(states=[weather])["weather"]["tomorrow"]["low"] == 0
    weather["last_updated"] = (NOW - DAY).isoformat()
    old = _build(states=[weather])["weather"]
    assert old["state"] == "stale" and old["current"] is old["tomorrow"] is None
    weather["attributes"].update(forecast_received_at=NOW.isoformat(), forecast_type="hourly")
    received = _build(states=[weather])["weather"]
    assert received["current"] is None and received["tomorrow"]["hours"] == 1
    weather["attributes"]["forecast"][0]["datetime"] = "2026-01-16T00:00:00"
    assert _build(states=[weather])["weather"]["tomorrow"] is None


def test_explicit_daily_date_is_local_and_hourly_weather_preserves_coverage():
    day = [{"datetime": "2026-01-16", "condition": "sunny"}]
    weather = _weather(forecast=day, forecast_type="daily", temperature_unit=None)
    selected = _build(states=[weather])["weather"]
    assert selected["tomorrow"]["condition"] == "sunny"
    assert "temperature" not in selected["current"]
    rows = [{"datetime": (TARGET + h * HOUR).isoformat(), "cloud_coverage": h * 10} for h in range(3)]
    weather = _weather(forecast=rows, forecast_type="hourly")
    forecast = _build(states=[weather])["weather"]["tomorrow"]
    assert forecast["hours"] == 3 and forecast["cloud_min"] == 0 and forecast["cloud_max"] == 20
    absent = _build(states=[weather], selected="weather.not_configured")["weather"]
    assert absent["tomorrow"] is None and absent["current"] is None


@pytest.mark.parametrize("target, slots", [(datetime(2026, 3, 29, tzinfo=ZONE), 23),
                                            (datetime(2026, 10, 25, tzinfo=ZONE), 25)])
def test_matching_utc_slots_on_dst_days_and_independent_meter_boundaries(target, slots):
    now = (target - 12 * HOUR).astimezone(UTC)
    history = _history(now)
    grid = {"status": "ready", "target_date": target.date().isoformat(), "total_p50_kwh": slots * 3,
            "hourly": [{"start": (target.astimezone(UTC) + h * HOUR).isoformat(), "p50_kwh": 3}
                       for h in range(slots)]}
    result = _build(now=now, grid=grid, readings={"pv": history, "home": dict.fromkeys(history, 2)})
    assert len({r["start"] for r in result["pv"]["hourly"]}) == slots
    assert [result[k]["total_kwh"] for k in ("pv", "home", "grid")] == [slots, 2 * slots, 3 * slots]


def test_unmatched_missing_stale_and_future_rows_never_create_measurements():
    history = _history()
    for ts in list(history):
        if datetime.fromtimestamp(ts, ZONE).hour == 11:
            history.pop(ts)
    for h in range(24):
        history[int((TARGET + HOUR * h).timestamp())] = 1234
    pv = _build(readings={"pv": history})["pv"]
    assert pv["total_kwh"] is None and pv["hourly"][11]["kwh"] is None
    assert pv["hourly"][10]["kwh"] == 1
    assert _build(readings={"pv": _history(NOW - 2 * DAY)})["pv"]["state"] == "stale"
    assert _build(readings={"pv": dict.fromkeys(_history(), 0)})["pv"]["total_kwh"] == 0


def test_matched_weather_at_peak_is_context_and_night_sleep_is_not_measured():
    history = _history()
    for ts in history:
        if datetime.fromtimestamp(ts, ZONE).hour == 12:
            history[ts] = 4
    flags = {ts: "natural_pv_night_sleep" for ts in history if datetime.fromtimestamp(ts, ZONE).hour == 1}
    for ts in flags:
        history[ts] = 0
    rows = [{"datetime": (TARGET + 12 * HOUR).isoformat(), "cloud_coverage": 90, "temperature": 7}]
    kwargs = dict(readings={"pv": history}, classifications_by_eid={"pv": flags}, solar_site=SolarSite(51, 20))
    plain = _build(**kwargs)["pv"]
    linked = _build(states=[_weather(forecast_type="hourly", forecast=rows)], **kwargs)["pv"]
    assert linked["total_kwh"] == plain["total_kwh"] == 26
    assert linked["hourly"][1]["provenance"] == "inferred"
    assert linked["peak"]["weather"]["cloud_coverage"] == 90
    assert linked["peak"]["kwh"] == 4
