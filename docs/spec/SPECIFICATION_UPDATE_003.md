# EFFIHAVEX AI — SPECIFICATION UPDATE 003 & DEVELOPMENT PROMPT v1.4

## Product Experience, Deployment, User Interface, Distributed Computing and Intelligent Configuration

**Document ID:** EHX-SPEC-003  
**Development instruction version:** 1.4  
**Project:** EffiHavex AI — Intelligent Building Management & Optimization System  
**Integration domain:** `effihavex_ai`  
**Compute application slug:** `effihavex_engine`  
**Reference hardware:** Intel N100, 12 GB RAM  
**Primary platform:** Home Assistant OS  
**Date:** 2026-12-13

---

# 0. MASTER DIRECTIVE

Continue the actual development of EffiHavex AI.

This specification consolidates and extends:

- Original EffiHavex AI Project Specification.
- Specification Update 001.
- Research & Algorithm Review 001.
- Specification Update 002.
- Master Development Prompt v1.3.
- Independently reviewed Claude task EHX-PKG-UI-001.
- Subsequent architecture, security and product experience improvements.
- The newly approved visual identity and color palette.

Preserve all previously approved functionality.

This update does not replace the original development roadmap or the sixteen existing intelligence engines.

Where equivalent functionality already exists, extend and improve the existing implementation instead of creating duplicates.

Do not restart the project from scratch.

Inspect the repository, determine the current implementation state, reconcile requirements and proceed with actual implementation.

Do not stop after producing a plan.

Create functional source code, frontend components, packaging files, automated tests and documentation.

Execute available tests, investigate failures, correct defects and preserve a verified continuation point.

Never fabricate completed functionality, test results, installation results or performance measurements.

---

# 1. REQUIREMENT GOVERNANCE

## 1.1 Specification precedence

The following requirements remain authoritative:

1. Physical safety and cybersecurity constraints.
2. Explicitly approved project owner requirements.
3. Specification Update 003 where it explicitly changes earlier requirements.
4. Specification Update 002.
5. Specification Update 001.
6. Original Project Specification.
7. Master Development Prompt v1.3.
8. Compatible implementation details from independent reviews.

Research references and provisional implementation suggestions do not override approved functional requirements.

The new color palette defined in this specification explicitly supersedes the previous graphite-and-turquoise interface palette.

Do not preserve obsolete colors merely because they appear in older documentation.

## 1.2 Specification documentation

Create or update:

- `docs/spec/SPECIFICATION_UPDATE_003.md`
- `docs/spec/MANIFEST.md`
- `docs/REQUIREMENTS_TRACEABILITY.md`
- `docs/IMPLEMENTATION_ROADMAP.md`
- `docs/PROJECT_STATUS.md`
- `docs/TECHNICAL_DECISIONS.md`
- `docs/REVIEW_FINDINGS_REGISTER.md`
- `docs/KNOWN_LIMITATIONS.md`
- `docs/OWNER_DECISIONS_NEEDED.md`
- `AGENTS.md`

Keep AGENTS.md concise and use references to detailed specification documents.

If previous specifications are missing, record their absence.

Never invent missing historical requirements.

Preserve the existing 49 original block types and all previously established resource configuration parameters when their authoritative definitions are available.

---

# 2. PRESERVE THE EXISTING INTELLIGENCE ARCHITECTURE

The following sixteen intelligence engines remain mandatory:

- EHX-201 — Optimization Engine.
- EHX-202 — Forecast Engine.
- EHX-203 — Digital Twin Engine.
- EHX-204 — Market & Tariff Engine.
- EHX-205 — Battery Health Engine.
- EHX-206 — Thermal Intelligence.
- EHX-207 — Meter Intelligence.
- EHX-208 — Device Signature Engine.
- EHX-209 — Adaptive Learning Engine.
- EHX-210 — What If Engine.
- EHX-211 — Backtesting Engine.
- EHX-212 — Simulation Engine.
- EHX-213 — Explainable Decision Engine.
- EHX-214 — Model Benchmark Engine.
- EHX-215 — Data Quality Engine.
- EHX-216 — Shadow Mode Engine.

Do not introduce a second independent optimization engine, forecasting pipeline, financial settlement system, simulator or physical device control mechanism.

The new capabilities defined in Update 003 must extend these existing engines or the shared infrastructure.

Maintain one authoritative owner for each technical responsibility.

---

# 3. DEPLOYMENT ARCHITECTURE

Preserve the two-tier architecture established in ADR-001.

## 3.1 Tier A — Native Home Assistant integration

Location:

`custom_components/effihavex_ai/`

Responsibilities:

- Native Home Assistant integration.
- Config Flow.
- Options Flow.
- Device discovery.
- Entity discovery.
- Entity Registry.
- Device Registry.
- Area Registry.
- Data acquisition.
- Configuration management.
- Native entities and actions.
- Frontend panel.
- User authorization.
- Safety Manager.
- Execution Gateway.
- Device Control Engine.
- Operational data storage.
- Diagnostics.
- Worker coordination.

Tier A must remain lightweight.

It must not require heavy numerical, GPU or machine learning dependencies inside the Home Assistant process.

## 3.2 Tier B — EffiHavex Compute Engine

Responsibilities:

- LP and MILP optimization.
- MPC.
- Forecasting.
- Digital Twin calculations.
- Statistical analysis.
- Model training.
- Model inference.
- Simulation.
- Backtesting.
- Investment analysis.
- Benchmarking.
- Battery degradation analysis.
- Advanced thermal calculations.

Tier B must run as an isolated local application, container or supported compute service.

It must never possess:

- Production Home Assistant access tokens.
- Physical actuator credentials.
- Direct physical device control authority.
- Unnecessary Supervisor API permissions.
- Read or write access to Home Assistant configuration and secrets.
- Docker socket access.

Preserve all previously defined architecture invariants I1–I8.

## 3.3 Shared core

Maintain a single authoritative Home Assistant-independent core library:

`ehx_core`

Provide typed contracts, units, mathematical primitives, configuration schemas and shared domain logic.

Ensure release packaging includes the required shared library without maintaining divergent source-code copies.

---

# 4. HOME ASSISTANT DISTRIBUTION AND INSTALLATION

## 4.1 Supported installation methods

Home Assistant 2026.11 introduced the native Marketplace as the replacement for HACS.

Update the distribution architecture accordingly.

Support:

1. Native Marketplace distribution for compatible Home Assistant versions when publication is authorized.
2. Manual integration installation using a verified release package.
3. Legacy HACS compatibility where technically appropriate.
4. Home Assistant Apps installation for the compute engine.
5. Standalone Docker installation for the compute engine.
6. Optional remote worker installation.

Do not install or require obsolete HACS functionality on Home Assistant versions where it has been replaced.

Verify current official Home Assistant documentation before implementing packaging.

Relevant references:

- https://www.home-assistant.io/integrations/marketplace/
- https://contributors.home-assistant.io/marketplace/
- https://contributors.home-assistant.io/marketplace/reference/repository-structure/
- https://developers.home-assistant.io/

Record reference URLs, applicable versions and verification dates.

## 4.2 Private development

The project remains private unless the owner explicitly decides otherwise.

Do not automatically:

- Publish source code.
- Create public repositories.
- Publish Marketplace packages.
- Push container images to public registries.
- Upload releases.
- Create public release tags.
- Assign an open-source project license.

Record the project license as UNDECIDED unless an explicit owner decision already exists.

Prepare publication-compatible packages locally.

Marketplace distribution must not be presented as operational while the repository remains private and incompatible with Marketplace requirements.

## 4.3 Separate distribution packages

Maintain one primary source-code repository.

Generate separate release artifacts for:

- EffiHavex Integration.
- EffiHavex Engine.
- EffiHavex Remote Worker.
- Optional accelerator-specific worker images.
- Documentation.
- Configuration examples.

Do not distribute Home Assistant applications and the Marketplace integration through an incompatible combined distribution repository.

Prepare separate generated distribution layouts.

Avoid maintaining multiple independent copies of application source code.

## 4.4 Development installation

Provide an owner-executable installation procedure using:

- A local integration ZIP package.
- A local Home Assistant application.
- A standalone compute container where appropriate.
- Built frontend assets.
- Configuration instructions.
- Checksums.
- Version information.

Users must not need to manually install heavy Python libraries inside Home Assistant.

