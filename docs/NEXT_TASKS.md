# Development queue

| Order | Work package | Next implementation or validation |
|---|---|---|
| Checkpoint 0.8.1 | WP1 and WP4 | Capability-backed navigation, minimized development diagnostics, Fast Gate and future windows from saved manual rates validated locally. |
| Checkpoint 0.8.2 | WP2 advisory mapping | Role-specific sensor hints, rationale, confidence and duplicate detection in Settings. Explicit administrator mapping and polarity controls. |
| Checkpoint 0.9.0 | WP3 live monitoring | Energy Flow and Data Quality report normalized live readings for mapped advisory sources, per-role freshness and split grid degradation. |
| Next | WP5 | Map explicit PV and base-load inputs, qualify the bounded historical series and expose the existing forecast engine with provenance and gap handling. Protect the Tier A event loop. |
| Remaining | WP2 broader setup | Add device and area correlation, a whole-building wizard, declarative profile validation and revision rollback. |
| Deferred | WP4 | Provider-sourced future schedules need explicit delivery intervals, observation or publication evidence, and separate fixtures. |
| Deferred | WP8 and WP9 | Isolated HA OS and N100 qualification, GPU and LAN worker evidence, license/SBOM, and 168-hour endurance. |

Check the owner issues first. Keep future device command activation
outside the accelerated phase. Coverage remaining for each work package
is tracked in [MODULE_STATUS.json](MODULE_STATUS.json).
