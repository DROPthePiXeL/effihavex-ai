# EffiHavex AI resume context

Source batch after upload-5 follows the [multi-stage directive](spec/MULTI_STAGE_ACCELERATED_DEVELOPMENT.md).
WP6 adds multi-load constraints, joint worker dispatch and an opt-in
non-actuating Shadow journal. Next implement WP7 laboratory modules and
WP8 resource diagnostics. Keep the last installable version until packaging.

Product and integration **0.11.0**. Engine **0.4.6**, compute API **1**, wire
schema **1**, build **dev-0.11.0**. The Home Assistant 2026.12.2 harness is
the compatibility baseline. This is a local, non-actuating development
build. The native integration owns authorization and configuration. The
optional worker has no credentials for actuation.

The approved specification is [EHX-ACCEL-002 v1.5](spec/ACCELERATED_DEVELOPMENT_1_5.md)
with the earlier sources in the [manifest](spec/MANIFEST.md). The current
WP6 increment adds [Strategy Studio](user_manual/STRATEGY_STUDIO_PL.md)
for a bounded, read-only comparison of flexible-load start times. It uses
the saved tariff and both [Forecasts](user_manual/FORECASTS_PL.md) from
up to 336 hours of Recorder data. Hourly estimates are stored locally
for scoring. The package is `dist/effihavex-ai-0.11.0-ha-integration.zip`.
The codebase already has live Energy Flow, Data Quality, read-only recommendations, signed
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
manifest are in `dist/`, with evidence under `dist/manifests/0.11.0/`.
[Installation and defect reporting](user_manual/DEV_LOOP_PL.md)
describes the owner loop. Continue with the first eligible item in
[NEXT_TASKS.md](NEXT_TASKS.md).