Deliver the earliest installable development package permitted by the current implementation state.

Do not postpone packaging until all intelligence engines are completed.

---

# 5. EFFIHAVEX ENGINE APPLICATION

Implement the Home Assistant application:

- Name: EffiHavex AI Engine.
- Slug: `effihavex_engine`.
- Initial release stage: experimental.
- Primary architecture: amd64.
- Secondary architecture: aarch64, subject to successful dependency validation.

Provide:

- Application manifest.
- Dockerfile.
- Documentation.
- README.
- Changelog.
- Logo.
- Icon.
- English and Polish option descriptions.
- Supported initialization and supervision configuration.

Verify current Home Assistant application manifest requirements.

## 5.1 Least privilege

Default compute application:

- No privileged mode.
- No full-access mode.
- No Docker socket.
- No host networking.
- No unnecessary Supervisor API access.
- No Home Assistant API access.
- No Home Assistant configuration directory mapping.
- No production actuator access.
- No published external ports by default.
- No GPU device passthrough by default.

Use appropriate operating-system isolation and AppArmor capabilities where supported.

Do not claim network isolation exists unless it has actually been configured and verified.

## 5.2 Engine configuration

Expose minimal application-level configuration:

- Log level.
- Allowed compute backends.
- Resource limits where supported.
- Pairing reset.
- Diagnostic options.

Most operational configuration must remain accessible from the main EffiHavex integration panel.

Avoid maintaining duplicate configuration sources.

## 5.3 Engine lifecycle

Implement:

- Startup.
- Graceful shutdown.
- Health endpoint.
- Watchdog compatibility.
- Heartbeats.
- Job cancellation.
- Queue draining.
- Crash recovery.
- Persistent state.
- Schema migration.
- Backup and restore.
- Resource monitoring.

A failed engine must not prevent Home Assistant from starting.

## 5.4 Engine persistence

Store application-owned persistent state in the supported persistent application data directory.

Implement:

- Storage budgets.
- Cache cleanup.
- Migration backups.
- Failed-migration rollback.
- Backup-size control.
- Separation of temporary and persistent data.

## 5.5 Optional installer application

The proposed `effihavex_installer` application is deferred by default.

Do not implement or activate an application with write access to the Home Assistant configuration directory without explicit owner approval.

Manual installation packages are the preferred private-development installation method.

If the owner later authorizes an installer application, implement:

- Separate application slug.
- No network listener.
- No unnecessary outbound network access.
- No unnecessary API permissions.
- Default dry-run mode.
- Trusted package verification.
- SHA-256 verification.
- Protection against path traversal and symbolic-link attacks.
- Backup of the existing integration.
- Atomic replacement where supported.
- Rollback.
- Explicit user confirmation.
- No automatic Home Assistant restart.

Document that application-level path restrictions do not provide the same security guarantees as operating-system isolation.

---

# 6. VERSIONING AND RELEASE MANAGEMENT

Do not use one version number for every internal schema and model.

Implement independent version identifiers for:

- Product release.
- Home Assistant integration.
- Compute engine.
- Internal API.
- Database schema.
- Configuration schema.
- Block schema.
- Device Profile schema.
- Frontend assets.
- Model artifacts.
- Tariff rules.
- Safety Constraint Catalog.

Maintain a structured release manifest containing all compatible component versions.

Each component version must have one authoritative source of truth.

Generate packaging metadata from those sources.

## 6.1 Compatibility

Maintain an explicit API compatibility matrix.

Where technically practical, support current and previous compatible API minor versions.

Do not assume that product version N automatically supports every component version N-1.

Handle incompatible components by:

- Raising diagnostics.
- Creating Home Assistant Repairs issues where appropriate.
- Rejecting incompatible responses.
- Preserving monitoring functionality.
- Entering degraded operation.
- Preventing unsafe control.

## 6.2 Release channels

Prepare:

- Stable.
- Beta.
- Developer.

Stable releases require the applicable qualification criteria.

Beta releases require appropriate integration testing.

Developer releases may contain explicitly identified incomplete functionality.

Never present Developer builds as production-qualified.

## 6.3 CI/CD

Implement local build scripts and CI workflow definitions.

Publication workflows must remain disabled or manual-trigger only until owner approval.

Do not automatically publish any build artifacts externally.

Generate:

- Release ZIP.
- Container images.
- Checksums.
- SBOM.
- Dependency license reports.
- Compatibility metadata.
- Changelogs.
- Build reports.

---

# 7. SECURE WORKER COMMUNICATION

Extend the Tier A to Tier B communication architecture.

## 7.1 Local API

Implement:

- Version negotiation.
- Authentication.
- Health checks.
- Heartbeats.
- Request correlation.
- Capability negotiation.
- Request expiration.
- Configuration revision identifiers.
- Bounded queues.
- Job priorities.
- Cancellation.
- Backpressure.
- Controlled reconnection.
- Stale response rejection.
- Replay protection.
- Rate limiting.

All worker responses remain untrusted analytical proposals.

## 7.2 Pairing

Implement administrator-controlled pairing using:

- Short-lived pairing codes or an equivalent verified mechanism.
- One-time use.
- Limited attempts.
- Credential rotation.
- Credential revocation.
- Secure credential storage.
- Rate limiting.

Pairing must not expose permanent credentials in logs or diagnostics.

Protect pairing exchanges from interception and unauthorized reuse.

For remote workers, require authenticated encrypted transport and explicit endpoint verification.

Do not assume that a local network is trusted.

## 7.3 Separate administrative and compute interfaces

Separate:

1. Ingress administrative console.
2. Internal authenticated Compute API.

The ingress console may provide:

- Engine status.
- Version information.
- Pairing.
- Resource gauges.
- Queue information.
- Redacted logs.
- Capability report.
- Link to the main EffiHavex panel.

The ingress console must never provide physical device control.

Verify the actual security properties of the Home Assistant ingress mechanism rather than relying exclusively on frontend visibility.

---

# 8. NEW VISUAL IDENTITY — MANDATORY

The previously used graphite-and-turquoise interface theme is superseded.

Adopt the following owner-approved color palette.

## 8.1 Primary light theme

Theme identity:

Warm Sand & Indigo.

Design characteristics:

- Warm.
- Clean.
- Professional.
- Modern.
- Technical.
- Comfortable for long-term monitoring.
- High readability.
- Suitable for desktop, tablet and mobile use.

### Authoritative color palette

| Semantic role | Hex value | Application |
|---|---|---|
| Page background | `#F7F4ED` | Warm sand background |
| Card background | `#FFFFFF` | Main cards and content surfaces |
| Sidebar background | `#EAE3D4` | EffiHavex sidebar |
| Secondary navigation | `#F0EBDF` | Navigation and secondary surfaces |
| Primary text | `#1C2340` | Ink navy text |
| Secondary text | `#5E6485` | Secondary labels and descriptions |
| Primary accent | `#3B3FD8` | Indigo buttons, active navigation and measured data |
| Estimated data | `#A64F00` | Orange, dotted representation |
| Forecast data | `#0B7A84` | Marine teal, dashed representation |
| Simulated data | `#9B2D8E` | Plum, hatched representation |
| Success | `#1F9D63` | Healthy and successful states |
| Critical | `#C62B3A` | Critical states and errors |

These exact values are the authoritative primary design tokens.

Do not replace them with previous graphite or turquoise defaults.

## 8.2 Design token architecture

Create centralized versioned design tokens.

Suggested location:

`frontend/src/theme/tokens.ts`

Also provide:

`docs/branding/tokens.json`

Suggested CSS variables:

```css
:root {
    --ehx-page-background: #F7F4ED;
    --ehx-card-background: #FFFFFF;

    --ehx-sidebar-background: #EAE3D4;
    --ehx-navigation-background: #F0EBDF;

    --ehx-text-primary: #1C2340;
    --ehx-text-secondary: #5E6485;

    --ehx-accent-primary: #3B3FD8;

    --ehx-data-measured: #3B3FD8;
    --ehx-data-estimated: #A64F00;
    --ehx-data-forecast: #0B7A84;
    --ehx-data-simulated: #9B2D8E;

    --ehx-status-success: #1F9D63;
    --ehx-status-critical: #C62B3A;

    --ehx-card-radius: 12px;
    --ehx-spacing-base: 8px;
}
```

Extend these with derived semantic tokens for:

