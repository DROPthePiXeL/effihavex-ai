"""Local advisory audit migrations, privacy boundaries, and manual reports."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import sqlite3
from threading import Barrier

import pytest

from custom_components.effihavex_ai.ehx_core.engineering import Quantity, Unit
from custom_components.effihavex_ai.ehx_core.forecasts import ForecastPoint, ForecastSnapshot
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval
from custom_components.effihavex_ai.storage import AdvisoryEvent, AdvisoryEventKind, OperationalStore


_NOW = datetime(2026, 12, 14, tzinfo=UTC)
_MINUTE = timedelta(minutes=1)


def _proposal(recommendation="proposal-a", *, at=_NOW) -> AdvisoryEvent:
    return AdvisoryEvent(
        f"event-{recommendation}", "proposed", at, "revision-1", recommendation,
        reason_codes=("export_surplus",), status="proposed", action="enable_flexible_load",
        proposed_kw=Decimal("1.250"), expires_at=at + _MINUTE,
    )


def _no_action(event_id="no-action", *, at=_NOW) -> AdvisoryEvent:
    return AdvisoryEvent(
        event_id, "no_action", at, "revision-1", status="unavailable", reason_codes=("stale_measurement",),
    )


def test_advisory_events_round_trip_and_duplicate_id_is_immutable(tmp_path) -> None:
    path = tmp_path / "audit.db"
    store = OperationalStore(path)
    proposal = _proposal()
    skipped = _no_action(at=_NOW + _MINUTE)
    settings = AdvisoryEvent(
        "settings-event", "settings_updated", _NOW + _MINUTE, "revision-2",
        actor_id="local-operator", reason_codes=("settings_changed",),
    )
    store.record_advisory_event(proposal)
    store.record_advisory_event(replace(proposal, proposed_kw=Decimal("1.25")))
    store.record_advisory_event(skipped)
    store.record_advisory_event(settings)
    restored = OperationalStore(path)
    assert restored.read_advisory_events() == (settings, skipped, proposal)
    assert restored.read_advisory_events(limit=2) == (settings, skipped)
    assert proposal.to_wire() == {
        "schema_version": 1, "event_id": "event-proposal-a", "kind": "proposed",
        "occurred_at": "2026-12-14T00:00:00.000000+00:00",
        "configuration_revision": "revision-1", "recommendation_id": "proposal-a", "actor_id": None,
        "reason_codes": ["export_surplus"], "status": "proposed", "action": "enable_flexible_load",
        "proposed_kw": "1.250", "expires_at": "2026-12-14T00:01:00.000000+00:00", "user_reported": False,
    }
    with pytest.raises(ValueError, match="record ID conflicts"):
        restored.record_advisory_event(replace(proposal, proposed_kw=2))
    with pytest.raises(ValueError, match="recommendation"):
        restored.record_advisory_event(replace(proposal, event_id="other-event"))
    assert restored.read_advisory_events() == (settings, skipped, proposal)


@pytest.mark.parametrize("changes", [
    {"reason_codes": ("localized raw reading 2932 W",)},
    {"reason_codes": ("export_surplus",) * 17},
    {"recommendation_id": "switch.private_entity with spaces"},
    {"configuration_revision": "configuration/with/path"},
    {"occurred_at": _NOW.replace(tzinfo=None)},
    {"expires_at": _NOW},
    {"action": "switch.turn_on"},
    {"proposed_kw": Decimal("NaN")},
    {"proposed_kw": Decimal("-0.01")},
    {"proposed_kw": Decimal("1e1000")},
    {"status": "standby"},
])
def test_audit_contract_rejects_unclassified_or_invalid_proposal_fields(changes) -> None:
    with pytest.raises(ValueError):
        replace(_proposal(), **changes)


def test_audit_read_and_write_boundaries(tmp_path) -> None:
    store = OperationalStore(tmp_path / "audit.db")
    with pytest.raises(TypeError, match="typed"):
        store.record_advisory_event({"raw": {"entity": "private", "sample": 45}})
    for limit in (True, 0, 251):
        with pytest.raises(ValueError, match="read limit"):
            store.read_advisory_events(limit=limit)
    with pytest.raises(ValueError, match="actor ID"):
        AdvisoryEvent("settings", "settings_updated", _NOW, "revision-2")
    with pytest.raises(ValueError, match="proposal details"):
        replace(_no_action(), action="enable_flexible_load")
    assert store.read_advisory_events() == ()


def test_manual_report_resolves_original_revision_and_is_user_reported(tmp_path) -> None:
    store = OperationalStore(tmp_path / "audit.db")
    with pytest.raises(ValueError, match="unknown"):
        store.record_advisory_disposition("missing", kind="manual_applied", actor_id="owner", occurred_at=_NOW)
    store.record_advisory_event(_proposal())
    with pytest.raises(ValueError, match="precede"):
        store.record_advisory_disposition(
            "proposal-a", kind="manual_applied", actor_id="owner", occurred_at=_NOW - _MINUTE,
        )
    with pytest.raises(ValueError, match="revision"):
        store.record_advisory_event(AdvisoryEvent(
            "wrong-revision", "manual_applied", _NOW, "later-revision", "proposal-a", "owner",
        ))

    result = store.record_advisory_disposition(
        "proposal-a", kind="manual_applied", actor_id="owner", occurred_at=_NOW + 2 * _MINUTE,
    )
    assert result.configuration_revision == "revision-1"
    assert result.actor_id == "owner"
    assert result.to_wire()["user_reported"] is True
    assert result.to_wire()["proposed_kw"] is None
    assert store.record_advisory_disposition(
        "proposal-a", kind="manual_applied", actor_id="owner", occurred_at=_NOW + 3 * _MINUTE,
    ) == result
    for kind, actor in (("dismissed", "owner"), ("manual_applied", "another-user")):
        with pytest.raises(ValueError, match="already has a disposition"):
            store.record_advisory_disposition("proposal-a", kind=kind, actor_id=actor, occurred_at=_NOW)
    assert len(store.read_advisory_events()) == 2


def test_concurrent_dispositions_can_only_record_one_report(tmp_path) -> None:
    path = tmp_path / "audit.db"
    OperationalStore(path).record_advisory_event(_proposal())
    barrier = Barrier(2)

    def report(kind):
        connection = OperationalStore(path)
        barrier.wait(timeout=5)
        try:
            return connection.record_advisory_disposition(
                "proposal-a", kind=kind, actor_id="owner", occurred_at=_NOW + _MINUTE,
            )
        except ValueError as error:
            return str(error)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(report, kind) for kind in ("manual_applied", "dismissed")]
        outcomes = [future.result(timeout=5) for future in futures]
    saved = [outcome for outcome in outcomes if isinstance(outcome, AdvisoryEvent)]
    assert len(saved) == 1
    assert "the recommendation already has a disposition" in outcomes
    assert OperationalStore(path).read_advisory_events() == (saved[0], _proposal())


def test_retention_preserves_proposal_link_for_a_surviving_disposition(tmp_path) -> None:
    store = OperationalStore(tmp_path / "audit.db")
    retained = _proposal("retain-origin", at=_NOW - timedelta(days=91))
    old = _proposal("drop-both", at=_NOW - timedelta(days=96))
    for event in (retained, old, _no_action(at=_NOW - timedelta(days=91))):
        store.record_advisory_event(event)
    store.record_advisory_disposition(
        "drop-both", kind="dismissed", actor_id="owner", occurred_at=_NOW - timedelta(days=95),
    )
    report = store.record_advisory_disposition(
        "retain-origin", kind="dismissed", actor_id="owner", occurred_at=_NOW - timedelta(days=1),
    )
    assert store.prune_advisory_events(now=_NOW) == 3
    assert store.read_advisory_events() == (report, retained)
    store.prune(now=_NOW + timedelta(days=90))
    assert store.read_advisory_events() == ()


def _legacy_store(path, version, *, conflict=False):
    store = OperationalStore(path)
    point = ForecastPoint(TimeInterval(_NOW, _NOW + _MINUTE), Quantity("2.1", Unit.KW))
    snapshot = ForecastSnapshot("vintage", "load", _NOW, "r1", "local", (point,))
    store.record_forecast(snapshot)
    with sqlite3.connect(path) as database:
        database.execute("DROP TABLE advisory_events")
        if version == 1:
            database.execute("DROP INDEX forecast_vintages")
            database.execute("ALTER TABLE forecast_snapshots DROP COLUMN available")
            database.execute("CREATE INDEX forecast_vintages ON forecast_snapshots(signal, issued, id)")
        if conflict:
            database.execute("CREATE TABLE advisory_events (old TEXT)")
        database.execute(f"PRAGMA user_version={version}")
    return snapshot


@pytest.mark.parametrize("version", [1, 2])
def test_migration_to_v3_preserves_forecasts_and_adds_advisory_audit(tmp_path, version) -> None:
    path = tmp_path / "audit.db"
    vintage = _legacy_store(path, version)
    store = OperationalStore(path)
    with sqlite3.connect(path) as database:
        assert database.execute("PRAGMA user_version").fetchone() == (4,)
    if version == 1:
        assert store.forecast_at("load", as_of=_NOW) is None
        store.record_forecast(vintage, available_at=_NOW + _MINUTE)
    assert store.forecast_at("load", as_of=_NOW + _MINUTE) == vintage
    store.record_advisory_event(_proposal())
    assert store.read_advisory_events()[0].kind is AdvisoryEventKind.PROPOSED


def test_v1_migration_rolls_back_both_steps_if_advisory_schema_conflicts(tmp_path) -> None:
    path = tmp_path / "audit.db"
    _legacy_store(path, 1, conflict=True)
    with pytest.raises(sqlite3.OperationalError, match="advisory_events"):
        OperationalStore(path)
    with sqlite3.connect(path) as database:
        assert database.execute("PRAGMA user_version").fetchone() == (1,)
        fields = {record[1] for record in database.execute("PRAGMA table_info(forecast_snapshots)")}
        assert "available" not in fields
        assert database.execute("SELECT id FROM forecast_snapshots").fetchone() == ("vintage",)
