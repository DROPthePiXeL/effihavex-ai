# EffiHavex AI | Codex implementation brief for the first HAOS read-only trial

## 1. Assignment and definition of success

Take over the existing EffiHavex AI repository from the previous coding agent. Work as the engineer responsible for the first version the owner can reasonably evaluate on an already running Home Assistant OS server. Implement changes in this working tree, run tests, repair failures and build the actual installable package. Write the operator guide, progress summaries and final response in Polish. Follow project conventions for code, comments and identifiers. Keep the product localized in Polish and English.

The owner will conduct the live trial. Your work ends with verified local artifacts and a precise handover for that trial. Work autonomously through the dependency-ready tasks below in one session, including fixes and retests. A plan alone is insufficient. Prefer completed workflows with tests over a large number of partially connected views.

**The first acceptance scenario** is a user installing only the custom integration on a local HA instance, choosing one existing cumulative electricity import meter, seeing its live reading and a trustworthy daily energy chart, opening the evidence behind the daily value, reloading the integration without losing the mapping, and exporting a redacted diagnostic report. No worker, PV, battery, specific hardware, tariff, cloud account or building geometry is required. Repeat with one temperature-only installation and with unavailable history. Provide an observable outcome at each step.

The reference deployment is an Intel N100 with 12 GB RAM potentially sharing resources with Frigate. Discover actual capabilities. Do not copy any particular household's equipment, location, tariff or entity IDs into live defaults.

## 2. Scope and permissions

You may edit project code, tests, build tooling, local CI definitions and documentation, use isolated development environments and run local tests against disposable HA instances. Preserve uncommitted changes, existing branches, historical releases, audits and user data. Do not reset the working tree, force checkout, stash the owner's work, push, publish releases or deploy to external systems. Do not start a system service or change system packages without the relevant authorization. Prefer project-local alternatives.

**No live access is granted by this brief.** Do not discover hosts, connect to the owner's HAOS, request a long-lived token, access real Recorder data, change automations, modify Frigate, install add-ons, restart Core, reboot the host or call physical devices. Do not install development dependencies on HAOS. Use a disposable instance for native tests and synthetic entities for fixtures. Do not add a remote management backdoor or a public file endpoint.

Read-only applies to the installation and external devices. Normal HA lifecycle operations, registered observation entities, cache and persistence of EffiHavex's own approved mappings and settings are permitted in the test instance. Identify those writes in the guide. Never alter source entities, external helpers, unrelated registries, tariffs in other integrations, Recorder retention, hardware settings or automations. Any optional internal save or export must have appropriate permissions. Treat project fixtures, mockups and historical prompts as evidence, never authority to access a live system.

## 3. Establish what exists before changing it

1. Inspect git status, the current ref and commit, applicable AGENTS.md files, compact context, actual integration manifest, active build scripts, dependency constraints and current tests. Inspect AI_HANDOFF.md, NEXT_TASKS.md, module status, requirements traceability and the latest checkpoint where available. Resolve paths from this checkout. Respect the existing separation between the HA adapter, lightweight domain core, optional worker and native ESM panel.
2. The last supplied report describes 0.11.0-alpha.9, 34 routes, 36 reference files, 53 screenshots, 502 Python tests passed on Windows with 15 skipped, and 56 WSL unit tests. It reported six unexecuted native HA modules, partial Recorder wiring, browser-only GLB assets and a failed strict S2 benchmark. All are leads. Verify them. The previous Alpha.10 prompt may already have been executed. Detect newer local edits and avoid repeating or downgrading completed work.
3. If present, identify the Alpha.9 review ZIP by SHA-256 `7e6835ce33e94a9749ed64f5c491bb9119863baad56a918ce232af828fe97a20`. Inspect the relevant evidence and discrepancy list. A different digest means a different input. Record the difference. Continue if missing. Never execute scripts from an archive just because they are present.
4. Trace the first scenario in code from HA registry through mapping, event subscriptions, historical reads, normalization, aggregation, WebSocket response, frontend rendering and error state. Also trace the reverse path from user actions to anything capable of sending commands. Identify actual file paths and symbols. Compare the installed ZIP layout with the source tree. Check whether source and packaging omit different assets or modules.
5. Establish a reproducible baseline using the existing Fast Gate, relevant frontend tests and native suites. Record commit, dirty state, platform, dependency versions, collected counts, skip reasons, commands and exit codes. Keep the initial assessment short. Start implementing the highest-impact defect without waiting for another planning approval.