- Hover.
- Focus.
- Active.
- Disabled.
- Selected.
- Warning.
- Information.
- Borders.
- Shadows.
- Chart grids.
- Tooltips.
- Input backgrounds.
- Accessible text variants.

Do not scatter hardcoded colors throughout frontend components.

## 8.3 Accessibility

Target WCAG 2.2 AA.

Verify:

- Text contrast.
- Non-text contrast.
- Keyboard navigation.
- Focus visibility.
- Screen-reader labels.
- Reduced-motion preferences.
- Touch target sizes.
- Color-independent status identification.

Where a specified accent or status color does not provide sufficient contrast for small text, preserve it as a base identity token and derive an accessible foreground or background variant.

Never rely on color alone to communicate critical information.

## 8.4 Data provenance visualization

Measured data:

- Indigo `#3B3FD8`.
- Solid line or solid fill.
- Measured label.

Estimated data:

- Orange `#A64F00`.
- Dotted line.
- EST label.

Forecast data:

- Marine teal `#0B7A84`.
- Dashed line.
- P10–P90 uncertainty band where available.
- Forecast label.

Simulated data:

- Plum `#9B2D8E`.
- Hatched or patterned representation.
- SIM badge.

Critical conditions:

- Red.
- Appropriate icon.
- Explicit explanatory label.

Successful conditions:

- Green.
- Appropriate icon.
- Explicit status label.

Apply provenance rules consistently across:

- Charts.
- Tables.
- Dashboard cards.
- Energy flow diagrams.
- Optimization timelines.
- Forecasts.
- Reports.
- Model benchmarks.
- Simulations.

## 8.5 Theme modes

Support:

1. EffiHavex Light — default.
2. Home Assistant Theme — follows the host theme.
3. EffiHavex Dark — optional complementary theme.
4. High Contrast — accessibility mode.

The dark theme must remain visually consistent with the new indigo-based identity.

Do not reuse the obsolete graphite-and-turquoise theme as the default dark identity.

EffiHavex must not modify the global Home Assistant sidebar or other integrations' appearance without an explicit user-selected Home Assistant theme.

Keep default styling scoped to the EffiHavex frontend.

---

# 9. LOGO AND BRAND ASSETS

Preserve the existing approved EffiHavex logo and building-oriented E/H identity.

Locate existing:

- SVG files.
- PNG files.
- WebP files.
- Icon files.
- Source design files.
- Previous branding documentation.

Inspect the repository, available project assets and relevant version history.

Record:

- File location.
- Resolution.
- Format.
- Aspect ratio.
- Transparency.
- Color profile.
- SHA-256 checksum.
- Provenance.

## 9.1 Logo adaptation

Prepare faithful recoloring of existing approved logo assets to match the new Warm Sand & Indigo visual identity where technically possible.

Preserve:

- Original geometry.
- E/H monogram.
- Building symbolism.
- Energy-flow symbolism.
- Recognizable overall identity.

Do not invent an unrelated logo.

If no authoritative logo exists, create a clearly labeled neutral placeholder and record the missing asset.

If recoloring requires significant changes to logo geometry or interpretation, defer that change for owner approval.

The approved interface palette takes precedence over obsolete logo-derived UI colors.

## 9.2 Required derivatives

Generate as appropriate:

- Home Assistant application icon.
- Home Assistant application logo.
- Integration brand icon.
- Integration brand logo.
- High-resolution variants.
- Light-background variants.
- Dark-background variants.
- Panel header logo.
- README banner.
- Favicon.
- Monochrome variant where useful.

Verify current Home Assistant brand-asset requirements.

Maintain a reproducible asset generation script.

## 9.3 Sidebar icon

Use an appropriate supported Material Design Icon for the Home Assistant sidebar.

Preferred candidates:

- `mdi:home-lightning-bolt-outline`
- `mdi:home-lightning-bolt`
- `mdi:home-analytics`

Choose the best supported icon and document the decision.

Display the full EffiHavex logo within the application panel.

---

# 10. NATIVE SIDEBAR PANEL

Create a dedicated Home Assistant sidebar panel:

**EffiHavex AI**

Suggested URL path:

`effihavex-ai`

Provide a unified interface for monitoring, configuration, optimization, analytics, simulations, learning and system management.

The frontend must remain accessible through the native integration even when advanced compute capabilities are unavailable.

## 10.1 Main navigation

### Monitor

- Overview.
- Energy Flow.
- Forecasts.
- Data Quality.
- Meter Intelligence.

### Optimize

- Optimization.
- Strategy Studio.
- Market & Tariffs.
- Battery Health.
- Thermal Intelligence.
- Decision History.

### Intelligence

- Digital Twin.
- AI & Learning.
- Model Selection.
- Model Benchmark.
- Device Signatures.
- Predictive Maintenance.

### Laboratory

- What If Lab.
- Backtesting.
- Simulation Lab.
- Block Studio.
- Energy Savings Verification.

### System

- Device Management.
- Setup Wizard.
- Device Compatibility Library.
- Safety & Shadow Mode.
- Resources & Compute.
- Health Center.
- Notification Center.
- Update Manager.
- Export Center.
- Diagnostics.
- Settings.

Hide or collapse irrelevant views when their required capabilities are unavailable.

Maintain a capability report explaining why a module is unavailable.

Do not populate unavailable modules with fabricated operational data.

## 10.2 Responsive layout

Desktop:

- Collapsible navigation rail.
- Flexible dashboard grid.
- Resizable cards where appropriate.
- Contextual details panel.

Tablet:

- Collapsible navigation drawer.
- Responsive card layout.
- Touch-friendly interactions.

Mobile:

- Compact dashboard.
- Bottom navigation for primary views.
- Additional navigation under More.
- No unnecessary horizontal scrolling.

## 10.3 Global status bar

Display:

- Current operating mode.
- Safety status.
- Engine connection status.
- Active compute backend.
- Critical data validity.
- Overall data quality.
- Active model status.
- Pending notifications.
- Current optimization state.
- Software emergency stop.

The global status bar must clearly distinguish unavailable, degraded and healthy states.

---

# 11. SMART DASHBOARD

Priority: P1.

Implement an automatically generated dashboard based on detected and configured capabilities.

The dashboard must adapt to buildings with different equipment.

Examples:

- Building without PV.
- Building with PV.
- Building with battery storage.
- Building with heat pump.
- Building with EV charging.
- Building with multiple energy sources.
- Building with limited measurement infrastructure.

## 11.1 Dashboard cards

Provide reusable cards for:

- Live energy flow.
- Current grid import.
- Current grid export.
- PV production.
- Energy consumption.
- Battery SOC.
- Battery SOH.
- Thermal energy.
- Indoor temperature.
- Heating status.
- Energy prices.
- Daily energy cost.
- Monthly energy cost.
- Forecast production.
- Forecast consumption.
- Optimization plan.
- Next planned action.
- Estimated savings.
- Data quality.
- AI readiness.
- Resource usage.
- System notifications.
- Recent decisions.

## 11.2 Personalization

Support:

- Drag-and-drop card placement.
- Card resizing.
- Card visibility.
- Dashboard layouts.
- Saved profiles.
- Time-range selection.
- Comfortable and compact density.
- Basic and Advanced dashboard presets.
- Reset to recommended layout.

Separate personal display preferences from shared system configuration.

Dashboard customization must never invalidate device authorization.

---

# 12. SMART SETUP WIZARD

Priority: P0.

Extend the existing Home Assistant Config Flow and device discovery architecture.

Provide a complete guided setup process.

Suggested stages:

1. Welcome and installation status.
2. Compute engine connection.
3. Building location and time-zone configuration where needed.
4. Automatic device discovery.
5. Energy source identification.
6. Grid meter identification.
7. Consumption measurement.
8. Battery configuration.
9. Heating and thermal configuration.
10. EV configuration.
11. Tariff configuration.
12. Energy topology validation.
13. Data quality assessment.
14. AI readiness assessment.
15. Resource profile selection.
16. Monitoring and Shadow Mode activation.

Optional equipment must remain optional.

Users must be able to complete basic setup without PV, battery storage or heat pumps.

## 12.1 Smart discovery

Use available Home Assistant metadata:

- Entity domain.
- Device class.
- State class.
- Engineering units.
- Device Registry.
- Entity Registry.
- Area Registry.
- Manufacturer.
- Model.
- Firmware where available.
- Entity naming.
- Historical measurement behavior.

