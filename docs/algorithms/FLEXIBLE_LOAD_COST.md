# Flexible-load start comparison

The administrator supplies a positive constant power in kW, a duration
of 1–12 hours and a horizon of 1–24 hours. The first possible start is
the next full UTC hour. Each candidate covers consecutive half-open UTC
hours. A run must finish within the selected horizon.

## Input evidence

The comparison requests the [native forecast pair](DATA_READINESS.md#on-demand-pv-and-base-load-forecasts)
and looks up each published snapshot in the local store as of the comparison
time. Both IDs must match the generated report. The issue time, source,
revision, units, interval alignment, method and observation counts must
qualify. The issue must belong to the current UTC hour. The saved catalog
and its publication time supply price windows for the requested horizon.
The controller rechecks the mode, stop generation, selected sources, tariff
and deadline after asynchronous work. A result expires at the first start.

## Incremental cost

For each covered hour, let `L` be the requested power, `P` forecast PV
power and `B` forecast base load, all in kW. The requested load must be
excluded from the base measurement. Define

- `used_pv = min(L, max(0, P - B))`
- `extra_import = L - used_pv`

Power is constant within the hour. Split the hour at every price change.
For each part, multiply the duration in hours by
`extra_import × import_rate + used_pv × export_rate`. This is the change
in the site's energy bill compared with leaving the load off. A positive
export rate represents a credit forgone when the site uses its surplus.
Negative prices retain their sign. A rate is only needed for a nonzero
flow. A missing forecast, uncovered subinterval or missing required rate
excludes all overlapping runs.

The calculation accumulates Decimal amounts weighted by microseconds.
It ranks the totals before final division by the common time denominator.
The earliest complete start wins a tie. The savings estimate uses the
first start in the requested horizon as the reference. If that start
has no price, savings remain unknown. An independent test computes each
whole-horizon bill with and without the selected load and checks each
difference, including energy conservation and signed rates.

The calculation has no model of battery dispatch, equipment availability,
demand charges or forecast uncertainty. It provides a transient estimate.
It does not create an automation, modify a policy, log an executed action
or request any physical operation. Stored forecasts retain the usual
per-source limits. [Polish guide](../user_manual/STRATEGY_STUDIO_PL.md)
