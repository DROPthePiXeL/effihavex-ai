# Changelog

## 0.4.6

- Package the shared comparison of flexible-load start times using published
  point forecasts and price windows. Worker API and wire schema stay at 1.

## 0.4.5

- Share the pure baseline forecasting model with the native HA integration.
  Keep the worker forecast API and chronological evaluation tools compatible.

## 0.4.4

- Package the shared, bounded compiler for future manual tariff windows.

## 0.4.3

- Package the shared calendar tariff rules and time zone resolution.

## 0.4.2

- Package the shared tariff profile contract and Decimal pricing primitives.

## 0.4.1

- Updated the bundled shared readiness contracts for split grid measurements.

## 0.4.0

- The application has the new identity `effihavex_engine`. See the
  Documentation tab for migration from a previous development app.
- The engine reports its version with API and wire schema information.
- English and Polish option descriptions include the new log level.
- The HA OS manifest targets amd64. ARM64 qualification is pending.

## 0.3.0

- CPU capacity detection and private TLS with a restricted same-host peer.