Discovery produces suggestions, not automatically authorized control mappings.

Display:

- Confidence.
- Rationale.
- Suggested capability.
- Source entity.
- Expected unit.
- Expected polarity.
- Potential conflict.
- Required verification.

## 12.2 Setup completion report

Display:

- Configuration completeness.
- Available modules.
- Missing measurements.
- Optional improvements.
- Invalid mappings.
- Critical safety limitations.
- Estimated historical data coverage.
- Recommended next steps.

Do not equate configuration completeness with physical control qualification.

---

# 13. DEVICE COMPATIBILITY LIBRARY

Priority: P1.

Extend the Device Profile Registry with reusable compatibility templates.

Do not implement a separate device control architecture.

Support manufacturer-independent profiles and optional manufacturer-specific mapping templates.

## 13.1 Profile contents

Each compatibility profile may contain:

- Profile ID.
- Version.
- Manufacturer.
- Model family.
- Supported firmware range.
- Supported integration types.
- Discovery rules.
- Entity mapping suggestions.
- Engineering units.
- Polarity conventions.
- Device capabilities.
- Manufacturer limits.
- BMS constraints.
- Command classes.
- Minimum runtime.
- Minimum downtime.
- Write budgets.
- Configuration persistence.
- Communication-loss behavior.
- Safety class A, B or C.
- State verification method.
- Known limitations.
- Qualification status.

## 13.2 Initial manufacturer families to investigate

Inverters:

- Deye.
- Huawei.
- Fronius.
- SMA.
- GoodWe.
- Growatt.
- Solis.
- Victron.

Microinverters:

- Hoymiles.
- Enphase.

Batteries and BMS:

- Pylontech.
- BYD.
- Dyness.
- JK BMS.
- Victron-compatible storage.

Heat pumps:

- Rotenso.
- LG.
- Panasonic.
- Daikin.
- Mitsubishi.
- Other Home Assistant-compatible systems.

Metering:

- Shelly.
- DTSU666.
- Eastron.
- SDM630.

Automation:

- ESPHome.
- MQTT.
- Modbus-backed Home Assistant integrations.

EV:

- Wallbox.
- go-e.
- OpenEVSE.
- evcc-compatible systems.

These are research and compatibility targets, not claims of currently implemented support.

## 13.3 Profile qualification

Use explicit compatibility statuses:

- TEMPLATE ONLY.
- SIMULATION TESTED.
- COMMUNITY REPORTED.
- READ-ONLY VERIFIED.
- HARDWARE VERIFIED.
- CONTROL QUALIFIED.
- UNSUPPORTED.

Do not treat an unverified profile as safe for autonomous control.

Device discovery must never automatically grant write authority.

## 13.4 User-defined profiles

Allow advanced users to create custom profiles through the UI.

Support:

- Manual mapping.
- Profile validation.
- Export.
- Import.
- Versioning.
- Local editing.
- Reusable templates.

Imported profiles are untrusted declarative data.

They must not contain executable code or bypass safety constraints.

---

# 14. DATA READINESS AND AI QUALIFICATION

Priority: P0.

Extend EHX-215 Data Quality Engine and EHX-214 Model Benchmark Engine.

Implement capability-specific readiness assessment.

Do not create a duplicate measurement processing engine.

## 14.1 Readiness assessment

Evaluate readiness separately for:

- PV forecasting.
- Consumption forecasting.
- Price optimization.
- Battery optimization.
- Thermal optimization.
- Building Digital Twin.
- Heat pump COP estimation.
- Battery SOH estimation.
- NILM.
- Adaptive learning.
- Investment analysis.
- Shadow Mode.
- Assisted Control.
- Autonomous Control.

## 14.2 Readiness dimensions

Evaluate:

- Required sensor availability.
- Data freshness.
- Historical coverage.
- Sampling resolution.
- Measurement validity.
- Correct units.
- Energy topology.
- Model identification quality.
- Forecast accuracy.
- Device Profile qualification.
- Safety constraints.
- Available compute resources.

Provide understandable reasons for incomplete readiness.

Example:

PV forecast:

Available, but historical calibration is limited because only seven days of production data are available.

Thermal optimization:

Unavailable because no reliable indoor temperature measurement is configured.

Battery optimization:

Shadow Mode available; physical control unavailable because communication-loss recovery has not been qualified.

## 14.3 Qualification rules

A readiness percentage is an informational summary only.

Mandatory prerequisites must remain hard gates.

A high aggregate readiness score must never override a missing safety-critical measurement or failed qualification requirement.

---

# 15. STRATEGY STUDIO

Priority: P1.

Implement Strategy Studio as an extension of:

- Block Studio.
- Optimization Engine.
- User Constraint Model.

It must not become an alternative physical control system.

## 15.1 Strategy presets

Provide:

- Lowest Energy Cost.
- Maximum Self-Consumption.
- Maximum Energy Independence.
- Balanced.
- Battery Lifetime.
- Backup First.
- Thermal Comfort First.
- Low Carbon.
- Peak Demand Reduction.
- Custom.

## 15.2 Strategy editor

Allow configuration of:

- Cost minimization.
- Export revenue.
- Self-consumption.
- Battery degradation.
- Thermal comfort.
- Backup reserve.
- Peak demand.
- CO₂ reduction.
- Equipment switching penalties.
- Flexible load priorities.
- Forecast uncertainty tolerance.

Support weighted objectives and appropriate lexicographic priority configuration.

Display units and monetary interpretation of objective weights where applicable.

Clearly distinguish:

- Hard constraints.
- Soft constraints.
- Economic preferences.

Safety constraints cannot be disabled or weakened through Strategy Studio.

## 15.3 Conditional strategies

Support declarative strategy selection based on:

- Time of day.
- Day of week.
- Season.
- Energy tariff.
- Available PV surplus.
- Forecast conditions.
- Vacation mode.
- Absence mode.
- EV departure requirements.
- Backup requirements.
- User-defined schedules.

Detect conflicting strategy conditions.

Provide deterministic precedence rules.

## 15.4 Strategy comparison

Allow strategies to be compared using:

- Simulation.
- Backtesting.
- Forecast-based preview.
- Energy cost.
- Comfort.
- Battery wear.
- Peak power.
- Resource usage.
- Expected savings.

Never switch live operating strategies merely because a simulated alternative appears more profitable without the required validation.

---

# 16. COMPUTE ACCELERATION MANAGER

Priority: P2.

Extend the existing Resource Manager.

Do not require GPU hardware for basic operation.

## 16.1 Supported compute backend architecture

Prepare adapters for:

- CPU.
- Intel integrated GPU.
- Intel OpenVINO.
- ONNX Runtime.
- NVIDIA CUDA.
- AMD ROCm where supported.
- Local worker.
- Remote worker.
- Future optional cloud worker.

Treat these as backend capabilities, not mandatory dependencies.

## 16.2 Backend selection

Support per-job backend selection:

- Automatic.
- CPU.
- Intel iGPU.
- NVIDIA CUDA.
- AMD GPU where supported.
- Remote Worker.
- Optional Cloud Worker.

Examples of job categories:

- LP/MILP optimization.
- Forecasting.
- Model inference.
- Model training.
- Digital Twin identification.
- NILM.
- Simulation.
- Backtesting.
- Benchmarking.

Do not assume that GPU acceleration benefits every algorithm.

Basic HiGHS optimization, EWMA and lightweight statistical models should normally remain CPU-based unless verified evidence demonstrates an advantage.

## 16.3 Hardware detection

Where supported and authorized, detect:

- CPU architecture.
- CPU cores.
- Available RAM.
- Available GPU.
- Accelerator type.
- Available VRAM or shared memory.
- Compatible inference runtimes.
- Driver availability.
- Backend capabilities.

Do not claim acceleration support solely because hardware is detected.

Verify actual runtime compatibility.

## 16.4 Compute benchmarking

Measure:

- Execution time.
- Peak RAM.
- Peak VRAM.
- CPU usage.
- Accelerator usage.
- Initialization overhead.
- Data transfer overhead.
- Model accuracy.
- Numerical equivalence.
- Energy consumption where measured or defensibly estimated.

Automatically recommend the most suitable qualified backend.

A faster backend must not be selected if it produces unacceptable numerical or prediction differences.

## 16.5 Packaging variants

