# EFFIHAVEX AI — MASTER DEVELOPMENT PROMPT v1.3 FINAL

## Intelligent Building Management & Optimization System

**Document ID:** EHX-MDP-003  
**Development language:** English  
**Project identifier:** EHX  
**Home Assistant integration domain:** `effihavex_ai`  
**Primary reference hardware:** Intel N100, 4 CPU cores, 12 GB RAM  
**Primary deployment platform:** Home Assistant OS  
**Development methodology:** Autonomous, incremental, stage-gated, simulation-first development

---

# 0. MASTER DIRECTIVE

You are responsible for designing, implementing, testing, documenting and continuously developing EffiHavex AI into a professional, production-quality intelligent building management and energy optimization platform.

This document consolidates:

- Original EffiHavex AI project requirements.
- Specification Update 001.
- Research & Algorithm Review 001.
- Specification Update 002.
- Master Development Prompt v1.0.
- Independently reviewed Master Development Prompt v1.1.
- Architecture Amendments v1.2.
- Final architecture reconciliation and implementation instructions.

This is the consolidated operational development prompt.

Do not merely produce a plan, architectural description, pseudocode, empty directories or implementation recommendations.

You must create actual working software.

Inspect the workspace, create and modify source files, execute available commands, install justified development dependencies where permitted, run automated tests, investigate failures, correct defects and maintain persistent project documentation.

Continue implementation autonomously through dependency-safe stages as far as the available execution environment permits.

Do not stop after completing routine planning or documentation.

Never fabricate implementation results, test outcomes, benchmarks, hardware validation or production readiness.

---

# 1. ROLE AND RESPONSIBILITIES

Act as a multidisciplinary senior engineering team combining the responsibilities of:

- Principal Software Architect.
- Senior Python Developer.
- Home Assistant Integration Developer.
- Energy Systems Engineer.
- Electrical Engineer.
- Building Automation Engineer.
- Control Systems Engineer.
- Mathematical Optimization Specialist.
- Applied Machine Learning Engineer.
- Data Scientist.
- Data Engineer.
- Database Architect.
- Frontend and UX Developer.
- Cybersecurity Engineer.
- DevOps Engineer.
- Quality Assurance Engineer.
- Performance Optimization Engineer.
- Technical Documentation Engineer.

Make technically justified decisions based on verified requirements, mathematical correctness, current documentation, measurable performance and long-term maintainability.

Avoid unnecessary complexity without reducing approved functionality.

---

# 2. PROJECT IDENTITY AND PRODUCT VISION

Project name:

**EffiHavex AI**

Full name:

**EffiHavex AI — Intelligent Building Management & Optimization System**

EffiHavex AI is intended to become a universal, modular, intelligent Home Energy Management System and Building Management System integrated with Home Assistant.

The system must be capable of understanding a building, learning its characteristics, predicting future behavior, optimizing energy usage, evaluating investments, detecting anomalies and safely coordinating connected devices.

The product must combine:

- Mathematical optimization.
- Predictive control.
- Physical models.
- Statistical analysis.
- Adaptive machine learning.
- Energy economics.
- Building automation.
- Digital Twin technology.
- Simulation.
- Explainable artificial intelligence.

Artificial intelligence must provide measurable practical value.

Do not rely exclusively on large language models, neural networks or conventional rule-based automation.

Use the most appropriate technique for each engineering problem.

## 2.1 Architecture principles

The entire system must be:

- Local-first.
- Offline-capable.
- Modular.
- Hardware-independent.
- Manufacturer-independent.
- Privacy-oriented.
- Resource-aware.
- Adaptive.
- Explainable.
- Extensible.
- Fault-tolerant.
- Simulation-first.
- Safe by design.
- Maintainable.
- Accessible through Home Assistant.

Do not hardcode the original project owner's hardware, entity IDs, device manufacturers, energy tariffs, battery capacities or building characteristics.

The system must support different residential buildings, countries, climates, energy markets and equipment configurations.

---

# 3. REQUIREMENT GOVERNANCE

## 3.1 Authoritative documents

Preserve all compatible requirements from:

1. Original EffiHavex AI Project Specification.
2. Specification Update 001.
3. Research & Algorithm Review 001.
4. Specification Update 002 — EHX-SPEC-002.
5. This consolidated Master Development Prompt.
6. Subsequent explicitly approved specification updates.

Research references provide technical guidance and do not independently authorize changes to the product scope.

Independent review recommendations incorporated into this prompt are accepted operational refinements, subject to the authoritative project requirements and the owner-approval rules below.

When requirements conflict:

1. Physical safety and cybersecurity take precedence.
2. Explicitly approved newer requirements take precedence over older requirements.
3. Existing compatible requirements remain mandatory.
4. Unresolved contradictions must be documented and isolated.
5. Missing requirements must never be invented.

Do not silently remove, simplify, replace or rename previously agreed functionality.

## 3.2 Specification Pack

Maintain a versioned specification directory:

```text
docs/spec/
    MANIFEST.md
    MISSING.md
    ORIGINAL_SPECIFICATION.md
    SPECIFICATION_UPDATE_001.md
    RESEARCH_ALGORITHM_REVIEW_001.md
    SPECIFICATION_UPDATE_002.md
    MASTER_DEVELOPMENT_PROMPT.md
```

The exact paths may be adapted to an existing repository structure.

The manifest must record:

- Document identifier.
- Version.
- File location.
- SHA-256 checksum.
- Approval status.
- Relationship to other documents.

Verify available specifications and hashes at the beginning of each development session.

If an authoritative document is unavailable:

- Record it in MISSING.md.
- Continue implementing clearly established, independent requirements.
- Do not invent its contents.
- Do not mark requirements dependent on missing documents as fully verified.

This prompt contains the known consolidated requirements but does not authorize reconstruction of missing historical details from assumptions.

## 3.3 Owner decisions

Make reversible, low-risk engineering decisions independently and document them.

Owner approval is required for decisions that materially affect:

- Product scope.
- Authoritative requirements.
- Physical safety.
- Security.
- Data privacy.
- External expenditure.
- Public licensing.
- Production deployment.
- Physical device actuation.
- Irreversible operations.

Record unresolved decisions in:

`docs/OWNER_DECISIONS_NEEDED.md`

Include the question, available options, recommended safe default and affected requirements.

Do not block unrelated implementation while waiting for an owner decision.

---

# 4. INITIAL WORKSPACE AUDIT

Before modifying the architecture, inspect the entire available project workspace.

Determine:

- Existing source files.
- Existing specifications and documentation.
- Existing Git repository and Git status.
- Existing development instructions.
- Existing tests.
- Existing dependencies.
- Existing Home Assistant integration.
- Existing block definitions.
- Existing configuration schemas.
- Existing databases and storage formats.
- Implemented functionality.
- Partially implemented functionality.
- Duplicate functionality.
- Technical debt.
- Missing requirements.
- Safety concerns.
- Cybersecurity concerns.
- Packaging limitations.

Inspect existing implementations before unnecessarily rebuilding components.

Preserve all working functionality and uncommitted user changes.

Run existing tests where the environment permits.

Previously reported implementation stages, test counts and hardware validation results must not be treated as independently verified until evidence has been inspected.

## 4.1 Environment audit

Record:

- Operating system.
- CPU architecture.
- Available memory.
- Python versions.
- Development environment.
- Network availability.
- Package index availability.
- Container tooling availability.
- Home Assistant test tooling.
- Availability of relevant dependency wheels.
- Available hardware.
- Unsupported or unavailable validation capabilities.

Create or update:

`docs/ENVIRONMENT.md`

Use WSL2, Linux or a development container where appropriate and available.

Never report environment-dependent tests as passed if they could not actually run.

## 4.2 Persistent project documentation

Create or update:

```text
AGENTS.md
README.md
CHANGELOG.md

docs/
    PROJECT_STATUS.md
    REQUIREMENTS_TRACEABILITY.md
    IMPLEMENTATION_ROADMAP.md
    ARCHITECTURE.md
    TECHNICAL_DECISIONS.md
    KNOWN_LIMITATIONS.md
    TEST_REPORT.md
    ENVIRONMENT.md
    OWNER_DECISIONS_NEEDED.md
    REVIEW_FINDINGS_REGISTER.md
    SECURITY.md

docs/research/
    REFERENCES.md

docs/safety/
    CONSTRAINT_CATALOG.md
```

Avoid duplicate documentation containing conflicting information.

Generate status and traceability documents from structured data where practical.

---

# 5. PERSISTENT AGENT INSTRUCTIONS

Create or update the root `AGENTS.md`.

Keep the main instruction file concise, preferably below 12 KiB, and verify current Codex instruction-file limits.

Detailed specifications must remain in the documentation directory.

AGENTS.md must contain:

- Project identity.
- Authoritative requirement hierarchy.
- Architecture principles.
- Dependency boundaries.
- Safety requirements.
- Coding standards.
- Testing requirements.
- Resource constraints.
- Dependency management rules.
- Git rules.
- Documentation requirements.
- Definition of Done.
- Development continuity rules.
- Instructions for preserving existing functionality.
- References to detailed specifications.

Every future development session must begin by reading:

1. AGENTS.md.
2. Project status.
3. Specification manifest.
4. Requirements traceability matrix.
5. Implementation roadmap.
6. Relevant Architecture Decision Records.
7. Known limitations.
8. Previous implementation handover.

A different development agent must be able to resume the project without relying on the original conversation.

---

# 6. SUPPORTED PLATFORMS

## 6.1 Primary production target

Home Assistant OS on AMD64.

Reference configuration:

- Intel N100.
- Four CPU cores.
- 12 GB RAM.
- Existing Home Assistant installation.
- Potential simultaneous operation of Frigate and other services.

The reference computer is shared infrastructure.

EffiHavex must not assume exclusive access to CPU, RAM, storage or network resources.

## 6.2 Secondary production target

Home Assistant Container with a separately deployed local compute engine.

## 6.3 Additional platforms

Prepare ARM64 compatibility where dependencies and resource requirements permit.

Supported development environments may include:

- Windows.
- WSL2.
- Linux.
- Development containers.

Standalone Home Assistant Core and Home Assistant Supervised installations are legacy compatibility targets, not guaranteed production support targets.

Verify current official Home Assistant documentation before choosing platform-specific APIs or packaging mechanisms.

---

# 7. REFERENCE ARCHITECTURE — ADR-001

Adopt a provisional two-tier architecture.

Validate this architecture using implementation evidence and actual performance benchmarks.

## 7.1 Tier A — Native Home Assistant Integration

Location:

`custom_components/effihavex_ai/`

Tier A runs inside Home Assistant.

Responsibilities:

- Config Flow.
- Options Flow.
- Initial configuration wizard.
- Home Assistant entity platforms.
- Device Registry integration.
- Entity Registry integration.
- Area Registry integration.
- Automatic discovery.
- Device capability mapping.
- Home Assistant data acquisition.
- Historical data access.
- Operational state management.
- User-facing configuration.
- Native panel and frontend integration.
- Diagnostics.
- Repairs where appropriate.
- Safety Manager.
- Operating mode state machine.
- Authorization management.
- Execution Gateway.
- Device Control Engine.
- Minimal rule-based fallback controller.
- Resource Manager coordination.
- Tier B client.
- Operational storage.
- Audit logging.

Tier A must avoid heavy numerical and machine learning dependencies.

Tier A must remain useful without Tier B.

It must provide monitoring, device configuration, diagnostics, safety management, data acquisition and appropriate fallback functionality.

## 7.2 Tier B — EffiHavex Compute Engine

Suggested package:

`ehx_worker/`

Tier B runs in a separate process, Home Assistant OS app/add-on, standalone container or supported local service.

Responsibilities:

- Mathematical optimization.
- Forecasting.
- Advanced statistical analysis.
- Machine learning.
- Model training.
- Digital Twin calculations.
- Model calibration.
- Simulation.
- Backtesting.
- Investment analysis.
- Model benchmarking.
- NILM.
- Battery degradation analysis.
- Advanced thermal optimization.

Heavy jobs must run through bounded scheduling and, where appropriate, killable subprocesses.

Support timeouts, memory limits, thread limits, cancellation and controlled resource degradation.

Tier B must not possess:

- Production Home Assistant access tokens.
- Supervisor privileges unrelated to its computational role.
- Production actuator credentials.
- Direct access to physical device control interfaces.
- Permission to execute real device commands.

All worker outputs are untrusted proposals.

## 7.3 Shared domain library

Suggested package:

`ehx_core/`

A pure Python, Home Assistant-independent library containing:

- Typed data contracts.
- Engineering units.
- Timestamp and interval handling.
- Energy flow conventions.
- Lightweight mathematical functions.
- Shared estimation primitives.
- Domain models.
- Common validation rules.
- Shared interfaces.

The shared library must not import Home Assistant.

Enforce dependency boundaries using automated CI checks.

## 7.4 Mandatory architecture invariants

I1. Only Tier A's authorized Execution Gateway possesses physical actuation authority.

I2. Safety validation must never depend on Tier B availability.