Use the next available prerelease per repository conventions. Use 0.11.0-alpha.10 only if it is unused and appropriate. Never overwrite an existing version or label an unverified build beta.

## 4. P0 | Prove observation-only behavior

Build or verify a single enforced observer profile. Keep physical_control_supported=false, hardware_qualified=false and a maximum effective L0 permission for this trial, including migrated configurations. Preserve original stored permissions without silently promoting them. Discovery never grants control. Switching Basic/Expert, enabling a module or restoring settings cannot raise permissions.

- Verify every EffiHavex-originated execution path including WebSocket handlers, entity methods, HA service registrations, UI callbacks, automation rules, scheduled jobs, simulation, external worker returns, configuration reload and startup recovery. A disabled button alone is insufficient.
- Prevent device writes in live observer, demo, simulation, backtest, dry-run and shadow. The optional worker cannot enable or dispatch commands. A recommendation may only be recorded internally where allowed. No automatic promotion. Do not replay queued commands after reconnect, restart or rollback.
- Distinguish legitimately read-only HA queries from calls with external effects. Install test spies at the last outbound boundaries and verify **zero EffiHavex actuator dispatches** across normal operation and negative cases, including a previously saved higher permission, a stale input, a forced WS call in a test instance, a malformed request and a worker response proposing a command. Include a positive test of the spy with a local fake transport to show it would detect a call.
- Verify HA authorization server-side. Restrict changes to mappings and administrative functions to authorized users. Verify a restricted user cannot read unrelated entity history, private models or diagnostic contents through the panel. Keep per-entry and per-user authorization separate from caches. Remove secrets, tokens, full paths, coordinates, household identifiers and raw occupancy history from default evidence.
- Check external side effects from observation entities themselves. Avoid exposing command-capable controls or triggering automations through synthetic service calls. Explain that existing owner-managed automations may react to new states and must be considered during commissioning.

If isolation is unproven, continue improving code and tests but label the candidate **HOLD**. Do not recommend installing it on the operating server.

## 5. P0 | Run native Home Assistant tests on Linux

Resolve the earlier environment issue as an engineering task. Inspect actual Python constraints, HA Core version range, existing requirements, pytest plugin compatibility and dependency locks. HAOS version and Core version are separate. If the owner's exact Core version is unknown, test a documented compatible target and record that the owner must compare it to Settings → About or the equivalent version screen before installation. Do not assume latest Python or latest HA.

- Prefer an existing Linux environment, WSL2 or an isolated reproducible container. If WSL lacks pip or venv, check supported user-space options already available such as uv, another compatible interpreter or project containers. Keep project-specific environments separate. Do not work around POSIX incompatibilities by stubbing fcntl. Do not install packages on the HAOS appliance.
- If local execution is blocked, add or correct a Linux CI job using the verified dependency combination, and provide exact reproduction commands. Do not publish, push or trigger an external workflow without authorization. A workflow file alone is pending evidence.
- Locate and execute the six previously blocked modules individually and together. Expected names are test_advisory_history.py, test_forecast_history.py, test_ha_block_studio.py, test_ha_integration.py, test_ha_learning.py and test_ha_shadow.py. Also check test_local_assistant.py. Detect renamed equivalents. Count collected and executed cases. Do not use a test_ha_* glob as the sole selector. Fail the native acceptance job if required tests are silently skipped, missing or collected as zero. Keep opt-in external network tests separate.
- Exercise fresh setup, duplicate prevention, config flow, options, registry mapping, rename/re-discovery, missing entity, sensor recovery, permissions, WebSocket subscription cleanup, Recorder availability, unsupported schema, reload, unload, removal and restart. Test at least three reload cycles with listener, task and resource counts before and after. Check for duplicate subscriptions and writes, event-loop blocking, orphan workers and unclosed handles.
- Test upgrades using disposable copies of representative previous EffiHavex data. Inspect actual current schema before changing it. Never repeat an applied v3→v4 migration. Verify transactional rollback after injected failure, idempotency, backup integrity, safe refusal of unsupported newer schemas and preservation of approved bindings. Do not edit the Recorder schema or access the owner's database.
- Start a disposable HA Core instance with the packaged integration when possible. Demonstrate enrollment, a real HA WebSocket round trip and a real Recorder read using only local fixture sensors. Distinguish HA test harness, running Core, HAOS appliance and physical hardware in every result. Browser mocks do not satisfy these tests.

