"""Disposable SQLite acceptance. Never locate a Home Assistant or Recorder database."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from shutil import copyfile
import sqlite3

import pytest

from custom_components.effihavex_ai import storage
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval

_TIME = datetime(2026, 1, 1, tzinfo=UTC)
_SIGNAL = "0123456789abcdef0123456789abcdef"
_BINDING = {"registry_id": _SIGNAL, "metric": "import", "unit": "kWh"}


@pytest.fixture
def v3(tmp_path):
    """Use the verified 0.11.0 DDL before any v4 tables, with a retained reading."""
    path = tmp_path / "operational-v3.sqlite3"
    statements = storage._TABLES + storage._ADVISORY_TABLES
    # SHA-256 of the newline-joined SQL literals in the archived 0.11.0
    # integration, storage.py, schema 3. No code from the release is executed.
    assert sha256("\n".join(statements).encode()).hexdigest() == (
        "1dc5e1e6663fab5b3be124c5bca393b3dec095cde16fee3dbb8ab14f551916af"
    )
    stamp = _TIME.isoformat(timespec="microseconds")
    sample = {
        "id": "m1", "schema_version": 1, "observed": stamp, "evaluated": stamp,
        "source": "home_assistant", "ancestors": [], "quality": ["measured", []],
        "quantity": ["1009", "kWh"], "raw": {
            "signal_id": _SIGNAL, "source": "home_assistant", "value": "1009", "unit": "kWh",
            "observed_at": {"timestamp": stamp}, "received_at": stamp,
            "configuration_revision": "approved-1", "meter_id": _SIGNAL, "measurement_id": "m1",
            "schema_version": 1,
        },
    }
    with closing(sqlite3.connect(path)) as conn, conn:
        for statement in statements:
            conn.execute(statement)
        conn.execute("INSERT INTO measurements VALUES (?, ?, ?, ?)", ("m1", _SIGNAL, stamp, json.dumps(sample)))
        conn.execute(
            "INSERT INTO advisory_events (id,kind,time,revision,actor_id,reason_codes,schema_version) "
            "VALUES ('event-1','settings_updated',?,'approved-1','operator','[\"settings_changed\"]',1)",
            (stamp,),
        )
        conn.execute("PRAGMA user_version=3")
    return path


def _check_data(store):
    sample, = store.read_measurements(_SIGNAL, TimeInterval(_TIME, _TIME + timedelta(minutes=1)))
    event, = store.read_advisory_events()
    assert sample.quantity.value == 1009 and sample.quantity.unit == "kWh"
    assert sample.raw.meter_id == _SIGNAL
    assert sample.raw.configuration_revision == event.configuration_revision == "approved-1"
    assert store.check_integrity() == {"schema_version": 4, "integrity_ok": True, "detail": "ok"}


def test_migrate_copy_once_and_restore_approved_bindings(v3, tmp_path, monkeypatch):
    original = v3.read_bytes()
    path = tmp_path / "working.sqlite3"
    copyfile(v3, path)  # closed v3 fixture uses SQLite's default rollback journal
    store, quarantined = storage.OperationalStore.open_with_recovery(path)
    assert quarantined is None
    _check_data(store)
    # In v3, HA config entries own the approvals. Versioned model snapshots
    # become available in v4 and must survive the subsequent v4 reopen.
    store.save_config_version({
        "version_id": "v1", "lifecycle_state": "approved", "revision_hash": "approved-1",
        "created_at": _TIME.isoformat(), "actor_id": "operator", "snapshot": {"binding": _BINDING},
    })
    # Reopening an already upgraded file must never hit the migration branch.
    monkeypatch.setattr(storage, "_V4_TABLES", ("THIS MIGRATION MUST NOT BE REPLAYED",))
    reopened = storage.OperationalStore(path)
    backup = reopened.create_backup(tmp_path / "recovery.sqlite3")
    with closing(sqlite3.connect(backup)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert conn.execute("PRAGMA user_version").fetchone() == (4,)
    for database in (path, backup):
        restored = storage.OperationalStore(database)
        _check_data(restored)
        record, = restored.list_config_versions()
        assert record["lifecycle_state"] == "approved"
        assert record["snapshot"]["binding"] == _BINDING
    saved = backup.read_bytes()
    with pytest.raises(FileExistsError):
        reopened.create_backup(backup)
    assert backup.read_bytes() == saved and v3.read_bytes() == original


def test_recovery_does_not_replace_data_after_failed_migration(v3, monkeypatch):
    before = v3.read_bytes()
    # Fail after the schema version has been changed inside the transaction.
    with monkeypatch.context() as inject:
        inject.setattr(storage, "_NOTIFICATION_TABLES", (
            *storage._NOTIFICATION_TABLES, "INSERT INTO missing_fixture VALUES (1)",
        ))
        with pytest.raises(sqlite3.OperationalError, match="missing_fixture"):
            storage.OperationalStore.open_with_recovery(v3)
    assert not list(v3.parent.glob("*.corrupt-*"))
    assert v3.read_bytes() == before
    with closing(sqlite3.connect(v3)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (3,)
        assert not conn.execute(
            "SELECT name FROM sqlite_master WHERE name IN ('config_versions', 'notifications')"
        ).fetchall()
        assert conn.execute("SELECT signal FROM measurements").fetchall() == [(_SIGNAL,)]
    _check_data(storage.OperationalStore(v3))


def test_newer_schema_is_untouched_even_by_existing_store(tmp_path):
    path = tmp_path / "future.sqlite3"
    previously_opened = storage.OperationalStore(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("PRAGMA user_version=5")
        conn.execute("CREATE TABLE future_bindings (binding TEXT)")
        conn.execute("INSERT INTO future_bindings VALUES (?)", (json.dumps(_BINDING),))
    original = path.read_bytes()
    for attempt in (
        lambda: storage.OperationalStore(path),
        lambda: storage.OperationalStore.open_with_recovery(path),
        lambda: previously_opened.prune(now=_TIME + timedelta(days=30)),
    ):
        with pytest.raises(ValueError, match="unsupported operational storage version 5"):
            attempt()
        assert path.read_bytes() == original and list(tmp_path.iterdir()) == [path]
