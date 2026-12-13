"""CPU model reference and opt-in, deadline-bound ONNX inference."""

import base64
from collections.abc import Mapping
from contextlib import redirect_stdout
import json
from math import fsum, isfinite
import os
from pathlib import Path
import subprocess
import sys

from custom_components.effihavex_ai.ehx_core.compute import (
    ArtifactFormat, BackendError, BackendErrorCode, ComputeJob, ComputeResult, DatasetFeature,
    DatasetPurpose, PortableArtifact, TrainingJob, Workload,
)


_PROVIDERS = {
    "cpu": "CPUExecutionProvider",
    "cuda": "CUDAExecutionProvider",
}
_BOOTSTRAP = (
    "import sys; sys.path.insert(0, sys.argv[1]); "
    "from ehx_worker.portable_inference import _onnx_child; _onnx_child()"
)
_REQUEST_LIMIT = 7 * 1024 * 1024
_RESPONSE_LIMIT = 256 * 1024


def train_linear(job: TrainingJob) -> PortableArtifact:
    """Fit one independent feature on CPU and export portable coefficients."""
    data = job.dataset
    if len(data.features) != 2 or len(data.rows) < 2:
        raise ValueError("linear fitting needs exactly one predictor and at least two observations")
    target = data.features.index(job.target)
    column = 1 - target
    xs = tuple(row[column] for row in data.rows)
    ys = tuple(row[target] for row in data.rows)
    x_mean, y_mean = fsum(xs) / len(xs), fsum(ys) / len(ys)
    centered = tuple(value - x_mean for value in xs)
    variance = fsum(value * value for value in centered)
    if not isfinite(variance) or variance <= 0:
        raise ValueError("linear fitting requires variable finite predictor values")
    weight = fsum(dx * (value - y_mean) for dx, value in zip(centered, ys, strict=True)) / variance
    bias = y_mean - weight * x_mean
    content = json.dumps({
        "version": 1, "feature": data.features[column], "weight": weight, "bias": bias,
    }, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return PortableArtifact.build(ArtifactFormat.JSON, content)


def _linear_output(job: ComputeJob) -> ComputeResult:
    assert job.model is not None
    try:
        model = json.loads(job.model.content)
        if type(model) is not dict or set(model) != {"version", "feature", "weight", "bias"}:
            raise ValueError("unknown linear model fields")
        if type(model["version"]) is not int or model["version"] != 1:
            raise ValueError("unsupported linear model version")
        if job.dataset.features != (DatasetFeature(model["feature"]),):
            raise ValueError("model features do not match the dataset")
        weight, bias = model["weight"], model["bias"]
        if any(type(value) not in (int, float) or not isfinite(value) for value in (weight, bias)):
            raise ValueError("nonfinite model coefficients")
        return ComputeResult(job.job_id, tuple(weight * row[0] + bias for row in job.dataset.rows))
    except (ArithmeticError, UnicodeError, ValueError) as error:
        raise BackendError(BackendErrorCode.UNAVAILABLE, "invalid portable linear model") from error


class CPUBackend:
    """Dependency-free default for JSON models, with optional ONNX CPU inference."""

    name = "cpu"

    def __init__(self, *, approved_onnx_models: Mapping[str, tuple[DatasetFeature, ...]] | None = None) -> None:
        self._onnx = IsolatedInferenceBackend("cpu", approved_models=approved_onnx_models or {})

    def supports(self, workload: Workload) -> bool:
        return workload is Workload.PORTABLE_INFERENCE

    def run(self, job: ComputeJob) -> ComputeResult:
        _check_job(job)
        assert job.model is not None
        if job.model.format is ArtifactFormat.JSON:
            return _linear_output(job)
        return self._onnx.run(job)


def _check_job(job: ComputeJob) -> None:
    if (job.workload is not Workload.PORTABLE_INFERENCE
            or job.dataset.purpose is not DatasetPurpose.PORTABLE_INFERENCE or job.model is None):
        raise BackendError(BackendErrorCode.UNAVAILABLE, "portable inference requires a model and inference data")


class IsolatedInferenceBackend:
    """Run a locally approved single-input scalar ONNX model in a child process."""

    def __init__(
        self, name: str, *, approved_models: Mapping[str, tuple[DatasetFeature, ...]],
        timeout_seconds: float = 10.0, device_index: int = 0, vram_bytes: int | None = None,
    ) -> None:
        if name not in (*_PROVIDERS, "intel"):
            raise ValueError("unknown ONNX execution provider")
        if type(timeout_seconds) not in (float, int) or not 0 < timeout_seconds <= 600:
            raise ValueError("inference timeout must be between zero and 600 seconds")
        if type(device_index) is not int or device_index < 0:
            raise ValueError("device index must be non-negative")
        if vram_bytes is not None and (type(vram_bytes) is not int or vram_bytes <= 0):
            raise ValueError("GPU memory arena limit must be positive")
        self.name = name
        self._approved = {digest: tuple(DatasetFeature(feature) for feature in features)
                          for digest, features in approved_models.items()}
        self._timeout_seconds = timeout_seconds
        self._device_index = device_index
        self._vram_bytes = vram_bytes

    def supports(self, workload: Workload) -> bool:
        return workload is Workload.PORTABLE_INFERENCE

    def run(self, job: ComputeJob) -> ComputeResult:
        _check_job(job)
        assert job.model is not None
        if (job.model.format is not ArtifactFormat.ONNX
                or self._approved.get(job.model.sha256) != job.dataset.features):
            raise BackendError(
                BackendErrorCode.UNAVAILABLE, "ONNX inference requires a locally approved artifact and feature order",
            )
        request = json.dumps({
            "backend": self.name, "device_index": self._device_index, "vram_bytes": self._vram_bytes,
            "model": base64.b64encode(job.model.content).decode("ascii"),
            "rows": job.dataset.rows,
        }, separators=(",", ":"), allow_nan=False).encode("utf-8")
        if len(request) > _REQUEST_LIMIT:
            raise BackendError(BackendErrorCode.UNAVAILABLE, "portable inference exceeded child input limit")
        environment = {
            key: value for key, value in os.environ.items()
            if key.upper() in {"SYSTEMROOT", "WINDIR", "TMP", "TEMP", "TMPDIR", "PATH", "LD_LIBRARY_PATH"}
        }
        environment.update(
            ORT_DISABLE_TELEMETRY="1", OPENVINO_TELEMETRY_OPTOUT="1",
            OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1",
        )
        try:
            child = subprocess.run(
                [sys.executable, "-I", "-B", "-c", _BOOTSTRAP, str(Path(__file__).resolve().parents[1])],
                input=request, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                timeout=self._timeout_seconds, env=environment,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except subprocess.TimeoutExpired as error:
            raise BackendError(BackendErrorCode.TIMEOUT, "inference process reached its deadline") from error
        except OSError as error:
            raise BackendError(BackendErrorCode.DRIVER, "inference process could not start") from error
        if child.returncode != 0 or len(child.stdout) > _RESPONSE_LIMIT:
            raise BackendError(BackendErrorCode.DRIVER, "execution provider exited without a bounded result")
        try:
            reply = json.loads(child.stdout)
            if "error" in reply:
                raise BackendError(BackendErrorCode(reply["error"]))
            result = ComputeResult(job.job_id, tuple(reply["outputs"]))
            if len(result.outputs) != len(job.dataset.rows):
                raise ValueError("inference output count differs from the request")
        except (KeyError, TypeError, ValueError, UnicodeError) as error:
            raise BackendError(BackendErrorCode.TOLERANCE, "invalid portable inference output") from error
        return result


def _run_onnx(request: dict) -> list:
    import numpy as np

    with np.errstate(over="ignore"):
        rows = np.asarray(request["rows"], dtype=np.float32)
    if not np.isfinite(rows).all():
        raise BackendError(BackendErrorCode.TOLERANCE, "input values exceed the finite float32 range")
    model = base64.b64decode(request["model"], validate=True)
    result = _run_openvino(request, model, rows) if request["backend"] == "intel" else _run_ort(request, model, rows)
    if result.shape not in {(len(rows),), (len(rows), 1)} or not np.isfinite(result).all():
        raise BackendError(BackendErrorCode.TOLERANCE)
    return result.reshape(-1).tolist()


def _run_openvino(request: dict, model: bytes, rows):
    import openvino as ov

    core = ov.Core()
    devices = tuple(
        device for device in core.available_devices
        if (device == "GPU" or device.startswith("GPU."))
        and "intel" in core.get_property(device, "FULL_DEVICE_NAME").casefold()
    )
    index = request["device_index"]
    if not 0 <= index < len(devices):
        raise BackendError(BackendErrorCode.UNAVAILABLE)
    network = core.read_model(model=model, weights=b"")
    if len(network.inputs) != 1 or len(network.outputs) != 1 or network.input(0).element_type != ov.Type.f32:
        raise BackendError(BackendErrorCode.UNAVAILABLE, "the inference adapter requires one float tensor")
    compiled = core.compile_model(
        network, devices[index], {"PERFORMANCE_HINT": "LATENCY", "NUM_STREAMS": "1", "INFERENCE_PRECISION_HINT": "f32"},
    )
    return compiled([rows])[compiled.output(0)]


def _run_ort(request: dict, model: bytes, rows):
    import onnxruntime as ort

    ort.disable_telemetry_events()
    name = request["backend"]
    provider = _PROVIDERS[name]
    if provider not in ort.get_available_providers():
        raise BackendError(BackendErrorCode.UNAVAILABLE)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    provider_options = {}
    if name != "cpu":
        options.add_session_config_entry("session.disable_cpu_ep_fallback", "1")
    if name == "cuda":
        provider_options = {"device_id": str(request["device_index"]), "arena_extend_strategy": "kSameAsRequested"}
        if request["vram_bytes"] is not None:
            provider_options["gpu_mem_limit"] = str(request["vram_bytes"])
    session = ort.InferenceSession(
        model, sess_options=options,
        providers=[(provider, provider_options)], enable_fallback=False,
    )
    session.disable_fallback()
    if session.get_providers()[0] != provider:
        raise BackendError(BackendErrorCode.DRIVER)
    inputs, outputs = session.get_inputs(), session.get_outputs()
    if len(inputs) != 1 or len(outputs) != 1 or inputs[0].type != "tensor(float)":
        raise BackendError(BackendErrorCode.UNAVAILABLE, "the inference adapter requires one float tensor")
    (result,) = session.run([outputs[0].name], {inputs[0].name: rows})
    return result


def _onnx_child() -> None:
    raw = sys.stdin.buffer.read(_REQUEST_LIMIT + 1)
    if len(raw) > _REQUEST_LIMIT:
        raise ValueError("oversized inference request")
    try:
        with redirect_stdout(sys.stderr):
            reply = {"outputs": _run_onnx(json.loads(raw))}
    except BackendError as error:
        reply = {"error": error.code.value}
    except ImportError:
        reply = {"error": BackendErrorCode.UNAVAILABLE.value}
    except MemoryError:
        reply = {"error": BackendErrorCode.OUT_OF_MEMORY.value}
    except Exception as error:
        detail = str(error).casefold()
        code = (BackendErrorCode.OUT_OF_MEMORY if "out of memory" in detail or "bad_alloc" in detail
                else BackendErrorCode.DRIVER)
        reply = {"error": code.value}
    sys.stdout.write(json.dumps(reply, separators=(",", ":"), allow_nan=False))
