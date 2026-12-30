"""Synthetic, closed-interval observations in the stand-alone HAOS package."""
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pytest

ADDON = Path(__file__).resolve().parents[1] / "effihavex_ai"
sys.path[:0] = [str(ADDON), str(ADDON / "vendor")]

from app.config import AddonConfig  # noqa: E402
from app.energy_profile import build_energy_profile  # noqa: E402

ZONE = ZoneInfo("Europe/Warsaw")
HOUR = timedelta(hours=1)
MIDNIGHT = datetime(2026, 1, 2, tzinfo=ZONE).astimezone(UTC)


def _readings(start, *values):
    return {int((start + n * HOUR).timestamp()): value for n, value in enumerate(values)}


def _profile(when, readings, mains, *, bindings=(), states=None, confirmed=False, mirrors=(), zone=ZONE):
    config = (AddonConfig(tariff_confirmed=True, tariff_currency="EUR", flat_import_rate="1.11",
                          flat_export_rate="0.2", monthly_fixed_charge="10")
              if confirmed else AddonConfig())
    mapped = [dict(role=role, entity_id=eid, name=eid, kind="ev", room="Garage", issue=None,
                   state=(states or {}).get(eid, "fresh")) for role, eid in bindings]
    sources = [dict(role=role, entity_id=eid, state=(states or {}).get(eid, "fresh"),
                    excluded_duplicate=eid in mirrors)
               for role, eid in set(mains.items()) | set(bindings)]
    return build_energy_profile(now_utc=when, zone=zone, deltas_by_eid=readings,
                                primary_sources=mains, sources=sources,
                                home={"bindings": mapped}, config=config)


def test_closed_hours_zero_missing_stale_and_unconfirmed_price():
    result = _profile(MIDNIGHT + 2.5 * HOUR, {"g": _readings(MIDNIGHT, None, 0, 900)}, {"import": "g"})
    assert result["currency"] is result["cost_scope"] is None
    today = result["periods"]["today"]
    assert today["totals"]["import"] is None and today["coverage"]["import"] == 0.5
    assert [r["import"] for r in today["series"]] == [None, 0]
    assert all(r["import_rate"] is r["cost"] is None for r in today["series"])
    assert result["periods"]["hour"]["totals"]["import"] == 0
    assert result["periods"]["hour"]["totals"]["home"] is None
    stale = _profile(MIDNIGHT, {}, {"import": "g"}, states={"g": "stale"})
    assert stale["states"]["import"] == "stale"
    assert stale["periods"]["today"]["hours"] == 0
    assert stale["periods"]["today"]["totals"]["import"] is None
    json.dumps(result, allow_nan=False)
    # An offset local midnight must never shift a UTC meter's hourly samples.
    offset = _profile(MIDNIGHT + HOUR, {"g": _readings(MIDNIGHT, 2)}, {"import": "g"},
                      confirmed=True, zone=ZoneInfo("Asia/Kolkata"))
    assert offset["periods"]["hour"]["cost"] == 2.22
    assert offset["periods"]["today"]["cost"] is None


def test_metered_home_submeters_and_storage_are_not_added_to_grid_or_cost():
    mains = {"import": "g", "export": "e", "pv": "p", "home_load": "h",
             "battery_charge": "c", "battery_discharge": "d"}
    bindings = [("home_load", "h"), ("device", "ev"), ("device", "mirror")]
    readings = {eid: _readings(MIDNIGHT, amount) for eid, amount in
                {"g": 1, "e": 0.5, "p": 2, "h": 2.25, "c": 0.25, "d": 0, "ev": 1, "mirror": 1}.items()}
    result = _profile(MIDNIGHT + HOUR, readings, mains, bindings=bindings, confirmed=True, mirrors={"mirror"})
    period = result["periods"]["today"]
    assert result["cost_scope"] == "net" and period["cost"] == 1.01
    assert period["totals"] == {"import": 1, "export": 0.5, "pv": 2, "home": 2.25,
                                "battery_charge": 0.25, "battery_discharge": 0}
    assert period["home_provenance"] == "measured"
    assert [(d["name"], d["room"], d["kwh"]) for d in period["devices"]] == [("ev", "Garage", 1)]
    del readings["e"]
    del mains["home_load"]
    period = _profile(MIDNIGHT + HOUR, readings, mains, confirmed=True)["periods"]["today"]
    assert period["cost"] is None and period["totals"]["home"] is None
    assert period["totals"]["import"] == 1


@pytest.mark.parametrize("month, day, hours", [(3, 30, 23), (10, 26, 25)])
def test_local_periods_span_real_utc_intervals_on_clock_change(month, day, hours):
    midnight = datetime(2026, month, day, tzinfo=ZONE).astimezone(UTC)
    n = 6 * 24 + hours
    data = {"g": _readings(midnight - n * HOUR, *([1] * n))}
    profile = _profile(midnight, data, {"import": "g"}, confirmed=True)
    assert profile["cost_scope"] == "import"
    periods = profile["periods"]
    assert len({r["start"] for r in periods["yesterday"]["series"]}) == hours
    assert periods["yesterday"]["totals"]["import"] == hours
    assert len(periods["week"]["series"]) == 7
    assert periods["week"]["totals"]["import"] == n
    assert len(periods["month"]["series"]) == day - 1
    assert periods["month"]["totals"]["import"] is None


def test_existing_ha_devices_visible_and_one_pv_binding_identifies_the_meter():
    series = {key: _readings(MIDNIGHT, value) for key, value in (("a", 1), ("b", 2), ("c", 3))}
    sources = [{"role": role, "entity_id": eid, "state": "fresh", "provenance": "ha_energy_panel",
                "device_name": "Office"} for role, eid in (("pv", "a"), ("pv", "b"), ("device", "c"))]

    def period(bindings):
        profile = build_energy_profile(now_utc=MIDNIGHT + HOUR, zone=ZONE, deltas_by_eid=series,
                                       primary_sources={}, sources=sources,
                                       home={"bindings": bindings}, config=AddonConfig())
        return profile["periods"]["today"]

    automatic = period([])
    assert automatic["totals"]["pv"] is None
    assert [(d["name"], d["kwh"]) for d in automatic["devices"]] == [("Office", 3)]
    linked = period([{"role": "pv", "entity_id": "b", "state": "fresh"},
                     {"role": "device", "entity_id": "c", "name": "PC", "state": "fresh"}])
    assert linked["totals"]["pv"] == 2 and linked["totals"]["home"] is None
    assert [(d["name"], d["kwh"]) for d in linked["devices"]] == [("PC", 3)]