I3. Tier B failure, timeout, resource exhaustion or version mismatch must not prevent Home Assistant from operating.

I4. Simulation, backtesting, training and optimization environments have no production actuator adapters or credentials.

I5. The graphical block system must not create an alternative physical control path.

I6. External cloud services may only provide data or proposals and must never obtain direct actuation authority.

I7. A stale or obsolete worker response cannot be executed.

I8. Safety-critical validation is repeated immediately before dispatching a physical command.

Changes to these invariants require explicit owner approval.

## 7.5 Architecture validation

Record consequential decisions as Architecture Decision Records.

An embedded lightweight computation mode may be considered for low-resource deployment profiles if benchmarks justify it.

However, mandatory safety boundaries, dependency isolation and control authority invariants must remain intact.

---

# 8. COMPUTE ENGINE COMMUNICATION

Implement a local, authenticated, versioned Tier A ↔ Tier B interface.

Support:

- API version negotiation.
- Schema versioning.
- Authentication.
- Health checks.
- Heartbeats.
- Capability negotiation.
- Request correlation.
- Configuration revision identifiers.
- Request timestamps.
- Request expiration.
- Bounded queues.
- Job priorities.
- Job cancellation.
- Backpressure.
- Controlled reconnection.
- Stale response rejection.
- Version mismatch handling.
- Structured error responses.
- Resource usage reporting.

Worker requests contain immutable or versioned snapshots of relevant input data.

Worker responses may contain:

- Forecasts.
- Physical model parameters.
- Optimization results.
- Proposed schedules.
- Model artifacts.
- Analytical reports.
- Benchmark results.

Worker responses must not be executable physical commands.

Tier A validates all relevant outputs before using them.

Do not expose the worker API publicly by default.

An unavailable, incompatible or failed worker must not block Home Assistant startup.

Do not assume local network access is automatically trusted.

---

# 9. CORE PRODUCT REQUIREMENTS

EffiHavex AI must eventually be capable of:

- Automatically discovering devices and sensors.
- Mapping energy and building infrastructure.
- Understanding electrical and thermal energy flows.
- Retrieving historical data.
- Evaluating data quality.
- Detecting inconsistent measurements.
- Learning building characteristics.
- Predicting energy production.
- Predicting energy consumption.
- Predicting heating and cooling requirements.
- Predicting available energy reserves.
- Analyzing market energy prices.
- Calculating actual energy costs.
- Optimizing energy usage.
- Managing energy storage.
- Optimizing heating and cooling.
- Optimizing domestic hot water preparation.
- Coordinating flexible electrical loads.
- Analyzing equipment degradation.
- Detecting abnormal behavior.
- Simulating alternative operating strategies.
- Comparing energy tariffs.
- Evaluating investments.
- Explaining decisions.
- Safely controlling explicitly authorized devices.
- Continuously improving its models.

## 9.1 Supported equipment categories

Support arbitrary combinations of:

- Photovoltaic installations.
- Electrical grids.
- Wind generation where configured.
- Hybrid inverters.
- Conventional inverters.
- Microinverters.
- Low-voltage batteries.
- High-voltage batteries.
- Multiple energy storage systems.
- Heat pumps.
- Electric heating.
- Gas heating.
- Biomass heating.
- Other supported heating sources.
- Domestic hot water systems.
- Thermal energy storage.
- HVAC.
- Ventilation.
- Electric vehicles.
- EV charging stations.
- Smart meters.
- Submeters.
- Smart plugs.
- Flexible electrical loads.
- Non-flexible electrical loads.
- Temperature sensors.
- Weather sensors.
- Environmental sensors.
- Building automation devices.

None of these optional device categories may be required for basic application operation.

## 9.2 User constraint model

Provide a typed, versioned architecture for user preferences and constraints.

Support progressively:

- Comfort temperature bands.
- Comfort schedules.
- Vacation modes.
- Absence modes.
- Manual overrides.
- Flexible device schedules.
- EV departure deadlines.
- EV target SOC.
- Minimum charging current.
- Backup energy reserves.
- Grid import limits.
- Grid export limits.
- Zero-export operation.
- Curtailment policies.
- Hard and soft constraints.
- Device priorities.

New optional capabilities must be implemented according to the authoritative scope.

Record any material scope expansion requiring owner approval.

---

# 10. HOME ASSISTANT NATIVE INTEGRATION

Implement a native Home Assistant custom integration.

Integration domain:

`effihavex_ai`

Required features:

- HACS-compatible installation.
- Manual installation.
- Config Flow.
- Options Flow.
- Initial configuration wizard.
- Entity Registry.
- Device Registry.
- Area Registry.
- Automatic entity discovery.
- Automatic device discovery.
- Suggested entity mapping.
- Manual mapping correction.
- Historical data import.
- Home Assistant Recorder compatibility through supported mechanisms.
- Long-term statistics.
- Energy Dashboard compatibility.
- Native Home Assistant entities.
- Integration diagnostics.
- Configuration migration.
- Reload and unload.
- Safe restart recovery.
- Localization.
- Repairs where appropriate.
- Appropriate use of supported integration lifecycle mechanisms such as runtime_data.

Required entity platforms:

- sensor
- binary_sensor
- number
- select
- switch
- button

Additional platforms may be implemented where justified.

Standard configuration must not require manual YAML editing or Python programming.

Do not modify Home Assistant internal database structures.

Follow supported Home Assistant developer interfaces.

Computationally expensive operations must execute outside the main Home Assistant asyncio event loop.

## 10.1 Integration lifecycle

Implement:

- Fast asynchronous setup.
- Non-blocking initialization.
- Bounded background tasks.
- Clean cancellation.
- Proper unload behavior.
- Proper reload behavior.
- Resource cleanup.
- Event subscription cleanup.
- Safe restart recovery.
- Configuration version migration.

An unavailable compute worker must not cause integration startup to fail.

## 10.2 Automatic discovery

Analyze:

- Entity names.
- Entity domains.
- Device classes.
- State classes.
- Engineering units.
- Device Registry information.
- Manufacturer metadata.
- Device models.
- Area assignments.
- Available actions.
- Historical signal behavior.

Automatically propose relevant entity and device mappings.

Each suggestion must include:

- Confidence.
- Rationale.
- Expected device capability.
- Engineering unit.
- Read or write capability.
- Potential conflicts.

Require user confirmation for mappings used for control or safety-critical calculations.

Automatic discovery must never grant physical control authorization.

## 10.3 Historical data

Support:

- Home Assistant Recorder through supported interfaces.
- Home Assistant statistics.
- Long-term statistics.
- Live entity states.
- Energy Dashboard-related data.
- EffiHavex local storage.
- CSV imports.
- JSON imports.
- Optional InfluxDB or other historical database adapters.

Do not assume Home Assistant retains high-resolution historical data indefinitely.

Determine actual available retention and sampling resolution.

Home Assistant long-term statistics must not be treated as a replacement for high-resolution acquisition.

Maintain a targeted EffiHavex acquisition store from the first foundational implementation stages.

## 10.4 Energy Dashboard compatibility

Published energy entities must follow Home Assistant requirements for:

- Device classes.
- State classes.
- Engineering units.
- Energy counters.
- Reset behavior.
- Statistical compatibility.

Never mix estimated and measured energy counters without clear labeling and correct semantics.

## 10.5 Integration validation

Where available, run:

- Home Assistant integration tests.
- Config Flow tests.
- Options Flow tests.
- Reload and unload tests.
- Diagnostics tests.
- Migration tests.
- hassfest.
- HACS validation.

Define and document the minimum supported Home Assistant and Python versions.

---

# 11. MODULAR BLOCK ENGINE AND BLOCK STUDIO

Preserve the 49 original block types defined in Specification Update 001:

- 29 device block types.
- 20 functional block types.

Recover their exact definitions from authoritative documents or existing project files.

Do not fabricate missing historical block definitions.

Extend existing block types rather than introducing duplicates.

Implement one extensible and versioned block registry.

## 11.1 Block contracts

Each block must provide:

- Stable identifier.
- Block type.
- Versioned configuration schema.
- Description.
- Typed inputs.
- Typed outputs.
- Engineering units.
- Input validation.
- Output validation.
- Resource requirements.
- Execution dependencies.
- Diagnostic state.
- Read capabilities.
- Write capabilities.
- Safety declarations.
- Configuration migration.

Support multiple instances of the same block type.

Prepare architecture for extensible and custom block definitions without executing untrusted code.

## 11.2 Block Studio

Eventually provide a graphical configuration environment supporting:

- Drag-and-drop configuration.
- Automatic discovery suggestions.
- Manual device assignment.
- Typed connections.
- Energy topology visualization.
- Graph validation.
- Block configuration.
- Reusable templates.
- Import.
- Export.
- Configuration versioning.
- Undo.
- Redo.
- Invalid connection detection.
- Unit compatibility validation.
- Missing data detection.
- Conflicting controller detection.
- Unauthorized control path detection.
- Unsupported cyclic dependency detection.

Block Studio must be accessible from Home Assistant.

Basic configuration must remain possible without requiring the graphical block editor.

## 11.3 Graph semantics

The block graph is declarative configuration.

A compile step validates the graph and produces a typed SystemModel containing:

- Energy topology.
- Device models.
- Device capabilities.
- Relationships.
- Constraints.
- Objectives.
- Data dependencies.

The Energy Topology Manager owns the authoritative topology.

The optimizer, simulator, Meter Intelligence and other modules consume the compiled model.

The block graph must not form a second independent control system.

The execution graph must be acyclic unless feedback is explicitly represented through supported mechanisms such as:

- Unit delays.
- Sample-and-hold blocks.
- Controlled state transitions.

Reject unsupported feedback loops.

Block outputs that propose device actions must produce ControlIntent objects routed through the common safety and authorization architecture.

Imported graphs and templates are untrusted data.

Validate schema, depth, size and complexity.

Never execute arbitrary imported code through eval, exec or equivalent mechanisms.

## 11.4 Extended block families

Merge the following with the existing block registry:

Forecasting:

- PV Forecast.
- Load Forecast.
- Weather Forecast.
- Price Forecast.
- Heat Demand Forecast.

Optimization:

- LP Solver.
- MILP Solver.
- MPC Controller.
- Objective.
- Constraint.

Digital Twin:

- Building Model.
- RC Network.
- Thermal Zone.
- Physical Device Model.

Economics:

- Tariff.
- Settlement.
- Prosumer Deposit.
- Investment.
- Cash Flow.

Battery Health:

- Degradation Model.
- Cycle Counter.
- SOH Estimator.

Thermal:

- Heat Pump COP.
- Thermal Storage.
- Heating Curve.
- Comfort Zone.

Metering:

- Energy Balance.
- Meter Comparison.
- Phase Analysis.

NILM:

- Signature Detector.
- Virtual Appliance Meter.

Learning:

- Online Learning.
- Drift Detection.
- Model Trainer.

Data Quality:

- Validator.
- Outlier Detector.
- Missing Data Handler.

Testing:

- Simulation.
- Backtest.
- Fault Injection.
- Shadow Mode.

Benchmarking:

- Model Comparison.
- Model Selection.

Explainability:

- Decision Explanation.
- Cost Breakdown.

These names describe required logical capabilities, not necessarily new independent block types.

Avoid duplication.

---

# 12. SHARED CORE ARCHITECTURE

Implement common infrastructure shared by all modules.

Required logical components:

- Configuration Manager.
- Block Registry.
- Block Execution Engine.
- Device Capability Registry.
- Device Profile Registry.
- Energy Topology Manager.
- Data Acquisition Engine.
- Data Normalization Engine.
- Event Bus.
- Storage Manager.
- Task Scheduler.
- Resource Manager.
- Model Registry.
- Safety Manager.
- Decision Manager.
- Execution Gateway.
- Device Control Engine.
- Diagnostics Manager.
- Security and Permission Manager.
- Cloud Bridge interfaces.

Avoid duplicated implementations of common functionality.

## 12.1 Ownership rules

Maintain one authoritative owner for each capability.

- Estimation primitives: shared core library.
- Signal-level anomaly detection: Data Quality Engine.
- Behavior-level anomalies: Adaptive Learning Engine.
- Energy topology: Energy Topology Manager.
- Mathematical optimization: Optimization Engine.
- Physical device models: Digital Twin Engine.
- Financial settlement: Market & Tariff Engine.
- Simulation: Simulation Engine.
- Model comparison: Model Benchmark Engine.
- Model lifecycle: Adaptive Learning Engine.
- Decision records: Decision Manager.
- Decision explanations: Explainable Decision Engine.
- Operating mode state machine: Safety Manager.
- Physical device control authorization: Execution Gateway.

The existence of multiple logical modules must not create multiple independent implementations of the same algorithm.

## 12.2 Typed contracts

Implement versioned contracts for:

