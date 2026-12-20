EFFIHAVEX AI — MULTI-STAGE ACCELERATED DEVELOPMENT
Task ID: EHX-ACCEL-002

1. OBJECTIVE

Continue the actual development of EffiHavex AI from the current
repository state.

The latest known development release is 0.11.0, checkpoint upload-5.
If the repository contains a newer version, resume from that version.

Complete multiple consecutive work packages during one development
session, prioritizing working functionality, architectural consistency,
safety, maintainability and economical use of tokens.

Do not stop after completing a single module, work package or minor
implementation step.

Target execution order:

1. Finish WP6.
2. Implement WP7.
3. Implement WP8.
4. Proceed to WP9 hardening when the required development baselines
   are complete.

Use existing code as the foundation. Do not restart the project,
recreate implemented modules or repeat the initial E00 audit.

2. AUTHORITATIVE REQUIREMENTS

Preserve all approved requirements defined in:

- Original EffiHavex AI specification.
- Specification Update 001.
- Specification Update 002.
- Specification Update 003 and its approved revisions.
- Latest approved Master Development Prompt.
- EHX-ACCEL-001.
- Approved architectural decisions and safety invariants.

This task changes the development workflow and execution scope.
It does not reduce functional, security or safety requirements.

In case of conflict, physical safety, cybersecurity, privacy and
approved newer requirements take precedence.

Do not replace working implementations with placeholders.

3. FAST RESUME MODE

At the beginning of the session, read only:

- AGENTS.md
- docs/CONTEXT.md
- docs/MODULE_STATUS.json
- docs/ISSUES_FROM_OWNER.md, if present

Check:

- Current version.
- Git status.
- Latest checkpoint.
- Unfinished work packages.
- Known test failures.
- Existing uncommitted changes.

Read additional documentation only when directly relevant to the
functionality being implemented.

Do not reread the entire specification pack unless a changed
requirement, missing contract or architectural conflict makes it
necessary.

Do not perform a full repository audit again.

Do not investigate completed modules without a concrete reason.

Never overwrite or discard existing user changes.

4. AUTONOMOUS EXECUTION

Execute the work packages consecutively.

After finishing a package:

- Run its targeted validation.
- Update the compact project state.
- Create a local checkpoint.
- Continue directly to the next package.

Do not wait for user confirmation between packages.

Use conservative, reversible defaults for ordinary implementation
decisions.

Record unresolved owner decisions in the existing owner decision
register.

Only pause affected work when a decision concerns physical safety,
privacy, external costs, irreversible migration or a material
change of project scope.

Continue unrelated work whenever possible.

Do not enable physical actuation, publish releases, push commits,
enable remote cloud services or connect to the owner's production
Home Assistant.

5. WP6 — COMPLETE OPTIMIZATION AND DECISION ENGINES

Extend the existing Strategy Studio instead of creating a replacement.

Implement:

5.1 Device operating constraints

- Earliest allowed start.
- Latest allowed completion.
- Allowed operating windows.
- Forbidden operating windows.
- Required operating duration.
- Rated and configurable power.
- Device priority.
- Interruptible and non-interruptible operation.
- Minimum uninterrupted operating time.
- Minimum downtime where applicable.
- Daily energy requirements.
- Maximum simultaneous electrical load.
- Configurable electrical installation limits.

Support multiple instances and arbitrary combinations of devices.

5.2 Multi-objective optimization

Support strategies for:

- Minimum total energy cost.
- Maximum PV self-consumption.
- Maximum energy self-sufficiency.
- Peak shaving.
- Battery preservation.
- Comfort preservation.
- Balanced optimization.

Implement transparent objective priorities and configurable weights.

Never treat hard safety or comfort constraints as optional financial
penalties.

Account for:

- Energy purchase prices.
- Energy export prices.
- Opportunity cost of exported PV energy.
- Negative energy prices.
- Battery charging and discharging losses.
- Battery degradation costs when available.
- Existing base load.
- Import and export power limits.

Separate expected, simulated and measured financial benefits.

Use identical billing assumptions when comparing optimization
strategies.

5.3 Optimization engine

Reuse the existing LP, MILP and MPC infrastructure.

Extend it with:

- Multiple flexible loads.
- Battery scheduling.
- Heat pump and DHW constraints where existing models allow.
- Future EV charging requirements.
- Combined energy forecasts.
- Optimization horizon configuration.
- Adjustable calculation resolution.
- Time-limited solver execution.
- Explicit feasibility validation.
- Deterministic fallback strategies.
- Explicit solver gap and incumbent policies.

