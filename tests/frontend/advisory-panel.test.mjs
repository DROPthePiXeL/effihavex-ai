import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { gzipSync } from "node:zlib";

const panel = new URL("../../custom_components/effihavex_ai/panel/", import.meta.url);
const branding = new URL("../../docs/branding/tokens.json", import.meta.url);
const [source, tokens, styles, documented] = await Promise.all([
  readFile(new URL("advisory-panel.js", panel), "utf8"),
  readFile(new URL("tokens.css", panel), "utf8"),
  readFile(new URL("panel.css", panel), "utf8"),
  readFile(branding, "utf8"),
]);

function luminance(hex) {
  const [red, green, blue] = hex.slice(1).match(/../g).map((part) => {
    const channel = Number.parseInt(part, 16) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

function contrast(first, second) {
  const a = luminance(first);
  const b = luminance(second);
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

const light = Object.fromEntries([...tokens.split(".shell")[0].matchAll(/--ehx-([\w-]+):\s*([^;]+);/g)]
  .map(([, key, value]) => [key, value]));

test("the runtime uses the documented primary color palette", () => {
  assert.equal(JSON.parse(documented).schema_version, 1);
  for (const [name, value] of Object.entries(JSON.parse(documented).tokens)) {
    assert.equal(light[name], value, name);
  }
  assert.doesNotMatch(styles, /#[\da-f]{3,8}\b/i);
});

test("default text, controls and focus meet selected AA contrast thresholds", () => {
  for (const [foreground, background, minimum] of [
    ["text-primary", "page-background", 4.5],
    ["text-primary", "card-background", 4.5],
    ["text-secondary", "navigation-background", 4.5],
    ["text-secondary", "page-background", 4.5],
    ["accent-primary", "navigation-background", 4.5],
    ["on-accent", "accent-primary", 4.5],
    ["success-text", "navigation-background", 4.5],
    ["critical-text", "critical-surface", 4.5],
    ["accent-primary", "card-background", 3],
    ["input-border", "card-background", 3],
  ]) {
    assert.ok(contrast(light[foreground], light[background]) >= minimum, `${foreground} on ${background}`);
  }
});

async function loadPanelModule() {
  const moduleSource = `const HTMLElement = class {}; const customElements = { get: () => true };
    ${source}
    export { LANG, SETTING_LABELS, THEMES, VIEWS, VIEW_GROUPS, TARIFF_LABELS, SOURCE_ROLES,
      FORECAST_TARGETS, FORECAST_STATUSES, FORECAST_METHODS, TIMELINE_BLOCKERS, TIMELINE_GAPS,
      validTimeline, timelineFields };`;
  return import(`data:text/javascript;base64,${Buffer.from(moduleSource).toString("base64")}`);
}

test("both translations cover every setting, theme and navigation label", async () => {
  const { LANG, SETTING_LABELS, THEMES, VIEWS, VIEW_GROUPS, TARIFF_LABELS, SOURCE_ROLES,
    FORECAST_TARGETS, FORECAST_STATUSES, FORECAST_METHODS, TIMELINE_BLOCKERS, TIMELINE_GAPS } = await loadPanelModule();
  assert.deepEqual(Object.keys(LANG.pl).sort(), Object.keys(LANG.en).sort());
  assert.equal(Object.keys(VIEW_GROUPS).length, 5);
  assert.equal(Object.keys(VIEWS).length, 33);
  assert.equal(Object.values(VIEW_GROUPS).reduce((total, { views }) => total + views.length, 0), 33);
  for (const dictionary of Object.values(LANG)) {
    for (const key of [
      ...Object.values(SETTING_LABELS), ...THEMES, ...Object.keys(VIEWS), ...Object.keys(VIEW_GROUPS), ...Object.values(TARIFF_LABELS),
      "signed", "split", "gridDerived", "grid_import", "grid_export",
      "recorderChecked", "recorder_not_configured", "recorder_recorder_unavailable", "recorder_query_failed",
      "tariffManual", "tariffEntity", "tariffEstimate", "tariff_stale", "tariff_currency_mismatch",
      "tariffCalendar", "tariffWindowDays", "tariffWindowUntil", "tariffWindowBaseRate", "tariffWindowNext",
      "nonActuating", "diagnosticBuild", "diagnosticExport", "viewUnavailableHelp", "tariffPlan",
      "discoveryHelp", "discoveryMedium", "discoveryLow", "sourceConflict", "duplicate_source", "invalid_direction",
      ...Object.values(SOURCE_ROLES).map(([, reason]) => reason),
      "monitoringInputs", "monitoringQuality", "monitoringSplitMissing", "monitoringSignedDirection", "monitoringLegacy",
      "forecastSources", "forecastChoose", "forecastSaveFirst", "forecastRun", "forecastRecorder", "forecastPage",
      "forecastAccuracy",
      "timelineCompare", "timelineInvalidHours", "timelineInvalidPower", "timelineSaving", "timelineExpired",
      ...[...TIMELINE_BLOCKERS, ...TIMELINE_GAPS, "no_valid_start"].map((code) => "timeline_" + code),
      ...Object.values(FORECAST_TARGETS),
      ...Array.from(FORECAST_STATUSES, (status) => "forecast_status_" + status),
      ...Array.from(FORECAST_METHODS, (method) => "forecast_method_" + method),
      ...["ready", "partial", "unavailable"].map((status) => "monitoring_" + status),
      ...["ready", "missing", "stale", "invalid", "unavailable", "not_configured"].map((status) => "monitor_role_" + status),
    ]) {
      assert.equal(typeof dictionary[key], "string", key);
    }
  }
});

test("timeline input keeps decimal precision and rejects invalid operating windows", async () => {
  const { timelineFields } = await loadPanelModule();
  assert.deepEqual(timelineFields("0,001", "1", "1"), { power_kw: "0.001", duration_hours: 1, horizon_hours: 1 });
  assert.deepEqual(timelineFields("10000", "12", "24"), { power_kw: "10000", duration_hours: 12, horizon_hours: 24 });
  for (const kw of ["", "0", "0,0001", "0.000", "-1", "1e2", "10000.001", "Infinity"]) {
    assert.equal(timelineFields(kw, "1", "24").error, "timelineInvalidPower");
  }
  for (const [duration, horizon] of [["0", "1"], ["2", "1"], ["13", "24"], ["1", "25"], ["1.5", "2"]]) {
    assert.equal(timelineFields("1", duration, horizon).error, "timelineInvalidHours");
  }
});

test("timeline display rejects mismatched, expired-at-issue and malformed comparisons", async () => {
  const { validTimeline } = await loadPanelModule();
  const request = { power_kw: "1", duration_hours: 1, horizon_hours: 1 };
  const slot = { start: "2026-10-25T00:00:00Z", end: "2026-10-25T01:00:00Z",
    cost: "0", grid_kwh: "1", pv_kwh: "0", reason: null };
  const report = { ...request, schema_version: 1, status: "ready", reason: null, profile_name: "Test", currency: "PLN",
    issued_at: "2026-10-24T23:10:00Z", as_of: "2026-10-24T23:15:00Z", expires_at: slot.start,
    candidates: [slot], valid_count: 1, best_index: 0, savings: "0" };
  assert.ok(validTimeline(report, request));
  for (const changed of [{ schema_version: 2 }, { power_kw: "2" }, { best_index: 1 }, { valid_count: 2 },
    { candidates: [] }, { as_of: slot.start }, { expires_at: slot.end }, { candidates: [{ ...slot, cost: "NaN" }] },
    { candidates: [{ ...slot, grid_kwh: "-1" }] }, { candidates: [{ ...slot, end: slot.start }] }]) {
    assert.equal(validTimeline({ ...report, ...changed }, request), false);
  }
});

test("the initial assets fit the provisional compressed bundle budget", (context) => {
  const bytes = [source, tokens, styles].reduce((sum, asset) => sum + gzipSync(asset).length, 0);
  context.diagnostic(`${bytes} bytes gzipped across the three initial assets`);
  assert.ok(bytes < 300_000);
});
