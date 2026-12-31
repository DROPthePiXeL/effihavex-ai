"""Versioned wire contract for the development worker."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from http import HTTPStatus
from uuid import UUID

from custom_components.effihavex_ai.ehx_core.compute import DatasetPurpose, DatasetSnapshot
from custom_components.effihavex_ai.ehx_core.forecast_wire import FORECAST_CAPABILITY, BaselineForecastInput
from custom_components.effihavex_ai.ehx_core.import_forecast import (
    REMOTE_IMPORT_FORECAST_CAPABILITY,
    RemoteImportForecastRequest,
)
from custom_components.effihavex_ai.ehx_core.optimization_wire import (
    JOINT_LOAD_CAPABILITY,
    MPC_BACKTEST_CAPABILITY,
    S1_CAPABILITY,
    S2_CAPABILITY,
    THERMAL_CAL_CAPABILITY,
    JointLoadWireRequest,
    S1WireRequest,
    S2WireRequest,
    decode_thermal_calibration_input,
)
from custom_components.effihavex_ai.ehx_core.worker_wire import API_VERSION, SCHEMA_VERSION

CAPABILITY = "series_summary"
CAPABILITIES = (
    CAPABILITY,
    FORECAST_CAPABILITY,
    S1_CAPABILITY,
    S2_CAPABILITY,
    THERMAL_CAL_CAPABILITY,
    MPC_BACKTEST_CAPABILITY,
    JOINT_LOAD_CAPABILITY,
    REMOTE_IMPORT_FORECAST_CAPABILITY,
)
DATASET_SUMMARY_CAPABILITY = "dataset_summary"
REMOTE_CAPABILITIES = (DATASET_SUMMARY_CAPABILITY, REMOTE_IMPORT_FORECAST_CAPABILITY)
MAX_VALUES = 4096
MAX_BODY_BYTES = 128 * 1024
MAX_LIFETIME = timedelta(minutes=5)
FUTURE_SKEW = timedelta(seconds=5)

_REVISION_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,128}")
_UTC_PATTERN = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z", re.ASCII
)
_REQUEST_FIELDS = {
    "api_version", "schema_version", "request_id", "config_revision", "created_at",
    "expires_at", "priority", "capability", "payload",
}


class ProtocolError(ValueError):
    """Error that can be safely reported to a caller."""

    def __init__(self, status: HTTPStatus, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def invalid(message: str) -> ProtocolError:
    return ProtocolError(HTTPStatus.BAD_REQUEST, "invalid_request", message)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def format_time(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def parse_time(value: object, field: str) -> datetime:
    if not isinstance(value, str) or not _UTC_PATTERN.fullmatch(value):
        raise invalid(f"{field} must be an RFC 3339 UTC timestamp.")
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise invalid(f"{field} is not a valid date and time.") from exc


def parse_request_id(value: object) -> UUID:
    if isinstance(value, str) and len(value) == 36:
        try:
            request_id = UUID(value)
        except ValueError:
            pass
        else:
            if str(request_id) == value:
                return request_id
    raise invalid("request_id must be a canonical UUID.")


def validate_token(token: str) -> bytes:
    if not 32 <= len(token) <= 256 or not all(33 <= ord(char) <= 126 for char in token):
        raise ValueError("Worker token must contain 32–256 visible ASCII characters.")
    return token.encode("ascii")


def incompatible() -> ProtocolError:
    return ProtocolError(
        HTTPStatus.CONFLICT, "version_mismatch",
        f"This engine supports API {API_VERSION} with wire schema {SCHEMA_VERSION}.",
    )


def negotiate(body: object) -> None:
    if not isinstance(body, dict) or set(body) != {"api_versions", "schema_versions"}:
        raise invalid("Specify supported API and schema versions.")
    api_versions = _parse_versions(body["api_versions"])
    schema_versions = _parse_versions(body["schema_versions"])
    if API_VERSION not in api_versions or SCHEMA_VERSION not in schema_versions:
        raise incompatible()


def _parse_versions(value: object) -> list[int]:
    if (
        not isinstance(value, list) or not 1 <= len(value) <= 16
        or any(type(version) is not int or not 1 <= version <= 65_535 for version in value)
    ):
        raise invalid("Version lists must contain 1–16 positive integer versions.")
    return value


class Priority(str, Enum):
    CURRENT = "current"
    BACKGROUND = "background"


@dataclass(frozen=True, slots=True)
class JobRequest:
    request_id: UUID
    config_revision: str
    created_at: datetime
    expires_at: datetime
    priority: Priority
    values: tuple[float, ...]
    forecast: BaselineForecastInput | None = None
    dataset_snapshot_id: str | None = None
    capability: str = CAPABILITY
    s1_request: S1WireRequest | None = None
    thermal_samples: tuple[tuple[float, float, float, float], ...] | None = None
    s2_request: S2WireRequest | None = None
    joint_request: JointLoadWireRequest | None = None
    remote_import_forecast: RemoteImportForecastRequest | None = None

    def remaining_seconds(self, now: datetime) -> float:
        if self.expires_at <= now:
            raise ProtocolError(HTTPStatus.GONE, "request_expired", "The request has expired.")
        return (self.expires_at - now).total_seconds()

    @classmethod
    def parse(cls, body: object, now: datetime) -> JobRequest:
        if not isinstance(body, dict) or set(body) != _REQUEST_FIELDS:
            raise invalid("The job envelope must have exactly the defined fields.")
        if (
            type(body["api_version"]) is not int or body["api_version"] != API_VERSION
            or type(body["schema_version"]) is not int or body["schema_version"] != SCHEMA_VERSION
        ):
            raise incompatible()
        request_id = parse_request_id(body["request_id"])
        revision = body["config_revision"]
        if not isinstance(revision, str) or not _REVISION_PATTERN.fullmatch(revision):
            raise invalid("config_revision must be a 1–128 character revision identifier.")
        created_at = parse_time(body["created_at"], "created_at")
        expires_at = parse_time(body["expires_at"], "expires_at")
        if created_at - now > FUTURE_SKEW or not timedelta() < expires_at - created_at <= MAX_LIFETIME:
            raise invalid("The job has an invalid creation time or lifetime.")
        try:
            priority = Priority(body["priority"])
        except ValueError as exc:
            raise invalid("Unknown job priority.") from exc
        capability = body["capability"]
        values: tuple[float, ...] = ()
        forecast = None
        dataset_snapshot_id = None
        s1_request = None
        thermal_samples = None
        s2_request = None
        joint_request = None
        remote_import_forecast = None
        if capability == CAPABILITY:
            values = _parse_values(body["payload"])
        elif capability == DATASET_SUMMARY_CAPABILITY:
            if not re.fullmatch(r"[a-f0-9]{64}", revision):
                raise invalid("A remote configuration revision must be an opaque pseudonym.")
            try:
                dataset = DatasetSnapshot.from_wire(body["payload"])
            except (TypeError, ValueError, OverflowError) as exc:
                raise invalid("Invalid or oversized minimized dataset.") from exc
            if dataset.purpose is not DatasetPurpose.SUMMARY or len(dataset.features) != 1:
                raise invalid("Dataset summaries require a single approved feature.")
            dataset_snapshot_id = dataset.snapshot_id
            values = tuple(row[0] for row in dataset.rows)
        elif capability == REMOTE_IMPORT_FORECAST_CAPABILITY:
            if not re.fullmatch(r"[a-f0-9]{64}", revision):
                raise invalid("A remote configuration revision must be an opaque pseudonym.")
            try:
                remote_import_forecast = RemoteImportForecastRequest.from_wire(body["payload"])
            except (TypeError, ValueError, OverflowError) as exc:
                raise invalid("Invalid or oversized remote import forecast payload.") from exc
            dataset_snapshot_id = remote_import_forecast.dataset_snapshot_id
        elif capability == FORECAST_CAPABILITY:
            try:
                forecast = BaselineForecastInput.from_wire(body["payload"])
            except (TypeError, ValueError, OverflowError) as exc:
                raise invalid("Invalid or oversized baseline forecast payload.") from exc
            if forecast.issued_at > min(created_at, now):
                raise invalid("A baseline forecast issue time must be locally available at submission.")
        elif capability in (S1_CAPABILITY, MPC_BACKTEST_CAPABILITY):
            try:
                s1_request = S1WireRequest.from_wire(body["payload"])
            except (TypeError, ValueError, OverflowError) as exc:
                raise invalid("Invalid S1 optimization payload.") from exc
        elif capability == THERMAL_CAL_CAPABILITY:
            try:
                thermal_samples = tuple(decode_thermal_calibration_input(body["payload"]))
            except (TypeError, ValueError, OverflowError) as exc:
                raise invalid("Invalid thermal calibration payload.") from exc
        elif capability == S2_CAPABILITY:
            try:
                s2_request = S2WireRequest.from_wire(body["payload"])
            except (TypeError, ValueError, OverflowError) as exc:
                raise invalid("Invalid S2 optimization payload.") from exc
        elif capability == JOINT_LOAD_CAPABILITY:
            try:
                joint_request = JointLoadWireRequest.from_wire(body["payload"])
            except (TypeError, ValueError, OverflowError) as exc:
                raise invalid("Invalid joint load scheduling payload.") from exc
        else:
            raise ProtocolError(
                HTTPStatus.BAD_REQUEST, "unsupported_capability", "The requested job is unavailable."
            )
        request = cls(
            request_id, revision, created_at, expires_at, priority, values, forecast,
            dataset_snapshot_id, capability, s1_request, thermal_samples, s2_request, joint_request,
            remote_import_forecast,
        )
        request.remaining_seconds(now)
        return request


def _parse_values(payload: object) -> tuple[float, ...]:
    if not isinstance(payload, dict) or set(payload) != {"values"}:
        raise invalid("series_summary requires a values array.")
    values = payload["values"]
    if not isinstance(values, list) or not 1 <= len(values) <= MAX_VALUES:
        raise invalid(f"values must contain 1–{MAX_VALUES} finite numbers.")
    result: list[float] = []
    for value in values:
        if type(value) not in (int, float):
            raise invalid("values must contain only finite numbers.")
        try:
            number = float(value)
        except OverflowError as exc:
            raise invalid("A value exceeds the supported floating-point range.") from exc
        if not math.isfinite(number):
            raise invalid("values must contain only finite numbers.")
        result.append(number)
    return tuple(result)
