# Acceptance Criteria

- **Canonical Home Model (`P01`):** Versioned schema validation, migrations, draft/validate/approve/publish/rollback, zero hardcoded equipment.
- **Safety & Control Gateway (`P08`):** 100% of actuator commands pass through the gateway; `L0` default on new devices; zero live dispatches in simulation/backtest/shadow modes.
- **Conservation & Accounting (`P03`/`P05`/`P09`):** Sankey/energy balances conserve inputs, outputs, storage deltas, exports, and losses; zero double-counting of savings.
- **Financial Engine Validation Fixture (`P09`):**
  - Input: CapEx EUR 14,500, constant net savings EUR 2,180/yr, 15-year horizon, 5% discount rate.
  - Expected approx.: Simple payback ~6.65 yrs, Discounted payback ~8.3 yrs, NPV ~EUR 8,128, IRR ~12.4%.
  - Must also handle undefined IRR, multiple IRRs, negative NPV, and non-payback cases.
