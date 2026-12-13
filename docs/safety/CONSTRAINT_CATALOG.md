# Safety constraint catalog

E01 dispatches commands only to one in-memory electrical load in Simulation mode. Physical authorization and hardware qualification are pending. The [machine-readable catalog](constraints.json) records each constraint’s identifier, scope, source, severity, applicable device class, implementation and test evidence. The [master specification](../spec/MASTER_DEVELOPMENT_PROMPT.md) defines the requirements.

## Virtual execution constraints

| ID | Hard constraint | Current evidence |
| --- | --- | --- |
| `EHX-S01` | Only Simulation can dispatch to the virtual load. | Tests accept Simulation, reject other non-actuating modes and reject transitions to both physical control modes. |
| `EHX-S02` | The software stop latches for the simulation runtime, releases the virtual load and blocks new commands. | The mode and stop test exercises normal load operation, then verifies rejection after the stop. |
| `EHX-S03` | The lease must declare the virtual load, simulation owner and load-enable command class. The gateway requires its built-in simulated actuator. | Generated cases vary device scope. Another test rejects a different actuator type. Independent owner and command-class mismatch tests are pending. |
| `EHX-S04` | The lease revision must match the current configuration. | Tests reject the obsolete revision and accept a lease with the current revision. |
| `EHX-S05` | Dispatch time must fall between issuance and exclusive expiry. The lease lifetime is capped at five minutes. | Tests exercise a valid window and exact expiry. Direct tests for future issuance and overlong leases are pending. |
| `EHX-S06` | Command IDs and idempotency keys are recorded within the rolling virtual write window. | A replay test exercises composite duplicate detection. Tests varying the two identifiers independently are pending. |
| `EHX-S07` | The virtual actuator must report available. | Generated cases exercise both available and unavailable states. |
| `EHX-S08` | A configurable rolling 24-hour budget limits virtual writes. | Tests exhaust the budget and exercise expiration of the recorded write. |
| `EHX-S09` | The virtual load requires a Boolean setpoint. | Generated cases exercise a Boolean and an integer substitute. |
| `EHX-S10` | An applied decision requires matching simulated readback immediately after the write. | Successful dispatch covers positive readback. The mismatch branch awaits fault injection. |
| `EHX-S11` | A submission cannot move the dispatch clock backward. | A backdated submission is rejected after a later valid write. |

The seeded test runs 10,000 virtual command combinations and checks both the decision and the resulting in-memory load state. It varies mode, device scope, configuration revision, availability, lease expiry and value type. Its evidence is limited to those modeled predicates. Static tests check imports and Home Assistant service-call syntax across the integration, shared core and worker. The block graph test checks proposal-only outputs. [Safety tests](../../tests/test_foundation.py) · [Architecture tests](../../tests/test_architecture.py)

## Physical qualification

Safety class applies per physical capability. Class A requires independent evidence of native timeout or safe-state recovery. Class B requires an independent external watchdog or fallback controller. Class C persists after communication loss. Persistent control that could cause unsafe or materially undesirable behavior requires an independently verified fallback before autonomous operation.

The physical qualification requirements in the catalog cover authorization and revocation, device ownership, fresh critical readings, device and infrastructure limits, timing and write limits, verified readback, fallback, restoration and concurrent control. Each requires positive and negative evidence for the applicable capability. The physical software stop also requires cancellation, authorization revocation, qualified release and an audit record. Loss of Home Assistant or its communications requires the independently available fallback identified for that capability.
