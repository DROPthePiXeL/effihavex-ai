# Data readiness

The EHX-215 readiness contract evaluates one capability against its required
evidence. Every failed prerequisite blocks readiness and has a machine-readable
reason code. Reports carry the assessment time in UTC, the configuration
revision, and the schema version. Live readiness reports reference a signal
role such as `grid_power` without including sensor names, entity IDs, or values.

## Live advisory

Flexible-load advisory requires signed grid power or a compatible pair
of directed import and export power signals. Battery advisory also
requires distinct battery power and state-of-charge signals. A Home
Assistant observation is normalized to kW or percent by the existing
measurement pipeline. Missing, stale, future, incompatible, estimated, and
invalid readings block readiness. The battery timestamps must be within ten
seconds of one another by default. The readiness check and advisory policies
share these rules. An observation at the configured maximum age has expired.

A ready report means the inputs can be evaluated. Available export, configured
battery limits, and other strategy constraints still determine whether the
policy recommends an action. A deployment needs the owner to verify the meter
boundaries and sign conventions during setup.

### Separate grid directions

The split grid mapping uses two distinct measurements of the same
connection, one magnitude for import and one for export. The measurement
pipeline converts compatible power units to kW and checks each reading
separately. A negative magnitude blocks the mapping evaluation. A zero
value is valid.

Net grid power is calculated as `P_import - P_export`, with positive net
power representing import. A flexible load requires sufficient net export
after subtracting any measured import. The composed result keeps both
measurement IDs and the older timestamp. Freshness and recommendation
expiry therefore account for the older input. The two measurements must
be at most ten seconds apart by default. With a battery, the same limit
applies across all four source timestamps, including the individual
import and export measurements.

## Live monitoring

Energy Flow and Data Quality use saved grid and optional battery mappings
and evaluate the shared normalization rules independently of advisory
recommendations. The normalized quantities are kW for power and percent
for SOC. A signed meter provides measured net grid power and derived
directional magnitudes. Split meters provide measured directional
magnitudes and derived net grid power. The derived net uses two valid,
distinct observations with at most ten seconds of timestamp skew.

Each source is evaluated at a UTC instant using Home Assistant's
`last_reported` time. A reading is valid before its report time plus
the configured maximum age. At that boundary it expires. A derived
result with two inputs inherits the earlier expiration. Individual
usable readings can appear in a partial snapshot. A missing or
unusable reading remains unavailable. A zero value represents a
valid observation or calculation.

The view reports instantaneous values for these named signals through a
read-only path. Whole-building energy balances, PV generation and total
consumption require their own source mappings and evidence.

## Recorder history coverage

The advisory panel can request an administrator-only coverage report for
the current configuration. It checks the seven days ending at the start
of the current UTC hour. It reads Home Assistant's hourly arithmetic
statistics for up to four explicitly selected sensors, after checking
that each statistic has the expected unit dimension. A directional power
bucket needs a nonnegative minimum, and an SOC bucket needs its range to
stay within 0–100%. The report returns the number of eligible hourly
buckets and the first and last eligible bucket start times for each
configured role. Recorder data collection uses the existing Home
Assistant settings. [Home Assistant long-term statistics](https://www.home-assistant.io/docs/configuration/long-term-statistics/).

The report checks at most 168 hourly rows per sensor. The newest bucket
can be absent until Recorder compiles it, and sensors without compatible
hourly statistics can show zero buckets. Each reported bucket attests to
an available aggregate. It cannot establish sampling cadence, continuity
within that hour, or synchronization between sensors. Recorder may be
unavailable, and current advisory recommendations still use live checks.
The response carries no entity IDs, raw values, or copied history.

## Historical and model evidence

The shared contract defines prerequisites for PV and consumption forecasts,
price, battery and thermal optimization, a building digital twin, heat pump
COP, battery SOH, NILM, adaptive learning, investment analysis, Shadow Mode,
and the two physical control modes. These checks are independent of live
advisory. For example, PV forecasting requires evidence of historical coverage
and forecast accuracy. Price optimization requires a valid tariff. Physical
control also requires a qualified device profile and owner authorization and
is blocked in this release.

Each prerequisite is assessed by its owning subsystem. Historical coverage can
use the existing `historical_coverage` calculation, while forecast accuracy
uses the forecast engine's rolling-origin evaluation. The readiness contract
consumes their assessment results and rejects mismatched capabilities,
prerequisites or revisions, future assessments, and expired or insufficient
evidence. No score can override a
missing prerequisite. Thresholds belong to each algorithm and measured
equipment class. The Recorder coverage report is informational. Automatic
model qualification and production control activation remain outside the
readiness workflow.

Contract and independent numeric examples are verified in
`tests/test_core_readiness.py` and `tests/test_core_split_grid.py`. Live
read-only policy behavior is also covered by
the Home Assistant integration tests when run with the pinned Linux harness.
`tests/test_advisory_history.py` exercises the Recorder adapter against a
local in-memory Recorder in that same harness.

## On-demand PV and base-load forecasts

An administrator explicitly maps up to two distinct nonnegative power
sensors. The forecast query uses the last 336 completed UTC hours per
role. Eligible Recorder statistics carry arithmetic power means in W
or kW with compatible finite minima and maxima. Each accepted hourly
mean becomes a kW observation. Extraction completion supplies a conservative
availability timestamp for this issue. A live history query cannot establish
which revisions were available to earlier forecasts.

The local baseline evaluates 24 consecutive hourly intervals starting
at the next UTC hour. It groups observations by wall-clock hour in the
Home Assistant time zone. The median for the matching weekday and hour
takes precedence when at least three observations qualify. This can occur
within 14 days when a local hour repeats at the autumn clock change.
Otherwise the daily median requires at least three observations for the
hour. For base load alone, a missing profile can use the latest hourly mean
when the forecast interval starts within six hours of that observation's
end. Other unsupported intervals are gaps. Valid zero estimates survive.

Only supported point estimates enter the local SQLite forecast history,
with at most 720 snapshots per role per configuration entry. The issue
time, input and configuration revisions, model and method identify the
basis of each forecast. Requests using the same configuration can reuse
a successful result for up to five minutes within the same UTC hour.

Each newly generated report checks up to 72 recent stored forecast issues
per role against the eligible completed hours in the same 14-day Recorder
window. Only the matching configuration revision qualifies. For a given
hour, the comparison uses the latest eligible prediction available by the
start of that hour. This counts each observed hour once even when forecast
horizons overlap. The score is the mean absolute difference between
forecast and measured hourly power in kW. The panel shows the score and
the number of matching hours when at least one pair is available.
This comparison uses archived predictions and requires no retrospective
model fitting. Calibrated prediction intervals remain open.
[Polish setup guide](../user_manual/FORECASTS_PL.md)
