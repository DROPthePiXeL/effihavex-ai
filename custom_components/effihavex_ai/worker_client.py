"""Asynchronous Tier A client for the private, untrusted compute worker."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import math
import re
import secrets
import ssl
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from .ehx_core.compute import DatasetPurpose, DatasetSnapshot
from .ehx_core.compute_capability import AcceleratorKind, HardwareClass
from .ehx_core.forecast_wire import (
    FORECAST_CAPABILITY,
    FORECAST_MAX_RESPONSE_BYTES,
    BaselineForecastInput,
    ForecastContextMismatch,
    ForecastExpectation,
    decode_baseline_result,
)
from .ehx_core.forecasts import ForecastSnapshot
from .ehx_core.import_forecast import (
    REMOTE_IMPORT_FORECAST_CAPABILITY,
    RemoteImportForecastRequest,
    RemoteImportForecastResult,
)
from .ehx_core.optimization_wire import (
    JOINT_LOAD_CAPABILITY,
    MPC_BACKTEST_CAPABILITY,
    S1_CAPABILITY,
    S1_MAX_RESPONSE_BYTES,
    S2_CAPABILITY,
    S2_MAX_RESPONSE_BYTES,
    THERMAL_CAL_CAPABILITY,
    JointLoadWireRequest,
    JointLoadWireResult,
    MpcBacktestResult,
    S1WireRequest,
    S1WireResult,
    S2WireRequest,
    S2WireResult,
    ThermalCalibrationResult,
    verify_s1_wire_result,
    verify_s2_wire_result,
)
from .ehx_core.worker_wire import API_VERSION as _API_VERSION, SCHEMA_VERSION as _SCHEMA_VERSION

_CAPABILITY = "series_summary"
_DATASET_CAPABILITY = "dataset_summary"
_REMOTE_CAPABILITIES = frozenset({_DATASET_CAPABILITY, REMOTE_IMPORT_FORECAST_CAPABILITY})
_REMOTE_SCOPE = "minimized_dataset"
_MAX_VALUES = 4096
_MAX_REQUEST_BYTES = 128 * 1024
_MAX_RESPONSE_BYTES = 16 * 1024
_RETRY_COOLDOWN = 1.0
_IDENTIFIER = re.compile(r"[A-Za-z0-9._-]{1,128}")
_ENGINE_VERSION = re.compile(r"[0-9]{1,8}(?:\.[0-9]{1,8}){2}(?:[-+][A-Za-z0-9.-]{1,32})?")
_VERSION_REQUIREMENT = f"EffiHavex requires worker API {_API_VERSION} with wire schema {_SCHEMA_VERSION}."
_UTC_TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z", re.ASCII
)
_LOCAL_NETWORKS = tuple(
    ipaddress.IPv4Network(prefix)
    for prefix in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


class WorkerError(Exception):
    """The worker could not supply a usable response."""


class WorkerUnavailable(WorkerError):
    """No authenticated usable transport was available."""


class WorkerIncompatible(WorkerError):
    """Tier A and Tier B did not agree on a protocol version."""


class WorkerBusy(WorkerError):
    """The client or the worker cannot accept more requests yet."""


class WorkerStale(WorkerError):
    """The job response no longer applies to the current configuration."""


@dataclass(frozen=True, slots=True)
class RemoteWorkerTLS:
    """Explicit outbound authorization using a dedicated CA and client identity."""

    ca_file: str | Path
    certificate_file: str | Path
    key_file: str | Path = field(repr=False)

    def __post_init__(self) -> None:
        if any(not isinstance(path, (str, Path)) or not str(path) for path in (
            self.ca_file, self.certificate_file, self.key_file,
        )):
            raise ValueError("Remote TLS requires a CA file and both client PEM files.")

    def context(self) -> ssl.SSLContext:
        """Load only the configured trust anchors and require the endpoint IP SAN."""
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.hostname_checks_common_name = False
        context.load_verify_locations(cafile=self.ca_file)
        context.load_cert_chain(self.certificate_file, self.key_file, password="")
        return context


@dataclass(frozen=True, slots=True)
class WorkerComputeHealth:
    """Allowlisted, advisory hardware summary from authenticated worker health."""

    hardware_class: HardwareClass
    architecture: str
    effective_cpu_cores: float
    effective_memory_mib: int | None
    compute_thread_budget: int
    accelerator_kind_counts: tuple[tuple[AcceleratorKind, int], ...]

    @classmethod
    def from_wire(cls, value: object) -> WorkerComputeHealth:
        fields = {
            "schema_version", "hardware_class", "architecture", "effective_cpu_cores",
            "effective_memory_mib", "compute_thread_budget", "accelerator_kind_counts",
        }
        if not isinstance(value, dict) or set(value) != fields:
            raise ValueError("Invalid worker compute summary fields.")
        architecture = value["architecture"]
        cores = _finite_number(value["effective_cpu_cores"])
        memory = value["effective_memory_mib"]
        budget = value["compute_thread_budget"]
        accelerators = value["accelerator_kind_counts"]
        if (
            type(value["schema_version"]) is not int or value["schema_version"] != 1
            or architecture not in ("x86_64", "x86", "arm64", "arm", "riscv64", "ppc64le", "s390x", "unknown")
            or cores <= 0 or (memory is not None and (type(memory) is not int or memory < 0))
            or type(budget) is not int or not 1 <= budget <= max(1, math.floor(cores * 0.75))
            or not isinstance(accelerators, dict) or len(accelerators) > len(AcceleratorKind)
            or any(type(count) is not int or count < 1 for count in accelerators.values())
        ):
            raise ValueError("Invalid worker compute summary values.")
        return cls(
            HardwareClass(value["hardware_class"]), architecture, cores, memory, budget,
            tuple((AcceleratorKind(kind), count) for kind, count in sorted(accelerators.items())),
        )


@dataclass(frozen=True, slots=True)
class WorkerHealth:
    worker_instance: UUID
    capabilities: tuple[str, ...]
    api_version: int
    schema_version: int
    worker_time: datetime
    dataset_scope: bool = False
    compute: WorkerComputeHealth | None = field(default=None, compare=False)
    engine_version: str | None = field(default=None, compare=False)


@dataclass(frozen=True, slots=True)
class JobTicket:
    request_id: UUID
    worker_instance: UUID
    config_revision: str
    expires_at: datetime
    monotonic_deadline: float
    value_count: int
    forecast: ForecastExpectation | None = None
    input_revision: Callable[[], str] | None = field(default=None, repr=False, compare=False)
    dataset_snapshot_id: str | None = None
    wire_config_revision: str | None = field(default=None, repr=False)
    s1_request: S1WireRequest | None = field(default=None, repr=False, compare=False)
    s2_request: S2WireRequest | None = field(default=None, repr=False, compare=False)
    capability: str = _CAPABILITY


@dataclass(frozen=True, slots=True)
class SeriesSummary:
    count: int
    minimum: float
    maximum: float
    mean: float


@dataclass(frozen=True, slots=True)
class JobReport:
    state: str
    result: SeriesSummary | ForecastSnapshot | S1WireResult | S2WireResult | ThermalCalibrationResult | MpcBacktestResult | JointLoadWireResult | RemoteImportForecastResult | None = None
    received_at: datetime | None = field(default=None, compare=False)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _wire_time(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _read_time(value: object) -> datetime:
    if not isinstance(value, str) or not _UTC_TIMESTAMP.fullmatch(value):
        raise ValueError("Invalid protocol timestamp.")
    return datetime.fromisoformat(value)


def _read_uuid(value: object) -> UUID:
    if not isinstance(value, str) or len(value) != 36:
        raise ValueError("Invalid protocol identifier.")
    parsed = UUID(value)
    if str(parsed) != value:
        raise ValueError("Invalid protocol identifier.")
    return parsed


def _finite_number(value: object) -> float:
    if type(value) not in (int, float):
        raise ValueError("Expected a finite number.")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Expected a finite number.")
    return number


def _json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON member.")
        result[key] = value
    return result


def _reject_json_constant(_value: str) -> object:
    raise ValueError("Invalid JSON number.")


def _trusted_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


class WorkerClient:
    """Opt-in private worker connection. Instantiating it performs no network I/O."""

    def __init__(
        self,
        endpoint: str,
        token: str,
        *,
        ssl_context: ssl.SSLContext | None = None,
        remote_tls: RemoteWorkerTLS | None = None,
        timeout: float = 2.0,
    ) -> None:
        url = urlsplit(endpoint)
        if not url.hostname or url.username is not None or url.path not in ("", "/"):
            raise ValueError("Use a private worker endpoint with no credentials or path.")
        address = ipaddress.IPv4Address(url.hostname)
        if (
            url.query or url.fragment or not any(address in network for network in _LOCAL_NETWORKS)
            or url.scheme not in ("http", "https")
            or (url.scheme == "http" and not address.is_loopback)
        ):
            raise ValueError("Use HTTPS on a private IPv4 address or HTTP on loopback.")
        if ssl_context is not None and (
            not ssl_context.check_hostname or ssl_context.verify_mode != ssl.CERT_REQUIRED
            or ssl_context.minimum_version < ssl.TLSVersion.TLSv1_2
        ):
            raise ValueError("TLS must verify the server identity and require TLS 1.2 or newer.")
        if remote_tls is not None and (
            not isinstance(remote_tls, RemoteWorkerTLS) or ssl_context is not None or url.scheme != "https"
        ):
            raise ValueError("Remote worker mode requires dedicated mutual TLS over HTTPS.")
        if not 32 <= len(token) <= 256 or not all(33 <= ord(char) <= 126 for char in token):
            raise ValueError("Worker token must contain 32–256 visible ASCII characters.")
        if not 0.1 <= timeout <= 10.0:
            raise ValueError("Worker timeout must be between 0.1 and 10 seconds.")
        self._host = str(address)
        self._secure = url.scheme == "https"
        self._port = url.port if url.port is not None else (443 if self._secure else 80)
        if self._port == 0:
            raise ValueError("The worker endpoint must have a valid listening port.")
        self._ssl_context = ssl_context
        self._remote_tls = remote_tls
        self._pseudonym_key = secrets.token_bytes(32) if remote_tls is not None else None
        self._token = token
        self._timeout = timeout
        self._health: WorkerHealth | None = None
        self._health_lock = asyncio.Lock()
        self._connections = asyncio.BoundedSemaphore(4)
        self._reconnect_after = 0.0

    async def health(self) -> WorkerHealth:
        """Negotiate on first contact, then heartbeat and renegotiate on restart."""
        if self._health_lock.locked():
            raise WorkerBusy("Worker negotiation is already in progress.")
        async with self._health_lock:
            tick = asyncio.get_running_loop().time()
            if tick < self._reconnect_after:
                raise WorkerUnavailable("The worker reconnect cooldown is active.")
            try:
                if self._health is not None:
                    response = await self._call("GET", "/v1/heartbeat")
                    heartbeat = self._parse_health(response)
                    if heartbeat.worker_instance == self._health.worker_instance:
                        self._health = heartbeat
                        return heartbeat
                    self._health = None
                response = await self._call(
                    "POST", "/v1/negotiate",
                    {"api_versions": [_API_VERSION], "schema_versions": [_SCHEMA_VERSION]},
                )
                self._health = self._parse_health(response)
                return self._health
            except WorkerError:
                self._health = None
                self._reconnect_after = asyncio.get_running_loop().time() + _RETRY_COOLDOWN
                raise

    async def submit_summary(
        self,
        values: Iterable[float],
        *,
        current_revision: Callable[[], str],
        lifetime: float = 10.0,
        priority: str = "current",
    ) -> JobTicket:
        """Send an immutable snapshot, capturing the live revision before any I/O."""
        if self._remote_tls is not None:
            raise WorkerIncompatible("Remote summaries require a minimized dataset snapshot.")
        revision = current_revision()
        if not isinstance(revision, str) or not _IDENTIFIER.fullmatch(revision):
            raise ValueError("Invalid configuration revision.")
        if not 0 < lifetime <= 300 or priority not in ("current", "background"):
            raise ValueError("Invalid worker lifetime or priority.")
        snapshot: list[float] = []
        for value in values:
            if len(snapshot) >= _MAX_VALUES:
                raise ValueError("The worker snapshot is too large.")
            snapshot.append(_finite_number(value))
        if not snapshot:
            raise ValueError("The worker snapshot is empty.")
        return await self._submit(
            _CAPABILITY, {"values": snapshot}, revision, current_revision, lifetime, priority,
            value_count=len(snapshot),
        )

    async def submit_dataset_summary(
        self,
        dataset: DatasetSnapshot,
        *,
        current_revision: Callable[[], str],
        lifetime: float = 10.0,
        priority: str = "current",
    ) -> JobTicket:
        """Send a single explicitly allowed feature using the isolated remote capability."""
        if self._pseudonym_key is None:
            raise WorkerIncompatible("A dataset summary requires explicitly enabled remote worker mode.")
        if (
            not isinstance(dataset, DatasetSnapshot) or dataset.purpose is not DatasetPurpose.SUMMARY
            or len(dataset.features) != 1 or not 1 <= len(dataset.rows) <= _MAX_VALUES
        ):
            raise ValueError("A remote summary requires a bounded single-feature summary dataset.")
        revision = current_revision()
        if not isinstance(revision, str) or not _IDENTIFIER.fullmatch(revision):
            raise ValueError("Invalid configuration revision.")
        if not 0 < lifetime <= 300 or priority not in ("current", "background"):
            raise ValueError("Invalid worker lifetime or priority.")
        pseudonym = hmac.new(self._pseudonym_key, revision.encode("ascii"), hashlib.sha256).hexdigest()
        return await self._submit(
            _DATASET_CAPABILITY, dataset.to_wire(), revision, current_revision, lifetime, priority,
            value_count=len(dataset.rows), dataset_snapshot_id=dataset.snapshot_id,
            wire_config_revision=pseudonym,
        )

    async def submit_remote_import_forecast(
        self,
        request: RemoteImportForecastRequest,
        *,
        current_revision: Callable[[], str],
        lifetime: float = 15.0,
        priority: str = "current",
    ) -> JobTicket:
        """Send a minimized numeric daily import series for remote next-day forecasting."""
        if self._pseudonym_key is None:
            raise WorkerIncompatible("Remote import forecasting requires explicitly enabled remote worker mode.")
        if not isinstance(request, RemoteImportForecastRequest):
            raise TypeError("A validated RemoteImportForecastRequest is required.")
        revision = current_revision()
        if not isinstance(revision, str) or not _IDENTIFIER.fullmatch(revision):
            raise ValueError("Invalid configuration revision.")
        if not 0 < lifetime <= 300 or priority not in ("current", "background"):
            raise ValueError("Invalid worker lifetime or priority.")
        pseudonym = hmac.new(self._pseudonym_key, revision.encode("ascii"), hashlib.sha256).hexdigest()
        return await self._submit(
            REMOTE_IMPORT_FORECAST_CAPABILITY, request.to_wire(), revision, current_revision, lifetime, priority,
            value_count=len(request.rows), dataset_snapshot_id=request.dataset_snapshot_id,
            wire_config_revision=pseudonym,
        )

    async def submit_baseline_forecast(
        self,
        forecast: BaselineForecastInput,
        *,
        current_revision: Callable[[], str],
        current_input_revision: Callable[[], str],
        lifetime: float = 10.0,
        priority: str = "current",
    ) -> JobTicket:
        """Submit a forecast snapshot only while both live revisions still match."""
        if self._remote_tls is not None:
            raise WorkerIncompatible("The remote worker scope does not include baseline forecast payloads.")
        if not isinstance(forecast, BaselineForecastInput):
            raise TypeError("A validated baseline forecast input is required.")
        revision = current_revision()
        if not isinstance(revision, str) or not _IDENTIFIER.fullmatch(revision):
            raise ValueError("Invalid configuration revision.")
        if not 0 < lifetime <= 300 or priority not in ("current", "background"):
            raise ValueError("Invalid worker lifetime or priority.")
        if forecast.issued_at > _utc_now() or forecast.input_revision != current_input_revision():
            raise WorkerStale("The baseline forecast context is not currently available.")
        return await self._submit(
            FORECAST_CAPABILITY, forecast.to_wire(), revision, current_revision, lifetime, priority,
            forecast=ForecastExpectation.for_input(forecast), input_revision=current_input_revision,
        )

    async def submit_s1_optimization(
        self,
        s1_request: S1WireRequest,
        *,
        current_revision: Callable[[], str],
        lifetime: float = 15.0,
        priority: str = "current",
    ) -> JobTicket:
        """Submit minimized S1 advisory optimization; verify worker output before use."""
        if self._remote_tls is not None:
            raise WorkerIncompatible("Remote worker scope does not include S1 optimization.")
        if not isinstance(s1_request, S1WireRequest):
            raise TypeError("A validated S1WireRequest is required.")
        revision = current_revision()
        if not isinstance(revision, str) or not _IDENTIFIER.fullmatch(revision):
            raise ValueError("Invalid configuration revision.")
        if not 0 < lifetime <= 300 or priority not in ("current", "background"):
            raise ValueError("Invalid worker lifetime or priority.")
        return await self._submit(
            S1_CAPABILITY, s1_request.to_wire(), revision, current_revision, lifetime, priority,
            s1_request=s1_request,
        )

    async def submit_s2_optimization(
        self,
        s2_request: S2WireRequest,
        *,
        current_revision: Callable[[], str],
        lifetime: float = 20.0,
        priority: str = "current",
    ) -> JobTicket:
        """Submit minimized S2 thermal+battery MILP; verify worker output before use."""
        if self._remote_tls is not None:
            raise WorkerIncompatible("Remote worker scope does not include S2 optimization.")
        if not isinstance(s2_request, S2WireRequest):
            raise TypeError("A validated S2WireRequest is required.")
        revision = current_revision()
        if not isinstance(revision, str) or not _IDENTIFIER.fullmatch(revision):
            raise ValueError("Invalid configuration revision.")
        if not 0 < lifetime <= 300 or priority not in ("current", "background"):
            raise ValueError("Invalid worker lifetime or priority.")
        return await self._submit(
            S2_CAPABILITY, s2_request.to_wire(), revision, current_revision, lifetime, priority,
            s2_request=s2_request,
        )

    async def submit_thermal_calibration(
        self,
        samples: Iterable[tuple[float, float, float, float]],
        *,
        current_revision: Callable[[], str],
        lifetime: float = 15.0,
        priority: str = "background",
    ) -> JobTicket:
        if self._remote_tls is not None:
            raise WorkerIncompatible("Remote worker scope does not include thermal calibration.")
        rows = [[float(a), float(b), float(c), float(d)] for a, b, c, d in samples]
        if not 3 <= len(rows) <= 2016:
            raise ValueError("Thermal calibration requires 3 to 2016 samples.")
        revision = current_revision()
        if not isinstance(revision, str) or not _IDENTIFIER.fullmatch(revision):
            raise ValueError("Invalid configuration revision.")
        return await self._submit(
            THERMAL_CAL_CAPABILITY, {"samples": rows}, revision, current_revision, lifetime, priority,
        )

    async def submit_mpc_backtest(
        self,
        s1_request: S1WireRequest,
        *,
        current_revision: Callable[[], str],
        lifetime: float = 20.0,
        priority: str = "background",
    ) -> JobTicket:
        if self._remote_tls is not None:
            raise WorkerIncompatible("Remote worker scope does not include MPC backtesting.")
        if not isinstance(s1_request, S1WireRequest):
            raise TypeError("A validated S1WireRequest is required.")
        revision = current_revision()
        if not isinstance(revision, str) or not _IDENTIFIER.fullmatch(revision):
            raise ValueError("Invalid configuration revision.")
        return await self._submit(
            MPC_BACKTEST_CAPABILITY, s1_request.to_wire(), revision, current_revision, lifetime, priority,
            s1_request=s1_request,
        )

    async def submit_joint_load_schedule(
        self,
        joint_request: JointLoadWireRequest,
        *,
        current_revision: Callable[[], str],
        lifetime: float = 20.0,
        priority: str = "current",
    ) -> JobTicket:
        if self._remote_tls is not None:
            raise WorkerIncompatible("Remote worker scope does not include joint load scheduling.")
        if not isinstance(joint_request, JointLoadWireRequest):
            raise TypeError("A validated JointLoadWireRequest is required.")
        revision = current_revision()
        if not isinstance(revision, str) or not _IDENTIFIER.fullmatch(revision):
            raise ValueError("Invalid configuration revision.")
        return await self._submit(
            JOINT_LOAD_CAPABILITY, joint_request.to_wire(), revision, current_revision, lifetime, priority,
        )

    async def _submit(
        self,
        capability: str,
        payload: dict[str, object],
        revision: str,
        current_revision: Callable[[], str],
        lifetime: float,
        priority: str,
        *,
        value_count: int = 0,
        forecast: ForecastExpectation | None = None,
        input_revision: Callable[[], str] | None = None,
        dataset_snapshot_id: str | None = None,
        wire_config_revision: str | None = None,
        s1_request: S1WireRequest | None = None,
        s2_request: S2WireRequest | None = None,
    ) -> JobTicket:
        created_at = _utc_now()
        deadline = asyncio.get_running_loop().time() + lifetime
        health = await self.health()
        if capability not in health.capabilities:
            raise WorkerIncompatible("The worker does not support the requested analytics capability.")
        ticket = JobTicket(
            uuid4(), health.worker_instance, revision, created_at + timedelta(seconds=lifetime),
            deadline, value_count, forecast, input_revision, dataset_snapshot_id, wire_config_revision,
            s1_request, s2_request, capability,
        )
        self._require_current(ticket, current_revision)
        response = await self._call(
            "POST",
            "/v1/jobs",
            {
                "api_version": _API_VERSION,
                "schema_version": _SCHEMA_VERSION,
                "request_id": str(ticket.request_id),
                "config_revision": wire_config_revision or revision,
                "created_at": _wire_time(created_at),
                "expires_at": _wire_time(ticket.expires_at),
                "priority": priority,
                "capability": capability,
                "payload": payload,
            },
            expected_status=202,
        )
        self._parse_report(response, ticket, current_revision)
        return ticket

    async def poll(self, ticket: JobTicket, *, current_revision: Callable[[], str]) -> JobReport:
        return await self._get_job("GET", ticket, current_revision)

    async def cancel(self, ticket: JobTicket, *, current_revision: Callable[[], str]) -> JobReport:
        return await self._get_job("DELETE", ticket, current_revision)

    async def _get_job(
        self, method: str, ticket: JobTicket, current_revision: Callable[[], str],
    ) -> JobReport:
        self._require_current(ticket, current_revision)
        response = await self._call(
            method, f"/v1/jobs/{ticket.request_id}",
            max_response_bytes=(
                S2_MAX_RESPONSE_BYTES if ticket.s2_request is not None
                else S1_MAX_RESPONSE_BYTES if ticket.s1_request is not None
                else FORECAST_MAX_RESPONSE_BYTES if ticket.forecast
                else _MAX_RESPONSE_BYTES
            ),
        )
        return self._parse_report(response, ticket, current_revision)

    def _require_current(self, ticket: JobTicket, current_revision: Callable[[], str]) -> datetime:
        now = _utc_now()
        if (
            current_revision() != ticket.config_revision
            or now >= ticket.expires_at
            or asyncio.get_running_loop().time() >= ticket.monotonic_deadline
            or (self._health is not None and self._health.worker_instance != ticket.worker_instance)
            or (ticket.forecast is not None and (
                ticket.forecast.issued_at > now or ticket.input_revision is None
                or ticket.input_revision() != ticket.forecast.input_revision
            ))
        ):
            raise WorkerStale("The worker job no longer matches the current request context.")
        return now

    def _parse_report(
        self, response: dict[str, object], ticket: JobTicket, current_revision: Callable[[], str]
    ) -> JobReport:
        self._require_current(ticket, current_revision)
        self._require_version(response)
        try:
            if _read_uuid(response.get("worker_instance")) != ticket.worker_instance:
                self._health = None
                raise WorkerStale("The worker instance changed.")
            if (
                _read_uuid(response.get("request_id")) != ticket.request_id
                or response.get("config_revision") != (ticket.wire_config_revision or ticket.config_revision)
                or _read_time(response.get("expires_at")) != ticket.expires_at
                or response.get("dataset_snapshot_id") != ticket.dataset_snapshot_id
            ):
                raise WorkerStale("The worker response does not match the request.")
            state = response.get("state")
            if state not in ("queued", "running", "succeeded", "failed", "cancelled", "expired"):
                raise ValueError("Invalid job state.")
            if state == "expired":
                raise WorkerStale("The worker job has expired.")
            result = response.get("result")
            if state == "succeeded":
                if ticket.capability == MPC_BACKTEST_CAPABILITY:
                    parsed_mpc = MpcBacktestResult.from_wire(result)
                    return JobReport(state, parsed_mpc, self._require_current(ticket, current_revision))
                if ticket.capability == THERMAL_CAL_CAPABILITY:
                    parsed_cal = ThermalCalibrationResult.from_wire(result)
                    return JobReport(state, parsed_cal, self._require_current(ticket, current_revision))
                if ticket.capability == JOINT_LOAD_CAPABILITY:
                    parsed_joint = JointLoadWireResult.from_wire(result)
                    return JobReport(state, parsed_joint, self._require_current(ticket, current_revision))
                if ticket.capability == REMOTE_IMPORT_FORECAST_CAPABILITY:
                    parsed_remote_fc = RemoteImportForecastResult.from_wire(result)
                    if parsed_remote_fc.dataset_snapshot_id != ticket.dataset_snapshot_id:
                        raise WorkerStale("The forecast snapshot does not match the request.")
                    return JobReport(state, parsed_remote_fc, self._require_current(ticket, current_revision))
                if ticket.s2_request is not None:
                    verified_s2 = verify_s2_wire_result(result, ticket.s2_request)
                    return JobReport(state, verified_s2, self._require_current(ticket, current_revision))
                if ticket.s1_request is not None:
                    verified = verify_s1_wire_result(result, ticket.s1_request)
                    received_at = self._require_current(ticket, current_revision)
                    return JobReport(state, verified, received_at)
                if ticket.forecast is None:
                    return JobReport(state, self._parse_summary(result, ticket.value_count))
                snapshot = decode_baseline_result(result, ticket.forecast, ticket.config_revision)
                received_at = self._require_current(ticket, current_revision)
                return JobReport(state, snapshot, received_at)
            if "result" in response:
                raise ValueError("Invalid result for this job state.")
            return JobReport(state)
        except ForecastContextMismatch as exc:
            raise WorkerStale("The baseline forecast does not match the request context.") from exc
        except (ValueError, OverflowError) as exc:
            raise WorkerUnavailable("The worker returned a malformed job response.") from exc

    @staticmethod
    def _parse_summary(result: object, count: int) -> SeriesSummary:
        if (
            not isinstance(result, dict) or set(result) != {"count", "minimum", "maximum", "mean"}
            or type(result["count"]) is not int or result["count"] != count
        ):
            raise ValueError("Invalid series summary.")
        minimum = _finite_number(result["minimum"])
        maximum = _finite_number(result["maximum"])
        mean = _finite_number(result["mean"])
        if not minimum <= mean <= maximum:
            raise ValueError("Inconsistent series summary.")
        return SeriesSummary(count, minimum, maximum, mean)

    @staticmethod
    def _require_version(response: dict[str, object]) -> None:
        if (
            type(response.get("api_version")) is not int or response["api_version"] != _API_VERSION
            or type(response.get("schema_version")) is not int
            or response["schema_version"] != _SCHEMA_VERSION
        ):
            raise WorkerIncompatible(_VERSION_REQUIREMENT)

    def _parse_health(self, response: dict[str, object]) -> WorkerHealth:
        self._require_version(response)
        capabilities = response.get("capabilities")
        if (
            response.get("status") != "ready" or not isinstance(capabilities, list)
            or len(capabilities) > 32
            or any(not isinstance(item, str) or not _IDENTIFIER.fullmatch(item) for item in capabilities)
        ):
            raise WorkerUnavailable("The worker did not report a valid ready state.")
        scope = response.get("scope")
        if self._remote_tls is not None:
            if (
                scope != _REMOTE_SCOPE
                or _DATASET_CAPABILITY not in capabilities
                or len(set(capabilities)) != len(capabilities)
                or not set(capabilities) <= _REMOTE_CAPABILITIES
            ):
                raise WorkerIncompatible("The worker does not advertise the required remote dataset scope.")
        elif scope is not None:
            raise WorkerIncompatible("The worker requires an explicitly enabled remote scope.")
        try:
            instance = _read_uuid(response.get("worker_instance"))
            worker_time = _read_time(response.get("worker_time"))
        except ValueError as exc:
            raise WorkerUnavailable("The worker returned malformed health data.") from exc
        compute = None
        if "compute_capabilities" in response:
            try:
                compute = WorkerComputeHealth.from_wire(response["compute_capabilities"])
            except (ValueError, OverflowError):
                # Advisory extensions cannot make the authenticated worker unavailable.
                pass
        engine = response.get("engine_version")
        engine_version = engine if isinstance(engine, str) and _ENGINE_VERSION.fullmatch(engine) else None
        return WorkerHealth(
            instance, tuple(capabilities), _API_VERSION, _SCHEMA_VERSION, worker_time, scope is not None, compute,
            engine_version,
        )

    async def _call(
        self,
        method: str,
        path: str,
        payload: dict[str, object] | None = None,
        *,
        expected_status: int = 200,
        max_response_bytes: int = _MAX_RESPONSE_BYTES,
    ) -> dict[str, object]:
        body = b"" if payload is None else json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
        if len(body) > _MAX_REQUEST_BYTES:
            raise ValueError("The worker request exceeds its body size limit.")
        if self._connections.locked():
            raise WorkerBusy("The client has reached its connection capacity.")
        context = self._ssl_context
        async with self._connections:
            writer: asyncio.StreamWriter | None = None
            try:
                async with asyncio.timeout(self._timeout):
                    if self._secure and context is None:
                        load_context = self._remote_tls.context if self._remote_tls is not None else _trusted_context
                        context = await asyncio.to_thread(load_context)
                        self._ssl_context = context
                    reader, writer = await asyncio.open_connection(
                        self._host, self._port, ssl=context if self._secure else None, limit=8192,
                    )
                    request = (
                        f"{method} {path} HTTP/1.0\r\nHost: {self._host}:{self._port}\r\n"
                        f"Authorization: Bearer {self._token}\r\nAccept: application/json\r\n"
                        f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
                        "Connection: close\r\n\r\n"
                    )
                    writer.write(request.encode("ascii") + body)
                    await writer.drain()
                    status, response = await self._read_response(reader, max_response_bytes)
            except (OSError, EOFError, ValueError, RecursionError, asyncio.LimitOverrunError):
                self._health = None
                self._reconnect_after = asyncio.get_running_loop().time() + _RETRY_COOLDOWN
                raise WorkerUnavailable("The worker did not return valid authenticated HTTP.") from None
            finally:
                if writer is not None:
                    writer.transport.abort()
        if status != expected_status:
            self._raise_response_error(status, response)
        return response

    @staticmethod
    async def _read_response(
        reader: asyncio.StreamReader, max_response_bytes: int = _MAX_RESPONSE_BYTES,
    ) -> tuple[int, dict[str, object]]:
        raw_headers = await reader.readuntil(b"\r\n\r\n")
        fields = raw_headers[:-4].split(b"\r\n")
        status_line = re.fullmatch(rb"HTTP/1\.[01] ([1-5][0-9]{2})(?: [^\r\n]*)?", fields[0])
        if status_line is None or len(fields) > 32:
            raise ValueError("Invalid HTTP response headers.")
        headers: dict[bytes, bytes] = {}
        for field in fields[1:]:
            key, separator, value = field.partition(b":")
            key = key.lower()
            if not separator or key in headers or not re.fullmatch(rb"[a-z0-9-]+", key):
                raise ValueError("Invalid HTTP response header.")
            headers[key] = value.strip()
        length = headers.get(b"content-length", b"")
        if (
            b"transfer-encoding" in headers or headers.get(b"content-type") != b"application/json"
            or not re.fullmatch(rb"[0-9]{1,6}", length) or not 1 <= int(length) <= max_response_bytes
        ):
            raise ValueError("Invalid HTTP response content.")
        raw_body = await reader.readexactly(int(length))
        body = json.loads(
            raw_body.decode("utf-8"), object_pairs_hook=_json_object,
            parse_constant=_reject_json_constant,
        )
        if not isinstance(body, dict):
            raise ValueError("Invalid worker response content.")
        return int(status_line[1]), body

    @staticmethod
    def _raise_response_error(status: int, response: dict[str, object]) -> None:
        error = response.get("error")
        code = error.get("code") if isinstance(error, dict) else None
        if status == 409 and code == "version_mismatch":
            raise WorkerIncompatible(_VERSION_REQUIREMENT)
        if status in (404, 410) and code in ("job_missing", "request_expired"):
            raise WorkerStale("The worker job has expired or is no longer available.")
        if status == 503 and code == "queue_full":
            raise WorkerBusy("The worker has reached its capacity.")
        raise WorkerUnavailable("The worker rejected the request.")
