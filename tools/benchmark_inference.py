"""Probe a portable inference provider against the built-in CPU reference."""

import argparse
import json
from math import ceil, isclose
from statistics import median
from time import perf_counter

from custom_components.effihavex_ai.ehx_core.compute import (
    ArtifactFormat, BackendError, BackendErrorCode, ComputeJob, DatasetFeature, DatasetPurpose,
    DatasetSnapshot, PortableArtifact, Workload,
)
from custom_components.effihavex_ai.ehx_core.compute_capability import detect_compute_capabilities
from ehx_worker.portable_inference import CPUBackend, IsolatedInferenceBackend
from tools.benchmark_hardware import nvidia_inventory


_FEATURE = DatasetFeature.OUTDOOR_TEMPERATURE_C


def build_reference_onnx() -> PortableArtifact:
    from onnx import TensorProto, helper

    x = helper.make_tensor_value_info("x", TensorProto.FLOAT, [None, 1])
    y = helper.make_tensor_value_info("y", TensorProto.FLOAT, [None, 1])
    parameters = [helper.make_tensor("weight", TensorProto.FLOAT, [1], [2]),
                  helper.make_tensor("bias", TensorProto.FLOAT, [1], [0.5])]
    nodes = [helper.make_node("Mul", ["x", "weight"], ["z"]),
             helper.make_node("Add", ["z", "bias"], ["y"])]
    network = helper.make_model(
        helper.make_graph(nodes, "local-test", [x], [y], initializer=parameters),
        opset_imports=[helper.make_opsetid("", 17)], ir_version=8,
    )
    return PortableArtifact.build(ArtifactFormat.ONNX, network.SerializeToString())


def _measure(backend, job, expected, repeats) -> dict:
    durations = []
    for _ in range(repeats):
        begin = perf_counter()
        try:
            result = backend.run(job)
        except BackendError as error:
            return {"status": error.code, "attempt_wall_seconds": perf_counter() - begin}
        durations.append(perf_counter() - begin)
        if not all(isclose(left, right, rel_tol=1e-6, abs_tol=1e-6)
                   for left, right in zip(expected.outputs, result.outputs, strict=True)):
            return {"status": BackendErrorCode.TOLERANCE, "attempt_wall_seconds": durations[-1]}
    durations.sort()
    return {
        "status": "matches_cpu", "wall_p50_seconds": median(durations),
        "wall_p95_seconds": durations[ceil(0.95 * len(durations)) - 1],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("cpu", "intel", "cuda"), default="cpu")
    parser.add_argument("--rows", type=int, default=2048)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--vram-mb", type=int)
    args = parser.parse_args()
    if not 1 <= args.rows <= 4096 or not 1 <= args.repeats <= 20:
        parser.error("benchmark rows or repetitions are outside their bounds")
    dataset = DatasetSnapshot.from_rows(
        purpose=DatasetPurpose.PORTABLE_INFERENCE, features=(_FEATURE,),
        rows=(((index % 1_000) / 32,) for index in range(args.rows)), source_id="reference-fixture",
        pseudonym_key=b"synthetic-fixture-pseudonymization-key",
    )
    json_reference = PortableArtifact.build(
        ArtifactFormat.JSON, b'{"version":1,"feature":"outdoor_temperature_c","weight":2,"bias":0.5}',
    )
    reference = CPUBackend().run(ComputeJob("cpu-reference", Workload.PORTABLE_INFERENCE, dataset, json_reference))
    artifact = build_reference_onnx()
    backend = IsolatedInferenceBackend(
        args.backend, approved_models={artifact.sha256: (_FEATURE,)},
        vram_bytes=args.vram_mb * 1024**2 if args.vram_mb is not None else None,
    )
    job = ComputeJob("portable-fixture", Workload.PORTABLE_INFERENCE, dataset, artifact)
    result = _measure(backend, job, reference, args.repeats)
    capabilities = detect_compute_capabilities(
        accelerator_probe=nvidia_inventory if args.backend == "cuda" else None,
    )
    print(json.dumps({
        "hardware_class": capabilities.hardware_class, "backend": args.backend,
        "adapter_inventory": capabilities.as_dict()["accelerators"],
        "rows": args.rows, "repeats": args.repeats, "absolute_tolerance": 1e-6,
        "relative_tolerance": 1e-6, "idle_watts": None, "active_watts": None,
        "cpu_reference_available": len(reference.outputs) == args.rows, "result": result,
    }, indent=2))


if __name__ == "__main__":
    main()