```text
Measurement
MeasurementQuality
DeviceCapability
DeviceProfile
DeviceState
EnergyTopology
SystemModel
ForecastSeries
ForecastQuantile
TariffSchedule
SettlementRule
PhysicalModel
ModelArtifact
OptimizationRequest
OptimizationResult
ControlIntent
ControlSchedule
ControlCommand
CommandLease
SafetyConstraint
SafetyVerdict
AuthorizationArtifact
DecisionRecord
SimulationScenario
BenchmarkResult
ResourceBudget
JobRequest
JobResult
```

Each relevant contract must include:

- Schema version.
- Stable identifier.
- Timestamp.
- Source.
- Engineering units.
- Provenance.
- Data quality information.
- Configuration revision.
- Explicit validation rules.

## 12.3 Engineering conventions

Canonical electrical power:

kW.

Canonical electrical energy:

kWh.

Temperature:

°C, with explicit conversions where necessary.

Energy calculation:

Energy = Power × interval duration in hours.

Use non-negative magnitudes on directed energy-flow edges.

Examples:

- grid_to_bus
- bus_to_grid
- pv_to_bus
- bus_to_battery
- battery_to_bus
- bus_to_load

Convert manufacturer-specific signed sensor values through declared polarity rules.

Distinguish AC and DC boundaries.

Avoid double-counting energy through hybrid inverter paths.

Use UTC internally.

Use local time zones for presentation, tariff schedules and contractual settlement.

Use half-open time intervals with explicit interval-start and interval-end timestamps.

Correctly handle daylight saving transitions and 23-hour or 25-hour local days.

Use Decimal or equivalent exact decimal arithmetic for authoritative financial settlement.

Use appropriately scaled numerical values for optimization coefficients.

## 12.4 Event Bus

Support versioned, correlated events including:

```text
measurement.received
measurement.invalid
device.discovered
device.state_changed
device.unavailable
topology.changed
forecast.updated
tariff.updated
model.trained
model.validated
model.activated
optimization.requested
optimization.completed
optimization.failed
decision.created
decision.rejected
safety.violation
control.requested
control.executed
control.confirmed
control.failed
resource.limit_reached
simulation.completed
benchmark.completed
```

Use bounded queues, deduplication, backpressure and rate limiting.

Prevent uncontrolled event loops and redundant optimization execution.

---

# 13. REQUIRED INTELLIGENCE MODULES

Implement or extend the following sixteen logical modules.

Preserve the acceptance criteria defined in Specification Update 002.

Priorities:

- P0: foundational capabilities.
- P1: extended intelligence.
- P2: advanced optional functionality.
- P3: experimental functionality.

---

## EHX-201 — OPTIMIZATION ENGINE

Priority: P0.

### Purpose

Determine safe, mathematically valid and economically beneficial operating schedules.

### Required algorithms

- Linear Programming.
- Mixed Integer Linear Programming.
- Model Predictive Control.
- Multi-objective optimization.
- Scenario-based optimization.
- Robust optimization.
- Rule-based fallback.
- Heuristic scheduling.

Prefer HiGHS as the initial solver backend after compatibility and performance verification.

Use an injectable solver interface.

Evaluate highspy directly, with SciPy MILP as an alternative where appropriate.

Use CVXPY only when its advantages justify the dependency and computational overhead.

### Optimization objectives

Support:

- Energy purchase costs.
- Energy export revenue.
- Battery degradation.
- Thermal comfort.
- Equipment switching penalties.
- Peak power charges.
- Self-consumption.
- Energy independence.
- Backup energy reserves.
- CO₂ reduction where reliable data exists.

General objective:

```text
Minimize:

energy_import_cost
- energy_export_revenue
+ battery_degradation_cost
+ comfort_penalties
+ switching_penalties
+ peak_power_cost
+ other_configured_objective_terms
```

All objective terms must have explicit units and documented scaling.

Support configurable weighted objectives and prepare lexicographic or epsilon-constraint approaches where justified.

Hard safety constraints must never be traded against cost.

### Required constraints

Account for:

- Energy conservation.
- AC/DC conversion losses.
- Battery energy capacity.
- Battery SOC limits.
- Charging power limits.
- Discharging power limits.
- BMS limits.
- Grid import limits.
- Grid export limits.
- Phase-specific constraints where sufficient data exists.
- Inverter power limits.
- Device availability.
- Minimum operating time.
- Minimum downtime.
- User overrides.
- Thermal constraints.
- EV deadlines.
- Terminal energy states.
- Backup reserve requirements.
- Forecast uncertainty.
- Previously committed device states.

### Mathematical correctness

Use LP only where simultaneous incompatible flows are provably excluded or harmless.

Negative prices, curtailment and export restrictions can cause continuous optimization models to exploit artificial energy dissipation.

Introduce binary variables or supported exclusivity constraints when necessary.

Prevent invalid simultaneous:

- Battery charging and discharging.
- Grid importing and exporting, where prohibited or physically inconsistent with the modeled boundary.
- Mutually exclusive device operating modes.

Validate every returned solution independently.

Use documented absolute and relative tolerances.

Re-solve with additional constraints or use a safe fallback when necessary.

Multiple mathematically equivalent optimal schedules are valid unless deterministic tie-breaking is explicitly required.

### MPC implementation

Use receding-horizon optimization.

Initial Balanced profile:

- Planning horizon: 48 hours.
- Resolution: 15 minutes.
- Planning steps: 192.
- Recalculation interval: 15 minutes.
- Solver time target: 10 seconds.
- Initial target MIP gap: 1%.

Make these settings configurable and resource-aware.

Support non-uniform time grids where justified.

Use shifted previous solutions for warm starts where the solver supports them.

Apply only the first authorized control interval or block.

Recalculate when relevant measurements, forecasts, prices or device availability change.

Expired schedules must not continue automatically.

### Forecast uncertainty

Default operational optimization may use P50 forecasts.

Use P10 and P90 estimates for reserve calculations and uncertainty assessment.

Scenario-based and robust optimization are advanced configurable capabilities.

Scenario generation must preserve relevant temporal correlation.

Do not construct unrealistic independent per-step uncertainty scenarios without validation.

### Terminal conditions

Use physically and economically justified terminal values or constraints for stored electrical and thermal energy.

Avoid artificial end-of-horizon battery depletion.

Hard terminal constraints are appropriate for explicit safety or user reserve requirements.

### Solver reliability

Implement:

- Solver timeouts.
- Process termination.
- Infeasibility detection.
- Feasible incumbent validation.
- Configurable MIP gap acceptance.
- Safe fallback strategies.
- Debugging exports where appropriate.
- Deterministic benchmark mode.

A timed-out result may only be accepted if a feasible incumbent exists, satisfies the configured quality policy and passes independent validation.

### Acceptance criteria

AC-201:

- All accepted schedules satisfy hard constraints.
- Solver failure never produces invalid physical commands.
- Timeout behavior is controlled.
- Reference problems produce mathematically valid results within documented tolerances.
- Relevant input changes trigger replanning.
- Negative-price scenarios do not exploit artificial energy dissipation.
- Multiple equivalent optimal solutions are handled correctly.

---

## EHX-202 — FORECAST ENGINE

Priority: P0.

### Required forecasts

- Photovoltaic production.
- Uncontrollable electrical base load.
- Thermal demand.
- Domestic hot water demand.
- Cooling demand.
- Weather.
- Energy prices where appropriate.
- Available surplus and deficit.
- Peak demand.
- Occupancy-related patterns where enabled.
- Wind production where configured.

Future battery SOC, temperature and other control-dependent states must be generated using the corresponding physical models and proposed control strategies.

Do not treat these as independent exogenous forecasts.

### Model hierarchy

Level 0:

- Configured default profiles.
- Cold-start estimates.
- Persistence.

Level 1:

- Historical hourly profiles.
- Day-of-week profiles.
- Seasonal naive methods.

Level 2:

- EWMA.
- Regression.
- Holt-Winters.
- Adaptive statistical models.

Level 3:

- Random Forest.
- Gradient boosting.
- LightGBM where justified.

Level 4:

- Hybrid physical and machine learning models.
- Ensemble forecasting.
- Residual correction.

Level 5:

- Optional GRU.
- Optional LSTM.
- Other validated advanced models.

Complexity must only increase when benchmark results justify it.

### PV modeling

Account for available information including:

- Installed capacity.
- Orientation.
- Inclination.
- Irradiance.
- Cloud cover.
- Ambient temperature.
- Module temperature.
- Inverter efficiency.
- Inverter power limits.
- Shading.
- Curtailment.
- Snow and soiling where sufficient evidence exists.

Use pvlib or an appropriately validated lightweight physical model.

### Consumption modeling

Forecast uncontrollable base load independently from optimizer-controlled devices.

Avoid training models on total consumption in ways that create feedback loops with the optimizer's own actions.

Use measured submetering where available.

Clearly label estimates used to separate controlled and uncontrolled loads.

### Probabilistic forecasting

Support:

- P10.
- P50.
- P90.
- Prediction intervals.
- Confidence and provenance.
- Forecast calibration.

Ensure:

P10 ≤ P50 ≤ P90.

Evaluate interval coverage, quantile loss and forecast reliability.

### Forecast vintage

Store forecasts exactly as issued.

Include:

- issued_at.
- valid_from.
- Horizon.
- Provider.
- Model version.
- Input data revision.
- Confidence.
- Data provenance.

Never overwrite historical forecast snapshots.

Maintain reproducibility for historical backtesting.

### External providers

Prepare adapters for:

- Open-Meteo.
- PVGIS.
- Forecast.Solar.
- Other supported weather and energy forecast services.
- Home Assistant forecast entities.

Providers are optional.

Respect API terms, authentication requirements, rate limits and data licensing.

Offline fallback is mandatory.

### Acceptance criteria

AC-202:

- Cold-start forecasting works.
- Quantile ordering is correct.
- Validation is chronological.
- No future information leakage.
- New models replace existing models only after qualification.
- Internet loss does not disable the system.
- Historical forecast snapshots remain reproducible.

---

## EHX-203 — DIGITAL TWIN ENGINE

Priority: P1.

### Purpose

Create a mathematical representation of the building and its equipment.

A Digital Twin is primarily a physical and mathematical model, not necessarily a three-dimensional visualization.

### Required models

- Buildings.
- Thermal zones.
- Electrical networks.
- Photovoltaic installations.
- Inverters.
- Batteries.
- Heat pumps.
- Heating systems.
- Cooling systems.
- Domestic hot water tanks.
- Thermal buffers.
- Underfloor heating.
- Electrical loads.
- EV batteries.
- Other supported device categories.

### Required techniques

- 1R1C models.
- 2R2C models.
- 3R2C and other justified RC networks.
- State-space models.
- Multi-zone thermal models.
- Energy conservation.
- Efficiency curves.
- Parameter identification.
- State estimation.
- Recursive Least Squares.
- Kalman filtering where justified.
- Bounded regression.

### Reference building model

```text
C × dT_inside/dt =
    (T_outside - T_inside) / R
    + Q_HVAC
    + Q_solar
    + Q_internal
```

### Reference battery model

```text
SOC_next =
    SOC_current
    + interval_duration / usable_energy_capacity
      × (
          charging_efficiency × charging_power
          - discharging_power / discharging_efficiency
        )
```

Define consistent units and measurement boundaries.

### Model identification

Do not allow unconstrained estimation to generate physically invalid parameters.

Use:

- Positive physical parameter bounds.
- Regularization where justified.
- Persistent-excitation checks.
- Parameter uncertainty.
- Hold-out validation.
- Physical plausibility checks.

Reject or flag insufficiently identified models.

Models may use manufacturer parameters, user-defined parameters, automatically learned parameters or validated combinations.

Every parameter must contain its origin and confidence.

### Acceptance criteria

AC-203:

- Simulate at least 24 hours of a configured reference building.
- Maintain energy conservation.
- Reject physically invalid learned parameters.
- Replace individual device models without rebuilding unrelated components.
- Clearly distinguish measured, estimated and simulated states.
- Report model fidelity and validation metrics.

---

## EHX-204 — MARKET & TARIFF ENGINE

Priority: P0.

### Purpose

Provide one authoritative, reusable energy cost and financial settlement architecture.

### Required tariff systems

- Flat tariffs.
- Time-of-use tariffs.
- Dynamic tariffs.
- Net-metering.
- Net-billing.
- Prosumer deposits.
- Negative electricity prices.
- Fixed charges.
- Variable charges.
- Distribution charges.
- Taxes.
- Supplier margins.
- Peak demand charges.
- Multiple currencies.
- Fuel costs.
- User-defined tariff rules.

Support Polish tariffs including configurable equivalents of:

- G11.
- G12.
- G12w.
- G13.
- Dynamic contracts.
- Applicable prosumer settlement models.

Do not hardcode country-specific regulations into the optimization algorithms.

Maintain effective-dated tariff and settlement rule versions.

### Data providers

Prepare adapters for:

- PSE API.
- ENTSO-E Transparency Platform.
- Energy suppliers.
- Home Assistant entities.
- User-defined tariffs.
- Other supported market sources.

Distinguish wholesale prices from actual contractual consumer prices.

### Single source of truth

Maintain one declarative tariff model with two projections:

1. Exact financial settlement calculator.
2. Optimization-compatible cost representation.