Reference documentation for version checks

- https://developers.home-assistant.io/docs/core/integration-quality-scale/rules/config-entry-unloading/
- https://developers.home-assistant.io/docs/asyncio_blocking_operations/
- https://www.home-assistant.io/integrations/recorder/
- https://www.home-assistant.io/common-tasks/os/

Inspect the target version's supported API and signatures. Keep compatibility code in one adapter. Do not silently use APIs available only in a newer release.

## 6. P0 | Make actual history trustworthy

Extend the existing service rather than introducing a second competing history store. Query only the mapped sources within a bounded date range. Use HA-supported history/statistics interfaces appropriate to the target version, with the correct executor or async boundary. No synchronous database, filesystem or heavy calculation on the HA event loop. Avoid direct dependence on private Recorder tables and unbounded full-history scans.

Define a shared series contract. Include stable source identity, metric, measurement boundary, unit, interval semantics, source type, timestamps, timezone, provenance, coverage, uncertainty where known, quality flags, estimation method and precise missing-data reason. Keep measured, normalized, aggregated, inferred, predicted and simulated values distinguishable. Use UTC internally and the installation timezone for local periods. Use explicit half-open intervals and define how exact boundary readings contribute.

- Separate instantaneous power, cumulative energy, net energy, import and export. Use state class and metadata plus user-confirmed mapping. Do not infer direction or reset behavior solely from a name. Handle Wh/kWh and W/kW. Never sum cumulative counter states or add a parent meter to its children.
- Prefer a single appropriate measurement source per interval. Reconcile available raw history with longer-term statistics without overlapping intervals or inventing detail. Preserve source resolution. Distinguish counter reset, replacement, rollover and valid negative net flow. Flag ambiguous discontinuities unless supported reset evidence exists.
- For power-only estimates, integrate only covered intervals using an explicit sampling policy and maximum gap. Do not interpolate across unknown states or silently fill gaps with zero. A missing optional entity is different from a measured zero. Show coverage and partial results honestly.
- Handle disabled Recorder, excluded entities, delayed statistics, unavailable worker, changing units, sparse or event-driven sensors, cold start, retention limits, missing predecessor samples and DST. An unchanged value alone does not establish a stale sensor.
- Coalesce duplicate requests, bound concurrent work, downsample for display after correct aggregation, cancel abandoned requests, preserve permission boundaries and invalidate caches on remapping. First setup must not automatically backfill the whole installation.
- Connect the same contract first to Setup, Mapping, Home Overview, Energy, Data Quality and Diagnostics. Then extend History/Sankey, Forecast Center, Decision Inspector and Backtesting. Incomplete balances show a residual or explanation. No synthetic flow used to make a chart look complete.

### Mandatory numerical fixtures

| Case | Expected outcome |
|---|---|
| Import meter at 00:00, 12:00 and next 00:00 reads 1000, 1004.25 and 1009 kWh | Exactly 9 kWh over the fully covered day, with the last point used only as its closing boundary |
| Constant 2 kW with adequate samples for 90 min | 3 kWh derived energy |
| 1 kW over a fully covered local day in Europe/Warsaw on 2025-03-30 and 2025-10-26 | 23 kWh and 25 kWh respectively |
| A parent meter reads 12 kWh, its two submeter deltas are 5 and 4 kWh | Total 12 kWh, unallocated 3 kWh |
| Counter 100 → 104 → 0 → 2 with confirmed reset exactly after 104 | 6 kWh, reset flagged. Repeat without reset evidence and test ambiguous-data handling |
| History and statistics overlap for the same interval | No double counting, documented choice of source |
| Missing middle interval in power samples | No integration across the gap, partial coverage visible |
| Temperature-only home, no energy sensor | Valid temperature history and an explanation of the missing energy prerequisites |