Never present an infeasible schedule as valid.

If the solver reaches its deadline, only return an incumbent that
passes independent constraint validation.

Otherwise, return a safe and clearly labeled fallback.

Reuse the S1, S2 and S3 reference scenarios.

Do not claim that performance targets have been met unless measured.

5.4 Strategy comparison and backtesting

Implement:

- Comparison of multiple strategies.
- Chronological replay of historical data.
- Comparison against a declared reference strategy.
- Forecast error impact.
- Cost difference.
- PV self-consumption difference.
- Peak power difference.
- Comfort violations.
- Device operating violations.
- Battery cycling indicators.

Prevent future-data leakage.

Historical optimization must use only forecasts and prices available
at the corresponding historical decision time.

5.5 Explainable decisions

Extend the existing decision-record system.

Each recommendation should explain:

- Selected strategy.
- Relevant measurements and forecasts.
- Active constraints.
- Expected benefits.
- Rejected alternatives.
- Confidence, uncertainty and missing data.
- Fallback reason, if applicable.

Explanations must be generated from structured decision evidence.

Do not fabricate numerical explanations.

5.6 Shadow Mode baseline

Extend advisory operation into a non-actuating Shadow Mode.

Calculate proposed actions and compare them with actual operation.

Record the proposed action, observed measurements, outcome and
estimated counterfactual benefit.

No command may reach a physical actuator.

The SOFTWARE EMERGENCY STOP must remain operational.

6. WP7 — INTELLIGENCE AND LABORATORY

Implement the following modules to a useful working baseline.

6.1 Block Studio

Extend the existing block registry, graph model and compiler.

Implement:

- Visual creation and removal of blocks.
- Multiple instances of each block type.
- Drag and drop.
- Block connections.
- Block parameter editing.
- Entity mapping.
- Zoom and pan.
- Undo and redo.
- Duplicate blocks.
- Copy configuration fragments.
- Installation templates.
- Graph import and export.
- Live validation.
- Clear explanation of invalid connections.
- Capability-dependent availability.
- Persistent, versioned configuration.

Use entity selectors and existing discovery infrastructure.

Keep functional graphs and physical installation topology
semantically separate.

Validate graph schemas, units, dependencies and revisions on the
backend before applying changes.

Do not permit imported configurations or block connections to
grant control authorization or bypass the Safety Manager.

If a complete visual editor is too expensive for one session,
deliver a functional editor baseline and preserve detailed
remaining requirements.

6.2 Adaptive Learning Engine

Implement:

- Versioned model registry.
- Training metadata.
- Training dataset provenance.
- Model quality metrics.
- Model comparison.
- Model degradation detection.
- Drift detection.
- Champion–Challenger workflow.
- Model promotion and rollback.
- Training history.
- Resource-aware training eligibility.

Provide model selection modes:

- Auto.
- Pinned.
- Challenger.
- Disabled.

Model promotion must require measurable improvement against a
chronological validation dataset.

Do not replace a validated model with a worse or unverified model.

6.3 Model Benchmark Engine

Create a reusable benchmark framework.

Compare appropriate lightweight methods, including:

- Persistence forecasts.
- Historical profiles.
- Statistical models.
- Regression models.
- Existing lightweight machine learning models.

Measure:

- MAE.
- RMSE.
- Bias.
- Suitable normalized error metrics.
- Training time.
- Inference time.
- Peak memory usage, where measurable.
- Model size.

Do not use percentage error metrics where zero or near-zero values
make them misleading.

Prioritize reliability and computational cost over model complexity.

6.4 What If Engine

Implement scenario comparison for:

- Increasing PV capacity.
- Installing PV in a building without PV.
- Adding battery storage.
- Increasing battery capacity.
- Changing inverter capacity.
- Changing energy tariffs.
- Installing an EV charger.
- Changing heating systems.
- Shifting energy consumption.

Calculate, where sufficient data exists:

- Annual energy balance.
- Energy import and export.
- Self-consumption.
- Self-sufficiency.
- Annual operating costs.
- Estimated savings.
- Simple payback period.

Support multiple scenarios and explicit user-provided assumptions.

Where appropriate, add configurable degradation, discount rates
and energy price assumptions without presenting uncertain future
outcomes as guaranteed savings.

Use existing simulation, tariff and optimization engines.

Do not create a duplicate financial calculation system.

6.5 Device Signature Engine

Implement a conservative NILM baseline.

Use available measurement resolution to determine whether device
signatures can reasonably be identified.

Support:

