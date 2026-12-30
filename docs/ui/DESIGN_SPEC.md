# Native panel design

The administrator sidebar panel is available at `/effihavex-ai` in Home Assistant. It loads a zero-build native ESM module (`advisory-panel.js`), two CSS files (`tokens.css`, `panel.css`), and lazy feature modules (`charts.js`, `wizard.js`, `building-overview.js`, `relationships.js`, `resources.js`, `health-center.js`, `battery-health.js`, `meter-intelligence.js`, `thermal-intelligence.js`, `device-compatibility.js`, `what-if.js`, `learning.js`, `signatures.js`, `blocks.js`, `shadow.js`) via dynamic `import(assetUrl(...))`. `advisory_panel.py` dynamically discovers all `.js`/`.css` assets in `panel/` to prevent HTTP 404 errors on lazy routes. A shared content fingerprint versions all assets, keeping initial 3 assets gzipped well under the 300 KB budget (~59 KB gz; all 18 assets ~107 KB gz). [Home Assistant custom panel](https://www.home-assistant.io/integrations/panel_custom/).

All 5 navigation groups and 33 routes are documented in [Navigation](NAVIGATION.md), separating operational, experimental, and planned views. Every view enforces XSS-safe DOM rendering (`textContent`), `signal.aborted` race guards, Warm Sand & Indigo themes (light, HA, dark, high contrast), and PL/EN key parity. `battery_fields` includes both `charge_efficiency` and `discharge_efficiency`. Forecasts retain `.forecast-plot` alongside an appended inline SVG P10–P90 uncertainty band (`charts.js`).

Warm Sand & Indigo styles and theme switching are scoped to the panel. Desktop uses a navigation rail, narrower tablet widths use icon buttons with accessible labels and mobile uses a sticky bottom navigation. The layout stacks settings, cards and audit entries on narrow screens.

Monitor labels measured values as snapshots from the last evaluation. The readiness check reflects current inputs. Optimize shows a proposed action, evaluation time, validity and the local log. Settings offers guided sensor and limit configuration, server-validated preview and explicit apply. The global safeguards can suspend and resume publishing recommendations.

Settings supports a signed grid meter or separate import and export power sensors. The form shows only the controls for the selected meter topology. Monitor distinguishes directly measured directions from the net power calculated from those directions.

Monitor can check Recorder coverage on request for the saved sources. The panel shows counts of hourly averages and the interval covering the last 168 completed UTC hours. The result belongs to a configuration revision and is cleared when that revision changes. The live readiness display remains independent of the history coverage.

Tariffs separates the active quote from the catalog editor. Each direction has an independent source and can remain unconfigured. Entity choices follow the profile currency. The price cards show the selected entity or manual provenance, the recorded timestamp and any availability issue. The estimate uses the latest measured power and current quoted prices. The editor previews the changes and quote against the loaded revision before saving.

The schedule editor keeps up to 24 weekly windows per profile. An editor selects a window by name and configures weekdays, local start and end times, optional effective dates, and a price source for each direction. The end date is exclusive. A window ends on the same local day, using 24:00 at midnight. Two windows can cover an overnight period. Each direction can inherit the base price.

The quote identifies the active window and the next change in its configured time zone. The estimate displays an interval of up to 60 minutes, capped at the next scheduled change. An expired rate clears the projection for its affected direction. An expired power input hides the estimate. The panel refreshes the quote at a known boundary while Tariffs is visible.

See [Navigation](NAVIGATION.md), [Accessibility](ACCESSIBILITY.md) and [brand tokens](../branding/tokens.json).

## Panel screenshots

Reference mockups `Przegląd@2x.png` and `Modele i zasoby@2x.png` were absent from the repository and prompt attachments (recorded in [MISSING.md](../spec/MISSING.md)). Visual implementation follows [brand tokens](../branding/tokens.json) and [SPECIFICATION_UPDATE_003.md](../spec/SPECIFICATION_UPDATE_003.md) Section 8.

- [Polish Overview (WP10 multi-utility)](screenshots/wp10-overview-pl.png)
- [Digital Twin & Relationship Graph](screenshots/wp10-relationships-pl.png)
- [Resources & Compute gauges](screenshots/wp10-resources-pl.png)
- [6-Stage Building Setup Wizard](screenshots/wp10-wizard-pl.png)
- [Dark theme Overview](screenshots/wp10-dark-pl.png)
- [Mobile layout capture](screenshots/wp10-mobile-pl.png) (note: Windows Chrome minimum `--window-size` clips outer edges at 390px; automated 320px iframe `scrollWidth <= innerWidth` passed)
- [Legacy Polish Optimize view](screenshots/advisory-panel-pl.png)
