# Hardware classes and compute profiles

The Intel N100 with four cores and 12 GB of RAM is the primary
validation target and the minimum recommended Balanced reference. The
detected process budget governs selections on other systems.

| Class | Typical hardware | Qualification at this release |
|---|---|---|
| HC0 | Constrained systems, including ARM64 boards up to 4 GB | Synthetic profile and fallback tests. Physical ARM64 runs pending. |
| HC1 | N100-class CPU host | Synthetic profile and host-limit tests. Reference N100 runs pending. |
| HC2 | Workstation or server with at least eight threads and about 16 GB | Windows CPU development measurements on an HC2-class CPU host. |
| HC3 | A host with accelerator inventory, including Intel iGPU, discrete GPU, or an explicitly identified worker | Windows Intel iGPU portability probe. CUDA, shared-GPU contention and deployment qualification pending. |

HC3 can accompany a CPU class. Inventory identifies available devices.
Using a backend also requires compatible drivers, an approved model and
measured benefit for the particular workload and device.

## Profiles

| Profile | Suggested use | Tier B required |
|---|---|---|
| Ultra Low | Tight CPU or RAM. Tier A virtual surplus heuristic and local telemetry. | No |
| Low | Constrained host with more headroom. Tier A virtual surplus heuristic and local telemetry. | No |
| Balanced | N100-class reference and a 48-hour horizon at 15-minute steps. | Yes, for optimization |
| Performance | More resources for CPU analysis. | Yes |
| Extended | HC2/HC3 with targets derived from effective CPU, memory and storage. | Yes |
| Custom | Explicit Python resource budget validated against a capability report. | Yes, for worker jobs |
| Adaptive | Python resource policy for changing targets under pressure. | Yes, for worker jobs |

Setup recommends a profile and allows the user to select another.
Diagnostics report the configured, recommended and effective profiles.
Typed custom budgets include RAM, CPU threads, horizon, resolution,
scenario count, worker count, model memory and simulation parallelism.
The host report accounts for CPU affinity and Linux cgroups where
available. Targets reserve headroom for shared services and are
provisional until verified under a real workload.

The development worker starts with one concurrent job. The
`--worker-count` option allows more within effective capacity. Benchmarks
measure independent solves with the CPU thread limit held constant.

## GPU limits and fallback

All presets leave GPUs disabled. The optional policy can check configured
VRAM, utilization, power, temperature, concurrent job count and schedule
windows. Observed contention, missing required telemetry, timeouts,
driver errors, OOM or disagreement with the reference select CPU
fallback or a structured error. The registry tracks repeated qualifying
benchmarks and enforces a cooldown. Priorities are part of the budget
contract and the dedicated priority-aware GPU queue remains open.

| Boundary | Enforcement |
|---|---|
| Device exposure | An isolated container exposes the specific devices provisioned for it. The HA OS CPU app has no device grants. |
| Concurrent and deadline-limited jobs | The registry enforces active reservations. An inference child is terminated on timeout. |
| VRAM | The scheduler enforces the sum of estimated reservations. A configured CUDA limit applies to the CUDA EP allocator arena. Device-wide memory remains best effort. |
| Power, temperature and compute share | Admission uses observable estimates and denies accelerator use when required readings are absent. An admitted job may continue past a schedule boundary until its deadline. Shared-device compute share remains best effort. |

Portable artifacts contain JSON coefficients or approved ONNX bytes.
Ordered feature labels bind approved ONNX inputs to the model. The CPU
reference evaluates results within configured tolerances. The internal
forecast, meter, tariff, safety, execution and standard MPC paths remain
CPU paths. See [the benchmark evidence](TEST_REPORT.md).