- Detection of significant power changes.
- Repeated load events.
- Approximate device signatures.
- User confirmation of detected signatures.
- Confidence and uncertainty.
- Estimated unmetered load consumption.

Do not claim precise identification of variable-speed devices from
insufficient low-resolution data.

Keep estimated measurements separate from real metering data.

Keep occupant-related inference local by default.

6.6 Local Assistant

Implement a lightweight deterministic assistant using structured
queries and existing system data.

Support questions about:

- Current energy usage.
- PV production.
- Energy costs.
- Forecasts.
- Battery state.
- Optimization recommendations.
- Data quality.
- System diagnostics.

Do not require an external LLM.

Prepare a provider-independent extension interface for future
language models.

Cloud access must remain disabled.

7. WP8 — RESOURCE MANAGEMENT AND COMPUTE

Reuse the existing resource manager, worker communication and
hardware detection systems.

7.1 Resource Manager

Complete or extend:

- Ultra Low Resource.
- Low Resource.
- Balanced.
- Performance.
- Extended.
- Adaptive.
- Custom.

Implement monitoring and scheduling for:

- CPU usage.
- Available memory.
- Worker memory usage.
- Thread counts.
- Worker process counts.
- Training jobs.
- Optimization jobs.
- Job deadlines.
- Disk usage.
- Storage retention.
- Model storage limits.
- Temperature, when supported.

Prioritize Home Assistant responsiveness.

Safety mechanisms must never be throttled or suspended by the
Resource Manager.

Use measured system limits when available.

Clearly distinguish:

- Configured budgets.
- Measured resource usage.
- Enforced operating system limits.
- Unsupported or unverified capabilities.

Do not falsely advertise hard CPU or RAM enforcement.

7.2 Compute backend registry

Extend support for:

- Local CPU.
- Isolated local worker.
- LAN compute worker.
- Optional GPU acceleration.
- Optional NPU acceleration.

Hardware detection does not prove that the hardware supports a
particular model or solver.

Use explicit capability and benchmark records.

Do not install large accelerator dependencies automatically.

Keep the default deployment lightweight and suitable for Intel
N100 with 12 GB RAM and simultaneous Home Assistant workloads.

7.3 Distributed computation

Improve the existing authenticated worker infrastructure.

Implement or complete:

- Worker registration.
- Worker discovery or manual configuration.
- Pairing.
- Credential rotation.
- Credential revocation.
- Health and availability reporting.
- Job capability negotiation.
- Job deadlines.
- Job cancellation.
- Resource budgets.
- Safe local fallback.
- Diagnostics from the Home Assistant panel.

Reuse the existing private mTLS architecture.

Workers must not receive Home Assistant credentials or physical
device control authority.

Remote computation remains disabled by default.

7.4 Packaging and updates

Maintain the approved distribution architecture:

- Home Assistant integration.
- Home Assistant OS Engine app.
- Standalone LAN worker.
- Prepared Marketplace-compatible distribution.

Use one authoritative source of shared code.

Generate distribution copies automatically.

Verify:

- Shared-core consistency.
- Component versions.
- API compatibility.
- Archive integrity.
- Checksums.
- Manifest policies.
- Dependency declarations.
- Built frontend assets.

Do not publish packages or push container images.

8. UI, API AND INTEGRATION REQUIREMENTS

For every implemented functionality, extend the existing:

- ViewRegistry.
- CapabilityRegistry.
- SettingRegistry.
- Authorized WebSocket API.
- Translation system.
- Home Assistant entities and actions where appropriate.

Reuse existing UI components.

Do not create new architecture or dependencies when existing
components satisfy the requirement.

Preserve the approved Warm Sand & Indigo design system.

Maintain English and Polish translations.

Every functional view must handle:

- Loading.
- Empty data.
- Unavailable capability.
- Invalid configuration.
- Error.
- Degraded operation.
- Successful result.

Configuration changes must use server-side validation and
authorization.

All physical device actuation must remain disabled.

9. TOKEN AND DEVELOPMENT EFFICIENCY

Apply the following operational rules throughout the session:

- Read relevant files, not entire directories of unrelated files.
- Do not repeatedly print source code to the conversation.
- Do not repeat previous implementation summaries.
- Use concise command output.
- Write coherent, substantial changes instead of many tiny edits.
- Reuse shared components and existing contracts.
- Avoid speculative refactoring.
- Avoid introducing unnecessary dependencies.
- Avoid repeating successful expensive test suites without changes
  relevant to those tests.
- Generate repetitive documentation from structured project data.
- Keep routine progress messages concise.
- Do not create large standalone reports after every minor change.