The default Home Assistant compute application remains CPU-only.

Prepare optional accelerator-specific variants where justified.

Examples:

- `effihavex_engine`
- `effihavex_engine_intel`
- `effihavex_engine_cuda`

These slugs are provisional and must be reconciled with supported packaging requirements.

Do not install GPU libraries into the default CPU-only image.

Do not enable device passthrough unless explicitly required and authorized.

## 16.6 Resource scheduling

Allow computationally expensive non-critical jobs to be scheduled during:

- PV surplus.
- Low electricity prices.
- Negative electricity prices.
- Low system utilization.
- User-defined processing windows.

Never delay safety checks or time-critical operational optimization to reduce computation costs.

Account for the additional energy cost of running computationally expensive models where reliable data exists.

---

# 17. DISTRIBUTED COMPUTE WORKERS

Priority: P2.

Extend the worker architecture to support optional distributed computation.

Allow additional computers to provide computational resources without obtaining physical device control authority.

Potential worker platforms:

- Local Home Assistant host.
- Windows computer using a supported runtime.
- Linux computer.
- WSL2 environment.
- Dedicated home server.
- GPU-equipped workstation.
- Optional future cloud service.

## 17.1 Worker registry

Maintain:

- Worker ID.
- Endpoint.
- Authentication state.
- Capability report.
- Available resources.
- Supported algorithms.
- Supported model formats.
- API version.
- Job capacity.
- Last heartbeat.
- Reliability metrics.
- Current status.

## 17.2 Job orchestration

Support:

- Worker selection.
- Capability-based routing.
- Job priorities.
- Queue limits.
- Cancellation.
- Timeouts.
- Failed-worker recovery.
- Duplicate-result handling.
- Configuration revision validation.
- Result provenance.
- Local fallback.

Loss of a remote worker must not stop basic EffiHavex operation.

## 17.3 Security and privacy

Remote workers are optional and require explicit authorization.

Implement:

- Authenticated encrypted communication.
- Credential revocation.
- Endpoint identity verification.
- Data minimization.
- Per-worker allowed job classes.
- Per-worker permitted data categories.
- Clear data-transfer previews.

Never transmit production actuator credentials.

Remote workers must not execute physical control commands.

Model artifacts received from remote workers must be validated before activation.

---

# 18. ADVANCED MODEL MANAGEMENT

Priority: P1.

Extend Adaptive Learning Engine and Model Benchmark Engine.

Implement a unified model registry interface.

## 18.1 Model slots

Support model selection for:

- PV production.
- Electrical base load.
- Thermal demand.
- Domestic hot water demand.
- Weather-related correction.
- Price forecasting.
- Building Digital Twin.
- Battery degradation.
- Device recognition.
- Optimization strategy.

## 18.2 Model modes

Support:

- Auto — qualified Champion.
- Pinned version.
- Challenger in Shadow.
- Disabled where optional.

Display:

- Model name.
- Model version.
- Training date.
- Training window.
- Dataset provenance.
- Validation results.
- Prediction metrics.
- Runtime.
- RAM usage.
- Backend.
- Known limitations.
- Qualification status.

## 18.3 Model actions

Allow authorized users to:

- Train.
- Compare.
- Benchmark.
- Evaluate in Shadow.
- Promote a qualified model.
- Pin a model version.
- Roll back.
- Disable an optional model.

Do not allow an unqualified model to become an active safety-relevant production model.

Preserve Champion–Challenger evaluation.

## 18.4 Energy-aware model selection

Include decision effectiveness and computational overhead in model evaluation.

A more complex model is not automatically preferable.

Evaluate:

- Forecast accuracy.
- Optimization cost improvement.
- Additional compute energy.
- Additional memory.
- Runtime.
- Operational reliability.

Where appropriate, prefer a simpler model that provides equivalent practical economic benefits.

---

# 19. PREDICTIVE MAINTENANCE

Priority: P2.

Implement Predictive Maintenance as a capability spanning:

- Digital Twin Engine.
- Adaptive Learning Engine.
- Data Quality Engine.
- Meter Intelligence.
- Battery Health Engine.
- Thermal Intelligence.

Do not create a seventeenth independent intelligence engine.

## 19.1 Monitored equipment

### Photovoltaic systems

Detect:

- Reduced production relative to modeled conditions.
- Persistent efficiency deviations.
- Possible shading changes.
- Unexpected inverter clipping.
- Abnormal string behavior where measured.

### Batteries

Detect:

- Capacity degradation.
- Increasing losses.
- Abnormal temperature.
- Cell imbalance where available.
- Reduced charge or discharge capability.
- SOC inconsistencies.

### Heat pumps

Detect:

- COP degradation.
- Excessive cycling.
- Abnormal operating duration.
- Increased energy consumption under comparable conditions.
- Unusual defrost behavior where measured.

### Thermal storage

Detect:

- Increased standing losses.
- Unexpected cooling.
- Reduced usable thermal capacity.

### Building

Detect:

- Changes in estimated heat loss.
- Changes in heating demand.
- Unexpected thermal behavior.

### Meters and electrical equipment

Detect:

- Increasing measurement discrepancies.
- Abnormal standby consumption.
- Unusual load patterns.

## 19.2 Algorithms

Use appropriate techniques:

- Residual analysis.
- EWMA.
- CUSUM.
- Page-Hinkley.
- ADWIN.
- Isolation Forest.
- Trend analysis.
- Change-point detection.
- Condition-normalized performance comparison.

Reuse existing analytical primitives.

## 19.3 Diagnostic output

Generate:

- Detected deviation.
- Confidence.
- Historical evidence.
- Possible explanations.
- Suggested verification.
- Severity.
- Recommended next step.

Do not present statistical anomalies as confirmed hardware failures.

Do not automatically disable equipment solely because a predictive maintenance model detects an anomaly, except where a separately defined safety constraint requires a protective response.

---

# 20. ENERGY SAVINGS VERIFICATION

Priority: P1.

Extend Market & Tariff Engine, Backtesting Engine, What If Engine and Explainable Decision Engine.

The purpose is to evaluate whether EffiHavex produces measurable practical benefits.

## 20.1 Distinguish savings categories

Display separately:

- Actual measured energy consumption.
- Actual calculated or invoiced energy cost.
- Forecast savings.
- Simulated counterfactual savings.
- Estimated avoided costs.
- Battery degradation costs.
- Additional computation costs.

Avoid describing counterfactual savings as directly measured savings.

## 20.2 Reference baseline

Support comparisons against:

- Historical operation.
- No optimization.
- Rule-based operation.
- Self-consumption optimization.
- Previous strategy.
- User-defined baseline.
- Qualified counterfactual model.

Normalize comparisons where possible for:

- Weather.
- Energy prices.
- Occupancy-related demand changes.
- Equipment configuration.
- PV capacity changes.
- Battery capacity changes.
- Building modifications.
- Comfort requirements.

Use documented counterfactual methodology and uncertainty estimates.

## 20.3 Net benefit

Calculate where applicable:

```text
Estimated net benefit =
    estimated baseline cost
    - actual operating cost
    - incremental computation cost
    - additional equipment wear
    - other relevant incremental costs
```

Avoid double-counting costs already included in the authoritative settlement calculation.

Do not include investment replacement costs and marginal degradation costs twice.

## 20.4 Reporting

Provide:

- Daily report.
- Weekly report.
- Monthly report.
- Annual report.
- Custom date-range report.

Display:

- Energy costs.
- Estimated avoided costs.
- Energy consumption.
- Self-consumption.
- Energy independence.
- Peak demand.
- Battery cycles.
- Comfort indicators.
- Computation overhead.
- Confidence range.
- Baseline methodology.

Allow CSV, JSON and suitable visual report export.

---

# 21. CONFIGURATION PREVIEW, APPLY AND ROLLBACK

Priority: P0.

Implement versioned configuration management.

## 21.1 Typed setting schema

Each configurable setting must define:

- Identifier.
- Label.
- Description.
- Data type.
- Unit.
- Default.
- Valid range.
- Configuration scope.
- Visibility level.
- Restart requirement.
- Safety impact.
- Source.
- Dependencies.
- Schema version.

Supported scopes may include:

- Global.
- Building.
- Device.
- Capability.
- Thermal zone.
- Model.
- Strategy.
- Worker.
- Personal interface preferences.

## 21.2 Configuration preview

