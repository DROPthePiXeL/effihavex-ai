"""Versioned contracts for bounded, privacy-minimized Tier B computation."""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256
import hmac
from itertools import islice
import json
from math import isfinite
import re
from typing import Protocol

from .contracts import validate_schema


_MAX_ROWS = 4_096
_MAX_FEATURES = 8
_MAX_ARTIFACT_BYTES = 4 * 1024 * 1024
_IDENTIFIER = re.compile(r"[a-zA-Z0-9._-]{1,128}")
_DIGEST = re.compile(r"[a-f0-9]{64}")


class DatasetPurpose(StrEnum):
    SUMMARY = "summary"
    FORECAST_TRAINING = "forecast_training"
    PORTABLE_INFERENCE = "portable_inference"
    SIMULATION = "simulation"


class DatasetFeature(StrEnum):
    PV_POWER_KW = "pv_power_kw"
    LOAD_POWER_KW = "load_power_kw"
    WIND_POWER_KW = "wind_power_kw"
    OUTDOOR_TEMPERATURE_C = "outdoor_temperature_c"
    GENERATED_ENERGY_KWH = "generated_energy_kwh"
    DAILY_IMPORT_KWH = "daily_import_kwh"
    IMPORT_PRICE = "import_price"
    EXPORT_PRICE = "export_price"


def _finite(value: object) -> float:
    if type(value) not in (int, float):
        raise ValueError("compute data values must be finite JSON numbers")
    try:
        numeric = float(value)
    except OverflowError as error:
        raise ValueError("compute data values must be finite JSON numbers") from error
    if not isfinite(numeric):
        raise ValueError("compute data values must be finite JSON numbers")
    return numeric


def _bounded_rows(rows: Iterable[Iterable[float]], width: int) -> tuple[tuple[float, ...], ...]:
    result = []
    for row in islice(rows, _MAX_ROWS + 1):
        values = tuple(_finite(value) for value in islice(row, width + 1))
        if len(values) != width:
            raise ValueError("compute data width does not match the feature list")
        result.append(values)
    if not 1 <= len(result) <= _MAX_ROWS:
        raise ValueError(f"compute snapshots must contain between 1 and {_MAX_ROWS} rows")
    return tuple(result)


