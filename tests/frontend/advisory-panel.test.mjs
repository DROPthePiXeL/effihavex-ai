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
    export { LANG, SETTING_LABELS, THEMES, VIEWS, VIEW_GROUPS, LAZY_VIEWS, TARIFF_LABELS, SOURCE_ROLES,
      FORECAST_TARGETS, FORECAST_STATUSES, FORECAST_METHODS, TIMELINE_BLOCKERS, TIMELINE_GAPS,
      validForecast, validTimeline, timelineFields, planFields, validPlan, PLAN_OBJECTIVES,
      developmentReport, REPORT_STATUSES, PROFILE_CHOICES };`;
  return import(`data:text/javascript;base64,${Buffer.from(moduleSource).toString("base64")}`);
}

test("both translations cover every setting, theme and navigation label", async () => {
  const { LANG, SETTING_LABELS, THEMES, VIEWS, VIEW_GROUPS, TARIFF_LABELS, SOURCE_ROLES,
    FORECAST_TARGETS, FORECAST_STATUSES, FORECAST_METHODS, TIMELINE_BLOCKERS, TIMELINE_GAPS } = await loadPanelModule();
  assert.deepEqual(Object.keys(LANG.pl).sort(), Object.keys(LANG.en).sort());
  assert.equal(Object.keys(VIEW_GROUPS).length, 5);
  assert.equal(Object.keys(VIEWS).length, 34);
  assert.equal(Object.values(VIEW_GROUPS).reduce((total, { views }) => total + views.length, 0), 34);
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

const site = { horizon_hours: "4", step_minutes: "30", objective: "cost",
  max_load_kw: "6,5", import_limit_kw: "0", export_limit_kw: "4" };
const row = { name: "Pump", rated_kw: "2", power_kw: "1,5", duration_minutes: "60", earliest_minute: "0",
  latest_minute: "", priority: "8", daily_kwh: "1", interruptible: true, min_run_minutes: "", min_down_minutes: "30",
  allowed: "0-120, 180-240", forbidden: "30–60" };

test("advanced editor sends bounded loads and validates energy, windows and weights", async () => {
  const { LANG, PLAN_OBJECTIVES, planFields } = await loadPanelModule();
  for (const language of Object.values(LANG)) {
    for (const goal of PLAN_OBJECTIVES) assert.ok(language["goal_" + goal]);
  }
  const { settings } = planFields(site, [row, { ...row, interruptible: false }]);
  assert.equal(settings.import_limit_kw, "0");
  assert.equal(settings.max_load_kw, "6.5");
  assert.deepEqual(settings.loads[0], { id: "load_1", name: "Pump", power_kw: "1.5", rated_kw: "2",
    priority: 8, duration_minutes: 60, earliest_minute: 0, latest_minute: 240, daily_kwh: "1", interruptible: true,
    min_run_minutes: 30, min_down_minutes: 30, allowed: [[0, 120], [180, 240]], forbidden: [[30, 60]] });
  assert.equal(settings.loads[1].min_run_minutes, 60);
  assert.equal(settings.loads[1].min_down_minutes, 0);
  assert.equal(settings.loads[1].id, "load_2");
  for (const patch of [{ name: "   " }, { rated_kw: "1" }, { daily_kwh: "1e2" }, { duration_minutes: "42" },
    { latest_minute: "30" }, { priority: "11" }, { min_down_minutes: "31" }, { min_run_minutes: "90" },
    { allowed: "30-60,130-210" }, { forbidden: "60-20" }, { allowed: Array(25).fill("0-60").join(",") }]) {
    assert.equal(planFields(site, [row, { ...row, ...patch }]).rowIndex, 1);
  }
  for (const patch of [{ step_minutes: "5" }, { horizon_hours: "25" }, { import_limit_kw: "-1" },
    { max_load_kw: "0" }, { objective: "balanced" }, { objective: "execute" }]) {
    assert.equal(planFields({ ...site, ...patch }, [row]).error, "planInvalid");
  }
  assert.ok(planFields(site, Array(8).fill(row)).settings);
  assert.equal(planFields(site, Array(9).fill(row)).error, "planInvalid");
});

test("advanced editor rejects unvalidated, unrelated and out-of-window schedules", async () => {
  const { planFields, validPlan } = await loadPanelModule();
  const { settings } = planFields(site, [{ ...row, forbidden: "" }]);
  const run = { id: "load_1", start: "2026-10-25T00:00:00Z", end: "2026-10-25T01:00:00Z", power_kw: "1.5" };
  const metrics = { objective: "cost", cost: "-0.2", grid_kwh: "0", pv_kwh: "1.5", peak_kw: "0" };
  const plan = { ...metrics, schema_version: 1, validated: true, optimal: true, evaluated: 2, savings: "0",
    status: "ready", reason: null, runs: [run], alternatives: [metrics] };
  const report = { schema_version: 1, plan, reason: null, issued_at: "2026-10-24T23:15:00Z", as_of: "2026-10-24T23:16:00Z",
    expires_at: run.start, profile_name: "Home", currency: "PLN" };
  assert.equal(validPlan(report, settings), true);
  assert.equal(validPlan({ ...report, plan: { ...plan, optimal: false, status: "fallback", reason: "deadline" } }, settings), true);
  for (const patch of [{ runs: [] }, { validated: false }, { runs: [{ ...run, id: "load_2" }] },
    { runs: [{ ...run, end: "2026-10-25T06:00:00Z" }] }, { runs: [{ ...run, power_kw: "2" }] },
    { runs: [run, run] }, { alternatives: [] }, { cost: "NaN" }, { reason: "deadline" }, { objective: "peak" }]) {
    assert.equal(validPlan({ ...report, plan: { ...plan, ...patch } }, settings), false);
  }
});

test("the initial assets fit the provisional compressed bundle budget", (context) => {
  const bytes = [source, tokens, styles].reduce((sum, asset) => sum + gzipSync(asset).length, 0);
  context.diagnostic(`${bytes} bytes gzipped across the three initial assets`);
  assert.ok(bytes < 300_000);
});

test("validForecast accepts solar_night_mask with zero samples and rejects persistence for PV", async () => {
  const { validForecast } = await loadPanelModule();
  const rev = "a".repeat(64);
  const baseMs = Date.UTC(2026, 5, 15, 1, 0);
  const issued = new Date(baseMs - 1_800_000).toISOString();
  const mkPoints = (role) => Array.from({ length: 24 }, (_, i) => ({
    start: new Date(baseMs + i * 3_600_000).toISOString(),
    end: new Date(baseMs + (i + 1) * 3_600_000).toISOString(),
    kw: i === 0 && role === "pv" ? 0 : 0.5,
    method: i === 0 && role === "pv" ? "solar_night_mask" : "daily_profile",
    sample_count: i === 0 && role === "pv" ? 0 : 5,
  }));
  const report = {
    schema_version: 1, configuration_revision: rev, issued_at: issued,
    source: "recorder_hourly_mean", lookback_hours: 336, horizon_hours: 24,
    targets: [
      { role: "pv", status: "ready", history_hours: 100, points: mkPoints("pv") },
      { role: "base_load", status: "ready", history_hours: 100, points: mkPoints("base_load") },
    ],
  };
  assert.equal(validForecast(report, rev), true);
  const bad = structuredClone(report);
  bad.targets[0].points[0].method = "persistence";
  bad.targets[0].points[0].sample_count = 1;
  assert.equal(validForecast(bad, rev), false);
});

test("developmentReport preserves circuit_open, offline, and adaptive profile statuses", async () => {
  const { developmentReport, PROFILE_CHOICES, REPORT_STATUSES } = await loadPanelModule();
  assert.ok(PROFILE_CHOICES.has("adaptive"));
  assert.ok(REPORT_STATUSES.has("circuit_open"));
  assert.ok(REPORT_STATUSES.has("offline"));
  const out = developmentReport({
    schema_version: 1, non_actuating: true, build: { product: "0.11.0", api: 1 },
    modules: [], views: [], fast_gate: { status: "pass", checks: [] },
    resources: { profile: "adaptive", queued_tasks: 0 }, worker: { status: "circuit_open" },
    backend_errors: [],
  });
  assert.equal(out.resources.profile, "adaptive");
  assert.equal(out.worker.status, "circuit_open");
});

test("battery-fields includes charge_efficiency matching SETTING_LABELS", () => {
  assert.match(source, /number\("charge_efficiency",\s*"chargeEfficiency"/);
  assert.match(source, /number\("discharge_efficiency",\s*"efficiency"/);
});

test("lazy intelligence views are registered and contain no direct network transports", async () => {
  const { LAZY_VIEWS } = await loadPanelModule();
  for (const [view, file] of [
    ["battery-health", "battery-health.js"],
    ["meter-intelligence", "meter-intelligence.js"],
    ["thermal-intelligence", "thermal-intelligence.js"],
    ["device-compatibility", "device-compatibility.js"],
    ["setup-wizard", "wizard.js"],
    ["device-management", "relationships.js"],
    ["digital-twin", "digital-twin-hub.js"],
    ["resources-compute", "resources.js"],
    ["health-center", "health-center.js"],
    ["predictive-maintenance", "predictive-maintenance.js"],
    ["energy-savings-verification", "savings-verification.js"],
    ["backtesting", "backtesting.js"],
    ["simulation-lab", "roi-planner.js"],
    ["notification-center", "notification-center.js"],
    ["topology-studio", "topology-studio.js"],
    ["update-manager", "system-versions.js"],
    ["export-center", "export-center.js"],
  ]) {
    assert.equal(LAZY_VIEWS[view], file);
    const body = await readFile(new URL(file, panel), "utf8");
    assert.doesNotMatch(body, /\b(?:fetch|WebSocket|XMLHttpRequest|EventSource)\s*\(/);
    assert.match(body, /signal\?\.aborted/);
  }
});

test("charts.js exposes SVG renderers with ARIA labels and no network calls", async () => {
  const body = await readFile(new URL("charts.js", panel), "utf8");
  assert.match(body, /export function renderEnergyFlowSvg/);
  assert.match(body, /export function renderForecastBandSvg/);
  assert.match(body, /export function renderRelationshipGraphSvg/);
  assert.match(body, /export function renderGaugeSvg/);
  assert.match(body, /export function renderComparisonBarsSvg/);
  assert.match(body, /"aria-label"/);
  assert.doesNotMatch(body, /\b(?:fetch|WebSocket|XMLHttpRequest)\s*\(/);
});

test("lazy views gracefully abort without mutating root DOM when signal is cancelled", async () => {
  const [i18nCode, chartsCode, twinMeshCode, twin3dCode, glbCode, fpCode, roomCode, relCode] = await Promise.all([
    readFile(new URL("i18n.js", panel), "utf8"),
    readFile(new URL("charts.js", panel), "utf8"),
    readFile(new URL("twin-geometry-mesh.js", panel), "utf8"),
    readFile(new URL("twin-3d-engine.js", panel), "utf8"),
    readFile(new URL("twin-glb-loader.js", panel), "utf8"),
    readFile(new URL("floor-plan-studio.js", panel), "utf8"),
    readFile(new URL("room-intelligence.js", panel), "utf8"),
    readFile(new URL("relationships.js", panel), "utf8"),
  ]);
  const dataUrl = (src) => `data:text/javascript;base64,${Buffer.from(src).toString("base64")}`;
  const i18nUrl = dataUrl(i18nCode);
  const chartsUrl = dataUrl(chartsCode);
  const twinMeshUrl = dataUrl(twinMeshCode);
  const twin3dUrl = dataUrl(twin3dCode.replaceAll('"./twin-geometry-mesh.js"', JSON.stringify(twinMeshUrl)));
  const glbUrl = dataUrl(glbCode);
  const fpUrl = dataUrl(fpCode);
  const roomUrl = dataUrl(roomCode.replaceAll('"./charts.js"', JSON.stringify(chartsUrl)));
  const relUrl = dataUrl(relCode.replaceAll('"./charts.js"', JSON.stringify(chartsUrl)).replaceAll('"./i18n.js"', JSON.stringify(i18nUrl)));
  for (const file of [
    "battery-health.js", "meter-intelligence.js", "thermal-intelligence.js",
    "device-compatibility.js", "wizard.js", "building-overview.js",
    "relationships.js", "resources.js", "health-center.js",
    "predictive-maintenance.js", "savings-verification.js",
    "backtesting.js", "roi-planner.js", "topology-studio.js",
    "notification-center.js", "data-quality-panel.js", "decision-inspector.js",
    "system-versions.js", "export-center.js", "digital-twin-hub.js", "observer.js",
    "import-forecast.js", "cycle-proposals.js",
  ]) {
    let code = await readFile(new URL(file, panel), "utf8");
    code = code
      .replaceAll('"./i18n.js"', JSON.stringify(i18nUrl))
      .replaceAll('"./charts.js"', JSON.stringify(chartsUrl))
      .replaceAll('"./twin-geometry-mesh.js"', JSON.stringify(twinMeshUrl))
      .replaceAll('"./twin-3d-engine.js"', JSON.stringify(twin3dUrl))
      .replaceAll('"./twin-glb-loader.js"', JSON.stringify(glbUrl))
      .replaceAll('"./floor-plan-studio.js"', JSON.stringify(fpUrl))
      .replaceAll('"./room-intelligence.js"', JSON.stringify(roomUrl))
      .replaceAll('"./relationships.js"', JSON.stringify(relUrl));
    const mod = await import(dataUrl(code));
    const controller = new AbortController();
    controller.abort();
    let mutated = false;
    const fakeRoot = { replaceChildren: () => { mutated = true; }, append: () => { mutated = true; } };
    await mod.mount({
      root: fakeRoot,
      call: async () => ({ status: "not_configured", profiles: [], reference_installations: [] }),
      signal: controller.signal,
      lang: "pl",
    });
    assert.equal(mutated, false, `${file} mutated DOM after abort`);
  }
});

test("AC flows require complete measured branches and an independently matching residual", async () => {
  const code = await readFile(new URL("observer.js", panel), "utf8");
  const { reconciledBranches } = await import("data:text/javascript;base64," + Buffer.from(code).toString("base64"));
  const rows = Object.entries({ import: 9, generation: 4, discharge: 2, load: 10, charge: 3, export: 2, losses: null })
    .map(([role, value]) => ({ role, value, coverage: value === null ? null : 1, reason: value === null ? "absent" : null }));
  const report = { rows, unit: "kWh", status: "complete", residual: 0 };
  assert.deepEqual(reconciledBranches(report).sources.map(row => row.role), ["import", "generation", "discharge"]);
  assert.equal(reconciledBranches({ ...report, status: "incomplete" }), null);
  assert.equal(reconciledBranches({ ...report, residual: 0.0007 }), null);
  rows[3].value = 9.999;
  assert.deepEqual(reconciledBranches({ ...report, residual: 0.001 }).targets.at(-1), { role: "residual", value: 0.001 });
  rows[3].value = 10.001;
  assert.deepEqual(reconciledBranches({ ...report, residual: -0.001 }).sources.at(-1), { role: "residual", value: 0.001 });
  rows[3].value = 11;
  assert.equal(reconciledBranches({ ...report, residual: -1 }), null);
  rows[3].value = 10;
  rows[2].coverage = 0.5;
  assert.equal(reconciledBranches(report), null);
  rows[2].coverage = 1;
  rows[6].reason = "unmapped";
  assert.equal(reconciledBranches(report), null);
});

test("L-shaped room label clears the 2.5 m re-entrant edge dimension", async () => {
  const code = await readFile(new URL("floor-plan-studio.js", panel), "utf8");
  const { roomLabelPosition } = await import("data:text/javascript;base64," + Buffer.from(code).toString("base64"));
  const points = [[1, 1], [6.5, 1], [6.5, 3.8], [4, 3.8], [4, 6], [1, 6]].map(p => p.map(n => n * 34));
  const anchor = roomLabelPosition(points, [[85, 85]], 102);
  assert.ok(anchor && anchor.y < 3.8 * 34 - 16 && anchor.x - 51 > 34 && anchor.x + 51 < 6.5 * 34);
  assert.ok(Math.abs(anchor.y - 85) >= 17 || Math.abs(anchor.x - 85) >= 61);
});

test("WP10 advanced settings collapse preserves form inputs and zero raw hex in CSS", () => {
  assert.match(source, /<details id="advanced-settings" class="ehx-details-box">/);
  assert.match(source, /number\("margin_kw"/);
  assert.match(source, /number\("max_age_seconds"/);
  assert.doesNotMatch(styles, /#[\da-f]{3,8}\b/i);
  assert.match(styles, /\.wizard-steps/);
  assert.match(styles, /\.ehx-rel-svg/);
  assert.match(styles, /\.ehx-gauge-svg/);
});

test("WP10 learning.js and shadow.js include change preview and L3-locked dry-run validator", async () => {
  const [learningCode, shadowCode, overviewCode, wizardCode, resourcesCode] = await Promise.all([
    readFile(new URL("learning.js", panel), "utf8"),
    readFile(new URL("shadow.js", panel), "utf8"),
    readFile(new URL("building-overview.js", panel), "utf8"),
    readFile(new URL("wizard.js", panel), "utf8"),
    readFile(new URL("resources.js", panel), "utf8"),
  ]);
  assert.match(learningCode, /learning-change-preview/);
  assert.match(shadowCode, /autonomy-dry-run/);
  assert.match(shadowCode, /l0_monitoring/);
  assert.match(shadowCode, /l3_automatic_locked/);
  assert.match(shadowCode, /physical_execution_allowed=false/);
  assert.match(wizardCode, /equipment_protection/);
  assert.match(wizardCode, /energy_independence/);
  assert.match(resourcesCode, /resources\?\.pressure|res\.pressure\?\.cpu_percent/);
  assert.doesNotMatch(overviewCode, /\b(?:fetch|WebSocket|XMLHttpRequest)\s*\(/);
});

test("WP11 i18n.js provides complete PL/EN dictionaries with zero network APIs", async () => {
  const i18nCode = await readFile(new URL("i18n.js", panel), "utf8");
  assert.doesNotMatch(i18nCode, /\b(?:fetch|WebSocket|XMLHttpRequest|EventSource)\s*\(/);
  const mod = await import(`data:text/javascript;base64,${Buffer.from(i18nCode).toString("base64")}`);
  for (const [name, dict] of Object.entries(mod.I18N_MAPS)) {
    for (const [k, pair] of Object.entries(dict)) {
      assert.equal(typeof pair.pl, "string", `${name}.${k}.pl`);
      assert.equal(typeof pair.en, "string", `${name}.${k}.en`);
      assert.ok(pair.pl.length > 0 && pair.en.length > 0, `${name}.${k} empty`);
    }
  }
});

test("WP11 charts.js fixes dark-mode tokens, hides absent PV/battery, and adds thermal curve", async () => {
  const chartsCode = await readFile(new URL("charts.js", panel), "utf8");
  assert.doesNotMatch(chartsCode, /--ehx-surface/);
  assert.match(chartsCode, /var\(--ehx-card-background\)/);
  assert.match(chartsCode, /var\(--ehx-text-primary\)/);
  assert.match(chartsCode, /export function renderThermalCurveSvg/);
  assert.match(chartsCode, /pvState !== "not_installed"/);
  assert.match(chartsCode, /batteryState !== "not_installed"/);
  assert.match(source, /overviewSlot\.hidden = view !== "overview"/);
  assert.doesNotMatch(source, /pvKw:\s*0,/);
});

test("WP11 compatibility isolates lab fixtures and wizard has 7 stages", async () => {
  const [compatCode, wizardCode, thermalCode] = await Promise.all([
    readFile(new URL("device-compatibility.js", panel), "utf8"),
    readFile(new URL("wizard.js", panel), "utf8"),
    readFile(new URL("thermal-intelligence.js", panel), "utf8"),
  ]);
  assert.match(compatCode, /include_lab_fixtures:\s*false/);
  assert.match(compatCode, /r\.battery_kwh != null/);
  assert.match(wizardCode, /7\. Gotowość/);
  assert.match(wizardCode, /apply_discovery/);
  assert.match(thermalCode, /renderThermalCurveSvg/);
  assert.match(thermalCode, /outdoor_temp_entity_id/);
  assert.doesNotMatch(compatCode, /\b(?:fetch|WebSocket|XMLHttpRequest)\s*\(/);
  assert.doesNotMatch(thermalCode, /\b(?:fetch|WebSocket|XMLHttpRequest)\s*\(/);
});

test("WP12 Strategy Studio SVGs, clickable readiness, and Installation Management Centre", async () => {
  const [chartsCode, relCode, overviewCode, resCode] = await Promise.all([
    readFile(new URL("charts.js", panel), "utf8"),
    readFile(new URL("relationships.js", panel), "utf8"),
    readFile(new URL("building-overview.js", panel), "utf8"),
    readFile(new URL("resources.js", panel), "utf8"),
  ]);
  assert.match(chartsCode, /export function renderStrategyTimelineSvg/);
  assert.match(chartsCode, /export function renderMultiLoadGanttSvg/);
  assert.match(source, /id="timeline-chart-svg"/);
  assert.match(source, /decision_history/);
  assert.match(relCode, /Dodaj relację/);
  assert.match(relCode, /Dodaj instalację/);
  assert.match(overviewCode, /navigate\(info\.target_view\)/);
  assert.match(resCode, /worker\?\.engine_version/);
});

test("WP13 predictive-maintenance, savings-verification, SafeControlGateway & preferences", async () => {
  const [pmCode, svCode, hcCode, shCode, chCode, ovCode] = await Promise.all([
    readFile(new URL("predictive-maintenance.js", panel), "utf8"),
    readFile(new URL("savings-verification.js", panel), "utf8"),
    readFile(new URL("health-center.js", panel), "utf8"),
    readFile(new URL("shadow.js", panel), "utf8"),
    readFile(new URL("charts.js", panel), "utf8"),
    readFile(new URL("building-overview.js", panel), "utf8"),
  ]);
  for (const body of [pmCode, svCode, hcCode, shCode, chCode, ovCode]) {
    assert.doesNotMatch(body, /\b(?:fetch|WebSocket|XMLHttpRequest|EventSource)\s*\(/);
  }
  assert.match(pmCode, /building\/predictive_diagnostics/);
  assert.match(svCode, /building\/savings_verification/);
  assert.match(svCode, /building\/coordinate/);
  assert.match(hcCode, /renderUtilityBreakdownSvg/);
  assert.match(hcCode, /comfort_profile/);
  assert.match(shCode, /safe-control-gateway/);
  assert.match(shCode, /emergency_stop/);
  assert.match(chCode, /ehx-arrow/);
  assert.match(chCode, /export function renderUtilityBreakdownSvg/);
  assert.match(ovCode, /energy-savings-verification/);
});

test("P04-P10 Warm Sand & Indigo tokens, 33/33 live views, and new SVG primitives", async () => {
  const docTokens = JSON.parse(documented).tokens;
  assert.equal(docTokens["page-background"], "#FBF8F3");
  assert.equal(docTokens["sidebar-background"], "#121A33");
  assert.equal(docTokens["accent-primary"], "#1E2E5C");
  const { LAZY_VIEWS } = await loadPanelModule();
  for (const v of ["backtesting", "simulation-lab", "notification-center", "update-manager", "export-center"]) {
    assert.ok(LAZY_VIEWS[v], `missing lazy view ${v}`);
  }
  const chCode = await readFile(new URL("charts.js", panel), "utf8");
  for (const fn of ["renderSankeySvg", "renderHeatmapSvg", "renderHistogramSvg", "renderTornadoSvg", "renderCashflowCurveSvg"]) {
    assert.match(chCode, new RegExp(`export function ${fn}`));
  }
});

test("Alpha.8 global shell (Basic/Expert, search, breadcrumb), WebGL 3D, Floor Plan Studio & Room Intel", async () => {
  assert.match(source, /id="mode-basic"/);
  assert.match(source, /id="mode-expert"/);
  assert.match(source, /id="global-search"/);
  assert.match(source, /id="breadcrumb"/);
  assert.match(source, /id="notif-btn"/);
  assert.match(source, /id="help-btn"/);
  assert.match(source, /id="sidebar-collapse"/);
  const [twin3d, glb, mesh, fp, room, hub, ch] = await Promise.all([
    readFile(new URL("twin-3d-engine.js", panel), "utf8"),
    readFile(new URL("twin-glb-loader.js", panel), "utf8"),
    readFile(new URL("twin-geometry-mesh.js", panel), "utf8"),
    readFile(new URL("floor-plan-studio.js", panel), "utf8"),
    readFile(new URL("room-intelligence.js", panel), "utf8"),
    readFile(new URL("digital-twin-hub.js", panel), "utf8"),
    readFile(new URL("charts.js", panel), "utf8"),
  ]);
  for (const body of [twin3d, glb, mesh, fp, room, hub, ch]) {
    assert.doesNotMatch(body, /\b(?:fetch|WebSocket|XMLHttpRequest|EventSource)\s*\(/);
  }
  assert.match(glb, /parseGlbScene/);
  assert.match(mesh, /triangulateConcave/);
  assert.match(twin3d, /webgl2/);
  assert.match(twin3d, /rayTriHit/);
  assert.match(twin3d, /dispose\(\)/);
  assert.match(fp, /Auto-3D Preview/);
  assert.match(room, /schematic_fallback/);
  for (const fn of ["renderParetoSvg", "renderScatterSvg", "renderHydraulicTopologySvg", "renderFuelTopologySvg", "renderConfidenceRibbonSvg", "renderThreePhaseSvg", "renderInteractiveGraphSvg"]) {
    assert.match(ch, new RegExp(`export function ${fn}`));
  }
});
