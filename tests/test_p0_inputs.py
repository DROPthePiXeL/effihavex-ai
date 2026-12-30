"""HAOS P0. In-memory transport and meter inputs with the packaged core."""

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
import sys

import pytest


ADDON = Path(__file__).resolve().parents[1] / "effihavex_ai"
sys.path[:0] = [str(ADDON), str(ADDON / "vendor")]

from app import source_discovery as sources  # noqa: E402
from app.data_quality import extract_hourly_deltas  # noqa: E402
from app.supervisor_client import ReadOnlyViolationError, SupervisorHaClient  # noqa: E402


def test_final_validation_precedes_all_transport_and_redacts_denials():
    attempts, denials = [], []

    def forbid(*args, **kwargs):
        attempts.append(True)
        pytest.fail("A rejected request opened transport")

    client = SupervisorHaClient(
        token="fixture", ws_factory=forbid, rest_opener=forbid,
        on_denial=lambda: denials.append(True),
    )
    valid = ("energy/get_prefs", {})
    calls = [
        lambda: client.rest_get("/unapproved/canary"),
        lambda: client.rest_get("/config\n"),
        lambda: client.ws_call("unapproved/canary"),
        lambda: client.ws_call_batch([valid, ("unapproved/canary", {})]),
    ]
    for key in ("type", "id", "access_token", "auth"):
        calls.extend([
            lambda key=key: client.ws_call("energy/get_prefs", **{key: "canary"}),
            lambda key=key: client.ws_call_batch([valid, ("energy/get_prefs", {key: "canary"})]),
        ])
    for call in calls:
        with pytest.raises(ReadOnlyViolationError) as error:
            call()
        assert "canary" not in str(error.value)
    assert not attempts and len(denials) == len(calls)


def test_metadata_is_scoped_and_reserved_envelope_is_client_owned():
    calls = []
    meta = {"statistic_id": "sensor.grid", "has_sum": True,
            "statistics_unit_of_measurement": "Wh", "display_unit_of_measurement": "kWh"}

    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def send_json(self, msg):
            calls.append(msg)

        def recv_json(self):
            if not calls:
                return {"type": "auth_required"}
            if len(calls) == 1:
                return {"type": "auth_ok"}
            return {"success": True, "result": [meta, {"statistic_id": "sensor.unrelated"}]}

    client = SupervisorHaClient(token="fixture", ws_factory=lambda _: Socket())
    assert client.get_statistics_metadata([]) == {} and not calls
    assert client.get_statistics_metadata(["sensor.grid"]) == {"sensor.grid": meta}
    assert calls[-1] == {"type": "recorder/get_statistics_metadata", "id": 1,
                         "statistic_ids": ["sensor.grid"]}


def test_recorder_timestamps_use_utc_seconds_per_field_and_only_requested_ids():
    # Local time 02:00 occurs twice in Warsaw. Keep both UTC instants.
    start = datetime(2026, 10, 25, 2, tzinfo=timezone(timedelta(hours=2)))
    ts = start.timestamp()
    hours = [(1, 1), (1000, 1000), (1000, 1), (1, 1000)]
    rows = [{"start": (ts + i * 3600) * a, "end": (ts + (i + 1) * 3600) * b, "sum": i}
            for i, (a, b) in enumerate(hours)]
    rows.extend([{"start": ts + 4 * 3600, "sum": 4}, {"start": ts + 5 * 3600, "end": ts + 5 * 3600 + 1}])

    class Reader(SupervisorHaClient):
        def ws_call_batch(self, commands):
            assert commands[0][1]["start_time"] == "2026-10-25T00:00:00+00:00"
            return [{"sensor.grid": rows, "sensor.unrequested": rows}]

    result = Reader(token="fixture").get_hourly_statistics(
        ["sensor.grid"], start, start + timedelta(hours=6),
    )
    assert result["sensor.grid"] == [
        {"start": ts + i * 3600, "end": ts + (i + 1) * 3600, "sum": i} for i in range(5)
    ]
    assert set(result) == {"sensor.grid"}