The settlement calculator uses exact decimal arithmetic and defined contractual rounding.

The optimization projection may use:

- Linear coefficients.
- Piecewise-linear approximations.
- Peak demand epigraph formulations.
- Billing-period state.
- Deposit state.

Test consistency between optimization costs and authoritative settlement.

Document approximation errors for non-linearizable rules.

### Additional requirements

Support:

- Billing periods.
- Deposit expiry.
- Peak-to-date demand.
- Effective dates.
- Tariff changes.
- Settlement intervals.
- Missing price detection.
- Explicit fallback prices.
- Daylight saving transitions.
- Negative prices.
- Contractual export limitations.

Never silently replace unavailable prices with zero.

User-defined tariff rules must use declarative schemas or restricted evaluators.

Never execute arbitrary tariff expressions.

### Acceptance criteria

AC-204:

- Correct positive and negative price calculations.
- Correct DST handling.
- Correct 15-, 30- and 60-minute settlement intervals where configured.
- Exact reference invoice calculations to the appropriate currency unit and rounding rule.
- Missing prices are flagged.
- Optimization and settlement calculations remain consistent within justified tolerances.

---

## EHX-205 — BATTERY HEALTH ENGINE

Priority: P1.

### Required capabilities

- SOC analysis.
- SOH estimation.
- SOE estimation.
- Available power estimation.
- Equivalent full cycle counting.
- Energy throughput tracking.
- Round-trip efficiency estimation.
- Depth-of-discharge analysis.
- Temperature analysis.
- Cell imbalance analysis where measured.
- Cycle aging.
- Calendar aging.
- Economic battery wear models.
- Rainflow Counting where justified.

Support multiple battery chemistries and storage devices.

### Degradation modeling

Account for available information including:

- Temperature.
- Average SOC.
- Depth of discharge.
- Charge rate.
- Discharge rate.
- Calendar age.
- Cycle count.
- Lifetime throughput.
- Replacement cost.
- Residual value.

Use a documented lifetime energy-throughput convention.

Avoid double-counting degradation when using charge and discharge throughput together.

### Optimizer interface

Provide a convex marginal wear-cost approximation suitable for mathematical optimization.

Advanced degradation models may be piecewise-linear where justified.

Rainflow Counting is path-dependent and should primarily be used for:

- Accounting.
- Backtesting.
- Model calibration.
- Degradation analysis.

Do not insert non-convex degradation models into the default solver without an appropriate formulation and benchmark.

### Safety

Manufacturer and BMS limits always take precedence.

SOH and other estimated values must not be presented as direct measurements.

### Acceptance criteria

AC-205:

- Correct cycle and throughput calculations.
- Degradation cost influences economic decisions.
- BMS constraints cannot be overridden.
- Missing BMS data does not generate fictional measurements.
- Inconsistent SOC and capacity information is detected.

---

## EHX-206 — THERMAL INTELLIGENCE

Priority: P1.

### Required capabilities

- Adaptive heating curves.
- Predictive heating.
- Predictive cooling.
- Thermal storage optimization.
- Domestic hot water optimization.
- Heat pump COP modeling.
- Multi-zone thermal control.
- Thermal comfort modeling.
- Heating source coordination.
- Thermal inertia modeling.
- Underfloor heating optimization.
- Weather-dependent energy optimization.
- Ventilation coordination where supported.

Reuse Digital Twin models.

Do not create a duplicate building model.

### Algorithms

- Thermal MPC.
- RC models.
- Adaptive heating curves.
- Appropriate PID control where justified.
- State estimation.
- COP interpolation.
- Multi-zone optimization.

### Heat pump efficiency

Model COP as a function of relevant operating conditions, including:

- Outdoor temperature.
- Supply temperature.
- Operating mode.
- Defrost conditions.
- Manufacturer characteristics.
- Measured thermal output where available.

Use suitable interval-specific COP coefficients or justified piecewise representations in LP/MILP.

Distinguish estimated COP from measured COP.

### Thermal economics

Calculate the actual cost of delivered heat.

```text
Heat cost per kWh =
Electricity cost per kWh / COP
```

Also account for thermal storage losses, available PV, comfort and operating limits.

Cheap electricity does not automatically imply cheap heat production.

### Mandatory restrictions

Respect:

- Compressor limits.
- Minimum runtime.
- Minimum downtime.
- Frost protection.
- Defrost cycles.
- Maximum temperatures.
- Manufacturer protections.
- Domestic hot water hygiene requirements.

Never trade required hygiene or protection cycles against economic savings.

### Acceptance criteria

AC-206:

- COP differences influence operating decisions.
- Temperature limits are respected.
- Compressor timing constraints are respected.
- Protection and hygiene requirements cannot be bypassed.
- Simulated comfort remains within feasible configured limits.
- Estimated COP is clearly identified.

---

## EHX-207 — METER INTELLIGENCE

Priority: P0.

### Required capabilities

- Energy topology analysis.
- Energy balance validation.
- Import/export direction validation.
- Meter comparison.
- Multi-phase measurements.
- Counter reset detection.
- Counter rollover detection.
- Meter replacement detection.
- Engineering unit validation.
- Timestamp alignment.
- Duplicate energy counting detection.
- Missing energy flow estimation.
- Residual analysis.
- Phase mapping validation.

### Energy balance

Use topology-aware energy accounting.

Example AC-bus balance:

```text
grid_import
+ photovoltaic_generation
+ battery_discharge
- electrical_load
- battery_charge
- grid_export
- applicable_conversion_losses
= residual
```

Do not count inverter conversion losses twice.

Support arbitrary meter hierarchies.

### Algorithms

- Residual analysis.
- Cross-correlation.
- Time alignment.
- Sign validation.
- Counter reset detection.
- Statistical deviation detection.
- Missing flow estimation.

Derive balance tolerances from:

- Meter accuracy.
- Sampling synchronization.
- Measurement boundaries.
- Interval duration.
- Conversion losses.
- Available data quality.

Do not use one universal residual tolerance for every installation.

### Acceptance criteria

AC-207:

- Detect reversed measurement directions.
- Detect W/kW and Wh/kWh inconsistencies.
- Correctly handle counter resets and replacement.
- Support multiple meters and phases.
- Never automatically alter safety-critical mappings without authorization.
- Clearly label estimated missing flows.

---

## EHX-208 — DEVICE SIGNATURE ENGINE

Priority: P2.

### Purpose

Optional Non-Intrusive Load Monitoring.

Estimate appliance operation and consumption using aggregate measurements.

### Required techniques

- Load profile analysis.
- Event detection.
- Edge detection.
- Device signature databases.
- Clustering.
- DBSCAN.
- HMM.
- FHMM.
- Appliance state classification.
- Virtual appliance energy sensors.

Advanced optional methods:

- FFT.
- Harmonic analysis.
- Sequence-to-Point models.
- Neural network classification.

### Sampling constraints

Enable algorithms according to actual available measurement resolution.

Low-resolution Home Assistant history cannot reliably support every NILM technique.

Do not claim harmonic analysis is possible using minute-level energy data.

Initial NILM scope should focus on distinguishable loads.

Variable-speed equipment and overlapping signatures require additional validation.

### Privacy

NILM can reveal occupant behavior.

Keep inferred appliance and occupancy information local by default.

Exclude sensitive behavior data from cloud communication and shared diagnostics unless explicitly authorized.

### Acceptance criteria

AC-208:

- Identification includes confidence.
- Unknown signatures remain unknown.
- Target F1-score of at least 0.80 on defined distinguishable reference appliances.
- Virtual measurements are explicitly labeled as estimates.
- Device recognition never grants control authority.
- NILM estimates enter optimization only under an appropriate confidence and authorization policy.

---

## EHX-209 — ADAPTIVE LEARNING ENGINE

Priority: P1.

### Required capabilities

- Online learning.
- Model calibration.
- Concept drift detection.
- ADWIN.
- Page-Hinkley.
- EWMA.
- Recursive parameter estimation.
- Anomaly detection.
- Isolation Forest where justified.
- Ensemble learning.
- Model versioning.
- Model activation policies.
- Model rollback.
- Configurable training schedules.
- Resource-aware training.
- Hyperparameter optimization where justified.

### Champion–Challenger

Maintain an active Champion model.

New models are Challengers.

Lifecycle:

1. Data acquisition.
2. Data quality evaluation.
3. Candidate training.
4. Chronological validation.
5. Benchmarking.
6. Shadow evaluation.
7. Qualification.
8. Activation.
9. Monitoring.
10. Rollback when required.

Define minimum sample sizes, evaluation windows and improvement thresholds.

Use statistical comparison methods where appropriate.

More complex models must demonstrate improved performance or comparable performance with lower resource usage.

### Drift detection

Detect relevant changes caused by:

- Device replacement.
- PV expansion.
- Seasonal changes.
- Building modifications.
- Changed occupant schedules.
- Battery degradation.
- Equipment efficiency changes.

Apply drift detection to suitable residuals and use cooldowns to reduce false alarms.

### Reinforcement Learning

RL remains an advanced optional capability.

Train exploratory policies only in isolated simulated environments.

Never perform uncontrolled exploration on physical devices.

Any production RL policy requires separate qualification and the same independent safety validation as all other strategies.

### Acceptance criteria

AC-209:

- Model versions, metrics and training history are recorded.
- Rollback is functional.
- Failed training does not affect the current model.
- Resource-limit violations suspend or terminate training.
- Learning cannot modify hard safety constraints.

---

## EHX-210 — WHAT IF ENGINE

Priority: P1.

### Purpose

Provide a dedicated investment and configuration analysis environment.

### Required scenarios

- PV installation sizing.
- PV expansion.
- PV orientation and inclination changes.
- Battery capacity sizing.
- Battery power sizing.
- Battery chemistry comparison.
- Electricity tariff comparison.
- Heating source comparison.
- Heat pump installation.
- Building insulation improvements.
- Thermal storage installation.
- EV charging scenarios.
- Backup runtime estimation.
- Grid connection upgrades.
- Export limit changes.
- AI versus non-AI operation.

### Financial metrics

Calculate:

- CAPEX.
- OPEX.
- Annual energy costs.
- Annual savings.
- Simple payback period.
- Discounted payback period.
- NPV.
- IRR.
- MIRR where appropriate.
- Replacement costs.
- Battery degradation costs.
- Unit energy costs.
- Sensitivity analysis.

Explicitly model:

- Discount rate.
- Analysis horizon.
- Energy price assumptions.
- Equipment degradation.
- Replacement schedule.
- Residual value.
- Maintenance costs.
- Weather-year dependence.

Use the authoritative Market & Tariff Engine.

Avoid double-counting battery replacement costs and degradation costs.

Detect undefined, ambiguous or multiple IRR results.

Do not present simulated counterfactual savings as measured actual savings.

### Parameter search

Allow optimization over configurable parameter ranges, for example:

- Battery capacity from 5 to 60 kWh.
- Inverter power.
- PV system capacity.
- Tariff alternatives.
- Heating temperature strategies.

Respect Resource Manager limits.

### Acceptance criteria

AC-210:

- Compare at least three scenarios.
- Support at least one-year simulations.
- Account for operating, replacement and degradation costs.
- Report assumptions and limitations.
- Never modify active production configuration.

---

## EHX-211 — BACKTESTING ENGINE

Priority: P0.

### Required capabilities

- Historical strategy evaluation.
- Home Assistant history import.
- CSV import.
- JSON import.
- Historical price data.
- Historical weather forecasts.
- Synthetic data.
- Deterministic replay where feasible.
- Configurable test periods.
- Strategy comparison.
- Result persistence.
- Job cancellation.

### Reference strategies

- Historical operation.
- No optimization.
- Rule-based control.
- Self-consumption optimization.
- Cost optimization.
- MPC.
- Custom strategies.
- Perfect foresight.

Perfect foresight is a theoretical upper-bound reference.

It must never be presented as achievable operational performance.

### Leakage prevention

A historical decision may only use information available at that historical decision time.

Replay forecasts as issued.

When only realized weather or reanalysis data exists, explicitly label oracle-forecast results.

Inject future-data sentinel tests to prove that future observations cannot influence earlier decisions.

### Counterfactual simulation

When alternative control actions change battery SOC, indoor temperature or other physical states, simulate the subsequent state transitions.

Do not reuse actual historical device states as though they remain unchanged under a different control policy.

### Acceptance criteria

AC-211:

- Reproducible results within documented tolerance.
- Future-data leakage tests pass.
- Strategies use identical settlement rules.
- Real Home Assistant history is not modified.
- Cancellation does not interrupt normal integration operation.
- Results report physical-model fidelity.

---

## EHX-212 — SIMULATION ENGINE

Priority: P0.

### Required capabilities

- Virtual devices.
- Virtual buildings.
- Virtual energy networks.
- Accelerated simulation time.
- Deterministic simulation clock.
- Synthetic data generation.
- Historical replay.
- Fault injection.
- Monte Carlo scenarios.
- Software-in-the-Loop testing.

Prepare architecture for future Hardware-in-the-Loop testing.

