# Project status

## 26.12.2026 · Alpha.10

[GO-L0 dla nadzorowanego odczytu](../START_HAOS_PL.md). [Weryfikacja](haos/OCENA_PL.md) obejmuje ZIP, oddzielny Core, historię, pauzę i brak wywołań usług. Nie uruchomiono wdrożenia na HAOS. Poniżej zachowano wcześniejsze punkty projektu.

Development release **0.11.0**. [Compact context](CONTEXT.md) and
[module status](MODULE_STATUS.json) carry the accelerated work package
and validation states. E00 has a verified initial baseline from the
available specification. E01 is implemented and integration tested as a
local development build. E02 through E07 have working software increments
with open stage requirements. Hardware and production qualification
remain pending.

| Track | Implementation | Validation |
|---|---|---|
| E00 baseline | Specification pack including Update 003, project governance, ADRs and reference benchmark definitions | Supplied bytes and SHA-256 verified. Historical files and the independent review artifact remain missing. |
| E01 Home Assistant | Setup/options, admin sidebar, 33 routed views with capability status, minimized diagnostics, typed preview/apply and supervisory stop | HA lifecycle and authorization tests plus desktop and 320 px browser fixtures. Many routed views still await operational backends. |
| E01 domain, safety and worker | Units, contracts, registries, block compiler, SQLite, health and bounded protocol, simulation gateway | Unit, integration and synthetic scenario tests. Private TLS checked locally. |
| E01 distribution | Versioned integration, private Marketplace candidate, HA OS Engine app and standalone LAN source context, separate checksums | Archive verification and standalone entry-point check. Engine pairing, image build and actual HA OS installation remain open. |
| E02 telemetry and readiness | Quality, meter counters, balance, opt-in capture, grid and battery mappings, sensor hints, live power and per-role freshness independently of recommendations, and bounded Recorder coverage | Unit tests, official HA Recorder and live monitoring fixtures, and panel browser workflow. Broader topology, device-class setup and model evidence remain open. |
| E03 tariff | Editable tariff catalog, effective windows and up to 48 hours of future manual price windows with publication identity and explicit gaps | Decimal reference invoice, DST and publication tests, and HA tests. Qualified provider vintages and consumer contract parity remain open. |
| E04 forecasts | Native 24-hour PV and base-load point forecasts, profiles, bounded persistence, local vintages and observed MAE. Optional worker models share the baseline. | Pinned HA Recorder and WebSocket tests, browser fixtures, rolling-origin tests and authenticated worker checks. Site calibration, weather inputs, thermal forecasts and qualified uncertainty remain open. |
| E05 simulation | Single-bus battery simulation, calibrated 1R1C model, and synthetic S2 heat pump and DHW trajectory | Deterministic S1 and S2 traces, including modeled outages. S3, measured equipment fidelity, and expanded fault coverage remain open. |
| E06 optimization | S1 LP bounds and validated S1/S2 MILP proposals in isolated HiGHS | S2 replay validates heat-pump timers, end temperatures and energy. The 48-hour S2 case produced a feasible incumbent under an explicit development gap policy. The default 1% performance target, S3 optimization and runtime scheduling remain open. |
| WP6 Strategy Studio | Compare the incremental costs of one constant-power load using stored PV and base-load forecasts, saved tariffs, hourly start times and a declared duration. | Independent bill differences, negative prices, gaps, DST, real Recorder with seeded statistics and UI fixtures. Multi-objective plans, operational constraints and measured savings remain open. |
| E07 replay | Offline S1 MPC, idle and self-consumption strategies | Late-data sentinel tests, safe fallback and counterfactual billing. S2/S3 closed-loop replay and operating qualification remain open. |
| v1.4 capacity, acceleration and topology | Versioned host reports, Extended and custom budgets, independent parallel jobs, CPU-first backend registry, optional portable inference, private LAN mTLS and minimized data | Synthetic HC0–HC3, actual CPU training and inference, and loopback mutual TLS tests. GPU qualification, direct HA configuration of a remote worker and reference-class qualification remain open. |
| E08 advisory foundation | Live Home Assistant snapshot recommendations for a flexible load or battery, local audit with manual dispositions | Official HA fixture tests use controlled sensor values. Advisory does not require the compute worker. Full optimization explanations and qualified Shadow Mode remain open. |
| E09–E15 | Pending stage development | See [roadmap](IMPLEMENTATION_ROADMAP.md). |

[Traceability](REQUIREMENTS_TRACEABILITY.md), [known limitations](KNOWN_LIMITATIONS.md)
and [open owner decisions](OWNER_DECISIONS_NEEDED.md) retain deferred scope.