def test_modern_grid_and_old_flows_merge_and_conflicts_are_withheld():
    energy = sources.parse_energy_prefs({"energy_sources": [
        {"type": "grid", "stat_energy_from": "sensor.grid", "stat_energy_to": "sensor.out"},
        {"type": "grid", "flow_from": [{"stat_energy_from": "sensor.grid"}]},
    ]})
    assert [(s.entity_id, s.role) for s in energy] == [("sensor.grid", "import"), ("sensor.out", "export")]
    conflict = sources.SourceCandidate("sensor.grid", "export", "ha_label")
    candidates = sources.merge_discovered_sources(energy, [conflict])
    rows, _, issues = sources.normalize_statistics(candidates, {}, {
        s.entity_id: {"unit_of_measurement": "kWh"} for s in candidates
    })
    assert rows["sensor.grid"] == []
    assert issues == {"sensor.grid": "role_conflict"}
    resolved = sources.detect_duplicate_sources(candidates, {})
    chosen, errors = sources.select_meter_sources(resolved, issues, {"import": "sensor.grid"})
    assert "import" not in chosen and errors["import"] == "role_conflict"


def test_normalization_before_deltas_and_mirror_detection():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    slots = [start + timedelta(hours=i) for i in range(25)]
    raw, metadata = {}, {}
    for name, display, db, scale in (("primary", "kWh", "Wh", 1), ("mirror", "Wh", "kWh", 1000)):
        raw[name] = [{"start": t.timestamp(), "sum": i * scale, "state": i * scale}
                     for i, t in enumerate(slots)]
        metadata[name] = {"statistics_unit_of_measurement": db, "display_unit_of_measurement": display,
                          "has_sum": True, "unit_class": "energy"}
    candidates = [sources.SourceCandidate("primary", "import", "ha_energy_panel"),
                  sources.SourceCandidate("mirror", "import", "ha_label")]
    normalized, units, issues = sources.normalize_statistics(candidates, raw, metadata)
    assert not issues and units == {"primary": "kWh", "mirror": "Wh"}
    assert raw["mirror"][-1]["sum"] == 24000
    assert normalized["primary"] == normalized["mirror"]
    deltas = {key: extract_hourly_deltas(rows, expected_starts=slots[1:])[0]
              for key, rows in normalized.items()}
    assert all(sum(day.values()) == 24 for day in deltas.values())
    resolved = sources.detect_duplicate_sources(candidates, deltas)
    chosen, errors = sources.select_meter_sources(resolved, issues, None)
    assert chosen == {"import": "primary"} and not errors
    assert sources.duplicate_guard_ready(resolved, issues, chosen, errors)
    chosen, errors = sources.select_meter_sources(resolved, issues, {"import": "mirror"})
    assert not chosen and errors["import"] == "duplicate"
    assert not sources.duplicate_guard_ready(resolved, issues, chosen, errors)


@pytest.mark.parametrize("meta", [
    {}, {"unit_of_measurement": "W"}, {"unit_of_measurement": "m³"},
    {"unit_of_measurement": "kWh", "has_sum": False},
    {"statistics_unit_of_measurement": "W", "display_unit_of_measurement": "kWh"},
])
def test_unknown_or_incompatible_statistic_is_blocked(meta):
    candidate = sources.SourceCandidate("grid", "import", "ha_energy_panel")
    rows, _, issues = sources.normalize_statistics([candidate], {"grid": [{"sum": 21}]}, {"grid": meta})
    assert rows["grid"] == [] and issues["grid"] in ("unknown_unit", "incompatible_statistic")
    chosen, errors = sources.select_meter_sources(sources.detect_duplicate_sources([candidate], {}), issues, None)
    assert "import" not in chosen and errors["import"] == issues["grid"]


def test_independent_meters_require_a_valid_explicit_boundary():
    resolved = [sources.ResolvedSource(name, role, "ha_energy_panel")
                for name, role in (("a", "import"), ("b", "import"), ("e", "export"))]
    chosen, errors = sources.select_meter_sources(resolved, {}, None)
    assert "import" not in chosen and errors["import"] == "selection_required"
    assert not sources.duplicate_guard_ready(resolved, {}, chosen, errors)
    for selection in ({"import": "b", "export": None}, {"import": "b", "export": "e"}):
        chosen, errors = sources.select_meter_sources(resolved, {}, selection)
        assert chosen == {k: v for k, v in selection.items() if v}
        assert sources.duplicate_guard_ready(resolved, {}, chosen, errors)
    for wrong in ("e", "lost"):
        chosen, errors = sources.select_meter_sources(resolved, {}, {"import": wrong})
        assert "import" not in chosen and "import" in errors
