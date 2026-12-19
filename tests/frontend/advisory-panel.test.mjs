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

test("both translations cover every setting, theme and navigation label", async () => {
  const moduleSource = `const HTMLElement = class {}; const customElements = { get: () => true };
    ${source}
    export { LANG, SETTING_LABELS, THEMES, VIEWS, VIEW_GROUPS, TARIFF_LABELS, SOURCE_ROLES,
      FORECAST_TARGETS, FORECAST_STATUSES, FORECAST_METHODS };`;
  const { LANG, SETTING_LABELS, THEMES, VIEWS, VIEW_GROUPS, TARIFF_LABELS, SOURCE_ROLES,
    FORECAST_TARGETS, FORECAST_STATUSES, FORECAST_METHODS } = await import(
    `data:text/javascript;base64,${Buffer.from(moduleSource).toString("base64")}`
  );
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

test("the initial assets fit the provisional compressed bundle budget", (context) => {
  const bytes = [source, tokens, styles].reduce((sum, asset) => sum + gzipSync(asset).length, 0);
  context.diagnostic(`${bytes} bytes gzipped across the three initial assets`);
  assert.ok(bytes < 300_000);
});
