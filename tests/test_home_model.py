"""Local, mode-scoped home bindings without HA or device writes."""
from pathlib import Path
import sys

import pytest


ADDON = Path(__file__).resolve().parents[1] / "effihavex_ai"
sys.path[:0] = [str(ADDON), str(ADDON / "vendor")]

import run  # noqa: E402
from app.config import AddonConfig  # noqa: E402
from app.source_discovery import SourceCandidate, normalize_statistics  # noqa: E402
from app.store import MvpStore  # noqa: E402


class Registry:
    is_demo = False

    def get_config(self):
        return {"time_zone": "UTC"}

    def get_label_registry(self):
        return []

    def get_energy_prefs(self):
        return {}

    def get_entity_registry(self):
        entities = [{"entity_id": "sensor." + name, "original_name": name, "original_device_class": "energy"}
                    for name in ("grid", "ev", "solar", "power", "direct", "battery")]
        return entities + [{"entity_id": "sensor.old", "device_class": "energy", "disabled_by": "user"}]

    def get_statistics_metadata(self, ids):
        assert len(ids) <= 128
        return {eid: {"unit_of_measurement": "W" if eid == "sensor.power" else "Wh",
                      "has_sum": True} for eid in ids}


    def get_hourly_statistics(self, ids, start, end):
        assert not {"sensor.old", "sensor.power"}.intersection(ids)
        return {eid: [{"start": end.timestamp() - (30 - i) * 3600,
                       "end": end.timestamp() - (29 - i) * 3600, "sum": i * 1000}
                      for i in range(30)] for eid in ids}


def test_local_home_and_grid_survive_restart_and_reset_separately(tmp_path):
    db = tmp_path / "home.db"

    def start(mode):
        return run.AddonState(mode=mode, store=MvpStore(db), config=AddonConfig(), source=Registry())

    state = start("supervisor")
    state.refresh()
    assert state.latest["sources"] == []  # never auto-select neutral counters
    meters = {"import": "sensor.grid", "export": None}
    settings = state.update_settings({"meters": meters, "revision": 0})
    assert state.latest is None
    state.refresh()
    model = {"name": "Dom", "rooms": ["Garaż"], "ac_boundary_confirmed": True, "bindings": [
        {"entity_id": "sensor.ev", "name": "Auto", "kind": "ev", "room": "Garaż", "role": "device"},
        {"entity_id": "sensor.direct", "name": "Dom", "role": "home_load"},
        {"entity_id": "sensor.solar", "name": "PV", "role": "pv"},
        {"entity_id": "sensor.battery", "name": "Ładowanie", "role": "battery_charge"},
    ]}
    state.update_settings({"home": model, "revision": settings["revision"]})
    assert state.latest is None and start("demo").get_settings_payload()["home"] is None
    state = start("supervisor")
    saved = state.get_settings_payload()
    assert saved["home"]["bindings"][0] == model["bindings"][0]
    state.refresh()
    assert all(not b["issue"] for b in state.latest["home"]["bindings"])
    assert {s["role"] for s in state.latest["sources"]} == {b["role"] for b in model["bindings"]} | {"import"}
    assert state.latest["primary_sources"]["home_load"] == "sensor.direct"
    assert state.latest["primary_sources"]["import"] == "sensor.grid"
    home_node = next(n for n in state.latest["topology"]["nodes"] if n["id"] == "home")
    assert [s["entity_id"] for s in home_node["entities"]] == ["sensor.direct"]
    assert state.latest["home"]["ac_boundary_confirmed"]
    changed = state.update_settings({"meters": None, "revision": saved["revision"]})
    assert changed["home"]["ac_boundary_confirmed"] is False
    state.refresh()
    saved = state.update_settings({"meters": meters, "revision": changed["revision"]})
    result = state.update_settings({"home": None, "revision": saved["revision"]})
    assert result["home"] is None and result["meters"] == meters


def test_invalid_or_duplicate_bindings_fail_without_mutation(tmp_path):
    state = run.AddonState(mode="supervisor", store=MvpStore(tmp_path / "home.db"),
                           config=AddonConfig(), source=Registry())
    state.refresh()
    item = {"entity_id": "sensor.ev", "role": "device", "kind": "ev", "name": "EV"}
    for bad in ([item, item], [dict(item, room="unknown")], [dict(item, role="import")],
                [dict(item, entity_id="sensor.old")], [dict(item, entity_id="sensor.power")],
                [dict(item, entity_id="sensor.lost")], [dict(item, control=True)]):
        with pytest.raises(ValueError):
            state.update_settings({"home": {"name": "A", "rooms": [], "bindings": bad}, "revision": 0})
    assert state.get_settings_payload()["revision"] == 0


def test_reclassified_meter_blocks_saved_conflicting_role_and_mirrors():
    from app.home import discover_home, resolve_home

    model = {"name": "A", "rooms": [], "bindings": [
        {"role": "pv", "entity_id": "sensor.grid"}, {"role": "device", "entity_id": "sensor.copy"},
        {"role": "home_load", "entity_id": "sensor.lost"},
    ]}
    known = [SourceCandidate("sensor.grid", "import", "ha_energy_panel"),
             SourceCandidate("sensor.copy", "device", "ha_energy_panel")]
    candidates, registry = discover_home(Registry(), known, [], model, None)
    _, _, issues = normalize_statistics(candidates, {}, Registry().get_statistics_metadata(["sensor.grid"]))
    assert issues["sensor.grid"] == "role_conflict"
    payload = [{"entity_id": c.entity_id, "role": c.role, "unit": "Wh", "state": "fresh",
                "issue": issues.get(c.entity_id), "provenance": c.provenance,
                "excluded_duplicate": c.entity_id == "sensor.copy", "duplicate_of": "sensor.original"}
               for c in candidates]
    choices, home = resolve_home(registry, payload, model)
    assert [b["issue"] for b in home["bindings"]] == ["role_conflict", "duplicate", "selection_missing"]
    assert not any(c["roles"] for c in choices)
