## 6.4 HARDWARE CLASSES AND SCALING (v1.4)

- The Intel N100 class (4 cores, 12 GB RAM) is the primary validation target and the minimum recommended reference for Balanced operation. It is NOT an upper bound. No algorithm, contract, profile or constant may assume N100 limits.
- Detect host capabilities at startup (architecture, cores and threads, RAM, storage, accelerators) into a versioned ComputeCapabilityReport. Suggest a resource profile from it; the user can override. Never allocate all host resources automatically.
- Informative hardware classes for benchmarks and profile defaults: HC0 constrained (ARM64 SBC, up to 4 GB); HC1 reference (N100-class); HC2 workstation/server CPU (8+ threads, 16+ GB); HC3 accelerated (HC1 with integrated GPU, HC2 with discrete GPU, or a remote GPU worker).
- Horizons, resolutions, scenario counts, worker counts, model sizes and simulation parallelism are configurable up to detected capacity. Values such as 8192 MB or 4 threads are defaults, not caps.
- Primary scaling mechanism: job-level parallelism (independent solves, scenarios, backtests, what-if sweeps). Do not assume a single MILP solve scales linearly with cores; measure.
- Report S1-S3 benchmarks per hardware class. Results from one class never qualify another.
- Test profile selection and fallbacks with synthetic ComputeCapabilityReports for every class.

## 7.6 TIER B DEPLOYMENT TOPOLOGIES (v1.4)

All topologies use the same versioned API; invariants I1-I8 are unchanged and all outputs remain untrusted proposals.
a) Local app/add-on (HAOS): CPU; integrated GPU through device passthrough where supported. Least privilege: no Home Assistant API access, no Supervisor API access, no privileged mode, no host networking, only the device nodes needed. Verify this in CI by inspecting the add-on manifest.
b) Standalone container on the same host: CPU, integrated GPU, or NVIDIA through a container toolkit where verified.
c) Remote compute worker on another LAN host (for example a GPU workstation or server): Tier A always initiates the connection (outbound only); mutual authentication and TLS; explicit user enablement; DatasetSnapshots minimized and pseudonymized (no credentials, coordinates, entity names or occupancy data by default). It is not a Cloud Bridge component but follows the same privacy rules.
Do not assume Home Assistant OS supports a given GPU driver (for example NVIDIA); verify and record in docs/ENVIRONMENT.md.

## 12.2 ADDITIONAL CONTRACTS (v1.4)
ComputeCapabilityReport, ComputeBackend (interface), DatasetSnapshot, TrainingJob.

## 14.2 ADDENDUM (v1.4)
Add a column "Tier B required" to the profile table. Ultra Low and Low use rule-based or heuristic control in Tier A unless an embedded mode is approved by ADR. Add an "Extended" profile for HC2/HC3 with limits derived from the capability report.

## 14.4 ADDENDUM (v1.4)
GPU limits. Enforced: device exposure to the container, framework memory fractions where supported, job termination. Best effort: GPU compute share on consumer GPUs. Do not claim otherwise.

## 14.6 COMPUTE ACCELERATION (v1.4)

- GPU use is optional, never required, and never part of the safety path or the minimal control loop. Tier A never uses accelerators. Every accelerated job has a CPU implementation or reports the capability as unavailable.
- Define a ComputeBackend interface in ehx_core (interfaces only). Implementations live in Tier B: cpu (default), intel (OpenVINO or an ONNX Runtime provider), cuda, others only if verified. Backend choice per job type is based on measured benefit stored in benchmark results, with hysteresis; default to CPU when benefit is not proven.
- Candidate workloads (benchmark-gated): neural forecasting and NILM training and inference; gradient boosting on large datasets; vectorized Monte Carlo, backtesting and what-if sweeps; RL training in simulation; batched LP with first-order methods (experimental, with accuracy checks).
- Not accelerator workloads by default: default MPC LP/MILP, Safety Manager, Execution Gateway, data quality, tariff settlement.
- Models trained on accelerators must export to data-only portable formats (ONNX, JSON) and be validated for CPU inference on the reference class. No qualified production model may require an accelerator.
- Resource budget additions: GPU enable flag, VRAM budget, GPU utilization target, maximum concurrent GPU jobs, GPU priority, power and thermal caps, optional schedule windows (for example PV surplus or low prices).
- Failure handling: absent device, driver failure, out-of-memory or timeout falls back to CPU or returns a structured error. It never affects Tier A. No crash loops.
- Shared accelerators (for example Frigate on the integrated GPU) are contended: yield, rate-limit, never degrade detection. Test it.
- Record energy or power draw (where measurable) and idle overhead per backend in benchmarks. Compute energy must be weighed against achieved benefit.
- GPU results are compared with a CPU reference within documented tolerances. Control decisions are always validated by CPU-based independent validators.
- Packaging: separate worker images or extras per backend (cpu-slim, openvino, cuda); no accelerator libraries in Tier A; lazy imports; documented driver prerequisites. HiGHS GPU PDLP only if a verified build, a tolerance policy and CPU validation exist.

## 20.2 ADDENDUM (v1.4)
Proprietary accelerator runtimes (CUDA, cuDNN and similar) have their own licenses: owner review before distribution; never commit them to the repository.

## 26 ADDITIONAL SCENARIOS (v1.4)
No accelerator present; driver missing; GPU out-of-memory; GPU result differs from CPU beyond tolerance; accelerator removed or throttled at runtime; contention with a Frigate-like GPU load; remote worker unreachable or untrusted; DatasetSnapshot leaking private fields.

## 27 ADDENDUM (v1.4)
PAC-13 Scaling and acceleration: (a) the system runs correctly with no accelerator; (b) each backend has a CPU-fallback test and a GPU-versus-CPU tolerance test; (c) profile selection is tested for synthetic HC0-HC3 reports; (d) import-boundary check shows no accelerator libraries in Tier A; (e) benchmark results record hardware class, accelerator, driver version and power where measurable. PAC-6: accelerator results use tolerance comparison, not bitwise equality. PAC-7: report per hardware class.

## 28 REPLACEMENT (v1.4)
Intel N100 with 12 GB RAM is the primary validation hardware. Other classes are validated when available and marked pending otherwise. Never claim qualification of one class from results on another.