# ADR-005 Hardware scaling and worker topologies

Implemented for development. Qualification remains tied to the measured
hardware, runtime, device and driver.

Classify observed CPU capacity and memory as HC0, HC1 or HC2. Track HC3 as
an accelerator inventory label alongside that CPU class. Identify an
observed Intel N100 independently. Detect resources before setup and
worker startup. Respect CPU affinity and Linux cgroups and reserve
host capacity. Extended and custom budgets use current effective limits.

Scale primarily by running independent jobs. A bounded worker pool and
CPU batch benchmark provide separate measurements for per-job latency
and completed jobs per second. Ordinary MPC remains a single-threaded
CPU solve in its own process. GPU inference uses a separate, deadline-
bound child and locally approved data-only files with matching feature
order. The registry admits an accelerator only after matching hardware
and workload evidence, configured budgets and adequate current headroom.
It compares results against a CPU implementation using declared
tolerances. A failed gate returns CPU or a structured error.

The local HA OS app has only its read-only app configuration mount.
The same-host topology uses loopback or exact-peer private TLS. The LAN
topology is an explicit outbound client configuration with verified
server identity, client certificate authentication and pinning, and a
dedicated bearer token. Remote jobs use bounded, pseudonymized dataset
summaries. The CPU HA OS image imports no accelerator runtimes.

I1–I8 remain in force. Physical authorization and validators stay in
Tier A, independent of all worker availability.