Use risk-based preview requirements.

Cosmetic changes:

- Immediate local preview.
- No full optimization required.

Analytical changes:

- Validate configuration.
- Show expected analytical effects where available.

Optimization changes:

- Validate constraints.
- Optionally perform a dry-run.
- Show plan differences and expected economic effects.

Safety-relevant changes:

- Mandatory validation.
- Show affected authorizations.
- Explain operational consequences.
- Require explicit confirmation where necessary.

## 21.3 Preview and Apply workflow

Support:

1. Edit.
2. Validate.
3. Preview.
4. Apply.
5. Schedule where appropriate.
6. Discard.
7. Rollback.

Preview jobs must operate on isolated configuration snapshots.

Applying a configuration must verify that the preview revision is still current.

Reject obsolete previews when relevant system conditions have changed.

## 21.4 Configuration history

Maintain:

- Configuration revision.
- Timestamp.
- User identity where available.
- Changed fields.
- Previous values.
- New values.
- Safety impact.
- Validation result.

Support comparison between revisions.

Rollback must not automatically restore expired or revoked control authorizations.

---

# 22. SAFE UPDATE MANAGER

Priority: P1.

Integrate with supported Home Assistant update mechanisms where available.

Do not implement an unauthorized self-modifying update mechanism.

## 22.1 Update information

Display:

- Installed version.
- Available version.
- Release channel.
- Compatibility status.
- API changes.
- Database migration requirements.
- Configuration migration requirements.
- Known breaking changes.
- Restart requirements.
- Expected downtime where known.

## 22.2 Pre-update checks

Before an update, evaluate:

- Integration/engine compatibility.
- Database schema compatibility.
- Available storage.
- Backup availability.
- Active jobs.
- Current operating mode.
- Physical control ownership.
- Safe device-release requirements.

## 22.3 Update safety

Where supported:

- Pause new control actions.
- Cancel or drain relevant jobs.
- Preserve operational state.
- Create configuration and database backups.
- Release affected device control safely.
- Perform authorized update.
- Execute post-update health checks.
- Revalidate configuration.
- Revalidate device authorization.

If the platform cannot reliably coordinate these operations around an externally initiated update, document the limitation and implement conservative startup recovery.

## 22.4 Rollback

Provide documented rollback procedures for:

- Integration package.
- Compute image.
- Database schema.
- Configuration.
- Model artifacts.

Do not assume every schema migration is reversible.

Where backward migration is unsupported, restore a compatible verified backup.

Never restore expired authorizations as a side effect of rollback.

---

# 23. HEALTH CENTER AND NOTIFICATION CENTER

Priority: P1.

Create a unified diagnostic and notification interface.

Reuse existing Diagnostics Manager, Data Quality Engine, Resource Manager and Safety Manager.

## 23.1 Health Center

Display:

- Integration status.
- Worker status.
- API compatibility.
- Database integrity.
- Storage utilization.
- Sensor availability.
- Critical measurement freshness.
- Forecast availability.
- Tariff availability.
- Model health.
- Solver health.
- Resource pressure.
- Active jobs.
- Safety state.
- Configuration validity.

Provide:

- Diagnostic tests.
- Redacted logs.
- Recommended remediation.
- Home Assistant Repairs integration where appropriate.
- Exportable diagnostic bundle.

## 23.2 Notification Center

Support severity levels:

- Information.
- Recommendation.
- Warning.
- Critical.

Notification categories:

- Device availability.
- Data quality.
- Forecast problems.
- Tariff problems.
- Optimization problems.
- Predictive maintenance.
- Safety faults.
- Resource limits.
- Update availability.
- Model qualification.
- Configuration changes.

Support:

- Deduplication.
- Cooldowns.
- Acknowledgement.
- Notification history.
- Configurable notification routing.
- Home Assistant notification actions where authorized.

Do not suppress unresolved critical safety conditions through ordinary notification filtering.

---

# 24. SOFTWARE EMERGENCY STOP

Preserve and strengthen the existing software emergency stop.

The stop action must be immediately accessible to authorized users.

Do not require an additional confirmation dialog before blocking new EffiHavex control commands.

The emergency stop must:

- Immediately block new physical commands.
- Cancel applicable queued commands.
- Revoke affected authorizations.
- Trigger the appropriate configured control-release procedure.
- Record the event.
- Display current recovery status.

It must not indiscriminately switch off every connected device.

Clearly communicate that this is a software supervisory stop, not a certified hardware emergency stop.

Restarting or re-enabling autonomous control must require explicit authorization and appropriate requalification.

Test emergency-stop behavior under:

- Worker failure.
- Queued commands.
- Stale proposals.
- Active control leases.
- Integration restart.
- Communication loss.
- Configuration changes.

---

# 25. USER PERMISSIONS AND PRIVACY

Use Home Assistant user identity and supported authorization mechanisms.

Implement server-side authorization.

Never rely exclusively on hiding frontend buttons.

Suggested permission model:

- Read-only monitoring.
- Analytical operations.
- Configuration management.
- Model management.
- Device authorization.
- Physical control management.
- Emergency software stop.

Map these capabilities to supported Home Assistant authorization mechanisms.

Where Home Assistant does not provide sufficiently granular permissions, use the safest supported admin-only behavior and document the limitation.

Restrict access to sensitive information, including:

- Occupancy patterns.
- Device usage signatures.
- Private entity information.
- Energy history.
- Building characteristics.
- Credentials.
- Remote worker configuration.

Read-only users must not be able to invoke unauthorized configuration or control commands.

Do not expose sensitive entity data merely because it appears in the EffiHavex dashboard.

---

# 26. DEMO MODE

Priority: P1.

Extend the Simulation Engine with a complete demonstration environment.

Provide realistic synthetic reference configurations:

- Basic residential building.
- Building with PV.
- Building with PV and battery.
- Building with heat pump.
- Building with EV.
- Fully equipped smart home.

Demo Mode should allow users to explore:

- Dashboard.
- Energy flows.
- Forecasts.
- Tariffs.
- Battery behavior.
- Optimization.
- Block Studio.
- Strategy Studio.
- What If Lab.
- Backtesting.
- Model selection.
- Predictive maintenance.
- Safety states.

All demo data must be explicitly labeled SIMULATED.

Demo Mode must not:

- Access production actuators.
- Modify active building configuration.
- Pollute operational history.
- Create real control authorizations.
- Be confused with actual measured savings.

Use isolated storage namespaces and simulation clocks.

---

# 27. ENERGY INTELLIGENCE ASSISTANT

Priority: P3.

Prepare an optional conversational analytical interface.

Reuse existing intelligence engines.

The assistant must not become a separate financial calculation or physical control system.

Support future questions such as:

- Why did the battery charge at this time?
- Why was the battery not discharged?
- How much did energy cost this month?
- Which tariff would be more economical?
- Would a larger battery be beneficial?
- Why has heat pump consumption increased?
- How long could the battery support the building during a grid outage?
- Which appliances consume the most electricity?
- How accurate are PV forecasts?
- Why did the optimizer reject a particular action?

## 27.1 Initial implementation

Start with:

- Structured analytical queries.
- Deterministic explanation templates.
- Existing report interfaces.
- Existing What If scenarios.
- Existing Decision Records.

Do not require a large language model.

## 27.2 Future LLM integration

Prepare optional adapters for:

- Local language models.
- Local inference servers.
- Explicitly authorized cloud models.

Require data minimization and clear provenance.

The assistant must:

- Retrieve actual analytical results.
- Reference applicable calculations.
- Distinguish measurements from estimates.
- Distinguish simulations from actual results.
- Communicate uncertainty.
- Explain unavailable data.

Never fabricate measurements, device states, achieved savings or forecast results.

The assistant must not directly execute physical actuator commands.

Any future configuration proposal must follow existing Preview and Apply, authorization and Safety Manager mechanisms.

---

# 28. FRONTEND TECHNOLOGY

Preferred initial frontend stack:

- Lit web components.
- Strict TypeScript.
- Vite or esbuild.
- Vitest.
- Playwright.
- Appropriate accessibility testing.
- Lightweight charting library.

Record final technology choices as ADRs.

Verify current Home Assistant frontend extension interfaces.

## 28.1 Performance

Target an initial compressed frontend bundle of approximately 300 KB where technically feasible.

Treat this as a provisional engineering target.

Measure actual compressed size.

