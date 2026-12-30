# EffiHavex AI Navigation (5 Groups / 33 Views)

Canonical runtime status lives in [MODULE_STATUS.json](../MODULE_STATUS.json) (synced byte-for-byte to `custom_components/effihavex_ai/module_status.json`). All views are read-only or advisory/simulation only (`physical_control_supported = false`).

## Monitor (`monitor`)
| Route ID | Status | Notes |
|---|---|---|
| `overview` | Operational | Adaptive multi-utility Building Overview card (`building-overview.js`), live readings, readiness check, Recorder coverage |
| `energy-flow` | Operational | Split/signed flows + lazy inline SVG energy flow (`charts.js`) |
| `forecasts` | Operational | 24 h PV & base-load forecasts, weather attenuation, `solar_night_mask`, P10–P90 SVG band |
| `data-quality` | Operational | Per-role freshness, validity, and `DataQualityScore` |
| `meter-intelligence` | Operational (read-only) | 3-phase power/V/I/energy balance, counter diagnostics, billing aggregation note & optional mapping |

## Optimize (`optimization`)
| Route ID | Status | Notes |
|---|---|---|
| `optimize` | Operational | Advisory recommendation, `DecisionExplanation` (PL/EN), validity & manual disposition |
| `strategy-studio` | Operational | Single-load timeline + multi-load planner (optional Tier B `joint_load_schedule` offload) |
| `tariffs` | Operational | Manual/entity rates, calendar windows, Polish net-billing statutory presets & holiday banner |
| `battery-health` | Operational (read-only) | EFC, wear economics, honest SOH provenance, BMS telemetry & optional sensor mapping |
| `thermal-intelligence` | Operational (read-only) | 1R1C baseline vs 2R2C slab model status, heat demand estimate |
| `decision-history` | Operational | Bounded local advisory decision audit log |

## Intelligence (`intelligence`)
| Route ID | Status | Notes |
|---|---|---|
| `digital-twin` | Operational (WP10) | Interactive SVG Building Relationship Explorer (`relationships.js`), topology & measurements |
| `ai-learning` | Experimental | Recorder retrospective forecast lab |
| `model-selection` | Experimental | Mode/challenger selection, **Model Change Preview** card & emergency rollback |
| `model-benchmark` | Experimental | Holdout MAE/RMSE comparison |
| `device-signatures` | Experimental | Read-only step-event detector (non-clearing gaps) |
| `predictive-maintenance` | Operational (WP13, read-only) | 8 lightweight anomaly rules & Device Intelligence cold-start/provenance view (`predictive-maintenance.js`) |

## Laboratory (`laboratory`)
| Route ID | Status | Notes |
|---|---|---|
| `what-if` | Operational (modeled) | Causal scenario comparison, Polish net-billing & battery wear cost |
| `backtesting` | Planned | Backend `backtest.py` / worker `mpc_backtest` exist; dedicated view pending |
| `simulation-lab` | Planned | Backend `simulation.py` exists; dedicated view pending |
| `block-studio` | Experimental | Typed rule graph editor |
| `energy-savings-verification` | Operational (WP13, read-only) | HDD-normalized baseline vs actual/simulated/unverifiable savings & Decision Centre (`savings-verification.js`) |

## Management (`management`)
| Route ID | Status | Notes |
|---|---|---|
| `device-management` | Operational (WP10) | Installation inventory, room comfort editor, reusable device detail (`relationships.js`) |
| `setup-wizard` | Operational (WP10) | 6-stage resumable Building Setup Wizard (`wizard.js`) |
| `device-compatibility` | Operational (read-only) | Generic HA, Deye, Felicity, Chint DTSU666 profiles & reference fixtures (`hardware_verified = 0`) |
| `safety-shadow` | Experimental (WP13) | Opt-in Shadow journal, Autonomy Levels L0–L3 (L3 locked), Dry-Run Validator & SafeControlGateway simulation controls |
| `resources-compute` | Operational (WP10) | CPU/RAM gauges (`resources.js`), Tier A/B backend matrix, Frigate coexistence pressure |
| `health-center` | Operational (WP13) | Water, Gas/Fuel, Comfort, Lighting, Anomalies, Multi-Domain What-If, 5-slider Optimization Preferences, Comfort Profile & utility breakdown SVG (`health-center.js`) |
| `notification-center` | Planned | Pending panel view |
| `update-manager` | Planned | Pending panel view |
| `export-center` | Planned | Pending panel view |
| `diagnostics` | Operational | Build info, module registry, worker status, sanitized JSON export & API timings |
| `system` | Operational | Advisor settings (expert params inside `<details id="advanced-settings">`), sensor discovery, theme & version |
