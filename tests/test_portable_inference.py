from dataclasses import replace
import json

import pytest

from custom_components.effihavex_ai.ehx_core.compute import (
    ArtifactFormat, BackendError, BackendErrorCode, ComputeJob, DatasetFeature, DatasetPurpose,
    DatasetSnapshot, PortableArtifact, TrainingJob, Workload,
)
from ehx_worker.portable_inference import CPUBackend, IsolatedInferenceBackend, train_linear
from tools.benchmark_inference import build_reference_onnx
from tools.check_app_manifest import verify_manifest


KEY = b"development-fixture-pseudonym-key"
TEMPERATURE = DatasetFeature.OUTDOOR_TEMPERATURE_C
LOAD = DatasetFeature.LOAD_POWER_KW


def _dataset(rows, features=(TEMPERATURE,), purpose=DatasetPurpose.PORTABLE_INFERENCE):
    return DatasetSnapshot.from_rows(
        purpose=purpose, features=features, rows=rows,
        source_id="sensor.private_name_52.23_21.01", pseudonym_key=KEY,
    )


def test_snapshot_minimizes_identifiers_and_rejects_unclassified_metadata():
    dataset = _dataset(((1, ), (2, )))
    raw = dataset.to_wire()
    assert "private_name" not in json.dumps(raw)
    assert set(raw) == {"schema_version", "snapshot_id", "purpose", "features", "rows"}
    assert dataset.snapshot_id != _dataset(((1, ), (3, ))).snapshot_id
    assert DatasetSnapshot.from_wire(raw) == dataset
    for key in ("credentials", "entity_id", "location", "occupancy"):
        with pytest.raises(ValueError, match="disallowed"):
            DatasetSnapshot.from_wire({**raw, key: "secret"})
    with pytest.raises(ValueError):
        DatasetSnapshot.from_wire({**raw, "features": ["occupancy"]})
    for value in (float("inf"), True, "52.23", None):
        with pytest.raises(ValueError):
            DatasetSnapshot.from_wire({**raw, "rows": [[value]]})


def test_cpu_trains_and_loads_a_deterministic_data_only_model():
    training = TrainingJob(
        "train", _dataset(((0, 0.5), (1, 2.5), (2, 4.5)), (TEMPERATURE, LOAD),
                          DatasetPurpose.FORECAST_TRAINING), LOAD,
    )
    artifact = train_linear(training)
    assert artifact == train_linear(training)
    assert artifact.format is ArtifactFormat.JSON
    with pytest.raises(ValueError, match="checksum"):
        replace(artifact, content=b"arbitrary")
    job = ComputeJob("inference", Workload.PORTABLE_INFERENCE, _dataset(((3,), (4,))), artifact)
    assert CPUBackend().run(job).outputs == (6.5, 8.5)
    assert CPUBackend().supports(Workload.PORTABLE_INFERENCE)
    assert not CPUBackend().supports(Workload.MONTE_CARLO)
    with pytest.raises(BackendError) as error:
        CPUBackend().run(replace(job, model=None))
    assert error.value.code is BackendErrorCode.UNAVAILABLE


def _sample_onnx():
    pytest.importorskip("onnx")
    return build_reference_onnx()


def test_onnx_cpu_uses_locally_approved_bytes_and_matches_json_reference():
    pytest.importorskip("onnxruntime")
    artifact = _sample_onnx()
    job = ComputeJob("onnx", Workload.PORTABLE_INFERENCE, _dataset(((3,), (4,))), artifact)
    with pytest.raises(BackendError) as error:
        CPUBackend().run(job)
    assert error.value.code is BackendErrorCode.UNAVAILABLE
    cpu = CPUBackend(approved_onnx_models={artifact.sha256: (TEMPERATURE,)})
    assert cpu.run(job).outputs == pytest.approx((6.5, 8.5), abs=1e-6)
    with pytest.raises(BackendError) as error:
        cpu.run(replace(job, dataset=_dataset(((3,),), (LOAD,))))
    assert error.value.code is BackendErrorCode.UNAVAILABLE
    with pytest.raises(BackendError) as error:
        cpu.run(replace(job, dataset=_dataset(((1e40,),))))
    assert error.value.code is BackendErrorCode.TOLERANCE


def test_onnx_accelerator_reports_provider_absent_without_device_execution():
    ort = pytest.importorskip("onnxruntime")
    if "CUDAExecutionProvider" in ort.get_available_providers():
        pytest.skip("CUDA probe is exercised only by explicit opt-in when available")
    artifact = _sample_onnx()
    job = ComputeJob("missing-accelerator", Workload.PORTABLE_INFERENCE, _dataset(((3,),)), artifact)
    with pytest.raises(BackendError) as error:
        IsolatedInferenceBackend("cuda", approved_models={artifact.sha256: (TEMPERATURE,)}).run(job)
    assert error.value.code is BackendErrorCode.UNAVAILABLE


def test_onnx_process_is_killed_when_startup_exceeds_the_deadline():
    pytest.importorskip("onnxruntime")
    artifact = _sample_onnx()
    job = ComputeJob("deadline", Workload.PORTABLE_INFERENCE, _dataset(((3,),)), artifact)
    backend = IsolatedInferenceBackend(
        "cpu", approved_models={artifact.sha256: (TEMPERATURE,)}, timeout_seconds=0.001,
    )
    with pytest.raises(BackendError) as error:
        backend.run(job)
    assert error.value.code is BackendErrorCode.TIMEOUT


def test_haos_manifest_privilege_policy_is_fail_closed():
    restricted = {
        "homeassistant_api": False, "hassio_api": False, "auth_api": False,
        "docker_api": False, "host_network": False,
        "map": [{"type": "app_config", "read_only": True}],
    }
    verify_manifest(restricted)
    for field in (*tuple(restricted)[:-1], "privileged", "full_access", "video", "devices"):
        with pytest.raises(ValueError):
            verify_manifest({**restricted, field: True})