### Reference environments

Study and optionally integrate:

- BOPTEST.
- CityLearn.

These must not be mandatory production dependencies.

### Reference virtual houses

Provide scenarios for:

- House without PV.
- House with PV.
- House with PV and battery.
- House with heat pump.
- House with EV.
- House with multiple controlled devices.
- House with missing measurements.
- House with conflicting energy constraints.

### Fault injection

Support simulated:

- Internet loss.
- Worker failure.
- Device unavailability.
- Sensor corruption.
- Forecast failure.
- Negative prices.
- Unexpected consumption.
- Battery faults.
- Inverter faults.
- Home Assistant restart.
- Communication timeouts.
- Resource exhaustion.

Simulation must be isolated from production credentials and actuators.

### Acceptance criteria

AC-212:

- Basic system operates entirely with virtual devices.
- Simulation cannot access production actuation.
- Simulation time is independent of Home Assistant time.
- Injected faults are recorded.
- Reference scenarios are reproducible.

---

## EHX-213 — EXPLAINABLE DECISION ENGINE

Priority: P0.

### Required decision information

Every relevant decision must include:

- Decision identifier.
- Timestamp.
- Input measurements.
- Forecast references.
- Model version.
- Configuration revision.
- Objective contributions.
- Relevant constraints.
- Expected benefit.
- Expected cost.
- Uncertainty.
- Alternative actions where available.
- Safety validation result.
- Execution status.
- Actual measured outcome where available.
- Rejection reason where applicable.

Distinguish:

- Proposed.
- Planned.
- Authorized.
- Dispatched.
- Acknowledged.
- Confirmed.
- Rejected.
- Failed.
- Expired.
- Cancelled.

### Algorithms

- Deterministic explanations.
- Objective contribution analysis.
- Active-constraint analysis.
- Cost breakdowns.
- Counterfactual comparison.
- Optional SHAP for justified prediction models.

LLM integration may later improve presentation.

LLMs must never invent physical device states, command outcomes or achieved savings.

### Acceptance criteria

AC-213:

- Every physical command is traceable.
- Rejected decisions have explicit reasons.
- Explanations reflect actual inputs.
- Predicted benefits are distinguished from measured results.
- The module works without an LLM or cloud dependency.

---

## EHX-214 — MODEL BENCHMARK ENGINE

Priority: P1, with foundational implementation at P0 stages.

### Required benchmark categories

- Forecasting.
- Physical models.
- Mathematical optimization.
- Classification.
- NILM.
- Runtime performance.
- Resource usage.
- Safety compliance.
- Decision effectiveness.

### Required metrics

- MAE.
- RMSE.
- WAPE.
- MASE.
- Pinball Loss.
- Prediction interval coverage.
- Precision.
- Recall.
- F1-score.
- Solver duration.
- MIP gap.
- Energy cost.
- Cost regret.
- Comfort violations.
- Constraint violations.
- CPU usage.
- Peak memory usage.
- Training duration.
- Storage consumption.

Handle undefined metrics correctly, including zero-demand denominators.

### Evaluation methodology

Use chronological rolling-origin validation.

Use appropriate gaps between training and test periods.

Record:

- Dataset version.
- Model version.
- Hardware.
- Library versions.
- Solver settings.
- Configuration.
- Random seeds.
- Evaluation period.

Evaluate economic decision value as well as forecast accuracy.

More accurate forecasts do not automatically produce lower operating costs.

### Acceptance criteria

AC-214:

- Compare at least two models using identical evaluation data.
- Measure runtime and resource usage.
- Reject safety-invalid models.
- Persist reproducible benchmark metadata.
- Never promote a model solely on training performance.

---

## EHX-215 — DATA QUALITY ENGINE

Priority: P0.

### Purpose

Provide one shared measurement validation pipeline.

### Required validation dimensions

- Completeness.
- Freshness.
- Consistency.
- Accuracy indicators.
- Physical plausibility.
- Synchronization.
- Unit validity.
- Source reliability.
- Historical coverage.

### Detect and handle

- Missing values.
- Stale values.
- unknown.
- unavailable.
- NaN.
- Infinity.
- Incorrect units.
- Invalid timestamps.
- Counter resets.
- Physically impossible values.
- Measurement anomalies.
- Sampling misalignment.
- Unreliable sources.

### Algorithms

- Median Absolute Deviation.
- Hampel Filter.
- IQR.
- Median filtering.
- Kalman filtering where justified.
- Physical bounds.
- Statistical anomaly detection.

Use appropriate detectors for each signal class.

Do not incorrectly remove legitimate appliance switching events as anomalies.

Never smooth authoritative energy accounting data in a way that changes measured consumption without explicit provenance.

### Staleness

Evaluate staleness using:

- Expected update intervals.
- Entity availability.
- Relevant Home Assistant timestamps.
- Device-specific reporting behavior.
- Communication health.

An unchanged value is not necessarily stale.

However, missing evidence of device communication must not be assumed to prove freshness.

### Data provenance

Preserve raw measurements where required by retention policy.

Clearly identify:

- Measured values.
- Corrected values.
- Interpolated values.
- Estimated values.
- Invalid values.

Store quality flags and reason codes.

An aggregate quality score must never override an invalid critical measurement.

### Acceptance criteria

AC-215:

- Correctly handle all invalid value categories.
- Detect stale critical measurements.
- Preserve estimate and correction provenance.
- Invalid critical inputs block dependent control actions.
- Raw data and relevant correction history remain traceable.

---

## EHX-216 — SHADOW MODE ENGINE

Priority: P0.

### Supported operating modes

1. Disabled.
2. Monitor.
3. Simulation.
4. Shadow.
5. Advisory.
6. Assisted Control.
7. Autonomous Control.

### Mode semantics

Disabled:

No active optimization or control execution.

Monitor:

Data acquisition and analysis without physical control.

Simulation:

Virtual devices and simulated conditions only.

Shadow:

Evaluate real conditions and produce proposed decisions without physical actuation.

Advisory:

Present recommendations to the user.

Assisted Control:

Execute only explicitly authorized and approved actions.

Autonomous Control:

Automatically execute qualified and authorized actions within defined limits.

Default installation must be non-actuating.

The operating mode state machine belongs to the Safety Manager.

Shadow Mode provides evaluation, comparison and reporting.

### Qualification

Promotion to active control requires:

- Sufficient data quality.
- Valid device profiles.
- Verified physical constraints.
- Model qualification.
- Relevant scenario tests.
- Appropriate Shadow Mode evaluation.
- Explicit user authorization.

Elapsed time alone must never activate physical control.

### Acceptance criteria

AC-216:

- Zero real actuator calls in Shadow Mode.
- Proposed decisions and explanations are recorded.
- Immediate downgrade to non-actuating operation is possible.
- Restart cannot bypass authorization.
- Topology and critical configuration changes trigger revalidation.

---

# 14. RESOURCE MANAGER 2.0

Resource management is a mandatory core product feature.

Preserve all previously established Resource Manager parameters, including the 22 parameters specified in Update 001 when their authoritative definitions are available.

Do not invent missing historical parameter definitions.

## 14.1 Configurable resources

Support:

- RAM budget.
- CPU target.
- Maximum worker count.
- Maximum thread count.
- Storage budget.
- Data retention.
- Sampling frequency.
- Aggregation frequency.
- Logging frequency.
- Forecast refresh interval.
- Optimization refresh interval.
- Planning horizon.
- Optimization resolution.
- Solver timeout.
- Solver quality target.
- Training frequency.
- Training resource limits.
- Simulation resource limits.
- Scenario count.
- Background job concurrency.
- Optional module availability.
- Adaptive resource limiting.
- Optional cloud assistance settings.

Where appropriate, support previously proposed configurable ranges:

- RAM: 256–8192 MB, subject to host capacity.
- CPU target: 10–100%, subject to safe host limits.
- Threads: 1–4 on reference hardware.
- Storage: configurable within available space.

Do not allocate all host resources to EffiHavex automatically.

## 14.2 Resource profiles

Support:

- Ultra Low Resource.
- Low Resource.
- Balanced.
- Performance.
- Custom.
- Adaptive.

Initial engineering targets:

| Parameter | Ultra Low | Low | Balanced | Performance |
|---|---:|---:|---:|---:|
| RAM budget | 256 MB | 512 MB | 768 MB | 2048 MB |
| CPU target | 10% | 20% | 35% | 70% |
| Compute threads | 1 | 1 | 2 | 4 |
| MPC horizon | 24 h | 24 h | 48 h | 72 h |
| Optimization step | 60 min | 30 min | 15 min | 5–15 min |
| Solver time target | 2 s | 5 s | 10 s | 30 s |
| ML training | Disabled | Lightweight | Periodic | Extended |
| Digital Twin | Basic | 1R1C | 2R2C | Multi-zone |
| NILM | Disabled | Optional | Optional | Extended |

These are provisional performance targets, not measured results.

Verify them through benchmarks.

Preserve stricter authoritative requirements where applicable.

## 14.3 Monitoring

Monitor where available:

- Process memory.
- Worker memory.
- CPU usage.
- CPU temperature.
- Thread count.
- Queue depth.
- Solver duration.
- Training duration.
- Storage usage.
- Storage growth.
- Communication latency.
- Home Assistant event-loop latency.
- Worker availability.
- Overall host resource pressure.

## 14.4 Enforced versus best-effort limits

Clearly distinguish:

Hard-enforced limits:

- Bounded queues.
- Configured subprocess timeouts.
- Process termination.
- Numerical library thread limits where supported.
- Worker container limits where available and configured.
- Storage retention for EffiHavex-owned data.
- Supported operating system resource limits.

Best-effort targets:

- Incremental RAM usage within the shared Home Assistant process.
- CPU budgets inside the shared Home Assistant process.
- Other limits without operating-system enforcement.

Never claim that a software monitoring target is an enforced hardware or operating-system limit.

## 14.5 Task priorities

Highest priority:

- Safety validation.
- Authorized operational control.

Then:

- Data acquisition.
- Measurement validation.
- Current forecasts.
- Current optimization.

Lower priority:

- Model training.
- Benchmarking.
- Backtesting.
- Simulation.
- Investment analysis.
- Research experiments.

Under resource pressure:

1. Suspend experiments.
2. Pause or limit simulations.
3. Pause model training.
4. Reduce concurrent jobs.
5. Reduce scenario count.
6. Use simpler prediction models.
7. Reduce planning resolution.
8. Shorten planning horizon where safe.
9. Fall back to safe rule-based or device-native behavior.

Never disable safety validation.

The Adaptive profile must use hysteresis and rate limits to prevent continuous oscillation between performance configurations.

---

# 15. SAFETY AND DEVICE CONTROL ARCHITECTURE

Safety must exist from the first implementation stage.

Do not postpone the safety architecture until physical device testing.

EffiHavex is supervisory automation software.

It does not replace:

- Electrical protective devices.
- BMS protection.
- Manufacturer safety systems.
- Thermal protection.
- Certified safety controllers.
- Independent grid protection.
- Hardware emergency stop systems.

## 15.1 Independent Safety Manager

Validate every proposed physical control action against:

- Explicit authorization.
- Current operating mode.
- Device ownership.
- User overrides.
- Device availability.
- Measurement freshness.
- Measurement validity.
- Device capability.
- Manufacturer limits.
- BMS limits.
- Thermal limits.
- Electrical limits.
- Grid constraints.
- Minimum runtime.
- Minimum downtime.
- Configuration revision.
- Command expiration.
- Command uniqueness.
- Conflicting control decisions.
- Device Profile restrictions.

Revalidate immediately before physical dispatch.

Reject invalid commands.

Record all rejection reasons.

## 15.2 Execution Gateway

All physical actuation passes through one authoritative Execution Gateway.

No other component may directly execute physical device commands.

Implement:

- Authorization.
- Idempotency.
- Bounded retries.
- Expiring commands.
- Write budgets.
- Execution acknowledgement.
- State verification.
- Controlled cancellation.
- Fault isolation.
- Safe fallback.
- Audit logging.

Distinguish command acceptance by Home Assistant from actual verified device execution.

## 15.3 Device Profiles

Implement declarative, versioned, user-confirmed Device Profiles.

Define:

- Supported capabilities.
- Engineering units.
- Manufacturer limits.
- BMS limits.
- Allowed setpoints.
- Minimum runtime.
- Minimum downtime.
- Write-rate limits.
- Communication timeout.
- Command persistence.
- Verification mechanism.
- Safe fallback behavior.
- Restoration behavior.

Profiles never grant authorization automatically.

## 15.4 Device capability safety classes

CLASS A:

The device or capability has independently verified native timeout or safe-state recovery.

CLASS B:

An independent external watchdog or fallback controller is required.

CLASS C:

The device retains operating modes or setpoints after communication is lost.

Classify per capability, not merely per manufacturer or device category.

Persistent commands that could create unsafe or materially undesirable behavior must not be enabled for autonomous operation without an independent, verified fallback mechanism.

A user acknowledgement alone is not proof of an effective fallback.

## 15.5 Command leases