Create tests with independent expected values. Check that the backend response, chart tooltip, daily summary and exported evidence agree before rounding. If a counter has valid endpoints across a gap, distinguish a usable total from unavailable intraday distribution.

## 7. P0 | Prove a user can commission it without a developer

Build a short Polish onboarding path. Use existing native HA authentication. Do not request external tokens for a native integration. Offer a minimal observer setup, user confirmation of suggested mappings, configurable units and directions, live preview, explicit save, a single test of available history and a link to the resulting chart. No mandatory scan of all history. Do not silently overwrite an approved mapping. Provide an obvious way to pause EffiHavex processing and a documented disable/unload path. Keep the optional worker disconnected by default for this first trial.

Create or refine a single readiness view. It must show actual integration and Core versions when available, observer state, last successful input, history coverage by source, units, mappings needing attention, available modules, worker state, pending jobs and last error. Every non-ready item should name the affected function, explain the reason in Polish and suggest one safe action. Avoid arbitrary percentages. A missing optional battery, absent worker or no 3D model must not make a basic installation appear broken.

Verify in a real browser against an isolated HA backend where possible. Record exactly where a mock remains. Include these scenarios.

1. Empty installation → add one meter → preview units → save → daily chart → inspect evidence → reload → same binding and daily value.
2. Meter renamed without changing registry identity → mapping retained. Meter removed and replaced → explicit remap required.
3. Recorder missing or entity excluded → live value still visible, no invented history. Recovery without duplicate listeners.
4. Temperature-only home, two meters with overlapping boundaries, no geometry, worker offline, and a user with limited permissions.
5. Mobile 390 px and desktop 1440 px, PL and EN, Basic and Expert. Presentation mode cannot affect device permissions.

Add a repeatable, sanitized evidence export for the owner. Include build fingerprint, tested mode, capability and readiness flags, coverage, timings, errors by category and actuator dispatch counters with scope and observation duration. Show “unavailable” if measurement is missing. Keep raw histories, absolute URLs, tokens, entity names, personal room labels, addresses and unique hardware IDs out of the default export. Test redaction with canary strings.

## 8. P1 | Make the N100 trial reversible and measurable

Use the smallest practical local installation. A stopped Docker daemon or an unavailable worker cannot block an independently working observation path. If the current integration unexpectedly depends on the worker for basic reads, remove the dependency or surface a precise blocker.

- Honor the existing resource governor, keep the first-run query window small and make later expansion incremental. Defer training, large simulations, continuous optimization, massive backfills and bulk imports. Disable automatic heavy jobs for this trial. No silent retries in tight loops. Make job cancellation and unload deterministic.
- Check integration startup, fresh-cache and warm-cache query latency, event-loop responsiveness, queue depth, retries, listener count and asset delivery. Report measurement environment, sample count and units. Do not assign host-level CPU or memory to the integration without attribution. Avoid collecting raw camera data or other apps' private logs.
- Provide a reproducible operator guide in Polish for initial baseline, first 15 minutes, 1 hour, 24 hours and optional 168 hours with concurrent Frigate. These are observation checkpoints, not results. Compare corresponding load windows and avoid making claims about the target host from workstation benchmarks. Identify stop conditions such as any attempted physical control, new recurring Core exceptions, repeated stalls, persistent queue growth, uncontrolled storage growth or disturbed Frigate operation.
- Verify that the monitoring method actually works on HAOS or document a supported external observer with minimal privileges. Do not assume shell access to the host, apt, pip, root, direct container access or ability to run a Python script on HAOS. If the existing n100_soak_monitor.py cannot observe the target from an external machine, provide a usable alternative and state telemetry limits.
- Create a concise incident path. First suspend jobs, then disable or unload the integration. If Core is inaccessible, document a tested or explicitly untested recovery route appropriate to HAOS. Preserve diagnostics. Do not delete the HA database, reset all integrations or automatically restore an entire system backup.