Support:

- Lazy-loaded views.
- On-demand chart rendering.
- Paginated tables.
- Downsampled time series.
- Efficient WebSocket subscriptions.
- Paused updates while views are hidden.
- Subscription cleanup.
- Memory-leak prevention.

Do not load all intelligence views and analytical datasets during initial panel startup.

## 28.2 Offline operation

Do not use runtime CDN dependencies.

Bundle required frontend assets locally.

Do not require external fonts, scripts or chart services.

Explicitly configured weather, energy-price and remote-compute providers are separate optional backend services.

## 28.3 Localization

Provide English and Polish localization.

Support:

- Localized labels.
- Date formats.
- Time zones.
- Currency formats.
- Decimal separators.
- Engineering units.
- Error messages.
- Help text.
- Accessibility descriptions.

Use translation-key coverage tests.

Do not hardcode user-facing strings throughout frontend components.

---

# 29. REUSABLE UI COMPONENTS

Implement a reusable frontend component library.

Required components include:

- EffiHavexShell.
- GlobalStatusBar.
- NavigationRail.
- DashboardGrid.
- EnergyFlowDiagram.
- EnergyMetricCard.
- ForecastChart.
- PlanTimeline.
- PriceStrip.
- BatteryGauge.
- ThermalZoneCard.
- DecisionCard.
- DecisionStateStepper.
- ModelCard.
- ModelComparisonTable.
- ConstraintChip.
- ResourceGauge.
- ComputeBackendBadge.
- DataQualityGauge.
- ReadinessIndicator.
- ProvenanceLegend.
- ConfidenceBadge.
- SafetyClassBadge.
- DiffPreview.
- ConfigurationEditor.
- DeviceMappingEditor.
- StrategyEditor.
- NotificationCard.
- DiagnosticStatusCard.

Every component must support relevant:

- Loading state.
- Empty state.
- Error state.
- Degraded state.
- Accessibility.
- Theme tokens.
- Responsive behavior.

Avoid duplicating similar components across modules.

---

# 30. BLOCK STUDIO ENHANCEMENTS

Preserve all previously approved Block Studio requirements.

Extend it with improved product usability.

## 30.1 Graph editing

Support:

- Drag-and-drop blocks.
- Zoom.
- Pan.
- Minimap.
- Search.
- Grouping.
- Reusable subgraphs.
- Alignment.
- Automatic layout where appropriate.
- Typed connection validation.
- Undo.
- Redo.
- Version history.
- Import and export.
- Templates.

## 30.2 Graph layers

Provide logical visualization layers:

- Physical energy topology.
- Measurement relationships.
- Device capabilities.
- Forecast data.
- Optimization constraints.
- Control intents.
- Safety boundaries.

These layers represent different views of the same authoritative system configuration.

Do not maintain contradictory topology definitions.

## 30.3 Live diagnostic mode

Allow users to inspect:

- Current block state.
- Input values.
- Output values.
- Data quality.
- Update timestamps.
- Units.
- Validation errors.
- Execution dependencies.
- Resource usage where measurable.

Clearly distinguish graph monitoring from physical control.

## 30.4 Templates

Provide configurable templates for:

- Grid-only building.
- PV building.
- PV and battery.
- Heat pump.
- Thermal storage.
- EV charging.
- Dynamic tariffs.
- Multi-device optimization.

Templates must be declarative and require appropriate mapping verification.

---

# 31. EXPORT CENTER

Provide centralized export functionality.

Support appropriate formats for:

- CSV.
- JSON.
- PNG chart exports.
- Configuration packages.
- Device Profiles.
- Block Studio graphs.
- Optimization results.
- Backtesting results.
- Investment reports.
- Benchmark results.
- Diagnostic bundles.

Export jobs must be resource-aware.

Sensitive information must be excluded by default.

Before exporting potentially sensitive data, display the included data categories.

Never include credentials or production access tokens.

---

# 32. IMPLEMENTATION PRIORITIES

Do not disrupt the established E00–E15 development roadmap.

Reconcile these new capabilities with the actual repository state.

## P0 — Foundation

- Marketplace-compatible packaging architecture.
- Manual installation packages.
- Native integration.
- Engine application.
- Versioned API.
- Secure worker pairing.
- Least-privilege architecture.
- New visual identity.
- Sidebar panel foundation.
- Smart Setup Wizard.
- Typed configuration.
- Data readiness.
- Safety authorization.
- Software emergency stop.
- Basic Preview and Apply.

## P1 — Product functionality

- Smart Dashboard.
- Device Compatibility Library.
- Strategy Studio.
- Model management.
- Configuration history.
- Health Center.
- Notification Center.
- Safe Update Manager.
- Demo Mode.
- Energy Savings Verification.
- Advanced frontend views.
- Export Center.
- Expanded Block Studio.

## P2 — Advanced intelligence and computing

- Compute Acceleration Manager.
- Distributed Compute Workers.
- GPU-specific packaging variants.
- Energy-aware computation scheduling.
- Predictive Maintenance.
- Advanced model benchmarking.

## P3 — Experimental capabilities

- Energy Intelligence Assistant.
- Optional local LLM integration.
- Optional cloud assistance.
- Advanced distributed learning.
- Reinforcement Learning extensions.

Priorities define implementation order and qualification expectations, not authorization to remove later requirements.

---

# 33. INTEGRATED DEVELOPMENT ROADMAP

Continue using existing stage identifiers.

## E00–E01

- Repository reconciliation.
- Architecture validation.
- Typed contracts.
- Safety foundations.
- Native integration.
- Compute worker API.
- Application packaging.
- New design tokens.
- Initial sidebar panel.
- Localization foundations.
- Simulated devices.
- Early installable package.

## E02–E03

- Data Quality.
- Meter Intelligence.
- Device discovery.
- Smart Setup Wizard.
- Data Readiness.
- Energy Flow.
- Market and Tariff configuration.

## E04–E05

- Forecasting.
- Digital Twin.
- Simulation.
- Demo Mode.
- Forecast visualization.
- Data Quality views.
- Smart Dashboard foundation.

## E06–E07

- LP.
- MILP.
- MPC.
- Strategy Studio.
- Optimization timeline.
- Backtesting.
- Strategy comparisons.

## E08–E10

- Explainable decisions.
- Model benchmarking.
- Shadow Mode.
- Safety Center.
- Decision History.
- Health Center.
- Device capability qualification.
- Safe update foundations.

## E11–E12

- Battery Health.
- Thermal Intelligence.
- Adaptive Learning.
- Advanced Model Selection.
- Device Compatibility Library expansion.
- Model qualification.
- Energy Savings Verification.

## E13–E14

- What If Lab.
- Investment reports.
- NILM.
- Device Signatures.
- Predictive Maintenance foundations.

## E15 and later

- Advanced ML.
- Compute acceleration.
- Remote workers.
- Energy-aware compute scheduling.
- Advanced distributed analytics.
- Optional Energy Intelligence Assistant.
- Optional cloud assistance.

Maintain parallel frontend, packaging and documentation tracks.

Do not delay mathematical engine development merely to complete every planned frontend view.

---

# 34. TESTING AND ACCEPTANCE CRITERIA

Preserve all previous AC, GAC and PAC criteria.

Add the following acceptance criteria.

## AC-003-01 — Packaging

The integration package contains all required runtime files and built frontend assets.

## AC-003-02 — Installation

Document and test supported local installation paths.

Do not claim actual Home Assistant OS installation success without evidence.

## AC-003-03 — Application security

Automated policy checks reject forbidden application permissions.

## AC-003-04 — Worker isolation

Compute workers possess no production actuator credentials or unauthorized control interfaces.

## AC-003-05 — Pairing

Pairing tests cover expiration, invalid codes, replay, rate limiting, rotation and revocation.

## AC-003-06 — API compatibility

Incompatible or unavailable workers trigger degraded operation without blocking Home Assistant startup.

## AC-003-07 — Visual identity

The new owner-approved color palette is implemented through centralized design tokens.

Obsolete graphite-and-turquoise defaults are removed from the primary interface.

## AC-003-08 — Accessibility

Core frontend views pass applicable contrast, keyboard-navigation and accessibility checks.

## AC-003-09 — Responsive design

Core views render correctly in desktop, tablet and mobile test layouts.

## AC-003-10 — Data provenance

Measured, estimated, forecast and simulated values are visually and semantically distinguishable.

