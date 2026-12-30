# UI / UX Audit & Future 2D/3D Extensibility — EffiHavex AI

**Audit Date:** 2026-12-24  
**Assets Inspected:** All 8 native frontend assets in `custom_components/effihavex_ai/panel/` (`advisory-panel.js` 3,611 lines, `blocks.js`, `learning.js`, `shadow.js`, `signatures.js`, `what-if.js`, `tokens.css`, `panel.css`).  
**Rendered Screenshots Inspected:**
- [`docs/ui/screenshots/advisory-panel-pl.png`](file:///c:/Users/casto/Documents/Projekty/EffiHavex%20AI/docs/ui/screenshots/advisory-panel-pl.png) — Polish Optimize view fixture.
- [`dist/wp6-ui-check.png`](file:///c:/Users/casto/Documents/Projekty/EffiHavex%20AI/dist/wp6-ui-check.png) — WP6 UI smoke screenshot.
- **Browser E2E Limitation:** Running `tests/frontend/advisory-panel.browser.mjs` against `msedge.exe` inside the Windows AppContainer sandbox timed out (`SIGTERM` after 36 s due to Edge elevation/component-updater errors). Live interactive click-testing inside a real browser was therefore **not completed** in this sandbox and relies on source analysis + existing screenshots + passing Node unit tests (`8 pass, 0 fail`).

---

## 1. Visual Design, Accessibility & Performance Summary

| Area | Assessment | Score / Evidence |
|---|---|---|
| Visual consistency & palette | **Strong.** Warm Sand & Indigo token architecture (`tokens.css`) is clean, calm, and cohesive; supports `light`, `ha`, `dark`, and `high-contrast` themes. | Confirmed in `tokens.css`, `advisory-panel-pl.png`, and `wp6-ui-check.png`. |
| Accessibility (WCAG AA) | **Good baseline.** Unit tests enforce contrast ratios; buttons carry accessible labels on narrow tablet widths; `role="status"` used for async notices. | Missing proper SVG chart `aria` data summaries & keyboard-friendly Strategy Studio windows. |
| Security (XSS) | **Strong.** Dynamic text inserted via `textContent` / `replaceChildren` rather than unsafe `innerHTML`. Strict client-side validators mirror backend schemas. | Verified across all 6 JS modules. |
| Mobile responsiveness | **Good baseline.** CSS media queries collapse desktop rail → icon rail → sticky bottom nav down to 320 px. | Dense forms (`tariff-form`, `Strategy Studio`) still require heavy vertical scrolling on phones. |
| Localization (PL / EN) | **Good.** Complete Polish & English dictionaries across main panel and lazy views. | Strategy Studio uses technical UTC jargon poorly suited for Polish homeowners. |
| Bundle weight & performance | **Excellent.** Zero frameworks/bundlers; initial 3 core assets = **`56,734 B` gz**, all 8 assets = **`77,210 B` gz** (vs `300,000 B` budget). | Measured by `advisory-panel.test.mjs` and `fast_gate.py`. |

---

## 2. Verified Functional Frontend Bugs (`EHX-AUD-017`)

1. **Missing `"extended"` profile in Diagnostics (`advisory-panel.js:94`):** `PROFILE_CHOICES` contains `["ultra_low", "low", "balanced", "performance", "auto", "unknown"]` and **omits `"extended"`** (plus `"adaptive"`/`"custom"`). On HC2/HC3 hosts where `"extended"` is the default recommendation, Diagnostics displays `—` / blank.
2. **Missing `signal.aborted` guard in lazy views (`signatures.js:24, 67`, `shadow.js:15, 59`):** Unlike `what-if.js` (`if (signal.aborted) return;`), `signatures.js` and `shadow.js` do not check abort status after `await call(...)`. Rapidly switching sidebar tabs during a slow WS call can overwrite the newly mounted view's DOM.
3. **Incomplete API telemetry tracking (`advisory-panel.js:71-78`):** `REQUEST_COMMANDS` omits WP6 Shadow and WP7 WS commands (`shadow/*`, `blocks/*`, `learning/*`, `signatures/*`, `what_if/*`), so latency and error codes from those views never appear in Diagnostics.

---

## 3. Navigation, Onboarding, Visualization & Usability Problems (`EHX-AUD-018`, `EHX-AUD-024`)

### Navigation & Dead-End Routes
- The sidebar exposes **33 routes**, roughly **16–18** of which are unimplemented placeholders rendering generic `view-unavailable` messages — **visually indistinguishable in the menu** from functional views.
- **Recommendation:** Collapse or clearly badge pending views inside a collapsed "Planned / Lab" section (or hide non-functional routes behind an explicit developer toggle) so homeowners see a clean, trustworthy product.

### Onboarding & Configuration Wizard
- No guided first-run Setup Wizard (`setup-wizard` is pending).
- Discovery (`sources.py`) only scans power (`W`/`kW`) and `%` sensors using keyword heuristics. It does **not** discover or correlate PV inverters, heat pumps, temperature sensors, weather integrations, DHW tanks, EV chargers, or Home Assistant Device/Area registries.
- **Recommendation:** Add a 4-step Setup Wizard (Site Topology → Auto-Detected Devices & Areas → Polish Tariff / Net-Billing → Verification Summary) with inline unit/polarity checks and plain-language explanations.

### Visualizations & Data Hierarchy
- **Energy Flow view:** Displays metric cards only — **no graphical Energy Flow diagram** (PV ↔ Battery ↔ House ↔ Grid arrows with animated/scaled kW magnitudes and import/export polarity labels).
- **Forecasts chart:** Built using **CSS `border-block-start` div segments** with no Y-axis ticks, no X-axis local clock ticks, no hover tooltips, and no P10–P90 uncertainty band rendering.
- **Strategy Studio UX:** Forces homeowners to enter **raw minute offsets from the next UTC hour** (e.g., `0-120, 300-480`) rather than local `HH:MM` clock intervals (`13:00–15:00`).
- **What-If UX (`what-if.js`):** Exposes UTC hour inputs (`Start hour (UTC)`), `"One-way efficiency (%)"` (easy to confuse with round-trip efficiency), and warns about limitations inside a collapsed `<details>` block.

### Maintainability & Stale Docs (`EHX-AUD-024`)
- `advisory-panel.js` is a **3,611-line monolith** combining i18n, schema validation, templates, charts, WS orchestration, and 5+ views.
- `docs/ui/NAVIGATION.md` and `docs/ui/DESIGN_SPEC.md` still document only the original 4 views (Monitor, Optimize, Tariffs, Settings).

---

## 4. Future 2D/3D Floor Plan & Digital Twin Extensibility (`EHX-AUD-026`)

> **Classification:** Future roadmap capability — **NOT** a missing mandatory feature of `v0.11.0`.

### Architectural Blockers Identified in Current Code
1. **No Spatial Model:** `ehx_core/topology.py` (`EnergyTopology`) represents only electrical nodes/edges (`AC`/`DC`). There is no floor → room → object hierarchy or Home Assistant Floor/Area Registry mapping.
2. **Single-Zone Thermal Model:** `ehx_worker/thermal.py` is 1R1C whole-building only, with no room/zone identifier linkage for heatmaps.
3. **Static Panel Allowlist:** `advisory_panel.py` serves only a fixed allowlist of JS/CSS files; there is no scoped storage endpoint, MIME/size limit, or CSP policy for binary `.glb`/`.gltf` models or room scans.

### Recommended Extensible Architecture
- Keep the core panel fast (`< 80 KB` gz) for Intel N100 and mobile users.
- Define a standalone, versioned `spatial_scene` JSON contract (in `ehx_core/spatial.py`):
  - `floors[]` → `rooms[]` (linked to HA `area_id` and optional thermal `zone_id`) → `anchors[]` (x/y/z coordinates, linked to EffiHavex capability role or HA `entity_id`, animation/overlay hints) → optional `model_asset` (`.glb`/`.gltf` hash, byte cap, safe filename — zero path traversal).
- Keep electrical/thermal simulation graphs **strictly decoupled** from 3D geometry via ID references.
- Serve any future 3D viewer (`Three.js` / WebGL2 or lightweight SVG 2D fallback) as an **on-demand lazy-loaded module** behind its own asset budget, honoring strict read-only permissions until physical actuation is authorized.

---

## 5. Prioritized UI/UX Action Plan

1. **Quick Wins (Low risk, `WP-FIX-08` batch A):** Fix `PROFILE_CHOICES` (`"extended"`), add `signal.aborted` to `signatures.js`/`shadow.js`, add WP6/WP7 commands to `REQUEST_COMMANDS`, badge/group pending sidebar routes, update `NAVIGATION.md` & `DESIGN_SPEC.md`.
2. **High-Value Homeowner UX (`WP-FIX-08` batch B):** Replace UTC minute offsets in Strategy Studio with local `HH:MM` pickers; add inline SVG Energy Flow diagram; replace CSS-border forecast bars with accessible SVG chart (axes, hover, P10–P90 band); default What-If to local time and round-trip efficiency clarity.
3. **Architecture & Growth (`WP-FIX-08` batch C):** Incrementally split `advisory-panel.js` into zero-build native ESM modules; implement 4-step Setup Wizard backed by multi-domain HA Device/Area discovery; add `spatial_scene` JSON contract for future 2D/3D Digital Twin.
