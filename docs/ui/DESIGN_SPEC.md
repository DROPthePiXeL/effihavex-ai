# Native panel design

The administrator sidebar panel is available at `/effihavex-ai` in Home Assistant. It loads a JavaScript module and two CSS files from the integration itself. A shared content fingerprint versions those assets. [Home Assistant custom panel](https://www.home-assistant.io/integrations/panel_custom/).

Warm Sand & Indigo styles and theme switching are scoped to the panel. Desktop uses a navigation rail, narrower tablet widths use icon buttons with accessible labels and mobile uses a sticky bottom navigation. The layout stacks settings, cards and audit entries on narrow screens.

Monitor labels measured values as snapshots from the last evaluation. The readiness check reflects current inputs. Optimize shows a proposed action, evaluation time, validity and the local log. Settings offers guided sensor and limit configuration, server-validated preview and explicit apply. The global safeguards can suspend and resume publishing recommendations.

Settings supports a signed grid meter or separate import and export power sensors. The form shows only the controls for the selected meter topology. Monitor distinguishes directly measured directions from the net power calculated from those directions.

Monitor can check Recorder coverage on request for the saved sources. The panel shows counts of hourly averages and the interval covering the last 168 completed UTC hours. The result belongs to a configuration revision and is cleared when that revision changes. The live readiness display remains independent of the history coverage.

Tariffs separates the active quote from the catalog editor. Each direction has an independent source and can remain unconfigured. Entity choices follow the profile currency. The price cards show the selected entity or manual provenance, the recorded timestamp and any availability issue. The estimate uses the latest measured power and current quoted prices. The editor previews the changes and quote against the loaded revision before saving.

The schedule editor keeps up to 24 weekly windows per profile. An editor selects a window by name and configures weekdays, local start and end times, optional effective dates, and a price source for each direction. The end date is exclusive. A window ends on the same local day, using 24:00 at midnight. Two windows can cover an overnight period. Each direction can inherit the base price.

The quote identifies the active window and the next change in its configured time zone. The estimate displays an interval of up to 60 minutes, capped at the next scheduled change. An expired rate clears the projection for its affected direction. An expired power input hides the estimate. The panel refreshes the quote at a known boundary while Tariffs is visible.

See [Navigation](NAVIGATION.md), [Accessibility](ACCESSIBILITY.md) and [brand tokens](../branding/tokens.json).

## Panel screenshot

[Polish Optimize view](screenshots/advisory-panel-pl.png) shows the
running panel with generated readings, a recommendation and a manual
outcome from the local browser fixture.
