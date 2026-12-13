# EffiHavex AI

EffiHavex AI (EHX) is a local building management and energy optimization
platform for Home Assistant. The integration domain is `effihavex_ai`.
Development uses English. Validate equipment behavior in simulation before
physical actuation. The primary validation
target and minimum Balanced reference is a shared Intel N100 with four
cores and 12 GB of RAM. Scale to observed host capacity with headroom.

## Start each development session

1. Read this file and [compact context](docs/CONTEXT.md).
2. Check [owner issues](docs/ISSUES_FROM_OWNER.md) and [the task queue](docs/NEXT_TASKS.md). Inspect the worktree and only the code or detailed requirements relevant to the task. Reconcile new specification hashes through the [manifest](docs/spec/MANIFEST.md).
3. Keep the existing roadmap and compatible functionality. Run targeted tests and Fast Gate, build changed artifacts, and update structured status and the exact continuation.

## Requirement hierarchy

Physical safety and cybersecurity take precedence. Apply the latest explicitly
approved requirement where specifications conflict, and preserve earlier
compatible requirements. Use the approved [master brief](docs/spec/MASTER_DEVELOPMENT_PROMPT.md)
and its [v1.4 hardware and deployment amendment](docs/spec/AMENDMENT_1_4.md).
[Specification Update 003](docs/spec/SPECIFICATION_UPDATE_003.md) defines the
latest product, packaging and user experience changes, including the Warm
Sand & Indigo palette.
[Accelerated Development v1.5](docs/spec/ACCELERATED_DEVELOPMENT_1_5.md)
sets the resume, checkpoint and testing workflow. Physical operation
remains unavailable in development builds.
Record absent historical sources in [MISSING.md](docs/spec/MISSING.md).
Keep unresolved contradictions isolated. Research informs design. It does
not approve scope. Record material scope, safety, privacy, security, cost,
licensing, deployment and actuation decisions in [owner decisions](docs/OWNER_DECISIONS_NEEDED.md).

## Architecture and safety

- Tier A owns configuration, telemetry, audit, safety and execution. Keep its event loop free of blocking I/O or heavy computation. Core operation tolerates an absent worker.
- The shared domain library uses Python standard library APIs and has no Home Assistant dependencies. Tier B is a separate process that computes proposals. It has no Home Assistant API access or device credentials.
- Keep accelerators in Tier B. Use CPU by default and qualify optional accelerators by workload, backend, device and driver. Report benchmark evidence by hardware class. Use isolated, explicitly authorized LAN workers with mutual TLS and minimized data.
- The live Advisory mode reads explicitly selected Home Assistant sensors and publishes local recommendations. It has no physical command path. Simulation uses the virtual gateway, which checks mode, scope, revision, validity, availability, replay and write budget. Production actuation, deployment and cloud links require owner authorization and the relevant qualification.
- Use canonical kW, kWh and °C, nonnegative directed flows, UTC half-open intervals and Decimal for financial settlement.
- Bound queues, storage and tasks according to measured capacities. Document enforced limits separately from resource targets. Never bypass safety during fallback or overload.

## Engineering and verification

- Keep contracts typed, versioned and explicit about units, causality and data provenance. Validate boundaries, use bounded lifecycle management, and test changes with synthetic cases and independent reference calculations.
- Prefer standard library dependencies in Tier A. Review version compatibility, wheels, license, security and resource impact before introducing a runtime dependency. Keep developer and worker dependencies separate.
- Run `python -B tools/fast_gate.py` before an owner-facing build and run targeted tests for changes. Use the pinned Home Assistant harness on Linux for config flow, runtime or entity changes. Run full suites for WP9 or a major change. Record pass, fail and skip counts and debt.
- Preserve Git history and branches. Keep secrets and personal telemetry outside artifacts. Remote publication and production deployment require explicit authorization.
- A stage needs working code, tests, safety and resource review, traceability and documentation. Record hardware, durability and production qualification independently of implementation.

Codex documents a default combined discovery limit of 32 KiB. Keep this file
under the brief's preferred 12 KiB. [Codex project instructions](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
