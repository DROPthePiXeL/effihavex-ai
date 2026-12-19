# Changelog

## 0.11.0 development

- Enable Strategy Studio in the administrator panel. Compare uninterrupted
  runs of 1–12 hours within a 24-hour horizon using published PV and
  base-load forecasts and the saved tariff calendar.
- Show grid purchases, displaced PV exports, incremental costs, missing
  inputs, earliest lowest-cost start and estimated savings against the
  first hour. Expire the comparison at that hour.
- Reject stale inputs and honor the supervisory stop. The comparison
  creates no device schedules. Engine 0.4.6 includes the shared cost logic.

## 0.10.0 development

- Enable Monitor → Forecasts for administrators. Save separate PV and
  base-load power sensors and request 24 hourly estimates from local
  Recorder statistics. Display HA time, data gaps, kW and sample counts.
- Compare earlier published estimates with completed hours. Report mean
  absolute error in kW and the number of matched hours per signal.
- Share the baseline model with Engine 0.4.5. The native integration
  works on its own and keeps forecasts separate from device control.

## 0.9.0 development

- Show live grid power, available directional readings and mapped battery
  readings on the monitoring views when recommendations are disabled or stopped.
- Show measurement status, source reporting time and expiry in Data Quality.
  Keep valid zero, distinguish partial readings and suppress unavailable net
  values when split sensors disagree in timing or fail validation.

## 0.8.2 development

- Suggest live Home Assistant sensors for signed or directional grid power,
  battery power and battery state of charge. Explain matching metadata and
  retain manual mapping. Reject duplicated active assignments before apply.
- Register each panel asset revision with a distinct custom element name.
  Show the integration version in the overview and include the frontend
  fingerprint in native Home Assistant diagnostics.

## 0.8.1 development

- Correct the Digital Twin validation reference in the capability
  registry and check that all registry test references exist.

## 0.8.0 development

- Add capability-backed navigation and an administrator diagnostics view
  with a minimized report, build information and non-actuating banner.
- Compile bounded future UTC price windows from saved manual tariff
  rules, with explicit gaps for unpublished or unverified future rates.
- Add Fast Gate, resumable module and task status, and a checked local
  build manifest.

## 0.7.0 development

- Add weekly tariff windows with a selected IANA time zone, optional
  effective date ranges and independently inherited or overridden prices.
- Show the active window and next scheduled switch. Cap the displayed
  estimate at the next switch, accounting for DST clock gaps and folds.
- Record the UTC tariff catalog save time and preserve older flat profiles.

## 0.6.0 development

- Add versioned tariff profiles with independently configured manual or
  entity-sourced import and export prices.
- Show current rate provenance and freshness, including missing or
  mismatched entity data, and an indicative one-hour energy cost.
- Preview tariff revisions before saving the active profile and rates.

## 0.5.0 development

- Accept separate directional grid power sensors alongside the existing
  signed meter. Gate recommendations on distinct, aligned measurements.
- Show measured direction values and derived net power in the panel.
- Add an on-demand Recorder history coverage check for saved sensors
  with row bounds, versioned responses and administrator authorization.
- Read signed advisory settings saved before the split mapping was added.

## 0.4.1 development

- Register the administrator sidebar when the Home Assistant frontend loads
  after the integration, and report the server-side panel status in diagnostics.
- Document the direct panel URL and troubleshooting for existing 0.3 and
  0.4 installations.

## 0.4.0 development

- Added recommendations from live Home Assistant sensors for a flexible
  load or a battery, with hard input readiness requirements and proposal
  expiry.
- Added the local Warm Sand & Indigo sidebar, live setup, settings preview,
  activity journal and persistent supervisory stop.
- Added independent readiness contracts for data, analytical and control
  capabilities and an additive migration for the advisory journal.
- Added separate local integration, compute app and standalone LAN
  deployment archives, with a compatibility handshake and checksums.

## 0.3.0 development

- Added versioned hardware inventory, hardware classes, startup profile
  recommendations and bounded Extended and custom resource budgets.
- Added independent worker concurrency, CPU-first benchmark-gated backend
  selection, portable model inference and structured fallback.
- Added optional LAN mutual TLS and pseudonymized remote dataset summaries
  with dedicated certificates and access-scoped jobs.
- Added HA OS privilege auditing, hardware-attributed benchmarks and
  CPU/accelerator tolerance checks.

## 0.2.0 development

- Added S2 MILP planning for battery, heat pump and DHW, with independent
  simulator validation, minimum on and off times, and terminal limits.
- Added causal S1 rolling replay with published forecast and tariff
  vintages, realized demand peak, a PV self-consumption baseline and
  idle fallback.
- Exposed typed baseline forecasts through the authenticated worker
  scheduler and recorded client-side availability for forecast storage.
- Added the S2 benchmark and a reproducible offline strategy comparison.

## 0.1.0 development

- Added the initial Home Assistant integration with native setup, simulation controls, telemetry acquisition options and diagnostics.
- Added versioned engineering, safety, block graph, storage, and worker foundations.
- Added independent measurement, meter balance, tariff, forecast, electrical simulation and thermal calibration code.
- Added development packaging and automated verification, including the Home Assistant lifecycle harness.