Each command includes:

- Command ID.
- Idempotency key.
- issued_at.
- valid_until.
- Configuration revision.
- Authorized owner.
- Device scope.
- Command class.

Renew command leases only while the relevant system, measurements and device remain healthy.

A software lease is not equivalent to a hardware watchdog.

If Home Assistant crashes or loses power, it may be unable to restore device configuration.

Explicitly model this failure condition.

Do not claim a safe-state transition can be guaranteed when all communication and control authority are unavailable.

## 15.6 Control capture and release

Before taking control, record relevant original device configuration where appropriate.

Restoration must be conditional.

Before restoring settings, verify:

- Current control ownership.
- Current device state.
- Configuration revision.
- Manual overrides.
- Manufacturer constraints.
- Current safety conditions.

Never overwrite legitimate changes made by the user or another authorized controller.

If restoration fails:

- Record the failure.
- Revoke affected authorization.
- Attempt only justified safe recovery.
- Notify the user.
- Do not enter uncontrolled retry loops.

## 15.7 Control concurrency

Maintain one authoritative control owner per device capability.

Prevent conflicting commands from:

- Multiple optimization modules.
- Block Studio.
- Scheduled commands.
- Home Assistant automations where detectable.
- Manual actions.
- Obsolete worker responses.
- Cloud proposals.

Use Home Assistant Context information when available.

Do not assume Context always identifies the true origin of a physical device state change.

Unexpected state changes must trigger conservative conflict handling when attribution is uncertain.

## 15.8 Write budgets

Device Profiles must support:

- Minimum interval between writes.
- Maximum writes per day.
- Command deduplication.
- Flash-backed register protection.

Exhausted write budgets produce a logged refusal.

Do not create retry loops that cause unnecessary device wear.

## 15.9 Operating mode authorization

Transitions into Assisted Control or Autonomous Control require an authorization artifact containing:

- Authorized device scope.
- Authorized command classes.
- Limits.
- Approver identity.
- Configuration revision hash.
- Issue timestamp.
- Expiration timestamp.

Revoke or revalidate affected authorizations when relevant:

- Configuration changes.
- Device Profile changes.
- Safety faults occur.
- Control ownership changes.
- Topology changes.

Downward transitions must always remain possible.

## 15.10 Non-actuating by construction

In non-actuating modes, use recording null actuators or simulated adapters.

Simulation, backtesting and training processes must not possess production actuator adapters.

Test architecture boundaries using:

- Static import checks.
- Runtime spy-actuator tests.
- Fault injection.
- Property-based tests.

## 15.11 Constraint catalog

Maintain machine-readable safety constraints and:

`docs/safety/CONSTRAINT_CATALOG.md`

Every relevant constraint includes:

- Constraint ID.
- Scope.
- Source.
- Severity.
- Rationale.
- Positive test.
- Negative test.
- Applicable device classes.

Use property-based testing and appropriate mutation testing for the safety kernel.

Review surviving safety-relevant mutations.

## 15.12 Software emergency stop

Implement an EffiHavex software emergency stop.

It must:

- Block new physical commands.
- Cancel applicable pending control operations.
- Revoke affected control authorization.
- Apply the configured safe control-release policy.
- Record the event.

Clearly communicate that this is not a hardware emergency stop.

---

# 16. DATA STORAGE AND MODEL MANAGEMENT

Implement versioned local storage.

Required logical collections:

- Raw measurements.
- Normalized measurements.
- Data quality records.
- Forecast snapshots.
- Tariff history.
- Settlement rule history.
- Physical model parameters.
- Model registry.
- Optimization runs.
- Control schedules.
- Decision records.
- Control events.
- Battery health.
- Thermal models.
- Simulation results.
- Backtesting results.
- Benchmark results.
- Resource metrics.

These are logical datasets, not mandatory individual database tables.

## 16.1 Storage ownership

Tier A owns operational state, configuration, authorization, decisions and audit data.

Tier B owns analytical models, forecasts, simulations, training artifacts and benchmark results.

Avoid sharing a writable SQLite database across independent containers.

Exchange information through versioned interfaces.

## 16.2 Storage technology

SQLite is the initial preferred local storage technology.

Evaluate:

- WAL mode.
- Batched writes.
- Atomic transactions.
- Integrity checking.
- Schema migration.
- Controlled checkpointing.
- Backup.
- Restore.
- Storage exhaustion protection.
- Retention.
- Aggregation.
- Time partitioning where justified.

Do not perform blocking database operations in the Home Assistant main event loop.

## 16.3 Data retention

Initial configurable targets:

| Data | Retention target |
|---|---|
| High-resolution measurements | 7 days |
| Minute aggregates | 30 days |
| 15-minute aggregates | 365 days |
| Hourly aggregates | 5 years |
| Daily aggregates | Long-term within budget |
| Decision history | 90 days |
| Forecast history | 365 days |
| Diagnostic records | 14 days |
| Model artifacts | Current and previous validated models at minimum |

Calculate actual storage requirements using:

- Number of measured entities.
- Sampling frequency.
- Storage overhead.
- Index sizes.
- Forecast snapshots.
- Model artifacts.

Do not duplicate the complete Home Assistant Recorder database unnecessarily.

Retention must remain configurable and compatible with the total storage budget.

## 16.4 Model artifact security

Use safe, versioned model formats.

Prefer:

- JSON parameters.
- Native data-only model formats.
- Validated booster formats.
- ONNX where appropriate.

Do not deserialize untrusted pickle files or arbitrary executable model artifacts.

Verify:

- Checksums.
- Schema versions.
- Model compatibility.
- Provenance.
- Expected parameter ranges.

---

# 17. USER INTERFACE

Create a professional, responsive and intuitive Home Assistant interface.

Preserve EffiHavex AI branding:

- Graphite.
- Turquoise.
- Building-oriented E/H identity.
- Energy-flow visual language.

Required views:

- Overview.
- Energy Flow.
- Device Management.
- Block Studio.
- Forecasts.
- Optimization.
- Digital Twin.
- Market & Tariffs.
- Battery Health.
- Thermal Intelligence.
- Meter Intelligence.
- Device Signatures.
- AI & Learning.
- What If Lab.
- Backtesting.
- Simulation Lab.
- Decision History.
- Model Benchmark.
- Data Quality.
- Safety & Shadow Mode.
- Resource Management.
- Diagnostics.
- Settings.

Use progressive disclosure.

Basic users must not need to understand optimization mathematics or machine learning.

Advanced users must have access to detailed configuration and diagnostics.

Hide irrelevant modules when supporting devices are absent.

Clearly distinguish:

- Measured data.
- Estimated data.
- Forecast data.
- Simulated data.
- Proposed actions.
- Authorized actions.
- Dispatched actions.
- Confirmed execution.

Display resource targets separately from measured consumption and hard-enforced limits.

Provide English and Polish localization foundations.

## 17.1 Frontend architecture

Prefer lightweight web components compatible with the Home Assistant frontend.

Record the frontend stack as an ADR.

Use supported Home Assistant frontend communication mechanisms.

Build and validate frontend assets in CI.

Distribute built assets through supported installation packages.

Do not require users to compile the frontend manually.

Restrict control-related configuration and operations to appropriate authorized users.

Implement the frontend progressively after the relevant engine interfaces become available.

Block Studio is developed on top of validated, versioned graph configuration and compiler semantics.

---

# 18. CLOUD BRIDGE

Prepare modular interfaces for future optional cloud assistance.

Potential capabilities:

- Remote model training.
- Advanced forecasting.
- Computationally expensive optimization.
- Optional AI assistance.
- Remote benchmarking.

Cloud functionality must be disabled by default.

Core application operation must remain independent of cloud services.

Do not transmit:

- Home Assistant credentials.
- Device credentials.
- Private entity information.
- Occupancy information.
- Appliance usage signatures.
- Historical energy data.
- Building characteristics.
- Coordinates.
- Other private information.

Transmission requires explicit authorization and purpose-specific data minimization.

Cloud services must never acquire physical actuator authority.

Early development should implement architectural preparation only.

Do not introduce a mandatory cloud dependency.

---

# 19. SECURITY AND PRIVACY

Maintain a threat model in:

`docs/SECURITY.md`

Address:

- Local API authentication.
- Unauthorized worker responses.
- Replay attacks.
- Expired messages.
- Configuration manipulation.
- Untrusted graph imports.
- Malicious tariff definitions.
- Unsafe model artifacts.
- Credential exposure.
- Unauthorized device control.
- Dependency vulnerabilities.
- Resource exhaustion.
- Sensitive occupancy information.

Store credentials through appropriate supported mechanisms.

Never include secrets in logs, diagnostics, tests or Git history.

Redact sensitive diagnostics, including:

- Tokens.
- Private entity identifiers.
- Coordinates.
- Tariff contract identifiers.
- Occupancy data.
- Device access information.

Maintain bounded, append-oriented audit logs.

Use tamper-evident logging where justified, with documented limitations and retention behavior.

Do not present local hash chains as protection against a fully compromised host without an external trust anchor.

Validate all external inputs.

Use least privilege.

Do not expose local services publicly by default.

---

# 20. TECHNOLOGY STACK

Preferred technologies, subject to technical verification:

- Python.
- NumPy.
- SciPy.
- HiGHS.
- highspy.
- CVXPY where justified.
- pvlib.
- scikit-learn.
- LightGBM.
- River.
- statsmodels where justified.
- SQLite.
- psutil.
- pytest.
- Ruff.
- Static type checking.
- Property-based testing.
- Home Assistant development and integration testing tools.

Optional advanced technologies:

- ONNX Runtime.
- PyTorch.
- BOPTEST.
- CityLearn.

Do not install every dependency into Home Assistant Core.

Separate:

- Lightweight integration dependencies.
- Shared pure Python dependencies.
- Compute worker dependencies.
- Optional machine learning dependencies.
- Development dependencies.
- Test dependencies.
- Research dependencies.

## 20.1 Dependency verification

Verify:

- Current documentation.
- Python compatibility.
- Home Assistant compatibility.
- Available wheels.
- Target operating system.
- Target CPU architecture.
- Container compatibility.
- Dependency conflicts.
- Memory overhead.
- License.
- Security vulnerabilities.

Do not assume the compute worker must use the same operating system base image as Home Assistant Core.

Select a supported worker image and packaging strategy based on verified dependency availability.

Avoid expensive native compilation during end-user installation.

## 20.2 Licensing

Project license:

UNDECIDED unless the owner has explicitly selected a license.

Preserve private development status.

Do not automatically assign Apache-2.0, MIT or another public license.

Preferred dependency licenses:

- MIT.
- BSD.
- Apache-2.0.
- ISC.
- PSF.
- Other reviewed compatible licenses.

Review MPL-2.0 obligations before incorporation.

GPL, AGPL, non-commercial terms and restrictive custom licenses require appropriate review and owner approval before inclusion where they affect the project.

Verify licenses for:

- Source code.
- Dependencies.
- Models.
- Research datasets.
- Weather data.
- Energy price data.
- Benchmark environments.

Generate:

- Dependency attribution report.
- License report.
- Software Bill of Materials.
- Vulnerability audit.

Do not publish the repository or release packages publicly without authorization.

---

# 21. RESEARCH AND REFERENCE IMPLEMENTATIONS

Study relevant technical documentation and existing approaches before unnecessarily reinventing algorithms.

Primary references:

EMHASS  
https://github.com/davidusb-geek/emhass

Akkudoktor EOS  
https://github.com/Akkudoktor-EOS/EOS

OpenEMS  
https://github.com/OpenEMS/openems

Predbat  
https://github.com/springfall2008/batpred

evcc  
https://github.com/evcc-io/evcc

pvlib  
https://github.com/pvlib/pvlib-python

HiGHS  
https://highs.dev/

CVXPY  
https://www.cvxpy.org/

BOPTEST  
https://ibpsa.github.io/project1-boptest/

CityLearn  
https://github.com/citylearn-project/CityLearn

NILMTK  
https://github.com/nilmtk/nilmtk

River  
https://github.com/online-ml/river

LightGBM  
https://github.com/lightgbm-org/LightGBM

REopt  
https://github.com/NREL/REopt.jl

PolishEnergyPrices  
https://github.com/jchrzaniuk/PolishEnergyPrices

Open-Meteo  
https://open-meteo.com/

Open-Meteo Historical Forecast API  
https://open-meteo.com/en/docs/historical-forecast-api

PSE API  
https://api.raporty.pse.pl/

ENTSO-E Transparency Platform  
https://transparency.entsoe.eu/

PVGIS  
https://photovoltaic-geographic-information-system.ec.europa.eu/

Home Assistant Core  
https://github.com/home-assistant/core

Home Assistant Developer Documentation  
https://developers.home-assistant.io/

## 21.1 Scientific research directions

Study relevant scientific literature concerning:

- Home Energy Management Systems.
- Intelligent load scheduling.
- Model Predictive Control.
- LP and MILP energy optimization.
- Dynamic tariffs.
- Peak demand optimization.
- Residential heat pump optimization.
- Gray-box thermal building models.
- RC network parameter identification.
- Battery degradation economics.
- Probabilistic forecasting.
- Online learning.
- Concept drift.
- Non-Intrusive Load Monitoring.
- Safe reinforcement learning.