## AC-003-11 — Offline frontend

The frontend operates without runtime CDN or external frontend service dependencies.

## AC-003-12 — Authorization

Unauthorized users cannot invoke protected configuration or control operations.

## AC-003-13 — Configuration preview

Safety-relevant configuration changes cannot bypass validation and authorization requirements.

## AC-003-14 — Rollback

Configuration rollback does not restore expired or revoked authorizations.

## AC-003-15 — Device compatibility

Unqualified Device Profiles cannot automatically enable autonomous physical control.

## AC-003-16 — Readiness

Missing mandatory prerequisites prevent activation of dependent capabilities regardless of aggregate readiness score.

## AC-003-17 — Strategy isolation

Strategy Studio cannot bypass the common Optimization Engine or Execution Gateway.

## AC-003-18 — Model selection

Unqualified models cannot become active safety-relevant production models.

## AC-003-19 — Compute acceleration

Each claimed accelerator backend has actual compatibility and benchmark evidence.

## AC-003-20 — Remote worker failure

Loss of a remote worker does not stop local monitoring and safety functionality.

## AC-003-21 — Predictive Maintenance

Statistical anomalies are not falsely presented as confirmed equipment failures.

## AC-003-22 — Savings Verification

Measured costs and simulated counterfactual savings are clearly distinguished.

## AC-003-23 — Demo isolation

Demo Mode cannot access physical actuators or modify production configuration.

## AC-003-24 — Emergency stop

An authorized stop action immediately blocks new physical commands without an additional confirmation dialog.

## AC-003-25 — Update recovery

Failed update or migration scenarios have documented safe recovery behavior and appropriate tested rollback paths.

## AC-003-26 — Localization

English and Polish translation-key coverage is verified.

## AC-003-27 — Resource efficiency

Frontend, worker and background job behavior remain within documented resource policies.

## AC-003-28 — No fabricated functionality

Unavailable features display explicit capability limitations rather than invented operational results.

## AC-003-29 — Privacy

Remote processing, cloud processing and sensitive exports require appropriate authorization and data minimization.

## AC-003-30 — Traceability

Every new requirement is mapped to implementation files, applicable tests and current status.

---

# 35. REQUIRED TEST SCENARIOS

In addition to existing tests, implement:

- Missing engine.
- Engine restart.
- Incompatible API version.
- Invalid worker credentials.
- Expired pairing code.
- Pairing replay.
- Excessive pairing attempts.
- Revoked worker.
- Unauthorized frontend request.
- Stale configuration preview.
- Concurrent configuration change.
- Failed configuration migration.
- Failed package update.
- Incompatible database rollback.
- Invalid imported Device Profile.
- Invalid imported Block Studio graph.
- Untrusted model artifact.
- Unauthorized remote worker.
- Remote worker disconnect.
- GPU backend unavailable.
- GPU backend numerical mismatch.
- Resource exhaustion.
- Frontend subscription cleanup.
- Hidden-panel resource usage.
- Mobile layout.
- Light theme.
- Dark theme.
- High-contrast theme.
- Keyboard navigation.
- Translation coverage.
- Demo-to-production isolation.
- Emergency stop during queued control.
- Emergency stop during worker failure.
- Misleading or incomplete data provenance.
- Incorrect savings attribution.

Do not weaken tests merely to obtain passing results.

Record exact executed commands and actual outcomes.

---

# 36. REQUIRED DOCUMENTATION

Create or update:

```text
docs/
    spec/
        SPECIFICATION_UPDATE_003.md

    branding/
        LOGO_AUDIT.md
        tokens.json
        BRAND_GUIDELINES.md

    ui/
        DESIGN_SPEC.md
        COMPONENT_INVENTORY.md
        NAVIGATION.md
        ACCESSIBILITY.md
        screenshots/

    development/
        PACKAGING.md
        MANUAL_APP_VALIDATION.md
        RELEASE_PROCESS.md
        FRONTEND_DEVELOPMENT.md
        WORKER_PROTOCOL.md

    architecture/
        DEPLOYMENT_ARCHITECTURE.md
        COMPUTE_BACKENDS.md
        DISTRIBUTED_WORKERS.md
        DEVICE_PROFILE_SCHEMA.md
        CONFIGURATION_REVISION_MODEL.md

    algorithms/
        DATA_READINESS.md
        ENERGY_SAVINGS_VERIFICATION.md
        PREDICTIVE_MAINTENANCE.md
        STRATEGY_SELECTION.md

    user_manual/
        INSTALLATION.md
        FIRST_SETUP.md
        DEVICE_CONFIGURATION.md
        RESOURCE_PROFILES.md
        SAFETY_AND_SHADOW_MODE.md
        BACKUP_AND_RESTORE.md
        TROUBLESHOOTING.md
```

Adapt this structure to the existing repository.

Avoid duplicating documentation that already fulfills the same responsibility.

---

# 37. INITIAL EXECUTION ASSIGNMENT

BEGIN ACTUAL IMPLEMENTATION NOW.

First:

1. Read AGENTS.md.
2. Read all available specifications.
3. Inspect the repository.
4. Determine current implementation status.
5. Inspect current frontend assets.
6. Locate the existing approved logo.
7. Inspect packaging files.
8. Inspect current integration and worker architecture.
9. Execute available baseline tests.
10. Record actual deficiencies.

Then:

1. Incorporate Specification Update 003 into the requirement traceability matrix.
2. Reconcile all new requirements with the existing roadmap.
3. Replace obsolete primary theme colors with the new authoritative palette.
4. Implement centralized design tokens.
5. Establish the responsive EffiHavex sidebar panel foundation.
6. Implement or improve application and integration packaging.
7. Implement version and compatibility reporting.
8. Implement secure worker communication foundations.
9. Implement typed configuration and capability reporting.
10. Establish the Smart Setup Wizard foundation.
11. Implement capability-specific Data Readiness contracts.
12. Extend the existing Safety Manager and emergency stop where necessary.
13. Create automated tests.
14. Build available development packages.
15. Validate all implemented functionality.
16. Update documentation and project status.

Continue through subsequent dependency-safe implementation increments.

Do not unnecessarily rebuild existing verified components.

Do not stop after producing a development plan.

Do not activate physical device control.

Do not connect to the owner's production Home Assistant without explicit authorization.

Do not publish repositories, release packages or container images.

Do not enable cloud communication by default.

Do not silently expand the project's scope beyond approved requirements.

---

# 38. SESSION HANDOVER

At the end of the development session, report:

- Current stage.
- Completed requirements.
- Partially completed requirements.
- Files created.
- Files modified.
- Architecture decisions.
- Visual identity changes.
- Packaging status.
- Frontend implementation status.
- Tests executed.
- Actual passed, failed and skipped counts.
- Build results.
- Known defects.
- Pending installation validation.
- Hardware validation status.
- Safety limitations.
- Performance limitations.
- Unresolved owner decisions.
- Current Git status.
- Exact continuation point.
- Recommended next development increment.

Persist these results in project documentation.

Another development agent must be able to continue without the original conversation.

---

# FINAL DIRECTIVE

EffiHavex AI must become a complete, professional intelligent building management and energy optimization product.

It must not be merely:

- A Python script.
- A collection of algorithms.
- A generic dashboard.
- A basic Home Assistant automation.
- A chatbot.
- A collection of disconnected modules.

Build one coherent platform combining:

- Native Home Assistant integration.
- Intelligent device discovery.
- Energy analytics.
- Physical building models.
- Mathematical optimization.
- Adaptive learning.
- Explainable decisions.
- Safe device control.
- Investment analysis.
- Predictive maintenance.
- Distributed computing.
- Professional user experience.

The primary visual identity is now Warm Sand & Indigo.

Preserve all previously approved intelligence capabilities.

Keep the system modular, local-first, hardware-independent and resource-aware.

Make advanced functionality accessible without forcing basic users to understand complex algorithms.

Use simulation before physical actuation.

Use mathematical verification before optimization qualification.

Use measured results before making performance claims.

Use explicit authorization before controlling devices.

Create real working software.

Test every implemented capability.

Document significant decisions.

Continue development autonomously wherever requirements and safety constraints permit.

**BEGIN IMPLEMENTATION IMMEDIATELY FROM THE EARLIEST INCOMPLETE DEPENDENCY-SAFE STAGE.**