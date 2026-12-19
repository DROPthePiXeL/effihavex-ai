# Development handover

## Baseline and current increment

The workspace began empty. E00 recorded the environment, decentralized
architecture, source status, references and safety boundaries. E01
established a local integration and compute worker. Independent
implementation reached telemetry and counters, tariff settlement,
baseline forecasting, electrical and thermal simulation, and isolated
optimization. Version 0.3.0 adds hardware-aware profiles, CPU job
parallelism, minimized remote jobs over mutual TLS and an isolated
portable inference path. [Project status](PROJECT_STATUS.md)
distinguishes software evidence from deployment qualification.

Release 0.4.0 reconciles [Update 003](spec/SPECIFICATION_UPDATE_003.md)
and establishes the E01/E02 product foundation and an E08 advisory slice.
An HA administrator can map a signed net grid sensor, optionally map a
battery, preview and apply settings, and inspect live recommendations
and user-reported outcomes. The sidebar, versioned schema, WebSocket
permissions, live readiness, local audit and persisted supervisory stop
are implemented. Guidelines, branding inventory, packaging layout and
protocol documentation accompany the code. Four historical specifications,
the independent review and approved logo assets remain unavailable.

Release 0.5.0 adds two explicitly mapped directional power sensors as an
alternative to a signed grid meter. The normalized readiness and decision
path validates distinctness, direction, freshness and synchronization
before deriving net kW. Advisory configuration version 2 reads existing
version 1 settings. The admin panel can read Recorder coverage for its
saved roles on demand. An unavailable Recorder has no effect on a live
decision.

Release 0.6.0 adds E03 tariff profile editing in the administrator's
Tariffs view. Up to eight named profiles use separate manual values or
compatible Home Assistant price entities for import and export. The
display resolves the active profile against current HA states and
freshness. With valid grid readings, it estimates the value of one hour
at the current power and price. Tariff changes are previewed against a
specific saved revision. `tariff_runtime.py`, `tariff_ws.py` and
`ehx_core/tariff_profiles.py` own the new runtime and contract, with
the existing Decimal settlement rules retained for complete billing
windows.

Release 0.7.0 adds local weekly tariff calendars with effective date
ranges and per-direction prices. The panel reports the matching window
and its next UTC switch. Current costs remain indicative and use a
duration of up to one hour ending by the next switch. The saved
configuration retains its UTC save time independently of its effective
dates and entity observations. The pure calendar is in
`ehx_core/tariff_calendar.py` and the shared price source types are in
`ehx_core/tariff_rates.py`.

## Workspace map

- `custom_components/effihavex_ai/` contains the HA integration,
  configuration, resources, diagnostics, opt-in telemetry, storage,
  virtual runtime and an independent worker client.
- `custom_components/effihavex_ai/ehx_core/` contains the shared pure
  Python contracts and domain algorithms.
- `ehx_worker/` contains the local worker process, message transport,
  scheduler and offline analysis modules.
- `tests/` includes unit, mathematical, worker and HA fixture tests.
- `tools/`, `deploy/`, `Dockerfile` and `.github/workflows/tests.yml`
  contain the release builder, benchmark command, packaging and CI recipe.
- `docs/` contains the attached original master prompt, implementation
  evidence, decisions and pending requirements.

The current increment added `advisory_settings.py`,
`advisory_runtime.py`, `advisory_ws.py`, `advisory_panel.py`, the panel
and branding resources, `ehx_core/advisory.py` and
`ehx_core/readiness.py`. It changed integration wiring, mode options,
diagnostics, audit storage, the worker handshake, distribution scripts,
the HA OS application layout and the focused test suites. Project status,
test and decision records describe implementation and open qualification.
The development workspace now has local Git metadata for checkpoints.
Local package environments and `dist/` are
excluded by the provided ignore rules. Standard runtime packages were
kept within Python's standard library. The test tools and optional solver
are recorded in `requirements-*.txt`. The specific commands and outcomes
are in [TEST_REPORT.md](TEST_REPORT.md).

## Local release

Use `dist/effihavex-ai-0.11.0-ha-integration.zip` for direct installation.
Optimize → Strategy Studio compares start times for a single uninterrupted
load using `timeline_ws.py`, `timeline_runtime.py` and
`ehx_core/flexible_plan.py`. The cost comparison uses the latest published
forecast pair and saved manual price windows. It sends no device commands.
See the [Polish cost comparison guide](user_manual/STRATEGY_STUDIO_PL.md).
Monitor → Forecasts uses `forecast_ws.py` and `forecast_runtime.py`.
`forecast_history.py` loads selected hourly statistics, the shared
`ehx_core/forecast_baseline.py` issues forecasts and `forecast_accuracy.py`
scores published predictions against later measurements. The integration
works without Engine. See the [Polish guide](user_manual/FORECASTS_PL.md).
Monitor shows live power for the saved grid mapping, optional battery readings,
and per-role quality and expiry independently of recommendations. Settings
contains advisory sensor hints and preserves manual mapping and preview/apply.
The Engine app uses `effihavex_engine` and has a separate 0.4.6 ZIP with
API 1 and wire schema 1. The standalone context and private Marketplace
layout are separate artifacts. Windows, Ubuntu, and Chromium checks
passed. The archived integration was verified using the pinned Home
Assistant harness. Release 0.11.0 has yet to be verified on the owner's
installation. Docker and Supervisor installation evidence remains open.
Physical actuator qualification, shared N100 performance and endurance
remain pending. [First setup](user_manual/FIRST_SETUP.md) describes the
live advisory workflow and [known limitations](KNOWN_LIMITATIONS.md)
records unsupported source topologies and deferred controls.

## Continuation

Resume from [CONTEXT.md](CONTEXT.md) and [NEXT_TASKS.md](NEXT_TASKS.md)
under [accelerated development v1.5](spec/ACCELERATED_DEVELOPMENT_1_5.md).
The WP4 compiler now creates bounded future UTC `PriceWindow` records
from saved manual rates. Qualify explicit provider interval and
publication evidence before issuing a schedule from entities.
Next extend the WP6 start comparison with explicit earliest start and
latest finish limits. Compare maximum self-consumption against minimum
incremental cost on the same eligible intervals. Preserve supervisor
stop, input validity, time-zone disambiguation and read-only scope.
Site-wide topology, device and area correlation and
historian continuity qualification remain open.
On the E01 packaging track, complete private worker pairing, credential
rotation and revocation without giving Tier B HA access. Qualify a local
archive on an isolated HA OS instance when authorized.

Repeat the per-class CPU and accelerator
benchmarks on an isolated N100 and other available classes. Probe a
provisioned CUDA stack and collect a usable shared-device power and
contention record before enabling any device-specific production jobs.
Resume E06 on `tools.benchmark_s2` and
`ehx_worker/optimization_s2.py`. The current 192-interval scenario has
a validated feasible incumbent but misses the default 10-second, 1%
target. Further solver work should preserve the fixture, independent
validation, modeled outage semantics and explicit incumbent policy.
The next E07 work is a composed S3 virtual trajectory and comparison
using the S1 replay's strict availability model. Other independent
work includes exposing the LAN client in native HA options using
explicit credentials and privacy scope, extending AC/DC meter history
and qualifying both packages on isolated HA OS.

Known defects, evidence limits and scopes awaiting owner approval are
tracked in [the review register](REVIEW_FINDINGS_REGISTER.md),
[known limitations](KNOWN_LIMITATIONS.md), and
[owner decisions](OWNER_DECISIONS_NEEDED.md).