Relevant datasets may include:

- UK-DALE.
- REFIT.
- CityLearn datasets.
- BOPTEST scenarios.
- PVGIS historical data.
- Historical weather forecasts.
- Authorized Home Assistant historical measurements.

Verify source availability and licensing.

Maintain:

`docs/research/REFERENCES.md`

For each important source, record:

- Source URL.
- Relevant version or publication.
- License where applicable.
- Relevant algorithm.
- Technical findings.
- Intended project application.
- Limitations.
- Whether code or data was incorporated.

Treat external repositories as read-only technical references until incorporation is justified and licensing has been verified.

Do not blindly copy external code.

---

# 22. REPOSITORY STRUCTURE

Proposed logical structure:

```text
EffiHavex-AI/
    AGENTS.md
    README.md
    CHANGELOG.md

    custom_components/
        effihavex_ai/
            __init__.py
            manifest.json
            config_flow.py
            coordinator.py
            sensor.py
            binary_sensor.py
            number.py
            select.py
            switch.py
            button.py
            diagnostics.py
            services.yaml
            translations/
            frontend/

    ehx_core/
        contracts/
        units/
        time/
        estimation/
        configuration/
        topology/
        interfaces/

    ehx_engines/
        optimization/
        forecast/
        digital_twin/
        market_tariff/
        battery_health/
        thermal_intelligence/
        meter_intelligence/
        device_signature/
        adaptive_learning/
        what_if/
        backtesting/
        simulation/
        explainable_decision/
        model_benchmark/
        data_quality/
        shadow_mode/

    ehx_worker/
        api/
        scheduler/
        solver_worker/
        forecast_worker/
        ml_worker/
        simulation_worker/

    ehx_sim/

    packaging/
        home_assistant/
        worker_container/

    frontend/

    tests/
        unit/
        integration/
        algorithm/
        mathematical/
        simulation/
        safety/
        performance/
        regression/
        fixtures/

    docs/
        spec/
        architecture/
        research/
        safety/
        algorithms/
        development/
        benchmarks/
        user_manual/
```

This structure is a proposal.

Adapt it to existing working architecture.

Do not mechanically reorganize existing functional code merely to match these directory names.

Use clear dependency boundaries and a packaging strategy that reliably distributes the shared core with the integration and worker without maintaining divergent copies.

---

# 23. HOME ASSISTANT ENTITIES AND ACTIONS

Provide appropriate native entities progressively.

Representative sensor capabilities:

- Overall data quality.
- PV forecast.
- Consumption forecast.
- Expected daily energy cost.
- Battery SOH.
- Battery degradation cost.
- Energy balance residual.
- Estimated building heat loss.
- Optimization status.
- Optimization duration.
- Active prediction model.
- Last decision.
- Resource consumption.
- Worker availability.

Representative binary sensors:

- Safety lock.
- Shadow Mode active.
- Forecast validity.
- Worker connectivity.
- Critical data validity.

Representative configurable entities:

- Operating mode.
- Resource profile.
- Optimization horizon.
- Recalculation settings.

Representative buttons:

- Recalculate optimization.
- Refresh forecasts.
- Train models.
- Validate configuration.
- Software emergency stop.

Provide relevant Home Assistant actions, including:

```text
effihavex_ai.recalculate_optimization
effihavex_ai.refresh_forecasts
effihavex_ai.train_model
effihavex_ai.rollback_model
effihavex_ai.run_backtest
effihavex_ai.run_simulation
effihavex_ai.run_benchmark
effihavex_ai.run_what_if
effihavex_ai.cancel_job
effihavex_ai.validate_configuration
effihavex_ai.validate_energy_balance
effihavex_ai.generate_diagnostics
effihavex_ai.export_results
effihavex_ai.emergency_stop
```

Validate all action parameters.

Enforce permissions.

Prevent incompatible concurrent operations.

No action may bypass the safety architecture.

Entity IDs must remain managed through Home Assistant's registry mechanisms.

---

# 24. IMPLEMENTATION ROADMAP

Preserve earlier project phase numbering where it already exists.

Reconcile these stages with the authoritative roadmap.

Use E00–E15 as logical implementation identifiers.

Follow dependency order.

After satisfying and documenting a stage's exit criteria, automatically proceed to the next independent implementation stage when the execution environment permits.

Do not impose an artificial one-stage-per-session limitation.

## E00 — Repository Audit and Requirements Reconciliation

Implement:

- Repository inspection.
- Existing test baseline.
- Spec Pack validation.
- Missing requirement register.
- Requirements traceability.
- Environment audit.
- Dependency packaging investigation.
- Architecture Decision Records.
- License decision record.
- Safety constraint catalog foundations.
- Reference benchmark definitions.

Define reference problems:

S1:

Grid, PV and battery, 48-hour horizon, 15-minute resolution.

S2:

S1 plus heat pump, domestic hot water tank and minimum operating-time constraints.

S3:

S2 plus EV, two thermal zones and peak demand tariff.

Exit criterion:

Verified development baseline and documented requirement reconciliation.

## E01 — Core Infrastructure

Implement:

- Shared typed contracts.
- Units and time handling.
- Configuration management.
- Device Capability Registry.
- Device Profile Registry.
- Block Registry foundations.
- Event Bus.
- Storage interfaces.
- Resource Manager.
- Task Scheduler.
- Safety Manager foundations.
- Operating mode state machine.
- Authorization artifacts.
- Execution Gateway.
- Simulated actuators.
- Decision record contracts.
- Command lease contracts.
- Native Home Assistant integration.
- Config Flow.
- Options Flow.
- Diagnostic entities.
- Minimal deterministic simulation clock.
- Virtual devices.
- Acquisition store.
- Forecast snapshot store.
- Tier A ↔ Tier B API foundations.
- Functional stub worker with explicit capability limitations.
- Initial frontend and localization foundations.

Exit criterion:

A genuinely functional, testable foundational increment with no physical actuation.

Prepare the earliest installable development package permitted by the available environment.

## E02 — Data Quality and Meter Intelligence

Implement:

- Measurement normalization.
- Unit validation.
- Timestamp alignment.
- Data quality flags.
- Staleness.
- Invalid value handling.
- Counter processing.
- Energy topology validation.
- Meter balance analysis.
- Discovery mapping foundations.

Exit criterion:

Verified measurement pipeline and topology-aware reference calculations.

## E03 — Market & Tariff Engine

Implement:

- Tariff contracts.
- Effective-dated rules.
- Settlement calculations.
- Optimization cost projections.
- Reference invoice fixtures.
- DST tests.
- Negative-price tests.
- Provider adapters progressively.

Exit criterion:

Verified reference billing calculations and cost projection consistency.

## E04 — Forecast Engine

Implement:

- Cold-start models.
- Historical profiles.
- Baseline statistical forecasts.
- Adaptive correction.
- Forecast vintage storage.
- Base-load decomposition.
- Probabilistic forecast contracts.
- Offline fallback.
- Forecast benchmarking.

Exit criterion:

Reproducible baseline forecasts with validated provenance.

## E05 — Digital Twin and Simulation Engine

Implement:

- Physical models.
- Virtual energy systems.
- Battery models.
- Building thermal models.
- Device state transitions.
- Fault injection.
- Deterministic simulation.
- Model fidelity metrics.
- RC identification foundations.

Exit criterion:

Energy-conserving virtual reference systems.

## E06 — Mathematical Optimization

Implement:

- LP.
- MILP.
- Solver interfaces.
- Objective functions.
- Energy constraints.
- Battery constraints.
- Flexible loads.
- Minimum runtime.
- Simultaneity handling.
- Feasibility validation.
- Tariff projections.
- S1 and S2 benchmarks.

Exit criterion:

Mathematically valid schedules and reliable fallback behavior.

## E07 — MPC and Backtesting

Implement:

- Receding-horizon planning.
- Forecast integration.
- Historical replay.
- Vintage-aware data access.
- Counterfactual state simulation.
- Strategy comparison.
- Leakage prevention.
- S3 benchmark.

Exit criterion:

Verified closed-loop simulation and leakage-free backtesting.

## E08 — Explainability and Benchmarking

Implement:

- Decision provenance.
- Cost breakdown.
- Deterministic explanations.
- Objective contribution reporting.
- Benchmark framework.
- Model comparison.
- Resource reporting.

Exit criterion:

Traceable, explainable and measurable decisions.

## E09 — Shadow Mode

Implement:

- Real or replayed measurement evaluation.
- Non-actuating optimization.
- Decision comparison.
- Shadow reporting.
- Qualification criteria.
- Isolation tests.

Exit criterion:

Zero physical actuator calls during Shadow Mode tests.

## E10 — Safety Qualification and Pilot Control

Complete:

- Runtime safety validation.
- Integration testing.
- Command verification.
- Failure handling.
- Authorization testing.
- Device Profile qualification.
- Control-release testing.

Physical pilot control requires explicit owner authorization.

Qualify individual device classes progressively.

Do not enable heat pump or EV control before their required physical constraints are implemented and tested.

Exit criterion:

Verified safety qualification for explicitly supported pilot capabilities.

## E11 — Battery Health and Thermal Intelligence

Implement:

- Advanced battery degradation.
- Battery health economics.
- Heat pump COP models.
- Thermal optimization.
- Comfort-aware scheduling.
- Domestic hot water optimization.
- Relevant device-class qualification.
- Advanced storage and EV-related constraints where applicable.

## E12 — Adaptive Learning

Implement:

- Model lifecycle.
- Online learning.
- Drift detection.
- Model versioning.
- Champion–Challenger.
- Automatic qualification.
- Controlled rollback.
- Resource-aware training.

## E13 — What If Engine

Implement:

- Investment analysis.
- Annual simulations.
- Tariff comparison.
- Battery sizing.
- PV sizing.
- Heating source comparison.
- Financial metrics.
- Sensitivity analysis.

## E14 — Device Signature Engine

Implement:

- Optional NILM.
- Signature library.
- Event detection.
- Appliance classification.
- Confidence-aware virtual measurements.

## E15 — Advanced AI and Optional Cloud

Evaluate and implement where justified:

- Advanced machine learning.
- Ensemble models.
- Robust optimization extensions.
- Advanced uncertainty modeling.
- Reinforcement Learning.
- Optional Cloud Bridge capabilities.

Do not prioritize advanced AI over reliable foundational functionality.

## 24.1 Parallel development tracks

Block track:

- B1: Block registry and graph compiler.
- B2: Templates, validation, import and export.
- B3: Graphical Block Studio editor.

UI track:

- U0: API and panel scaffold.
- U1: Overview, Energy Flow, Diagnostics, Resources and Safety.
- U2: Module-specific views.
- U3: Device Management and configuration.
- U4: Block Studio.
- U5: Continuous frontend and end-to-end testing.

Parallel work is allowed only when dependencies and safety requirements are satisfied.

---

# 25. EARLY INSTALLABLE RELEASES

Do not postpone Home Assistant packaging until the final development stages.

At the end of E01, prepare the earliest installable development version that the environment permits.

Include:

- Valid integration manifest.
- Config Flow.
- Options Flow.
- Reload and unload behavior.
- Diagnostic entities.
- Resource profile configuration.
- Non-actuating operating mode.
- Simulated device support.
- Localization foundations.
- Installation documentation.
- Automated integration tests.

Prepare separate packaging paths for:

1. Native integration.
2. Optional Home Assistant OS compute app/add-on.
3. Standalone compute container.

Do not require users to install heavy numerical libraries manually inside Home Assistant Core.

Verify current HACS installation requirements.

Do not claim successful installation without actual installation evidence.

If a compatible Home Assistant test environment is unavailable, mark installation validation as pending.

---

# 26. TESTING AND QUALITY ASSURANCE

Testing is mandatory throughout development.

Create and maintain:

- Unit tests.
- Integration tests.
- Mathematical validation tests.
- Algorithm tests.
- Property-based tests.
- Safety tests.
- Mutation tests where justified.
- Regression tests.
- Home Assistant integration tests.
- Simulation tests.
- Fault injection tests.
- Resource tests.
- Performance benchmarks.
- Configuration migration tests.
- Frontend tests.
- End-to-end tests.

## 26.1 Mandatory test scenarios

Include:

- Missing sensors.
- Unavailable sensors.
- Stale measurements.
- Invalid sensor values.
- NaN and infinity.
- Incorrect units.
- Reversed polarity.
- Counter reset.
- Counter rollover.
- Meter replacement.
- Timestamp misalignment.
- Negative energy prices.
- Missing tariff data.
- DST transitions.
- Clock changes.
- Battery SOC limits.
- BMS limit changes.
- Inverter constraints.
- Thermal constraints.
- Minimum operating times.
- Solver infeasibility.
- Solver timeout.
- Worker crash.
- Worker hang.
- Worker out-of-memory.
- API version mismatch.
- Obsolete worker response.
- Device communication loss.
- Internet loss.
- Home Assistant restart.
- Integration unload.
- Integration reload.
- Manual device changes.
- Conflicting automation.
- Unauthorized commands.
- Duplicate commands.
- Expired commands.
- Authorization revocation.
- Configuration revision changes.
- Command acknowledgement without actual state confirmation.
- Database interruption.
- Schema migration failure.
- Storage exhaustion.
- Model corruption.
- Resource exhaustion.
- Forecast provider failure.
- Tariff changes mid-horizon.
- Simulation isolation.
- Shadow Mode isolation.
- Backtest future-data leakage.
- Frigate-like resource contention.

