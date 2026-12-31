"""Synthetic, independent utility meters on the packaged HAOS runtime."""
from datetime import datetime, timedelta
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pytest

ADDON = Path(__file__).resolve().parents[1] / "effihavex_ai"
sys.path[:0] = [str(ADDON), str(ADDON / "vendor")]

ZONE = ZoneInfo("Europe/Warsaw")
NOW = datetime(2026, 3, 30, 12, tzinfo=ZONE)
HOUR = timedelta(hours=1)
REGISTRY = [{"entity_id": "sensor." + name, "original_device_class": role}
            for name, role in (("tap", "water"), ("gas", "gas"), ("heat", "energy"),
                               ("grid", "energy"), ("bad", "water"), ("flow", "water"))]
ENERGY = {"energy_sources": [{"type": "water", "stat_energy_from": "sensor.tap"},
                             {"type": "gas", "stat_energy_from": "sensor.gas"}]}
CONFIG = {
    "water": {"entity_id": "sensor.tap", "unit": "m³", "rate": "2.50", "currency": "EUR"},
    "sewage": {"derived": True, "entity_id": None, "unit": "m³", "rate": "4", "currency": "EUR"},
    "gas": {"entity_id": "sensor.gas", "unit": "m³"},
    "other": {"entity_id": "sensor.heat", "unit": "kWh", "name": "Ciepło"},
}


class Fixture:
    gap = False
    stale = False
    changed = False
    metered = []

    def get_statistics_metadata(self, ids):
        units = {"tap": "kWh" if self.changed else "L", "gas": "m³", "heat": "MWh",
                 "bad": "m³", "flow": "L/h", "grid": "kWh"}
        return {eid: {"statistics_unit_of_measurement": units[eid.split(".")[1]],
                      "has_sum": eid != "sensor.bad"} for eid in ids}

    def get_hourly_statistics(self, ids, start, end):
        self.metered = ids
        scale = {"sensor.tap": 100, "sensor.gas": 0.2, "sensor.heat": 0.001}
        return {eid: [{"start": (start + i * HOUR).timestamp(), "sum": i * scale[eid]}
                      for i in range((end - start) // HOUR)
                      if not (eid == "sensor.tap" and (
                          self.gap and start + i * HOUR == end - 3 * HOUR or
                          self.stale and start + i * HOUR >= end - 24 * HOUR))]
                for eid in ids}


def build(source, config, now=NOW):
    from app.media import build_media
    return build_media(source, REGISTRY, config, now, ZONE, energy_prefs=ENERGY, electric_ids=["sensor.grid"])


def test_off_by_default_rejects_mixed_roles_and_does_not_read_history():
    from app.media import validate_media
    fixture = Fixture()
    media, candidates = build(fixture, None)
    assert not media["utilities"] and not fixture.metered
    latest = {"media_candidates": candidates}
    assert validate_media(CONFIG, latest)["water"]["rate"] == "2.50"
    for bad in ({"water": CONFIG["gas"]}, {"sewage": CONFIG["sewage"]},
                {"other": {**CONFIG["other"], "entity_id": "sensor.grid"}},
                {"water": {**CONFIG["water"], "rate": "-1"}},
                {"water": {**CONFIG["water"], "currency": None}},
                {"water": {**CONFIG["water"], "entity_id": "sensor.bad"}},
                {"water": {**CONFIG["water"], "entity_id": "sensor.flow"}}):
        with pytest.raises(ValueError):
            validate_media(bad, latest)


@pytest.mark.parametrize(("now", "hours"), [(NOW, 23), (datetime(2026, 10, 26, 12, tzinfo=ZONE), 25)])
def test_canonical_amounts_costs_and_explicit_water_basis(now, hours):
    fixture = Fixture()
    values = build(fixture, CONFIG, now)[0]["utilities"]
    assert set(fixture.metered) == {"sensor.tap", "sensor.gas", "sensor.heat"}
    water = values["water"]["periods"]["yesterday"]
    assert water["hours"] == hours and water["value"] == pytest.approx(hours / 10)
    assert water["cost"] == pytest.approx(hours / 4)
    assert values["sewage"]["provenance"] == "estimated"
    assert values["sewage"]["periods"]["yesterday"]["cost"] == pytest.approx(hours * 0.4)
    assert values["other"]["periods"]["yesterday"]["value"] == hours
    assert values["gas"]["periods"]["yesterday"]["cost"] is None
    assert len(values["gas"]["profile"]) == 24 and values["gas"]["profile"][8]["value"] == 0.2


def test_lost_hour_stale_reading_and_unit_change_never_zero_fill():
    fixture = Fixture()
    fixture.gap = True
    values = build(fixture, CONFIG)[0]["utilities"]
    today = values["water"]["periods"]["today"]
    assert today["value"] is None and today["cost"] is None and today["valid_hours"] == 10
    assert values["gas"]["periods"]["today"]["value"] == 2.4
    fixture.stale = True
    values = build(fixture, CONFIG)[0]["utilities"]
    assert values["water"]["state"] == "stale" and values["sewage"]["state"] == "stale"
    fixture.changed = True
    values = build(fixture, CONFIG)[0]["utilities"]
    assert values["water"]["state"] == "invalid" and "sensor.tap" not in fixture.metered


def test_independent_disable_and_local_reset_persist_without_grid(tmp_path):
    from app.preferences import read_preference, save_edit
    from app.store import MvpStore

    path = tmp_path / "utilities.sqlite"
    store = MvpStore(path)
    _, choices = build(Fixture(), None)
    latest = {"media_candidates": choices}
    save_edit(store, "supervisor", latest, {"media": CONFIG, "revision": 0})
    # Keep only gas. No electricity data, outlet commands or shared demo settings.
    save_edit(store, "supervisor", latest, {"media": {"gas": CONFIG["gas"]}, "revision": 1})
    store = MvpStore(path)
    current = read_preference(store, "supervisor", "media")
    assert set(current) == {"gas"} and read_preference(store, "demo", "media") is None
    fixture = Fixture()
    build(fixture, current)
    assert fixture.metered == ["sensor.gas"]
    save_edit(store, "supervisor", latest, {"media": None, "revision": 2})
    assert read_preference(store, "supervisor", "media") is None