@dataclass(frozen=True, slots=True)
class DatasetSnapshot:
    """Only numeric samples, approved feature labels, and a pseudonymous ID."""

    snapshot_id: str
    purpose: DatasetPurpose
    features: tuple[DatasetFeature, ...]
    rows: tuple[tuple[float, ...], ...]
    schema_version: int = 1

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        if not isinstance(self.snapshot_id, str) or _DIGEST.fullmatch(self.snapshot_id) is None:
            raise ValueError("snapshot ID must be an opaque SHA-256 pseudonym")
        features = tuple(DatasetFeature(feature) for feature in islice(self.features, _MAX_FEATURES + 1))
        if not 1 <= len(features) <= _MAX_FEATURES or len(features) != len(set(features)):
            raise ValueError("compute features must be distinct approved labels")
        object.__setattr__(self, "purpose", DatasetPurpose(self.purpose))
        object.__setattr__(self, "features", features)
        object.__setattr__(self, "rows", _bounded_rows(self.rows, len(features)))

    @classmethod
    def from_rows(
        cls, *, purpose: DatasetPurpose, features: Iterable[DatasetFeature],
        rows: Iterable[Iterable[float]], source_id: str, pseudonym_key: bytes,
    ) -> "DatasetSnapshot":
        if not isinstance(source_id, str) or not 1 <= len(source_id) <= 512:
            raise ValueError("a local snapshot source identity is required")
        if not isinstance(pseudonym_key, bytes) or len(pseudonym_key) < 32:
            raise ValueError("snapshot pseudonymization requires a separate key of at least 32 bytes")
        draft = cls("0" * 64, purpose, tuple(islice(features, _MAX_FEATURES + 1)), rows)
        identity = json.dumps(
            [draft.schema_version, source_id, draft.purpose, draft.features, draft.rows],
            separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
        snapshot_id = hmac.new(pseudonym_key, identity, sha256).hexdigest()
        return cls(snapshot_id, draft.purpose, draft.features, draft.rows)

    def to_wire(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "snapshot_id": self.snapshot_id,
            "purpose": self.purpose.value,
            "features": [feature.value for feature in self.features],
            "rows": [list(row) for row in self.rows],
        }

    @classmethod
    def from_wire(cls, value: object) -> "DatasetSnapshot":
        fields = {"schema_version", "snapshot_id", "purpose", "features", "rows"}
        if type(value) is not dict or set(value) != fields:
            raise ValueError("the dataset contains missing or disallowed fields")
        features, rows = value["features"], value["rows"]
        if type(features) is not list or type(rows) is not list or not 1 <= len(rows) <= _MAX_ROWS:
            raise ValueError("invalid bounded feature and row lists")
        if any(type(row) is not list for row in rows):
            raise ValueError("every wire observation must be a list of numbers")
        return cls(value["snapshot_id"], value["purpose"], features, rows, value["schema_version"])


class Workload(StrEnum):
    PORTABLE_INFERENCE = "portable_inference"
    LINEAR_TRAINING = "linear_training"
    MONTE_CARLO = "monte_carlo"


class BackendErrorCode(StrEnum):
    UNAVAILABLE = "unavailable"
    DRIVER = "driver"
    OUT_OF_MEMORY = "out_of_memory"
    TIMEOUT = "timeout"
    CONTENDED = "contended"
    TOLERANCE = "tolerance"


class BackendError(RuntimeError):
    def __init__(self, code: BackendErrorCode, message: str = "") -> None:
        self.code = BackendErrorCode(code)
        super().__init__(message or self.code.value)


class ArtifactFormat(StrEnum):
    JSON = "json"
    ONNX = "onnx"


MODEL_ARTIFACT_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class PortableArtifact:
    format: ArtifactFormat
    content: bytes
    sha256: str
    schema_version: int = MODEL_ARTIFACT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version, MODEL_ARTIFACT_SCHEMA_VERSION)
        object.__setattr__(self, "format", ArtifactFormat(self.format))
        if type(self.content) is not bytes or not 1 <= len(self.content) <= _MAX_ARTIFACT_BYTES:
            raise ValueError("portable artifact exceeds its byte limit or is empty")
        if not isinstance(self.sha256, str) or not _DIGEST.fullmatch(self.sha256) or not hmac.compare_digest(
            sha256(self.content).hexdigest(), self.sha256,
        ):
            raise ValueError("portable artifact checksum mismatch")

    @classmethod
    def build(cls, artifact_format: ArtifactFormat, content: bytes) -> "PortableArtifact":
        return cls(artifact_format, content, sha256(content).hexdigest())


@dataclass(frozen=True, slots=True)
class TrainingJob:
    job_id: str
    dataset: DatasetSnapshot
    target: DatasetFeature
    seed: int = 0
    schema_version: int = 1

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        _check_identifier(self.job_id)
        if not isinstance(self.dataset, DatasetSnapshot):
            raise ValueError("training requires a validated dataset")
        target = DatasetFeature(self.target)
        if (self.dataset.purpose is not DatasetPurpose.FORECAST_TRAINING
                or target not in self.dataset.features or len(self.dataset.features) < 2):
            raise ValueError("training requires a classified target and independent input features")
        if type(self.seed) is not int or not 0 <= self.seed < 2**64:
            raise ValueError("invalid training seed")
        object.__setattr__(self, "target", target)


def _check_identifier(value: str) -> None:
    if not isinstance(value, str) or _IDENTIFIER.fullmatch(value) is None:
        raise ValueError("compute job ID must be a bounded opaque identifier")


@dataclass(frozen=True, slots=True)
class ComputeJob:
    job_id: str
    workload: Workload
    dataset: DatasetSnapshot
    model: PortableArtifact | None = None
    schema_version: int = 1

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        _check_identifier(self.job_id)
        if not isinstance(self.dataset, DatasetSnapshot) or (
            self.model is not None and not isinstance(self.model, PortableArtifact)
        ):
            raise ValueError("a compute job requires a validated dataset and artifact")
        object.__setattr__(self, "workload", Workload(self.workload))


@dataclass(frozen=True, slots=True)
class ComputeResult:
    job_id: str
    outputs: tuple[float, ...]
    schema_version: int = 1

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        _check_identifier(self.job_id)
        values = tuple(_finite(value) for value in islice(self.outputs, _MAX_ROWS + 1))
        if not 1 <= len(values) <= _MAX_ROWS:
            raise ValueError("invalid number of compute outputs")
        object.__setattr__(self, "outputs", values)


class ComputeBackend(Protocol):
    """Tier B implementation, with a CPU implementation for eligible workloads."""

    name: str

    def supports(self, workload: Workload) -> bool: ...

    def run(self, job: ComputeJob) -> ComputeResult: ...
