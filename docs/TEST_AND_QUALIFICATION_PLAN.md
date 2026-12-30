# Test & Qualification Plan

## Staged Qualification Pipeline
`Software Validation -> Historical Backtesting -> Digital Twin Simulation -> Stress Testing -> Shadow Mode -> Hardware Qualification -> Controlled Deployment`

## Required Test Suites
- **Unit:** Schema/migration tests, `Q = m_dot * c_p * dT`, cash-flow validation fixture, unit-separated residuals.
- **Integration:** HA discovery, service schema inspection, event-driven sensor freshness, DST/15-30-60 min tariff intervals.
- **Safety:** Gateway bypass attempts, `L0` lock, simulation/shadow write-lock, conflict arbitration, stale-data rejection.
- **Fault Injection:** Missing/stale sensors, wrong units, comm loss, restarts, actuator failures, extreme weather, bad forecasts.
