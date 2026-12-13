# Review findings register

| Finding | Status | Evidence and follow-up |
|---|---|---|
| Historical source files absent | Open | [Missing specification register](spec/MISSING.md). |
| Runtime HA APIs drifted | Corrected | Device parent registration uses the currently supported registry identity field; Linux HA test evidence is in [TEST_REPORT.md](TEST_REPORT.md). |
| Advisory panel could be skipped when frontend started later | Corrected in 0.4.1 | Scoped component-loaded listener waits for frontend and is removed on entry unload. Diagnostic export reports server-side registration status. |
| Upstream Windows harness needs POSIX modules | Resolved for development | The Linux WSL harness requires no compatibility shim. |
| Legacy forecast vintage lacks receipt evidence | Mitigated | Schema migration preserves legacy content and excludes it from historical replay until availability is explicitly supplied. |
| Resource targets are shared-host goals | Open | Queue bounds are tested. Hard CPU or memory enforcement, stress tests, and host contention qualification remain open. |
| Private local TLS could be misconfigured as a LAN listener | Corrected | Non-loopback local TLS now requires an exact permitted peer. Remote jobs require cert trust, pinning and minimized data. |
| The OpenVINO ORT plugin missed a runtime DLL | Corrected for this host | The direct OpenVINO adapter ran successfully on Intel UHD Graphics. The current model is slower than the CPU path. |
| Accelerated production workloads lack qualification | Open | CUDA execution, measured energy, reference hardware and physical contention evidence remain pending. |
| Default S2 gap target misses its wall budget | Open | Improved constraint formulation and measured independent replay. The development benchmark can accept a wider gap explicitly. The default policy continues to return an empty schedule for rejected incumbents. |
| Simulated plans lost curtailment or exceeded a configured import cap | Corrected | Replay accounts for requested curtailment, load priority, and the tighter of declared and realized grid capacities. Negative export tariff and capacity regressions exercise both cases. |
| Malformed planner results previously bypassed replay fallback | Corrected | Runtime types and validator failures produce an idle replay decision. |
| Public artifacts need package and license decisions | Open | [Owner decisions](OWNER_DECISIONS_NEEDED.md). |
| HA state timestamps express the report received by Home Assistant | Bounded | The frontend presents the timestamp and measured origin. Upstream device freshness still depends on the source integration. Stale or unavailable HA observations block proposals. |
| Existing logo approval has no source artifact in this workspace | Open | [Logo audit](branding/LOGO_AUDIT.md). |
| HA configuration and SQLite audit use separate persistence | Open | Settings already applied in HA can outlast an audit-write failure. The runtime exposes storage health and requires an audited evaluation before showing a new proposal. Recovery of configuration history across both files remains open. |
