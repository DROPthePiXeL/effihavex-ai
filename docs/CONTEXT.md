# EffiHavex AI resume context

Product and integration **0.8.2**. Engine **0.4.4**, compute API **1**, wire
schema **1**, build **dev-0.8.2**. The Home Assistant 2026.12.2 harness is
the compatibility baseline. This is a local, non-actuating development
build. The native integration owns authorization and configuration. The
optional worker has no credentials for actuation.

The approved specification is [EHX-ACCEL-002 v1.5](spec/ACCELERATED_DEVELOPMENT_1_5.md)
with the earlier sources in the [manifest](spec/MANIFEST.md). The current
increment delivers WP2 advisory sensor discovery in the existing Settings
workflow and WP1 panel refresh hardening. The package is
`dist/effihavex-ai-0.8.2-ha-integration.zip`.
The codebase already has live read-only recommendations, signed
or split grid mapping, opt-in Recorder coverage, editable tariff profiles,
calendar rules, a virtual simulator, isolated S1/S2 optimization and
baseline forecasts. [Module status](MODULE_STATUS.json) records implemented
scope independently of validation and identifies incomplete views.

Check [owner issues](ISSUES_FROM_OWNER.md) and the [next tasks](NEXT_TASKS.md).
Production control, cloud communication and publishing stay disabled.
Actual provider tariff vintages, reference N100 performance, target HA OS
qualification and device authorization remain open. Real entity price
observations lack a future delivery interval unless explicitly provided.

Build with `python -B tools/package_dev.py` and run
`python -B tools/fast_gate.py`. Use the pinned Linux HA harness for
targeted integration checks and the source and artifact reports named
in [TEST_REPORT.md](TEST_REPORT.md). Development archives and the final
manifest are in `dist/`, with evidence under `dist/manifests/0.8.2/`.
[Installation and defect reporting](user_manual/DEV_LOOP_PL.md)
describes the owner loop. Continue with the first eligible item in
[NEXT_TASKS.md](NEXT_TASKS.md).