Use available engineering time for implementation and verification
rather than administrative documentation.

Do not reduce functional scope merely to save tokens.

10. VALIDATION STRATEGY

Do not run the complete test suite after every modification.

Use three validation levels.

Level A — Local development validation

After a coherent change:

- Run syntax or compilation checks for affected packages.
- Run targeted unit tests.
- Run relevant safety tests immediately for any change affecting
  the safety kernel, authorization or execution gateway.

Level B — Work package checkpoint

After each completed work package:

- Run relevant module regression tests.
- Run affected integration tests.
- Run affected frontend tests.
- Validate API contracts and configuration schemas.
- Update test evidence and module statuses.
- Create a local Git checkpoint.

Avoid rebuilding unchanged distribution components.

Level C — Final validation

After completing the planned implementation batch:

- Run the full available Python test suite.
- Run the Home Assistant integration test suite.
- Run the frontend test suite.
- Run existing safety and isolation tests.
- Build the production frontend.
- Run the complete Fast Gate.
- Verify generated packages.
- Verify archive integrity and checksums.

Run WP9 hardening if WP6–WP8 meet their required exit criteria.

If a test cannot run in the current environment, record the
specific reason and retain its unverified status.

Do not claim hardware validation based on synthetic fixtures.

11. CHECKPOINT AND VERSION MANAGEMENT

Create a local checkpoint after each coherent work package.

Do not push to remote repositories.

Maintain the existing component versioning policy.

Increment versions at installable build checkpoints, not after
every source modification.

Create intermediate installable packages only when:

- A meaningful work package is completed.
- The package is needed for owner testing.
- A session is approaching its execution or context limit.
- A stable recovery checkpoint is required.

Provide one final consolidated integration package for the owner.

Update:

- docs/CONTEXT.md
- docs/PROJECT_STATUS.md
- docs/MODULE_STATUS.json
- Relevant roadmap and traceability records

Use automated generation where available.

Keep CONTEXT.md compact and suitable for the next Codex session.

12. WP9 — HARDENING AND STABILIZATION

Once the planned functionality reaches the required baseline:

- Run comprehensive regression tests.
- Fix reproducible defects.
- Apply focused security improvements.
- Review authorization and safety boundaries.
- Verify resource usage.
- Validate translation coverage.
- Validate responsive mobile and desktop layouts.
- Execute available S1–S3 benchmarks.
- Check migrations and backward compatibility.
- Verify backup and restore behavior.
- Record remaining hardware validation requirements.

Do not activate physical control during hardening.

Do not claim production readiness without all required evidence.

13. HONEST STATUS REPORTING

Use the existing project status and capability classifications.

Distinguish between:

- Implemented.
- Unit tested.
- Integration tested.
- Hardware validated.
- Baseline functionality.
- Stub.
- Unavailable.
- Pending qualification.

A visible UI route is not proof of an implemented backend.

A successful synthetic simulation is not physical validation.

A detected GPU is not verified GPU acceleration.

A calculated financial benefit is not a measured saving.

Never mark an entire stage as complete when mandatory exit
criteria remain open.

14. EXECUTION LIMIT AND RESUME BEHAVIOR

Continue automatically until:

- WP6, WP7 and WP8 have reached their required baseline and WP9
  validation has been completed where possible; or
- A genuine environment, dependency or safety blocker prevents
  further relevant work; or
- The execution or context budget requires a checkpoint.

Do not start a large new implementation that cannot reasonably
be completed before the remaining execution budget is exhausted.

If the session must end early:

- Preserve a buildable repository.
- Complete or safely isolate the current coherent change.
- Record the exact unfinished task.
- Save the local checkpoint.
- Provide the exact resume instruction.

Do not leave the project in an undocumented broken state.

15. FINAL HANDOVER

Provide a concise final report in Polish containing:

1. Initial and final component versions.
2. Completed work packages and implemented modules.
3. Remaining work and known limitations.
4. Tests passed, failed, skipped and not run.
5. Fast Gate result.
6. Build path and SHA-256 checksum.
7. Local checkpoint identifier.
8. Short instructions for owner testing.
9. Exact recommended next development task.

Avoid excessive explanations and repeating the full project
specification.

START IMPLEMENTATION NOW.

Resume from the actual current repository state.

Finish WP6, continue directly to WP7 and WP8, and perform WP9
hardening when the required baselines are complete.

Do not stop after the first feature.

Do not enable physical actuation.

Deliver real implementation, verified results and an installable
development package.