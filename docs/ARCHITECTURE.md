# Architecture

```mermaid
flowchart LR
  HA[Home Assistant entities and options] --> A[Tier A runtime]
  HA --> Q[Opted-in telemetry normalization]
  Q --> DB[(Operational SQLite)]
  A --> G[Safety and execution gateway]
  G --> V[Virtual load]
  A -. optional authenticated client .-> W[Tier B development worker]
  W --> J[Bounded analytics scheduler]
  M[Offline models and simulations] --> C[Shared domain]
  A --> C
  J --> C
```

Tier A owns Home Assistant lifecycle, simulator state, configuration and
approved telemetry. It runs on its event loop and uses an executor for
operations that block. The Simulation mode clock advances when the user
presses the dedicated entity button. The virtual switch passes through
lease and safety validation. Leaving Simulation clears the effective load
until an explicit command in the new session.

Tier B answers health, heartbeat and capability requests and executes
bounded series statistics and baseline forecast jobs. The client attaches
local forecast receipt time after revision and interval checks. S1 and
S2 optimization run as offline APIs through an isolated HiGHS subprocess.
The typed graph compiler has a deterministic order and can validate
compatible data port connections.

The host report supplies profile suggestions and a worker limit with
headroom. Authenticated health advertises a limited summary of capacity
while local diagnostics can show device inventory. A bounded pool can
run independent jobs. CPU execution remains the default. Optional
accelerated jobs run in Tier B with benchmark and tolerance gates.
Remote LAN access uses a separate mutual-TLS configuration on the
same API and only accepts minimized dataset summaries. [ADR-005](adr/005-hardware-scaling-and-worker-topologies.md)

The shared domain owns contracts, engineering conversions, time and energy
semantics, acquisition quality, meter counters and declared topology.
Tariff inputs are published vintages of explicit windows. Settlement and
optimizer cost projections come from the same immutable tariff schedule.
The S1 replay selects visible vintages at each boundary, carries the
simulated battery state forward, and settles realized grid flows over
the declared billing window.
