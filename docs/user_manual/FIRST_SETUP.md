# First setup with live Home Assistant sensors

Install the integration on the test Home Assistant instance following the
[local installation steps](../../README.md#try-the-integration). Sign in as an
administrator and open **EffiHavex AI** in the sidebar. The initial setting
can be Monitor.

## If EffiHavex AI is missing from the sidebar

1. Open **Settings → Devices & services → Integrations → EffiHavex AI**
   and check the version below its name. The sidebar panel first shipped
   in version 0.4.0. Use the latest integration ZIP to update from 0.3.x
   or 0.4.0. Back up the configuration, replace the integration directory
   under `custom_components/effihavex_ai`, then restart Home Assistant
   Core. The installed files should include `manifest.json` and
   `panel/advisory-panel.js` directly under that directory and its
   `panel/` subdirectory respectively. The existing config entry is
   reused after restart.
2. Sign in with a Home Assistant administrator account and open
   `/effihavex-ai` on your usual Home Assistant address. The integration
   page can also show an **Open EffiHavex AI** button when the panel has
   been registered for that account.
3. If the direct address opens, restore the shortcut using **Profile →
   Appearance → Edit sidebar**. [Home Assistant sidebar instructions](https://www.home-assistant.io/dashboards/customizing-the-sidebar/)
4. If the direct address fails for an administrator, check **Settings →
   System → Logs** for `effihavex_ai`. Since 0.4.1 the integration diagnostics
   also report the server-side `data.panel.status`. It can be
   `registered`, `waiting_for_frontend`, or `registration_failed`. Share
   the installed version, status and any single relevant log line when
   troubleshooting.

## Set up recommendations

1. Open **EffiHavex AI → System → Settings** (**Ustawienia**). Choose
   how your grid connection reports power.
   **One signed power sensor** uses the direction you set as positive.
   Check its sign against a known import or export period.
   **Separate import and export measurements** uses two distinct sensors
   for the same connection. Each reports a nonnegative power magnitude.
   A cumulative energy counter in kWh has a different purpose. Select
   instantaneous power sensors in W or kW.
2. Review the sensor suggestions in the active source lists. Check their
   rationale and any conflicts. The confidence level describes the
   strength of the matching sensor metadata. Confirm the actual meter or
   battery behind the entity before using it.
3. Select a suggested source or choose a compatible sensor manually.
   Use a distinct entity for each required role, even when a sensor
   appears in several lists. Resolve conflicts in role or unit before
   previewing the mapping. With separate sensors, check that they report
   within 10 seconds of one another. The panel shows each direction and
   calculates net power as import minus export. Existing single-sensor
   settings remain valid after updating.
4. For a flexible load, enter its expected additional draw and a reserve
   in kW. A recommendation becomes possible when measured export covers
   both. For a battery, select battery power and state of charge, confirm
   the sign during known charging or discharging, and enter usable
   capacity, SOC bounds, power caps and discharge efficiency. The
   proposal expresses an absolute AC setpoint with a charge or discharge
   direction.
5. Enable advisory and preview the revision. Review the selected entities,
   the electrical direction you set, and the readiness report for
   missing or stale inputs. Apply only after confirming the mapping.
   For battery recommendations, the required grid, battery power, and
   SOC measurements must report within 10 seconds of each other.
6. Read the proposal and its expiry. You can acknowledge having acted
   independently or reject the proposal. The journal labels the acknowledgment
   as an administrator report. It also shows evaluations without a proposal.

The freshness window uses the time each state was reported to Home
Assistant. Check the source integration's reporting behavior during setup.
The software stop in the panel suspends advisory and stops the virtual
gateway. The stop state survives an integration reload. It has no connection
to external equipment shutdown procedures.

## Check live power and data quality

Open **Monitoring → Energy flow** (**Monitorowanie → Przepływ energii**) to
see current readings from the saved grid and optional battery sources.
This read-only view works independently of the recommendation.

- A signed meter supplies a measured net power figure. The panel derives
  import and export magnitudes using the polarity you confirmed.
- Separate meters supply measured import and export magnitudes. The panel
  derives net power from both when they are valid and report within
  10 seconds of one another.
- A partial snapshot shows the usable readings and marks missing, stale,
  or incompatible data as unavailable. A displayed zero is a valid result.

Open **Monitoring → Data quality** (**Monitorowanie → Jakość danych**) to
check each source's status and timestamp. Freshness uses the time the
sensor last reported to Home Assistant and the maximum age set in
EffiHavex. A reading expires as soon as it reaches that age. The quality
view can still show when a stale reading was observed and when it expired.
The views cover the saved grid and battery measurements. PV production,
total load, and whole-building energy balance require separate measurements.

## Check Recorder coverage

Open **Monitor → Recorder history coverage → Check history**. This reads
hourly statistics from the previous 168 completed hours for the saved
measurements. It shows an available-hour count for each role. A power or
SOC entity needs compatible long-term measurement statistics in Recorder
to contribute. Zero hours can mean the sensor is new or lacks compatible
statistics. Live recommendations use their own readiness check and work
with Recorder unavailable. [Home Assistant long-term statistics](https://www.home-assistant.io/docs/configuration/long-term-statistics/).

## Set up electricity prices

Use the **Tariffs** view to configure manual or entity-sourced import and
export prices. [Tariff profiles](TARIFF_PROFILES.md) explains accepted
units, freshness and the indicative cost estimate.
