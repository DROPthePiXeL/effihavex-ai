# Technical decisions

| Decision | Status | Record |
|---|---|---|
| Two-tier architecture and self-contained integration directory | Adopted provisionally | [ADR-001](adr/001-two-tier-architecture.md) |
| Tier A SQLite, versioned rows and local vintage availability | Implemented | [ADR-002](adr/002-operational-storage.md) |
| Private bounded worker development protocol | Implemented | [ADR-003](adr/003-development-transport.md) |
| Synthetic tariff contract and report precision | Implemented | One Decimal engine supplies both exact settlement and cost coefficients. Currency precision, final rounding, fixed charges and demand charges are explicit. |
| Live tariff price profiles | Implemented for development | The administrator configures the price source for each direction. Tier A validates the selected entity's currency, unit and report age and uses the existing Decimal conventions for an indicative one-hour valuation. [Tariff profiles](user_manual/TARIFF_PROFILES.md) |
| Tariff effective windows and calendar clocks | Implemented for development | Rules select local weekday and minutes. Effective dates and clocks use half-open ranges. Validate nonoverlap and choose the next transition in UTC using the configured IANA zone. Persist the catalog save time separately from effective dates and the entity's report time. [Tariff profiles](user_manual/TARIFF_PROFILES.md) |
| Optional S1 and S2 solvers | Implemented | SciPy/HiGHS in a separate process with validated JSON results, a HiGHS limit and a killable wall deadline. The S1 LP produces a bound. MILP proposals pass independent engineering checks. [Solver references](research/REFERENCES.md#optional-numerical-solver) |
| S2 commitment boundaries and causal replay | Implemented for development | [ADR-004](adr/004-s2-and-causal-replay.md) |
| Single-load comparison in Strategy Studio | Implemented for development | Reuse the saved tariff compiler and published point forecasts. Enumerate at most 24 starts and 256 rate windows in one executor job per entry. Use Decimal for incremental imports and displaced exports. Exclude every incomplete run and break cost ties by earliest start. The transient comparison cannot submit a proposal or a device command. Tier B retains numerical scheduling. No new runtime dependencies. [Cost model](algorithms/FLEXIBLE_LOAD_COST.md) |
| Hardware scaling and worker topologies | Implemented for development | [ADR-005](adr/005-hardware-scaling-and-worker-topologies.md) |
| Live read-only advisory | Implemented for development | Tier A applies bounded immediate policies to EHX-215-normalized observations. Tier B remains the owner of scheduled numerical optimization. HA administrators choose and validate sensors and acknowledge any manual outcome. |
| Split grid measurements and Recorder coverage | Implemented for development | Normalize and validate each directed sensor before subtraction. Recorder reads hourly aggregates on its executor for saved roles. Coverage is scoped to the configuration revision. [Data readiness](algorithms/DATA_READINESS.md) |
| Live monitoring snapshot | Implemented for development | Use the dashboard's single normalized observation per mapped role. Limit the report to four readings and one grid summary. Expire each value from its report time. Grid aggregation uses the shared split-grid assessment. [Data readiness](algorithms/DATA_READINESS.md) |
| Native historical forecasts | Implemented for development | A single on-demand calculation per entry runs on CPU using Recorder and HA executors. The shared standard-library baseline needs no new runtime packages, credentials or command path. Bound input to two selected sources and 336 hours each, output to 24 hourly estimates per source and memory to one cached report. Retain up to 720 issues per role. Score up to 72 recent issues per role by publication time and configuration revision. [Forecast provenance](algorithms/DATA_READINESS.md#on-demand-pv-and-base-load-forecasts) |
| Configuration preview and apply | Implemented for advisory | [Configuration revision model](architecture/CONFIGURATION_REVISION_MODEL.md) |
| Public source licensing | Owner decision pending | [Owner decisions](OWNER_DECISIONS_NEEDED.md) |

Tier A, the domain library and the worker service add no third-party
runtime packages. SciPy and NumPy are optional dependencies for the
local optimizer. Home Assistant and the pinned pytest tools are development
dependencies. The optional time zone data wheel allows reproducible
Windows DST tests. The published distribution of any dependency, image or
component requires verification before release.
