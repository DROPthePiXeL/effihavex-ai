# Tariff profiles in Home Assistant

Open **EffiHavex AI → Tariffs** using a Home Assistant administrator
account. The integration can store up to eight named profiles. Choose
the active profile, review the changes and apply them to use its rates.
An older entry starts with an empty tariff catalog.

Configure the import and export price separately.

- **Manual.** Enter the amount in the profile currency per kWh. For
  example, enter `0.82` in a PLN profile for 0.82 PLN/kWh. A zero or
  negative price is supported.
- **Home Assistant entity.** Select an existing price sensor or numeric
  helper. Its numeric state needs an explicit price unit in the same
  currency as the profile. For example, `420 PLN/MWh` is read as
  `0.42 PLN/kWh`. The Polish `zł` symbol is accepted for PLN.
- **Unconfigured.** Leave a direction's rate empty if you do not have a
  price for it.

The Tariffs view refreshes current rates from selected entities while
visible. The entity price gets its age from when Home Assistant last
received the state. The default accepted age is one hour and can be
adjusted to the source's update cadence. Missing, stale, unavailable and
incompatible states leave that price unavailable. [Home Assistant state object](https://www.home-assistant.io/docs/configuration/state_object).

With valid grid power readings, the panel estimates import cost and
export value for up to one hour at the displayed power and prices. Positive
export value reduces net cost. A negative export value raises it. Net cost
is present when both prices are usable. The estimate assumes constant
power and price for the displayed number of whole minutes. It ends by
the next scheduled switch and uses the configured unit rates.
Billing windows, fixed charges and taxes depend on the supplier's
contract.

## Set up a weekly schedule

Edit a profile in **Tariffs** and add a schedule window. Use an IANA time
zone such as `Europe/Warsaw`. Select the days of the week and local start
and end times. The schedule can contain up to 24 nonoverlapping windows
per profile. Outside those windows the base rates apply.

- Use optional effective dates to limit when a window applies. The start
  date is included and the end date is excluded.
- Choose a manual amount, an entity, or the base rate for each direction.
  Leave at least one direction with an override.
- Use `24:00` to end a window at midnight. Split a window spanning midnight
  into a late-evening window and an early-morning window. Select the day on
  which each piece runs.
- Preview and apply. The view shows the active window and the next
  scheduled switch in the chosen zone.

The schedule uses the local clock for each real instant. A fall-back hour
can apply the same window twice. Minutes skipped when the clock advances
contribute no elapsed time. The integration stores the UTC time when each
catalog revision is saved. An entity price is still an observed current
rate governed by its freshness limit. [Python IANA time zones](https://docs.python.org/3/library/zoneinfo.html)

Use the future-price action in **Tariffs** to see the next 24 hours.
Each interval uses the saved tariff revision and publication time.
A blank amount identifies a missing manual rate or an entity with no
verified future price. The view keeps import and export gaps separate.
An older catalog without a save timestamp requires a fresh configuration
apply before it can produce a forecast.