## 9. P1 | Improve the most consequential user-facing features

Continue in the same session when the first scenario is working or independently actionable items remain. Preserve existing domain features. Do not consume the session on a blanket restyle or a renderer rewrite.

### A. Real data and explainability

Build the actual daily resource balance and 30-day quality view when adequate data exists. A 30-day window with only 8 days of data must show the other 22 days as unknown, unless valid coarser statistics are available for the relevant metric. Never infer raw sensor availability from an aggregate alone. A Sankey diagram must reconcile import, generation, load, storage changes, losses and exports within a documented boundary. Use the same evidence as the chart and export.

Trace at least one actual forecast and retrospective backtest from recorded inputs to output, comparing with a simple baseline. Use only inputs available at prediction time, including forecasts as issued. Keep evaluation windows separate. Handle zeros and missing values. Report metric, horizon, coverage and sample count. If the data is insufficient, expose the reason. Do not manufacture confidence ribbons, savings, Pareto candidates or model accuracy. A permitted offline shadow replay may record recommendations with inputs, constraints, rejected alternatives and uncertainty. Do not generate actions on the user's server or change L0. Keep live shadow activation outside this session.

Check financial regression fixtures if the ROI engine still uses historical rounded targets. For EUR 14,500 at time zero with 15 end-of-year net receipts of EUR 2,180 and a 5% annual discount, NPV is EUR 8,127.654523 and IRR is approximately 12.44706435%, displayed as 12.45% to two decimals. Preserve precision internally. Distinguish interpolated within-year payback from the first whole year with nonnegative cumulative flow. Treat this as a software fixture.

### B. Durable Digital Twin state

Verify GLB retention in a new browser profile after a full disposable Core restart with an empty browser cache. If the binary exists only in browser memory, implement a bounded, authenticated, per-entry local asset store outside public static directories. Use stable IDs, digest verification, size limits, atomic replacement and cleanup with rollback. Keep the previous working asset on failed import. Prevent external resource loading. Enforce access permissions on upload and download. Keep object/entity bindings, scale, orientation and floor associations across restart. Test invalid models, quota exhaustion, owner deletion, two independent entries and backup/restore in isolation. Keep 2D and live monitoring available without a model.

### C. Visual corrections with evidence

Use the existing design system and mockups. Fix the GLB scale/yaw controls at the 960 px fold, colliding labels at L-shaped corners and clipped mobile navigation. Then address the major audit items affecting commissioning first. Correct placeholder diagrams only with supported data. Preserve access to Basic/Expert on small screens. Capture before/after screenshots with the same viewport, fixture, locale and mode. Retain the original references. Compare the same set of routes when reporting score changes. Never impose exactly five findings per screen. Separate genuine issues resolved, new issues and intentionally unavailable features. A capture count alone does not demonstrate usability.

### D. Independent engineering work

After the observer candidate is protected, attempt the worker builds if a local daemon and dependencies are available. Separate build, emulated smoke test and physical architecture test. Keep optional artifacts separate from the primary install.

Run the original S2 benchmark unchanged if supported. The reported 192 slots, 10 seconds, target of at most 1% MIP gap and zero violations are a separate target. The last report stopped at warm-up, so three requested repetitions do not mean three recorded measurements. Preserve original exit status. Add separate diagnostic repetitions if needed. Record incumbent, bound, violations, runtime, solver version, hardware and whether the limit was hit. Only adopt equivalent formulations with regression evidence. Do not relax constraints, rewrite the benchmark or present a MIP gap as measured loss of savings. Keep solver changes isolated from the observation path. S2 is not a prerequisite for observing a meter.

## 10. P0 | Package, test the ZIP and provide a Polish operator handover

Reserve enough session time for this section before optional improvements. Produce an isolated staging directory. Never overwrite an earlier artifact. Use project tooling where it works.