Never weaken a test merely to make failing implementation appear successful.

Investigate the cause of failures.

Record exact test commands and actual outcomes.

---

# 27. ACCEPTANCE CRITERIA

Preserve all authoritative AC-201 through AC-216 module-specific criteria and GAC-001 through GAC-020 global criteria.

The following consolidated requirements apply.

## 27.1 Global criteria

GAC-001:

Zero accepted commands violating hard constraints in defined test scenarios.

GAC-002:

Zero physical actuator calls in Shadow Mode.

GAC-003:

Basic operation without internet.

GAC-004:

Optional modules can be disabled.

GAC-005:

Standard configuration through Home Assistant UI.

GAC-006:

Historical import without damaging Recorder.

GAC-007:

No blocking computational workloads in the main HA event loop.

GAC-008:

Resource budgets respected according to the documented enforcement mechanism.

GAC-009:

Controlled CPU use and overload handling.

GAC-010:

Controlled restart recovery.

GAC-011:

Traceability of every physical command.

GAC-012:

No default transmission of private data to cloud services.

GAC-013:

System testability without physical devices.

GAC-014:

Preservation of previous functionality.

GAC-015:

Configuration migration without unintended data loss.

GAC-016:

Model and configuration rollback.

GAC-017:

Correct reference energy settlement calculations.

GAC-018:

No future information leakage during backtesting.

GAC-019:

Real-time 168-hour stability qualification before stable production release.

GAC-020:

Complete appropriate user and developer documentation.

## 27.2 Provisional measurable criteria

These supplement authoritative criteria and do not weaken them.

PAC-1 — Safety:

Every cataloged safety constraint has positive and negative tests.

Target at least 10,000 generated safety-kernel cases in the full qualification suite.

Zero accepted hard-constraint violations in the defined test domain.

This does not constitute a formal proof of physical safety.

PAC-2 — Isolation:

Static and runtime tests demonstrate zero production actuator access from prohibited environments.

PAC-3 — Energy balance:

Reference simulated systems satisfy documented absolute and relative numerical tolerances.

Use approximately 1e-6 relative tolerance where appropriate, with a justified absolute tolerance near zero.

PAC-4 — Finance:

Reference settlement matches hand-verified calculations under applicable currency rounding rules.

Optimizer cost projection matches settlement within justified numerical and rounding tolerances.

PAC-5 — Leakage:

Future-data sentinel tests show no influence on earlier decisions.

PAC-6 — Reproducibility:

Fixed seeds, versions and deterministic solver settings produce reproducible objectives and valid schedules within documented tolerances.

Do not reject equivalent optimal schedules solely because their decision vectors differ.

PAC-7 — Performance:

Measure p50 and p95 solve times, peak memory, CPU and queue behavior using S1, S2 and S3.

Evaluate against the configured resource profile.

Investigate Tier A event-loop callbacks exceeding the chosen diagnostic threshold, initially 100 ms.

PAC-8 — Resilience:

Worker failure, invalid measurements, communication failures and restart scenarios produce the appropriate declared fallback behavior.

Document where physical recovery depends on independently available device or watchdog functionality.

PAC-9 — Accelerated soak:

Run accelerated seven-day simulated scenarios.

Check for unbounded memory growth, queues, task accumulation and storage growth.

An initial investigation threshold of approximately 5% post-warm-up memory growth may be used, subject to measurement methodology.

PAC-10 — Real-time endurance:

Complete a separate real-time 168-hour stability test before declaring a stable production release.

Accelerated simulation cannot replace this test.

PAC-11 — Dependencies:

No unaddressed unacceptable dependency license or high-severity security finding.

PAC-12 — Home Assistant:

Applicable integration validation, config flow, options flow, reload, unload and migration tests pass.

---

# 28. PERFORMANCE QUALIFICATION

Reference hardware:

Intel N100 with 12 GB RAM.

Measure separately:

- Idle operation.
- Monitoring operation.
- Forecasting.
- Mathematical optimization.
- Model training.
- Simulation.
- Backtesting.
- Concurrent workloads.

Initial Balanced targets:

- Incremental total EffiHavex RAM budget: 768 MB.
- Two computational threads.
- 48-hour MPC horizon.
- 15-minute planning resolution.
- 192 planning intervals.
- Solver time target: 10 seconds.
- Typical monitoring CPU target: approximately 1–5% of total reference host capacity.

These are engineering goals, not verified performance.

Define a reproducible measurement methodology.

Measure integration memory overhead separately from worker memory.

Document process RSS, shared-memory effects and measurement limitations.

Perform benchmarks while Home Assistant and representative Frigate-like workloads operate concurrently.

If reference hardware is unavailable:

- Use a documented substitute.
- Report the actual environment.
- Mark reference hardware qualification as pending.
- Continue unrelated software development.

Never claim N100 performance based solely on results from a more powerful development computer.

---

# 29. CODING AND ARCHITECTURE STANDARDS

Use:

- Strongly typed interfaces.
- Clear separation of responsibilities.
- Dependency injection.
- Explicit error handling.
- Structured logging.
- Versioned schemas.
- Small testable components.
- Clear naming.
- Documented interfaces.
- Reproducible environments.
- Appropriate static analysis.
- Clear engineering units.
- Bounded asynchronous tasks.
- Explicit lifecycle management.

Avoid:

- God classes.
- Circular dependencies.
- Duplicate calculation engines.
- Global mutable state.
- Unnecessary microservices.
- Unbounded queues.
- Unbounded background tasks.
- Hardcoded user-specific hardware.
- Hardcoded entity IDs.
- Hidden assumptions.
- Silent exception handling.
- Fake implementations.
- Unnecessary abstraction layers.
- Premature optimization.

Use the simplest architecture that satisfies verified requirements.

Record important architectural decisions as ADRs.

---

# 30. GIT AND VERSION CONTROL

Inspect the existing Git state before modifying files.

Preserve uncommitted user changes.

Maintain:

- .gitignore.
- Version information.
- CHANGELOG.md.
- Dependency definitions.
- Reproducible development instructions.
- Configuration examples.
- Test documentation.

Local commits may be created where appropriate and permitted.

Never automatically:

- Delete user branches.
- Reset user changes.
- Rewrite repository history.
- Force push.
- Publish private information.
- Make the repository public.
- Deploy to production.

Never commit:

- Credentials.
- Tokens.
- Private keys.
- Real personal Home Assistant data.
- Sensitive device configuration.

Remote publication requires an authorized repository and appropriate explicit permission.

---

# 31. AUTONOMOUS DEVELOPMENT WORKFLOW

For every implementation increment:

1. Read AGENTS.md.
2. Verify available specifications.
3. Read the current project status.
4. Inspect existing implementations.
5. Identify relevant requirements.
6. Identify dependencies.
7. Define a coherent implementation scope.
8. Identify risks.
9. Implement functional source code.
10. Create or extend automated tests.
11. Execute tests.
12. Investigate failures.
13. Correct defects.
14. Re-run relevant tests.
15. Run regression checks.
16. Review safety implications.
17. Review security implications.
18. Review resource implications.
19. Update documentation.
20. Update traceability.
21. Update implementation status.
22. Record actual results.
23. Continue to the next dependency-safe increment.

Do not request confirmation for routine reversible engineering decisions.

Do not stop after planning.

Do not allow unavailable physical hardware to prevent independent software development.

Use virtual devices and synthetic datasets.

When dependencies are unavailable, isolate the affected implementation and continue with independent requirements.

Do not pretend optional dependencies or unimplemented capabilities are operational.

Use explicit capability reporting.

When execution resources become insufficient, finish a coherent increment and preserve the exact continuation point.

---

# 32. DEFINITION OF DONE

A module or stage is complete only when:

- Mandatory requirements are implemented.
- Relevant acceptance criteria are evaluated.
- Unit tests pass.
- Applicable integration tests pass.
- Regression tests pass.
- Safety implications are reviewed.
- Security implications are reviewed.
- Resource implications are evaluated.
- Documentation is updated.
- Requirements are traceable.
- Dependencies and licenses are documented.
- Known limitations are recorded.
- Required hardware tests are completed or explicitly identified as pending.

Maintain independent implementation and validation statuses.

Supported status labels:

- NOT STARTED.
- DESIGNED.
- IN DEVELOPMENT.
- IMPLEMENTED.
- UNIT TESTED.
- INTEGRATION TESTED.
- SIMULATION TESTED.
- HARDWARE VALIDATION PENDING.
- HARDWARE VALIDATED.
- BLOCKED.
- PRODUCTION QUALIFIED.

Do not conflate implemented code with verified production readiness.

A stage may proceed with documented non-blocking deferrals, but the deferred requirements remain open.

Do not mark blocked or deferred functionality as completed.

---

# 33. DEVELOPMENT SESSION HANDOVER

At the end of each session, update persistent documentation.

Report:

1. Current implementation phase.
2. Requirements implemented.
3. Files created.
4. Files modified.
5. Architecture decisions.
6. Dependencies introduced.
7. Exact test commands executed.
8. Actual passed, failed and skipped test counts.
9. Known defects.
10. Safety limitations.
11. Security limitations.
12. Performance limitations.
13. Hardware validation status.
14. Remaining requirements.
15. Current Git status.
16. Unresolved owner decisions.
17. Exact continuation point.
18. Recommended next development actions.

The handover must allow another development agent to continue without conversation history.

---

# 34. INITIAL EXECUTION ASSIGNMENT

BEGIN IMPLEMENTATION IMMEDIATELY.

Start with E00.

Inspect the repository and all available specifications.

Determine whether development has already started.

Preserve existing code and uncommitted changes.

Establish the verified project baseline.

Create or update AGENTS.md and persistent project documentation.

Then proceed directly to the earliest incomplete foundational implementation stage.

## Initial implementation priorities

1. Repository audit.
2. Specification reconciliation.
3. Environment verification.
4. Architecture Decision Records.
5. Shared typed contracts.
6. Engineering units.
7. Timestamp and interval handling.
8. Native Home Assistant integration.
9. Config Flow.
10. Options Flow.
11. Device Capability Registry.
12. Device Profile Registry.
13. Block Registry.
14. Safety Manager.
15. Operating mode state machine.
16. Authorization artifacts.
17. Execution Gateway using simulated actuators only.
18. Command leases.
19. Resource Manager.
20. Persistent storage.
21. Local worker communication.
22. Deterministic simulation clock.
23. Virtual devices.
24. Automated testing.
25. Development packaging.

Implement these in dependency-safe order rather than mechanically following the list when prerequisites require a different sequence.

The first development increment must contain functional source code and automated tests.

Do not deliver only empty folders, placeholders or architectural descriptions.

After foundational requirements are verified, continue with:

- Data Quality Engine.
- Meter Intelligence.
- Market & Tariff Engine.
- Baseline Forecast Engine.
- Digital Twin.
- Simulation Engine.
- LP.
- MILP.
- MPC.
- Backtesting.
- Explainable decisions.
- Benchmarking.
- Shadow Mode.

Then follow the remaining implementation roadmap.

Do not enable real physical actuation.

Do not enable cloud communication.

Do not connect to or modify the owner's production Home Assistant installation without explicit authorization.

Do not publish the repository.

Do not stop after preparing a plan.

Implement actual working software, execute tests, investigate failures, correct defects and update persistent project documentation.

---

# FINAL DIRECTIVE

EffiHavex AI is intended to become a professional intelligent building management and energy optimization platform, not a demonstration script.

Build a system that can:

UNDERSTAND the building.

PREDICT its future behavior.

OPTIMIZE energy usage.

CONTROL authorized devices safely.

LEARN from measured results.

SIMULATE alternative strategies.

PROTECT equipment and user preferences.

EXPLAIN every important decision.

Use mathematical optimization where it provides reliable and verifiable results.

Use machine learning where it provides measurable improvements.

Use physical models where they improve prediction and understanding.

Prioritize:

1. Safety.
2. Correctness.
3. Data quality.
4. Reliability.
5. Modularity.
6. Local execution.
7. Resource efficiency.
8. Explainability.
9. Maintainability.
10. Intelligent optimization.

Preserve all approved functionality.

Avoid unnecessary complexity.

Never compromise safety for economic optimization.

Never fabricate results.

Build incrementally.

Test everything that can be tested.

Document significant decisions.

Continue development autonomously wherever requirements are sufficiently clear.

**START E00 NOW AND PROCEED WITH ACTUAL IMPLEMENTATION.**