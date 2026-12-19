"""Versioned, local operational SQLite store. Run outside the HA event loop."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from itertools import islice
import json
from math import isfinite
from pathlib import Path
import re
import sqlite3
from typing import Iterable, Iterator

from .ehx_core.advisory import AdvisoryAction, AdvisoryReason, AdvisoryStatus
from .ehx_core.contracts import validate_schema
from .ehx_core.engineering import Quantity, Unit, finite_decimal
from .ehx_core.forecasts import ForecastPoint, ForecastSnapshot
from .ehx_core.measurements import Measurement, MeasurementQuality, RawMeasurement
from .ehx_core.temporal import TimeInterval, as_utc
from .safety import CommandDecision


_SCHEMA_VERSION = 3
_TABLES = (
    "CREATE TABLE measurements (id TEXT PRIMARY KEY, signal TEXT NOT NULL, "
    "time TEXT NOT NULL, payload TEXT NOT NULL) STRICT",
    "CREATE INDEX measurement_time ON measurements(signal, time, id)",
    "CREATE INDEX measurement_retention ON measurements(time)",
    "CREATE TABLE forecast_snapshots (id TEXT PRIMARY KEY, signal TEXT NOT NULL, "
    "issued TEXT NOT NULL, payload TEXT NOT NULL, available TEXT NOT NULL) STRICT",
    "CREATE INDEX forecast_vintages ON forecast_snapshots(signal, issued, available, id)",
    "CREATE INDEX forecast_retention ON forecast_snapshots(issued)",
    "CREATE TABLE command_decisions (seq INTEGER PRIMARY KEY, "
    "time TEXT NOT NULL, payload TEXT NOT NULL) STRICT",
    "CREATE INDEX decision_retention ON command_decisions(time)",
)
_ADVISORY_TABLES = (
    "CREATE TABLE advisory_events (seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, "
    "kind TEXT NOT NULL CHECK (kind IN ('proposed', 'no_action', 'settings_updated', 'manual_applied', 'dismissed')), "
    "time TEXT NOT NULL, revision TEXT NOT NULL, recommendation_id TEXT, actor_id TEXT, reason_codes TEXT NOT NULL, "
    "status TEXT, action TEXT, proposed_kw TEXT, expires TEXT, schema_version INTEGER NOT NULL, "
    "CHECK ((kind IN ('proposed', 'manual_applied', 'dismissed')) = (recommendation_id IS NOT NULL)), "
    "CHECK (kind NOT IN ('settings_updated', 'manual_applied', 'dismissed') OR actor_id IS NOT NULL)) STRICT",
    "CREATE UNIQUE INDEX advisory_proposal_id ON advisory_events(recommendation_id) WHERE kind = 'proposed'",
    "CREATE UNIQUE INDEX advisory_disposition_id ON advisory_events(recommendation_id) "
    "WHERE kind IN ('manual_applied', 'dismissed')",
    "CREATE INDEX advisory_event_time ON advisory_events(time, seq)",
)
_ADVISORY_COLUMNS = (
    "id, kind, time, revision, recommendation_id, actor_id, reason_codes, "
    "status, action, proposed_kw, expires, schema_version"
)
_ADVISORY_RETENTION = timedelta(days=90)
_ADVISORY_ID = re.compile(r"[A-Za-z0-9._-]{1,128}")


class AdvisoryEventKind(StrEnum):
    PROPOSED = "proposed"
    NO_ACTION = "no_action"
    SETTINGS_UPDATED = "settings_updated"
    MANUAL_APPLIED = "manual_applied"
    DISMISSED = "dismissed"


_DISPOSITIONS = {AdvisoryEventKind.MANUAL_APPLIED, AdvisoryEventKind.DISMISSED}


def _advisory_id(value: str, field: str) -> None:
    if not isinstance(value, str) or _ADVISORY_ID.fullmatch(value) is None:
        raise ValueError(f"{field} must be a bounded opaque identifier")


@dataclass(frozen=True, slots=True)
class AdvisoryEvent:
    """Local audit metadata for a recommendation, evaluation, or user report."""

    event_id: str
    kind: AdvisoryEventKind
    occurred_at: datetime
    configuration_revision: str
    recommendation_id: str | None = None
    actor_id: str | None = None
    reason_codes: tuple[str, ...] = ()
    status: AdvisoryStatus | None = None
    action: AdvisoryAction | None = None
    proposed_kw: Decimal | None = None
    expires_at: datetime | None = None
    schema_version: int = 1

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        kind = AdvisoryEventKind(self.kind)
        occurred = as_utc(self.occurred_at)
        _advisory_id(self.event_id, "advisory event ID")
        _advisory_id(self.configuration_revision, "configuration revision")
        if self.recommendation_id is not None:
            _advisory_id(self.recommendation_id, "recommendation ID")
        if self.actor_id is not None:
            _advisory_id(self.actor_id, "actor ID")
        if (self.recommendation_id is not None) != (kind is AdvisoryEventKind.PROPOSED or kind in _DISPOSITIONS):
            raise ValueError("this advisory event kind requires a matching recommendation ID shape")
        if (kind is AdvisoryEventKind.SETTINGS_UPDATED or kind in _DISPOSITIONS) and self.actor_id is None:
            raise ValueError("settings and disposition events require an actor ID")

        reasons = tuple(islice(self.reason_codes, 17))
        if len(reasons) > 16:
            raise ValueError("advisory events support at most 16 reason codes")
        if kind in (AdvisoryEventKind.PROPOSED, AdvisoryEventKind.NO_ACTION):
            reasons = tuple(sorted({AdvisoryReason(reason).value for reason in reasons}))
        elif kind is AdvisoryEventKind.SETTINGS_UPDATED:
            if any(reason not in {
                "settings_changed", "advisory_stopped", "advisory_resume_requested", "advisory_resumed",
            } for reason in reasons):
                raise ValueError("unrecognized advisory settings reason")
            reasons = tuple(sorted(set(reasons)))
        elif reasons:
            raise ValueError("disposition reasons are represented by their event kind")

        status = AdvisoryStatus(self.status) if self.status is not None else None
        action = AdvisoryAction(self.action) if self.action is not None else None
        power = finite_decimal(self.proposed_kw) if self.proposed_kw is not None else None
        expires = as_utc(self.expires_at) if self.expires_at is not None else None
        if kind is AdvisoryEventKind.PROPOSED:
            if status is not AdvisoryStatus.PROPOSED or action is None or power is None or expires is None:
                raise ValueError("proposed advisory events require status, action, power and expiry")
            if power <= 0 or len(str(power)) > 64 or not isfinite(float(power)) or expires <= occurred:
                raise ValueError("proposed advisory power and expiry must be valid at evaluation")
        elif kind is AdvisoryEventKind.NO_ACTION:
            if status is None or status is AdvisoryStatus.PROPOSED or any(
                value is not None for value in (action, power, expires)
            ):
                raise ValueError("no-action events require a no-action status without proposal details")
        elif any(value is not None for value in (status, action, power, expires)):
            raise ValueError("this advisory event kind does not carry evaluation details")

        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "occurred_at", occurred)
        object.__setattr__(self, "reason_codes", reasons)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "action", action)
        object.__setattr__(self, "proposed_kw", power)
        object.__setattr__(self, "expires_at", expires)

    def to_wire(self) -> dict[str, object]:
        """Return the credential-free, bounded audit fields for display."""
        return {
            "schema_version": self.schema_version,
            "event_id": self.event_id,
            "kind": self.kind.value,
            "occurred_at": _stamp(self.occurred_at),
            "configuration_revision": self.configuration_revision,
            "recommendation_id": self.recommendation_id,
            "actor_id": self.actor_id,
            "reason_codes": list(self.reason_codes),
            "status": self.status.value if self.status is not None else None,
            "action": self.action.value if self.action is not None else None,
            "proposed_kw": str(self.proposed_kw) if self.proposed_kw is not None else None,
            "expires_at": _stamp(self.expires_at) if self.expires_at is not None else None,
            "user_reported": self.kind is AdvisoryEventKind.MANUAL_APPLIED,
        }


def _stamp(value: datetime) -> str:
    return as_utc(value).isoformat(timespec="microseconds")


def _encoded(body: dict) -> str:
    result = json.dumps(body, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    if len(result.encode("utf-8")) > 512 * 1024:
        raise ValueError("operational record exceeds 512 KiB")
    return result


def _advisory_row(event: AdvisoryEvent) -> tuple:
    return (
        event.event_id, event.kind, _stamp(event.occurred_at), event.configuration_revision,
        event.recommendation_id, event.actor_id, json.dumps(event.reason_codes, separators=(",", ":")),
        event.status, event.action, str(event.proposed_kw) if event.proposed_kw is not None else None,
        _stamp(event.expires_at) if event.expires_at is not None else None, event.schema_version,
    )


def _read_advisory(row: tuple) -> AdvisoryEvent:
    event_id, kind, occurred, revision, recommendation, actor, reasons, status, action, power, expiry, version = row
    return AdvisoryEvent(
        event_id, kind, datetime.fromisoformat(occurred), revision, recommendation, actor,
        tuple(json.loads(reasons)), status, action, Decimal(power) if power is not None else None,
        datetime.fromisoformat(expiry) if expiry is not None else None, version,
    )


def _encode_point(point: ForecastPoint) -> list:
    basic = [_stamp(point.interval.start), _stamp(point.interval.end), str(point.quantity.value),
             point.quantity.unit]
    if any(value is not None for value in (point.p10, point.p90, point.method, point.sample_count)):
        return basic + [
            str(point.p10.value) if point.p10 is not None else None,
            str(point.p90.value) if point.p90 is not None else None,
            point.method, point.sample_count,
        ]
    return basic


def _decode_point(values: list) -> ForecastPoint:
    start, end, value, unit, *metadata = values
    p10, p90, method, count = metadata if metadata else (None, None, None, None)
    return ForecastPoint(
        TimeInterval(datetime.fromisoformat(start), datetime.fromisoformat(end)),
        Quantity(value, Unit(unit)), Quantity(p10, Unit(unit)) if p10 is not None else None,
        Quantity(p90, Unit(unit)) if p90 is not None else None, method, count,
    )


def _measurement_payload(measurement: Measurement) -> str:
    raw = measurement.raw
    if isinstance(raw.observed_at, datetime):
        reported = {"timestamp": raw.observed_at.isoformat()}
    else:
        reported = raw.observed_at
    value = raw.value
    if type(value) in (float, Decimal):
        value = {"type": type(value).__name__, "value": str(value)}
    return _encoded({
        "id": measurement.measurement_id,
        "schema_version": measurement.schema_version,
        "observed": _stamp(measurement.observed_at) if measurement.observed_at else None,
        "evaluated": _stamp(measurement.evaluated_at),
        "source": measurement.source,
        "ancestors": measurement.derived_from,
        "quality": [measurement.quality.kind, sorted(measurement.quality.flags)],
        "quantity": [str(measurement.quantity.value), measurement.quantity.unit]
        if measurement.quantity else None,
        "raw": {
            "signal_id": raw.signal_id, "source": raw.source, "value": value,
            "unit": raw.unit, "observed_at": reported, "received_at": _stamp(raw.received_at),
            "configuration_revision": raw.configuration_revision,
            "meter_id": raw.meter_id, "measurement_id": raw.measurement_id,
            "schema_version": raw.schema_version,
        },
    })


def _read_measurement(payload: str) -> Measurement:
    body = json.loads(payload)
    raw = body["raw"]
    raw["received_at"] = datetime.fromisoformat(raw["received_at"])
    if isinstance(raw["observed_at"], dict):
        raw["observed_at"] = datetime.fromisoformat(raw["observed_at"]["timestamp"])
    value = raw["value"]
    if isinstance(value, dict):
        decoder = {"float": float, "Decimal": Decimal}[value["type"]]
        raw["value"] = decoder(value["value"])
    return Measurement(
        body["id"], RawMeasurement(**raw),
        datetime.fromisoformat(body["observed"]) if body["observed"] else None,
        datetime.fromisoformat(body["evaluated"]),
        Quantity(*body["quantity"]) if body["quantity"] else None,
        MeasurementQuality(*body["quality"]), body["source"], tuple(body["ancestors"]),
        body["schema_version"],
    )


class OperationalStore:
    """Own only EffiHavex data; open a short-lived connection per transaction."""

    def __init__(self, path: Path) -> None:
        self._path = path
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for statement in _TABLES:
                    connection.execute(statement)
            elif version == 1:
                # Legacy records lack verified local availability. Keep them out of replay.
                connection.execute("ALTER TABLE forecast_snapshots ADD COLUMN available TEXT")
                connection.execute("DROP INDEX IF EXISTS forecast_vintages")
                connection.execute(
                    "CREATE INDEX forecast_vintages ON forecast_snapshots(signal, issued, available, id)"
                )
            elif version not in (2, _SCHEMA_VERSION):
                raise ValueError(f"unsupported operational storage version {version}")
            if version < _SCHEMA_VERSION:
                for statement in _ADVISORY_TABLES:
                    connection.execute(statement)
                connection.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self._path, timeout=2)) as connection, connection:
            yield connection

    def record_measurement(self, measurement: Measurement) -> None:
        self.record_measurements((measurement,))

    def record_measurements(self, readings: Iterable[Measurement]) -> None:
        """Persist a bounded measurement batch in one transaction."""
        batch = []
        for measurement in readings:
            if len(batch) == 256:
                raise ValueError("measurement batch cannot exceed 256 records")
            batch.append((
                measurement.measurement_id, measurement.raw.signal_id,
                _stamp(measurement.observed_at or measurement.raw.received_at),
                _measurement_payload(measurement),
            ))
        if not batch:
            return
        with self._connect() as connection:
            for record in batch:
                connection.execute(
                    "INSERT INTO measurements VALUES (?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
                    record,
                )
                stored = connection.execute(
                    "SELECT payload FROM measurements WHERE id = ?", (record[0],),
                ).fetchone()[0]
                if stored != record[3]:
                    raise ValueError("record ID conflicts with existing measurement content")

    def read_measurements(
        self, signal_id: str, interval: TimeInterval, *, limit: int = 1000
    ) -> tuple[Measurement, ...]:
        if type(limit) is not int or not 1 <= limit <= 10000:
            raise ValueError("read limit must be between 1 and 10000")
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT payload FROM measurements WHERE signal = ? AND time >= ? AND time < ? "
                "ORDER BY time, id LIMIT ?",
                (signal_id, _stamp(interval.start), _stamp(interval.end), limit),
            )
            return tuple(_read_measurement(payload) for (payload,) in rows)

    def record_forecast(
        self, snapshot: ForecastSnapshot, *, available_at: datetime | None = None
    ) -> None:
        """Store a vintage. For local generation, issue time is its availability."""
        with self._connect() as connection:
            self._insert_forecast(connection, snapshot, available_at)

    def record_recorder_forecasts(self, snapshots: tuple[ForecastSnapshot, ...], available_at: datetime) -> None:
        """Publish both opt-in forecasts together and retain up to 720 issues per signal."""
        signals = {snapshot.signal_id for snapshot in snapshots}
        if (len(signals) != len(snapshots) or not signals <= {"recorder:pv", "recorder:base_load"}
                or any(len(snapshot.points) > 24 for snapshot in snapshots)):
            raise ValueError("invalid Recorder forecast batch")
        with self._connect() as connection:
            for snapshot in snapshots:
                self._insert_forecast(connection, snapshot, available_at)
                connection.execute(
                    "DELETE FROM forecast_snapshots WHERE id IN ("
                    "SELECT id FROM forecast_snapshots WHERE signal = ? "
                    "ORDER BY issued DESC, available DESC, id DESC LIMIT -1 OFFSET 720)",
                    (snapshot.signal_id,),
                )

    @staticmethod
    def _insert_forecast(
        connection: sqlite3.Connection, snapshot: ForecastSnapshot, available_at: datetime | None,
    ) -> None:
        available = as_utc(available_at) if available_at is not None else snapshot.issued_at
        if available < snapshot.issued_at:
            raise ValueError("a forecast cannot be available before it was issued")
        body = {
            "id": snapshot.snapshot_id, "signal": snapshot.signal_id, "issued": _stamp(snapshot.issued_at),
            "source": snapshot.source, "revision": snapshot.configuration_revision,
            "schema_version": snapshot.schema_version,
            "points": [_encode_point(point) for point in snapshot.points],
        }
        for field in ("model_version", "input_revision", "confidence", "provenance"):
            if value := getattr(snapshot, field):
                body[field] = value
        payload = _encoded(body)
        connection.execute(
            "INSERT INTO forecast_snapshots (id, signal, issued, payload, available) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
            (snapshot.snapshot_id, snapshot.signal_id, _stamp(snapshot.issued_at), payload, _stamp(available)),
        )
        stored = connection.execute(
            "SELECT payload, available FROM forecast_snapshots WHERE id = ?", (snapshot.snapshot_id,)
        ).fetchone()
        if stored == (payload, None) and available_at is not None:
            connection.execute(
                "UPDATE forecast_snapshots SET available = ? WHERE id = ?",
                (_stamp(available), snapshot.snapshot_id),
            )
        elif stored != (payload, _stamp(available)):
            raise ValueError("record ID conflicts with existing forecast content or availability")

    def forecast_at(self, signal_id: str, *, as_of: datetime) -> ForecastSnapshot | None:
        """Return the latest published issue available at the requested instant."""
        cutoff = _stamp(as_of)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload FROM forecast_snapshots WHERE signal = ? AND issued <= ? AND available <= ? "
                "ORDER BY issued DESC, available DESC, id LIMIT 1",
                (signal_id, cutoff, cutoff),
            ).fetchone()
        if row is None:
            return None
        return self._decode_forecast(row[0])

    def recorder_forecast_history(
        self, signal_id: str, *, start: datetime, as_of: datetime,
    ) -> tuple[tuple[ForecastSnapshot, datetime], ...]:
        """Bound historical scoring to recent issues that could overlap the observation window."""
        if signal_id not in {"recorder:pv", "recorder:base_load"}:
            raise ValueError("expected a Recorder forecast signal")
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT payload, available FROM forecast_snapshots "
                "WHERE signal = ? AND issued >= ? AND issued <= ? AND available <= ? "
                "ORDER BY issued DESC, available DESC, id DESC LIMIT 72",
                (signal_id, _stamp(start - timedelta(hours=25)), _stamp(as_of), _stamp(as_of)),
            )
            return tuple((self._decode_forecast(payload), datetime.fromisoformat(available))
                         for payload, available in rows)

    @staticmethod
    def _decode_forecast(payload: str) -> ForecastSnapshot:
        body = json.loads(payload)
        return ForecastSnapshot(
            body["id"], body["signal"], datetime.fromisoformat(body["issued"]),
            body["revision"], body["source"], tuple(_decode_point(point) for point in body["points"]),
            body["schema_version"], body.get("model_version"), body.get("input_revision"),
            body.get("confidence"), tuple(body.get("provenance", ())),
        )

    def record_decision(self, decision: CommandDecision) -> None:
        payload = _encoded({
            "id": decision.command_id, "device": decision.device_id,
            "revision": decision.configuration_revision, "applied": decision.applied,
            "reasons": decision.reasons, "schema_version": decision.schema_version,
        })
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO command_decisions (time, payload) VALUES (?, ?)",
                (_stamp(decision.decided_at), payload),
            )

    def record_advisory_event(self, event: AdvisoryEvent) -> None:
        """Append one typed event. Repeating an identical event ID is idempotent."""
        if not isinstance(event, AdvisoryEvent):
            raise TypeError("advisory events require the typed audit contract")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._insert_advisory_event(connection, event)

    def record_advisory_disposition(
        self, recommendation_id: str, *, kind: AdvisoryEventKind, actor_id: str, occurred_at: datetime,
    ) -> AdvisoryEvent:
        """Record one authenticated user's disposition against a stored proposal."""
        _advisory_id(recommendation_id, "recommendation ID")
        _advisory_id(actor_id, "actor ID")
        kind = AdvisoryEventKind(kind)
        if kind not in _DISPOSITIONS:
            raise ValueError("the event kind is not a manual disposition")
        occurred = as_utc(occurred_at)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            proposal, existing = self._advisory_link(connection, recommendation_id)
            if occurred < proposal.occurred_at:
                raise ValueError("a disposition cannot precede its proposal")
            if existing is not None:
                if existing.kind is kind and existing.actor_id == actor_id:
                    return existing
                raise ValueError("the recommendation already has a disposition")
            event = AdvisoryEvent(
                sha256(f"advisory-disposition:{recommendation_id}".encode()).hexdigest(),
                kind, occurred, proposal.configuration_revision, recommendation_id, actor_id,
            )
            self._insert_advisory_event(connection, event)
            return event

    def read_advisory_events(self, *, limit: int = 50) -> tuple[AdvisoryEvent, ...]:
        """Return the newest local audit events in stable order."""
        if type(limit) is not int or not 1 <= limit <= 250:
            raise ValueError("advisory read limit must be between 1 and 250")
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT {_ADVISORY_COLUMNS} FROM advisory_events ORDER BY time DESC, seq DESC LIMIT ?",
                (limit,),
            )
            return tuple(_read_advisory(row) for row in rows)

    @staticmethod
    def _advisory_link(
        connection: sqlite3.Connection, recommendation_id: str,
    ) -> tuple[AdvisoryEvent, AdvisoryEvent | None]:
        rows = connection.execute(
            f"SELECT {_ADVISORY_COLUMNS} FROM advisory_events WHERE recommendation_id = ? "
            "AND kind IN ('proposed', 'manual_applied', 'dismissed')",
            (recommendation_id,),
        )
        events = {event.kind: event for event in map(_read_advisory, rows)}
        proposal = events.get(AdvisoryEventKind.PROPOSED)
        if proposal is None:
            raise ValueError("the advisory recommendation is unknown")
        return proposal, events.get(AdvisoryEventKind.MANUAL_APPLIED) or events.get(AdvisoryEventKind.DISMISSED)

    @classmethod
    def _insert_advisory_event(cls, connection: sqlite3.Connection, event: AdvisoryEvent) -> None:
        known = connection.execute(
            f"SELECT {_ADVISORY_COLUMNS} FROM advisory_events WHERE id = ?", (event.event_id,),
        ).fetchone()
        if known is not None:
            if _read_advisory(known) != event:
                raise ValueError("record ID conflicts with existing advisory event")
            return
        if event.kind in _DISPOSITIONS:
            assert event.recommendation_id is not None
            proposal, disposition = cls._advisory_link(connection, event.recommendation_id)
            if disposition is not None:
                raise ValueError("the recommendation already has a disposition")
            if event.configuration_revision != proposal.configuration_revision:
                raise ValueError("disposition revision must match the proposal revision")
            if event.occurred_at < proposal.occurred_at:
                raise ValueError("a disposition cannot precede its proposal")
        try:
            connection.execute(
                f"INSERT INTO advisory_events ({_ADVISORY_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                _advisory_row(event),
            )
        except sqlite3.IntegrityError as error:
            raise ValueError("advisory event conflicts with an existing recommendation or disposition") from error

    @staticmethod
    def _prune_advisory(connection: sqlite3.Connection, now: datetime) -> int:
        cutoff = _stamp(now - _ADVISORY_RETENTION)
        return connection.execute(
            "DELETE FROM advisory_events AS event WHERE time < ? AND ("
            "kind != 'proposed' OR NOT EXISTS (SELECT 1 FROM advisory_events AS disposition "
            "WHERE disposition.recommendation_id = event.recommendation_id "
            "AND disposition.kind IN ('manual_applied', 'dismissed') AND disposition.time >= ?))",
            (cutoff, cutoff),
        ).rowcount

    def prune_advisory_events(self, *, now: datetime) -> int:
        """Prune the audit at 90 days while retaining the origin of surviving reports."""
        with self._connect() as connection:
            return self._prune_advisory(connection, as_utc(now))

    def prune(self, *, now: datetime) -> dict[str, int]:
        now = as_utc(now)
        retention = (
            ("measurements", "DELETE FROM measurements WHERE time < ?", timedelta(days=7)),
            ("forecast_snapshots", "DELETE FROM forecast_snapshots WHERE issued < ?", timedelta(days=365)),
            ("command_decisions", "DELETE FROM command_decisions WHERE time < ?", timedelta(days=90)),
        )
        with self._connect() as connection:
            counts = {
                name: connection.execute(statement, (_stamp(now - age),)).rowcount
                for name, statement, age in retention
            }
            self._prune_advisory(connection, now)
            return counts