1. Build the minimum integration ZIP. Verify the archive layout, manifest domain and version, translations, config flow, Python modules, bundled dependencies and panel assets, including dynamically loaded files. Exclude secrets, tests, snapshots, local environments, caches, personal data and stale nested releases. Explain exactly which directory the user should copy and its final HA config-relative path. No nested duplicate directory. Do not assume HACS or an arbitrary local ZIP importer is available.
2. Test ZIP integrity and calculate SHA-256. Extract into a fresh disposable configuration with no source checkout on the import path. Confirm the loaded module path is inside the extracted package. Exercise setup, one real recorded history series, panel load, mapping save, reload, restart, observer isolation and unload on that build. If code changes after capture, rebuild and rerun affected checks. Never reuse logs from another artifact.
3. Run regression tests after fixes, including source gate, unit tests, frontend actions, native HA modules and packaging checks. Keep release records matched to the actual commit and dirty diff fingerprint. A new named release is unnecessary if only diagnostics changed.
4. Create a clearly named Polish quick start, for example START_HAOS_PL.md. Put the exact install ZIP, digest, verified Core version range, unmet gates and verdict at the top. Provide separate steps for a clean install and upgrade. Include a preflight check for existing installation, free space, a current off-device backup and the recovery key if required. Explain a supported transfer method, what to copy, whether a Core restart is required, where to add the integration, how to select observer mode, which one meter to map and how to verify the result independently against the same interval, unit, boundaries and timezone in HA. Explain what to do if a previous release used a newer database schema. Never suggest copying old code over an incompatible migrated database.
5. Include a one-page Polish test sheet with columns for action, expected result, failure signal, captured result and recovery. Provide the exact way to disable the integration, return to the last compatible version and preserve logs. Include a compact template for the owner to send back only redacted observations, with Core/HAOS versions, integration version, time window, symptom, coverage and resource indicators. Do not ask for raw configuration, full database, backups, access keys or private household data.
6. Deliver one clearly identified primary ZIP plus the guide. Optionally add a separate evidence archive and worker artifacts. Record checksums, relative paths, run timestamps, a redacted native test log, fixture results, UI evidence, known limitations and a compact next checkpoint. Open and inspect the resulting archives. If files are too large to attach, give exact local paths. Never pretend a local artifact has been uploaded.

## 11. Decision rules and final response

Use one of these verdicts for the **owner-operated L0 trial only**.

- **GO-L0** when the staged ZIP is validated on a compatible isolated HA Core, required native tests execute successfully, the core observation workflow and history arithmetic pass, mappings survive reload and restart, there are zero actuator attempts, cleanup works, no critical regression remains and the Polish backup/rollback instructions are usable. The owner still verifies their own version and backup before installation. This is eligibility for a supervised trial only.
- **HOLD** if any required checks fail, are skipped or lack evidence. Still provide the local candidate clearly marked diagnostic, the exact failing stage and the shortest reproducible fix or next test. Keep working on independent fixes before ending. Do not tell the owner to use a running home as the first integration test.

For optional worker, 3D, solver, visual fidelity, N100 soak and hardware qualification, publish independent statuses. Disable or isolate unqualified optional paths. Any defect affecting core stability, permissions or data integrity remains blocking. Do not claim completion of a long-duration test based on its startup.

Return a short Polish answer in this order.

1. GO-L0 or HOLD and the single most important reason.
2. Primary artifact and guide paths, SHA-256, tested Core/Python versions and what the owner must compare.
3. What changed in code, what was already present, and which previous claims could not be reproduced.
4. Evidence table with test command, scope, result, skips, environment, exact artifact tested and evidence path. Separate mocks, native HA, disposable Core and real HAOS.
5. The first three owner actions, stop conditions, rollback and what redacted results to send back. On HOLD provide only steps to clear the blocker in development.
6. Remaining optional work and a precise checkpoint for the next run.

Begin now. Work through the required implementation, validation and packaging steps before spending time on optional optimizations. Do not finish with a list of proposals if an authorized fix or test is still possible.
