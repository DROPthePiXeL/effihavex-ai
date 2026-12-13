# Implementation roadmap

| Stage | Current gate | Next exit evidence |
|---|---|---|
| E00 | Workspace and available requirements reconciled | Import and reconcile historical sources when supplied. |
| E01 | Functional development foundation with an administrator sidebar, typed preview and local distribution artifacts | Complete Home Assistant OS installation, persistent worker pairing and reference platform qualification. |
| E02 | Measurement pipeline, monitor capture, signed and split grid configuration, live readiness and Recorder coverage | Extend registry discovery, qualify historical sampling and continuity, and guide setup across more equipment. |
| E03 | Decimal settlement and versioned HA profiles with manual or entity prices and effective local calendar windows | Compile versioned future price windows from trustworthy inputs, retain provider vintages and verify supplier contracts. |
| E04 | Baseline models, vintage checks and private worker scheduling implemented | Add production-ready equipment profiles, native configuration and real historical accuracy evidence. |
| E05 | Electrical twin, 1R1C identification and synthetic S2 trajectory implemented | Extend and score equipment models, implement S3 and qualify wider fault scenarios. |
| E06 | S1 LP bounds and S1/S2 validated MILP schedules implemented | Improve S2 relative-gap performance, test runtime fallback and extend equipment constraints. |
| E07 | Offline S1 receding-horizon backtesting and baseline comparison implemented | Add S2/S3 closed-loop models, an S3 benchmark and operational evidence. |
| E08 | Initial advisory explanations and audit using actual HA sensor readings | Integrate constrained plans and suitability evidence with explanations and benchmark metrics. |
| E09 | Read-only recommendations available before Shadow Mode qualification | Compare proposals against captured behavior in qualified Shadow Mode and verify failure recovery. |
| E10 | Owner-approved pilot only | Device-specific qualification, independent fallback, and physical safety approval. |
| E11 | Pending | Battery health, COP, comfort, DHW and thermal scheduling. |
| E12 | Pending | Model lifecycle, drift, qualification and rollback. |
| E13 | Pending | Investment simulations, sizing and financial sensitivity. |
| E14 | Pending | Confidence-aware device signature estimation. |
| E15 | Pending | Evaluate advanced algorithms and optional owner-approved cloud assistance. |
| v1.4 compute | Capacity-aware profiles, CPU-first scaling and private LAN worker implemented | Qualify N100 and additional classes, execute approved CUDA and shared-device benchmarks, and add physical accelerator use only after evidence. |

B1 contains a versioned registry and typed graph compiler. B2 templates and
import/export and B3 graphical editing remain open. U0 and U1 currently use
native forms, controls and diagnostic entities plus the EffiHavex
sidebar. [Update 003 traceability](REQUIREMENTS_TRACEABILITY.md) records
parallel product, deployment and frontend work through E15. The first
continuation is E03 published price vintages, with broader E02
discovery and E01 private pairing proceeding independently.
The existing E06/E07 solver and replay work can advance in parallel.

## Reference benchmark workloads

| Case | Topology and scope |
|---|---|
| S1 | Grid, PV and battery across 48 hours of 15-minute intervals (192 intervals). |
| S2 | S1 plus heat pump and DHW tank, with minimum runtime and downtime. |
| S3 | S2 plus EV, two thermal zones and peak-demand tariff. |

Use fixed seeded inputs and declared initial states. Record solver version,
profile, hardware and thread limit, with warm-up separated from repeated
measurements. Measure p50 and p95 solve latency, wall time, process CPU,
peak RSS and queue behavior. Qualify against Home Assistant and
Frigate-like load on the reference N100. Test real 168-hour endurance
independently from accelerated simulation.
